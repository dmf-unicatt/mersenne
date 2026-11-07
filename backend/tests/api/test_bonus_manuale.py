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

import httpx
import pytest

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

percorso_main = pathlib.Path(__file__).parents[2] / "main.py"
spec = importlib.util.spec_from_file_location("main", percorso_main)
if spec is None or spec.loader is None:
    raise ImportError("Impossibile caricare il modulo principale")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)


@pytest.mark.anyio
async def test_solo_amministratore_inserisce_bonus_manuale(
    client_amministratore: httpx.AsyncClient,
    client_pubblico: httpx.AsyncClient,
    crea_client_inseritore: typing.Callable[
        ..., typing.Awaitable[httpx.AsyncClient]
    ],
) -> None:
    """Riserva all'amministratore l'inserimento dei bonus manuali."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara bonus manuale"}
    )
    gara_id = gara.json()["id"]
    assert await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    squadra_id = squadra.json()["id"]

    bonus = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/bonus-manuali",
        json={"punti": -75},
    )
    assert bonus.status_code == 201
    assert bonus.json()["punti"] == -75
    elenco = await client_amministratore.get(
        f"/api/gare/{gara_id}/bonus-manuali"
    )
    assert elenco.status_code == 200
    assert elenco.json()["dati"][0]["sequenza"] == bonus.json()["sequenza"]
    elenco_pubblico = await client_pubblico.get(
        f"/api/gare/{gara_id}/bonus-manuali"
    )
    cronologia_pubblica = await client_pubblico.get(
        f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}/revisioni"
    )
    assert elenco_pubblico.status_code == 200
    assert elenco_pubblico.json()["dati"][0]["inseritore_id"] is None
    assert cronologia_pubblica.status_code == 200
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/termina")
    ).status_code == 204
    nuovo_bonus = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/bonus-manuali",
        json={"punti": -25},
    )
    assert nuovo_bonus.status_code == 201
    assert nuovo_bonus.json()["punti"] == -25
    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}/revisioni",
        json={"punti": -50},
    )
    assert revisione.status_code == 201
    assert revisione.json()["punti"] == -50
    assert revisione.json()["tempo_gara"] == bonus.json()["tempo_gara"]
    prima_revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/bonus-manuali/incrementale",
        json={"punto_finale": {"sequenza": bonus.json()["sequenza"]}},
    )
    assert prima_revisione.status_code == 200
    assert [
        elemento["punti"] for elemento in prima_revisione.json()["dati"]
    ] == [-75]
    elenco_revisionato = await client_amministratore.get(
        f"/api/gare/{gara_id}/bonus-manuali"
    )
    assert {
        elemento["punti"] for elemento in elenco_revisionato.json()["dati"]
    } == {-50, -25}
    dopo_revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/bonus-manuali/incrementale",
        json={"punto_finale": {"sequenza": revisione.json()["sequenza"]}},
    )
    assert dopo_revisione.status_code == 200
    assert sorted(
        elemento["punti"] for elemento in dopo_revisione.json()["dati"]
    ) == [-50, -25]
    eliminazione = await client_amministratore.delete(
        f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}"
    )
    assert eliminazione.status_code == 204
    eliminazione_nuovo = await client_amministratore.delete(
        f"/api/gare/{gara_id}/bonus-manuali/{nuovo_bonus.json()['id']}"
    )
    assert eliminazione_nuovo.status_code == 204
    assert (
        await client_amministratore.get(f"/api/gare/{gara_id}/bonus-manuali")
    ).json()["dati"] == []
    cronologia = await client_amministratore.get(
        f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}/revisioni"
    )
    assert cronologia.status_code == 200
    assert [revisione["tipo"] for revisione in cronologia.json()] == [
        "modifica",
        "eliminazione",
    ]
    revisione_modello = await (
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.get(
            id=revisione.json()["id"]
        )
    )
    eliminazione_modello = await (
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.filter(
            bonus_id=bonus.json()["id"], tipo="eliminazione"
        )
        .order_by("-sequenza")
        .first()
    )
    assert eliminazione_modello is not None
    assert (
        typing.cast(
            "int | None",
            eliminazione_modello.__dict__["revisione_precedente_id"],
        )
        == revisione_modello.id
    )
    sequenza_prima_rifiuti = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima
    revisione_dopo_eliminazione_nuovo = await client_amministratore.post(
        f"/api/gare/{gara_id}/bonus-manuali/{nuovo_bonus.json()['id']}/revisioni",
        json={"punti": -40},
    )
    assert revisione_dopo_eliminazione_nuovo.status_code == 404
    seconda_eliminazione = await client_amministratore.delete(
        f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}"
    )
    assert seconda_eliminazione.status_code == 409
    revisione_dopo_eliminazione = await client_amministratore.post(
        f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}/revisioni",
        json={"punti": -40},
    )
    assert revisione_dopo_eliminazione.status_code == 404
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima == sequenza_prima_rifiuti
    classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    assert classifica.json()["dati"][0]["bonus_manuali"] == 0

    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    await mersenne_backend.api.utente.crea_utente(
        mersenne_backend.api.utente.UtenteCreazione(
            nome_utente="inseritore-bonus", password="password"
        ),
        amministratore,
    )
    inseritore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="inseritore-bonus"
    )
    inseritore_client = await crea_client_inseritore(inseritore)
    negato = await inseritore_client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/bonus-manuali",
        json={"punti": -50},
    )
    assert negato.status_code == 403
    revisione_negata = await inseritore_client.post(
        f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}/revisioni",
        json={"punti": -25},
    )
    assert revisione_negata.status_code == 403
    eliminazione_negata = await inseritore_client.delete(
        f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}"
    )
    assert eliminazione_negata.status_code == 403


@pytest.mark.anyio
async def test_bonus_manuale_rifiuta_risorse_e_tempo_non_validi(
    client_amministratore: httpx.AsyncClient, client_pubblico: httpx.AsyncClient
) -> None:
    """I bonus manuali verificano risorse, avvio e tempo delle revisioni."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Bonus validazioni"}
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    gara_inesistente = await client_amministratore.post(
        "/api/gare/999999/squadre/999999/bonus-manuali", json={"punti": 5}
    )
    squadra_inesistente = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/999999/bonus-manuali",
        json={"punti": 5},
    )
    assert gara_inesistente.status_code == 404
    assert squadra_inesistente.status_code == 404
    prima_dell_avvio = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/bonus-manuali",
        json={"punti": 5},
    )
    assert prima_dell_avvio.status_code == 409
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    bonus = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/bonus-manuali",
        json={"punti": 5},
    )
    assert bonus.status_code == 201
    bonus_id = bonus.json()["id"]
    revisione_inesistente = await client_amministratore.post(
        f"/api/gare/{gara['id']}/bonus-manuali/999999/revisioni",
        json={"punti": 7},
    )
    revisione_gara_inesistente = await client_amministratore.post(
        "/api/gare/999999/bonus-manuali/999999/revisioni", json={"punti": 7}
    )
    assert revisione_inesistente.status_code == 404
    assert revisione_gara_inesistente.status_code == 404
    revisione_futura = await client_amministratore.post(
        f"/api/gare/{gara['id']}/bonus-manuali/{bonus_id}/revisioni",
        json={"punti": 7, "tempo_gara_millisecondi": 86_400_000},
    )
    assert revisione_futura.status_code == 422
    sequenza = await (
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    )
    assert sequenza.ultima == bonus.json()["sequenza"]
    cronologia_inesistente = await client_pubblico.get(
        f"/api/gare/{gara['id']}/bonus-manuali/999999/revisioni"
    )
    elenco_inesistente = await client_pubblico.get(
        "/api/gare/999999/bonus-manuali"
    )
    assert cronologia_inesistente.status_code == 404
    assert elenco_inesistente.status_code == 404
    eliminazione_gara_inesistente = await client_amministratore.delete(
        "/api/gare/999999/bonus-manuali/999999"
    )
    eliminazione_bonus_inesistente = await client_amministratore.delete(
        f"/api/gare/{gara['id']}/bonus-manuali/999999"
    )
    assert eliminazione_gara_inesistente.status_code == 404
    assert eliminazione_bonus_inesistente.status_code == 404


