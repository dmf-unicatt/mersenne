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
import time
import typing

import pydantic
import pytest
import tortoise
import tortoise.backends.base.client
import tortoise.transactions

if typing.TYPE_CHECKING:
    import collections.abc

    import httpx

import mersenne_backend.api.consegna
import mersenne_backend.api.gara
import mersenne_backend.api.punteggio
import mersenne_backend.api.utente
import mersenne_backend.config.impostazioni
import mersenne_backend.dominio.problema
import mersenne_backend.dominio.punteggio
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.squadra
import mersenne_backend.dominio.tempo
import mersenne_backend.io.esportazione_json
import mersenne_backend.io.json
import mersenne_backend.persistenza.assegnazione_inseritori
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.identita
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


def test_revisione_gara_richiede_un_parametro_modificato() -> None:
    """Una revisione gara vuota non è un'operazione valida."""
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.api.gara.RevisioneGaraCreazione()


@pytest.mark.anyio
async def test_crea_e_elenca_gara(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una gara creata compare nell'elenco delle gare."""
    creazione = await client_amministratore.post(
        "/api/gare", json={"nome": "Finale"}
    )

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
async def test_creazione_gara_e_squadra_assegna_inseritori_attivi(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable,
    crea_client_inseritore: typing.Callable,
    hash_password_amministratore: str,
) -> None:
    """La gara e le squadre iniziano con gli inseritori attivi pertinenti."""
    inseritore = await crea_inseritore("inseritore-preassegnato")
    del hash_password_amministratore
    giuria = (
        await mersenne_backend.persistenza.utente.sincronizza_account_giuria(
            1, "password-giuria-sintetica"
        )
    )[0]
    tecnico = await mersenne_backend.persistenza.utente.crea_account_tecnico()
    inattivo = await crea_inseritore("inseritore-inattivo")
    await mersenne_backend.persistenza.utente.Utente.filter(
        id=inattivo.id
    ).update(attivo=False)

    creazione = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara con assegnazioni iniziali"}
    )
    assert creazione.status_code == 201
    gara_id = creazione.json()["id"]
    gara = await mersenne_backend.persistenza.gara.Gara.get(
        id=gara_id
    ).prefetch_related("inseritori")
    assert {utente.id for utente in gara.inseritori} == {
        inseritore.id,
        giuria.id,
    }
    assert tecnico.id not in {utente.id for utente in gara.inseritori}
    assert all(utente.nome_utente != "admin" for utente in gara.inseritori)

    squadra_risposta = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra iniziale"},
    )
    assert squadra_risposta.status_code == 201
    squadra = await mersenne_backend.persistenza.squadra.Squadra.get(
        id=squadra_risposta.json()["id"]
    ).prefetch_related("inseritori")
    assert {utente.id for utente in squadra.inseritori} == {
        inseritore.id,
        giuria.id,
    }
    assert tecnico.id not in {utente.id for utente in squadra.inseritori}

    successivo = await crea_inseritore("inseritore-creato-dopo")
    assert not await gara.inseritori.filter(id=successivo.id).exists()
    assert not await squadra.inseritori.filter(id=successivo.id).exists()

    client_inseritore = await crea_client_inseritore(inseritore)
    rimozione = await client_amministratore.delete(
        f"/api/gare/{gara_id}/inseritori/{inseritore.nome_utente}"
    )
    assert rimozione.status_code == 204
    gare_assegnate = await client_inseritore.get("/api/gare/assegnate")
    assert gara_id not in {elemento["id"] for elemento in gare_assegnate.json()}
    assert await squadra.inseritori.filter(id=inseritore.id).exists()

    seconda_squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 2, "nome": "Squadra dopo la rimozione"},
    )
    assert seconda_squadra.status_code == 201
    squadra_nuova = await mersenne_backend.persistenza.squadra.Squadra.get(
        id=seconda_squadra.json()["id"]
    ).prefetch_related("inseritori")
    assert {utente.id for utente in squadra_nuova.inseritori} == {giuria.id}


@pytest.mark.anyio
async def test_avvio_rilegge_il_ruolo_corrente_prima_della_transizione(
    client_amministratore: httpx.AsyncClient, crea_inseritore: typing.Callable
) -> None:
    """Il ruolo corrente prevale sui dati amministrativi iniziali."""
    account = await crea_inseritore("amministratore-declassato-per-avvio")
    promozione = await client_amministratore.patch(
        f"/api/utenti/{account.id}", json={"ruolo": "amministratore"}
    )
    assert promozione.status_code == 200
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Avvio dopo declassamento"}
    )
    assert gara.status_code == 201
    istante = int(time.time())
    sessione_creata = await (
        mersenne_backend.persistenza.utente.SessioneUtente.create(
            utente=account, creata_il=istante, scade_il=istante + 3600
        )
    )
    sessione = await (
        mersenne_backend.persistenza.utente.SessioneUtente.filter(
            id=sessione_creata.id
        )
        .select_related("utente")
        .get()
    )
    declassamento = await client_amministratore.patch(
        f"/api/utenti/{account.id}", json={"ruolo": "inseritore"}
    )
    assert declassamento.status_code == 200

    with pytest.raises(
        mersenne_backend.api.gara.fastapi.HTTPException
    ) as errore:
        await mersenne_backend.api.gara.inizia_gara(
            gara.json()["id"], account, sessione
        )

    assert errore.value.status_code == 403
    assert not await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara.json()["id"]
    ).exists()


@pytest.mark.anyio
async def test_assegnazione_gara_rifiuta_un_account_non_inseritore(
    client_amministratore: httpx.AsyncClient, crea_inseritore: typing.Callable
) -> None:
    """Un account promosso non è assegnabile come inseritore."""
    inseritore = await crea_inseritore("inseritore-ruolo-assegnazione-gara")
    gara_risposta = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara ruolo assegnazione"}
    )
    gara_id = gara_risposta.json()["id"]
    rimozione_iniziale = await client_amministratore.delete(
        f"/api/gare/{gara_id}/inseritori/{inseritore.nome_utente}"
    )
    assert rimozione_iniziale.status_code == 204
    cambio = await client_amministratore.patch(
        f"/api/utenti/{inseritore.id}", json={"ruolo": "amministratore"}
    )
    assert cambio.status_code == 200
    risposta = await client_amministratore.put(
        f"/api/gare/{gara_id}/inseritori/{inseritore.nome_utente}"
    )

    assert risposta.status_code == 404
    assert not await mersenne_backend.persistenza.gara.Gara.filter(
        id=gara_id, inseritori__id=inseritore.id
    ).exists()


@pytest.mark.anyio
async def test_creazione_gara_annulla_se_fallisce_assegnazione_iniziale(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La gara non resta persistita se l'assegnazione iniziale fallisce."""

    async def errore_assegnazione(
        gara: mersenne_backend.persistenza.gara.Gara,
        risorsa: mersenne_backend.persistenza.gara.Gara
        | mersenne_backend.persistenza.squadra.Squadra,
        connessione: tortoise.backends.base.client.TransactionalDBClient,
        id_inseritori_candidati: list[int] | None = None,
    ) -> None:
        del gara, risorsa, connessione, id_inseritori_candidati
        raise RuntimeError("Errore sintetico di assegnazione")

    monkeypatch.setattr(
        mersenne_backend.persistenza.assegnazione_inseritori,
        "inizializza_assegnazioni_inseritori",
        errore_assegnazione,
    )
    with pytest.raises(RuntimeError, match="Errore sintetico"):
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara con rollback"}
        )
    assert not await mersenne_backend.persistenza.gara.Gara.filter(
        nome="Gara con rollback"
    ).exists()


