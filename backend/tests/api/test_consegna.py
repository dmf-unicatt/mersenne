# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica gli endpoint minimi di gestione delle gare."""

import datetime as dt
import importlib.util
import pathlib
import typing

import pytest
import tortoise.backends.base.client
import tortoise.exceptions

if typing.TYPE_CHECKING:
    import httpx

import mersenne_backend.api.bonus_manuale
import mersenne_backend.api.consegna
import mersenne_backend.api.gara
import mersenne_backend.api.jolly
import mersenne_backend.api.punteggio
import mersenne_backend.api.utente
import mersenne_backend.config.impostazioni
import mersenne_backend.dominio.problema
import mersenne_backend.dominio.punteggio
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.squadra
import mersenne_backend.dominio.tempo
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punteggio
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente

percorso_main = pathlib.Path(__file__).parents[2] / "main.py"
spec = importlib.util.spec_from_file_location("main", percorso_main)
if spec is None or spec.loader is None:
    raise ImportError("Impossibile caricare il modulo principale")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)


@pytest.mark.anyio
async def test_eventi_operativi_conservano_1001_millisecondi(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Consegne, jolly e bonus usano la precisione temporale esatta."""

    class Orologio(dt.datetime):
        corrente = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)

        @classmethod
        def now(cls, tz: dt.tzinfo | None = None) -> typing.Self:
            if tz is None:
                return typing.cast(
                    "typing.Self", cls.corrente.replace(tzinfo=None)
                )
            return typing.cast("typing.Self", cls.corrente.astimezone(tz))

    class OrologioModulo:
        datetime = Orologio

        def __getattr__(self, nome: str) -> object:
            return getattr(dt, nome)

    for modulo in (
        mersenne_backend.api.bonus_manuale,
        mersenne_backend.api.consegna,
        mersenne_backend.api.gara,
        mersenne_backend.api.jolly,
        mersenne_backend.persistenza.tempo,
    ):
        monkeypatch.setattr(modulo, "dt", OrologioModulo())

    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Precisione operativa"}
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    Orologio.corrente += dt.timedelta(milliseconds=1001)

    jolly = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    bonus = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/bonus-manuali",
        json={"punti": 3},
    )
    consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert jolly.status_code == bonus.status_code == consegna.status_code == 201
    assert jolly.json()["tempo_gara"] == bonus.json()["tempo_gara"]
    assert consegna.json()["tempo_gara"] == jolly.json()["tempo_gara"]
    assert (
        await mersenne_backend.persistenza.jolly.Jolly.get(
            id=jolly.json()["id"]
        )
    ).tempo_gara_millisecondi == 1001
    assert (
        await mersenne_backend.persistenza.bonus_manuale.BonusManuale.get(
            id=bonus.json()["id"]
        )
    ).tempo_gara_millisecondi == 1001
    assert (
        await mersenne_backend.persistenza.consegna.Consegna.get(
            id=consegna.json()["id"]
        )
    ).tempo_gara_millisecondi == 1001

    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
            json={
                "tipo": "modifica",
                "risposta_consegnata": 42,
                "tempo_gara_millisecondi": 1002,
            },
        )
    ).status_code == 422
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/jolly/{jolly.json()['id']}/revisioni",
            json={
                "problema_id": problema["id"],
                "tempo_gara_millisecondi": 1002,
            },
        )
    ).status_code == 422
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/bonus-manuali/{bonus.json()['id']}/revisioni",
            json={"punti": 4, "tempo_gara_millisecondi": 1002},
        )
    ).status_code == 422


@pytest.mark.anyio
async def test_stato_problemi_esclude_la_consegna_eliminata(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'eliminazione di una consegna aggiorna lo stato del problema."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Eliminazione stato"}
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    assert await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201
    assert (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/stato-problemi"
        )
    ).json()["dati"][0]["risolto"] is True

    revisione = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )
    assert revisione.status_code == 201
    cronologia = await client_amministratore.get(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni"
    )
    assert cronologia.status_code == 200

    stato = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert stato.json()["dati"][0]["risolto"] is False
    assert stato.json()["dati"][0]["risposte_errate"] == 0
    incrementale = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/incrementale",
        json={
            "punto_iniziale": {"sequenza": 0},
            "punto_finale": {"sequenza": 0},
        },
    )
    assert incrementale.status_code == 200
    assert incrementale.json()["elementi_modificati"] == {"dati": []}


@pytest.mark.anyio
async def test_inseritore_registra_consegna_solo_per_squadra_assegnata(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable[..., typing.Awaitable[object]],
    crea_client_inseritore: typing.Callable[
        ..., typing.Awaitable[httpx.AsyncClient]
    ],
) -> None:
    """Registra una consegna e rifiuta un inseritore non assegnato."""
    creazione_gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara con consegne"}
    )
    gara_id = creazione_gara.json()["id"]
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    squadra_id = squadra.json()["id"]
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    problema_id = problema.json()["id"]
    inseritore = await crea_inseritore("inseritore-consegne")
    await client_amministratore.put(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/inseritori/"
        "inseritore-consegne"
    )
    inseritore_client = await crea_client_inseritore(inseritore)
    try:
        inseritore_non_assegnato = await crea_inseritore(
            "inseritore-consegne-non-assegnato"
        )
        client_non_assegnato_consegna = await crea_client_inseritore(
            inseritore_non_assegnato
        )
        consegna_non_autorizzata = await client_non_assegnato_consegna.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={"problema_id": problema_id, "risposta_consegnata": 42},
        )
        assert consegna_non_autorizzata.status_code == 403
        consegna = await inseritore_client.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={"problema_id": problema_id, "risposta_consegnata": 42},
        )
        assert consegna.status_code == 201
        revisione_non_autorizzata = await client_non_assegnato_consegna.post(
            f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
            json={"tipo": "modifica", "risposta_consegnata": 41},
        )
        eliminazione_non_autorizzata = await client_non_assegnato_consegna.post(
            f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
            json={"tipo": "eliminazione"},
        )
        assert revisione_non_autorizzata.status_code == 403
        assert eliminazione_non_autorizzata.status_code == 403
        assert consegna.json()["corretta"] is True
        revisione = await inseritore_client.post(
            f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
            json={"tipo": "modifica", "risposta_consegnata": 41},
        )
        assert revisione.status_code == 201
        jolly = await inseritore_client.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/jolly",
            json={"problema_id": problema_id},
        )
        assert jolly.status_code == 201
        amministratore = await mersenne_backend.persistenza.utente.Utente.get(
            nome_utente="admin"
        )
        await mersenne_backend.api.utente.crea_utente(
            mersenne_backend.api.utente.UtenteCreazione(
                nome_utente="inseritore-jolly-non-assegnato",
                password="password",
            ),
            amministratore,
        )
        inseritore_non_assegnato = (
            await mersenne_backend.persistenza.utente.Utente.get(
                nome_utente="inseritore-jolly-non-assegnato"
            )
        )
        client_non_assegnato = await crea_client_inseritore(
            inseritore_non_assegnato
        )
        revisione_non_assegnato = await client_non_assegnato.post(
            f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
            json={"problema_id": problema_id},
        )
        eliminazione_non_assegnato = await client_non_assegnato.delete(
            f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}"
        )
        assert revisione_non_assegnato.status_code == 403
        assert eliminazione_non_assegnato.status_code == 403
        eliminazione_inseritore = await inseritore_client.delete(
            f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}"
        )
        assert eliminazione_inseritore.status_code == 403
        chiusura = await client_amministratore.post(
            f"/api/gare/{gara_id}/termina"
        )
        assert chiusura.status_code == 204
        consegna_dopo_chiusura = await inseritore_client.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={"problema_id": problema_id, "risposta_consegnata": 42},
        )
        assert consegna_dopo_chiusura.status_code == 409
        jolly_dopo_chiusura = await inseritore_client.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/jolly",
            json={"problema_id": problema_id},
        )
        assert jolly_dopo_chiusura.status_code == 409
        revisione_jolly_dopo_chiusura = await inseritore_client.post(
            f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
            json={"problema_id": problema_id},
        )
        assert revisione_jolly_dopo_chiusura.status_code == 409
        revisione_consegna_dopo_chiusura = await inseritore_client.post(
            f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
            json={"tipo": "modifica", "risposta_consegnata": 42},
        )
        assert revisione_consegna_dopo_chiusura.status_code == 409
        revisione_amministratore = await client_amministratore.post(
            f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
            json={"tipo": "modifica", "risposta_consegnata": 42},
        )
        assert revisione_amministratore.status_code == 201
        consegna_amministratore = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={"problema_id": problema_id, "risposta_consegnata": 41},
        )
        assert consegna_amministratore.status_code == 201
        seconda_squadra = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre", json={"num": 2, "nome": "Squadra 2"}
        )
        jolly_amministratore = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre/{seconda_squadra.json()['id']}/jolly",
            json={"problema_id": problema_id},
        )
        assert jolly_amministratore.status_code == 201
        revisione_jolly_amministratore = await client_amministratore.post(
            f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
            json={"problema_id": problema_id},
        )
        assert revisione_jolly_amministratore.status_code == 201
    finally:
        await inseritore_client.aclose()


@pytest.mark.anyio
async def test_consegne_rifiutano_risorse_e_payload_non_validi(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Gli endpoint rifiutano risorse inesistenti e payload incoerenti."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Risorse consegne"}
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201

    squadra_inesistente = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/999999/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    problema_inesistente = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": 999999, "risposta_consegnata": 42},
    )
    assert squadra_inesistente.status_code == 404
    assert problema_inesistente.status_code == 404

    modifica_senza_risposta = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "modifica"},
    )
    eliminazione_con_dati = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "eliminazione", "risposta_consegnata": 42},
    )
    assert modifica_senza_risposta.status_code == 422
    assert eliminazione_con_dati.status_code == 422
    assert (
        await mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
            gara_id=gara["id"], consegna_id=consegna.json()["id"]
        ).count()
        == 0
    )

    revisione_inesistente = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/999999/revisioni",
        json={"tipo": "eliminazione"},
    )
    cronologia_inesistente = await client_amministratore.get(
        f"/api/gare/{gara['id']}/consegne/999999/revisioni"
    )
    gara_inesistente = await client_amministratore.get(
        "/api/gare/999999/consegne"
    )
    assert revisione_inesistente.status_code == 404
    assert cronologia_inesistente.status_code == 404
    assert gara_inesistente.status_code == 404


@pytest.mark.anyio
async def test_inseritore_non_amministratore_non_revisiona_consegna_sospesa(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable[..., typing.Awaitable[object]],
    crea_client_inseritore: typing.Callable[
        ..., typing.Awaitable[httpx.AsyncClient]
    ],
) -> None:
    """Una revisione dell'inseritore è rifiutata durante una sospensione."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Consegna sospesa"}
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    inseritore = await crea_inseritore("inseritore-consegna-sospesa")
    await client_amministratore.put(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/inseritori/"
        "inseritore-consegna-sospesa"
    )
    client_inseritore = await crea_client_inseritore(inseritore)
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegna = await client_inseritore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 41},
    )
    assert consegna.status_code == 201
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/sospendi")
    ).status_code == 204

    consegna_sospesa = await client_inseritore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna_sospesa.status_code == 409

    revisione = await client_inseritore.post(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )
    assert revisione.status_code == 409
    assert (
        await mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
            gara_id=gara["id"], consegna_id=consegna.json()["id"]
        ).count()
        == 0
    )


