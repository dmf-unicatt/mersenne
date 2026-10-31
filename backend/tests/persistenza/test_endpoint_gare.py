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

import httpx
import pytest
import tortoise.backends.base.client
import tortoise.exceptions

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


@pytest.fixture
async def client(database: None) -> typing.AsyncGenerator[httpx.AsyncClient]:
    """Restituisce un client HTTP per l'applicazione."""
    del database
    await mersenne_backend.persistenza.utente.crea_amministratore_se_mancante(
        main.impostazioni.ADMIN_PASSWORD
    )
    transport = httpx.ASGITransport(app=main.app)
    token = mersenne_backend.persistenza.utente.crea_token(
        "admin", main.impostazioni.ADMIN_PASSWORD, 3600
    )
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    ) as c:
        yield c


@pytest.mark.anyio
async def test_crea_e_elenca_gara(client: httpx.AsyncClient) -> None:
    """Una gara creata compare nell'elenco delle gare."""
    creazione = await client.post("/api/gare", json={"nome": "Finale"})

    assert creazione.status_code == 201
    gara = creazione.json()
    assert gara["nome"] == "Finale"
    assert gara["durata_secondi"] == 7200
    assert gara["blocco_incremento_punti_problema_dopo_soluzioni_corrette"] == 2
    assert (
        gara[
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette"
        ]
        == 1
    )
    assert (
        gara["max_risposte_errate_per_squadra_per_incremento_punti_problema"]
        == 1
    )
    assert gara["incremento_punti_problema_per_risposta_errata"] == 2
    assert gara["penalita_punti_squadra_per_risposta_errata"] == 10
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.filter(
            gara_id=gara["id"]
        ).count()
        == 1
    )


@pytest.mark.anyio
async def test_durata_crescita_non_supera_la_durata_della_gara(
    client: httpx.AsyncClient,
) -> None:
    """Creazione e revisione rifiutano una crescita più lunga della gara."""
    creazione = await client.post(
        "/api/gare",
        json={
            "nome": "Gara durata non valida",
            "durata_secondi": 60,
            "durata_crescita_secondi": 61,
        },
    )
    assert creazione.status_code == 422

    gara = await client.post("/api/gare", json={"nome": "Gara durata valida"})
    revisione = await client.post(
        f"/api/gare/{gara.json()['id']}/revisioni-parametri",
        json={"durata_secondi": 60, "durata_crescita_secondi": 61},
    )

    assert revisione.status_code == 422


@pytest.mark.anyio
async def test_leggi_gara_restituisce_la_configurazione_effettiva(
    client: httpx.AsyncClient,
) -> None:
    """La lettura singola restituisce la configurazione revisionata."""
    creazione = await client.post(
        "/api/gare",
        json={
            "nome": "Gara da leggere",
            "durata_secondi": 7200,
            "durata_crescita_secondi": 6000,
        },
    )
    gara = creazione.json()
    revisione = await client.post(
        f"/api/gare/{gara['id']}/revisioni-parametri",
        json={"durata_secondi": 900, "durata_crescita_secondi": 600},
    )

    assert revisione.status_code == 201
    risposta = await client.get(f"/api/gare/{gara['id']}")

    assert risposta.status_code == 200
    assert risposta.json()["dati"]["id"] == gara["id"]
    assert risposta.json()["dati"]["nome"] == "Gara da leggere"
    assert risposta.json()["dati"]["durata_secondi"] == 900


@pytest.mark.anyio
async def test_leggi_gara_inesistente_restituisce_not_found(
    client: httpx.AsyncClient,
) -> None:
    """La lettura singola rifiuta un identificativo inesistente."""
    risposta = await client.get("/api/gare/999999")

    assert risposta.status_code == 404


@pytest.mark.anyio
async def test_reset_gara_cancella_eventi_e_stato_temporale(
    client: httpx.AsyncClient,
) -> None:
    """Il reset amministrativo cancella gli eventi in modo distruttivo."""
    gara = (
        await client.post("/api/gare", json={"nome": "Gara da resettare"})
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()

    assert (
        await client.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegna = await client.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 41},
    )
    assert consegna.status_code == 201

    reset = await client.post(f"/api/gare/{gara['id']}/reset")

    assert reset.status_code == 204
    assert not await mersenne_backend.persistenza.consegna.Consegna.filter(
        gara_id=gara["id"]
    ).exists()
    assert not await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara["id"]
    ).exists()
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima == 0
    stato = await client.get(f"/api/gare/{gara['id']}/stato")
    assert stato.json()["iniziata"] is False


@pytest.mark.anyio
async def test_reset_gara_richiede_amministratore(
    client: httpx.AsyncClient,
) -> None:
    """Solo l'amministratore può eseguire il reset distruttivo."""
    gara = (
        await client.post("/api/gare", json={"nome": "Gara protetta"})
    ).json()
    trasporto = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(
        transport=trasporto,
        base_url="http://test",
    ) as client_pubblico:
        reset = await client_pubblico.post(f"/api/gare/{gara['id']}/reset")

    assert reset.status_code == 401


@pytest.mark.anyio
async def test_elimina_gara_cancella_gara_e_dati_associati(
    client: httpx.AsyncClient,
) -> None:
    """La cancellazione amministrativa elimina la gara e i dati associati."""
    gara = (
        await client.post(
            "/api/gare",
            json={"nome": "Gara da cancellare"},
        )
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()

    eliminazione = await client.delete(f"/api/gare/{gara['id']}")

    assert eliminazione.status_code == 204
    assert not await mersenne_backend.persistenza.gara.Gara.filter(
        id=gara["id"]
    ).exists()
    assert not await mersenne_backend.persistenza.problema.Problema.filter(
        id=problema["id"]
    ).exists()
    lettura = await client.get(f"/api/gare/{gara['id']}")
    assert lettura.status_code == 404


@pytest.mark.anyio
async def test_elimina_gara_richiede_amministratore(
    client: httpx.AsyncClient,
) -> None:
    """Solo l'amministratore può cancellare definitivamente una gara."""
    gara = (
        await client.post(
            "/api/gare",
            json={"nome": "Gara protetta"},
        )
    ).json()
    trasporto = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(
        transport=trasporto,
        base_url="http://test",
    ) as client_pubblico:
        eliminazione = await client_pubblico.delete(f"/api/gare/{gara['id']}")

    assert eliminazione.status_code == 401


@pytest.mark.anyio
async def test_amministratore_inserisce_e_chiude_i_jolly(
    client: httpx.AsyncClient,
) -> None:
    """L'amministratore può chiudere e poi correggere gli inserimenti."""
    gara = (await client.post("/api/gare", json={"nome": "Gara jolly"})).json()
    gara_id = gara["id"]
    problema = (
        await client.post(
            f"/api/gare/{gara_id}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    secondo_problema = (
        await client.post(
            f"/api/gare/{gara_id}/problemi",
            json={"nome": "Secondo problema", "risposta_corretta": 43},
        )
    ).json()
    squadra_uno = (
        await client.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": 1, "nome": "Uno"},
        )
    ).json()
    squadra_due = (
        await client.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": 2, "nome": "Due"},
        )
    ).json()
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204

    jolly = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_uno['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert jolly.status_code == 201
    assert jolly.json()["problema_id"] == problema["id"]
    elenco_jolly = await client.get(f"/api/gare/{gara_id}/jolly")
    assert elenco_jolly.status_code == 200
    assert [
        jolly_risposta["id"] for jolly_risposta in elenco_jolly.json()["dati"]
    ] == [jolly.json()["id"]]
    trasporto = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(
        transport=trasporto,
        base_url="http://test",
    ) as client_pubblico:
        elenco_jolly_pubblico = await client_pubblico.get(
            f"/api/gare/{gara_id}/jolly"
        )
    assert elenco_jolly_pubblico.status_code == 200
    assert elenco_jolly_pubblico.json()["dati"] == []

    chiusura = await client.post(f"/api/gare/{gara_id}/fine-inserimenti-jolly")
    assert chiusura.status_code == 204
    assert await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id,
        amministratore_id=1,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
    ).exists()

    jolly_amministratore = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_due['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert jolly_amministratore.status_code == 201

    revisione = await client.post(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
        json={
            "problema_id": secondo_problema["id"],
            "tempo_gara_millisecondi": 0,
        },
    )
    assert revisione.status_code == 201
    assert revisione.json()["jolly_id"] == jolly.json()["id"]
    elenco_revisionato = await client.get(f"/api/gare/{gara_id}/jolly")
    assert elenco_revisionato.status_code == 200
    jolly_revisionato = next(
        jolly_risposta
        for jolly_risposta in elenco_revisionato.json()["dati"]
        if jolly_risposta["id"] == jolly.json()["id"]
    )
    assert jolly_revisionato["problema_id"] == secondo_problema["id"]
    assert jolly_revisionato["tempo_gara"] == "PT0S"
    cronologia = await client.get(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni"
    )
    assert cronologia.status_code == 200
    assert cronologia.json()[0]["inseritore_id"] == 1
    async with httpx.AsyncClient(
        transport=trasporto,
        base_url="http://test",
    ) as client_pubblico:
        cronologia_pubblica = await client_pubblico.get(
            f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni"
        )
    assert cronologia_pubblica.status_code == 200
    assert cronologia_pubblica.json()[0]["inseritore_id"] is None
    eliminazione = await client.delete(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}"
    )
    assert eliminazione.status_code == 204
    assert [
        jolly_risposta["id"]
        for jolly_risposta in (
            await client.get(f"/api/gare/{gara_id}/jolly")
        ).json()["dati"]
    ] == [jolly_amministratore.json()["id"]]
    cronologia_finale = await client.get(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni"
    )
    assert [evento["tipo"] for evento in cronologia_finale.json()] == [
        "modifica",
        "eliminazione",
    ]

    seconda_chiusura = await client.post(
        f"/api/gare/{gara_id}/fine-inserimenti-jolly"
    )
    assert seconda_chiusura.status_code == 409

    elenco = await client.get("/api/gare")

    assert elenco.status_code == 200
    assert elenco.json()[0]["id"] == gara["id"]


@pytest.mark.anyio
async def test_ciclo_di_vita_della_gara(client: httpx.AsyncClient) -> None:
    """Avvio, sospensione e ripresa aggiornano la cronologia persistita."""
    creazione = await client.post("/api/gare", json={"nome": "Ciclo"})
    gara_id = creazione.json()["id"]

    stato = await client.get(f"/api/gare/{gara_id}/stato")
    assert stato.status_code == 200
    assert stato.json() == {
        "iniziata": False,
        "iniziata_il": None,
        "sospesa": False,
        "terminata": False,
        "terminata_il": None,
    }

    assert await client.post(f"/api/gare/{gara_id}/inizia")
    stato = await client.get(f"/api/gare/{gara_id}/stato")
    assert stato.json()["iniziata"] is True
    assert stato.json()["iniziata_il"] is not None
    stati = await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id
    ).order_by("sequenza")
    assert [stato.tipo for stato in stati] == [
        mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO
    ]

    assert await client.post(f"/api/gare/{gara_id}/sospendi")
    assert (await client.get(f"/api/gare/{gara_id}/stato")).json()[
        "sospesa"
    ] is True
    stati = await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id
    ).order_by("sequenza")
    assert [stato.tipo for stato in stati] == [
        mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        mersenne_backend.persistenza.tempo.TipoStatoGara.SOSPENSIONE,
    ]

    assert await client.post(f"/api/gare/{gara_id}/riprendi")
    assert (await client.get(f"/api/gare/{gara_id}/stato")).json()[
        "sospesa"
    ] is False
    stati = await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id
    ).order_by("sequenza")
    assert [stato.tipo for stato in stati] == [
        mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        mersenne_backend.persistenza.tempo.TipoStatoGara.SOSPENSIONE,
        mersenne_backend.persistenza.tempo.TipoStatoGara.RIPRESA,
    ]

    assert await client.post(f"/api/gare/{gara_id}/termina")
    stato = await client.get(f"/api/gare/{gara_id}/stato")
    assert stato.json()["terminata"] is True
    assert stato.json()["terminata_il"] is not None
    stati = await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id
    ).order_by("sequenza")
    assert stati[-1].tipo is (
        mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE
    )


@pytest.mark.anyio
async def test_stato_di_gara_inesistente_restituisce_not_found(
    client: httpx.AsyncClient,
) -> None:
    """La lettura dello stato rifiuta una gara inesistente."""
    risposta = await client.get("/api/gare/999999/stato")

    assert risposta.status_code == 404
    assert risposta.json() == {"detail": "Gara inesistente"}


@pytest.mark.anyio
async def test_ciclo_di_vita_rifiuta_transizioni_incoerenti(
    client: httpx.AsyncClient,
) -> None:
    """Le transizioni non valide producono conflitti espliciti."""
    creazione = await client.post("/api/gare", json={"nome": "Stati"})
    gara_id = creazione.json()["id"]

    assert (
        await client.post(f"/api/gare/{gara_id}/sospendi")
    ).status_code == 409
    assert (
        await client.post(f"/api/gare/{gara_id}/riprendi")
    ).status_code == 409
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 409
    assert (
        await client.post(f"/api/gare/{gara_id}/sospendi")
    ).status_code == 204
    assert (
        await client.post(f"/api/gare/{gara_id}/sospendi")
    ).status_code == 409


@pytest.mark.anyio
async def test_gare_richiedono_autenticazione(
    client: httpx.AsyncClient,
) -> None:
    """Rifiuta una richiesta con un token non valido."""
    risposta = await client.post(
        "/api/gare",
        json={"nome": "Finale"},
        headers={"Authorization": "Bearer non-valido"},
    )

    assert risposta.status_code == 401


@pytest.mark.anyio
async def test_elenco_gare_pubblico(client: httpx.AsyncClient) -> None:
    """L'elenco delle gare è leggibile senza autenticazione."""
    risposta = await client.get("/api/gare", headers={"Authorization": ""})

    assert risposta.status_code == 200


@pytest.mark.anyio
async def test_gara_puo_avere_piu_inseritori(
    client: httpx.AsyncClient,
) -> None:
    """Assegna più inseritori e ne rimuove uno dalla stessa gara."""
    creazione_gara = await client.post(
        "/api/gare", json={"nome": "Gara con inseritori"}
    )
    gara_id = creazione_gara.json()["id"]
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    for nome_utente in ("inseritore1", "inseritore2"):
        await main.crea_utente(
            main.UtenteCreazione(
                nome_utente=nome_utente,
                password="password",
            ),
            amministratore,
        )

    for nome_utente in ("inseritore1", "inseritore2"):
        risposta = await client.put(
            f"/api/gare/{gara_id}/inseritori/{nome_utente}"
        )
        assert risposta.status_code == 204

    gara = await mersenne_backend.persistenza.gara.Gara.get(
        id=gara_id
    ).prefetch_related("inseritori")
    assert {utente.nome_utente for utente in gara.inseritori} == {
        "inseritore1",
        "inseritore2",
    }

    risposta = await client.delete(
        f"/api/gare/{gara_id}/inseritori/inseritore1"
    )
    assert risposta.status_code == 204


@pytest.mark.anyio
async def test_gare_assegnate_separate_per_ruolo(
    client: httpx.AsyncClient,
) -> None:
    """L'inseritore vede solo le gare assegnate, l'admin tutte."""
    gara_assegnata = await client.post(
        "/api/gare", json={"nome": "Gara assegnata"}
    )
    gara_non_assegnata = await client.post(
        "/api/gare", json={"nome": "Gara non assegnata"}
    )
    id_assegnata = gara_assegnata.json()["id"]
    id_non_assegnata = gara_non_assegnata.json()["id"]
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    await main.crea_utente(
        main.UtenteCreazione(
            nome_utente="inseritore-assegnato",
            password="password",
        ),
        amministratore,
    )
    await client.put(
        f"/api/gare/{id_assegnata}/inseritori/inseritore-assegnato"
    )
    revisione = await client.post(
        f"/api/gare/{id_assegnata}/revisioni-parametri",
        json={"moltiplicatore_jolly": 4},
    )
    assert revisione.status_code == 201
    token = mersenne_backend.persistenza.utente.crea_token(
        "inseritore-assegnato", main.impostazioni.ADMIN_PASSWORD, 3600
    )
    risposta = await client.get(
        "/api/gare/assegnate",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert risposta.status_code == 200
    assert [gara["id"] for gara in risposta.json()] == [id_assegnata]
    assert risposta.json()[0]["moltiplicatore_jolly"] == 4
    risposta_admin = await client.get("/api/gare/assegnate")
    assert {gara["id"] for gara in risposta_admin.json()} >= {
        id_assegnata,
        id_non_assegnata,
    }


@pytest.mark.anyio
async def test_durata_oscuramento_parametro_revisionabile(
    client: httpx.AsyncClient,
) -> None:
    """La durata dell'oscuramento è esposta e può essere revisionata."""
    creazione = await client.post(
        "/api/gare",
        json={
            "nome": "Gara con oscuramento",
            "durata_oscuramento_secondi": 300,
        },
    )
    assert creazione.status_code == 201
    gara_id = creazione.json()["id"]
    assert creazione.json()["durata_oscuramento_secondi"] == 300

    revisione = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"durata_oscuramento_secondi": 0},
    )
    assert revisione.status_code == 201

    elenco = await client.get("/api/gare")
    gara = next(gara for gara in elenco.json() if gara["id"] == gara_id)
    assert gara["durata_oscuramento_secondi"] == 0