@pytest.mark.anyio
async def test_creazione_gara_non_espande_gli_inseritori_selezionati(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La creazione usa i candidati iniziali anche se il ruolo cambia."""
    account_promosso = await crea_inseritore("admin-promosso-dopo-selezione")
    promozione = await client_amministratore.patch(
        f"/api/utenti/{account_promosso.id}", json={"ruolo": "amministratore"}
    )
    assert promozione.status_code == 200
    inseritore_iniziale = await crea_inseritore(
        "inseritore-presente-alla-selezione"
    )
    assert account_promosso.id < inseritore_iniziale.id
    async with tortoise.transactions.in_transaction() as connessione:
        id_candidati_iniziali = await (
            mersenne_backend.persistenza.assegnazione_inseritori.id_inseritori_attivi
        )(connessione)
    assert inseritore_iniziale.id in id_candidati_iniziali
    assert account_promosso.id not in id_candidati_iniziali
    promozione_successiva = await client_amministratore.patch(
        f"/api/utenti/{account_promosso.id}", json={"ruolo": "inseritore"}
    )
    assert promozione_successiva.status_code == 200
    chiamate_selettore = 0

    async def restituisci_snapshot(
        _connessione: tortoise.backends.base.client.TransactionalDBClient,
    ) -> list[int]:
        nonlocal chiamate_selettore
        del _connessione
        chiamate_selettore += 1
        return id_candidati_iniziali

    monkeypatch.setattr(
        mersenne_backend.persistenza.assegnazione_inseritori,
        "id_inseritori_attivi",
        restituisci_snapshot,
    )
    creazione = await client_amministratore.post(
        "/api/gare", json={"nome": "Candidati iniziali invariati"}
    )

    assert creazione.status_code == 201
    assert chiamate_selettore == 1
    await account_promosso.refresh_from_db()
    assert account_promosso.ruolo is (
        mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE
    )
    gara = await mersenne_backend.persistenza.gara.Gara.get(
        id=creazione.json()["id"]
    )
    assert await gara.inseritori.filter(id=inseritore_iniziale.id).exists()
    assert not await gara.inseritori.filter(id=account_promosso.id).exists()


@pytest.mark.anyio
async def test_leggi_gara_restituisce_la_configurazione_effettiva(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La lettura singola restituisce la configurazione revisionata."""
    creazione = await client_amministratore.post(
        "/api/gare",
        json={
            "nome": "Gara da leggere",
            "durata_secondi": 7200,
            "durata_crescita_secondi": 6000,
        },
    )
    gara = creazione.json()
    revisione = await client_amministratore.post(
        f"/api/gare/{gara['id']}/revisioni-parametri",
        json={"durata_secondi": 900, "durata_crescita_secondi": 600},
    )

    assert revisione.status_code == 201
    risposta = await client_amministratore.get(f"/api/gare/{gara['id']}")

    assert risposta.status_code == 200
    assert risposta.json()["dati"]["id"] == gara["id"]
    assert risposta.json()["dati"]["nome"] == "Gara da leggere"
    assert risposta.json()["dati"]["durata_secondi"] == 900


@pytest.mark.anyio
async def test_leggi_gara_inesistente_restituisce_not_found(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Le letture ordinaria e incrementale rifiutano gare inesistenti."""
    risposta = await client_amministratore.get("/api/gare/999999")

    assert risposta.status_code == 404
    assert risposta.json()["detail"] == "Gara non trovata"

    incrementale = await client_amministratore.post(
        "/api/gare/999999/incrementale", json={"punto_finale": {}}
    )

    assert incrementale.status_code == 404
    assert incrementale.json()["detail"] == "Gara inesistente"


@pytest.mark.anyio
async def test_reset_gara_cancella_eventi_e_stato_temporale(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il reset amministrativo cancella gli eventi in modo distruttivo."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara da resettare"}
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

    revisione_problema = await client_amministratore.post(
        f"/api/gare/{gara['id']}/problemi/{problema['id']}/revisioni-parametri",
        json={"nome": "Problema revisionato"},
    )
    revisione_squadra = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/revisioni-parametri",
        json={"nome": "Squadra revisionata"},
    )
    assert revisione_problema.status_code == 201
    assert revisione_squadra.status_code == 201
    chiave_gara = (
        await mersenne_backend.persistenza.gara.Gara.get(id=gara["id"])
    ).chiave_sorteggio
    chiave_squadra = (
        await mersenne_backend.persistenza.squadra.Squadra.get(id=squadra["id"])
    ).chiave_sorteggio
    identita_portabile_gara = (
        await mersenne_backend.persistenza.gara.Gara.get(id=gara["id"])
    ).identita
    partecipazione_prima = await (
        mersenne_backend.persistenza.identita.PartecipazioneLocale.get(
            gara_id=gara["id"]
        )
    )
    esecuzione_prima = await (
        mersenne_backend.persistenza.identita.Esecuzione.filter(
            gara_id=gara["id"]
        )
        .order_by("-generazione")
        .first()
    )
    linea_prima = await (
        mersenne_backend.persistenza.identita.LineaAutorita.filter(
            gara_id=gara["id"]
        )
        .order_by("-generazione")
        .first()
    )
    assert esecuzione_prima is not None and linea_prima is not None

    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 41},
    )
    assert consegna.status_code == 201

    reset = await client_amministratore.post(f"/api/gare/{gara['id']}/reset")

    assert reset.status_code == 204
    esecuzione_dopo = await (
        mersenne_backend.persistenza.identita.Esecuzione.filter(
            gara_id=gara["id"]
        )
        .order_by("-generazione")
        .first()
    )
    linea_dopo = await (
        mersenne_backend.persistenza.identita.LineaAutorita.filter(
            gara_id=gara["id"]
        )
        .order_by("-generazione")
        .first()
    )
    identita_gara_dopo = (
        await mersenne_backend.persistenza.gara.Gara.get(id=gara["id"])
    ).identita
    partecipazione_dopo_reset = await (
        mersenne_backend.persistenza.identita.PartecipazioneLocale.get(
            gara_id=gara["id"]
        )
    )
    assert identita_gara_dopo == identita_portabile_gara
    assert esecuzione_dopo is not None and esecuzione_prima is not None
    assert esecuzione_dopo.identita != esecuzione_prima.identita
    assert linea_dopo is not None and linea_prima is not None
    assert linea_dopo.identita == linea_prima.identita
    assert partecipazione_dopo_reset.identita == partecipazione_prima.identita
    assert await mersenne_backend.persistenza.identita.Esecuzione.filter(
        identita=esecuzione_prima.identita, gara_id=gara["id"]
    ).exists()
    assert (
        await mersenne_backend.persistenza.gara.Gara.get(id=gara["id"])
    ).chiave_sorteggio == chiave_gara
    assert (
        await mersenne_backend.persistenza.squadra.Squadra.get(id=squadra["id"])
    ).chiave_sorteggio == chiave_squadra
    assert not await mersenne_backend.persistenza.consegna.Consegna.filter(
        gara_id=gara["id"]
    ).exists()
    assert not await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara["id"]
    ).exists()
    assert await (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema.filter(
            id=revisione_problema.json()["id"]
        ).exists()
    )
    assert await (
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.filter(
            id=revisione_squadra.json()["id"]
        ).exists()
    )
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima == max(
        revisione_problema.json()["sequenza"],
        revisione_squadra.json()["sequenza"],
    )
    revisioni_conservate = [
        await mersenne_backend.persistenza.problema.RevisioneUnariaProblema.get(
            id=revisione_problema.json()["id"]
        ),
        await mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.get(
            id=revisione_squadra.json()["id"]
        ),
    ]
    assert [revisione.sequenza for revisione in revisioni_conservate] == [1, 2]
    problemi = await client_amministratore.get(
        f"/api/gare/{gara['id']}/problemi"
    )
    squadre = await client_amministratore.get(f"/api/gare/{gara['id']}/squadre")
    assert problemi.status_code == 200
    assert squadre.status_code == 200
    assert len(problemi.json()["dati"]) == 1
    assert problemi.json()["dati"][0]["id"] == problema["id"]
    assert problemi.json()["dati"][0]["nome"] == "Problema revisionato"
    assert len(squadre.json()["dati"]) == 1
    assert squadre.json()["dati"][0]["id"] == squadra["id"]
    assert squadre.json()["dati"][0]["nome"] == "Squadra revisionata"
    stato = await client_amministratore.get(f"/api/gare/{gara['id']}/stato")
    assert stato.json()["iniziata"] is False
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    sequenza_dopo_reset = await (
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    )
    assert (
        sequenza_dopo_reset.ultima
        == max(
            revisione_problema.json()["sequenza"],
            revisione_squadra.json()["sequenza"],
        )
        + 1
    )
    stato = await client_amministratore.get(f"/api/gare/{gara['id']}/stato")
    assert stato.json()["iniziata"] is True
    reset_ripetuto = await client_amministratore.post(
        f"/api/gare/{gara['id']}/reset"
    )
    assert reset_ripetuto.status_code == 204
    revisioni_dopo_reset_ripetuto = [
        await mersenne_backend.persistenza.problema.RevisioneUnariaProblema.get(
            id=revisione_problema.json()["id"]
        ),
        await mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.get(
            id=revisione_squadra.json()["id"]
        ),
    ]
    assert [
        revisione.sequenza for revisione in revisioni_dopo_reset_ripetuto
    ] == [1, 2]


@pytest.mark.anyio
async def test_reset_ripristina_la_transazione_se_creazione_esecuzione_fallisce(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un errore dopo la nuova esecuzione annulla l'intero reset."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara con errore di reset"}
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    esecuzione_prima = await (
        mersenne_backend.persistenza.identita.Esecuzione.filter(
            gara_id=gara["id"]
        )
        .order_by("-generazione")
        .first()
    )
    assert esecuzione_prima is not None
    salvataggio_originale = (
        mersenne_backend.persistenza.identita.Esecuzione.save
    )

    async def salva_e_fallisce(
        esecuzione: mersenne_backend.persistenza.identita.Esecuzione,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        update_fields: collections.abc.Iterable[str] | None = None,
        force_create: bool = False,
        force_update: bool = False,
    ) -> None:
        await salvataggio_originale(
            esecuzione,
            using_db=using_db,
            update_fields=update_fields,
            force_create=force_create,
            force_update=force_update,
        )
        raise RuntimeError("Errore simulato dopo la creazione dell'esecuzione")

    monkeypatch.setattr(
        mersenne_backend.persistenza.identita.Esecuzione,
        "save",
        salva_e_fallisce,
    )
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    sessione = await (
        mersenne_backend.persistenza.utente.SessioneUtente.filter(
            utente_id=amministratore.id, revocata_il__isnull=True
        )
        .select_related("utente")
        .order_by("-creata_il")
        .first()
    )
    assert sessione is not None
    with pytest.raises(RuntimeError, match="Errore simulato"):
        await mersenne_backend.api.gara.reset_gara(
            gara["id"], amministratore, sessione
        )

    esecuzioni = await mersenne_backend.persistenza.identita.Esecuzione.filter(
        gara_id=gara["id"]
    ).order_by("-generazione")
    assert len(esecuzioni) == 1
    assert esecuzioni[0].identita == esecuzione_prima.identita
    assert await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara["id"]
    ).exists()


@pytest.mark.anyio
async def test_reset_ripristina_tutti_i_dati_dopo_una_riassociazione_parziale(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un errore tardivo annulla cancellazioni e identità già ricreate."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Reset con rollback tardivo"}
        )
    ).json()
    gara_id = gara["id"]
    for valori in ({"durata_secondi": 7201}, {"durata_crescita_secondi": 6001}):
        risposta = await client_amministratore.post(
            f"/api/gare/{gara_id}/revisioni-parametri", json=valori
        )
        assert risposta.status_code == 201
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )

    async def fotografia() -> tuple[object, ...]:
        esecuzioni = await (
            mersenne_backend.persistenza.identita.Esecuzione.filter(
                gara_id=gara_id
            ).order_by("generazione")
        )
        linee = await (
            mersenne_backend.persistenza.identita.LineaAutorita.filter(
                gara_id=gara_id
            ).order_by("generazione")
        )
        eventi = []
        for (
            modello_evento
        ) in mersenne_backend.persistenza.identita.modelli_evento():
            eventi.extend(await modello_evento.filter(gara_id=gara_id))
        eventi.sort(key=lambda evento: (evento.famiglia, evento.id))
        revisioni = await (
            mersenne_backend.persistenza.gara.RevisioneGara.filter(
                gara_id=gara_id
            ).order_by("sequenza")
        )
        allocatore = await (
            mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
                gara_id=gara_id
            )
        )
        documento = (
            await mersenne_backend.io.esportazione_json.esporta_json_completo(
                gara_id
            )
        )
        dati_documento = documento.model_dump(mode="json")
        dati_documento.pop("esportato_il", None)
        dati_documento["punto_finale"].pop("tempo", None)
        return (
            tuple(
                (
                    r.identita,
                    r.generazione,
                    object.__getattribute__(r, "precedente_id"),
                )
                for r in esecuzioni
            ),
            tuple(
                (
                    r.identita,
                    r.generazione,
                    object.__getattribute__(r, "precedente_id"),
                )
                for r in linee
            ),
            tuple(
                (
                    r.id,
                    object.__getattribute__(r, "esecuzione_id"),
                    object.__getattribute__(r, "linea_autorita_id"),
                    r.sequenza,
                    r.famiglia,
                )
                for r in eventi
            ),
            tuple(
                (
                    r.id,
                    object.__getattribute__(r, "esecuzione_id"),
                    object.__getattribute__(r, "linea_autorita_id"),
                    r.sequenza,
                    object.__getattribute__(r, "revisione_precedente_id"),
                )
                for r in revisioni
            ),
            allocatore.ultima,
            dati_documento,
        )

    fotografia_prima = await fotografia()
    salvataggio_originale = mersenne_backend.persistenza.identita.Evento.save
    conteggio_aggiornamenti = 0

    async def salva_e_fallisce(
        evento: mersenne_backend.persistenza.identita.Evento,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        update_fields: typing.Iterable[str] | None = None,
        force_create: bool = False,
        force_update: bool = False,
    ) -> None:
        nonlocal conteggio_aggiornamenti
        if update_fields is not None and "esecuzione_id" in update_fields:
            conteggio_aggiornamenti += 1
            if conteggio_aggiornamenti == 2:
                raise RuntimeError("Errore simulato durante il reset")
        await salvataggio_originale(
            evento,
            using_db=using_db,
            update_fields=update_fields,
            force_create=force_create,
            force_update=force_update,
        )

    monkeypatch.setattr(
        mersenne_backend.persistenza.identita.Evento, "save", salva_e_fallisce
    )
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    sessione = await (
        mersenne_backend.persistenza.utente.SessioneUtente.filter(
            utente_id=amministratore.id, revocata_il__isnull=True
        )
        .select_related("utente")
        .order_by("-creata_il")
        .first()
    )
    assert sessione is not None
    with pytest.raises(RuntimeError, match="durante il reset"):
        await mersenne_backend.api.gara.reset_gara(
            gara_id, amministratore, sessione
        )
    assert conteggio_aggiornamenti == 2
    assert await fotografia() == fotografia_prima


@pytest.mark.anyio
async def test_reset_annulla_allocazione_non_consecutiva(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una sequenza inattesa annulla l'intera transazione di reset."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Reset con sequenza incoerente"}
        )
    ).json()
    risposta = await client_amministratore.post(
        f"/api/gare/{gara['id']}/revisioni-parametri",
        json={"durata_secondi": 7201},
    )
    assert risposta.status_code == 201
    revisione_id = risposta.json()["id"]
    revisione_prima = await mersenne_backend.persistenza.gara.RevisioneGara.get(
        id=revisione_id
    )
    sequenza_prima = await (
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    )

    async def allocazione_sfasata(
        gara_id: int,
        connessione: tortoise.backends.base.client.BaseDBAsyncClient,
    ) -> int:
        del gara_id, connessione
        return 2

    monkeypatch.setattr(
        mersenne_backend.persistenza.sequenza_gara,
        "_assegna_prossima",
        allocazione_sfasata,
    )
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    sessione = await (
        mersenne_backend.persistenza.utente.SessioneUtente.filter(
            utente_id=amministratore.id, revocata_il__isnull=True
        )
        .select_related("utente")
        .order_by("-creata_il")
        .first()
    )
    assert sessione is not None
    with pytest.raises(
        RuntimeError, match="sequenza del reset non è consecutiva"
    ):
        await mersenne_backend.api.gara.reset_gara(
            gara["id"], amministratore, sessione
        )
    revisione_dopo = await mersenne_backend.persistenza.gara.RevisioneGara.get(
        id=revisione_id
    )
    sequenza_dopo = await (
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    )
    assert revisione_dopo.sequenza == revisione_prima.sequenza
    assert object.__getattribute__(
        revisione_dopo, "esecuzione_id"
    ) == object.__getattribute__(revisione_prima, "esecuzione_id")
    assert sequenza_dopo.ultima == sequenza_prima.ultima
    assert (
        await mersenne_backend.persistenza.identita.Esecuzione.filter(
            gara_id=gara["id"]
        ).count()
        == 1
    )


@pytest.mark.anyio
async def test_reset_rende_base_i_metadati_di_creazione_non_banali(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il reset riporta alla nuova base le risorse create durante la gara."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Reset con creazioni"}
        )
    ).json()
    gara_id = gara["id"]
    await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema iniziale", "risposta_corretta": 1},
    )
    squadra_iniziale = (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": 1, "nome": "Squadra iniziale"},
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    problema_durante = (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/problemi",
            json={"nome": "Problema durante", "risposta_corretta": 2},
        )
    ).json()
    squadra_durante = (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": 2, "nome": "Squadra durante"},
        )
    ).json()
    squadra_persistente = await (
        mersenne_backend.persistenza.squadra.Squadra.get(
            id=squadra_durante["id"]
        )
    )
    problema_persistente = await (
        mersenne_backend.persistenza.problema.Problema.get(
            id=problema_durante["id"]
        )
    )
    assert squadra_persistente.sequenza_creazione > 0
    assert problema_persistente.sequenza_creazione > 0
    assert squadra_persistente.tempo_creazione_millisecondi is not None
    assert problema_persistente.tempo_creazione_millisecondi is not None
    chiavi = {
        "squadra_iniziale": (
            await mersenne_backend.persistenza.squadra.Squadra.get(
                id=squadra_iniziale["id"]
            )
        ).chiave_sorteggio,
        "squadra_durante": squadra_persistente.chiave_sorteggio,
    }
    assert (
        await client_amministratore.delete(
            f"/api/gare/{gara_id}/squadre/{squadra_durante['id']}"
        )
    ).status_code == 201
    assert (
        await client_amministratore.delete(
            f"/api/gare/{gara_id}/problemi/{problema_durante['id']}"
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/reset")
    ).status_code == 204
    squadre = await mersenne_backend.persistenza.squadra.Squadra.filter(
        gara_id=gara_id
    )
    problemi = await mersenne_backend.persistenza.problema.Problema.filter(
        gara_id=gara_id
    )
    assert all(
        squadra.sequenza_creazione == 0
        and squadra.tempo_creazione_millisecondi is None
        for squadra in squadre
    )
    assert all(
        problema.sequenza_creazione == 0
        and problema.tempo_creazione_millisecondi is None
        for problema in problemi
    )
    assert {
        "squadra_iniziale": next(
            squadra.chiave_sorteggio
            for squadra in squadre
            if squadra.id == squadra_iniziale["id"]
        ),
        "squadra_durante": next(
            squadra.chiave_sorteggio
            for squadra in squadre
            if squadra.id == squadra_durante["id"]
        ),
    } == chiavi
    assert await mersenne_backend.persistenza.squadra.Squadra.filter(
        id=squadra_durante["id"]
    ).exists()
    assert await mersenne_backend.persistenza.problema.Problema.filter(
        id=problema_durante["id"]
    ).exists()
    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara_id
        )
    )
    mersenne_backend.io.json.valida_documento_json(documento.model_dump_json())
    incrementale = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara_id
        )
    )
    assert incrementale.punto_iniziale is not None
    assert incrementale.punto_iniziale.sequenza == 0


@pytest.mark.anyio
async def test_reset_gara_rinumera_tutte_le_revisioni_strutturali(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il reset ricostruisce la cronologia strutturale completa."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara con cronologia completa"}
        )
    ).json()
    gara_id = gara["id"]
    problemi = [
        (
            await client_amministratore.post(
                f"/api/gare/{gara_id}/problemi",
                json={
                    "num": numero,
                    "nome": f"Problema {numero}",
                    "risposta_corretta": numero,
                },
            )
        ).json()
        for numero in (1, 2)
    ]
    squadre = [
        (
            await client_amministratore.post(
                f"/api/gare/{gara_id}/squadre",
                json={"num": numero, "nome": f"Squadra {numero}"},
            )
        ).json()
        for numero in (1, 2)
    ]
    revisione_gara = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"durata_secondi": 7201},
    )
    revisione_problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problemi[0]['id']}/revisioni-parametri",
        json={"nome": "Problema unario"},
    )
    revisione_problemi = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problemi[0]['id']}/revisioni-parametri",
        json={"num": 2},
    )
    revisione_squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadre[0]['id']}/revisioni-parametri",
        json={"nome": "Squadra unaria"},
    )
    revisione_squadre = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadre[0]['id']}/revisioni-parametri",
        json={"num": 2},
    )
    assert all(
        risposta.status_code == 201
        for risposta in (
            revisione_gara,
            revisione_problema,
            revisione_problemi,
            revisione_squadra,
            revisione_squadre,
        )
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadre[0]['id']}/consegne",
        json={"problema_id": problemi[0]["id"], "risposta_consegnata": 1},
    )
    assert consegna.status_code == 201
    eliminazione_problema = await client_amministratore.delete(
        f"/api/gare/{gara_id}/problemi/{problemi[1]['id']}"
    )
    eliminazione_squadra = await client_amministratore.delete(
        f"/api/gare/{gara_id}/squadre/{squadre[1]['id']}"
    )
    assert eliminazione_problema.status_code == 201
    assert eliminazione_squadra.status_code == 201
    revisione_eliminazione_problema = eliminazione_problema.json()
    revisione_eliminazione_squadra = eliminazione_squadra.json()
    revisioni = []
    for modello_revisione in (
        mersenne_backend.persistenza.gara.RevisioneGara,
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema,
        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema,
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra,
        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra,
    ):
        revisioni.extend(await modello_revisione.filter(gara_id=gara_id))
    revisioni.sort(key=lambda revisione: revisione.sequenza)
    identificativi_revisioni = {
        (type(revisione), revisione.id): revisione.sequenza
        for revisione in revisioni
    }
    coordinate_originarie = {
        (type(revisione), revisione.id): (
            object.__getattribute__(revisione, "esecuzione_id"),
            object.__getattribute__(revisione, "linea_autorita_id"),
            revisione.sequenza,
        )
        for revisione in revisioni
    }
    ordine_originario = [
        (type(revisione), revisione.id) for revisione in revisioni
    ]
    predecessori_originari = {
        (type(revisione), revisione.id): (
            getattr(revisione, "revisione_precedente_tipo", None),
            getattr(revisione, "revisione_precedente_id", None),
            tuple(getattr(revisione, "revisioni_precedenti_tipo", [])),
            tuple(getattr(revisione, "revisioni_precedenti_id", [])),
        )
        for revisione in revisioni
    }
    reset = await client_amministratore.post(f"/api/gare/{gara_id}/reset")
    assert reset.status_code == 204
    squadre_dopo_reset = await (
        mersenne_backend.persistenza.squadra.Squadra.filter(gara_id=gara_id)
    )
    problemi_dopo_reset = await (
        mersenne_backend.persistenza.problema.Problema.filter(gara_id=gara_id)
    )
    assert all(
        squadra.sequenza_creazione == 0
        and squadra.tempo_creazione_millisecondi is None
        for squadra in squadre_dopo_reset
    )
    assert all(
        problema.sequenza_creazione == 0
        and problema.tempo_creazione_millisecondi is None
        for problema in problemi_dopo_reset
    )
    revisioni_dopo = []
    for modello_revisione in (
        mersenne_backend.persistenza.gara.RevisioneGara,
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema,
        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema,
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra,
        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra,
    ):
        revisioni_dopo.extend(await modello_revisione.filter(gara_id=gara_id))
    revisioni_dopo.sort(key=lambda revisione: revisione.sequenza)
    assert [revisione.sequenza for revisione in revisioni_dopo] == list(
        range(1, len(revisioni_dopo) + 1)
    )
    ordine_nuovo = [
        (type(revisione), revisione.id) for revisione in revisioni_dopo
    ]
    assert ordine_nuovo == ordine_originario
    identificativi_nuovi = {
        (type(revisione), revisione.id): revisione.sequenza
        for revisione in revisioni_dopo
    }
    assert set(identificativi_nuovi) == set(identificativi_revisioni)
    assert identificativi_nuovi == {
        identita: indice
        for indice, identita in enumerate(ordine_originario, start=1)
    }
    assert all(
        object.__getattribute__(revisione, "esecuzione_id")
        != coordinate_originarie[(type(revisione), revisione.id)][0]
        and object.__getattribute__(revisione, "linea_autorita_id")
        == coordinate_originarie[(type(revisione), revisione.id)][1]
        for revisione in revisioni_dopo
    )
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima == len(revisioni_dopo)
    sequenza_storica = (
        min(
            revisione.sequenza
            for revisione in revisioni_dopo
            if (type(revisione), revisione.id)
            in {
                (
                    mersenne_backend.persistenza.problema.RevisioneUnariaProblema,
                    revisione_eliminazione_problema["id"],
                ),
                (
                    mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra,
                    revisione_eliminazione_squadra["id"],
                ),
            }
        )
        - 1
    )
    sequenze_nuove = {
        (type(revisione), revisione.id): revisione.sequenza
        for revisione in revisioni_dopo
    }
    predecessori_nuovi = {
        (type(revisione), revisione.id): (
            getattr(revisione, "revisione_precedente_tipo", None),
            getattr(revisione, "revisione_precedente_id", None),
            tuple(getattr(revisione, "revisioni_precedenti_tipo", [])),
            tuple(getattr(revisione, "revisioni_precedenti_id", [])),
        )
        for revisione in revisioni_dopo
    }
    assert predecessori_nuovi == predecessori_originari
    for revisione in revisioni_dopo:
        predecessore_id = getattr(revisione, "revisione_precedente_id", None)
        if predecessore_id is not None:
            tipo = getattr(revisione, "revisione_precedente_tipo", None)
            assert tipo is not None
            if type(revisione) is (
                mersenne_backend.persistenza.problema.RevisioneUnariaProblema
            ):
                modello_predecessore = {
                    "unaria": (
                        mersenne_backend.persistenza.problema.RevisioneUnariaProblema
                    ),
                    "multiaria": (
                        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema
                    ),
                }[tipo]
            elif type(revisione) is (
                mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra
            ):
                modello_predecessore = {
                    "unaria": (
                        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra
                    ),
                    "multiaria": (
                        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra
                    ),
                }[tipo]
            else:
                modello_predecessore = type(revisione)
            assert sequenze_nuove[(modello_predecessore, predecessore_id)] < (
                revisione.sequenza
            )
        predecessori_id = getattr(revisione, "revisioni_precedenti_id", [])
        predecessori_tipo = getattr(revisione, "revisioni_precedenti_tipo", [])
        for tipo, predecessore_id in zip(
            predecessori_tipo, predecessori_id, strict=True
        ):
            if predecessore_id is not None:
                modello = type(revisione)
                tipo = tipo.value if hasattr(tipo, "value") else tipo
                if modello is (
                    mersenne_backend.persistenza.problema.RevisioneMultiariaProblema
                ):
                    modello_predecessore = {
                        "unaria": (
                            mersenne_backend.persistenza.problema.RevisioneUnariaProblema
                        ),
                        "multiaria": (
                            mersenne_backend.persistenza.problema.RevisioneMultiariaProblema
                        ),
                    }[tipo]
                else:
                    modello_predecessore = {
                        "unaria": (
                            mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra
                        ),
                        "multiaria": (
                            mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra
                        ),
                    }[tipo]
                assert sequenze_nuove[
                    (modello_predecessore, predecessore_id)
                ] < (revisione.sequenza)
    revisione_multiaria_problemi = await (
        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema.get(
            id=revisione_problemi.json()["id"]
        )
    )
    revisione_multiaria_squadre = await (
        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra.get(
            id=revisione_squadre.json()["id"]
        )
    )
    assert revisione_multiaria_problemi.revisioni_precedenti_tipo == [
        "unaria",
        None,
    ]
    assert revisione_multiaria_problemi.revisioni_precedenti_id == [
        revisione_problema.json()["id"],
        None,
    ]
    assert revisione_multiaria_squadre.revisioni_precedenti_tipo == [
        "unaria",
        None,
    ]
    assert revisione_multiaria_squadre.revisioni_precedenti_id == [
        revisione_squadra.json()["id"],
        None,
    ]
    problemi_storici = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara_id,
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=sequenza_storica, tempo=None
            ),
        )
    )
    problemi_correnti = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara_id,
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=max(identificativi_revisioni.values()), tempo=None
            ),
        )
    )
    assert problemi[1]["id"] in {problema.id for problema in problemi_storici}
    assert (
        next(
            problema
            for problema in problemi_storici
            if problema.id == problemi[1]["id"]
        ).num
        == 1
    )
    assert problemi[1]["id"] not in {
        problema.id for problema in problemi_correnti
    }
    assert 1 not in {problema.num for problema in problemi_correnti}
    squadre_correnti = (
        await mersenne_backend.persistenza.squadra.proietta_squadre(
            gara_id,
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=max(identificativi_revisioni.values()), tempo=None
            ),
        )
    )
    assert squadre[1]["id"] not in {squadra.id for squadra in squadre_correnti}
    squadre_storiche = (
        await mersenne_backend.persistenza.squadra.proietta_squadre(
            gara_id,
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=sequenza_storica, tempo=None
            ),
        )
    )
    assert (
        next(
            squadra
            for squadra in squadre_storiche
            if squadra.id == squadre[1]["id"]
        ).num
        == 1
    )
    assert 1 not in {squadra.num for squadra in squadre_correnti}
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima == len(revisioni_dopo) + 1
    sequenze_prima_secondo_reset = {
        (type(revisione), revisione.id): revisione.sequenza
        for revisione in revisioni_dopo
    }
    reset_secondo = await client_amministratore.post(
        f"/api/gare/{gara_id}/reset"
    )
    assert reset_secondo.status_code == 204
    revisioni_dopo_secondo_reset = []
    for modello_revisione in (
        mersenne_backend.persistenza.gara.RevisioneGara,
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema,
        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema,
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra,
        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra,
    ):
        revisioni_dopo_secondo_reset.extend(
            await modello_revisione.filter(gara_id=gara_id)
        )
    assert {
        (type(revisione), revisione.id): revisione.sequenza
        for revisione in revisioni_dopo_secondo_reset
    } == sequenze_prima_secondo_reset


@pytest.mark.anyio
async def test_reset_gara_richiede_amministratore(
    client_amministratore: httpx.AsyncClient, client_pubblico: httpx.AsyncClient
) -> None:
    """Solo l'amministratore può eseguire il reset distruttivo."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara protetta"}
        )
    ).json()
    reset = await client_pubblico.post(f"/api/gare/{gara['id']}/reset")

    assert reset.status_code == 401