@pytest.mark.anyio
async def test_consegna_rifiutata_prima_dell_avvio_della_gara(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Non si possono registrare consegne prima dell'avvio della gara."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara non iniziata"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    risposta = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )

    assert risposta.status_code == 409
    assert risposta.json()["detail"] == "La gara non è ancora iniziata"


@pytest.mark.anyio
async def test_premio_a_parita_va_alla_risposta_consegnata_prima(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """A parità di premio prevale la prima risposta consegnata."""
    gara = await client_amministratore.post(
        "/api/gare",
        json={
            "nome": "Gara parità premio",
            "criterio_assegnazione_premi": (
                "migliore_risposta_esclusa_prima_classificata"
            ),
        },
    )
    gara_id = gara.json()["id"]
    squadre = []
    for numero in (1, 2, 3):
        squadra = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": numero, "nome": f"Squadra {numero}"},
        )
        squadre.append(squadra.json()["id"])
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={
            "nome": "Problema parità premio",
            "risposta_corretta": 42,
            "valore_iniziale": 10,
        },
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    for squadra_id in squadre:
        risposta = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={
                "problema_id": problema.json()["id"],
                "risposta_consegnata": 42,
            },
        )
        assert risposta.status_code == 201
    bonus = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadre[0]}/bonus-manuali",
        json={"punti": 10},
    )
    assert bonus.status_code == 201

    classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    righe = {riga["squadra_id"]: riga for riga in classifica.json()["dati"]}

    assert righe[squadre[0]]["premio_assegnato"] is False
    assert righe[squadre[1]]["premio_assegnato"] is True
    assert righe[squadre[2]]["premio_assegnato"] is False


