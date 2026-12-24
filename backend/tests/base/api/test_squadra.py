# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica gli endpoint minimi di gestione delle gare."""

import importlib.util
import pathlib
import time
import typing

import pydantic
import pytest

if typing.TYPE_CHECKING:
    import collections.abc

    import httpx
    import tortoise.backends.base.client

import mersenne_backend.api.consegna
import mersenne_backend.api.punteggio
import mersenne_backend.api.squadra
import mersenne_backend.api.utente
import mersenne_backend.config.impostazioni
import mersenne_backend.dominio.problema
import mersenne_backend.dominio.punteggio
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.squadra
import mersenne_backend.dominio.tempo
import mersenne_backend.persistenza.assegnazione_inseritori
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
import mersenne_backend.sicurezza.token

percorso_main = pathlib.Path(__file__).parents[3] / "main.py"
spec = importlib.util.spec_from_file_location("main", percorso_main)
if spec is None or spec.loader is None:
    raise ImportError("Impossibile caricare il modulo principale")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)


@pytest.mark.anyio
async def test_elimina_squadra_crea_revisione_terminalmente(
    client_amministratore: httpx.AsyncClient, client_pubblico: httpx.AsyncClient
) -> None:
    """La seconda eliminazione restituisce 409 senza effetti persistenti."""
    assert (
        await client_amministratore.delete("/api/gare/999/squadre/999")
    ).status_code == 404
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara elimina squadra"}
    )
    squadra = await client_amministratore.post(
        f"/api/gare/{gara.json()['id']}/squadre",
        json={"num": 1, "nome": "Squadra"},
    )
    sequenza_prima = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara.json()["id"]
        )
    ).ultima
    percorso = f"/api/gare/{gara.json()['id']}/squadre/{squadra.json()['id']}"
    eliminazione = await client_amministratore.delete(percorso)
    assert eliminazione.status_code == 201
    assert eliminazione.json()["tipo"] == "eliminazione"
    assert eliminazione.json()["sequenza"] == sequenza_prima + 1
    assert (await client_pubblico.delete(percorso)).status_code == 401
    assert (await client_amministratore.delete(percorso)).status_code == 409
    assert (
        await client_amministratore.delete(
            f"/api/gare/{gara.json()['id']}/squadre/999"
        )
    ).status_code == 404
    revisione_rifiutata = await client_amministratore.post(
        f"{percorso}/revisioni-parametri", json={"nome": "Dopo eliminazione"}
    )
    assert revisione_rifiutata.status_code == 404
    revisione_multiaria_rifiutata = await client_amministratore.post(
        f"{percorso}/revisioni-parametri", json={"num": 2}
    )
    assert revisione_multiaria_rifiutata.status_code == 404
    revisioni = await client_amministratore.get(
        f"{percorso}/revisioni-parametri"
    )
    assert revisioni.status_code == 200
    assert revisioni.json()[-1]["tipo"] == "eliminazione"
    squadre_correnti = await client_amministratore.get(
        f"/api/gare/{gara.json()['id']}/squadre"
    )
    assert squadra.json()["id"] not in {
        elemento["id"] for elemento in squadre_correnti.json()["dati"]
    }
    squadre_storiche = await client_amministratore.post(
        f"/api/gare/{gara.json()['id']}/squadre/incrementale",
        json={"punto_finale": {"sequenza": sequenza_prima}},
    )
    assert squadra.json()["id"] in {
        elemento["id"] for elemento in squadre_storiche.json()["dati"]
    }
    differenziale = await client_amministratore.post(
        f"/api/gare/{gara.json()['id']}/squadre/incrementale",
        json={
            "punto_iniziale": {"sequenza": sequenza_prima},
            "punto_finale": {},
        },
    )
    assert differenziale.status_code == 200
    assert squadra.json()["id"] not in {
        elemento["id"] for elemento in differenziale.json()["dati"]
    }
    assert any(
        elemento["identificatore"] == {"squadra_id": squadra.json()["id"]}
        for elemento in differenziale.json()["elementi_modificati"]["dati"]
    )
    modifica_squadra = next(
        elemento
        for elemento in differenziale.json()["elementi_modificati"]["dati"]
        if elemento["identificatore"] == {"squadra_id": squadra.json()["id"]}
    )
    assert modifica_squadra["valori_precedenti"]["nome"] == "Squadra"
    assert [
        elemento["identificatore"]
        for elemento in differenziale.json()["elementi_modificati"]["dati"]
    ] == [{"squadra_id": squadra.json()["id"]}]
    assert (
        await client_amministratore.put(
            f"/api/gare/{gara.json()['id']}/squadre/{squadra.json()['id']}"
            "/inseritori/inesistente"
        )
    ).status_code == 404
    assert (
        await client_amministratore.put(
            f"/api/gare/{gara.json()['id']}/squadre/999/inseritori/inesistente"
        )
    ).status_code == 404
    assert (
        await client_amministratore.delete(
            f"/api/gare/{gara.json()['id']}/squadre/{squadra.json()['id']}"
            "/inseritori/inesistente"
        )
    ).status_code == 404
    sequenza_dopo_rifiuti = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara.json()["id"]
        )
    ).ultima
    assert sequenza_dopo_rifiuti == sequenza_prima + 1
    assert (
        await client_amministratore.delete(
            f"/api/gare/{gara.json()['id']}/squadre/999/inseritori/inesistente"
        )
    ).status_code == 404