@pytest.mark.anyio
async def test_elimina_gara_cancella_gara_e_dati_associati(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La cancellazione amministrativa elimina la gara e i dati associati."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara da cancellare"}
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()

    eliminazione = await client_amministratore.delete(f"/api/gare/{gara['id']}")

    assert eliminazione.status_code == 204
    assert not await mersenne_backend.persistenza.gara.Gara.filter(
        id=gara["id"]
    ).exists()
    assert not await mersenne_backend.persistenza.problema.Problema.filter(
        id=problema["id"]
    ).exists()
    lettura = await client_amministratore.get(f"/api/gare/{gara['id']}")
    assert lettura.status_code == 404


@pytest.mark.anyio
async def test_elimina_gara_richiede_amministratore(
    client_amministratore: httpx.AsyncClient, client_pubblico: httpx.AsyncClient
) -> None:
    """Solo l'amministratore può cancellare definitivamente una gara."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara protetta"}
        )
    ).json()
    eliminazione = await client_pubblico.delete(f"/api/gare/{gara['id']}")

    assert eliminazione.status_code == 401


@pytest.mark.anyio
async def test_ciclo_di_vita_della_gara(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Avvio, sospensione e ripresa aggiornano la cronologia persistita."""
    creazione = await client_amministratore.post(
        "/api/gare", json={"nome": "Ciclo"}
    )
    gara_id = creazione.json()["id"]

    stato = await client_amministratore.get(f"/api/gare/{gara_id}/stato")
    assert stato.status_code == 200
    assert stato.json() == {
        "iniziata": False,
        "iniziata_il": None,
        "sospesa": False,
        "terminata": False,
        "terminata_il": None,
    }

    assert await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    stato = await client_amministratore.get(f"/api/gare/{gara_id}/stato")
    assert stato.json()["iniziata"] is True
    assert stato.json()["iniziata_il"] is not None
    stati = await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id
    ).order_by("sequenza")
    assert [stato.tipo for stato in stati] == [
        mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO
    ]

    assert await client_amministratore.post(f"/api/gare/{gara_id}/sospendi")
    assert (
        await client_amministratore.get(f"/api/gare/{gara_id}/stato")
    ).json()["sospesa"] is True
    stati = await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id
    ).order_by("sequenza")
    assert [stato.tipo for stato in stati] == [
        mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        mersenne_backend.persistenza.tempo.TipoStatoGara.SOSPENSIONE,
    ]

    assert await client_amministratore.post(f"/api/gare/{gara_id}/riprendi")
    assert (
        await client_amministratore.get(f"/api/gare/{gara_id}/stato")
    ).json()["sospesa"] is False
    stati = await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id
    ).order_by("sequenza")
    assert [stato.tipo for stato in stati] == [
        mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        mersenne_backend.persistenza.tempo.TipoStatoGara.SOSPENSIONE,
        mersenne_backend.persistenza.tempo.TipoStatoGara.RIPRESA,
    ]

    assert await client_amministratore.post(f"/api/gare/{gara_id}/termina")
    stato = await client_amministratore.get(f"/api/gare/{gara_id}/stato")
    assert stato.json()["terminata"] is True
    assert stato.json()["terminata_il"] is not None
    stati = await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id
    ).order_by("sequenza")
    assert stati[-1].tipo is (
        mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/termina")
    ).status_code == 409


