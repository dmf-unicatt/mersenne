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

import httpx
import pydantic
import pytest

import mersenne_backend.api.punto_gara

percorso_main = pathlib.Path(__file__).parents[2] / "main.py"
spec = importlib.util.spec_from_file_location("main", percorso_main)
if spec is None or spec.loader is None:
    raise ImportError("Impossibile caricare il modulo principale")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)


def test_punto_gara_rifiuta_tempo_con_formato_non_valido() -> None:
    """Un tempo non conforme al formato API viene rifiutato."""
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.api.punto_gara.PuntoGaraRichiesta(tempo="non valido")


def test_punto_gara_accetta_tempo_gia_convertito() -> None:
    """Un tempo già rappresentato come durata viene conservato."""
    tempo = dt.timedelta(seconds=1)
    punto = mersenne_backend.api.punto_gara.PuntoGaraRichiesta(tempo=tempo)
    assert punto.tempo == tempo


def test_punto_gara_rifiuta_sequenza_negativa() -> None:
    """Una sequenza negativa non rappresenta un punto storico valido."""
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.api.punto_gara.PuntoGaraRichiesta(sequenza=-1)


@pytest.mark.anyio
async def test_viste_aggregate_problemi_accettano_una_proiezione_a_sequenza(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Le viste aggregate dei problemi accettano una proiezione a sequenza."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Proiezione problemi"}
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
    consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 41},
    )
    assert consegna.status_code == 201

    stato = await client_amministratore.post(
        f"/api/gare/{gara['id']}/stato-problemi/incrementale",
        json={
            "punto_iniziale": {"sequenza": 0},
            "punto_finale": {"sequenza": 1},
        },
    )
    stato_corrente = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    contatori = await client_amministratore.post(
        f"/api/gare/{gara['id']}/contatori-problemi/incrementale",
        json={
            "punto_iniziale": {"sequenza": 0},
            "punto_finale": {"sequenza": 2},
        },
    )
    contatori_correnti = await client_amministratore.get(
        f"/api/gare/{gara['id']}/contatori-problemi"
    )
    punteggi = await client_amministratore.post(
        f"/api/gare/{gara['id']}/punteggi-problemi/incrementale",
        json={
            "punto_iniziale": {"sequenza": 0},
            "punto_finale": {"sequenza": 2},
        },
    )
    punteggi_correnti = await client_amministratore.get(
        f"/api/gare/{gara['id']}/punteggi-problemi"
    )
    stato_senza_modifiche = await client_amministratore.post(
        f"/api/gare/{gara['id']}/stato-problemi/incrementale",
        json={
            "punto_iniziale": {"sequenza": 2},
            "punto_finale": {"sequenza": 2},
        },
    )
    contatori_senza_modifiche = await client_amministratore.post(
        f"/api/gare/{gara['id']}/contatori-problemi/incrementale",
        json={
            "punto_iniziale": {"sequenza": 2},
            "punto_finale": {"sequenza": 2},
        },
    )
    punteggi_senza_modifiche = await client_amministratore.post(
        f"/api/gare/{gara['id']}/punteggi-problemi/incrementale",
        json={
            "punto_iniziale": {"sequenza": 2},
            "punto_finale": {"sequenza": 2},
        },
    )

    assert stato.status_code == 200
    assert "punto_corrente" in stato.json()
    assert "punto_corrente" in stato_corrente.json()
    assert stato.json()["dati"][0]["risposte_errate"] == 0
    assert stato_corrente.json()["dati"][0]["risposte_errate"] == 1
    assert contatori.status_code == 200
    assert "punto_corrente" in contatori.json()
    assert "punto_corrente" in contatori_correnti.json()
    assert contatori.json()["dati"][0]["risposte_errate"] == 1
    modifiche_contatori = contatori.json()["elementi_modificati"]["dati"]
    assert len(modifiche_contatori) == 1
    assert modifiche_contatori[0]["identificatore"] == {
        "problema_id": problema["id"]
    }
    assert modifiche_contatori[0]["valori_precedenti"]["risposte_errate"] == 0
    assert contatori_correnti.json()["dati"][0]["risposte_errate"] == 1
    assert punteggi.status_code == 200
    assert "punto_corrente" in punteggi.json()
    assert "punto_corrente" in punteggi_correnti.json()
    assert punteggi.json()["dati"][0]["valore_problema"] == 22
    assert punteggi.json()["elementi_modificati"] == {
        "dati": [
            {
                "identificatore": {"problema_id": problema["id"]},
                "valori_precedenti": {"valore_problema": 20},
            }
        ]
    }
    assert punteggi_correnti.json()["dati"][0]["valore_problema"] == 22
    assert stato_senza_modifiche.json()["elementi_modificati"] == {"dati": []}
    assert contatori_senza_modifiche.json()["elementi_modificati"] == {
        "dati": []
    }
    assert punteggi_senza_modifiche.json()["elementi_modificati"] == {
        "dati": []
    }