def test_revisione_squadra_rifiuta_campi_modificati_nulli() -> None:
    """I campi esplicitamente modificati non possono essere nulli."""
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.api.squadra.RevisioneSquadraCreazione()
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.api.squadra.RevisioneSquadraCreazione(num=None)
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.api.squadra.RevisioneSquadraCreazione(nome=None)
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.api.squadra.RevisioneSquadraCreazione(ospite=None)


@pytest.mark.anyio
async def test_creazione_squadra_annulla_assegnazioni_parziali(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un errore dopo l'assegnazione annulla squadra e legami."""
    inseritore = await crea_inseritore("inseritore-rollback-squadra")
    gara_risposta = await client_amministratore.post(
        "/api/gare", json={"nome": "Rollback assegnazioni squadra"}
    )
    assert gara_risposta.status_code == 201
    gara_id = gara_risposta.json()["id"]
    gara = await mersenne_backend.persistenza.gara.Gara.get(id=gara_id)
    sequenza_iniziale = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima

    async def fallisci_dopo_assegnazione(
        gara_ricevuta: mersenne_backend.persistenza.gara.Gara,
        risorsa: mersenne_backend.persistenza.gara.Gara
        | mersenne_backend.persistenza.squadra.Squadra,
        connessione: tortoise.backends.base.client.TransactionalDBClient,
    ) -> None:
        del gara_ricevuta
        await (
            mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
        )(risorsa, inseritore, "aggiungi", connessione)
        raise ValueError("errore dopo l'assegnazione")

    monkeypatch.setattr(
        mersenne_backend.persistenza.assegnazione_inseritori,
        "inizializza_assegnazioni_inseritori",
        fallisci_dopo_assegnazione,
    )
    with pytest.raises(ValueError, match="errore dopo l'assegnazione"):
        await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": 1, "nome": "Squadra annullata"},
        )

    assert not await mersenne_backend.persistenza.squadra.Squadra.filter(
        gara_id=gara_id
    ).exists()
    assert await gara.inseritori.filter(id=inseritore.id).exists()
    assert await inseritore.squadre_inserite.all().count() == 0
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima == sequenza_iniziale