@pytest.mark.anyio
async def test_classifica_oscurata_al_pubblico_fino_al_termine(
    client: httpx.AsyncClient,
) -> None:
    """Il termine rende pubblica la classifica precedentemente oscurata."""
    creazione = await client.post(
        "/api/gare",
        json={
            "nome": "Gara con classifica oscurata",
            "durata_secondi": 60,
            "durata_crescita_secondi": 60,
            "durata_oscuramento_secondi": 30,
        },
    )
    gara_id = creazione.json()["id"]
    prima_dell_avvio = await client.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    assert prima_dell_avvio.status_code == 200
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(seconds=45),
        sequenza=1,
    )
    await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.filter(
        gara_id=gara_id
    ).update(ultima=2)

    trasporto = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(
        transport=trasporto,
        base_url="http://test",
    ) as client_pubblico:
        oscurata = await client_pubblico.get(
            f"/api/gare/{gara_id}/classifica-squadre"
        )
        proiezione_pre_oscuramento = await client_pubblico.post(
            f"/api/gare/{gara_id}/classifica-squadre/incrementale",
            json={"punto_finale": {"sequenza": 1}},
        )
    assert oscurata.status_code == 409
    assert proiezione_pre_oscuramento.status_code == 200
    punto_oscuramento = (
        await client.get(f"/api/gare/{gara_id}/classifica-squadre")
    ).json()["punto_corrente"]

    async with httpx.AsyncClient(
        transport=trasporto,
        base_url="http://test",
    ) as client_pubblico:
        viste_pubbliche = [
            f"/api/gare/{gara_id}",
            f"/api/gare/{gara_id}/stato",
            f"/api/gare/{gara_id}/problemi",
            f"/api/gare/{gara_id}/squadre",
            f"/api/gare/{gara_id}/consegne",
            f"/api/gare/{gara_id}/jolly",
            f"/api/gare/{gara_id}/bonus-manuali",
            f"/api/gare/{gara_id}/contatori-problemi",
            f"/api/gare/{gara_id}/stato-problemi",
            f"/api/gare/{gara_id}/punteggi-problemi",
            f"/api/gare/{gara_id}/classifica-unica",
        ]
        for percorso in viste_pubbliche:
            assert (await client_pubblico.get(percorso)).status_code == 409

        viste_incrementali = [
            "problemi",
            "squadre",
            "consegne",
            "jolly",
            "bonus-manuali",
            "contatori-problemi",
            "stato-problemi",
            "punteggi-problemi",
            "classifica-unica",
        ]
        for vista in viste_incrementali:
            assert (
                await client_pubblico.post(
                    f"/api/gare/{gara_id}/{vista}/incrementale",
                    json={
                        "punto_finale": {"tempo": punto_oscuramento["tempo"]}
                    },
                )
            ).status_code == 409, vista

    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    await main.crea_utente(
        main.UtenteCreazione(
            nome_utente="inseritore-classifica",
            password="password",
        ),
        amministratore,
    )
    token_inseritore = mersenne_backend.persistenza.utente.crea_token(
        "inseritore-classifica", main.impostazioni.ADMIN_PASSWORD, 3600
    )
    async with httpx.AsyncClient(
        transport=trasporto,
        base_url="http://test",
        headers={"Authorization": f"Bearer {token_inseritore}"},
    ) as client_inseritore:
        risposta_inseritore = await client_inseritore.get(
            f"/api/gare/{gara_id}/classifica-squadre"
        )
    assert risposta_inseritore.status_code == 200

    assert (
        await client.post(f"/api/gare/{gara_id}/sospendi")
    ).status_code == 204
    async with httpx.AsyncClient(
        transport=trasporto,
        base_url="http://test",
    ) as client_pubblico:
        durante_sospensione = await client_pubblico.get(
            f"/api/gare/{gara_id}/classifica-squadre"
        )
    assert durante_sospensione.status_code == 409

    assert (
        await client.post(f"/api/gare/{gara_id}/termina")
    ).status_code == 204
    async with httpx.AsyncClient(
        transport=trasporto,
        base_url="http://test",
    ) as client_pubblico:
        pubblicata = await client_pubblico.get(
            f"/api/gare/{gara_id}/classifica-squadre"
        )
    assert pubblicata.status_code == 200


@pytest.mark.anyio
async def test_amministratore_crea_problema_e_lettura_pubblica(
    client: httpx.AsyncClient,
) -> None:
    """Crea un problema e ne espone il testo senza la risposta corretta."""
    creazione_gara = await client.post(
        "/api/gare", json={"nome": "Gara con problemi"}
    )
    gara_id = creazione_gara.json()["id"]

    creazione_problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 1234},
    )

    assert creazione_problema.status_code == 201
    assert creazione_problema.json()["num"] == 1
    assert creazione_problema.json()["nome"] == "Problema 1"
    assert "risposta_corretta" not in creazione_problema.json()

    secondo_problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 2", "risposta_corretta": 5678},
    )

    assert secondo_problema.status_code == 201
    assert secondo_problema.json()["num"] == 2

    elenco = await client.get(f"/api/gare/{gara_id}/problemi")

    assert elenco.status_code == 200
    assert "punto_corrente" in elenco.json()
    assert elenco.json()["dati"][0]["num"] == 1
    assert elenco.json()["dati"][0]["nome"] == "Problema 1"
    assert "risposta_corretta" not in elenco.json()["dati"][0]


@pytest.mark.anyio
async def test_punteggi_problemi_restituisce_i_contatori_aggregati(
    client: httpx.AsyncClient,
) -> None:
    """I punteggi dei problemi sono distinti dallo stato squadra-problema."""
    gara = (
        await client.post("/api/gare", json={"nome": "Punteggi problemi"})
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()

    risposta = await client.get(f"/api/gare/{gara['id']}/punteggi-problemi")

    assert risposta.status_code == 200
    assert risposta.json()["dati"][0]["problema_id"] == problema["id"]
    assert risposta.json()["dati"][0] == {
        "problema_id": problema["id"],
        "num": 1,
        "nome": "Problema",
        "valore_problema": 20,
        "bonus_punti_per_ordine_risposte_corrette": 0,
        "bloccato": False,
    }


@pytest.mark.anyio
async def test_punteggi_problemi_rifiuta_gara_inesistente(
    client: httpx.AsyncClient,
) -> None:
    """I punteggi dei problemi segnalano una gara inesistente."""
    risposta = await client.get("/api/gare/999999/punteggi-problemi")

    assert risposta.status_code == 404


@pytest.mark.anyio
async def test_viste_aggregate_problemi_accettano_una_proiezione_a_sequenza(
    client: httpx.AsyncClient,
) -> None:
    """Le viste aggregate dei problemi accettano una proiezione a sequenza."""
    gara = (
        await client.post("/api/gare", json={"nome": "Proiezione problemi"})
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    assert (
        await client.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegna = await client.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 41},
    )
    assert consegna.status_code == 201

    stato = await client.post(
        f"/api/gare/{gara['id']}/stato-problemi/incrementale",
        json={
            "punto_iniziale": {"sequenza": 0},
            "punto_finale": {"sequenza": 1},
        },
    )
    stato_corrente = await client.get(f"/api/gare/{gara['id']}/stato-problemi")
    contatori = await client.post(
        f"/api/gare/{gara['id']}/contatori-problemi/incrementale",
        json={
            "punto_iniziale": {"sequenza": 0},
            "punto_finale": {"sequenza": 2},
        },
    )
    contatori_correnti = await client.get(
        f"/api/gare/{gara['id']}/contatori-problemi"
    )
    punteggi = await client.post(
        f"/api/gare/{gara['id']}/punteggi-problemi/incrementale",
        json={
            "punto_iniziale": {"sequenza": 0},
            "punto_finale": {"sequenza": 2},
        },
    )
    punteggi_correnti = await client.get(
        f"/api/gare/{gara['id']}/punteggi-problemi"
    )
    stato_senza_modifiche = await client.post(
        f"/api/gare/{gara['id']}/stato-problemi/incrementale",
        json={
            "punto_iniziale": {"sequenza": 2},
            "punto_finale": {"sequenza": 2},
        },
    )
    contatori_senza_modifiche = await client.post(
        f"/api/gare/{gara['id']}/contatori-problemi/incrementale",
        json={
            "punto_iniziale": {"sequenza": 2},
            "punto_finale": {"sequenza": 2},
        },
    )
    punteggi_senza_modifiche = await client.post(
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
async def test_classifica_unica_restituisce_tutte_le_viste(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La classifica unica restituisce un payload composto coerente."""
    gara = (
        await client.post("/api/gare", json={"nome": "Classifica unica"})
    ).json()
    problema = await client.post(
        f"/api/gare/{gara['id']}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    squadra = await client.post(
        f"/api/gare/{gara['id']}/squadre",
        json={"num": 1, "nome": "Squadra"},
    )
    assert (
        await client.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    assert (
        await client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra.json()['id']}/consegne",
            json={
                "problema_id": problema.json()["id"],
                "risposta_consegnata": 42,
            },
        )
    ).status_code == 201

    chiamate = 0
    funzione_originale = (
        mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi
    )

    async def conta_chiamate(
        gara_id: int,
        problemi: list[mersenne_backend.dominio.problema.Problema],
        punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
    ) -> dict[int, mersenne_backend.dominio.punteggio.DatiContatoriProblema]:
        nonlocal chiamate
        chiamate += 1
        return await funzione_originale(gara_id, problemi, punto_proiezione)

    monkeypatch.setattr(
        mersenne_backend.persistenza.punteggio,
        "calcola_dati_contatori_problemi",
        conta_chiamate,
    )
    assert (
        await client.get(f"/api/gare/{gara['id']}/stato-problemi")
    ).status_code == 200
    assert (
        await client.get(f"/api/gare/{gara['id']}/contatori-problemi")
    ).status_code == 200
    assert (
        await client.get(f"/api/gare/{gara['id']}/punteggi-problemi")
    ).status_code == 200
    assert chiamate == 3
    chiamate = 0

    risposta = await client.get(f"/api/gare/{gara['id']}/classifica-unica")
    assert chiamate == 1
    risposta_proiezione = await client.post(
        f"/api/gare/{gara['id']}/classifica-unica/incrementale",
        json={"punto_finale": {"sequenza": 2}},
    )
    assert chiamate == 2
    risposta_con_punto_iniziale = await client.post(
        f"/api/gare/{gara['id']}/classifica-unica/incrementale",
        json={
            "punto_iniziale": {"sequenza": 0},
            "punto_finale": {"sequenza": 2},
        },
    )

    assert risposta.status_code == 200
    assert risposta_proiezione.status_code == 200
    assert risposta_con_punto_iniziale.status_code == 200
    assert chiamate == 4
    assert set(risposta.json()) | {"elementi_modificati"} == set(
        risposta_proiezione.json()
    )
    assert {
        chiave: valore
        for chiave, valore in risposta_con_punto_iniziale.json().items()
        if chiave != "elementi_modificati"
    } == {
        chiave: valore
        for chiave, valore in risposta_proiezione.json().items()
        if chiave != "elementi_modificati"
    }
    assert "punto_corrente" in risposta.json()
    assert "punto_corrente" in risposta_proiezione.json()
    modifiche = risposta_con_punto_iniziale.json()["elementi_modificati"]
    for nome_sezione in (
        "classifica_squadre",
        "stato_problemi",
        "contatori_problemi",
        "punteggi_problemi",
    ):
        assert len(modifiche[nome_sezione]) >= 1
        assert "identificatore" in modifiche[nome_sezione][0]
        assert "valori_precedenti" in modifiche[nome_sezione][0]
    assert len(risposta.json()["classifica_squadre"]) == 1
    assert len(risposta.json()["stato_problemi"]) == 1
    assert len(risposta.json()["contatori_problemi"]) == 1
    assert len(risposta.json()["punteggi_problemi"]) == 1

    risposta_senza_modifiche = await client.post(
        f"/api/gare/{gara['id']}/classifica-unica/incrementale",
        json={
            "punto_iniziale": {"sequenza": 2},
            "punto_finale": {"sequenza": 2},
        },
    )
    assert risposta_senza_modifiche.json()["elementi_modificati"] == {
        "classifica_squadre": [],
        "stato_problemi": [],
        "contatori_problemi": [],
        "punteggi_problemi": [],
    }


@pytest.mark.anyio
async def test_classifica_unica_conserva_il_punto_risolto_durante_una_scrittura(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un evento fra le sezioni non cambia il punto della risposta."""
    gara = (
        await client.post("/api/gare", json={"nome": "Punto coerente"})
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    assert (
        await client.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    assert (
        await client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201

    classifica_originale = main._elenca_classifica_squadre_gara
    inserita = False

    async def inserisci_consegna_dopo_la_classifica(
        gara_id: int,
        punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
    ) -> list[main.ClassificaSquadraRisposta]:
        nonlocal inserita
        risultato = await classifica_originale(gara_id, punto_proiezione)
        if not inserita:
            inserita = True
            amministratore = (
                await mersenne_backend.persistenza.utente.Utente.get(
                    nome_utente="admin"
                )
            )
            await main.crea_consegna(
                gara_id,
                squadra["id"],
                main.ConsegnaCreazione(
                    problema_id=problema["id"], risposta_consegnata=0
                ),
                amministratore,
            )
        return risultato

    monkeypatch.setattr(
        main,
        "_elenca_classifica_squadre_gara",
        inserisci_consegna_dopo_la_classifica,
    )

    risposta = await client.get(f"/api/gare/{gara['id']}/classifica-unica")

    assert risposta.status_code == 200
    corpo = risposta.json()
    assert corpo["punto_corrente"]["sequenza"] == 2
    assert corpo["contatori_problemi"][0]["risposte_errate"] == 0
    assert corpo["stato_problemi"][0]["risposte_errate"] == 0
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima == 3
    lettura_successiva = await client.get(
        f"/api/gare/{gara['id']}/classifica-unica"
    )
    assert (
        lettura_successiva.json()["contatori_problemi"][0]["risposte_errate"]
        == 1
    )


@pytest.mark.anyio
async def test_classifica_squadre_accetta_una_proiezione_a_sequenza(
    client: httpx.AsyncClient,
) -> None:
    """La classifica delle squadre può essere letta a una sequenza storica."""
    gara = (
        await client.post("/api/gare", json={"nome": "Proiezione classifica"})
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    assert (
        await client.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegna = await client.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201

    classifica_storica = await client.post(
        f"/api/gare/{gara['id']}/classifica-squadre/incrementale",
        json={
            "punto_iniziale": {"sequenza": 0},
            "punto_finale": {"sequenza": 2},
        },
    )
    classifica_corrente = await client.get(
        f"/api/gare/{gara['id']}/classifica-squadre"
    )
    tempo_dopo_consegna = classifica_corrente.json()["punto_corrente"]["tempo"]
    classifica_a_istante = await client.post(
        f"/api/gare/{gara['id']}/classifica-squadre/incrementale",
        json={"punto_finale": {"tempo": tempo_dopo_consegna}},
    )

    assert classifica_storica.status_code == 200
    assert classifica_corrente.status_code == 200
    assert classifica_a_istante.status_code == 200
    assert classifica_storica.json()["punto_corrente"]["sequenza"] == 2
    assert classifica_storica.json()["punto_corrente"]["tempo"].startswith(
        "00:00:00."
    )
    assert classifica_storica.json()["elementi_modificati"] == {
        "dati": [
            {
                "identificatore": {"squadra_id": squadra["id"]},
                "valori_precedenti": {
                    "bonus_punti_per_ordine_risposte_corrette": 0,
                    "bonus_punti_per_soluzione_completa": 0,
                    "punteggio_totale": 10,
                    "punti_problemi": 0,
                },
            }
        ]
    }
    assert "tempo" in classifica_corrente.json()["punto_corrente"]
    assert classifica_storica.json()["dati"][0]["punti_problemi"] == 20
    assert classifica_corrente.json()["dati"][0]["punti_problemi"] == 20
    assert classifica_a_istante.json()["dati"][0]["punti_problemi"] == 20


@pytest.mark.anyio
async def test_differenziale_classifica_squadre_segnala_solo_squadra_modificata(
    client: httpx.AsyncClient,
) -> None:
    """Il differenziale segnala solo la squadra cambiata."""
    gara = (
        await client.post("/api/gare", json={"nome": "Differenziale squadre"})
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra_uno = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra uno"},
        )
    ).json()
    squadra_due = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 2, "nome": "Squadra due"},
        )
    ).json()
    assert (
        await client.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    assert (
        await client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra_uno['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 41},
        )
    ).status_code == 201
    assert (
        await client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra_due['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201

    risposta = await client.post(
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
async def test_differenziale_classifica_unica_separa_le_sezioni(
    client: httpx.AsyncClient,
) -> None:
    """Il differenziale della classifica unica separa le viste cambiate."""
    gara = (
        await client.post("/api/gare", json={"nome": "Differenziale unica"})
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra_uno = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra uno"},
        )
    ).json()
    squadra_due = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 2, "nome": "Squadra due"},
        )
    ).json()
    assert (
        await client.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    assert (
        await client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra_uno['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 41},
        )
    ).status_code == 201
    assert (
        await client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra_due['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201

    risposta = await client.post(
        f"/api/gare/{gara['id']}/classifica-unica/incrementale",
        json={
            "punto_iniziale": {"sequenza": 2},
            "punto_finale": {"sequenza": 3},
        },
    )

    assert risposta.status_code == 200
    modifiche = risposta.json()["elementi_modificati"]
    assert modifiche["classifica_squadre"][0]["identificatore"] == {
        "squadra_id": squadra_due["id"]
    }
    assert modifiche["stato_problemi"][0]["identificatore"] == {
        "squadra_id": squadra_due["id"],
        "problema_id": problema["id"],
    }
    assert modifiche["contatori_problemi"][0]["identificatore"] == {
        "problema_id": problema["id"]
    }
    assert modifiche["punteggi_problemi"][0]["identificatore"] == {
        "problema_id": problema["id"]
    }


@pytest.mark.anyio
async def test_le_letture_di_risorse_accettano_una_proiezione_a_sequenza(
    client: httpx.AsyncClient,
) -> None:
    """Le risorse principali espongono tutte il POST di proiezione."""
    gara = (
        await client.post("/api/gare", json={"nome": "Proiezione risorse"})
    ).json()
    await client.post(
        f"/api/gare/{gara['id']}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    await client.post(
        f"/api/gare/{gara['id']}/squadre",
        json={"num": 1, "nome": "Squadra"},
    )
    richiesta = {"punto_finale": {"sequenza": 0}}

    risposte = await asyncio.gather(
        client.post(f"/api/gare/{gara['id']}/incrementale", json=richiesta),
        client.post(
            f"/api/gare/{gara['id']}/problemi/incrementale",
            json=richiesta,
        ),
        client.post(
            f"/api/gare/{gara['id']}/squadre/incrementale",
            json=richiesta,
        ),
        client.post(
            f"/api/gare/{gara['id']}/consegne/incrementale",
            json=richiesta,
        ),
        client.post(
            f"/api/gare/{gara['id']}/jolly/incrementale",
            json=richiesta,
        ),
        client.post(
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
        client.post(
            f"/api/gare/{gara['id']}/incrementale",
            json={
                "punto_iniziale": {"sequenza": 0},
                "punto_finale": {"sequenza": 0},
            },
        ),
        client.post(
            f"/api/gare/{gara['id']}/problemi/incrementale",
            json={
                "punto_iniziale": {"sequenza": 0},
                "punto_finale": {"sequenza": 0},
            },
        ),
        client.post(
            f"/api/gare/{gara['id']}/squadre/incrementale",
            json={
                "punto_iniziale": {"sequenza": 0},
                "punto_finale": {"sequenza": 0},
            },
        ),
        client.post(
            f"/api/gare/{gara['id']}/consegne/incrementale",
            json={
                "punto_iniziale": {"sequenza": 0},
                "punto_finale": {"sequenza": 0},
            },
        ),
        client.post(
            f"/api/gare/{gara['id']}/jolly/incrementale",
            json={
                "punto_iniziale": {"sequenza": 0},
                "punto_finale": {"sequenza": 0},
            },
        ),
        client.post(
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
async def test_stato_problemi_restituisce_problemi_e_squadre(
    client: httpx.AsyncClient,
) -> None:
    """Lo stato dei problemi include anche le coppie senza consegne."""
    creazione_gara = await client.post(
        "/api/gare", json={"nome": "Stato dei problemi"}
    )
    gara_id = creazione_gara.json()["id"]
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 1234},
    )
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )

    risposta = await client.get(f"/api/gare/{gara_id}/stato-problemi")

    assert risposta.status_code == 200
    assert risposta.json()["dati"] == [
        {
            "problema_id": problema.json()["id"],
            "squadra_id": squadra.json()["id"],
            "risolto": False,
            "risposte_errate": 0,
            "ha_jolly": False,
        }
    ]


@pytest.mark.anyio
async def test_visibilita_jolly_rispetta_ruoli_e_punti_storici(
    client: httpx.AsyncClient,
) -> None:
    """Le scelte dei jolly sono filtrate prima della chiusura."""
    gara = (
        await client.post("/api/gare", json={"nome": "Jolly riservati"})
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra_assegnata = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Assegnata"},
        )
    ).json()
    await client.post(
        f"/api/gare/{gara['id']}/squadre",
        json={"num": 2, "nome": "Non assegnata"},
    )
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    await main.crea_utente(
        main.UtenteCreazione(
            nome_utente="inseritore-jolly-visibile", password="password"
        ),
        amministratore,
    )
    await main.crea_utente(
        main.UtenteCreazione(
            nome_utente="inseritore-jolly-nascosto", password="password"
        ),
        amministratore,
    )
    await client.put(
        f"/api/gare/{gara['id']}/squadre/{squadra_assegnata['id']}/inseritori/"
        "inseritore-jolly-visibile"
    )
    assert (
        await client.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegna = await client.post(
        f"/api/gare/{gara['id']}/squadre/{squadra_assegnata['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 41},
    )
    assert consegna.status_code == 201
    sequenza_consegna = consegna.json()["sequenza"]
    jolly = await client.post(
        f"/api/gare/{gara['id']}/squadre/{squadra_assegnata['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert jolly.status_code == 201
    sequenza_jolly = jolly.json()["sequenza"]
    token_assegnato = mersenne_backend.persistenza.utente.crea_token(
        "inseritore-jolly-visibile", main.impostazioni.ADMIN_PASSWORD, 3600
    )
    token_non_assegnato = mersenne_backend.persistenza.utente.crea_token(
        "inseritore-jolly-nascosto", main.impostazioni.ADMIN_PASSWORD, 3600
    )
    trasporto = httpx.ASGITransport(app=main.app)
    async with (
        httpx.AsyncClient(
            transport=trasporto,
            base_url="http://test",
            headers={"Authorization": f"Bearer {token_assegnato}"},
        ) as client_assegnato,
        httpx.AsyncClient(
            transport=trasporto,
            base_url="http://test",
            headers={"Authorization": f"Bearer {token_non_assegnato}"},
        ) as client_non_assegnato,
        httpx.AsyncClient(
            transport=trasporto,
            base_url="http://test",
        ) as client_pubblico,
    ):
        assert (
            await client_assegnato.get(f"/api/gare/{gara['id']}/jolly")
        ).json()["dati"]
        assert (
            await client_non_assegnato.get(f"/api/gare/{gara['id']}/jolly")
        ).json()["dati"] == []
        assert (
            await client_pubblico.get(f"/api/gare/{gara['id']}/jolly")
        ).json()["dati"] == []
        assert (
            await client_assegnato.get(
                f"/api/gare/{gara['id']}/jolly/{jolly.json()['id']}/revisioni"
            )
        ).status_code == 200
        assert (
            await client_non_assegnato.get(
                f"/api/gare/{gara['id']}/jolly/{jolly.json()['id']}/revisioni"
            )
        ).status_code == 404
        assert (
            await client_pubblico.get(
                f"/api/gare/{gara['id']}/jolly/{jolly.json()['id']}/revisioni"
            )
        ).status_code == 404
        stato_pubblico = await client_pubblico.get(
            f"/api/gare/{gara['id']}/stato-problemi"
        )
        assert stato_pubblico.json()["dati"][0]["ha_jolly"] is None
        classifica_pubblica = await client_pubblico.get(
            f"/api/gare/{gara['id']}/classifica-unica"
        )
        assert (
            classifica_pubblica.json()["stato_problemi"][0]["ha_jolly"] is None
        )
        classifica_pre_chiusura = await client_pubblico.post(
            f"/api/gare/{gara['id']}/classifica-unica/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_jolly},
            },
        )
        assert (
            classifica_pre_chiusura.json()["stato_problemi"][0]["ha_jolly"]
            is None
        )
        assert all(
            not elementi
            for elementi in classifica_pre_chiusura.json()[
                "elementi_modificati"
            ].values()
        )
        assert (
            await client.get(f"/api/gare/{gara['id']}/stato-problemi")
        ).json()["dati"][0]["ha_jolly"] is True
        contatori_admin = await client.get(
            f"/api/gare/{gara['id']}/contatori-problemi"
        )
        assert (
            contatori_admin.json()["dati"][0]["per_squadra"][
                str(squadra_assegnata["id"])
            ]["ha_jolly"]
            is True
        )
        assert (
            await client_assegnato.get(f"/api/gare/{gara['id']}/stato-problemi")
        ).json()["dati"][0]["ha_jolly"] is True
        assert (
            await client_assegnato.get(
                f"/api/gare/{gara['id']}/contatori-problemi"
            )
        ).json()["dati"][0]["per_squadra"][str(squadra_assegnata["id"])][
            "ha_jolly"
        ] is True
        assert (
            await client_non_assegnato.get(
                f"/api/gare/{gara['id']}/stato-problemi"
            )
        ).json()["dati"][0]["ha_jolly"] is None
        assert (
            await client_non_assegnato.get(
                f"/api/gare/{gara['id']}/contatori-problemi"
            )
        ).json()["dati"][0]["per_squadra"][str(squadra_assegnata["id"])][
            "ha_jolly"
        ] is None
        incremento_pubblico = await client_pubblico.post(
            f"/api/gare/{gara['id']}/jolly/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_jolly},
            },
        )
        assert incremento_pubblico.json()["dati"] == []
        assert incremento_pubblico.json()["elementi_modificati"]["dati"] == []
        storico_pubblico = await client_pubblico.post(
            f"/api/gare/{gara['id']}/stato-problemi/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_jolly},
            },
        )
        assert storico_pubblico.json()["dati"][0]["ha_jolly"] is None
        assert storico_pubblico.json()["elementi_modificati"]["dati"] == []
        contatori_storici = await client_pubblico.post(
            f"/api/gare/{gara['id']}/contatori-problemi/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_jolly},
            },
        )
        assert (
            contatori_storici.json()["dati"][0]["per_squadra"][
                str(squadra_assegnata["id"])
            ]["ha_jolly"]
            is None
        )
        assert contatori_storici.json()["elementi_modificati"]["dati"] == []
        incremento_assegnato = await client_assegnato.post(
            f"/api/gare/{gara['id']}/jolly/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_jolly},
            },
        )
        assert len(incremento_assegnato.json()["dati"]) == 1
        assert incremento_assegnato.json()["elementi_modificati"]["dati"]
        stato_assegnato = await client_assegnato.post(
            f"/api/gare/{gara['id']}/stato-problemi/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_jolly},
            },
        )
        assert stato_assegnato.json()["dati"][0]["ha_jolly"] is True
        assert stato_assegnato.json()["elementi_modificati"]["dati"]

    assert (
        await client.post(f"/api/gare/{gara['id']}/fine-inserimenti-jolly")
    ).status_code == 204
    sequenza_chiusura = await (
        (mersenne_backend.persistenza.tempo.StatoGara)
        .filter(
            gara_id=gara["id"],
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
        )
        .get()
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.app),
        base_url="http://test",
    ) as client_pubblico:
        jolly_dopo = await client_pubblico.post(
            f"/api/gare/{gara['id']}/jolly/incrementale",
            json={"punto_finale": {"sequenza": sequenza_chiusura.sequenza}},
        )
        assert len(jolly_dopo.json()["dati"]) == 1
        assert jolly_dopo.json()["elementi_modificati"] == {}
        assert (
            await client_pubblico.get(f"/api/gare/{gara['id']}/stato-problemi")
        ).json()["dati"][0]["ha_jolly"] is True
        assert (
            await client_pubblico.get(
                f"/api/gare/{gara['id']}/contatori-problemi"
            )
        ).json()["dati"][0]["per_squadra"][str(squadra_assegnata["id"])][
            "ha_jolly"
        ] is True
        storico_dopo_chiusura = await client_pubblico.post(
            f"/api/gare/{gara['id']}/stato-problemi/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_chiusura.sequenza},
            },
        )
        assert storico_dopo_chiusura.json()["dati"][0]["ha_jolly"] is True
        assert storico_dopo_chiusura.json()["elementi_modificati"]["dati"]
        assert (
            storico_dopo_chiusura.json()["elementi_modificati"]["dati"][0][
                "valori_precedenti"
            ]["ha_jolly"]
            is None
        )
        contatori_dopo_chiusura = await client_pubblico.post(
            f"/api/gare/{gara['id']}/contatori-problemi/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_chiusura.sequenza},
            },
        )
        assert contatori_dopo_chiusura.json()["elementi_modificati"]["dati"]
        assert (
            contatori_dopo_chiusura.json()["dati"][0]["per_squadra"][
                str(squadra_assegnata["id"])
            ]["ha_jolly"]
            is True
        )
        assert (
            contatori_dopo_chiusura.json()["elementi_modificati"]["dati"][0][
                "valori_precedenti"
            ]["per_squadra"][str(squadra_assegnata["id"])]["ha_jolly"]
            is None
        )
        classifica_dopo_chiusura = await client_pubblico.post(
            f"/api/gare/{gara['id']}/classifica-unica/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_chiusura.sequenza},
            },
        )
        elementi_classifica = classifica_dopo_chiusura.json()[
            "elementi_modificati"
        ]
        assert elementi_classifica["stato_problemi"]
        assert elementi_classifica["contatori_problemi"]
        assert (
            classifica_dopo_chiusura.json()["stato_problemi"][0]["ha_jolly"]
            is True
        )