@pytest.mark.anyio
async def test_eliminazione_consegna_esclude_dai_contatori(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una consegna eliminata non contribuisce più ai contatori."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara eliminazione"}
    )
    gara_id = gara.json()["id"]
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(hours=3),
        sequenza=1,
    )
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )

    revisione_oltre_durata = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 42,
            "tempo_gara_millisecondi": 7_200_001,
        },
    )
    assert revisione_oltre_durata.status_code == 201

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )
    assert revisione.status_code == 201
    contatori = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )

    assert contatori.json()["dati"][0]["risposte_corrette"] == 0
    assert contatori.json()["dati"][0]["risposte_errate"] == 0


@pytest.mark.anyio
async def test_consegna_squadra_ospite_esclusa_dai_contatori_globali(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una risposta ospite non modifica i contatori globali della gara."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara ospite"}
    )
    gara_id = gara.json()["id"]
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra ospite", "ospite": True},
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201

    contatori = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )

    assert contatori.json()["dati"][0]["risposte_corrette"] == 0
    assert contatori.json()["dati"][0]["risposte_errate"] == 0
    assert contatori.json()["dati"][0]["per_squadra"][
        str(squadra.json()["id"])
    ] == {
        "risposte_corrette": 1,
        "risposte_errate": 0,
        "punti_problema": 20,
        "penalita_punti_per_risposte_errate": 0,
        "bonus_punti_per_ordine_risposte_corrette": 20,
        "sequenza_prima_risposta_corretta": 2,
        "ha_jolly": False,
        "jolly_utilizzato": False,
        "punteggio_per_premio": None,
    }