@pytest.mark.anyio
async def test_differenziale_classifica_squadre_segnala_solo_squadra_modificata(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il differenziale segnala solo la squadra cambiata."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Differenziale squadre"}
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra_uno = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra uno"},
        )
    ).json()
    squadra_due = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 2, "nome": "Squadra due"},
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra_uno['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 41},
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra_due['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201

    risposta = await client_amministratore.post(
        f"/api/gare/{gara['id']}/classifica-squadre/incrementale",
        json={
            "punto_iniziale": {"sequenza": 2},
            "punto_finale": {"sequenza": 3},
        },
    )

    assert risposta.status_code == 200
    assert risposta.json()["elementi_modificati"]["dati"] == [
        {
            "identificatore": {"squadra_id": squadra_due["id"]},
            "valori_precedenti": {
                "bonus_punti_per_ordine_risposte_corrette": 0,
                "bonus_punti_per_soluzione_completa": 0,
                "punti_problemi": 0,
                "punteggio_totale": 10,
            },
        }
    ]


@pytest.mark.anyio
async def test_squadra_puo_avere_piu_inseritori(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Assegna più inseritori alla stessa squadra."""
    creazione_gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara con assegnazioni"}
    )
    gara_id = creazione_gara.json()["id"]
    creazione_squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    squadra_id = creazione_squadra.json()["id"]
    for nome_utente in ("inseritore-a", "inseritore-b"):
        risposta_creazione = await client_amministratore.post(
            "/api/utenti",
            json={
                "nome_utente": nome_utente,
                "password": "password-sintetica-lunga",
            },
        )
        assert risposta_creazione.status_code == 201
        risposta = await client_amministratore.put(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/inseritori/{nome_utente}"
        )
        assert risposta.status_code == 204

    squadra = await mersenne_backend.persistenza.squadra.Squadra.get(
        id=squadra_id
    ).prefetch_related("inseritori")
    assert {utente.nome_utente for utente in squadra.inseritori} == {
        "inseritore-a",
        "inseritore-b",
    }


@pytest.mark.anyio
async def test_classifica_include_squadra_ospite_ma_non_contatori_globali(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La squadra ospite ha punti propri ma non altera i contatori globali."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara ospiti"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra", "ospite": False},
    )
    ospite = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 2, "nome": "Ospite", "ospite": True},
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204

    for squadra_id in (squadra.json()["id"], ospite.json()["id"]):
        consegna = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={
                "problema_id": problema.json()["id"],
                "risposta_consegnata": 42,
            },
        )
        assert consegna.status_code == 201

    classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    assert classifica.status_code == 200
    righe = {riga["squadra_id"]: riga for riga in classifica.json()["dati"]}
    assert set(righe) == {squadra.json()["id"], ospite.json()["id"]}
    assert (
        righe[squadra.json()["id"]]["bonus_punti_per_ordine_risposte_corrette"]
        == 20
    )
    assert (
        righe[ospite.json()["id"]]["bonus_punti_per_ordine_risposte_corrette"]
        == 15
    )
    assert (
        righe[squadra.json()["id"]]["bonus_punti_per_soluzione_completa"] == 50
    )
    assert (
        righe[ospite.json()["id"]]["bonus_punti_per_soluzione_completa"] == 40
    )
    assert righe[ospite.json()["id"]]["punteggio_totale"] == 85

    contatori = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )
    assert contatori.status_code == 200
    assert contatori.json()["dati"][0]["risposte_corrette"] == 1
    assert (
        contatori.json()["dati"][0]["per_squadra"][str(ospite.json()["id"])][
            "risposte_corrette"
        ]
        == 1
    )
    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{ospite.json()['id']}"
        "/revisioni-parametri",
        json={"ospite": False},
    )
    assert revisione.status_code == 201
    assert revisione.json()["tipo"] == "modifica"
    classifica_revisionata = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    righe_revisionate = {
        riga["squadra_id"]: riga
        for riga in classifica_revisionata.json()["dati"]
    }
    assert (
        righe_revisionate[ospite.json()["id"]][
            "bonus_punti_per_ordine_risposte_corrette"
        ]
        == 15
    )
    assert (
        righe_revisionate[ospite.json()["id"]][
            "bonus_punti_per_soluzione_completa"
        ]
        == 40
    )
    contatori_revisionati = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )
    assert contatori_revisionati.json()["dati"][0]["risposte_corrette"] == 2


@pytest.mark.anyio
async def test_amministratore_legge_la_cronologia_dei_parametri_della_squadra(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'amministratore può leggere le revisioni ordinate della squadra."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara cronologia"}
    )
    squadra = await client_amministratore.post(
        f"/api/gare/{gara.json()['id']}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    await client_amministratore.post(
        f"/api/gare/{gara.json()['id']}/squadre/{squadra.json()['id']}"
        "/revisioni-parametri",
        json={"nome": "Squadra aggiornata"},
    )

    cronologia = await client_amministratore.get(
        f"/api/gare/{gara.json()['id']}/squadre/{squadra.json()['id']}"
        "/revisioni-parametri"
    )

    assert cronologia.status_code == 200
    assert len(cronologia.json()) == 1
    assert cronologia.json()[0]["nome"] == "Squadra aggiornata"


@pytest.mark.anyio
async def test_inseritore_non_legge_la_cronologia_dei_parametri_della_squadra(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La cronologia dei parametri è riservata all'amministratore."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara riservata"}
    )
    squadra = await client_amministratore.post(
        f"/api/gare/{gara.json()['id']}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    utente = await client_amministratore.post(
        "/api/utenti",
        json={
            "nome_utente": "lettore-inseritore",
            "password": "password-sintetica-lunga",
        },
    )
    utente_persistito = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="lettore-inseritore"
    )
    istante = int(time.time())
    sessione = await mersenne_backend.persistenza.utente.SessioneUtente.create(
        utente=utente_persistito, creata_il=istante, scade_il=istante + 3600
    )
    token = mersenne_backend.sicurezza.token.crea_token(
        utente_persistito.id,
        sessione.id,
        mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET.get_secret_value(),
        sessione.scade_il,
    )

    cronologia = await client_amministratore.get(
        f"/api/gare/{gara.json()['id']}/squadre/{squadra.json()['id']}"
        "/revisioni-parametri",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert utente.status_code == 201
    assert cronologia.status_code == 403


@pytest.mark.anyio
async def test_revisione_squadra_rifiuta_nome_di_solispazi(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una revisione invalida non consuma la sequenza della gara."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara squadra"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra originale"},
    )

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}"
        "/revisioni-parametri",
        json={"nome": "   "},
    )

    assert revisione.status_code == 422
    assert (
        await (
            mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.filter
        )(gara_id=gara_id).count()
        == 0
    )
    squadre_effettive = await client_amministratore.get(
        f"/api/gare/{gara_id}/squadre"
    )
    assert squadre_effettive.json()["dati"][0]["nome"] == "Squadra originale"
    revisione_valida = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}"
        "/revisioni-parametri",
        json={"nome": "Squadra modificata"},
    )
    assert revisione_valida.status_code == 201
    assert revisione_valida.json()["sequenza"] == 1


@pytest.mark.anyio
async def test_endpoint_squadre_rifiuta_risorse_inesistenti(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Gli endpoint delle squadre restituiscono 404 per risorse assenti."""
    elenco = await client_amministratore.get("/api/gare/999/squadre")
    creazione = await client_amministratore.post(
        "/api/gare/999/squadre", json={"num": 1, "nome": "Squadra"}
    )
    revisione = await client_amministratore.post(
        "/api/gare/999/squadre/999/revisioni-parametri",
        json={"nome": "Modificata"},
    )
    cronologia = await client_amministratore.get(
        "/api/gare/999/squadre/999/revisioni-parametri"
    )
    assegnazione = await client_amministratore.put(
        "/api/gare/999/squadre/999/inseritori/inesistente"
    )
    rimozione = await client_amministratore.delete(
        "/api/gare/999/squadre/999/inseritori/inesistente"
    )

    assert elenco.status_code == 404
    assert creazione.status_code == 404
    assert revisione.status_code == 404
    assert cronologia.status_code == 404
    assert assegnazione.status_code == 404
    assert rimozione.status_code == 404
    gara_valida = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara squadra assente"}
    )
    revisione_assente = await client_amministratore.post(
        f"/api/gare/{gara_valida.json()['id']}/squadre/999/revisioni-parametri",
        json={"nome": "Squadra inesistente"},
    )
    assert revisione_assente.status_code == 404


@pytest.mark.anyio
async def test_revisione_squadra_rifiuta_numero_e_predecessore_errati(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una revisione squadra invalida non crea eventi né consuma la sequenza."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Squadra non valida"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
    )
    squadra_id = squadra.json()["id"]
    url = f"/api/gare/{gara_id}/squadre/{squadra_id}/revisioni-parametri"

    numero = await client_amministratore.post(url, json={"num": 2})
    assert numero.status_code == 422
    assert (
        await (mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra)
        .filter(gara_id=gara_id)
        .count()
        == 0
    )
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima == 0

    prima = await client_amministratore.post(url, json={"nome": "Prima"})
    assert prima.status_code == 201
    errata = await client_amministratore.post(
        url,
        json={
            "nome": "Seconda",
            "revisione_precedente_tipo": "unaria",
            "revisione_precedente_id": 999,
        },
    )
    incompleta = await client_amministratore.post(
        url,
        json={"nome": "Terza", "revisione_precedente_id": prima.json()["id"]},
    )

    assert errata.status_code == 422
    assert incompleta.status_code == 422
    assert (
        await (mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra)
        .filter(gara_id=gara_id)
        .count()
        == 1
    )
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima == 1


@pytest.mark.anyio
async def test_catena_squadra_unaria_poi_multiaria(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una revisione unaria precede correttamente una multiaria."""
    gara = (
        await client_amministratore.post("/api/gare", json={"nome": "Catena"})
    ).json()
    squadre = [
        (
            await client_amministratore.post(
                f"/api/gare/{gara['id']}/squadre",
                json={"num": numero, "nome": f"S{numero}"},
            )
        ).json()
        for numero in (1, 2)
    ]
    prima = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[0]['id']}/revisioni-parametri",
        json={"nome": "S1 modificata"},
    )
    scambio = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[0]['id']}/revisioni-parametri",
        json={"num": 2},
    )
    assert prima.status_code == 201
    assert scambio.status_code == 201
    cronologia = await client_amministratore.get(
        f"/api/gare/{gara['id']}/squadre/{squadre[0]['id']}/revisioni-parametri"
    )
    assert cronologia.status_code == 200
    multiaria = await (
        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra.filter(
            gara_id=gara["id"]
        )
        .order_by("-id")
        .first()
    )
    assert multiaria is not None
    assert multiaria.revisioni_precedenti_id[0] == prima.json()["id"]
    terza = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[0]['id']}/revisioni-parametri",
        json={"nome": "S1 definitiva"},
    )
    assert terza.status_code == 201
    terza_persistita = await (
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.get(
            id=terza.json()["id"]
        )
    )
    assert terza_persistita.revisione_precedente_tipo == "multiaria"
    assert terza_persistita.revisione_precedente_id == multiaria.id
    assert terza_persistita.sequenza == multiaria.sequenza + 1
    elenco = await client_amministratore.get(f"/api/gare/{gara['id']}/squadre")
    assert elenco.status_code == 200
    dati = {elemento["id"]: elemento for elemento in elenco.json()["dati"]}
    assert set(dati) == {squadra["id"] for squadra in squadre}
    assert dati[squadre[0]["id"]]["nome"] == "S1 definitiva"
    assert dati[squadre[0]["id"]]["num"] == 2
    assert dati[squadre[1]["id"]]["num"] == 1


@pytest.mark.anyio
async def test_catena_squadra_multiaria_poi_unaria(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una revisione unaria successiva prevale su una multiaria."""
    gara = (
        await client_amministratore.post("/api/gare", json={"nome": "Catena"})
    ).json()
    squadre = [
        (
            await client_amministratore.post(
                f"/api/gare/{gara['id']}/squadre",
                json={"num": numero, "nome": f"S{numero}"},
            )
        ).json()
        for numero in (1, 2)
    ]
    scambio = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[0]['id']}/revisioni-parametri",
        json={"num": 2},
    )
    ultima = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[0]['id']}/revisioni-parametri",
        json={"nome": "S1 finale"},
    )
    assert scambio.status_code == 201
    assert ultima.status_code == 201
    unaria = (
        await mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.get(
            id=ultima.json()["id"]
        )
    )
    assert unaria.revisione_precedente_id == scambio.json()["id"]
    terza = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[0]['id']}/revisioni-parametri",
        json={"nome": "S1 definitiva"},
    )
    assert terza.status_code == 201
    terza_persistita = await (
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.get(
            id=terza.json()["id"]
        )
    )
    assert terza_persistita.revisione_precedente_tipo == "unaria"
    assert terza_persistita.revisione_precedente_id == unaria.id
    assert terza_persistita.sequenza == unaria.sequenza + 1
    elenco = await client_amministratore.get(f"/api/gare/{gara['id']}/squadre")
    assert elenco.status_code == 200
    dati = {elemento["id"]: elemento for elemento in elenco.json()["dati"]}
    assert set(dati) == {squadra["id"] for squadra in squadre}
    assert dati[squadre[0]["id"]]["nome"] == "S1 definitiva"
    assert dati[squadre[0]["id"]]["num"] == 2
    assert dati[squadre[1]["id"]]["num"] == 1