@pytest.mark.anyio
async def test_operazioni_gara_rifiutano_gara_inesistente(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Le operazioni amministrative rifiutano gare inesistenti."""
    gara_id = 999999
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara per inseritore inesistente"}
        )
    ).json()
    assert (
        await client_amministratore.get(
            f"/api/gare/{gara_id}/revisioni-parametri"
        )
    ).status_code == 404
    assert (
        await client_amministratore.put(
            f"/api/gare/{gara_id}/inseritori/inesistente"
        )
    ).status_code == 404
    assert (
        await client_amministratore.put(
            f"/api/gare/{gara['id']}/inseritori/inesistente"
        )
    ).status_code == 404
    assert (
        await client_amministratore.delete(
            f"/api/gare/{gara_id}/inseritori/inesistente"
        )
    ).status_code == 404
    assert (
        await client_amministratore.delete(f"/api/gare/{gara_id}")
    ).status_code == 404
    for percorso in (
        "inizia",
        "sospendi",
        "riprendi",
        "fine-inserimenti-jolly",
        "termina",
        "reset",
    ):
        assert (
            await client_amministratore.post(f"/api/gare/{gara_id}/{percorso}")
        ).status_code == 404


@pytest.mark.anyio
async def test_stato_di_gara_inesistente_restituisce_not_found(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La lettura dello stato rifiuta una gara inesistente."""
    risposta = await client_amministratore.get("/api/gare/999999/stato")

    assert risposta.status_code == 404
    assert risposta.json() == {"detail": "Gara inesistente"}


@pytest.mark.anyio
async def test_ciclo_di_vita_rifiuta_transizioni_incoerenti(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Le transizioni non valide producono conflitti espliciti."""
    creazione = await client_amministratore.post(
        "/api/gare", json={"nome": "Stati"}
    )
    gara_id = creazione.json()["id"]

    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/sospendi")
    ).status_code == 409
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/riprendi")
    ).status_code == 409
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 409
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/sospendi")
    ).status_code == 204
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/sospendi")
    ).status_code == 409


@pytest.mark.anyio
async def test_gare_richiedono_autenticazione(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Rifiuta una richiesta con un token non valido."""
    risposta = await client_amministratore.post(
        "/api/gare",
        json={"nome": "Finale"},
        headers={"Authorization": "Bearer non-valido"},
    )

    assert risposta.status_code == 401


@pytest.mark.anyio
async def test_elenco_gare_pubblico(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'elenco delle gare è leggibile senza autenticazione."""
    risposta = await client_amministratore.get(
        "/api/gare", headers={"Authorization": ""}
    )

    assert risposta.status_code == 200


@pytest.mark.anyio
async def test_gara_puo_avere_piu_inseritori(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Assegna più inseritori e ne rimuove uno dalla stessa gara."""
    creazione_gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara con inseritori"}
    )
    gara_id = creazione_gara.json()["id"]
    for nome_utente in ("inseritore1", "inseritore2"):
        risposta_creazione = await client_amministratore.post(
            "/api/utenti",
            json={
                "nome_utente": nome_utente,
                "password": "password-sintetica-lunga",
            },
        )
        assert risposta_creazione.status_code == 201

    for nome_utente in ("inseritore1", "inseritore2"):
        risposta = await client_amministratore.put(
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

    risposta = await client_amministratore.delete(
        f"/api/gare/{gara_id}/inseritori/inseritore1"
    )
    assert risposta.status_code == 204

    risposta = await client_amministratore.delete(
        f"/api/gare/{gara_id}/inseritori/inseritore-inesistente"
    )
    assert risposta.status_code == 204
    gara = await mersenne_backend.persistenza.gara.Gara.get(
        id=gara_id
    ).prefetch_related("inseritori")
    assert {utente.nome_utente for utente in gara.inseritori} == {"inseritore2"}


@pytest.mark.anyio
async def test_elenco_inseritori_gara_restituisce_assegnazioni_e_404(
    client_amministratore: httpx.AsyncClient, crea_inseritore: typing.Callable
) -> None:
    """L'elenco amministrativo mostra gli assegnati e segnala gare assenti."""
    inseritore = await crea_inseritore("inseritore-elenco-gara")
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara elenco inseritori"}
        )
    ).json()

    risposta = await client_amministratore.get(
        f"/api/gare/{gara['id']}/inseritori"
    )
    assente = await client_amministratore.get("/api/gare/999/inseritori")

    assert risposta.status_code == 200
    assert [utente["id"] for utente in risposta.json()] == [inseritore.id]
    assert assente.status_code == 404


@pytest.mark.anyio
async def test_gare_assegnate_separate_per_ruolo(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'inseritore vede solo le gare assegnate, l'admin tutte."""
    gara_assegnata = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara assegnata"}
    )
    gara_non_assegnata = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara non assegnata"}
    )
    id_assegnata = gara_assegnata.json()["id"]
    id_non_assegnata = gara_non_assegnata.json()["id"]
    risposta_creazione = await client_amministratore.post(
        "/api/utenti",
        json={
            "nome_utente": "inseritore-assegnato",
            "password": "password-sintetica-lunga",
        },
    )
    assert risposta_creazione.status_code == 201
    await client_amministratore.put(
        f"/api/gare/{id_assegnata}/inseritori/inseritore-assegnato"
    )
    revisione = await client_amministratore.post(
        f"/api/gare/{id_assegnata}/revisioni-parametri",
        json={"moltiplicatore_jolly": 4},
    )
    assert revisione.status_code == 201
    utente_inseritore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="inseritore-assegnato"
    )
    istante = int(time.time())
    sessione = await mersenne_backend.persistenza.utente.SessioneUtente.create(
        utente=utente_inseritore, creata_il=istante, scade_il=istante + 3600
    )
    token = mersenne_backend.sicurezza.token.crea_token(
        utente_inseritore.id,
        sessione.id,
        mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET.get_secret_value(),
        sessione.scade_il,
    )
    risposta = await client_amministratore.get(
        "/api/gare/assegnate", headers={"Authorization": f"Bearer {token}"}
    )

    assert risposta.status_code == 200
    assert [gara["id"] for gara in risposta.json()] == [id_assegnata]
    assert risposta.json()[0]["moltiplicatore_jolly"] == 4
    risposta_admin = await client_amministratore.get("/api/gare/assegnate")
    assert {gara["id"] for gara in risposta_admin.json()} >= {
        id_assegnata,
        id_non_assegnata,
    }


@pytest.mark.anyio
async def test_durata_oscuramento_parametro_revisionabile(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La durata dell'oscuramento è esposta e può essere revisionata."""
    creazione = await client_amministratore.post(
        "/api/gare",
        json={
            "nome": "Gara con oscuramento",
            "durata_oscuramento_secondi": 300,
        },
    )
    assert creazione.status_code == 201
    gara_id = creazione.json()["id"]
    assert creazione.json()["durata_oscuramento_secondi"] == 300

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"durata_oscuramento_secondi": 0},
    )
    assert revisione.status_code == 201

    elenco = await client_amministratore.get("/api/gare")
    gara = next(gara for gara in elenco.json() if gara["id"] == gara_id)
    assert gara["durata_oscuramento_secondi"] == 0


@pytest.mark.anyio
async def test_stato_problemi_restituisce_problemi_e_squadre(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Lo stato dei problemi include anche le coppie senza consegne."""
    creazione_gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Stato dei problemi"}
    )
    gara_id = creazione_gara.json()["id"]
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 1234},
    )
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )

    risposta = await client_amministratore.get(
        f"/api/gare/{gara_id}/stato-problemi"
    )

    assert risposta.status_code == 200
    assert risposta.json()["dati"] == [
        {
            "problema_id": problema.json()["id"],
            "squadra_id": squadra.json()["id"],
            "risolto": False,
            "risposte_errate": 0,
            "ha_jolly": False,
            "jolly_utilizzato": False,
        }
    ]


@pytest.mark.anyio
async def test_stato_problemi_aggiorna_errori_risoluzione_e_punti(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Lo stato distingue gli errori precedenti dalla soluzione successiva."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Stato dinamico"}
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 1234},
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    assert await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")

    consegne = []
    for risposta in (0, 1234):
        consegna = await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={
                "problema_id": problema["id"],
                "risposta_consegnata": risposta,
            },
        )
        assert consegna.status_code == 201
        consegne.append(consegna.json())

    stato = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )

    stato_incrementale = await client_amministratore.post(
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

    revisione = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/{consegne[1]['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 0},
    )
    assert revisione.status_code == 201

    stato_revisionato = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert stato_revisionato.json()["dati"][0]["risolto"] is False
    assert stato_revisionato.json()["dati"][0]["risposte_errate"] == 2

    revisione_inversa = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/{consegne[0]['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 1234},
    )
    assert revisione_inversa.status_code == 201

    stato_ripristinato = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert stato_ripristinato.json()["dati"][0]["risolto"] is True
    assert stato_ripristinato.json()["dati"][0]["risposte_errate"] == 1


@pytest.mark.anyio
async def test_stato_problemi_ordina_problemi_e_squadre(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Lo stato problemi usa l'ordine numerico di problemi e squadre."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Ordine stato"}
        )
    ).json()
    problema_uno = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema uno", "risposta_corretta": 1},
        )
    ).json()
    problema_due = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema due", "risposta_corretta": 2},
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
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi/{problema_uno['id']}"
            "/revisioni-parametri",
            json={"num": 2},
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi/{problema_due['id']}"
            "/revisioni-parametri",
            json={"num": 1},
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra_uno['id']}"
            "/revisioni-parametri",
            json={"num": 2},
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra_due['id']}"
            "/revisioni-parametri",
            json={"num": 1},
        )
    ).status_code == 201

    stato = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )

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
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Lo stato applica la risposta corretta attualmente proiettata."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Revisione problema"}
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
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201

    stato = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert stato.json()["dati"][0]["risolto"] is True

    revisione = await client_amministratore.post(
        f"/api/gare/{gara['id']}/problemi/{problema['id']}/revisioni-parametri",
        json={"risposta_corretta": 43},
    )
    assert revisione.status_code == 201

    stato_revisionato = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert stato_revisionato.json()["dati"][0]["risolto"] is False
    assert stato_revisionato.json()["dati"][0]["risposte_errate"] == 1


@pytest.mark.anyio
async def test_stato_problemi_ricalcola_il_valore_revisionato(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Lo stato applica il valore iniziale attualmente proiettato."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Valore revisionato"}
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
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201

    stato = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert stato.json()["dati"][0]["risolto"] is True

    revisione = await client_amministratore.post(
        f"/api/gare/{gara['id']}/problemi/{problema['id']}/revisioni-parametri",
        json={"valore_iniziale": 30},
    )
    assert revisione.status_code == 201

    stato_revisionato = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert stato_revisionato.json()["dati"][0]["risolto"] is True


@pytest.mark.anyio
async def test_stato_problemi_pubblico_non_esprime_dati_riservati(
    client_amministratore: httpx.AsyncClient, client_pubblico: httpx.AsyncClient
) -> None:
    """La lettura pubblica non espone risposta o inseritore."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Stato pubblico"}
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
            "jolly_utilizzato": False,
        }
    ]