@pytest.mark.anyio
async def test_revisione_parametro_ricalcola_consegna_precedente(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una revisione retroattiva aggiorna l'esito storico della consegna."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara retroattiva"}
    )
    gara_id = gara.json()["id"]
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 41},
    )
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    assert consegna.json()["corretta"] is False

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"risposta_corretta": 42},
    )
    assert revisione.status_code == 201

    consegne = await client_amministratore.get(f"/api/gare/{gara_id}/consegne")

    assert consegne.json()["dati"][0]["corretta"] is True
    revisione_consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )
    assert revisione_consegna.status_code == 201
    classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    assert (
        classifica.json()["dati"][0]["bonus_punti_per_soluzione_completa"] == 50
    )


@pytest.mark.anyio
async def test_revisioni_consegna_formano_una_catena_lineare(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Due revisioni successive conservano la catena e lo storico."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara catena consegna"}
        )
    ).json()
    gara_id = gara["id"]
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/problemi",
            json={"nome": "Problema", "risposta_corretta": 43},
        )
    ).json()
    squadra_filler = (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": 2, "nome": "Squadra filler"},
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    filler = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_filler['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 40},
    )
    assert filler.status_code == 201
    filler_revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{filler.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 40},
    )
    assert filler_revisione.status_code == 201
    filler_seconda_revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{filler.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 40},
    )
    assert filler_seconda_revisione.status_code == 201
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 41},
    )
    assert consegna.status_code == 201
    consegna_dati = consegna.json()
    prima = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna_dati['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )
    seconda = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna_dati['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 43},
    )
    assert prima.status_code == 201
    assert seconda.status_code == 201
    prima_dati = prima.json()
    seconda_dati = seconda.json()
    assert consegna_dati["id"] != prima_dati["id"]
    assert consegna_dati["id"] != seconda_dati["id"]
    assert prima_dati["id"] != seconda_dati["id"]
    revisioni = await (
        mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
            gara_id=gara_id, consegna_id=consegna_dati["id"]
        ).order_by("sequenza")
    )
    assert len(revisioni) == 2
    assert revisioni[0].__dict__["revisione_precedente_id"] is None
    assert revisioni[1].__dict__["revisione_precedente_id"] == revisioni[0].id

    prima_proiezione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/incrementale",
        json={"punto_finale": {"sequenza": consegna_dati["sequenza"]}},
    )
    seconda_proiezione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/incrementale",
        json={"punto_finale": {"sequenza": prima_dati["sequenza"]}},
    )
    finale = await client_amministratore.get(f"/api/gare/{gara_id}/consegne")
    prima_dati_proiettati = next(
        elemento
        for elemento in prima_proiezione.json()["dati"]
        if elemento["id"] == consegna_dati["id"]
    )
    seconda_dati_proiettati = next(
        elemento
        for elemento in seconda_proiezione.json()["dati"]
        if elemento["id"] == consegna_dati["id"]
    )
    finale_dati_proiettati = next(
        elemento
        for elemento in finale.json()["dati"]
        if elemento["id"] == consegna_dati["id"]
    )
    assert prima_dati_proiettati["risposta_consegnata"] == 41
    assert seconda_dati_proiettati["risposta_consegnata"] == 42
    assert finale_dati_proiettati["risposta_consegnata"] == 43
    assert (
        prima_dati_proiettati["tempo_gara"]
        == seconda_dati_proiettati["tempo_gara"]
    )
    assert seconda_dati_proiettati["corretta"] is False
    assert finale_dati_proiettati["corretta"] is True
    terza = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna_dati['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )
    assert terza.status_code == 201
    terza_dati = terza.json()
    revisioni = await (
        mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
            gara_id=gara_id, consegna_id=consegna_dati["id"]
        ).order_by("sequenza")
    )
    assert len(revisioni) == 3
    assert revisioni[0].__dict__["revisione_precedente_id"] is None
    assert revisioni[1].__dict__["revisione_precedente_id"] == revisioni[0].id
    assert revisioni[2].__dict__["revisione_precedente_id"] == revisioni[1].id
    storico_terza = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/incrementale",
        json={"punto_finale": {"sequenza": terza_dati["sequenza"]}},
    )
    terza_proiettata = next(
        elemento
        for elemento in storico_terza.json()["dati"]
        if elemento["id"] == consegna_dati["id"]
    )
    assert terza_proiettata["risposta_consegnata"] == 42
    assert terza_proiettata["corretta"] is False
    sequenza_prima_eliminazione = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima
    eliminazione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna_dati['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )
    assert eliminazione.status_code == 201
    sequenza_dopo_eliminazione = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima
    assert sequenza_dopo_eliminazione == sequenza_prima_eliminazione + 1
    revisione_dopo_eliminazione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna_dati['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 43},
    )
    assert revisione_dopo_eliminazione.status_code == 404
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima == sequenza_dopo_eliminazione


@pytest.mark.anyio
async def test_revisione_tempo_oltre_crescita_conserva_penalita_e_storico(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Spostare un errore oltre la crescita modifica solo l'incremento."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara limite errori"}
        )
    ).json()
    gara_id = gara["id"]
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/revisioni-parametri",
            json={
                "durata_secondi": 7_200,
                "durata_crescita_secondi": 6_000,
                "incremento_punti_problema_per_risposta_errata": 5,
                "penalita_punti_squadra_per_risposta_errata": 7,
            },
        )
    ).status_code == 201
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/problemi",
            json={
                "nome": "Problema",
                "risposta_corretta": 42,
                "valore_iniziale": 20,
            },
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
    ).update(avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(minutes=90))

    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 0},
    )
    assert consegna.status_code == 201
    sequenza_consegna = consegna.json()["sequenza"]
    prima = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )
    contatori_prima = prima.json()["dati"][0]
    assert contatori_prima["valore_iniziale"] == 20
    assert contatori_prima["incremento_punti_per_risposte_errate"] == 5
    assert (
        prima.json()["dati"][0]["per_squadra"][str(squadra["id"])][
            "penalita_punti_per_risposte_errate"
        ]
        == -7
    )
    punteggi_prima = await client_amministratore.get(
        f"/api/gare/{gara_id}/punteggi-problemi"
    )
    assert punteggi_prima.json()["dati"][0]["valore_problema"] == (
        contatori_prima["valore_iniziale"]
        + contatori_prima["crescita_punti_per_tempo"]
        + contatori_prima["incremento_punti_per_risposte_errate"]
    )
    await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
    ).update(avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(minutes=110))

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 0,
            "tempo_gara_millisecondi": 105 * 60 * 1_000,
        },
    )
    assert revisione.status_code == 201
    dopo = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )
    contatori_dopo = dopo.json()["dati"][0]
    assert contatori_dopo["valore_iniziale"] == 20
    assert contatori_dopo["incremento_punti_per_risposte_errate"] == 0
    assert (
        dopo.json()["dati"][0]["per_squadra"][str(squadra["id"])][
            "penalita_punti_per_risposte_errate"
        ]
        == -7
    )
    stato = await client_amministratore.get(
        f"/api/gare/{gara_id}/stato-problemi"
    )
    punteggi = await client_amministratore.get(
        f"/api/gare/{gara_id}/punteggi-problemi"
    )
    classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    classifica_unica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-unica"
    )
    assert stato.json()["dati"][0]["risposte_errate"] == 1
    assert punteggi.json()["dati"][0]["valore_problema"] == (
        contatori_dopo["valore_iniziale"]
        + contatori_dopo["crescita_punti_per_tempo"]
        + contatori_dopo["incremento_punti_per_risposte_errate"]
    )
    assert classifica.json()["dati"][0]["punti_problemi"] == 0
    assert (
        classifica.json()["dati"][0]["penalita_punti_per_risposte_errate"] == -7
    )
    valore_problema_classifica_unica = classifica_unica.json()[
        "punteggi_problemi"
    ][0]["valore_problema"]
    assert (
        valore_problema_classifica_unica
        == punteggi.json()["dati"][0]["valore_problema"]
    )
    assert (
        classifica_unica.json()["classifica_squadre"][0]["punti_problemi"] == 0
    )
    assert (
        classifica_unica.json()["classifica_squadre"][0][
            "penalita_punti_per_risposte_errate"
        ]
        == -7
    )
    storico = await client_amministratore.post(
        f"/api/gare/{gara_id}/contatori-problemi/incrementale",
        json={"punto_finale": {"sequenza": sequenza_consegna}},
    )
    assert storico.status_code == 200
    contatori_storici = storico.json()["dati"][0]
    assert contatori_storici["incremento_punti_per_risposte_errate"] == 5
    punteggi_storici = await client_amministratore.post(
        f"/api/gare/{gara_id}/punteggi-problemi/incrementale",
        json={"punto_finale": {"sequenza": sequenza_consegna}},
    )
    assert punteggi_storici.status_code == 200
    assert punteggi_storici.json()["dati"][0]["valore_problema"] == (
        contatori_storici["valore_iniziale"]
        + contatori_storici["crescita_punti_per_tempo"]
        + contatori_storici["incremento_punti_per_risposte_errate"]
    )