@pytest.mark.anyio
async def test_stato_problemi_aggiorna_errori_risoluzione_e_punti(
    client: httpx.AsyncClient,
) -> None:
    """Lo stato distingue gli errori precedenti dalla soluzione successiva."""
    gara = (
        await client.post("/api/gare", json={"nome": "Stato dinamico"})
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 1234},
        )
    ).json()
    squadra = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    assert await client.post(f"/api/gare/{gara['id']}/inizia")

    consegne = []
    for risposta in (0, 1234):
        consegna = await client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={
                "problema_id": problema["id"],
                "risposta_consegnata": risposta,
            },
        )
        assert consegna.status_code == 201
        consegne.append(consegna.json())

    stato = await client.get(f"/api/gare/{gara['id']}/stato-problemi")

    stato_incrementale = await client.post(
        f"/api/gare/{gara['id']}/stato-problemi/incrementale",
        json={
            "punto_iniziale": {"sequenza": 2},
            "punto_finale": {"sequenza": 3},
        },
    )

    assert stato.status_code == 200
    assert stato_incrementale.status_code == 200
    assert stato_incrementale.json()["elementi_modificati"] == {
        "dati": [
            {
                "identificatore": {
                    "squadra_id": squadra["id"],
                    "problema_id": problema["id"],
                },
                "valori_precedenti": {"risolto": False},
            }
        ]
    }
    assert stato.json()["dati"][0]["risolto"] is True
    assert stato.json()["dati"][0]["risposte_errate"] == 1
    assert stato.json()["dati"][0]["risolto"] is True

    revisione = await client.post(
        f"/api/gare/{gara['id']}/consegne/{consegne[1]['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 0},
    )
    assert revisione.status_code == 201

    stato_revisionato = await client.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert stato_revisionato.json()["dati"][0]["risolto"] is False
    assert stato_revisionato.json()["dati"][0]["risposte_errate"] == 2

    revisione_inversa = await client.post(
        f"/api/gare/{gara['id']}/consegne/{consegne[0]['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 1234},
    )
    assert revisione_inversa.status_code == 201

    stato_ripristinato = await client.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert stato_ripristinato.json()["dati"][0]["risolto"] is True
    assert stato_ripristinato.json()["dati"][0]["risposte_errate"] == 1


@pytest.mark.anyio
async def test_stato_problemi_ordina_problemi_e_squadre(
    client: httpx.AsyncClient,
) -> None:
    """Lo stato problemi usa l'ordine numerico di problemi e squadre."""
    gara = (
        await client.post("/api/gare", json={"nome": "Ordine stato"})
    ).json()
    problema_uno = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema uno", "risposta_corretta": 1},
        )
    ).json()
    problema_due = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema due", "risposta_corretta": 2},
        )
    ).json()
    squadra_uno = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra uno"},
        )
    ).json()
    squadra_due = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 2, "nome": "Squadra due"},
        )
    ).json()

    assert (
        await client.post(
            f"/api/gare/{gara['id']}/problemi/{problema_uno['id']}"
            "/revisioni-parametri",
            json={"num": 2},
        )
    ).status_code == 201
    assert (
        await client.post(
            f"/api/gare/{gara['id']}/problemi/{problema_due['id']}"
            "/revisioni-parametri",
            json={"num": 1},
        )
    ).status_code == 201
    assert (
        await client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra_uno['id']}"
            "/revisioni-parametri",
            json={"num": 2},
        )
    ).status_code == 201
    assert (
        await client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra_due['id']}"
            "/revisioni-parametri",
            json={"num": 1},
        )
    ).status_code == 201

    stato = await client.get(f"/api/gare/{gara['id']}/stato-problemi")

    assert [
        (voce["problema_id"], voce["squadra_id"])
        for voce in stato.json()["dati"]
    ] == [
        (problema_due["id"], squadra_due["id"]),
        (problema_due["id"], squadra_uno["id"]),
        (problema_uno["id"], squadra_due["id"]),
        (problema_uno["id"], squadra_uno["id"]),
    ]


@pytest.mark.anyio
async def test_stato_problemi_ricalcola_la_risposta_corretta_revisionata(
    client: httpx.AsyncClient,
) -> None:
    """Lo stato applica la risposta corretta attualmente proiettata."""
    gara = (
        await client.post("/api/gare", json={"nome": "Revisione problema"})
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    assert await client.post(f"/api/gare/{gara['id']}/inizia")
    assert (
        await client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201

    stato = await client.get(f"/api/gare/{gara['id']}/stato-problemi")
    assert stato.json()["dati"][0]["risolto"] is True

    revisione = await client.post(
        f"/api/gare/{gara['id']}/problemi/{problema['id']}/revisioni-parametri",
        json={"risposta_corretta": 43},
    )
    assert revisione.status_code == 201

    stato_revisionato = await client.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert stato_revisionato.json()["dati"][0]["risolto"] is False
    assert stato_revisionato.json()["dati"][0]["risposte_errate"] == 1


@pytest.mark.anyio
async def test_stato_problemi_ricalcola_il_valore_revisionato(
    client: httpx.AsyncClient,
) -> None:
    """Lo stato applica il valore iniziale attualmente proiettato."""
    gara = (
        await client.post("/api/gare", json={"nome": "Valore revisionato"})
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    assert await client.post(f"/api/gare/{gara['id']}/inizia")
    assert (
        await client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201

    stato = await client.get(f"/api/gare/{gara['id']}/stato-problemi")
    assert stato.json()["dati"][0]["risolto"] is True

    revisione = await client.post(
        f"/api/gare/{gara['id']}/problemi/{problema['id']}/revisioni-parametri",
        json={"valore_iniziale": 30},
    )
    assert revisione.status_code == 201

    stato_revisionato = await client.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert stato_revisionato.json()["dati"][0]["risolto"] is True


@pytest.mark.anyio
async def test_stato_problemi_pubblico_non_esprime_dati_riservati(
    client: httpx.AsyncClient,
) -> None:
    """La lettura pubblica non espone risposta o inseritore."""
    gara = (
        await client.post("/api/gare", json={"nome": "Stato pubblico"})
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    trasporto = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(
        transport=trasporto,
        base_url="http://test",
    ) as client_pubblico:
        risposta = await client_pubblico.get(
            f"/api/gare/{gara['id']}/stato-problemi"
        )

    assert risposta.status_code == 200
    assert risposta.json()["dati"] == [
        {
            "problema_id": problema["id"],
            "squadra_id": squadra["id"],
            "risolto": False,
            "risposte_errate": 0,
            "ha_jolly": None,
        }
    ]


@pytest.mark.anyio
async def test_stato_problemi_include_le_squadre_ospiti(
    client: httpx.AsyncClient,
) -> None:
    """Lo stato problemi include anche le squadre ospiti."""
    gara = (
        await client.post("/api/gare", json={"nome": "Stato ospiti"})
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    ospite = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Ospite", "ospite": True},
        )
    ).json()

    risposta = await client.get(f"/api/gare/{gara['id']}/stato-problemi")

    assert risposta.status_code == 200
    assert risposta.json()["dati"][0]["problema_id"] == problema["id"]
    assert risposta.json()["dati"][0]["squadra_id"] == ospite["id"]


@pytest.mark.anyio
async def test_stato_problemi_esclude_la_consegna_eliminata(
    client: httpx.AsyncClient,
) -> None:
    """L'eliminazione di una consegna aggiorna lo stato del problema."""
    gara = (
        await client.post("/api/gare", json={"nome": "Eliminazione stato"})
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    assert await client.post(f"/api/gare/{gara['id']}/inizia")
    consegna = await client.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201
    assert (await client.get(f"/api/gare/{gara['id']}/stato-problemi")).json()[
        "dati"
    ][0]["risolto"] is True

    revisione = await client.post(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )
    assert revisione.status_code == 201

    stato = await client.get(f"/api/gare/{gara['id']}/stato-problemi")
    assert stato.json()["dati"][0]["risolto"] is False
    assert stato.json()["dati"][0]["risposte_errate"] == 0


@pytest.mark.anyio
async def test_stato_problemi_applica_il_jolly_dopo_la_chiusura(
    client: httpx.AsyncClient,
) -> None:
    """Il jolly moltiplica i punti soltanto dopo la chiusura prevista."""
    gara = (await client.post("/api/gare", json={"nome": "Jolly stato"})).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    assert await client.post(f"/api/gare/{gara['id']}/inizia")
    assert (
        await client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
            json={"problema_id": problema["id"]},
        )
    ).status_code == 201
    assert (
        await client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201

    prima_chiusura = await client.get(f"/api/gare/{gara['id']}/stato-problemi")
    assert prima_chiusura.json()["dati"][0]["ha_jolly"] is True
    prima_chiusura_contatori = await client.post(
        f"/api/gare/{gara['id']}/contatori-problemi/incrementale",
        json={"punto_finale": {"sequenza": 3}},
    )
    assert (
        prima_chiusura_contatori.json()["dati"][0]["per_squadra"][
            str(squadra["id"])
        ]["punti_problema"]
        == 20
    )
    assert (
        await client.post(f"/api/gare/{gara['id']}/fine-inserimenti-jolly")
    ).status_code == 204

    dopo_chiusura = await client.get(f"/api/gare/{gara['id']}/stato-problemi")
    assert dopo_chiusura.json()["dati"][0]["ha_jolly"] is True
    dopo_chiusura_contatori = await client.get(
        f"/api/gare/{gara['id']}/contatori-problemi"
    )
    assert (
        dopo_chiusura_contatori.json()["dati"][0]["per_squadra"][
            str(squadra["id"])
        ]["punti_problema"]
        == 40
    )


@pytest.mark.anyio
async def test_amministratore_crea_squadre_con_numero_univoco(
    client: httpx.AsyncClient,
) -> None:
    """Crea squadre e rifiuta numeri duplicati nella stessa gara."""
    creazione_gara = await client.post(
        "/api/gare", json={"nome": "Gara con squadre"}
    )
    gara_id = creazione_gara.json()["id"]
    risposta = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )

    assert risposta.status_code == 201
    numerazione_non_consecutiva = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 3, "nome": "Squadra non consecutiva"},
    )

    assert numerazione_non_consecutiva.status_code == 422
    seconda_squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 2, "nome": "Squadra 2"},
    )
    assert seconda_squadra.status_code == 201
    scambio = await client.post(
        f"/api/gare/{gara_id}/squadre/{risposta.json()['id']}"
        "/revisioni-parametri",
        json={"num": 2, "nome": "Squadra 1 aggiornata"},
    )
    assert scambio.status_code == 201
    assert scambio.json()["num"] == [2, 1]
    assert scambio.json()["nomi"] == ["Squadra 1 aggiornata", None]
    elenco = await client.get(f"/api/gare/{gara_id}/squadre")
    assert [squadra["num"] for squadra in elenco.json()["dati"]] == [1, 2]
    assert {squadra["nome"] for squadra in elenco.json()["dati"]} == {
        "Squadra 1 aggiornata",
        "Squadra 2",
    }
    record_originario = await mersenne_backend.persistenza.squadra.Squadra.get(
        id=risposta.json()["id"]
    )
    # accesso-parametro-originario-consentito: verifica l'immutabilità.
    assert record_originario.num == 1
    # accesso-parametro-originario-consentito: verifica l'immutabilità.
    assert record_originario.nome == "Squadra 1"


