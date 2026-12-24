# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica gli endpoint minimi di gestione delle gare."""

import asyncio
import datetime as dt
import importlib.util
import pathlib
import typing

import pytest
import tortoise
import tortoise.backends.base.client

if typing.TYPE_CHECKING:
    import httpx
    import tortoise.exceptions

import mersenne_backend.api.consegna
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

percorso_main = pathlib.Path(__file__).parents[3] / "main.py"
spec = importlib.util.spec_from_file_location("main", percorso_main)
if spec is None or spec.loader is None:
    raise ImportError("Impossibile caricare il modulo principale")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)


@pytest.mark.anyio
async def test_elimina_problema_crea_revisione_terminalmente(
    client_amministratore: httpx.AsyncClient, client_pubblico: httpx.AsyncClient
) -> None:
    """La seconda eliminazione restituisce 409 senza effetti persistenti."""
    assert (
        await client_amministratore.delete("/api/gare/999/problemi/999")
    ).status_code == 404
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara elimina problema"}
    )
    gara_id = gara.json()["id"]
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"num": 1, "nome": "Problema", "risposta_corretta": 42},
    )
    problema_due = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"num": 2, "nome": "Problema due", "risposta_corretta": 43},
    )
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
    )
    await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    squadra_id = squadra.json()["id"]
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 41},
    )
    jolly = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/jolly",
        json={"problema_id": problema.json()["id"]},
    )
    bonus = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/bonus-manuali",
        json={"punti": 5},
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/sospendi")
    ).status_code == 204
    sequenza_prima = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima
    percorso = f"/api/gare/{gara_id}/problemi/{problema.json()['id']}"
    eliminazione = await client_amministratore.delete(percorso)
    assert eliminazione.status_code == 201
    assert eliminazione.json()["tipo"] == "eliminazione"
    assert eliminazione.json()["sequenza"] == sequenza_prima + 1
    assert (await client_pubblico.delete(percorso)).status_code == 401
    assert (await client_amministratore.delete(percorso)).status_code == 409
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
    problemi_correnti = await client_amministratore.get(
        f"/api/gare/{gara_id}/problemi"
    )
    assert problema.json()["id"] not in {
        elemento["id"] for elemento in problemi_correnti.json()["dati"]
    }
    problemi_storici = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/incrementale",
        json={"punto_finale": {"sequenza": sequenza_prima}},
    )
    assert problema.json()["id"] in {
        elemento["id"] for elemento in problemi_storici.json()["dati"]
    }
    differenziale = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/incrementale",
        json={
            "punto_iniziale": {"sequenza": sequenza_prima},
            "punto_finale": {},
        },
    )
    assert differenziale.status_code == 200
    assert problema.json()["id"] not in {
        elemento["id"] for elemento in differenziale.json()["dati"]
    }
    assert any(
        elemento["identificatore"] == {"problema_id": problema.json()["id"]}
        for elemento in differenziale.json()["elementi_modificati"]["dati"]
    )
    modifica_problema = next(
        elemento
        for elemento in differenziale.json()["elementi_modificati"]["dati"]
        if elemento["identificatore"] == {"problema_id": problema.json()["id"]}
    )
    assert modifica_problema["valori_precedenti"]["nome"] == "Problema"
    assert [
        elemento["identificatore"]
        for elemento in differenziale.json()["elementi_modificati"]["dati"]
    ] == [{"problema_id": problema.json()["id"]}]
    assert (
        await client_amministratore.delete(f"/api/gare/{gara_id}/problemi/999")
    ).status_code == 404
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
            json={"tipo": "modifica", "risposta_consegnata": 42},
        )
    ).status_code == 404
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
            json={"problema_id": problema.json()["id"]},
        )
    ).status_code == 404
    consegna_problema_eliminato = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    assert consegna_problema_eliminato.status_code == 404
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/jolly",
            json={"problema_id": problema.json()["id"]},
        )
    ).status_code == 404
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/riprendi")
    ).status_code == 204
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/termina")
    ).status_code == 204
    sequenza_prima_eliminazione_squadra = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima
    eliminazione_squadra = await client_amministratore.delete(
        f"/api/gare/{gara_id}/squadre/{squadra_id}"
    )
    assert eliminazione_squadra.status_code == 201
    assert eliminazione_squadra.json()["tipo"] == "eliminazione"
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima == sequenza_prima_eliminazione_squadra + 1
    consegna_squadra_eliminata = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={
            "problema_id": problema_due.json()["id"],
            "risposta_consegnata": 43,
        },
    )
    assert consegna_squadra_eliminata.status_code == 404
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/jolly",
            json={"problema_id": problema_due.json()["id"]},
        )
    ).status_code == 404
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/bonus-manuali",
            json={"punti": 5},
        )
    ).status_code == 404
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}/revisioni",
            json={"punti": 10},
        )
    ).status_code == 404