@pytest.mark.anyio
async def test_consegna_consentita_dopo_la_durata_della_gara(
    client_amministratore: httpx.AsyncClient,
    crea_client_inseritore: typing.Callable[
        ..., typing.Awaitable[httpx.AsyncClient]
    ],
) -> None:
    """Una consegna oltre la durata configurata viene registrata."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara terminata"}
    )
    gara_id = gara.json()["id"]
    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"durata_secondi": 60, "durata_crescita_secondi": 30},
    )
    assert revisione.status_code == 201
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(hours=3),
        sequenza=1,
    )
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    secondo_problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 2", "risposta_corretta": 43},
    )
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    await mersenne_backend.api.utente.crea_utente(
        mersenne_backend.api.utente.UtenteCreazione(
            nome_utente="inseritore-durata", password="password"
        ),
        amministratore,
    )
    await client_amministratore.put(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/inseritori/"
        "inseritore-durata"
    )
    inseritore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="inseritore-durata"
    )
    inseritore_client = await crea_client_inseritore(inseritore)
    risposta = await inseritore_client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    revisione = await inseritore_client.post(
        f"/api/gare/{gara_id}/consegne/{risposta.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 41,
            "tempo_gara_millisecondi": 7_200_001,
        },
    )
    jolly = await inseritore_client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/jolly",
        json={"problema_id": secondo_problema.json()["id"]},
    )
    seconda_squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 2, "nome": "Squadra 2"}
    )
    await client_amministratore.put(
        f"/api/gare/{gara_id}/squadre/{seconda_squadra.json()['id']}/inseritori/"
        "inseritore-durata"
    )
    await client_amministratore.post(
        f"/api/gare/{gara_id}/fine-inserimenti-jolly"
    )
    jolly_dopo_chiusura = await inseritore_client.post(
        f"/api/gare/{gara_id}/squadre/{seconda_squadra.json()['id']}/jolly",
        json={"problema_id": secondo_problema.json()["id"]},
    )

    assert risposta.status_code == 201
    assert revisione.status_code == 201
    assert jolly.status_code == 201
    assert jolly_dopo_chiusura.status_code == 409


@pytest.mark.anyio
async def test_revisione_consegna_rifiuta_tempo_di_gara_futuro(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una revisione non può spostare un evento nel futuro della gara."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara futura"}
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )

    revisione = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 42,
            "tempo_gara_millisecondi": 86_400_000,
        },
    )

    assert revisione.status_code == 422
    assert (
        await mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
            gara_id=gara["id"], consegna_id=consegna.json()["id"]
        ).count()
        == 0
    )
    contatore = await (
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    )
    assert contatore.ultima == 2
    proiezione = await client_amministratore.get(
        f"/api/gare/{gara['id']}/consegne"
    )
    assert proiezione.status_code == 200
    assert proiezione.json()["dati"][0]["risposta_consegnata"] == 42
    assert proiezione.json()["dati"][0]["corretta"] is True


@pytest.mark.anyio
async def test_revisioni_consegna_non_condividono_la_sequenza(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La stessa gara non può avere due revisioni con la stessa sequenza."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara revisione"}
    )
    gara_id = gara.json()["id"]
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 41},
    )
    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )
    modello = await (
        mersenne_backend.persistenza.consegna.RevisioneConsegna
    ).get(id=revisione.json()["id"])
    consegna_modello = await modello.consegna
    inseritore = await modello.inseritore

    with pytest.raises(tortoise.exceptions.IntegrityError):
        await (mersenne_backend.persistenza.consegna.RevisioneConsegna).create(
            gara_id=gara_id,
            consegna_id=consegna_modello.id,
            inseritore_id=inseritore.id,
            tipo="modifica",
            risposta_consegnata=43,
            sequenza=modello.sequenza,
        )