@pytest.mark.anyio
async def test_squadra_puo_avere_piu_inseritori(
    client: httpx.AsyncClient,
) -> None:
    """Assegna più inseritori alla stessa squadra."""
    creazione_gara = await client.post(
        "/api/gare", json={"nome": "Gara con assegnazioni"}
    )
    gara_id = creazione_gara.json()["id"]
    creazione_squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    squadra_id = creazione_squadra.json()["id"]
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    for nome_utente in ("inseritore-a", "inseritore-b"):
        await main.crea_utente(
            main.UtenteCreazione(
                nome_utente=nome_utente,
                password="password",
            ),
            amministratore,
        )
        risposta = await client.put(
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
async def test_inseritore_registra_consegna_solo_per_squadra_assegnata(
    client: httpx.AsyncClient,
) -> None:
    """Registra una consegna e rifiuta un inseritore non assegnato."""
    creazione_gara = await client.post(
        "/api/gare", json={"nome": "Gara con consegne"}
    )
    gara_id = creazione_gara.json()["id"]
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    squadra_id = squadra.json()["id"]
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    problema_id = problema.json()["id"]
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    await main.crea_utente(
        main.UtenteCreazione(
            nome_utente="inseritore-consegne",
            password="password",
        ),
        amministratore,
    )
    await client.put(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/inseritori/"
        "inseritore-consegne"
    )
    token = mersenne_backend.persistenza.utente.crea_token(
        "inseritore-consegne", main.impostazioni.ADMIN_PASSWORD, 3600
    )
    inseritore_client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        consegna = await inseritore_client.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={"problema_id": problema_id, "risposta_consegnata": 42},
        )
        assert consegna.status_code == 201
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
        await main.crea_utente(
            main.UtenteCreazione(
                nome_utente="inseritore-jolly-non-assegnato",
                password="password",
            ),
            amministratore,
        )
        token_non_assegnato = mersenne_backend.persistenza.utente.crea_token(
            "inseritore-jolly-non-assegnato",
            main.impostazioni.ADMIN_PASSWORD,
            3600,
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app),
            base_url="http://test",
            headers={"Authorization": f"Bearer {token_non_assegnato}"},
        ) as client_non_assegnato:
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
        chiusura = await client.post(f"/api/gare/{gara_id}/termina")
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
        revisione_amministratore = await client.post(
            f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
            json={"tipo": "modifica", "risposta_consegnata": 42},
        )
        assert revisione_amministratore.status_code == 201
        consegna_amministratore = await client.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={"problema_id": problema_id, "risposta_consegnata": 41},
        )
        assert consegna_amministratore.status_code == 201
        seconda_squadra = await client.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": 2, "nome": "Squadra 2"},
        )
        jolly_amministratore = await client.post(
            f"/api/gare/{gara_id}/squadre/{seconda_squadra.json()['id']}/jolly",
            json={"problema_id": problema_id},
        )
        assert jolly_amministratore.status_code == 201
        revisione_jolly_amministratore = await client.post(
            f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
            json={"problema_id": problema_id},
        )
        assert revisione_jolly_amministratore.status_code == 201
    finally:
        await inseritore_client.aclose()


@pytest.mark.anyio
async def test_consegna_rifiutata_prima_dell_avvio_della_gara(
    client: httpx.AsyncClient,
) -> None:
    """Non si possono registrare consegne prima dell'avvio della gara."""
    gara = await client.post("/api/gare", json={"nome": "Gara non iniziata"})
    gara_id = gara.json()["id"]
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    risposta = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={
            "problema_id": problema.json()["id"],
            "risposta_consegnata": 42,
        },
    )

    assert risposta.status_code == 409
    assert risposta.json()["detail"] == "La gara non è ancora iniziata"


@pytest.mark.anyio
async def test_eventi_rifiutati_se_dati_di_un_altra_gara(
    client: httpx.AsyncClient,
) -> None:
    """Rifiuta eventi che mescolano dati appartenenti a gare diverse."""
    prima_gara = await client.post("/api/gare", json={"nome": "Prima gara"})
    seconda_gara = await client.post("/api/gare", json={"nome": "Seconda gara"})
    prima_gara_id = prima_gara.json()["id"]
    seconda_gara_id = seconda_gara.json()["id"]
    assert (
        await client.post(f"/api/gare/{prima_gara_id}/inizia")
    ).status_code == 204
    assert (
        await client.post(f"/api/gare/{seconda_gara_id}/inizia")
    ).status_code == 204
    squadra = await client.post(
        f"/api/gare/{seconda_gara_id}/squadre",
        json={"num": 1, "nome": "Squadra"},
    )
    problema = await client.post(
        f"/api/gare/{prima_gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    squadra_id = squadra.json()["id"]
    problema_id = problema.json()["id"]

    consegna = await client.post(
        f"/api/gare/{seconda_gara_id}/squadre/{squadra_id}/consegne",
        json={"problema_id": problema_id, "risposta_consegnata": 42},
    )
    assert consegna.status_code == 404
    jolly = await client.post(
        f"/api/gare/{seconda_gara_id}/squadre/{squadra_id}/jolly",
        json={"problema_id": problema_id},
    )
    assert jolly.status_code == 404
    bonus = await client.post(
        f"/api/gare/{prima_gara_id}/squadre/{squadra_id}/bonus-manuali",
        json={"punti": 10},
    )
    assert bonus.status_code == 404


@pytest.mark.anyio
async def test_amministratore_puo_inserire_eventi_durante_la_sospensione(
    client: httpx.AsyncClient,
) -> None:
    """L'amministratore può inserire eventi durante una sospensione."""
    gara = await client.post("/api/gare", json={"nome": "Gara sospesa"})
    gara_id = gara.json()["id"]
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    assert (
        await client.post(f"/api/gare/{gara_id}/sospendi")
    ).status_code == 204

    risposta = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={
            "problema_id": problema.json()["id"],
            "risposta_consegnata": 42,
        },
    )

    assert risposta.status_code == 201
    jolly = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/jolly",
        json={"problema_id": problema.json()["id"]},
    )
    assert jolly.status_code == 201
    bonus = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/bonus-manuali",
        json={"punti": -10},
    )
    assert bonus.status_code == 201
    assert (
        await client.post(f"/api/gare/{gara_id}/riprendi")
    ).status_code == 204
    ripresa = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={
            "problema_id": problema.json()["id"],
            "risposta_consegnata": 42,
        },
    )
    assert ripresa.status_code == 201


@pytest.mark.anyio
async def test_solo_amministratore_inserisce_bonus_manuale(
    client: httpx.AsyncClient,
) -> None:
    """Riserva all'amministratore l'inserimento dei bonus manuali."""
    gara = await client.post("/api/gare", json={"nome": "Gara bonus manuale"})
    gara_id = gara.json()["id"]
    assert await client.post(f"/api/gare/{gara_id}/inizia")
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    squadra_id = squadra.json()["id"]

    bonus = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/bonus-manuali",
        json={"punti": -75},
    )
    assert bonus.status_code == 201
    assert bonus.json()["punti"] == -75
    elenco = await client.get(f"/api/gare/{gara_id}/bonus-manuali")
    assert elenco.status_code == 200
    assert elenco.json()["dati"][0]["sequenza"] == bonus.json()["sequenza"]
    trasporto = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(
        transport=trasporto,
        base_url="http://test",
    ) as client_pubblico:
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
        await client.post(f"/api/gare/{gara_id}/termina")
    ).status_code == 204
    nuovo_bonus = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/bonus-manuali",
        json={"punti": -25},
    )
    assert nuovo_bonus.status_code == 201
    assert nuovo_bonus.json()["punti"] == -25
    revisione = await client.post(
        f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}/revisioni",
        json={"punti": -50},
    )
    assert revisione.status_code == 201
    assert revisione.json()["punti"] == -50
    assert revisione.json()["tempo_gara"] == bonus.json()["tempo_gara"]
    prima_revisione = await client.post(
        f"/api/gare/{gara_id}/bonus-manuali/incrementale",
        json={"punto_finale": {"sequenza": bonus.json()["sequenza"]}},
    )
    assert prima_revisione.status_code == 200
    assert [
        elemento["punti"] for elemento in prima_revisione.json()["dati"]
    ] == [-75]
    elenco_revisionato = await client.get(f"/api/gare/{gara_id}/bonus-manuali")
    assert {
        elemento["punti"] for elemento in elenco_revisionato.json()["dati"]
    } == {
        -50,
        -25,
    }
    dopo_revisione = await client.post(
        f"/api/gare/{gara_id}/bonus-manuali/incrementale",
        json={"punto_finale": {"sequenza": revisione.json()["sequenza"]}},
    )
    assert dopo_revisione.status_code == 200
    assert sorted(
        elemento["punti"] for elemento in dopo_revisione.json()["dati"]
    ) == [-50, -25]
    eliminazione = await client.delete(
        f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}"
    )
    assert eliminazione.status_code == 204
    eliminazione_nuovo = await client.delete(
        f"/api/gare/{gara_id}/bonus-manuali/{nuovo_bonus.json()['id']}"
    )
    assert eliminazione_nuovo.status_code == 204
    assert (await client.get(f"/api/gare/{gara_id}/bonus-manuali")).json()[
        "dati"
    ] == []
    cronologia = await client.get(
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
            bonus_id=bonus.json()["id"],
            tipo="eliminazione",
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
    classifica = await client.get(f"/api/gare/{gara_id}/classifica-squadre")
    assert classifica.json()["dati"][0]["bonus_manuali"] == 0

    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    await main.crea_utente(
        main.UtenteCreazione(
            nome_utente="inseritore-bonus", password="password"
        ),
        amministratore,
    )
    token = mersenne_backend.persistenza.utente.crea_token(
        "inseritore-bonus", main.impostazioni.ADMIN_PASSWORD, 3600
    )
    inseritore_client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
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
    finally:
        await inseritore_client.aclose()


@pytest.mark.anyio
async def test_contatori_problema_leggibili_dall_api(
    client: httpx.AsyncClient,
) -> None:
    """Espone i contatori aggregati e distinti per squadra."""
    gara = await client.post(
        "/api/gare",
        json={
            "nome": "Gara contatori",
            "criterio_assegnazione_premi": (
                "migliore_risposta_esclusa_prima_classificata"
            ),
        },
    )
    gara_id = gara.json()["id"]
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    squadre = []
    for numero in (1, 2):
        squadra = await client.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": numero, "nome": f"Squadra {numero}"},
        )
        squadre.append(squadra.json()["id"])
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema contatori", "risposta_corretta": 42},
    )
    problema_id = problema.json()["id"]
    jolly = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadre[0]}/jolly",
        json={"problema_id": problema_id},
    )
    assert jolly.status_code == 201
    assert (
        await client.post(f"/api/gare/{gara_id}/fine-inserimenti-jolly")
    ).status_code == 204

    for squadra_id, risposta in (
        (squadre[0], 41),
        (squadre[0], 42),
        (squadre[1], 42),
    ):
        consegna = await client.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={"problema_id": problema_id, "risposta_consegnata": risposta},
        )
        assert consegna.status_code == 201

    contatori = await client.get(f"/api/gare/{gara_id}/contatori-problemi")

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
        "sequenza_prima_risposta_corretta": 5,
        "ha_jolly": True,
        "punteggio_per_premio": 84,
    }


@pytest.mark.anyio
async def test_classifica_vuota_non_assegna_premi(
    client: httpx.AsyncClient,
) -> None:
    """Una gara senza squadre espone una classifica vuota senza premi."""
    gara = await client.post(
        "/api/gare",
        json={
            "nome": "Gara senza squadre",
            "criterio_assegnazione_premi": (
                "migliore_risposta_esclusa_prima_classificata"
            ),
        },
    )
    assert gara.status_code == 201

    classifica = await client.get(
        f"/api/gare/{gara.json()['id']}/classifica-squadre"
    )

    assert classifica.status_code == 200
    assert classifica.json()["dati"] == []


@pytest.mark.anyio
async def test_classifica_gara_leggibile_dall_api(
    client: httpx.AsyncClient,
) -> None:
    """Espone la classifica calcolata dalla proiezione persistita."""
    gara = await client.post("/api/gare", json={"nome": "Gara classifica"})
    gara_id = gara.json()["id"]
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    squadra_id = squadra.json()["id"]
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    jolly = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/jolly",
        json={"problema_id": problema.json()["id"]},
    )
    assert jolly.status_code == 201
    assert (
        await client.post(f"/api/gare/{gara_id}/fine-inserimenti-jolly")
    ).status_code == 204
    consegna = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
        json={
            "problema_id": problema.json()["id"],
            "risposta_consegnata": 42,
        },
    )
    assert consegna.status_code == 201
    bonus = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/bonus-manuali",
        json={"punti": -7},
    )
    assert bonus.status_code == 201

    classifica = await client.get(f"/api/gare/{gara_id}/classifica-squadre")

    assert classifica.status_code == 200
    assert classifica.json()["dati"] == [
        {
            "posizione": 1,
            "squadra_id": squadra_id,
            "punti_iniziali": 10,
            "punti_problemi": 40,
            "penalita_punti_per_risposte_errate": 0,
            "bonus_punti_per_ordine_risposte_corrette": 40,
            "bonus_punti_per_soluzione_completa": 50,
            "bonus_manuali": -7,
            "punteggio_totale": 133,
            "premio_assegnato": False,
            "premio_problema_id": None,
            "punteggio_premio": None,
        }
    ]


@pytest.mark.anyio
async def test_classifica_visualizza_zero_ma_ordina_i_punteggi_algebrici(
    client: httpx.AsyncClient,
) -> None:
    """L'API tronca a zero senza perdere l'ordine algebrico."""
    gara = await client.post(
        "/api/gare", json={"nome": "Gara punteggi negativi"}
    )
    gara_id = gara.json()["id"]
    squadre = []
    for numero in (1, 2, 3):
        risposta = await client.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": numero, "nome": f"Squadra {numero}"},
        )
        squadre.append(risposta.json()["id"])
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    for squadra_id, punti in zip(squadre, (-10, -5, 0), strict=True):
        risposta = await client.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/bonus-manuali",
            json={"punti": punti},
        )
        assert risposta.status_code == 201

    classifica = await client.get(f"/api/gare/{gara_id}/classifica-squadre")

    assert classifica.status_code == 200
    assert [
        riga["squadra_id"] for riga in classifica.json()["dati"]
    ] == squadre[::-1]
    assert [riga["punteggio_totale"] for riga in classifica.json()["dati"]] == [
        0,
        0,
        0,
    ]

    classifica_incrementale = await client.post(
        f"/api/gare/{gara_id}/classifica-squadre/incrementale",
        json={"punto_finale": {}},
    )

    assert classifica_incrementale.status_code == 200
    assert [
        riga["squadra_id"] for riga in classifica_incrementale.json()["dati"]
    ] == squadre[::-1]
    assert [
        riga["punteggio_totale"]
        for riga in classifica_incrementale.json()["dati"]
    ] == [0, 0, 0]