@pytest.mark.anyio
async def test_assegnazione_e_rimozione_rifiutano_inseritore_inesistente(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: collections.abc.Callable,
) -> None:
    """Un inseritore inesistente non modifica la squadra."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Assegnazione"}
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre", json={"num": 1, "nome": "S1"}
        )
    ).json()
    percorso = (
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/inseritori/nessuno"
    )
    assert (await client_amministratore.put(percorso)).status_code == 404
    assert (await client_amministratore.delete(percorso)).status_code == 204
    inseritore = await crea_inseritore("inseritore-reale")
    percorso_reale = (
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}"
        f"/inseritori/{inseritore.nome_utente}"
    )
    assert (await client_amministratore.put(percorso_reale)).status_code == 204
    squadra_persistita = await (
        mersenne_backend.persistenza.squadra.Squadra.get(id=squadra["id"])
    ).prefetch_related("inseritori")
    assert inseritore in squadra_persistita.inseritori
    assert (
        await client_amministratore.delete(percorso_reale)
    ).status_code == 204
    squadra_persistita = await (
        mersenne_backend.persistenza.squadra.Squadra.get(id=squadra["id"])
    ).prefetch_related("inseritori")
    assert inseritore not in squadra_persistita.inseritori


@pytest.mark.anyio
async def test_elenco_inseritori_squadra_restituisce_assegnazioni_e_404(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: collections.abc.Callable,
) -> None:
    """L'elenco squadra mostra gli assegnati e segnala squadre assenti."""
    inseritore = await crea_inseritore("inseritore-elenco-squadra")
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara elenco squadra"}
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra elenco"},
        )
    ).json()

    risposta = await client_amministratore.get(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/inseritori"
    )
    assente = await client_amministratore.get(
        f"/api/gare/{gara['id']}/squadre/999/inseritori"
    )

    assert risposta.status_code == 200
    assert [utente["id"] for utente in risposta.json()] == [inseritore.id]
    assert assente.status_code == 404