@pytest.mark.anyio
async def test_stato_problemi_include_le_squadre_ospiti(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Lo stato problemi include anche le squadre ospiti."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Stato ospiti"}
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    ospite = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Ospite", "ospite": True},
        )
    ).json()

    risposta = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )

    assert risposta.status_code == 200
    assert risposta.json()["dati"][0]["problema_id"] == problema["id"]
    assert risposta.json()["dati"][0]["squadra_id"] == ospite["id"]


@pytest.mark.anyio
async def test_amministratore_crea_squadre_con_numero_univoco(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Crea squadre e rifiuta numeri duplicati nella stessa gara."""
    creazione_gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara con squadre"}
    )
    gara_id = creazione_gara.json()["id"]
    risposta = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )

    assert risposta.status_code == 201
    numerazione_non_consecutiva = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 3, "nome": "Squadra non consecutiva"},
    )

    assert numerazione_non_consecutiva.status_code == 422
    seconda_squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 2, "nome": "Squadra 2"}
    )
    assert seconda_squadra.status_code == 201
    scambio = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{risposta.json()['id']}"
        "/revisioni-parametri",
        json={"num": 2, "nome": "Squadra 1 aggiornata"},
    )
    assert scambio.status_code == 201
    assert scambio.json()["num"] == [2, 1]
    assert scambio.json()["nomi"] == ["Squadra 1 aggiornata", None]
    elenco = await client_amministratore.get(f"/api/gare/{gara_id}/squadre")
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
async def test_eventi_rifiutati_se_dati_di_un_altra_gara(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Rifiuta eventi che mescolano dati appartenenti a gare diverse."""
    prima_gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Prima gara"}
    )
    seconda_gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Seconda gara"}
    )
    prima_gara_id = prima_gara.json()["id"]
    seconda_gara_id = seconda_gara.json()["id"]
    assert (
        await client_amministratore.post(f"/api/gare/{prima_gara_id}/inizia")
    ).status_code == 204
    assert (
        await client_amministratore.post(f"/api/gare/{seconda_gara_id}/inizia")
    ).status_code == 204
    squadra = await client_amministratore.post(
        f"/api/gare/{seconda_gara_id}/squadre",
        json={"num": 1, "nome": "Squadra"},
    )
    problema = await client_amministratore.post(
        f"/api/gare/{prima_gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    squadra_id = squadra.json()["id"]
    problema_id = problema.json()["id"]

    consegna = await client_amministratore.post(
        f"/api/gare/{seconda_gara_id}/squadre/{squadra_id}/consegne",
        json={"problema_id": problema_id, "risposta_consegnata": 42},
    )
    assert consegna.status_code == 404
    jolly = await client_amministratore.post(
        f"/api/gare/{seconda_gara_id}/squadre/{squadra_id}/jolly",
        json={"problema_id": problema_id},
    )
    assert jolly.status_code == 404
    bonus = await client_amministratore.post(
        f"/api/gare/{prima_gara_id}/squadre/{squadra_id}/bonus-manuali",
        json={"punti": 10},
    )
    assert bonus.status_code == 404


@pytest.mark.anyio
async def test_amministratore_puo_inserire_eventi_durante_la_sospensione(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'amministratore può inserire eventi durante una sospensione."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara sospesa"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/sospendi")
    ).status_code == 204

    risposta = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )

    assert risposta.status_code == 201
    jolly = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/jolly",
        json={"problema_id": problema.json()["id"]},
    )
    assert jolly.status_code == 201
    bonus = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/bonus-manuali",
        json={"punti": -10},
    )
    assert bonus.status_code == 201
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/riprendi")
    ).status_code == 204
    ripresa = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    assert ripresa.status_code == 201