@pytest.mark.anyio
async def test_gara_persiste_e_revisiona_i_criteri_spareggio(
    client: httpx.AsyncClient,
) -> None:
    """I criteri di spareggio sono configurabili e storicizzati."""
    gara = await client.post(
        "/api/gare",
        json={
            "nome": "Gara spareggi",
            "criteri_spareggio": [
                "punteggi_problemi",
                "punteggio_jolly",
                "numero_squadra",
            ],
        },
    )
    gara_id = gara.json()["id"]

    assert gara.status_code == 201
    assert gara.json()["criteri_spareggio"] == [
        "punteggi_problemi",
        "punteggio_jolly",
        "numero_squadra",
    ]

    revisione = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"criteri_spareggio": ["numero_squadra"]},
    )

    assert revisione.status_code == 201
    gare = await client.get("/api/gare")
    assert gare.json()[0]["criteri_spareggio"] == ["numero_squadra"]


@pytest.mark.anyio
async def test_gara_persiste_e_revisiona_il_criterio_dei_premi(
    client: httpx.AsyncClient,
) -> None:
    """Il criterio dei premi è opzionale e revisionabile."""
    gara = await client.post(
        "/api/gare",
        json={
            "nome": "Gara premi",
            "criterio_assegnazione_premi": (
                "migliore_risposta_esclusa_prima_classificata"
            ),
        },
    )
    assert gara.status_code == 201
    gara_id = gara.json()["id"]
    assert (
        gara.json()["criterio_assegnazione_premi"]
        == "migliore_risposta_esclusa_prima_classificata"
    )

    revisione = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"criterio_assegnazione_premi": None},
    )

    assert revisione.status_code == 201
    gare = await client.get("/api/gare")
    assert gare.json()[0]["criterio_assegnazione_premi"] is None


@pytest.mark.anyio
async def test_classifica_assegna_il_premio_esclusa_la_prima(
    client: httpx.AsyncClient,
) -> None:
    """Il premio identifica squadra, problema e punteggio della risposta."""
    gara = await client.post(
        "/api/gare",
        json={
            "nome": "Gara premio",
            "criterio_assegnazione_premi": (
                "migliore_risposta_esclusa_prima_classificata"
            ),
        },
    )
    gara_id = gara.json()["id"]
    squadre = []
    for numero in (1, 2):
        squadra = await client.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": numero, "nome": f"Squadra {numero}"},
        )
        squadre.append(squadra.json()["id"])
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={
            "nome": "Problema premio",
            "risposta_corretta": 42,
            "valore_iniziale": 10,
        },
    )
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    for squadra_id in (squadre[0],):
        consegna = await client.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={
                "problema_id": problema.json()["id"],
                "risposta_consegnata": 42,
            },
        )
        assert consegna.status_code == 201
    risposta_errata = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadre[1]}/consegne",
        json={
            "problema_id": problema.json()["id"],
            "risposta_consegnata": 41,
        },
    )
    assert risposta_errata.status_code == 201
    consegna = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadre[1]}/consegne",
        json={
            "problema_id": problema.json()["id"],
            "risposta_consegnata": 42,
        },
    )
    assert consegna.status_code == 201

    classifica = await client.get(f"/api/gare/{gara_id}/classifica-squadre")
    righe = {riga["squadra_id"]: riga for riga in classifica.json()["dati"]}

    assert righe[squadre[0]]["premio_assegnato"] is False
    assert righe[squadre[1]]["premio_assegnato"] is True
    assert righe[squadre[1]]["premio_problema_id"] == problema.json()["id"]
    assert righe[squadre[1]]["punteggio_premio"] == 25
    assert righe[squadre[1]]["penalita_punti_per_risposte_errate"] == -10


@pytest.mark.anyio
async def test_premio_a_parita_va_alla_risposta_consegnata_prima(
    client: httpx.AsyncClient,
) -> None:
    """A parità di premio prevale la prima risposta consegnata."""
    gara = await client.post(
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
        squadra = await client.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": numero, "nome": f"Squadra {numero}"},
        )
        squadre.append(squadra.json()["id"])
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={
            "nome": "Problema parità premio",
            "risposta_corretta": 42,
            "valore_iniziale": 10,
        },
    )
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    for squadra_id in squadre:
        risposta = await client.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={
                "problema_id": problema.json()["id"],
                "risposta_consegnata": 42,
            },
        )
        assert risposta.status_code == 201
    bonus = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadre[0]}/bonus-manuali",
        json={"punti": 10},
    )
    assert bonus.status_code == 201

    classifica = await client.get(f"/api/gare/{gara_id}/classifica-squadre")
    righe = {riga["squadra_id"]: riga for riga in classifica.json()["dati"]}

    assert righe[squadre[0]]["premio_assegnato"] is False
    assert righe[squadre[1]]["premio_assegnato"] is True
    assert righe[squadre[2]]["premio_assegnato"] is False


@pytest.mark.anyio
async def test_jolly_dopo_corretta_non_raddoppia_il_punteggio_precedente(
    client: httpx.AsyncClient,
) -> None:
    """Il jolly non modifica il punteggio maturato prima della scelta."""
    gara = await client.post("/api/gare", json={"nome": "Gara jolly dopo"})
    gara_id = gara.json()["id"]
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra"},
    )
    squadra_id = squadra.json()["id"]
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    problema_id = problema.json()["id"]
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    risposta_corretta = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
        json={"problema_id": problema_id, "risposta_consegnata": 42},
    )
    assert risposta_corretta.status_code == 201
    jolly = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/jolly",
        json={"problema_id": problema_id},
    )
    assert jolly.status_code == 201
    assert (
        await client.post(f"/api/gare/{gara_id}/fine-inserimenti-jolly")
    ).status_code == 204

    classifica = await client.get(f"/api/gare/{gara_id}/classifica-squadre")

    assert classifica.status_code == 200
    assert classifica.json()["dati"][0]["punti_problemi"] == 20
    assert (
        classifica.json()["dati"][0]["bonus_punti_per_ordine_risposte_corrette"]
        == 20
    )


@pytest.mark.anyio
async def test_classifica_applica_il_jolly_solo_alle_consegne_successive(
    client: httpx.AsyncClient,
) -> None:
    """Il jolly moltiplica i contributi maturati dopo la scelta."""
    gara = await client.post("/api/gare", json={"nome": "Gara jolly consegne"})
    gara_id = gara.json()["id"]
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra"},
    )
    squadra_id = squadra.json()["id"]
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    problema_id = problema.json()["id"]
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204

    prima_risposta = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
        json={"problema_id": problema_id, "risposta_consegnata": 41},
    )
    assert prima_risposta.status_code == 201
    jolly = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/jolly",
        json={"problema_id": problema_id},
    )
    assert jolly.status_code == 201
    seconda_risposta = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
        json={"problema_id": problema_id, "risposta_consegnata": 40},
    )
    assert seconda_risposta.status_code == 201
    risposta_corretta = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
        json={"problema_id": problema_id, "risposta_consegnata": 42},
    )
    assert risposta_corretta.status_code == 201
    revisione_amministrativa = await client.post(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
        json={"problema_id": problema_id},
    )
    assert revisione_amministrativa.status_code == 201
    assert (
        await client.post(f"/api/gare/{gara_id}/fine-inserimenti-jolly")
    ).status_code == 204

    classifica = await client.get(f"/api/gare/{gara_id}/classifica-squadre")

    assert classifica.status_code == 200
    assert classifica.json()["dati"][0]["punti_problemi"] == 44
    assert (
        classifica.json()["dati"][0]["bonus_punti_per_ordine_risposte_corrette"]
        == 40
    )
    assert (
        classifica.json()["dati"][0]["penalita_punti_per_risposte_errate"]
        == -30
    )


@pytest.mark.anyio
async def test_jolly_rifiutato_dopo_risposta_corretta(
    client: httpx.AsyncClient,
) -> None:
    """Una squadra non può scegliere il jolly dopo una risposta corretta."""
    gara = await client.post("/api/gare", json={"nome": "Gara jolly limite"})
    gara_id = gara.json()["id"]
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra"},
    )
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    consegna = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={
            "problema_id": problema.json()["id"],
            "risposta_consegnata": 42,
        },
    )
    assert consegna.status_code == 201
    jolly = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/jolly",
        json={"problema_id": problema.json()["id"]},
    )
    assert jolly.status_code == 201


@pytest.mark.anyio
async def test_classifica_include_squadra_ospite_ma_non_contatori_globali(
    client: httpx.AsyncClient,
) -> None:
    """La squadra ospite ha punti propri ma non altera i contatori globali."""
    gara = await client.post("/api/gare", json={"nome": "Gara ospiti"})
    gara_id = gara.json()["id"]
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra", "ospite": False},
    )
    ospite = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 2, "nome": "Ospite", "ospite": True},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204

    for squadra_id in (squadra.json()["id"], ospite.json()["id"]):
        consegna = await client.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={
                "problema_id": problema.json()["id"],
                "risposta_consegnata": 42,
            },
        )
        assert consegna.status_code == 201

    classifica = await client.get(f"/api/gare/{gara_id}/classifica-squadre")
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

    contatori = await client.get(f"/api/gare/{gara_id}/contatori-problemi")
    assert contatori.status_code == 200
    assert contatori.json()["dati"][0]["risposte_corrette"] == 1
    assert (
        contatori.json()["dati"][0]["per_squadra"][str(ospite.json()["id"])][
            "risposte_corrette"
        ]
        == 1
    )
    revisione = await client.post(
        f"/api/gare/{gara_id}/squadre/{ospite.json()['id']}"
        "/revisioni-parametri",
        json={"ospite": False},
    )
    assert revisione.status_code == 201
    classifica_revisionata = await client.get(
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
    contatori_revisionati = await client.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )
    assert contatori_revisionati.json()["dati"][0]["risposte_corrette"] == 2


@pytest.mark.anyio
async def test_amministratore_legge_la_cronologia_dei_parametri_della_squadra(
    client: httpx.AsyncClient,
) -> None:
    """L'amministratore può leggere le revisioni ordinate della squadra."""
    gara = await client.post("/api/gare", json={"nome": "Gara cronologia"})
    squadra = await client.post(
        f"/api/gare/{gara.json()['id']}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    await client.post(
        f"/api/gare/{gara.json()['id']}/squadre/{squadra.json()['id']}"
        "/revisioni-parametri",
        json={"nome": "Squadra aggiornata"},
    )

    cronologia = await client.get(
        f"/api/gare/{gara.json()['id']}/squadre/{squadra.json()['id']}"
        "/revisioni-parametri"
    )

    assert cronologia.status_code == 200
    assert len(cronologia.json()) == 1
    assert cronologia.json()[0]["nome"] == "Squadra aggiornata"


@pytest.mark.anyio
async def test_inseritore_non_legge_la_cronologia_dei_parametri_della_squadra(
    client: httpx.AsyncClient,
) -> None:
    """La cronologia dei parametri è riservata all'amministratore."""
    gara = await client.post("/api/gare", json={"nome": "Gara riservata"})
    squadra = await client.post(
        f"/api/gare/{gara.json()['id']}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    utente = await client.post(
        "/api/utenti",
        json={"nome_utente": "lettore-inseritore", "password": "segreta"},
    )
    token = mersenne_backend.persistenza.utente.crea_token(
        "lettore-inseritore", main.impostazioni.ADMIN_PASSWORD, 3600
    )

    cronologia = await client.get(
        f"/api/gare/{gara.json()['id']}/squadre/{squadra.json()['id']}"
        "/revisioni-parametri",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert utente.status_code == 201
    assert cronologia.status_code == 403


@pytest.mark.anyio
async def test_classifica_applica_la_crescita_temporale_del_problema(
    client: httpx.AsyncClient,
) -> None:
    """La classifica usa il valore maturato nella fase di crescita corrente."""
    gara = await client.post("/api/gare", json={"nome": "Gara temporale"})
    gara_id = gara.json()["id"]
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(hours=3),
        sequenza=2,
    )
    consegna = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={
            "problema_id": problema.json()["id"],
            "risposta_consegnata": 42,
        },
    )
    assert consegna.status_code == 201

    revisione = await client.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 42,
            "tempo_gara_millisecondi": 120_000,
        },
    )
    assert revisione.status_code == 201

    classifica = await client.get(f"/api/gare/{gara_id}/classifica-squadre")

    assert classifica.status_code == 200
    assert classifica.json()["dati"][0]["punti_problemi"] == 120


@pytest.mark.anyio
async def test_classifica_ordina_i_problemi_con_i_numeri_revisionati(
    client: httpx.AsyncClient,
) -> None:
    """La classifica ordina i punteggi con i numeri effettivi dei problemi."""
    gara = await client.post(
        "/api/gare",
        json={"nome": "Gara numeri problemi"},
    )
    gara_id = gara.json()["id"]
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    problemi = []
    for numero, risposta, valore in ((1, 41, 10), (2, 42, 20)):
        problema = await client.post(
            f"/api/gare/{gara_id}/problemi",
            json={
                "nome": f"Problema {numero}",
                "risposta_corretta": risposta,
                "valore_iniziale": valore,
            },
        )
        problemi.append((problema.json(), risposta))
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    for problema, risposta in problemi:
        consegna = await client.post(
            f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
            json={
                "problema_id": problema["id"],
                "risposta_consegnata": risposta,
            },
        )
        assert consegna.status_code == 201
    for (problema, _), numero in zip(problemi, (2, 1), strict=True):
        revisione = await client.post(
            f"/api/gare/{gara_id}/problemi/{problema['id']}/revisioni-parametri",
            json={"num": numero},
        )
        assert revisione.status_code == 201

    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara_id,
            mersenne_backend.dominio.punto_gara.PuntoGara(),
        )
    )
    classifica = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara_id, punto_proiezione=punto_proiezione
        )
    )

    assert classifica[0][1].punti_problemi == 30


@pytest.mark.anyio
async def test_classifica_rifiuta_gara_inesistente(
    client: httpx.AsyncClient,
) -> None:
    """La classifica segnala una gara inesistente."""
    risposta = await client.get("/api/gare/999999/classifica-squadre")

    assert risposta.status_code == 404


@pytest.mark.anyio
async def test_classifica_leggibile_senza_autenticazione(
    client: httpx.AsyncClient,
) -> None:
    """La classifica è disponibile in sola lettura senza token."""
    gara = await client.post("/api/gare", json={"nome": "Gara pubblica"})
    gara_id = gara.json()["id"]
    lettore = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.app),
        base_url="http://test",
    )
    try:
        risposta = await lettore.get(f"/api/gare/{gara_id}/classifica-squadre")
    finally:
        await lettore.aclose()

    assert risposta.status_code == 200
    assert risposta.json()["dati"] == []


@pytest.mark.anyio
async def test_amministratore_storicizza_i_parametri_del_problema(
    client: httpx.AsyncClient,
) -> None:
    """Una nuova risposta corretta è registrata con una sequenza propria."""
    gara = await client.post("/api/gare", json={"nome": "Gara parametro"})
    gara_id = gara.json()["id"]
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 41},
    )

    revisione = await client.post(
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
    assert revisione.json()["sequenza"] == 1
    sostituzione = await client.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"nome": "Problema sostituito"},
    )
    assert sostituzione.status_code == 201
    assert (
        sostituzione.json()["revisione_precedente_id"] == revisione.json()["id"]
    )
    assert sostituzione.json()["revisione_precedente_tipo"] == "unaria"
    invalida = await client.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"revisione_precedente_id": 999999},
    )
    assert invalida.status_code == 422
    solo_tipo = await client.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"revisione_precedente_tipo": "unaria"},
    )
    assert solo_tipo.status_code == 422
    problemi = await client.get(f"/api/gare/{gara_id}/problemi")
    assert problemi.json()["dati"][0]["nome"] == "Problema sostituito"
    assert problemi.json()["dati"][0]["valore_iniziale"] == 25


@pytest.mark.anyio
async def test_amministratore_legge_la_cronologia_dei_parametri_del_problema(
    client: httpx.AsyncClient,
) -> None:
    """L'amministratore può leggere le revisioni ordinate del problema."""
    gara = await client.post("/api/gare", json={"nome": "Gara cronologia"})
    problema = await client.post(
        f"/api/gare/{gara.json()['id']}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 41},
    )
    problema_id = problema.json()["id"]
    await client.post(
        f"/api/gare/{gara.json()['id']}/problemi/{problema_id}/"
        "revisioni-parametri",
        json={"risposta_corretta": 42},
    )

    cronologia = await client.get(
        f"/api/gare/{gara.json()['id']}/problemi/{problema_id}/"
        "revisioni-parametri"
    )

    assert cronologia.status_code == 200
    assert len(cronologia.json()) == 1
    assert cronologia.json()[0]["risposta_corretta"] == 42