@pytest.mark.anyio
async def test_le_letture_di_risorse_accettano_una_proiezione_a_sequenza(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Le risorse principali espongono tutte il POST di proiezione."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Proiezione risorse"}
        )
    ).json()
    await client_amministratore.post(
        f"/api/gare/{gara['id']}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre",
        json={"num": 1, "nome": "Squadra"},
    )
    richiesta = {"punto_finale": {"sequenza": 0}}

    risposte = await asyncio.gather(
        client_amministratore.post(
            f"/api/gare/{gara['id']}/incrementale", json=richiesta
        ),
        client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi/incrementale",
            json=richiesta,
        ),
        client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/incrementale",
            json=richiesta,
        ),
        client_amministratore.post(
            f"/api/gare/{gara['id']}/consegne/incrementale",
            json=richiesta,
        ),
        client_amministratore.post(
            f"/api/gare/{gara['id']}/jolly/incrementale",
            json=richiesta,
        ),
        client_amministratore.post(
            f"/api/gare/{gara['id']}/bonus-manuali/incrementale", json=richiesta
        ),
    )

    assert [risposta.status_code for risposta in risposte] == [
        200,
        200,
        200,
        200,
        200,
        200,
    ]
    assert "punto_corrente" in risposte[0].json()
    assert "dati" in risposte[0].json()
    assert risposte[0].json()["elementi_modificati"] == {}
    for risposta in risposte[1:]:
        assert "punto_corrente" in risposta.json()
        assert "dati" in risposta.json()
        assert risposta.json()["elementi_modificati"] == {}

    risposte_con_punto_iniziale = await asyncio.gather(
        client_amministratore.post(
            f"/api/gare/{gara['id']}/incrementale",
            json={
                "punto_iniziale": {"sequenza": 0},
                "punto_finale": {"sequenza": 0},
            },
        ),
        client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi/incrementale",
            json={
                "punto_iniziale": {"sequenza": 0},
                "punto_finale": {"sequenza": 0},
            },
        ),
        client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/incrementale",
            json={
                "punto_iniziale": {"sequenza": 0},
                "punto_finale": {"sequenza": 0},
            },
        ),
        client_amministratore.post(
            f"/api/gare/{gara['id']}/consegne/incrementale",
            json={
                "punto_iniziale": {"sequenza": 0},
                "punto_finale": {"sequenza": 0},
            },
        ),
        client_amministratore.post(
            f"/api/gare/{gara['id']}/jolly/incrementale",
            json={
                "punto_iniziale": {"sequenza": 0},
                "punto_finale": {"sequenza": 0},
            },
        ),
        client_amministratore.post(
            f"/api/gare/{gara['id']}/bonus-manuali/incrementale",
            json={
                "punto_iniziale": {"sequenza": 0},
                "punto_finale": {"sequenza": 0},
            },
        ),
    )
    assert [
        risposta.status_code for risposta in risposte_con_punto_iniziale
    ] == [200, 200, 200, 200, 200, 200]
    assert [
        risposta.json()["elementi_modificati"]
        for risposta in risposte_con_punto_iniziale
    ] == [{"dati": []}] * 6


@pytest.mark.anyio
async def test_consegne_ricevono_una_sequenza_globale_per_gara(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Assegna sequenze consecutive alle consegne della stessa gara."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara ordinata"}
    )
    gara_id = gara.json()["id"]
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    squadra_uno = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    squadra_due = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 2, "nome": "Squadra 2"},
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    dati = {"problema_id": problema.json()["id"], "risposta_consegnata": 42}

    prima = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_uno.json()['id']}/consegne",
        json=dati,
    )
    seconda = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_due.json()['id']}/consegne",
        json=dati,
    )

    assert prima.status_code == 201
    assert seconda.status_code == 201
    assert prima.json()["sequenza"] == 2
    assert seconda.json()["sequenza"] == 3