@pytest.mark.anyio
async def test_gara_persiste_e_revisiona_il_criterio_dei_premi(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il criterio dei premi è opzionale e revisionabile."""
    gara = await client_amministratore.post(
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

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"criterio_assegnazione_premi": None},
    )

    assert revisione.status_code == 201
    gare = await client_amministratore.get("/api/gare")
    assert gare.json()[0]["criterio_assegnazione_premi"] is None


@pytest.mark.anyio
async def test_scambio_problemi_usa_una_revisione_multiaria(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Uno scambio conserva i predecessori e consuma una sola sequenza."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara multiaria"}
    )
    gara_id = gara.json()["id"]
    problemi = []
    for numero in (1, 2):
        risposta = await client_amministratore.post(
            f"/api/gare/{gara_id}/problemi",
            json={"nome": f"Problema {numero}", "risposta_corretta": numero},
        )
        problemi.append(risposta.json())
    prima_revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problemi[0]['id']}/revisioni-parametri",
        json={"nome": "Problema uno modificato"},
    )
    assert prima_revisione.status_code == 201
    scambio = await client_amministratore.post(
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
            sequenza=1, tempo=None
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
            sequenza=2, tempo=None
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
    cronologia_primo = await client_amministratore.get(
        f"/api/gare/{gara_id}/problemi/{problemi[0]['id']}/revisioni-parametri"
    )
    cronologia_secondo = await client_amministratore.get(
        f"/api/gare/{gara_id}/problemi/{problemi[1]['id']}/revisioni-parametri"
    )
    assert cronologia_primo.json()[-1]["id"] == dati_scambio["id"]
    assert cronologia_secondo.json()[-1]["id"] == dati_scambio["id"]
    revisione_successiva = await client_amministratore.post(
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
                sequenza=revisione_successiva.json()["sequenza"], tempo=None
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
async def test_revisione_multiaria_squadre_invalida_annulla_tutto(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un errore nel replay annulla una revisione multiaria di squadre."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara squadre"}
    )
    gara_id = gara.json()["id"]
    squadre = [
        await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": numero, "nome": f"Squadra {numero}"},
        )
        for numero in (1, 2)
    ]
    # alias-riferimento-qualificato-consentito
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
                gara_id, punto_proiezione, connessione=connessione
            )
        raise ValueError("Configurazione della squadra non valida")

    monkeypatch.setattr(
        mersenne_backend.persistenza.squadra,
        "proietta_squadre",
        proiezione_invalida,
    )
    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadre[0].json()['id']}"
        "/revisioni-parametri",
        json={"num": 2},
    )

    assert revisione.status_code == 422
    assert (
        await (
            mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.filter
        )(gara_id=gara_id).count()
        == 0
    )
    assert (
        await (
            mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra.filter
        )(gara_id=gara_id).count()
        == 0
    )
    monkeypatch.undo()
    squadre_effettive = await client_amministratore.get(
        f"/api/gare/{gara_id}/squadre"
    )
    assert [
        (squadra["num"], squadra["nome"])
        for squadra in squadre_effettive.json()["dati"]
    ] == [(1, "Squadra 1"), (2, "Squadra 2")]

    revisione_valida = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadre[0].json()['id']}"
        "/revisioni-parametri",
        json={"num": 2},
    )
    assert revisione_valida.status_code == 201
    assert revisione_valida.json()["sequenza"] == 1


@pytest.mark.anyio
async def test_revisione_multiaria_invalida_annulla_revisione_e_sequenza(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un errore nel replay annulla anche una revisione multiaria."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara multiaria"}
    )
    gara_id = gara.json()["id"]
    problemi = [
        await client_amministratore.post(
            f"/api/gare/{gara_id}/problemi",
            json={"nome": f"Problema {numero}", "risposta_corretta": numero},
        )
        for numero in (1, 2)
    ]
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
        raise ValueError("Configurazione dei problemi non valida")

    monkeypatch.setattr(
        mersenne_backend.persistenza.problema,
        "proietta_problemi",
        proiezione_invalida,
    )
    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problemi[0].json()['id']}/"
        "revisioni-parametri",
        json={"num": 2},
    )

    assert revisione.status_code == 422
    assert (
        await (
            mersenne_backend.persistenza.problema.RevisioneUnariaProblema.filter
        )(gara_id=gara_id).count()
    ) == 0
    assert (
        await (
            mersenne_backend.persistenza.problema.RevisioneMultiariaProblema.filter
        )(gara_id=gara_id).count()
    ) == 0

    monkeypatch.undo()
    revisione_valida = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problemi[0].json()['id']}/"
        "revisioni-parametri",
        json={"num": 2},
    )
    assert revisione_valida.status_code == 201
    assert revisione_valida.json()["sequenza"] == 1


@pytest.mark.anyio
async def test_viste_non_crescono_dopo_il_termine_della_gara(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il termine non fa avanzare la crescita oltre la durata configurata."""
    gara = await client_amministratore.post(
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
    await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
    )
    await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    ora = dt.datetime.now(dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=ora - dt.timedelta(seconds=100),
        sequenza=1,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
        avvenuto_il=ora - dt.timedelta(seconds=50),
        sequenza=2,
    )

    punteggi = await client_amministratore.get(
        f"/api/gare/{gara_id}/punteggi-problemi"
    )
    classifica_unica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-unica"
    )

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
async def test_creazione_gara_accetta_incremento_e_penalita_per_risposta_errata(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La creazione espone incremento e penalità per risposta errata."""
    risposta = await client_amministratore.post(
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
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'amministratore può correggere i parametri dopo l'avvio."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara in corso"}
    )
    gara_id = gara.json()["id"]
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            (
                "blocco_incremento_punti_problema_"
                "per_risposta_errata_dopo_soluzioni_corrette"
            ): 3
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
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'amministratore può correggere i parametri in ogni stato successivo."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara corretta"}
    )
    gara_id = gara.json()["id"]
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/sospendi")
    ).status_code == 204

    durante_sospensione = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            (
                "blocco_incremento_punti_problema_"
                "per_risposta_errata_dopo_soluzioni_corrette"
            ): 4
        },
    )
    assert durante_sospensione.status_code == 201

    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/riprendi")
    ).status_code == 204
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/termina")
    ).status_code == 204

    dopo_termine = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            (
                "blocco_incremento_punti_problema_"
                "per_risposta_errata_dopo_soluzioni_corrette"
            ): 5
        },
    )
    assert dopo_termine.status_code == 201


@pytest.mark.anyio
async def test_inseritore_non_revisiona_parametri_gara(
    client_amministratore: httpx.AsyncClient,
    crea_client_inseritore: collections.abc.Callable,
) -> None:
    """Solo l'amministratore può revisionare i parametri della gara."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara protetta"}
    )
    gara_id = gara.json()["id"]
    risposta_creazione = await client_amministratore.post(
        "/api/utenti",
        json={
            "nome_utente": "inseritore-parametri",
            "password": "password-sintetica-lunga",
        },
    )
    assert risposta_creazione.status_code == 201
    inseritore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="inseritore-parametri"
    )
    client_inseritore = await crea_client_inseritore(inseritore)
    risposta = await client_inseritore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            (
                "blocco_incremento_punti_problema_"
                "per_risposta_errata_dopo_soluzioni_corrette"
            ): 3
        },
    )

    assert risposta.status_code == 403