@pytest.mark.anyio
async def test_revisione_parametri_gara_modifica_bonus_ordinati(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il parametro dei bonus ordinati è persistito e revisionabile."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara bonus"}
    )
    gara_id = gara.json()["id"]
    assert gara.json()["bonus_punti_per_ordine_risposte_corrette"] == [
        20,
        15,
        10,
        5,
        3,
    ]

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"bonus_punti_per_ordine_risposte_corrette": [12, 8, 4]},
    )

    assert revisione.status_code == 201
    assert revisione.json()["bonus_punti_per_ordine_risposte_corrette"] == [
        12,
        8,
        4,
    ]
    gare = await client_amministratore.get("/api/gare")
    assert gare.json()[0]["bonus_punti_per_ordine_risposte_corrette"] == [
        12,
        8,
        4,
    ]


@pytest.mark.anyio
async def test_revisione_parametri_gara_modifica_superbonus(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il superbonus è persistito e modificabile tramite revisione."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara superbonus"}
    )
    gara_id = gara.json()["id"]
    assert gara.json()["bonus_punti_per_soluzione_completa"] == [
        50,
        40,
        30,
        20,
        10,
    ]

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"bonus_punti_per_soluzione_completa": [60, 45]},
    )

    assert revisione.status_code == 201
    gare = await client_amministratore.get("/api/gare")
    assert gare.json()[0]["bonus_punti_per_soluzione_completa"] == [60, 45]

    revisione_altra_gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Altra gara"}
    )
    revisione_altra = await client_amministratore.post(
        f"/api/gare/{revisione_altra_gara.json()['id']}/revisioni-parametri",
        json={"blocco_incremento_punti_problema_dopo_soluzioni_corrette": 3},
    )
    risposta = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            "blocco_incremento_punti_problema_dopo_soluzioni_corrette": 3,
            "revisione_precedente_id": revisione_altra.json()["id"],
        },
    )

    assert risposta.status_code == 404