@pytest.mark.anyio
async def test_assegnazione_squadra_rifiuta_un_account_non_inseritore(
    client_amministratore: httpx.AsyncClient, crea_inseritore: typing.Callable
) -> None:
    """Un account promosso non è assegnabile a una squadra."""
    inseritore = await crea_inseritore("inseritore-ruolo-squadra")
    gara_risposta = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara ruolo squadra"}
    )
    gara_id = gara_risposta.json()["id"]
    squadra_risposta = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra ruolo"}
    )
    squadra_id = squadra_risposta.json()["id"]
    rimozione_iniziale = await client_amministratore.delete(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/inseritori/"
        f"{inseritore.nome_utente}"
    )
    assert rimozione_iniziale.status_code == 204
    cambio = await client_amministratore.patch(
        f"/api/utenti/{inseritore.id}", json={"ruolo": "amministratore"}
    )
    assert cambio.status_code == 200
    risposta = await client_amministratore.put(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/inseritori/"
        f"{inseritore.nome_utente}"
    )

    assert risposta.status_code == 404
    assert not await mersenne_backend.persistenza.squadra.Squadra.filter(
        id=squadra_id, inseritori__id=inseritore.id
    ).exists()


@pytest.mark.anyio
async def test_eliminazione_squadra_filtra_le_letture_autonome(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Le letture autonome escludono gli eventi della squadra eliminata."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Eventi squadra eliminata"}
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra_eliminata = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Da eliminare"},
        )
    ).json()
    squadra_attiva = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre", json={"num": 2, "nome": "Attiva"}
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegne = []
    for squadra in (squadra_eliminata, squadra_attiva):
        consegna = await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
        assert consegna.status_code == 201
        consegne.append(consegna.json())
    jolly = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra_eliminata['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert jolly.status_code == 201
    bonus = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra_eliminata['id']}/bonus-manuali",
        json={"punti": 25},
    )
    assert bonus.status_code == 201
    punto_precedente = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima
    eliminazione = await client_amministratore.delete(
        f"/api/gare/{gara['id']}/squadre/{squadra_eliminata['id']}"
    )
    assert eliminazione.status_code == 201
    for percorso in ("consegne", "jolly", "bonus-manuali"):
        storico = await client_amministratore.post(
            f"/api/gare/{gara['id']}/{percorso}/incrementale",
            json={"punto_finale": {"sequenza": punto_precedente}},
        )
        corrente = await client_amministratore.get(
            f"/api/gare/{gara['id']}/{percorso}"
        )
        assert storico.status_code == 200
        assert corrente.status_code == 200
        assert storico.json()["dati"]
        differenziale = await client_amministratore.post(
            f"/api/gare/{gara['id']}/{percorso}/incrementale",
            json={
                "punto_iniziale": {"sequenza": punto_precedente},
                "punto_finale": {},
            },
        )
        assert differenziale.status_code == 200
        modifiche = differenziale.json()["elementi_modificati"]["dati"]
        identificativo = (
            consegne[0]["id"]
            if percorso == "consegne"
            else jolly.json()["id"]
            if percorso == "jolly"
            else bonus.json()["id"]
        )
        chiave_identificatore = {
            "consegne": "consegna_id",
            "jolly": "jolly_id",
            "bonus-manuali": "bonus_manuale_id",
        }[percorso]
        assert [elemento["identificatore"] for elemento in modifiche] == [
            {chiave_identificatore: identificativo}
        ]
        assert (
            modifiche[0]["valori_precedenti"]["squadra_id"]
            == (squadra_eliminata["id"])
        )
        dati_correnti = corrente.json()["dati"]
        if percorso == "consegne":
            assert [elemento["squadra_id"] for elemento in dati_correnti] == [
                squadra_attiva["id"]
            ]
        else:
            assert dati_correnti == []
    for percorso, identificativo in (
        ("consegne", consegne[0]["id"]),
        ("jolly", jolly.json()["id"]),
        ("bonus-manuali", bonus.json()["id"]),
    ):
        cronologia = await client_amministratore.get(
            f"/api/gare/{gara['id']}/{percorso}/{identificativo}/revisioni"
        )
        assert cronologia.status_code == 200