@pytest.mark.anyio
async def test_revisione_parametri_gara_conserva_i_campi_presenti(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La revisione distingue un valore nullo da un campo assente."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara revisionata"}
    )
    gara_id = gara.json()["id"]

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            (
                "blocco_incremento_punti_problema_"
                "per_risposta_errata_dopo_soluzioni_corrette"
            ): None,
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
    gare = await client_amministratore.get("/api/gare")
    assert (
        gare.json()[0][
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette"
        ]
        is None
    )
    assert gare.json()[0]["moltiplicatore_jolly"] == 3
    cronologia = await client_amministratore.get(
        f"/api/gare/{gara_id}/revisioni-parametri"
    )
    assert cronologia.status_code == 200
    assert cronologia.json()[0]["sequenza"] == 1
    assert cronologia.json()[0]["campi_modificati"] == [
        "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette",
        "moltiplicatore_jolly",
    ]
    sostituzione = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            "moltiplicatore_jolly": 4,
            "revisione_precedente_id": revisione.json()["id"],
        },
    )
    assert sostituzione.status_code == 201
    gara_revisionata = await client_amministratore.get("/api/gare")
    assert (
        gara_revisionata.json()[0][
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette"
        ]
        is None
    )
    assert gara_revisionata.json()[0]["moltiplicatore_jolly"] == 4


@pytest.mark.anyio
async def test_revisioni_gara_formano_una_catena_unica(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Le revisioni successive si collegano sempre all'ultima revisione."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara catena"}
    )
    gara_id = gara.json()["id"]
    gara_inesistente = await client_amministratore.post(
        "/api/gare/999999/revisioni-parametri", json={"moltiplicatore_jolly": 3}
    )
    assert gara_inesistente.status_code == 404
    gara_altra = await client_amministratore.post(
        "/api/gare", json={"nome": "Altra gara"}
    )
    revisione_altra = await client_amministratore.post(
        f"/api/gare/{gara_altra.json()['id']}/revisioni-parametri",
        json={"moltiplicatore_jolly": 3},
    )
    assert revisione_altra.status_code == 201
    revisione_inesistente = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"moltiplicatore_jolly": 3, "revisione_precedente_id": 999999},
    )
    predecessore_altra_gara = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            "moltiplicatore_jolly": 3,
            "revisione_precedente_id": revisione_altra.json()["id"],
        },
    )
    assert revisione_inesistente.status_code == 404
    assert predecessore_altra_gara.status_code == 404
    assert (
        await mersenne_backend.persistenza.gara.RevisioneGara.filter(
            gara_id=gara_id
        ).count()
        == 0
    )
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima == 0
    invariata = await client_amministratore.get(f"/api/gare/{gara_id}")
    assert invariata.status_code == 200
    assert invariata.json()["dati"]["moltiplicatore_jolly"] == 2
    prima = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"moltiplicatore_jolly": 3},
    )
    assert prima.status_code == 201
    assert prima.json()["revisione_precedente_id"] is None
    seconda = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"criteri_spareggio": ["numero_squadra"]},
    )
    assert seconda.status_code == 201
    assert seconda.json()["revisione_precedente_id"] == prima.json()["id"]
    biforcazione = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            "moltiplicatore_jolly": 4,
            "revisione_precedente_id": prima.json()["id"],
        },
    )
    assert biforcazione.status_code == 422
    revisione_senza_precedente = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"moltiplicatore_jolly": 4, "revisione_precedente_id": None},
    )
    assert revisione_senza_precedente.status_code == 422


@pytest.mark.anyio
async def test_revisione_gara_valida_la_configurazione_effettiva(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La validazione usa i parametri risultanti dalla catena precedente."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara effettiva"}
    )
    gara_id = gara.json()["id"]
    prima = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"durata_crescita_secondi": 1000},
    )
    assert prima.status_code == 201
    seconda_valida = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"durata_secondi": 2000},
    )
    assert seconda_valida.status_code == 201
    terza_valida = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"durata_secondi": 1500},
    )
    assert terza_valida.status_code == 201
    configurazione = await client_amministratore.get(f"/api/gare/{gara_id}")
    assert configurazione.status_code == 200
    assert configurazione.json()["dati"]["durata_secondi"] == 1500
    assert configurazione.json()["dati"]["durata_crescita_secondi"] == 1000
    quarta_invalida = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri", json={"durata_secondi": 900}
    )
    assert quarta_invalida.status_code == 422


@pytest.mark.anyio
async def test_revisione_gara_supporta_tutti_i_parametri_configurabili(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Tutti i parametri della gara possono essere revisionati insieme."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara completa"}
    )
    gara_id = gara.json()["id"]
    parametri = {
        "durata_secondi": 600,
        "durata_crescita_secondi": 300,
        "durata_oscuramento_secondi": 60,
        "incremento_punti_problema_per_intervallo": 4,
        "blocco_incremento_punti_problema_dopo_soluzioni_corrette": 3,
        (
            "blocco_incremento_punti_problema_"
            "per_risposta_errata_dopo_soluzioni_corrette"
        ): 2,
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

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri", json=parametri
    )

    assert revisione.status_code == 201
    for campo, valore in parametri.items():
        assert revisione.json()[campo] == valore
    assert revisione.json()["campi_modificati"] == sorted(parametri)


@pytest.mark.anyio
async def test_revisione_parametri_gara_rifiuta_durata_incoerente(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una revisione non può allungare la crescita oltre la gara."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara incoerente"}
    )

    risposta = await client_amministratore.post(
        f"/api/gare/{gara.json()['id']}/revisioni-parametri",
        json={"durata_secondi": 90},
    )

    assert risposta.status_code == 422


@pytest.mark.anyio
async def test_revisioni_gara_concorrenti_non_condividono_la_sequenza(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Richieste concorrenti ricevono sequenze diverse e consecutive."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara concorrente"}
    )
    gara_id = gara.json()["id"]
    url = f"/api/gare/{gara_id}/revisioni-parametri"
    risposte = await asyncio.gather(
        client_amministratore.post(
            url,
            json={
                "blocco_incremento_punti_problema_dopo_soluzioni_corrette": 3
            },
        ),
        client_amministratore.post(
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
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Eventi diversi usano un'unica sequenza globale per la gara."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara globale"}
    )
    gara_id = gara.json()["id"]
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    revisione_gara = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"blocco_incremento_punti_problema_dopo_soluzioni_corrette": 3},
    )
    revisione_problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"risposta_corretta": 41},
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )

    assert revisione_gara.json()["sequenza"] == 1
    assert revisione_problema.json()["sequenza"] == 2
    assert consegna.json()["sequenza"] == 4