@pytest.mark.anyio
async def test_eliminazione_consegna_rimuove_superbonus(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'eliminazione di una consegna rimuove il superbonus derivato."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara eliminazione"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    assert (
        classifica.json()["dati"][0]["bonus_punti_per_soluzione_completa"] == 50
    )

    eliminazione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )
    assert eliminazione.status_code == 201
    classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    assert (
        classifica.json()["dati"][0]["bonus_punti_per_soluzione_completa"] == 0
    )


@pytest.mark.anyio
async def test_revisione_consegna_ricalcola_bonus_ordinato(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una revisione che cambia l'esito aggiorna l'ordine dei bonus."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara bonus revisioni"}
    )
    gara_id = gara.json()["id"]
    squadra_uno = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    squadra_due = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 2, "nome": "Squadra 2"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    consegna_uno = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_uno.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_due.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )

    prima_classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    prima_righe = {
        riga["squadra_id"]: riga for riga in prima_classifica.json()["dati"]
    }
    assert (
        prima_righe[squadra_uno.json()["id"]][
            "bonus_punti_per_ordine_risposte_corrette"
        ]
        == 20
    )
    assert (
        prima_righe[squadra_due.json()["id"]][
            "bonus_punti_per_ordine_risposte_corrette"
        ]
        == 15
    )

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna_uno.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 41},
    )
    assert revisione.status_code == 201

    seconda_classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    seconda_righe = {
        riga["squadra_id"]: riga for riga in seconda_classifica.json()["dati"]
    }
    assert (
        seconda_righe[squadra_uno.json()["id"]][
            "bonus_punti_per_ordine_risposte_corrette"
        ]
        == 0
    )
    assert (
        seconda_righe[squadra_due.json()["id"]][
            "bonus_punti_per_ordine_risposte_corrette"
        ]
        == 20
    )


@pytest.mark.anyio
async def test_revisione_tempo_consegna_ricalcola_bonus_ordinato(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'ordine dei bonus segue il tempo modificato della consegna."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara tempi bonus"}
    )
    gara_id = gara.json()["id"]
    squadra_uno = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    squadra_due = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 2, "nome": "Squadra 2"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(minutes=2),
        sequenza=1,
    )
    consegna_uno = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_uno.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_due.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna_uno.json()['id']}/revisioni",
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
    righe = {riga["squadra_id"]: riga for riga in classifica.json()["dati"]}
    assert (
        righe[squadra_uno.json()["id"]][
            "bonus_punti_per_ordine_risposte_corrette"
        ]
        == 20
    )
    assert (
        righe[squadra_due.json()["id"]][
            "bonus_punti_per_ordine_risposte_corrette"
        ]
        == 15
    )


@pytest.mark.anyio
async def test_revisione_tempo_ricalcola_superbonus(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il superbonus segue il tempo modificato dell'ultimo problema."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara tempi superbonus"}
    )
    gara_id = gara.json()["id"]
    squadra_uno = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    squadra_due = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 2, "nome": "Squadra 2"}
    )
    problemi = [
        await client_amministratore.post(
            f"/api/gare/{gara_id}/problemi",
            json={"nome": f"Problema {numero}", "risposta_corretta": 42},
        )
        for numero in (1, 2)
    ]
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(minutes=2),
        sequenza=1,
    )
    consegne: dict[int, httpx.Response] = {}
    for squadra in (squadra_uno, squadra_due):
        for problema in problemi:
            consegne[
                squadra.json()["id"] * 10 + problema.json()["id"]
            ] = await client_amministratore.post(
                f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
                json={
                    "problema_id": problema.json()["id"],
                    "risposta_consegnata": 42,
                },
            )

    consegna_finale_uno = consegne[
        squadra_uno.json()["id"] * 10 + problemi[1].json()["id"]
    ]
    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/"
        f"{consegna_finale_uno.json()['id']}"
        "/revisioni",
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
    righe = {riga["squadra_id"]: riga for riga in classifica.json()["dati"]}
    assert (
        righe[squadra_uno.json()["id"]]["bonus_punti_per_soluzione_completa"]
        == 50
    )
    assert (
        righe[squadra_due.json()["id"]]["bonus_punti_per_soluzione_completa"]
        == 40
    )