@pytest.mark.anyio
async def test_elimina_problema_dopo_revisione_multiaria(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'eliminazione concatena correttamente una revisione multiaria."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Eliminazione multiaria"}
        )
    ).json()
    problemi = [
        (
            await client_amministratore.post(
                f"/api/gare/{gara['id']}/problemi",
                json={
                    "num": numero,
                    "nome": f"P{numero}",
                    "risposta_corretta": numero,
                },
            )
        ).json()
        for numero in (1, 2)
    ]
    revisione = await client_amministratore.post(
        f"/api/gare/{gara['id']}/problemi/{problemi[0]['id']}/revisioni-parametri",
        json={"num": 2},
    )
    assert revisione.status_code == 201
    eliminazione = await client_amministratore.delete(
        f"/api/gare/{gara['id']}/problemi/{problemi[0]['id']}"
    )
    assert eliminazione.status_code == 201
    assert eliminazione.json()["revisione_precedente_tipo"] == "multiaria"
    assert (
        eliminazione.json()["revisione_precedente_id"] == revisione.json()["id"]
    )


@pytest.mark.anyio
async def test_amministratore_crea_problema_e_lettura_pubblica(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Crea un problema e ne espone il testo senza la risposta corretta."""
    creazione_gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara con problemi"}
    )
    gara_id = creazione_gara.json()["id"]

    creazione_problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 1234},
    )

    assert creazione_problema.status_code == 201
    assert creazione_problema.json()["num"] == 1
    assert creazione_problema.json()["nome"] == "Problema 1"
    assert "risposta_corretta" not in creazione_problema.json()

    secondo_problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 2", "risposta_corretta": 5678},
    )

    assert secondo_problema.status_code == 201
    assert secondo_problema.json()["num"] == 2

    elenco = await client_amministratore.get(f"/api/gare/{gara_id}/problemi")

    assert elenco.status_code == 200
    assert "punto_corrente" in elenco.json()
    assert elenco.json()["dati"][0]["num"] == 1
    assert elenco.json()["dati"][0]["nome"] == "Problema 1"
    assert "risposta_corretta" not in elenco.json()["dati"][0]


@pytest.mark.anyio
async def test_contatori_problema_leggibili_dall_api(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Espone i contatori aggregati e distinti per squadra."""
    gara = await client_amministratore.post(
        "/api/gare",
        json={
            "nome": "Gara contatori",
            "criterio_assegnazione_premi": (
                "migliore_risposta_esclusa_prima_classificata"
            ),
        },
    )
    gara_id = gara.json()["id"]
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    squadre = []
    for numero in (1, 2):
        squadra = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": numero, "nome": f"Squadra {numero}"},
        )
        squadre.append(squadra.json()["id"])
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema contatori", "risposta_corretta": 42},
    )
    problema_id = problema.json()["id"]
    jolly = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadre[0]}/jolly",
        json={"problema_id": problema_id},
    )
    assert jolly.status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/fine-inserimenti-jolly"
        )
    ).status_code == 204

    for squadra_id, risposta in (
        (squadre[0], 41),
        (squadre[0], 42),
        (squadre[1], 42),
    ):
        consegna = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={"problema_id": problema_id, "risposta_consegnata": risposta},
        )
        assert consegna.status_code == 201

    contatori = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )

    assert contatori.status_code == 200
    assert contatori.json()["dati"][0]["risposte_corrette"] == 2
    assert contatori.json()["dati"][0]["risposte_errate"] == 1
    assert contatori.json()["dati"][0]["valore_iniziale"] == 20
    assert (
        contatori.json()["dati"][0]["incremento_punti_per_risposte_errate"] == 2
    )
    assert contatori.json()["dati"][0]["crescita_punti_per_tempo"] == 0
    assert contatori.json()["dati"][0]["per_squadra"][str(squadre[0])] == {
        "risposte_corrette": 1,
        "risposte_errate": 1,
        "punti_problema": 44,
        "penalita_punti_per_risposte_errate": -20,
        "bonus_punti_per_ordine_risposte_corrette": 40,
        "sequenza_prima_risposta_corretta": 6,
        "ha_jolly": True,
        "jolly_utilizzato": True,
        "punteggio_per_premio": 84,
    }