@pytest.mark.anyio
async def test_scambio_problemi_usa_una_revisione_multiaria(
    client: httpx.AsyncClient,
) -> None:
    """Uno scambio conserva i predecessori e consuma una sola sequenza."""
    gara = await client.post("/api/gare", json={"nome": "Gara multiaria"})
    gara_id = gara.json()["id"]
    problemi = []
    for numero in (1, 2):
        risposta = await client.post(
            f"/api/gare/{gara_id}/problemi",
            json={"nome": f"Problema {numero}", "risposta_corretta": numero},
        )
        problemi.append(risposta.json())
    prima_revisione = await client.post(
        f"/api/gare/{gara_id}/problemi/{problemi[0]['id']}/revisioni-parametri",
        json={"nome": "Problema uno modificato"},
    )
    assert prima_revisione.status_code == 201
    scambio = await client.post(
        f"/api/gare/{gara_id}/problemi/{problemi[0]['id']}/revisioni-parametri",
        json={"num": 2, "risposta_corretta": 101, "valore_iniziale": 31},
    )

    assert scambio.status_code == 201
    dati_scambio = scambio.json()
    assert dati_scambio["problemi_id"] == [problemi[0]["id"], problemi[1]["id"]]
    assert dati_scambio["num"] == [2, 1]
    assert dati_scambio["nomi"] == [None, None]
    assert dati_scambio["risposte_corrette"] == [101, None]
    assert dati_scambio["valori_iniziali"] == [31, None]
    assert dati_scambio["sequenza"] == 2
    assert dati_scambio["revisioni_precedenti_tipo"] == ["unaria", None]
    assert dati_scambio["revisioni_precedenti_id"] == [
        prima_revisione.json()["id"],
        None,
    ]
    prima = await mersenne_backend.persistenza.problema.proietta_problemi(
        gara_id,
        mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=1,
            tempo=None,
        ),
    )
    assert {problema.id: problema.num for problema in prima} == {
        problemi[0]["id"]: 1,
        problemi[1]["id"]: 2,
    }
    assert (
        next(
            problema for problema in prima if problema.id == problemi[0]["id"]
        ).nome
        == "Problema uno modificato"
    )
    dopo = await mersenne_backend.persistenza.problema.proietta_problemi(
        gara_id,
        mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=2,
            tempo=None,
        ),
    )
    assert {problema.id: problema.num for problema in dopo} == {
        problemi[0]["id"]: 2,
        problemi[1]["id"]: 1,
    }
    problema_dopo = next(
        problema for problema in dopo if problema.id == problemi[0]["id"]
    )
    assert problema_dopo.risposta_corretta == 101
    assert problema_dopo.valore_iniziale == 31
    cronologia_primo = await client.get(
        f"/api/gare/{gara_id}/problemi/{problemi[0]['id']}/revisioni-parametri"
    )
    cronologia_secondo = await client.get(
        f"/api/gare/{gara_id}/problemi/{problemi[1]['id']}/revisioni-parametri"
    )
    assert cronologia_primo.json()[-1]["id"] == dati_scambio["id"]
    assert cronologia_secondo.json()[-1]["id"] == dati_scambio["id"]
    revisione_successiva = await client.post(
        f"/api/gare/{gara_id}/problemi/{problemi[0]['id']}/revisioni-parametri",
        json={"nome": "Problema uno finale"},
    )
    assert revisione_successiva.status_code == 201
    assert (
        revisione_successiva.json()["revisione_precedente_tipo"] == "multiaria"
    )
    assert (
        revisione_successiva.json()["revisione_precedente_id"]
        == dati_scambio["id"]
    )
    stato_finale = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara_id,
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=revisione_successiva.json()["sequenza"],
                tempo=None,
            ),
        )
    )
    problema_finale = next(
        problema
        for problema in stato_finale
        if problema.id == problemi[0]["id"]
    )
    assert problema_finale.nome == "Problema uno finale"
    assert problema_finale.num == 2
    assert problema_finale.risposta_corretta == 101
    assert problema_finale.valore_iniziale == 31


@pytest.mark.anyio
async def test_revisioni_parametri_problema_non_condividono_la_sequenza(
    client: httpx.AsyncClient,
) -> None:
    """La stessa gara non può avere due revisioni con la stessa sequenza."""
    gara = await client.post("/api/gare", json={"nome": "Gara sequenza"})
    gara_id = gara.json()["id"]
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 41},
    )
    revisione = await client.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"risposta_corretta": 42},
    )
    modello = await (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema
    ).get(id=revisione.json()["id"])
    problema_modello = await modello.problema
    inseritore = await modello.inseritore

    with pytest.raises(tortoise.exceptions.IntegrityError):
        await (
            mersenne_backend.persistenza.problema.RevisioneUnariaProblema
        ).create(
            gara_id=gara_id,
            problema_id=problema_modello.id,
            inseritore_id=inseritore.id,
            risposta_corretta=43,
            sequenza=modello.sequenza,
        )


@pytest.mark.anyio
async def test_revisione_problema_invalida_annulla_revisione_e_sequenza(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Una revisione invalida annulla anche la sequenza assegnata."""
    gara = await client.post("/api/gare", json={"nome": "Gara rollback"})
    gara_id = gara.json()["id"]
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )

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
                gara_id,
                punto_proiezione,
                connessione=connessione,
            )
        raise ValueError("Configurazione del problema non valida")

    monkeypatch.setattr(
        mersenne_backend.persistenza.problema,
        "proietta_problemi",
        proiezione_invalida,
    )
    revisione_invalida = await client.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"nome": "Problema revisionato"},
    )

    assert revisione_invalida.status_code == 422
    revisioni = mersenne_backend.persistenza.problema.RevisioneUnariaProblema
    assert await revisioni.filter(gara_id=gara_id).count() == 0

    monkeypatch.undo()
    revisione_valida = await client.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"nome": "Problema revisionato"},
    )
    assert revisione_valida.status_code == 201
    assert revisione_valida.json()["sequenza"] == 1


@pytest.mark.anyio
async def test_revisione_problema_rifiuta_nome_di_solispazi(
    client: httpx.AsyncClient,
) -> None:
    """Un nome privo di caratteri non modifica il problema né la sequenza."""
    gara = await client.post("/api/gare", json={"nome": "Gara nome"})
    gara_id = gara.json()["id"]
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema originale", "risposta_corretta": 42},
    )

    revisione = await client.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"nome": "   "},
    )

    assert revisione.status_code == 422
    revisione_unaria = (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema
    )
    assert (await revisione_unaria.filter(gara_id=gara_id).count()) == 0
    problemi_effettivi = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara_id,
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara_id,
                None,
            ),
        )
    )
    assert problemi_effettivi[0].nome == "Problema originale"

    revisione_valida = await client.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"nome": "Problema modificato"},
    )
    assert revisione_valida.status_code == 201
    assert revisione_valida.json()["sequenza"] == 1


@pytest.mark.anyio
async def test_revisione_squadra_rifiuta_nome_di_solispazi(
    client: httpx.AsyncClient,
) -> None:
    """Una revisione invalida non consuma la sequenza della gara."""
    gara = await client.post("/api/gare", json={"nome": "Gara squadra"})
    gara_id = gara.json()["id"]
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra originale"},
    )

    revisione = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}"
        "/revisioni-parametri",
        json={"nome": "   "},
    )

    assert revisione.status_code == 422
    revisioni_unarie = (
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra
    )
    assert await revisioni_unarie.filter(gara_id=gara_id).count() == 0
    squadre_effettive = await client.get(f"/api/gare/{gara_id}/squadre")
    assert squadre_effettive.json()["dati"][0]["nome"] == "Squadra originale"
    revisione_valida = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}"
        "/revisioni-parametri",
        json={"nome": "Squadra modificata"},
    )
    assert revisione_valida.status_code == 201
    assert revisione_valida.json()["sequenza"] == 1


@pytest.mark.anyio
async def test_revisione_multiaria_squadre_invalida_annulla_tutto(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un errore nel replay annulla una revisione multiaria di squadre."""
    gara = await client.post("/api/gare", json={"nome": "Gara squadre"})
    gara_id = gara.json()["id"]
    squadre = [
        await client.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": numero, "nome": f"Squadra {numero}"},
        )
        for numero in (1, 2)
    ]
    proietta_squadre = mersenne_backend.persistenza.squadra.proietta_squadre
    numero_chiamate = 0

    async def proiezione_invalida(
        gara_id: int,
        punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
        connessione: tortoise.backends.base.client.BaseDBAsyncClient
        | None = None,
    ) -> list[mersenne_backend.dominio.squadra.Squadra]:
        nonlocal numero_chiamate
        numero_chiamate += 1
        if numero_chiamate == 1:
            return await proietta_squadre(
                gara_id,
                punto_proiezione,
                connessione=connessione,
            )
        raise ValueError("Configurazione della squadra non valida")

    monkeypatch.setattr(
        mersenne_backend.persistenza.squadra,
        "proietta_squadre",
        proiezione_invalida,
    )
    revisione = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadre[0].json()['id']}"
        "/revisioni-parametri",
        json={"num": 2},
    )

    assert revisione.status_code == 422
    revisioni_unarie = (
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra
    )
    revisioni_multiarie = (
        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra
    )
    assert await revisioni_unarie.filter(gara_id=gara_id).count() == 0
    assert await revisioni_multiarie.filter(gara_id=gara_id).count() == 0
    monkeypatch.undo()
    squadre_effettive = await client.get(f"/api/gare/{gara_id}/squadre")
    assert [
        (squadra["num"], squadra["nome"])
        for squadra in squadre_effettive.json()["dati"]
    ] == [(1, "Squadra 1"), (2, "Squadra 2")]

    revisione_valida = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadre[0].json()['id']}"
        "/revisioni-parametri",
        json={"num": 2},
    )
    assert revisione_valida.status_code == 201
    assert revisione_valida.json()["sequenza"] == 1


@pytest.mark.anyio
async def test_revisione_multiaria_invalida_annulla_revisione_e_sequenza(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un errore nel replay annulla anche una revisione multiaria."""
    gara = await client.post("/api/gare", json={"nome": "Gara multiaria"})
    gara_id = gara.json()["id"]
    problemi = [
        await client.post(
            f"/api/gare/{gara_id}/problemi",
            json={"nome": f"Problema {numero}", "risposta_corretta": numero},
        )
        for numero in (1, 2)
    ]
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
                gara_id,
                punto_proiezione,
                connessione=connessione,
            )
        raise ValueError("Configurazione dei problemi non valida")

    monkeypatch.setattr(
        mersenne_backend.persistenza.problema,
        "proietta_problemi",
        proiezione_invalida,
    )
    revisione = await client.post(
        f"/api/gare/{gara_id}/problemi/{problemi[0].json()['id']}/"
        "revisioni-parametri",
        json={"num": 2},
    )

    assert revisione.status_code == 422
    revisione_unaria = (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema
    )
    revisione_multiaria = (
        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema
    )
    assert (await revisione_unaria.filter(gara_id=gara_id).count()) == 0
    assert (await revisione_multiaria.filter(gara_id=gara_id).count()) == 0

    monkeypatch.undo()
    revisione_valida = await client.post(
        f"/api/gare/{gara_id}/problemi/{problemi[0].json()['id']}/"
        "revisioni-parametri",
        json={"num": 2},
    )
    assert revisione_valida.status_code == 201
    assert revisione_valida.json()["sequenza"] == 1


@pytest.mark.anyio
async def test_revisione_parametro_aggiorna_i_contatori(
    client: httpx.AsyncClient,
) -> None:
    """Una risposta corretta modificata ricalcola i contatori storici."""
    gara = await client.post("/api/gare", json={"nome": "Gara ricalcolo"})
    gara_id = gara.json()["id"]
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 41},
    )
    problema_id = problema.json()["id"]
    consegna = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema_id, "risposta_consegnata": 42},
    )
    assert consegna.json()["corretta"] is False

    revisione = await client.post(
        f"/api/gare/{gara_id}/problemi/{problema_id}/revisioni-parametri",
        json={"risposta_corretta": 42, "valore_iniziale": 30},
    )
    assert revisione.status_code == 201
    contatori = await client.get(f"/api/gare/{gara_id}/contatori-problemi")

    assert contatori.json()["dati"][0]["risposte_corrette"] == 1
    assert contatori.json()["dati"][0]["risposte_errate"] == 0
    assert contatori.json()["dati"][0]["valore_iniziale"] == 30
    assert (
        contatori.json()["dati"][0]["incremento_punti_per_risposte_errate"] == 0
    )
    assert contatori.json()["dati"][0]["per_squadra"][
        str(squadra.json()["id"])
    ] == {
        "risposte_corrette": 1,
        "risposte_errate": 0,
        "punti_problema": 30,
        "penalita_punti_per_risposte_errate": 0,
        "bonus_punti_per_ordine_risposte_corrette": 20,
        "sequenza_prima_risposta_corretta": 2,
        "ha_jolly": False,
        "punteggio_per_premio": None,
    }


@pytest.mark.anyio
async def test_eliminazione_consegna_esclude_dai_contatori(
    client: httpx.AsyncClient,
) -> None:
    """Una consegna eliminata non contribuisce più ai contatori."""
    gara = await client.post("/api/gare", json={"nome": "Gara eliminazione"})
    gara_id = gara.json()["id"]
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(hours=3),
        sequenza=1,
    )
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    consegna = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )

    revisione_oltre_durata = await client.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 42,
            "tempo_gara_millisecondi": 7_200_001,
        },
    )
    assert revisione_oltre_durata.status_code == 201

    revisione = await client.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )
    assert revisione.status_code == 201
    contatori = await client.get(f"/api/gare/{gara_id}/contatori-problemi")

    assert contatori.json()["dati"][0]["risposte_corrette"] == 0
    assert contatori.json()["dati"][0]["risposte_errate"] == 0


@pytest.mark.anyio
async def test_consegna_squadra_ospite_esclusa_dai_contatori_globali(
    client: httpx.AsyncClient,
) -> None:
    """Una risposta ospite non modifica i contatori globali della gara."""
    gara = await client.post("/api/gare", json={"nome": "Gara ospite"})
    gara_id = gara.json()["id"]
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra ospite", "ospite": True},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    consegna = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201

    contatori = await client.get(f"/api/gare/{gara_id}/contatori-problemi")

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
        "punteggio_per_premio": None,
    }


@pytest.mark.anyio
async def test_contatori_contano_le_risposte_errate_successive(
    client: httpx.AsyncClient,
) -> None:
    """Le risposte errate successive alla prima corretta sono conteggiate."""
    gara = await client.post("/api/gare", json={"nome": "Gara successive"})
    gara_id = gara.json()["id"]
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    url = f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne"
    for risposta in (41, 42, 41, 42):
        consegna = await client.post(
            url,
            json={
                "problema_id": problema.json()["id"],
                "risposta_consegnata": risposta,
            },
        )
        assert consegna.status_code == 201

    contatori = await client.get(f"/api/gare/{gara_id}/contatori-problemi")

    assert contatori.json()["dati"][0]["risposte_corrette"] == 1
    assert contatori.json()["dati"][0]["risposte_errate"] == 2
    assert (
        contatori.json()["dati"][0]["per_squadra"][str(squadra.json()["id"])][
            "penalita_punti_per_risposte_errate"
        ]
        == -20
    )


@pytest.mark.anyio
async def test_contatori_problema_sono_pubblici(
    client: httpx.AsyncClient,
) -> None:
    """I contatori di un problema sono leggibili senza autenticazione."""
    gara = await client.post("/api/gare", json={"nome": "Gara pubblica"})
    gara_id = gara.json()["id"]
    await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    pubblico = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.app),
        base_url="http://test",
    )
    try:
        contatori = await pubblico.get(
            f"/api/gare/{gara_id}/contatori-problemi"
        )
    finally:
        await pubblico.aclose()

    assert contatori.status_code == 200
    assert contatori.json()["dati"][0]["risposte_corrette"] == 0


@pytest.mark.anyio
async def test_contatori_restituiscono_lista_vuota_se_la_gara_non_ha_problemi(
    client: httpx.AsyncClient,
) -> None:
    """Una gara senza problemi restituisce una lista vuota."""
    gara = await client.post("/api/gare", json={"nome": "Gara senza problemi"})
    gara_id = gara.json()["id"]

    contatori = await client.get(f"/api/gare/{gara_id}/contatori-problemi")

    assert contatori.status_code == 200
    assert contatori.json()["dati"] == []


@pytest.mark.anyio
async def test_contatori_rifiutano_una_gara_inesistente(
    client: httpx.AsyncClient,
) -> None:
    """Una gara inesistente produce una risposta 404."""
    contatori = await client.get("/api/gare/999999/contatori-problemi")

    assert contatori.status_code == 404


@pytest.mark.anyio
async def test_contatori_usano_incremento_persistito_della_gara(
    client: httpx.AsyncClient,
) -> None:
    """Il valore statico usa l'incremento memorizzato nella gara."""
    gara = await client.post("/api/gare", json={"nome": "Gara incremento"})
    gara_id = gara.json()["id"]
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    revisione = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette": 1,  # noqa: E501
            "incremento_punti_problema_per_risposta_errata": 5,
        },
    )
    assert revisione.status_code == 201
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={
            "nome": "Problema 1",
            "risposta_corretta": 42,
            "valore_iniziale": 30,
        },
    )
    await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={
            "problema_id": problema.json()["id"],
            "risposta_consegnata": 41,
        },
    )

    contatori = await client.get(f"/api/gare/{gara_id}/contatori-problemi")

    assert (
        contatori.json()["dati"][0]["incremento_punti_per_risposte_errate"] == 5
    )


@pytest.mark.anyio
async def test_contatori_calcolano_la_crescita_temporale(
    client: httpx.AsyncClient,
) -> None:
    """Il valore temporale cresce con i minuti effettivi di gara."""
    gara = await client.post("/api/gare", json={"nome": "Gara temporale"})
    gara_id = gara.json()["id"]
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(minutes=2),
        sequenza=1,
    )
    await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.filter(
        gara_id=gara_id
    ).update(ultima=1)
    await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema temporale", "risposta_corretta": 42},
    )

    contatori = await client.get(f"/api/gare/{gara_id}/contatori-problemi")

    assert (
        contatori.json()["dati"][0]["incremento_punti_per_risposte_errate"] == 0
    )
    assert contatori.json()["dati"][0]["crescita_punti_per_tempo"] == 2
    assert contatori.json()["punto_corrente"]["sequenza"] == 1
    assert contatori.json()["punto_corrente"]["tempo"] != "00:00:00"


@pytest.mark.anyio
async def test_viste_correnti_calcolano_la_crescita_a_sequenza_invariata(
    client: httpx.AsyncClient,
) -> None:
    """La crescita temporale non richiede un nuovo evento nella cronologia."""
    gara = await client.post(
        "/api/gare",
        json={
            "nome": "Crescita senza eventi",
            "intervallo_incremento_punti_problema_secondi": 10,
            "incremento_punti_problema_per_intervallo": 2,
        },
    )
    gara_id = gara.json()["id"]
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(seconds=30),
        sequenza=1,
    )
    await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.filter(
        gara_id=gara_id
    ).update(ultima=2)
    await mersenne_backend.persistenza.consegna.Consegna.create(
        gara_id=gara_id,
        squadra_id=squadra.json()["id"],
        problema_id=problema.json()["id"],
        inseritore_id=(
            await mersenne_backend.persistenza.utente.Utente.get(
                nome_utente="admin"
            )
        ).id,
        risposta_consegnata=42,
        sequenza=2,
        tempo_gara_millisecondi=0,
    )

    punteggi = await client.get(f"/api/gare/{gara_id}/punteggi-problemi")
    classifica_unica = await client.get(f"/api/gare/{gara_id}/classifica-unica")

    assert punteggi.status_code == 200
    assert classifica_unica.status_code == 200
    assert punteggi.json()["punto_corrente"]["sequenza"] == 2
    assert classifica_unica.json()["punto_corrente"]["sequenza"] == 2
    assert punteggi.json()["dati"][0]["valore_problema"] == 26
    assert (
        classifica_unica.json()["punteggi_problemi"][0]["valore_problema"] == 26
    )
    assert (
        classifica_unica.json()["classifica_squadre"][0]["punti_problemi"] == 26
    )