@pytest.mark.anyio
async def test_famiglie_evento_concorrenti_condividono_l_allocatore(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Famiglie distinte concorrenti ricevono sequenze consecutive."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara concorrente"}
    )
    gara_id = gara.json()["id"]
    risposte = await asyncio.gather(
        client_amministratore.post(f"/api/gare/{gara_id}/inizia"),
        client_amministratore.post(
            f"/api/gare/{gara_id}/revisioni-parametri",
            json={
                "blocco_incremento_punti_problema_dopo_soluzioni_corrette": 3
            },
        ),
    )

    assert [risposta.status_code for risposta in risposte] == [204, 201]
    revisione = await mersenne_backend.persistenza.gara.RevisioneGara.filter(
        gara_id=gara_id
    ).first()
    stato = await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id
    ).first()
    assert revisione is not None
    assert stato is not None
    eventi = [revisione, stato]
    assert sorted(evento.sequenza for evento in eventi) == [1, 2]
    assert {evento.famiglia for evento in eventi} == {
        "revisione_gara",
        "stato_gara",
    }


@pytest.mark.anyio
async def test_creazione_gara_accetta_derive_senza_limite(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La creazione accetta l'assenza di limite per entrambe le derive."""
    risposta = await client_amministratore.post(
        "/api/gare",
        json={
            "nome": "Gara senza limite",
            "blocco_incremento_punti_problema_dopo_soluzioni_corrette": None,
            (
                "blocco_incremento_punti_problema_"
                "per_risposta_errata_dopo_soluzioni_corrette"
            ): None,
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
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Un incremento negativo non è una configurazione valida."""
    risposta = await client_amministratore.post(
        "/api/gare",
        json={
            "nome": "Gara non valida",
            "incremento_punti_problema_per_risposta_errata": -1,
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
    client_amministratore: httpx.AsyncClient, parametro: str, valore: int
) -> None:
    """L'API rifiuta valori incompatibili con le derive."""
    risposta = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara non valida", parametro: valore}
    )

    assert risposta.status_code == 422


@pytest.mark.anyio
async def test_consegne_concorrenti_non_condividono_la_sequenza(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Richieste concorrenti ricevono sequenze diverse e consecutive."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara concorrente"}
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
    url = f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne"
    dati = {"problema_id": problema.json()["id"], "risposta_consegnata": 42}

    risposte = await asyncio.gather(
        *(client_amministratore.post(url, json=dati) for _ in range(3))
    )

    assert all(risposta.status_code == 201 for risposta in risposte)
    assert sorted(risposta.json()["sequenza"] for risposta in risposte) == [
        2,
        3,
        4,
    ]


@pytest.mark.anyio
async def test_inseritore_non_inserisce_dopo_il_termine_della_gara(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: collections.abc.Callable,
    crea_client_inseritore: collections.abc.Callable,
) -> None:
    """Dopo il termine solo l'amministratore può registrare eventi."""
    inseritore = await crea_inseritore("inseritore-gara-chiusa")
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara chiusa"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/termina")
    ).status_code == 204
    client_inseritore = await crea_client_inseritore(inseritore)
    risposta = await client_inseritore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )

    assert risposta.status_code == 409


@pytest.mark.anyio
async def test_amministratore_inserisce_dopo_il_termine_della_gara(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'amministratore può correggere la gara dopo il termine."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara da correggere"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/termina")
    ).status_code == 204

    risposta = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )

    assert risposta.status_code == 201


@pytest.mark.anyio
async def test_lettura_consegne_usa_il_tempo_di_gara(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La lettura pubblica restituisce le consegne in ordine autorevole."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara leggibile"}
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
    url = f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne"
    dati = {"problema_id": problema.json()["id"], "risposta_consegnata": 42}
    await client_amministratore.post(url, json=dati)
    await client_amministratore.post(
        url, json={**dati, "risposta_consegnata": 41}
    )

    elenco = await client_amministratore.get(f"/api/gare/{gara_id}/consegne")

    assert elenco.status_code == 200
    assert [consegna["sequenza"] for consegna in elenco.json()["dati"]] == [
        2,
        3,
    ]
    assert [consegna["corretta"] for consegna in elenco.json()["dati"]] == [
        True,
        False,
    ]


@pytest.mark.anyio
async def test_inseritore_registra_una_revisione_separata(
    client_amministratore: httpx.AsyncClient,
    crea_client_inseritore: collections.abc.Callable,
    client_pubblico: httpx.AsyncClient,
) -> None:
    """Una revisione non modifica la consegna originaria."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara revisionata"}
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

    assert revisione.status_code == 201
    assert revisione.json()["sequenza"] == 3
    assert consegna.json()["corretta"] is False
    cronologia = await client_amministratore.get(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni"
    )
    assert cronologia.status_code == 200
    assert cronologia.json()[0]["id"] == revisione.json()["id"]

    risposta_creazione = await client_amministratore.post(
        "/api/utenti",
        json={
            "nome_utente": "inseritore-revisioni",
            "password": "password-sintetica-lunga",
        },
    )
    assert risposta_creazione.status_code == 201
    inseritore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="inseritore-revisioni"
    )
    inseritore_client = await crea_client_inseritore(inseritore)
    modifica_altrui = await inseritore_client.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )
    eliminazione = await inseritore_client.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )

    assert modifica_altrui.status_code == 403
    assert eliminazione.status_code == 403

    lettura = await client_amministratore.get(f"/api/gare/{gara_id}/consegne")
    assert lettura.json()["dati"][0]["risposta_consegnata"] == 42
    assert lettura.json()["dati"][0]["corretta"] is True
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

    eliminazione_amministratore = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )
    assert eliminazione_amministratore.status_code == 201
    cronologia_finale = await client_amministratore.get(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni"
    )
    assert [elemento["tipo"] for elemento in cronologia_finale.json()] == [
        "modifica",
        "eliminazione",
    ]
    assert (
        await client_amministratore.get(f"/api/gare/{gara_id}/consegne")
    ).json()["dati"] == []


@pytest.mark.anyio
async def test_reset_rifiuta_gara_senza_generazione_iniziale(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il reset fallisce e fa rollback se manca un'identità iniziale."""
    gara_esecuzione = (
        await client_amministratore.post("/api/gare", json={"nome": "A"})
    ).json()
    gara_linea = (
        await client_amministratore.post("/api/gare", json={"nome": "B"})
    ).json()
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    sessione = await (
        mersenne_backend.persistenza.utente.SessioneUtente.filter(
            utente_id=amministratore.id, revocata_il__isnull=True
        )
        .select_related("utente")
        .order_by("-creata_il")
        .first()
    )
    assert sessione is not None
    nome_tabella_esecuzione = tortoise.Tortoise.apps["modelli"][
        "Esecuzione"
    ]._meta.db_table
    await tortoise.Tortoise.get_connection("default").execute_query(
        f'DELETE FROM "{nome_tabella_esecuzione}" '
        f'WHERE "gara_id" = {gara_esecuzione["id"]}'
    )
    with pytest.raises(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata
    ):
        await mersenne_backend.api.gara.reset_gara(
            gara_esecuzione["id"], amministratore, sessione
        )
    nome_tabella = tortoise.Tortoise.apps["modelli"][
        "PartecipazioneLocale"
    ]._meta.db_table
    await tortoise.Tortoise.get_connection("default").execute_query(
        f'DELETE FROM "{nome_tabella}" WHERE "gara_id" = {gara_linea["id"]}'
    )
    nome_tabella_linea = tortoise.Tortoise.apps["modelli"][
        "LineaAutorita"
    ]._meta.db_table
    await tortoise.Tortoise.get_connection("default").execute_query(
        f'DELETE FROM "{nome_tabella_linea}" '
        f'WHERE "gara_id" = {gara_linea["id"]}'
    )
    with pytest.raises(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata
    ):
        await mersenne_backend.api.gara.reset_gara(
            gara_linea["id"], amministratore, sessione
        )
    assert (
        await mersenne_backend.persistenza.identita.Esecuzione.filter(
            gara_id=gara_linea["id"]
        ).count()
        == 1
    )


@pytest.mark.anyio
async def test_gara_discendente_rifiuta_mutazione_amministrativa(
    database: None, client_amministratore: httpx.AsyncClient
) -> None:
    """L'autorità sportiva prevale sul ruolo amministrativo dell'utente."""
    del database
    risposta_creazione = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara sintetica"}
    )
    gara_id = risposta_creazione.json()["id"]
    sequenza_prima = await (
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    )
    ultima_sequenza_prima = sequenza_prima.ultima
    partecipazione = (
        await mersenne_backend.persistenza.identita.PartecipazioneLocale.get(
            gara_id=gara_id
        )
    )
    connessione = tortoise.Tortoise.get_connection("default")
    tabella = partecipazione._meta.db_table
    campo_ruolo = (
        partecipazione._meta.fields_map["ruolo"].source_field or "ruolo"
    )
    campo_identita = (
        partecipazione._meta.fields_map["identita"].source_field or "identita"
    )
    await connessione.execute_query(
        f'UPDATE "{tabella}" SET "{campo_ruolo}" = \'discendente\' '
        f"WHERE \"{campo_identita}\" = '{partecipazione.identita}'"
    )

    risposta = await client_amministratore.post(f"/api/gare/{gara_id}/inizia")

    assert risposta.status_code == 409
    assert risposta.json()["detail"] == (
        "L'installazione locale non ha autorità di scrittura per la gara"
    )
    risposta_reset = await client_amministratore.post(
        f"/api/gare/{gara_id}/reset"
    )
    risposta_eliminazione = await client_amministratore.delete(
        f"/api/gare/{gara_id}"
    )
    assert risposta_reset.status_code == 409
    assert risposta_eliminazione.status_code == 409
    assert not await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id
    ).exists()
    assert await mersenne_backend.persistenza.gara.Gara.filter(
        id=gara_id
    ).exists()
    sequenza_dopo = await (
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    )
    assert sequenza_dopo.ultima == ultima_sequenza_prima