@pytest.mark.anyio
async def test_classifica_applica_la_crescita_temporale_del_problema(
    client_amministratore: httpx.AsyncClient,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
) -> None:
    """La classifica usa il valore maturato nella fase di crescita corrente."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara temporale"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(hours=3),
    )
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 42,
            "tempo_gara_millisecondi": 120_000,
        },
    )
    assert revisione.status_code == 201

    classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )

    assert classifica.status_code == 200
    assert classifica.json()["dati"][0]["punti_problemi"] == 120


@pytest.mark.anyio
async def test_amministratore_storicizza_i_parametri_del_problema(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una nuova risposta corretta è registrata con una sequenza propria."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara parametro"}
    )
    gara_id = gara.json()["id"]
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 41},
    )

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={
            "nome": "Problema aggiornato",
            "risposta_corretta": 42,
            "valore_iniziale": 25,
        },
    )

    assert revisione.status_code == 201
    assert revisione.json()["risposta_corretta"] == 42
    assert revisione.json()["valore_iniziale"] == 25
    assert revisione.json()["tipo"] == "modifica"
    assert revisione.json()["sequenza"] == 1
    sostituzione = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"nome": "Problema sostituito"},
    )
    assert sostituzione.status_code == 201
    assert (
        sostituzione.json()["revisione_precedente_id"] == revisione.json()["id"]
    )
    assert sostituzione.json()["revisione_precedente_tipo"] == "unaria"
    invalida = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"revisione_precedente_id": 999999},
    )
    assert invalida.status_code == 422
    solo_tipo = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"revisione_precedente_tipo": "unaria"},
    )
    assert solo_tipo.status_code == 422
    problemi = await client_amministratore.get(f"/api/gare/{gara_id}/problemi")
    assert problemi.json()["dati"][0]["nome"] == "Problema sostituito"
    assert problemi.json()["dati"][0]["valore_iniziale"] == 25


@pytest.mark.anyio
async def test_amministratore_legge_la_cronologia_dei_parametri_del_problema(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'amministratore può leggere le revisioni ordinate del problema."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara cronologia"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara.json()['id']}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 41},
    )
    problema_id = problema.json()["id"]
    await client_amministratore.post(
        f"/api/gare/{gara.json()['id']}/problemi/{problema_id}/"
        "revisioni-parametri",
        json={"risposta_corretta": 42},
    )

    cronologia = await client_amministratore.get(
        f"/api/gare/{gara.json()['id']}/problemi/{problema_id}/"
        "revisioni-parametri"
    )

    assert cronologia.status_code == 200
    assert len(cronologia.json()) == 1
    assert cronologia.json()[0]["risposta_corretta"] == 42


@pytest.mark.anyio
async def test_revisioni_parametri_problema_non_condividono_la_sequenza(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La stessa gara non può avere due revisioni con la stessa sequenza."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara sequenza"}
    )
    gara_id = gara.json()["id"]
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 41},
    )
    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"risposta_corretta": 42},
    )
    modello = await (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema
    ).get(id=revisione.json()["id"])
    problema_modello = await modello.problema
    inseritore = await modello.inseritore

    with pytest.raises(ValueError, match="sequenza richiesta"):
        await (
            mersenne_backend.persistenza.problema.RevisioneUnariaProblema
        ).crea_importato(
            avvenuto_il=dt.datetime.now(dt.UTC),
            gara_id=gara_id,
            problema_id=problema_modello.id,
            inseritore_id=inseritore.id,
            risposta_corretta=43,
            sequenza=modello.sequenza,
        )


@pytest.mark.anyio
async def test_revisione_problema_invalida_annulla_revisione_e_sequenza(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una revisione invalida annulla anche la sequenza assegnata."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara rollback"}
    )
    gara_id = gara.json()["id"]
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )

    # alias-riferimento-qualificato-consentito
    proietta_problemi = mersenne_backend.persistenza.problema.proietta_problemi
    numero_chiamate = 0

    async def proiezione_invalida(
        gara_id: int,
        punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
        connessione: tortoise.backends.base.client.BaseDBAsyncClient
        | None = None,
    ) -> list[mersenne_backend.dominio.problema.Problema]:
        nonlocal numero_chiamate
        numero_chiamate += 1
        if numero_chiamate == 1:
            return await proietta_problemi(
                gara_id, punto_proiezione, connessione=connessione
            )
        raise ValueError("Configurazione del problema non valida")

    monkeypatch.setattr(
        mersenne_backend.persistenza.problema,
        "proietta_problemi",
        proiezione_invalida,
    )
    revisione_invalida = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"nome": "Problema revisionato"},
    )

    assert revisione_invalida.status_code == 422
    assert (
        await (
            mersenne_backend.persistenza.problema.RevisioneUnariaProblema.filter
        )(gara_id=gara_id).count()
        == 0
    )

    monkeypatch.undo()
    revisione_valida = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"nome": "Problema revisionato"},
    )
    assert revisione_valida.status_code == 201
    assert revisione_valida.json()["sequenza"] == 1


@pytest.mark.anyio
async def test_revisione_problema_rifiuta_nome_di_solispazi(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Un nome privo di caratteri non modifica il problema né la sequenza."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara nome"}
    )
    gara_id = gara.json()["id"]
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema originale", "risposta_corretta": 42},
    )

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"nome": "   "},
    )

    assert revisione.status_code == 422
    assert (
        await (
            mersenne_backend.persistenza.problema.RevisioneUnariaProblema.filter
        )(gara_id=gara_id).count()
    ) == 0
    problemi_effettivi = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara_id,
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara_id, None
            ),
        )
    )
    assert problemi_effettivi[0].nome == "Problema originale"

    revisione_valida = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"nome": "Problema modificato"},
    )
    assert revisione_valida.status_code == 201
    assert revisione_valida.json()["sequenza"] == 1


@pytest.mark.anyio
async def test_contatori_problema_sono_pubblici(
    client_amministratore: httpx.AsyncClient, client_pubblico: httpx.AsyncClient
) -> None:
    """I contatori di un problema sono leggibili senza autenticazione."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara pubblica"}
    )
    gara_id = gara.json()["id"]
    await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    contatori = await client_pubblico.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )

    assert contatori.status_code == 200
    assert contatori.json()["dati"][0]["risposte_corrette"] == 0