@pytest.mark.anyio
async def test_viste_non_crescono_dopo_il_termine_della_gara(
    client: httpx.AsyncClient,
) -> None:
    """Il termine non fa avanzare la crescita oltre la durata configurata."""
    gara = await client.post(
        "/api/gare",
        json={
            "nome": "Crescita dopo termine",
            "durata_secondi": 60,
            "durata_crescita_secondi": 30,
            "intervallo_incremento_punti_problema_secondi": 10,
            "incremento_punti_problema_per_intervallo": 2,
        },
    )
    gara_id = gara.json()["id"]
    await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra"},
    )
    await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    ora = dt.datetime.now(dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=ora - dt.timedelta(seconds=100),
        sequenza=1,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
        avvenuto_il=ora - dt.timedelta(seconds=50),
        sequenza=2,
    )
    await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.filter(
        gara_id=gara_id
    ).update(ultima=2)

    punteggi = await client.get(f"/api/gare/{gara_id}/punteggi-problemi")
    classifica_unica = await client.get(f"/api/gare/{gara_id}/classifica-unica")

    assert punteggi.status_code == 200
    assert classifica_unica.status_code == 200
    assert punteggi.json()["punto_corrente"]["tempo"] > "00:00:30"
    assert punteggi.json()["dati"][0]["valore_problema"] == 26
    assert (
        classifica_unica.json()["punteggi_problemi"][0]["valore_problema"] == 26
    )
    assert (
        classifica_unica.json()["classifica_squadre"][0]["punti_problemi"] == 0
    )


@pytest.mark.anyio
async def test_contatori_bloccano_la_crescita_al_limite_configurato(
    client: httpx.AsyncClient,
) -> None:
    """La crescita si ferma alla soluzione della squadra soglia."""
    gara = await client.post(
        "/api/gare",
        json={
            "nome": "Gara blocco_incremento_punti_problema_dopo_soluzioni_corrette"  # noqa: E501
        },
    )
    gara_id = gara.json()["id"]
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(minutes=10),
        sequenza=1,
    )
    squadre = []
    for numero in (1, 2):
        squadra = await client.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": numero, "nome": f"Squadra {numero}"},
        )
        squadre.append(squadra.json()["id"])
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={
            "nome": "Problema blocco_incremento_punti_problema_dopo_soluzioni_corrette",  # noqa: E501
            "risposta_corretta": 42,
        },
    )
    for squadra_id in squadre:
        consegna = await client.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={
                "problema_id": problema.json()["id"],
                "risposta_consegnata": 42,
            },
        )
        assert consegna.status_code == 201
    consegne = await mersenne_backend.persistenza.consegna.Consegna.filter(
        gara_id=gara_id
    ).order_by("id")
    for consegna, minuto in zip(consegne, (3, 5), strict=True):
        consegna.tempo_gara_millisecondi = minuto * 60_000
        await consegna.save(update_fields=["tempo_gara_millisecondi"])

    contatori = await client.get(f"/api/gare/{gara_id}/contatori-problemi")

    assert contatori.json()["dati"][0]["crescita_punti_per_tempo"] == 5


@pytest.mark.anyio
async def test_creazione_gara_accetta_incremento_e_penalita_per_risposta_errata(
    client: httpx.AsyncClient,
) -> None:
    """La creazione espone incremento e penalità per risposta errata."""
    risposta = await client.post(
        "/api/gare",
        json={
            "nome": "Gara configurata",
            "durata_secondi": 900,
            "durata_crescita_secondi": 600,
            "punti_iniziali_squadra": 19,
            "moltiplicatore_jolly": 3,
            "incremento_punti_problema_per_risposta_errata": 5,
            "penalita_punti_squadra_per_risposta_errata": 10,
        },
    )

    assert risposta.status_code == 201
    assert risposta.json()["durata_secondi"] == 900
    assert risposta.json()["durata_crescita_secondi"] == 600
    assert risposta.json()["punti_iniziali_squadra"] == 19
    assert risposta.json()["moltiplicatore_jolly"] == 3
    assert risposta.json()["incremento_punti_problema_per_risposta_errata"] == 5
    assert risposta.json()["penalita_punti_squadra_per_risposta_errata"] == 10


@pytest.mark.anyio
async def test_amministratore_revisiona_parametri_durante_la_gara(
    client: httpx.AsyncClient,
) -> None:
    """L'amministratore può correggere i parametri dopo l'avvio."""
    gara = await client.post("/api/gare", json={"nome": "Gara in corso"})
    gara_id = gara.json()["id"]
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204

    revisione = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette": 3  # noqa: E501
        },
    )

    assert revisione.status_code == 201
    assert (
        revisione.json()[
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette"
        ]
        == 3
    )


@pytest.mark.anyio
async def test_revisiona_parametri_in_sospensione_e_dopo_termine(
    client: httpx.AsyncClient,
) -> None:
    """L'amministratore può correggere i parametri in ogni stato successivo."""
    gara = await client.post("/api/gare", json={"nome": "Gara corretta"})
    gara_id = gara.json()["id"]
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    assert (
        await client.post(f"/api/gare/{gara_id}/sospendi")
    ).status_code == 204

    durante_sospensione = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette": 4  # noqa: E501
        },
    )
    assert durante_sospensione.status_code == 201

    assert (
        await client.post(f"/api/gare/{gara_id}/riprendi")
    ).status_code == 204
    assert (
        await client.post(f"/api/gare/{gara_id}/termina")
    ).status_code == 204

    dopo_termine = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette": 5  # noqa: E501
        },
    )
    assert dopo_termine.status_code == 201


@pytest.mark.anyio
async def test_inseritore_non_revisiona_parametri_gara(
    client: httpx.AsyncClient,
) -> None:
    """Solo l'amministratore può revisionare i parametri della gara."""
    gara = await client.post("/api/gare", json={"nome": "Gara protetta"})
    gara_id = gara.json()["id"]
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    await main.crea_utente(
        main.UtenteCreazione(
            nome_utente="inseritore-parametri",
            password="password",
        ),
        amministratore,
    )
    token = mersenne_backend.persistenza.utente.crea_token(
        "inseritore-parametri", main.impostazioni.ADMIN_PASSWORD, 3600
    )
    trasporto = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(
        transport=trasporto,
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    ) as client_inseritore:
        risposta = await client_inseritore.post(
            f"/api/gare/{gara_id}/revisioni-parametri",
            json={
                "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette": 3  # noqa: E501
            },
        )

    assert risposta.status_code == 403


@pytest.mark.anyio
async def test_revisione_parametri_gara_conserva_i_campi_presenti(
    client: httpx.AsyncClient,
) -> None:
    """La revisione distingue un valore nullo da un campo assente."""
    gara = await client.post("/api/gare", json={"nome": "Gara revisionata"})
    gara_id = gara.json()["id"]

    revisione = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette": None,  # noqa: E501
            "moltiplicatore_jolly": 3,
        },
    )

    assert revisione.status_code == 201
    assert (
        revisione.json()[
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette"
        ]
        is None
    )
    assert revisione.json()["moltiplicatore_jolly"] == 3
    assert revisione.json()["campi_modificati"] == [
        "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette",
        "moltiplicatore_jolly",
    ]
    assert revisione.json()["sequenza"] == 1
    gare = await client.get("/api/gare")
    assert (
        gare.json()[0][
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette"
        ]
        is None
    )
    assert gare.json()[0]["moltiplicatore_jolly"] == 3
    cronologia = await client.get(f"/api/gare/{gara_id}/revisioni-parametri")
    assert cronologia.status_code == 200
    assert cronologia.json()[0]["sequenza"] == 1
    assert cronologia.json()[0]["campi_modificati"] == [
        "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette",
        "moltiplicatore_jolly",
    ]
    sostituzione = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            "moltiplicatore_jolly": 4,
            "revisione_precedente_id": revisione.json()["id"],
        },
    )
    assert sostituzione.status_code == 201
    gara_revisionata = await client.get("/api/gare")
    assert (
        gara_revisionata.json()[0][
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette"
        ]
        is None
    )
    assert gara_revisionata.json()[0]["moltiplicatore_jolly"] == 4


@pytest.mark.anyio
async def test_revisioni_gara_formano_una_catena_unica(
    client: httpx.AsyncClient,
) -> None:
    """Le revisioni successive si collegano sempre all'ultima revisione."""
    gara = await client.post("/api/gare", json={"nome": "Gara catena"})
    gara_id = gara.json()["id"]
    prima = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"moltiplicatore_jolly": 3},
    )
    assert prima.status_code == 201
    assert prima.json()["revisione_precedente_id"] is None
    seconda = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"criteri_spareggio": ["numero_squadra"]},
    )
    assert seconda.status_code == 201
    assert seconda.json()["revisione_precedente_id"] == prima.json()["id"]
    biforcazione = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            "moltiplicatore_jolly": 4,
            "revisione_precedente_id": prima.json()["id"],
        },
    )
    assert biforcazione.status_code == 422
    revisione_senza_precedente = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            "moltiplicatore_jolly": 4,
            "revisione_precedente_id": None,
        },
    )
    assert revisione_senza_precedente.status_code == 422


@pytest.mark.anyio
async def test_revisione_gara_valida_la_configurazione_effettiva(
    client: httpx.AsyncClient,
) -> None:
    """La validazione usa i parametri risultanti dalla catena precedente."""
    gara = await client.post("/api/gare", json={"nome": "Gara effettiva"})
    gara_id = gara.json()["id"]
    prima = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"durata_crescita_secondi": 1000},
    )
    assert prima.status_code == 201
    seconda_valida = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"durata_secondi": 2000},
    )
    assert seconda_valida.status_code == 201
    terza_valida = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"durata_secondi": 1500},
    )
    assert terza_valida.status_code == 201
    configurazione = await client.get(f"/api/gare/{gara_id}")
    assert configurazione.status_code == 200
    assert configurazione.json()["dati"]["durata_secondi"] == 1500
    assert configurazione.json()["dati"]["durata_crescita_secondi"] == 1000
    quarta_invalida = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"durata_secondi": 900},
    )
    assert quarta_invalida.status_code == 422


@pytest.mark.anyio
async def test_revisione_gara_supporta_tutti_i_parametri_configurabili(
    client: httpx.AsyncClient,
) -> None:
    """Tutti i parametri della gara possono essere revisionati insieme."""
    gara = await client.post("/api/gare", json={"nome": "Gara completa"})
    gara_id = gara.json()["id"]
    parametri = {
        "durata_secondi": 600,
        "durata_crescita_secondi": 300,
        "durata_oscuramento_secondi": 60,
        "incremento_punti_problema_per_intervallo": 4,
        "blocco_incremento_punti_problema_dopo_soluzioni_corrette": 3,
        "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette": 2,  # noqa: E501
        "incremento_punti_problema_per_risposta_errata": 7,
        "penalita_punti_squadra_per_risposta_errata": 11,
        "bonus_punti_per_ordine_risposte_corrette": [30, 20],
        "bonus_punti_per_soluzione_completa": [70, 50],
        "criteri_spareggio": ["numero_squadra"],
        "punti_iniziali_squadra": 9,
        "moltiplicatore_jolly": 3,
        "criterio_assegnazione_premi": (
            "migliore_risposta_esclusa_prima_classificata"
        ),
    }

    revisione = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json=parametri,
    )

    assert revisione.status_code == 201
    for campo, valore in parametri.items():
        assert revisione.json()[campo] == valore
    assert revisione.json()["campi_modificati"] == sorted(parametri)


@pytest.mark.anyio
async def test_revisione_parametri_gara_modifica_bonus_ordinati(
    client: httpx.AsyncClient,
) -> None:
    """Il parametro dei bonus ordinati è persistito e revisionabile."""
    gara = await client.post("/api/gare", json={"nome": "Gara bonus"})
    gara_id = gara.json()["id"]
    assert gara.json()["bonus_punti_per_ordine_risposte_corrette"] == [
        20,
        15,
        10,
        5,
        3,
    ]

    revisione = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"bonus_punti_per_ordine_risposte_corrette": [12, 8, 4]},
    )

    assert revisione.status_code == 201
    assert revisione.json()["bonus_punti_per_ordine_risposte_corrette"] == [
        12,
        8,
        4,
    ]
    gare = await client.get("/api/gare")
    assert gare.json()[0]["bonus_punti_per_ordine_risposte_corrette"] == [
        12,
        8,
        4,
    ]


@pytest.mark.anyio
async def test_revisione_parametri_gara_modifica_superbonus(
    client: httpx.AsyncClient,
) -> None:
    """Il superbonus è persistito e modificabile tramite revisione."""
    gara = await client.post("/api/gare", json={"nome": "Gara superbonus"})
    gara_id = gara.json()["id"]
    assert gara.json()["bonus_punti_per_soluzione_completa"] == [
        50,
        40,
        30,
        20,
        10,
    ]

    revisione = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"bonus_punti_per_soluzione_completa": [60, 45]},
    )

    assert revisione.status_code == 201
    gare = await client.get("/api/gare")
    assert gare.json()[0]["bonus_punti_per_soluzione_completa"] == [60, 45]

    revisione_altra_gara = await client.post(
        "/api/gare",
        json={"nome": "Altra gara"},
    )
    revisione_altra = await client.post(
        f"/api/gare/{revisione_altra_gara.json()['id']}/revisioni-parametri",
        json={"blocco_incremento_punti_problema_dopo_soluzioni_corrette": 3},
    )
    risposta = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            "blocco_incremento_punti_problema_dopo_soluzioni_corrette": 3,
            "revisione_precedente_id": revisione_altra.json()["id"],
        },
    )

    assert risposta.status_code == 404


@pytest.mark.anyio
async def test_revisione_parametri_gara_rifiuta_durata_incoerente(
    client: httpx.AsyncClient,
) -> None:
    """Una revisione non può allungare la crescita oltre la gara."""
    gara = await client.post("/api/gare", json={"nome": "Gara incoerente"})

    risposta = await client.post(
        f"/api/gare/{gara.json()['id']}/revisioni-parametri",
        json={"durata_secondi": 90},
    )

    assert risposta.status_code == 422


@pytest.mark.anyio
async def test_revisioni_gara_concorrenti_non_condividono_la_sequenza(
    client: httpx.AsyncClient,
) -> None:
    """Richieste concorrenti ricevono sequenze diverse e consecutive."""
    gara = await client.post("/api/gare", json={"nome": "Gara concorrente"})
    gara_id = gara.json()["id"]
    url = f"/api/gare/{gara_id}/revisioni-parametri"
    risposte = await asyncio.gather(
        client.post(
            url,
            json={
                "blocco_incremento_punti_problema_dopo_soluzioni_corrette": 3
            },
        ),
        client.post(
            url,
            json={
                "blocco_incremento_punti_problema_dopo_soluzioni_corrette": 4
            },
        ),
    )

    assert [risposta.status_code for risposta in risposte] == [201, 201]
    risposte_ordinate = sorted(
        (risposta.json() for risposta in risposte),
        key=lambda risposta: risposta["sequenza"],
    )
    assert [risposta["sequenza"] for risposta in risposte_ordinate] == [1, 2]
    assert risposte_ordinate[0]["revisione_precedente_id"] is None
    assert (
        risposte_ordinate[1]["revisione_precedente_id"]
        == risposte_ordinate[0]["id"]
    )


@pytest.mark.anyio
async def test_eventi_di_tipi_diversi_condividono_la_sequenza_della_gara(
    client: httpx.AsyncClient,
) -> None:
    """Eventi diversi usano un'unica sequenza globale per la gara."""
    gara = await client.post("/api/gare", json={"nome": "Gara globale"})
    gara_id = gara.json()["id"]
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    revisione_gara = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"blocco_incremento_punti_problema_dopo_soluzioni_corrette": 3},
    )
    revisione_problema = await client.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"risposta_corretta": 41},
    )
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    consegna = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )

    assert revisione_gara.json()["sequenza"] == 1
    assert revisione_problema.json()["sequenza"] == 2
    assert consegna.json()["sequenza"] == 4


@pytest.mark.anyio
async def test_creazione_gara_accetta_derive_senza_limite(
    client: httpx.AsyncClient,
) -> None:
    """La creazione accetta l'assenza di limite per entrambe le derive."""
    risposta = await client.post(
        "/api/gare",
        json={
            "nome": "Gara senza limite",
            "blocco_incremento_punti_problema_dopo_soluzioni_corrette": None,
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette": None,  # noqa: E501
        },
    )

    assert risposta.status_code == 201
    assert (
        risposta.json()[
            "blocco_incremento_punti_problema_dopo_soluzioni_corrette"
        ]
        is None
    )
    assert (
        risposta.json()[
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette"
        ]
        is None
    )


@pytest.mark.anyio
async def test_creazione_gara_rifiuta_incremento_negativo(
    client: httpx.AsyncClient,
) -> None:
    """Un incremento negativo non è una configurazione valida."""
    risposta = await client.post(
        "/api/gare",
        json={
            "nome": "Gara non valida",
            "incremento_punti_problema_per_risposta_errata": -1,
        },
    )

    assert risposta.status_code == 422


@pytest.mark.anyio
async def test_creazione_gara_rifiuta_crescita_più_lunga_della_gara(
    client: httpx.AsyncClient,
) -> None:
    """L'API rifiuta una crescita più lunga della gara."""
    risposta = await client.post(
        "/api/gare",
        json={
            "nome": "Gara non valida",
            "durata_secondi": 600,
            "durata_crescita_secondi": 601,
        },
    )

    assert risposta.status_code == 422


@pytest.mark.anyio
@pytest.mark.parametrize(
    "parametro, valore",
    [
        ("blocco_incremento_punti_problema_dopo_soluzioni_corrette", 0),
        ("blocco_incremento_punti_problema_dopo_soluzioni_corrette", -1),
        (
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette",
            -1,
        ),
    ],
)
async def test_creazione_gara_rifiuta_derive_non_valide(
    client: httpx.AsyncClient,
    parametro: str,
    valore: int,
) -> None:
    """L'API rifiuta valori incompatibili con le derive."""
    risposta = await client.post(
        "/api/gare",
        json={"nome": "Gara non valida", parametro: valore},
    )

    assert risposta.status_code == 422


@pytest.mark.anyio
async def test_revisione_parametro_ricalcola_consegna_precedente(
    client: httpx.AsyncClient,
) -> None:
    """Una revisione retroattiva aggiorna l'esito storico della consegna."""
    gara = await client.post("/api/gare", json={"nome": "Gara retroattiva"})
    gara_id = gara.json()["id"]
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 41},
    )
    consegna = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    assert consegna.json()["corretta"] is False

    revisione = await client.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"risposta_corretta": 42},
    )
    assert revisione.status_code == 201

    consegne = await client.get(f"/api/gare/{gara_id}/consegne")

    assert consegne.json()["dati"][0]["corretta"] is True
    revisione_consegna = await client.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )
    assert revisione_consegna.status_code == 201
    classifica = await client.get(f"/api/gare/{gara_id}/classifica-squadre")
    assert (
        classifica.json()["dati"][0]["bonus_punti_per_soluzione_completa"] == 50
    )


@pytest.mark.anyio
async def test_revisione_parametro_gara_ricalcola_classifica_precedente(
    client: httpx.AsyncClient,
) -> None:
    """Una revisione dei parametri ricalcola la classifica storica."""
    gara = await client.post("/api/gare", json={"nome": "Gara parametri"})
    gara_id = gara.json()["id"]
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 41},
    )
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    consegna = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={
            "problema_id": problema.json()["id"],
            "risposta_consegnata": 42,
        },
    )
    assert consegna.status_code == 201

    classifica_iniziale = await client.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    assert (
        classifica_iniziale.json()["dati"][0][
            "penalita_punti_per_risposte_errate"
        ]
        == -10
    )

    revisione = await client.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"penalita_punti_squadra_per_risposta_errata": 25},
    )
    assert revisione.status_code == 201

    classifica_revisionata = await client.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    assert (
        classifica_revisionata.json()["dati"][0][
            "penalita_punti_per_risposte_errate"
        ]
        == -25
    )


@pytest.mark.anyio
async def test_eliminazione_consegna_rimuove_superbonus(
    client: httpx.AsyncClient,
) -> None:
    """L'eliminazione di una consegna rimuove il superbonus derivato."""
    gara = await client.post("/api/gare", json={"nome": "Gara eliminazione"})
    gara_id = gara.json()["id"]
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    consegna = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    classifica = await client.get(f"/api/gare/{gara_id}/classifica-squadre")
    assert (
        classifica.json()["dati"][0]["bonus_punti_per_soluzione_completa"] == 50
    )

    eliminazione = await client.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )
    assert eliminazione.status_code == 201
    classifica = await client.get(f"/api/gare/{gara_id}/classifica-squadre")
    assert (
        classifica.json()["dati"][0]["bonus_punti_per_soluzione_completa"] == 0
    )


@pytest.mark.anyio
async def test_consegne_ricevono_una_sequenza_globale_per_gara(
    client: httpx.AsyncClient,
) -> None:
    """Assegna sequenze consecutive alle consegne della stessa gara."""
    gara = await client.post("/api/gare", json={"nome": "Gara ordinata"})
    gara_id = gara.json()["id"]
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    squadra_uno = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    squadra_due = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 2, "nome": "Squadra 2"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    dati = {"problema_id": problema.json()["id"], "risposta_consegnata": 42}

    prima = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_uno.json()['id']}/consegne",
        json=dati,
    )
    seconda = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_due.json()['id']}/consegne",
        json=dati,
    )

    assert prima.status_code == 201
    assert seconda.status_code == 201
    assert prima.json()["sequenza"] == 2
    assert seconda.json()["sequenza"] == 3


@pytest.mark.anyio
async def test_revisioni_problema_concorrenti_non_condividono_la_sequenza(
    client: httpx.AsyncClient,
) -> None:
    """Richieste concorrenti ricevono sequenze diverse e consecutive."""
    gara = await client.post("/api/gare", json={"nome": "Gara concorrente"})
    gara_id = gara.json()["id"]
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    url = (
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri"
    )
    risposte = await asyncio.gather(
        client.post(url, json={"risposta_corretta": 41}),
        client.post(url, json={"risposta_corretta": 42}),
    )

    assert [risposta.status_code for risposta in risposte] == [201, 201]
    assert sorted(risposta.json()["sequenza"] for risposta in risposte) == [
        1,
        2,
    ]


@pytest.mark.anyio
async def test_consegne_concorrenti_non_condividono_la_sequenza(
    client: httpx.AsyncClient,
) -> None:
    """Richieste concorrenti ricevono sequenze diverse e consecutive."""
    gara = await client.post("/api/gare", json={"nome": "Gara concorrente"})
    gara_id = gara.json()["id"]
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    url = f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne"
    dati = {"problema_id": problema.json()["id"], "risposta_consegnata": 42}

    risposte = await asyncio.gather(
        *(client.post(url, json=dati) for _ in range(3))
    )

    assert all(risposta.status_code == 201 for risposta in risposte)
    assert sorted(risposta.json()["sequenza"] for risposta in risposte) == [
        2,
        3,
        4,
    ]


@pytest.mark.anyio
async def test_consegna_consentita_dopo_la_durata_della_gara(
    client: httpx.AsyncClient,
) -> None:
    """Una consegna oltre la durata configurata viene registrata."""
    gara = await client.post(
        "/api/gare",
        json={"nome": "Gara terminata"},
    )
    gara_id = gara.json()["id"]
    revisione = await client.post(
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
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    secondo_problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 2", "risposta_corretta": 43},
    )
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    await main.crea_utente(
        main.UtenteCreazione(
            nome_utente="inseritore-durata",
            password="password",
        ),
        amministratore,
    )
    await client.put(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/inseritori/"
        "inseritore-durata"
    )
    token = mersenne_backend.persistenza.utente.crea_token(
        "inseritore-durata", main.impostazioni.ADMIN_PASSWORD, 3600
    )
    inseritore_client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )

    try:
        risposta = await inseritore_client.post(
            f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
            json={
                "problema_id": problema.json()["id"],
                "risposta_consegnata": 42,
            },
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
        seconda_squadra = await client.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": 2, "nome": "Squadra 2"},
        )
        await client.put(
            f"/api/gare/{gara_id}/squadre/{seconda_squadra.json()['id']}/inseritori/"
            "inseritore-durata"
        )
        await client.post(f"/api/gare/{gara_id}/fine-inserimenti-jolly")
        jolly_dopo_chiusura = await inseritore_client.post(
            f"/api/gare/{gara_id}/squadre/{seconda_squadra.json()['id']}/jolly",
            json={"problema_id": secondo_problema.json()["id"]},
        )
    finally:
        await inseritore_client.aclose()

    assert risposta.status_code == 201
    assert revisione.status_code == 201
    assert jolly.status_code == 201
    assert jolly_dopo_chiusura.status_code == 409


@pytest.mark.anyio
async def test_inseritore_non_inserisce_dopo_il_termine_della_gara(
    client: httpx.AsyncClient,
) -> None:
    """Dopo il termine solo l'amministratore può registrare eventi."""
    gara = await client.post("/api/gare", json={"nome": "Gara chiusa"})
    gara_id = gara.json()["id"]
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    await main.crea_utente(
        main.UtenteCreazione(
            nome_utente="inseritore-gara-chiusa",
            password="password",
        ),
        amministratore,
    )
    await client.put(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/inseritori/"
        "inseritore-gara-chiusa"
    )
    assert (
        await client.post(f"/api/gare/{gara_id}/termina")
    ).status_code == 204
    token = mersenne_backend.persistenza.utente.crea_token(
        "inseritore-gara-chiusa", main.impostazioni.ADMIN_PASSWORD, 3600
    )
    trasporto = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(
        transport=trasporto,
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    ) as client_inseritore:
        risposta = await client_inseritore.post(
            f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
            json={
                "problema_id": problema.json()["id"],
                "risposta_consegnata": 42,
            },
        )

    assert risposta.status_code == 409


@pytest.mark.anyio
async def test_amministratore_inserisce_dopo_il_termine_della_gara(
    client: httpx.AsyncClient,
) -> None:
    """L'amministratore può correggere la gara dopo il termine."""
    gara = await client.post("/api/gare", json={"nome": "Gara da correggere"})
    gara_id = gara.json()["id"]
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    assert (
        await client.post(f"/api/gare/{gara_id}/termina")
    ).status_code == 204

    risposta = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={
            "problema_id": problema.json()["id"],
            "risposta_consegnata": 42,
        },
    )

    assert risposta.status_code == 201


@pytest.mark.anyio
async def test_amministratore_inserisce_jolly_e_bonus_dopo_il_termine(
    client: httpx.AsyncClient,
) -> None:
    """L'amministratore può correggere jolly e bonus dopo il termine."""
    gara = await client.post("/api/gare", json={"nome": "Gara con premi"})
    gara_id = gara.json()["id"]
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    assert (
        await client.post(f"/api/gare/{gara_id}/termina")
    ).status_code == 204

    jolly = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/jolly",
        json={"problema_id": problema.json()["id"]},
    )
    bonus = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/bonus-manuali",
        json={"punti": 5},
    )

    assert jolly.status_code == 201
    assert bonus.status_code == 201


@pytest.mark.anyio
async def test_amministratore_revisiona_jolly_e_bonus_dopo_il_termine(
    client: httpx.AsyncClient,
) -> None:
    """L'amministratore può revisionare jolly e bonus dopo il termine."""
    gara = await client.post("/api/gare", json={"nome": "Gara revisionata"})
    gara_id = gara.json()["id"]
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    jolly = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/jolly",
        json={"problema_id": problema.json()["id"]},
    )
    bonus = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/bonus-manuali",
        json={"punti": 5},
    )
    assert jolly.status_code == 201
    assert bonus.status_code == 201
    assert (
        await client.post(f"/api/gare/{gara_id}/termina")
    ).status_code == 204

    revisione_jolly = await client.post(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
        json={"problema_id": problema.json()["id"]},
    )
    revisione_bonus = await client.post(
        f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}/revisioni",
        json={"punti": 7},
    )

    assert revisione_jolly.status_code == 201
    assert revisione_bonus.status_code == 201


@pytest.mark.anyio
async def test_revisione_jolly_futura_annulla_la_sequenza(
    client: httpx.AsyncClient,
) -> None:
    """Una revisione jolly futura non altera cronologia né proiezione."""
    gara = await client.post("/api/gare", json={"nome": "Gara jolly futura"})
    gara_id = gara.json()["id"]
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    jolly = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/jolly",
        json={"problema_id": problema.json()["id"]},
    )
    prima = await client.get(f"/api/gare/{gara_id}/jolly")

    revisione = await client.post(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
        json={
            "problema_id": problema.json()["id"],
            "tempo_gara_millisecondi": 86_400_000,
        },
    )

    assert revisione.status_code == 422
    assert (
        await mersenne_backend.persistenza.jolly.RevisioneJolly.filter(
            gara_id=gara_id,
            jolly_id=jolly.json()["id"],
        ).count()
        == 0
    )
    contatore = await (
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    )
    assert contatore.ultima == 2
    dopo = await client.get(f"/api/gare/{gara_id}/jolly")
    assert dopo.json()["dati"] == prima.json()["dati"]


@pytest.mark.anyio
async def test_lettura_consegne_usa_il_tempo_di_gara(
    client: httpx.AsyncClient,
) -> None:
    """La lettura pubblica restituisce le consegne in ordine autorevole."""
    gara = await client.post("/api/gare", json={"nome": "Gara leggibile"})
    gara_id = gara.json()["id"]
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    url = f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne"
    dati = {"problema_id": problema.json()["id"], "risposta_consegnata": 42}
    await client.post(url, json=dati)
    await client.post(url, json={**dati, "risposta_consegnata": 41})

    elenco = await client.get(f"/api/gare/{gara_id}/consegne")

    assert elenco.status_code == 200
    assert [consegna["sequenza"] for consegna in elenco.json()["dati"]] == [
        2,
        3,
    ]


@pytest.mark.anyio
async def test_inseritore_registra_una_revisione_separata(
    client: httpx.AsyncClient,
) -> None:
    """Una revisione non modifica la consegna originaria."""
    gara = await client.post("/api/gare", json={"nome": "Gara revisionata"})
    gara_id = gara.json()["id"]
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    consegna = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 41},
    )

    revisione = await client.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )

    assert revisione.status_code == 201
    assert revisione.json()["sequenza"] == 3
    assert consegna.json()["corretta"] is False
    cronologia = await client.get(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni"
    )
    assert cronologia.status_code == 200
    assert cronologia.json()[0]["id"] == revisione.json()["id"]

    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    await main.crea_utente(
        main.UtenteCreazione(
            nome_utente="inseritore-revisioni",
            password="password",
        ),
        amministratore,
    )
    token = mersenne_backend.persistenza.utente.crea_token(
        "inseritore-revisioni", main.impostazioni.ADMIN_PASSWORD, 3600
    )
    inseritore_client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        modifica_altrui = await inseritore_client.post(
            f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
            json={"tipo": "modifica", "risposta_consegnata": 42},
        )
        eliminazione = await inseritore_client.post(
            f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
            json={"tipo": "eliminazione"},
        )
    finally:
        await inseritore_client.aclose()

    assert modifica_altrui.status_code == 403
    assert eliminazione.status_code == 403

    lettura = await client.get(f"/api/gare/{gara_id}/consegne")
    assert lettura.json()["dati"][0]["risposta_consegnata"] == 42
    assert lettura.json()["dati"][0]["corretta"] is True
    trasporto = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(
        transport=trasporto,
        base_url="http://test",
    ) as client_pubblico:
        lettura_pubblica = await client_pubblico.get(
            f"/api/gare/{gara_id}/consegne"
        )
        cronologia_pubblica = await client_pubblico.get(
            f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni"
        )
    assert lettura_pubblica.status_code == 200
    assert lettura_pubblica.json()["dati"][0]["risposta_consegnata"] is None
    assert lettura_pubblica.json()["dati"][0]["inseritore_id"] is None
    assert lettura_pubblica.json()["dati"][0]["corretta"] is True
    assert cronologia_pubblica.status_code == 200
    assert cronologia_pubblica.json()[0]["risposta_consegnata"] is None
    assert cronologia_pubblica.json()[0]["inseritore_id"] is None

    eliminazione_amministratore = await client.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )
    assert eliminazione_amministratore.status_code == 201
    cronologia_finale = await client.get(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni"
    )
    assert [elemento["tipo"] for elemento in cronologia_finale.json()] == [
        "modifica",
        "eliminazione",
    ]
    assert (await client.get(f"/api/gare/{gara_id}/consegne")).json()[
        "dati"
    ] == []


@pytest.mark.anyio
async def test_revisione_consegna_ricalcola_bonus_ordinato(
    client: httpx.AsyncClient,
) -> None:
    """Una revisione che cambia l'esito aggiorna l'ordine dei bonus."""
    gara = await client.post("/api/gare", json={"nome": "Gara bonus revisioni"})
    gara_id = gara.json()["id"]
    squadra_uno = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    squadra_due = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 2, "nome": "Squadra 2"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    consegna_uno = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_uno.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_due.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )

    prima_classifica = await client.get(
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

    revisione = await client.post(
        f"/api/gare/{gara_id}/consegne/{consegna_uno.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 41},
    )
    assert revisione.status_code == 201

    seconda_classifica = await client.get(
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
    client: httpx.AsyncClient,
) -> None:
    """L'ordine dei bonus segue il tempo modificato della consegna."""
    gara = await client.post("/api/gare", json={"nome": "Gara tempi bonus"})
    gara_id = gara.json()["id"]
    squadra_uno = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    squadra_due = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 2, "nome": "Squadra 2"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(minutes=2),
        sequenza=1,
    )
    consegna_uno = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_uno.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra_due.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )

    revisione = await client.post(
        f"/api/gare/{gara_id}/consegne/{consegna_uno.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 42,
            "tempo_gara_millisecondi": 120_000,
        },
    )
    assert revisione.status_code == 201

    classifica = await client.get(f"/api/gare/{gara_id}/classifica-squadre")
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
async def test_revisione_consegna_rifiuta_tempo_di_gara_futuro(
    client: httpx.AsyncClient,
) -> None:
    """Una revisione non può spostare un evento nel futuro della gara."""
    gara = (await client.post("/api/gare", json={"nome": "Gara futura"})).json()
    squadra = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    assert (
        await client.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegna = await client.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )

    revisione = await client.post(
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
            gara_id=gara["id"],
            consegna_id=consegna.json()["id"],
        ).count()
        == 0
    )
    contatore = await (
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    )
    assert contatore.ultima == 2
    proiezione = await client.get(f"/api/gare/{gara['id']}/consegne")
    assert proiezione.status_code == 200
    assert proiezione.json()["dati"][0]["risposta_consegnata"] == 42
    assert proiezione.json()["dati"][0]["corretta"] is True


@pytest.mark.anyio
async def test_revisione_tempo_ricalcola_superbonus(
    client: httpx.AsyncClient,
) -> None:
    """Il superbonus segue il tempo modificato dell'ultimo problema."""
    gara = await client.post(
        "/api/gare", json={"nome": "Gara tempi superbonus"}
    )
    gara_id = gara.json()["id"]
    squadra_uno = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    squadra_due = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 2, "nome": "Squadra 2"},
    )
    problemi = [
        await client.post(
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
            ] = await client.post(
                f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
                json={
                    "problema_id": problema.json()["id"],
                    "risposta_consegnata": 42,
                },
            )

    consegna_finale_uno = consegne[
        squadra_uno.json()["id"] * 10 + problemi[1].json()["id"]
    ]
    revisione = await client.post(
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

    classifica = await client.get(f"/api/gare/{gara_id}/classifica-squadre")
    righe = {riga["squadra_id"]: riga for riga in classifica.json()["dati"]}
    assert (
        righe[squadra_uno.json()["id"]]["bonus_punti_per_soluzione_completa"]
        == 50
    )
    assert (
        righe[squadra_due.json()["id"]]["bonus_punti_per_soluzione_completa"]
        == 40
    )


@pytest.mark.anyio
async def test_revisioni_consegna_non_condividono_la_sequenza(
    client: httpx.AsyncClient,
) -> None:
    """La stessa gara non può avere due revisioni con la stessa sequenza."""
    gara = await client.post("/api/gare", json={"nome": "Gara revisione"})
    gara_id = gara.json()["id"]
    assert (await client.post(f"/api/gare/{gara_id}/inizia")).status_code == 204
    squadra = await client.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra 1"},
    )
    problema = await client.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    consegna = await client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 41},
    )
    revisione = await client.post(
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