@pytest.mark.anyio
async def test_revisioni_problema_concorrenti_non_condividono_la_sequenza(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Richieste concorrenti ricevono sequenze diverse e consecutive."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara concorrente"}
    )
    gara_id = gara.json()["id"]
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    url = (
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri"
    )
    risposte = await asyncio.gather(
        client_amministratore.post(url, json={"risposta_corretta": 41}),
        client_amministratore.post(url, json={"risposta_corretta": 42}),
    )

    assert [risposta.status_code for risposta in risposte] == [201, 201]
    assert sorted(risposta.json()["sequenza"] for risposta in risposte) == [
        1,
        2,
    ]


@pytest.mark.anyio
async def test_endpoint_problemi_rifiuta_risorse_inesistenti(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Gli endpoint dei problemi restituiscono 404 per risorse assenti."""
    elenco = await client_amministratore.get("/api/gare/999/problemi")
    creazione = await client_amministratore.post(
        "/api/gare/999/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    revisione = await client_amministratore.post(
        "/api/gare/999/problemi/999/revisioni-parametri",
        json={"nome": "Modificato"},
    )
    cronologia = await client_amministratore.get(
        "/api/gare/999/problemi/999/revisioni-parametri"
    )

    assert elenco.status_code == 404
    assert creazione.status_code == 404
    assert revisione.status_code == 404
    assert cronologia.status_code == 404
    gara_valida = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara problema assente"}
    )
    revisione_assente = await client_amministratore.post(
        f"/api/gare/{gara_valida.json()['id']}/problemi/999/revisioni-parametri",
        json={"nome": "Problema inesistente"},
    )
    assert revisione_assente.status_code == 404


@pytest.mark.anyio
async def test_revisione_problema_rifiuta_numero_e_predecessore_errati(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una revisione invalida non crea eventi né consuma la sequenza."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Problema non valido"}
    )
    gara_id = gara.json()["id"]
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    problema_id = problema.json()["id"]
    url = f"/api/gare/{gara_id}/problemi/{problema_id}/revisioni-parametri"

    numero = await client_amministratore.post(url, json={"num": 2})
    assert numero.status_code == 422
    assert (
        await (mersenne_backend.persistenza.problema.RevisioneUnariaProblema)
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
        await (mersenne_backend.persistenza.problema.RevisioneUnariaProblema)
        .filter(gara_id=gara_id)
        .count()
        == 1
    )
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima == 1
