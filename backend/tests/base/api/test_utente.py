# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica gli endpoint e le dipendenze HTTP degli utenti."""

import asyncio
import threading
import time
import typing
import uuid

import fastapi
import pydantic
import pytest
import starlette.requests
import tortoise.transactions

if typing.TYPE_CHECKING:
    import httpx

import mersenne_backend.api.eccezioni
import mersenne_backend.api.utente
import mersenne_backend.config.impostazioni
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.limite_tentativi
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.utente
import mersenne_backend.sicurezza.crittografia
import mersenne_backend.sicurezza.limite_tentativi
import mersenne_backend.sicurezza.password
import mersenne_backend.sicurezza.token


def _token_decodificato(
    token: str,
) -> mersenne_backend.sicurezza.token.DatiToken:
    """Decodifica un token sintetico verificato nelle attese del test."""
    dati = mersenne_backend.sicurezza.token.verifica_token(
        token,
        mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET.get_secret_value(),
    )
    assert dati is not None
    return dati


def _password_amministratore() -> str:
    return (
        mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD
    ).get_secret_value()


@pytest.mark.anyio
async def test_amministratore_ricerca_e_modifica_account_ordinari(
    client_amministratore: httpx.AsyncClient, crea_inseritore: typing.Callable
) -> None:
    """Le API amministrative espongono dati e mutazioni non segreti."""
    inseritore = await crea_inseritore("inseritore-ricercabile")
    elenco = await client_amministratore.get(
        "/api/utenti",
        params={
            "cerca": "ricercabile",
            "ruolo": "inseritore",
            "gestione": "ordinaria",
            "attivo": "true",
        },
    )
    assert elenco.status_code == 200
    assert [utente["id"] for utente in elenco.json()] == [inseritore.id]
    assert "hash_password" not in elenco.text
    assert _password_amministratore() not in elenco.text
    elenco_completo = await client_amministratore.get("/api/utenti")
    elenco_per_nome = await client_amministratore.get(
        "/api/utenti", params={"cerca": "ricercabile"}
    )
    assert elenco_completo.status_code == 200
    assert elenco_per_nome.status_code == 200
    assert [utente["id"] for utente in elenco_per_nome.json()] == [
        inseritore.id
    ]
    profilo = await client_amministratore.get(f"/api/utenti/{inseritore.id}")
    assert profilo.status_code == 200
    assert profilo.json()["puo_modificare_attivazione"] is True
    profilo_assente = await client_amministratore.get("/api/utenti/999999")
    assert profilo_assente.status_code == 404
    modifica = await client_amministratore.patch(
        f"/api/utenti/{inseritore.id}",
        json={
            "nome_utente": "inseritore-rinominato",
            "ruolo": "amministratore",
        },
    )
    assert modifica.status_code == 200
    assert modifica.json()["nome_utente"] == "inseritore-rinominato"
    assert modifica.json()["ruolo"] == "amministratore"
    invariata = await client_amministratore.patch(
        f"/api/utenti/{inseritore.id}",
        json={
            "nome_utente": "inseritore-rinominato",
            "ruolo": "amministratore",
        },
    )
    assert invariata.status_code == 200
    secondo = await crea_inseritore("inseritore-destinazione-duplicata")
    duplicato = await client_amministratore.patch(
        f"/api/utenti/{secondo.id}",
        json={"nome_utente": "inseritore-rinominato"},
    )
    assert duplicato.status_code == 409
    nessuna_modifica = await client_amministratore.patch(
        f"/api/utenti/{secondo.id}", json={}
    )
    assert nessuna_modifica.status_code == 422
    destinatario_assente = await client_amministratore.patch(
        "/api/utenti/999999", json={"nome_utente": "inesistente"}
    )
    attivazione_assente = await client_amministratore.put(
        "/api/utenti/999999/attivazione", json={"attivo": False}
    )
    assert destinatario_assente.status_code == 404
    assert attivazione_assente.status_code == 404


@pytest.mark.anyio
async def test_disattivazione_revoca_sessioni_e_conserva_assegnazioni(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable,
    crea_client_inseritore: typing.Callable,
) -> None:
    """La disattivazione revoca sessioni senza cancellare i legami storici."""
    inseritore = await crea_inseritore("inseritore-da-disattivare")
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    await gara.inseritori.add(inseritore)
    await squadra.inseritori.add(inseritore)
    client = await crea_client_inseritore(inseritore)
    try:
        risposta = await client_amministratore.put(
            f"/api/utenti/{inseritore.id}/attivazione", json={"attivo": False}
        )
        assert risposta.status_code == 204
        assert (await client.get("/api/utenti/me")).status_code == 401
        persistito = await mersenne_backend.persistenza.utente.Utente.get(
            id=inseritore.id
        )
        assert not persistito.attivo
        assert persistito.hash_password == inseritore.hash_password
        assert await gara.inseritori.filter(id=inseritore.id).exists()
        assert await squadra.inseritori.filter(id=inseritore.id).exists()
        sessione = await (
            mersenne_backend.persistenza.utente.SessioneUtente.filter(
                utente_id=inseritore.id
            ).get()
        )
        assert sessione.revocata_il is not None
        assert (
            await client_amministratore.put(
                f"/api/utenti/{inseritore.id}/attivazione",
                json={"attivo": False},
            )
        ).status_code == 204
        assert (
            await client_amministratore.put(
                f"/api/utenti/{inseritore.id}/attivazione",
                json={"attivo": True},
            )
        ).status_code == 204
        assert (await client.get("/api/utenti/me")).status_code == 401
        riattivato = await mersenne_backend.persistenza.utente.Utente.get(
            id=inseritore.id
        )
        assert riattivato.attivo
        assert await gara.inseritori.filter(id=inseritore.id).exists()
        assert await squadra.inseritori.filter(id=inseritore.id).exists()
    finally:
        await client.aclose()


@pytest.mark.anyio
async def test_account_configurati_non_modificabili_dalle_api(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Le API amministrative non possono gestire account configurati."""
    amministratore_configurato = (
        await mersenne_backend.persistenza.utente.Utente.get(
            nome_utente="admin"
        )
    )
    giuria = await (
        mersenne_backend.persistenza.utente.sincronizza_account_configurato
    )(
        "giuria1",
        "password-giuria-sintetica",
        mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
    )
    tecnico = await mersenne_backend.persistenza.utente.crea_account_tecnico()
    for account in (giuria, amministratore_configurato, tecnico):
        attivazione = await client_amministratore.put(
            f"/api/utenti/{account.id}/attivazione", json={"attivo": False}
        )
        password = await client_amministratore.put(
            f"/api/utenti/{account.id}/password",
            json={"nuova_password": "password-sintetica-nuova"},
        )
        dati = await client_amministratore.patch(
            f"/api/utenti/{account.id}", json={"nome_utente": "rinominato"}
        )
        assert attivazione.status_code == 409
        assert password.status_code == 409
        assert dati.status_code == 409
        await account.refresh_from_db()
        assert account.attivo


@pytest.mark.anyio
async def test_inseritore_non_consulta_elenco_amministrativo_utenti(
    crea_inseritore: typing.Callable, crea_client_inseritore: typing.Callable
) -> None:
    """La ricerca amministrativa non è disponibile agli inseritori."""
    inseritore = await crea_inseritore("inseritore-senza-elenco-utenti")
    client = await crea_client_inseritore(inseritore)
    risposta = await client.get("/api/utenti")
    assert risposta.status_code == 403


@pytest.mark.anyio
async def test_account_disattivato_non_riceve_token(
    client_amministratore: httpx.AsyncClient,
    client_pubblico: httpx.AsyncClient,
    crea_inseritore: typing.Callable,
) -> None:
    """Credenziali valide cessano e poi riprendono senza riaprire sessioni."""
    inseritore = await crea_inseritore("inseritore-disattivato-login")
    password = _password_amministratore()
    login_attivo = await client_pubblico.post(
        "/api/autenticazione/login",
        json={"nome_utente": inseritore.nome_utente, "password": password},
    )
    assert login_attivo.status_code == 200
    token_precedente = login_attivo.json()["access_token"]
    disattivazione = await client_amministratore.put(
        f"/api/utenti/{inseritore.id}/attivazione", json={"attivo": False}
    )
    assert disattivazione.status_code == 204
    login_disattivato = await client_pubblico.post(
        "/api/autenticazione/login",
        json={"nome_utente": inseritore.nome_utente, "password": password},
    )
    assert login_disattivato.status_code == 401
    assert "access_token" not in login_disattivato.text
    sessione_precedente = await client_pubblico.get(
        "/api/utenti/me",
        headers={"Authorization": f"Bearer {token_precedente}"},
    )
    assert sessione_precedente.status_code == 401
    assert (
        await client_amministratore.put(
            f"/api/utenti/{inseritore.id}/attivazione", json={"attivo": True}
        )
    ).status_code == 204
    login_riattivato = await client_pubblico.post(
        "/api/autenticazione/login",
        json={"nome_utente": inseritore.nome_utente, "password": password},
    )
    assert login_riattivato.status_code == 200
    sessione_revocata = await client_pubblico.get(
        "/api/utenti/me",
        headers={"Authorization": f"Bearer {token_precedente}"},
    )
    assert sessione_revocata.status_code == 401


@pytest.mark.anyio
async def test_proprio_profilo_e_cambio_password_revocano_sessioni(
    crea_inseritore: typing.Callable,
    crea_client_inseritore: typing.Callable,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il cambio personale verifica l'attuale e revoca tutte le sessioni."""
    inseritore = await crea_inseritore("inseritore-cambio-proprio")
    client = await crea_client_inseritore(inseritore)

    async def verifica_password_sintetica(
        hash_password: str | None,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        if prima_elaborazione is not None:
            await prima_elaborazione()
        return hash_password == inseritore.hash_password and password == (
            "password-corrente-sintetica"
        )

    async def crea_hash_sintetico(password: str) -> str:
        assert password == "password-nuova-sintetica"
        return "hash-password-nuovo-sintetico"

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica_password_sintetica,
    )
    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "crea_hash_password_non_bloccante",
        crea_hash_sintetico,
    )
    profilo = await client.get("/api/utenti/me")
    assert profilo.status_code == 200
    assert profilo.json()["id"] == inseritore.id
    assert profilo.json()["puo_cambiare_password"] is True
    risposta = await client.put(
        "/api/utenti/me/password",
        json={
            "password_corrente": "password-corrente-sintetica",
            "nuova_password": "password-nuova-sintetica",
        },
    )
    assert risposta.status_code == 204
    assert (await client.get("/api/utenti/me")).status_code == 401
    await inseritore.refresh_from_db()
    assert inseritore.hash_password == "hash-password-nuovo-sintetico"


@pytest.mark.anyio
async def test_cambio_password_proprio_con_pbkdf2_effettivo(
    crea_inseritore: typing.Callable,
    crea_client_inseritore: typing.Callable,
    client_pubblico: httpx.AsyncClient,
) -> None:
    """Il cambio personale sostituisce le credenziali e revoca solo sé."""
    password_precedente = "password-precedente-propria-sintetica"
    password_nuova = "password-nuova-propria-sintetica"
    hash_iniziale = await (
        mersenne_backend.sicurezza.crittografia.crea_hash_password_non_bloccante
    )(password_precedente)
    inseritore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-cambio-reale-proprio",
        hash_password=hash_iniziale,
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
    )
    client_inseritore = await crea_client_inseritore(inseritore)
    altro_inseritore = await crea_inseritore(
        "inseritore-sessione-non-revocata-proprio"
    )
    client_altro_inseritore = await crea_client_inseritore(altro_inseritore)

    modifica = await client_inseritore.put(
        "/api/utenti/me/password",
        json={
            "password_corrente": password_precedente,
            "nuova_password": password_nuova,
        },
    )
    login_precedente = await client_pubblico.post(
        "/api/autenticazione/login",
        json={
            "nome_utente": inseritore.nome_utente,
            "password": password_precedente,
        },
    )
    login_nuovo = await client_pubblico.post(
        "/api/autenticazione/login",
        json={
            "nome_utente": inseritore.nome_utente,
            "password": password_nuova,
        },
    )

    assert modifica.status_code == 204
    assert login_precedente.status_code == 401
    assert login_nuovo.status_code == 200
    assert (await client_inseritore.get("/api/utenti/me")).status_code == 401
    assert (
        await client_altro_inseritore.get("/api/utenti/me")
    ).status_code == 200
    assert (
        await client_pubblico.get(
            "/api/utenti/me",
            headers={
                "Authorization": f"Bearer {login_nuovo.json()['access_token']}"
            },
        )
    ).status_code == 200


@pytest.mark.anyio
async def test_cambio_password_amministrativo_con_pbkdf2_effettivo(
    client_amministratore: httpx.AsyncClient,
    crea_client_inseritore: typing.Callable,
    client_pubblico: httpx.AsyncClient,
) -> None:
    """Il cambio amministrativo invalida solo le sessioni del destinatario."""
    password_precedente = "password-precedente-amministrativa-sintetica"
    password_nuova = "password-nuova-amministrativa-sintetica"
    hash_iniziale = await (
        mersenne_backend.sicurezza.crittografia.crea_hash_password_non_bloccante
    )(password_precedente)
    inseritore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-cambio-reale-amministrativo",
        hash_password=hash_iniziale,
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
    )
    client_inseritore = await crea_client_inseritore(inseritore)

    modifica = await client_amministratore.put(
        f"/api/utenti/{inseritore.id}/password",
        json={"nuova_password": password_nuova},
    )
    login_precedente = await client_pubblico.post(
        "/api/autenticazione/login",
        json={
            "nome_utente": inseritore.nome_utente,
            "password": password_precedente,
        },
    )
    login_nuovo = await client_pubblico.post(
        "/api/autenticazione/login",
        json={
            "nome_utente": inseritore.nome_utente,
            "password": password_nuova,
        },
    )

    assert modifica.status_code == 204
    assert login_precedente.status_code == 401
    assert login_nuovo.status_code == 200
    assert (await client_inseritore.get("/api/utenti/me")).status_code == 401
    assert (
        await client_amministratore.get("/api/utenti/me")
    ).status_code == 200
    assert (
        await client_pubblico.get(
            "/api/utenti/me",
            headers={
                "Authorization": f"Bearer {login_nuovo.json()['access_token']}"
            },
        )
    ).status_code == 200


@pytest.mark.anyio
async def test_cambio_password_proprio_rifiuta_errore_e_conserva_hash_invariato(
    crea_inseritore: typing.Callable,
    crea_client_inseritore: typing.Callable,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Una verifica errata fallisce e una password invariata non riscrive."""
    inseritore = await crea_inseritore("inseritore-password-invariata")
    hash_iniziale = inseritore.hash_password
    client = await crea_client_inseritore(inseritore)
    risultato_verifica = False

    async def verifica_password(
        nome_utente: str,
        hash_password: str | None,
        password: str,
        richiesta: starlette.requests.Request,
    ) -> bool:
        del nome_utente, hash_password, password, richiesta
        return risultato_verifica

    monkeypatch.setattr(
        mersenne_backend.api.utente,
        "_verifica_password_con_limite",
        verifica_password,
    )
    dati = {
        "password_corrente": "password-corrente-di-prova",
        "nuova_password": "password-corrente-di-prova",
    }
    rifiutata = await client.put("/api/utenti/me/password", json=dati)
    assert rifiutata.status_code == 401

    risultato_verifica = True
    invariata = await client.put("/api/utenti/me/password", json=dati)
    assert invariata.status_code == 204
    await inseritore.refresh_from_db()
    assert inseritore.hash_password == hash_iniziale


@pytest.mark.anyio
async def test_account_configurato_non_cambia_password_dal_proprio_profilo(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La password dell'amministratore segue la configurazione installativa."""
    risposta = await client_amministratore.put(
        "/api/utenti/me/password",
        json={
            "password_corrente": "password-corrente-di-prova",
            "nuova_password": "password-nuova-di-prova",
        },
    )

    assert risposta.status_code == 409


@pytest.mark.anyio
async def test_cambio_password_amministrativo_rifiuta_assente_e_non_admin(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable,
    crea_client_inseritore: typing.Callable,
) -> None:
    """Il cambio amministrativo richiede ruolo e destinatario esistenti."""
    assente = await client_amministratore.put(
        "/api/utenti/999999/password",
        json={"nuova_password": "nuova-password-amministrativa"},
    )
    inseritore = await crea_inseritore("inseritore-no-cambio-admin")
    client_inseritore = await crea_client_inseritore(inseritore)
    non_amministrativa = await client_inseritore.put(
        f"/api/utenti/{inseritore.id}/password",
        json={"nuova_password": "nuova-password-amministrativa"},
    )

    assert assente.status_code == 404
    assert non_amministrativa.status_code == 403


@pytest.mark.anyio
async def test_cambio_password_amministrativo_invariato_non_riscrive_hash(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Una password già uguale non genera un nuovo hash persistente."""
    destinatario = await crea_inseritore("inseritore-password-admin-invariata")
    hash_iniziale = destinatario.hash_password

    async def verifica_password(
        hash_password: str | None,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        del hash_password, password, prima_elaborazione
        return True

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica_password,
    )
    risposta = await client_amministratore.put(
        f"/api/utenti/{destinatario.id}/password",
        json={"nuova_password": "password-già-configurata"},
    )

    assert risposta.status_code == 204
    await destinatario.refresh_from_db()
    assert destinatario.hash_password == hash_iniziale


@pytest.mark.anyio
async def test_api_utenti_traduce_errori_persistenti_senza_simulare_concorrenza(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gli errori persistenti diventano risposte HTTP senza dettagli interni."""
    destinatario = await crea_inseritore("inseritore-mutazione-concorrente")

    async def rifiuta_mutazione_concorrente(*argomenti: object) -> None:
        del argomenti
        raise mersenne_backend.persistenza.utente.ModificaAccountNonAutorizzata(
            "privilegio non più corrente"
        )

    monkeypatch.setattr(
        mersenne_backend.persistenza.utente,
        "modifica_dati_account_ordinario",
        rifiuta_mutazione_concorrente,
    )
    modifica = await client_amministratore.patch(
        f"/api/utenti/{destinatario.id}",
        json={"nome_utente": "inseritore-mutazione-rifiutata"},
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.utente,
        "modifica_attivazione_account_ordinario",
        rifiuta_mutazione_concorrente,
    )
    attivazione = await client_amministratore.put(
        f"/api/utenti/{destinatario.id}/attivazione", json={"attivo": False}
    )

    assert modifica.status_code == 409
    assert attivazione.status_code == 409


@pytest.mark.anyio
async def test_cambi_password_rifiutano_sessione_o_hash_divenuti_obsoleti(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable,
    crea_client_inseritore: typing.Callable,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """I cambi rifiutano sessioni revocate e hash cambiati durante PBKDF2."""
    proprietario = await crea_inseritore("inseritore-password-concorrente")
    client_proprietario = await crea_client_inseritore(proprietario)

    async def verifica_corrente(
        nome_utente: str,
        hash_password: str | None,
        password: str,
        richiesta: starlette.requests.Request,
    ) -> bool:
        del nome_utente, hash_password, password, richiesta
        return True

    async def crea_hash_nuovo(password: str) -> str:
        del password
        return "hash-nuovo-di-prova"

    async def sessione_revocata(*argomenti: object) -> bool:
        del argomenti
        raise mersenne_backend.persistenza.utente.ModificaAccountNonAutorizzata(
            "sessione revocata durante la richiesta"
        )

    monkeypatch.setattr(
        mersenne_backend.api.utente,
        "_verifica_password_con_limite",
        verifica_corrente,
    )
    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "crea_hash_password_non_bloccante",
        crea_hash_nuovo,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.utente,
        "aggiorna_password_propria_e_revoca_sessioni",
        sessione_revocata,
    )
    dati_propri = {
        "password_corrente": "password-corrente-di-prova",
        "nuova_password": "password-nuova-di-prova",
    }
    sessione_obsoleta = await client_proprietario.put(
        "/api/utenti/me/password", json=dati_propri
    )

    async def hash_obsoleto(*argomenti: object) -> bool:
        del argomenti
        return False

    monkeypatch.setattr(
        mersenne_backend.persistenza.utente,
        "aggiorna_password_propria_e_revoca_sessioni",
        hash_obsoleto,
    )
    hash_proprio_obsoleto = await client_proprietario.put(
        "/api/utenti/me/password", json=dati_propri
    )

    destinatario = await crea_inseritore("inseritore-hash-admin-obsoleto")

    async def password_diversa(
        hash_password: str | None,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        del hash_password, password, prima_elaborazione
        return False

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        password_diversa,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.utente,
        "aggiorna_password_ordinaria_da_amministratore",
        hash_obsoleto,
    )
    hash_amministrativo_obsoleto = await client_amministratore.put(
        f"/api/utenti/{destinatario.id}/password",
        json={"nuova_password": "password-amministrativa-nuova"},
    )

    assert sessione_obsoleta.status_code == 401
    assert hash_proprio_obsoleto.status_code == 409
    assert hash_amministrativo_obsoleto.status_code == 409


@pytest.mark.anyio
async def test_cambio_password_amministrativo_rifiuta_coda_crittografica_satura(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La coda satura produce 503 sia in verifica sia durante il nuovo hash."""
    destinatario = await crea_inseritore("inseritore-coda-password")

    async def coda_esaurita(
        *argomenti: object, **parole_chiave: object
    ) -> bool:
        del argomenti, parole_chiave
        raise mersenne_backend.sicurezza.crittografia.CodaCrittograficaEsaurita

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        coda_esaurita,
    )
    rifiuto_verifica = await client_amministratore.put(
        f"/api/utenti/{destinatario.id}/password",
        json={"nuova_password": "password-amministrativa-nuova"},
    )

    async def password_diversa(
        hash_password: str | None,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        del hash_password, password, prima_elaborazione
        return False

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        password_diversa,
    )
    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "crea_hash_password_non_bloccante",
        coda_esaurita,
    )
    rifiuto_hash = await client_amministratore.put(
        f"/api/utenti/{destinatario.id}/password",
        json={"nuova_password": "password-amministrativa-nuova"},
    )

    assert rifiuto_verifica.status_code == 503
    assert rifiuto_hash.status_code == 503


@pytest.mark.anyio
async def test_cambio_password_amministrativo_solo_account_ordinario(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable,
    crea_client_inseritore: typing.Callable,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il cambio amministrativo aggiorna il solo account ordinario mirato."""
    inseritore = await crea_inseritore("inseritore-cambio-amministrativo")
    client_utente = await crea_client_inseritore(inseritore)

    async def verifica_password_sintetica(
        hash_password: str | None,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        del hash_password, password, prima_elaborazione
        return False

    async def crea_hash_sintetico(password: str) -> str:
        assert password == "password-amministrativa-nuova"
        return "hash-amministrativo-nuovo-sintetico"

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica_password_sintetica,
    )
    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "crea_hash_password_non_bloccante",
        crea_hash_sintetico,
    )
    risposta = await client_amministratore.put(
        f"/api/utenti/{inseritore.id}/password",
        json={"nuova_password": "password-amministrativa-nuova"},
    )
    assert risposta.status_code == 204
    assert (await client_utente.get("/api/utenti/me")).status_code == 401
    await inseritore.refresh_from_db()
    assert inseritore.hash_password == "hash-amministrativo-nuovo-sintetico"


@pytest.mark.anyio
async def test_cambio_password_amministrativo_rilegge_ruolo_concorrente(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable,
    crea_client_inseritore: typing.Callable,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un amministratore ordinario declassato durante PBKDF2 viene rifiutato."""
    amministratore_ordinario = await crea_inseritore(
        "amministratore-ordinario-concorrente"
    )
    client_amministratore_ordinario = await crea_client_inseritore(
        amministratore_ordinario
    )
    promozione = await client_amministratore.patch(
        f"/api/utenti/{amministratore_ordinario.id}",
        json={"ruolo": "amministratore"},
    )
    assert promozione.status_code == 200
    destinatario = await crea_inseritore(
        "inseritore-amministrazione-concorrente"
    )

    async def crea_hash_dopo_declassamento(password: str) -> str:
        del password
        declassamento = await client_amministratore.patch(
            f"/api/utenti/{amministratore_ordinario.id}",
            json={"ruolo": "inseritore"},
        )
        assert declassamento.status_code == 200
        return "hash-sintetico-non-applicato"

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "crea_hash_password_non_bloccante",
        crea_hash_dopo_declassamento,
    )
    risposta = await client_amministratore_ordinario.put(
        f"/api/utenti/{destinatario.id}/password",
        json={"nuova_password": "password-amministrativa-nuova"},
    )

    assert risposta.status_code == 409
    await destinatario.refresh_from_db()
    assert destinatario.hash_password != "hash-sintetico-non-applicato"


@pytest.mark.anyio
async def test_creazione_utente_rilegge_ruolo_dopo_hash(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable,
    crea_client_inseritore: typing.Callable,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La creazione rifiuta l'amministratore declassato durante PBKDF2."""
    amministratore_ordinario = await crea_inseritore(
        "amministratore-creazione-concorrente"
    )
    client_amministratore_ordinario = await crea_client_inseritore(
        amministratore_ordinario
    )
    promozione = await client_amministratore.patch(
        f"/api/utenti/{amministratore_ordinario.id}",
        json={"ruolo": "amministratore"},
    )
    assert promozione.status_code == 200

    async def crea_hash_dopo_declassamento(password: str) -> str:
        del password
        declassamento = await client_amministratore.patch(
            f"/api/utenti/{amministratore_ordinario.id}",
            json={"ruolo": "inseritore"},
        )
        assert declassamento.status_code == 200
        return "hash-sintetico-non-applicato"

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "crea_hash_password_non_bloccante",
        crea_hash_dopo_declassamento,
    )
    risposta = await client_amministratore_ordinario.post(
        "/api/utenti",
        json={
            "nome_utente": "utente-creazione-rifiutata",
            "password": "password-sintetica-per-creazione",
        },
    )

    assert risposta.status_code == 409
    assert not await mersenne_backend.persistenza.utente.Utente.filter(
        nome_utente="utente-creazione-rifiutata"
    ).exists()


@pytest.mark.anyio
async def test_creazione_concorrente_rispetta_unicita_del_nome_persistito(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Due richieste che superano il precontrollo producono un solo account."""
    elaborazioni = 0
    entrambe_in_elaborazione = asyncio.Event()

    async def attendi_seconda_richiesta(password: str) -> str:
        nonlocal elaborazioni
        del password
        elaborazioni += 1
        if elaborazioni == 2:
            entrambe_in_elaborazione.set()
        await entrambe_in_elaborazione.wait()
        return "hash-di-prova-per-conflitto-concorrente"

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "crea_hash_password_non_bloccante",
        attendi_seconda_richiesta,
    )
    richieste = await asyncio.gather(
        client_amministratore.post(
            "/api/utenti",
            json={
                "nome_utente": "utente-univoco-concorrente",
                "password": "password-sintetica-concorrente-a",
            },
        ),
        client_amministratore.post(
            "/api/utenti",
            json={
                "nome_utente": "utente-univoco-concorrente",
                "password": "password-sintetica-concorrente-b",
            },
        ),
    )

    assert sorted(risposta.status_code for risposta in richieste) == [201, 409]
    assert elaborazioni == 2
    assert (
        await mersenne_backend.persistenza.utente.Utente.filter(
            nome_utente="utente-univoco-concorrente"
        ).count()
        == 1
    )


@pytest.mark.anyio
async def test_amministratori_ordinari_si_bloccano_in_ordine_stabile(
    database: None, hash_password_amministratore: str
) -> None:
    """Due amministratori possono modificarsi senza deadlock reciproci."""
    del database
    amministratore_uno = await (
        mersenne_backend.persistenza.utente.Utente.create
    )(
        nome_utente="amministratore-ordinario-uno",
        hash_password=hash_password_amministratore,
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    amministratore_due = await (
        mersenne_backend.persistenza.utente.Utente.create
    )(
        nome_utente="amministratore-ordinario-due",
        hash_password=hash_password_amministratore,
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    istante = int(time.time())
    sessione_uno = await (
        mersenne_backend.persistenza.utente.SessioneUtente.create(
            utente=amministratore_uno,
            creata_il=istante,
            scade_il=istante + 3600,
        )
    )
    sessione_due = await (
        mersenne_backend.persistenza.utente.SessioneUtente.create(
            utente=amministratore_due,
            creata_il=istante,
            scade_il=istante + 3600,
        )
    )

    modifiche = await asyncio.wait_for(
        asyncio.gather(
            mersenne_backend.persistenza.utente.modifica_dati_account_ordinario(
                amministratore_uno.id,
                sessione_uno.id,
                amministratore_due.id,
                "amministratore-secondo-rinominato",
                None,
            ),
            mersenne_backend.persistenza.utente.modifica_dati_account_ordinario(
                amministratore_due.id,
                sessione_due.id,
                amministratore_uno.id,
                "amministratore-primo-rinominato",
                None,
            ),
        ),
        timeout=10,
    )

    assert all(utente is not None for utente in modifiche)
    await amministratore_uno.refresh_from_db()
    await amministratore_due.refresh_from_db()
    assert amministratore_uno.nome_utente == "amministratore-primo-rinominato"
    assert amministratore_due.nome_utente == "amministratore-secondo-rinominato"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("percorso", "payload"),
    [
        (
            "/api/utenti/me/password",
            {
                "password_corrente": "valore-riservato-sintetico",
                "nuova_password": "x" * 257,
            },
        ),
        (
            "/api/utenti/123/password",
            {"nuova_password": "valore-riservato-sintetico" + "x" * 257},
        ),
    ],
    ids=("cambio-proprio", "cambio-amministrativo"),
)
async def test_validazione_cambio_password_non_divulga_valori(
    client_amministratore: httpx.AsyncClient,
    percorso: str,
    payload: dict[str, str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Gli errori dei nuovi ingressi password non rivelano il payload."""
    risposta = await client_amministratore.put(percorso, json=payload)
    testo_riservato = next(
        valore for valore in payload.values() if len(valore) > 200
    )
    assert risposta.status_code == 422
    assert testo_riservato not in risposta.text
    assert testo_riservato not in caplog.text


@pytest.mark.anyio
async def test_login_emette_sessioni_distinte_per_lo_stesso_utente(
    client_pubblico: httpx.AsyncClient, amministratore_preparato: None
) -> None:
    """Login simultanei generano identità persistenti indipendenti."""
    del amministratore_preparato
    risposte = await asyncio.gather(
        *(
            client_pubblico.post(
                "/api/autenticazione/login",
                json={
                    "nome_utente": "admin",
                    "password": _password_amministratore(),
                },
            )
            for _ in range(2)
        )
    )

    assert all(risposta.status_code == 200 for risposta in risposte)
    dati_token = [
        _token_decodificato(risposta.json()["access_token"])
        for risposta in risposte
    ]
    assert dati_token[0].id_sessione != dati_token[1].id_sessione
    assert (
        await mersenne_backend.persistenza.utente.SessioneUtente.filter(
            utente_id=dati_token[0].id_utente
        ).count()
        == 2
    )
    elenco = await client_pubblico.get(
        "/api/autenticazione/sessioni",
        headers={
            "Authorization": f"Bearer {risposte[0].json()['access_token']}"
        },
    )
    assert elenco.status_code == 200
    assert {voce["id"] for voce in elenco.json()} == {
        str(dato.id_sessione) for dato in dati_token
    }
    assert all("access_token" not in voce for voce in elenco.json())


@pytest.mark.anyio
async def test_logout_revoca_la_sessione_corrente(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il logout rende inutilizzabile subito il token della sessione."""
    risposta_logout = await client_amministratore.post(
        "/api/autenticazione/logout"
    )
    richiesta_successiva = await client_amministratore.get(
        "/api/autenticazione/sessioni"
    )

    assert risposta_logout.status_code == 204
    assert richiesta_successiva.status_code == 401


@pytest.mark.anyio
async def test_revoca_selettiva_non_invalida_le_altre_sessioni(
    client_pubblico: httpx.AsyncClient, amministratore_preparato: None
) -> None:
    """La revoca di una sessione conserva le altre sessioni dell'utente."""
    del amministratore_preparato
    risposte = await asyncio.gather(
        *(
            client_pubblico.post(
                "/api/autenticazione/login",
                json={
                    "nome_utente": "admin",
                    "password": _password_amministratore(),
                },
            )
            for _ in range(2)
        )
    )
    token_primo = risposte[0].json()["access_token"]
    token_secondo = risposte[1].json()["access_token"]
    id_secondo = _token_decodificato(token_secondo).id_sessione

    revoca = await client_pubblico.delete(
        f"/api/autenticazione/sessioni/{id_secondo}",
        headers={"Authorization": f"Bearer {token_primo}"},
    )
    sessione_revocata = await client_pubblico.get(
        "/api/autenticazione/sessioni",
        headers={"Authorization": f"Bearer {token_secondo}"},
    )
    sessione_conservata = await client_pubblico.get(
        "/api/autenticazione/sessioni",
        headers={"Authorization": f"Bearer {token_primo}"},
    )

    assert revoca.status_code == 204
    assert sessione_revocata.status_code == 401
    assert sessione_conservata.status_code == 200


@pytest.mark.anyio
async def test_revoca_selettiva_rifiuta_una_sessione_inesistente(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La revoca non conferma sessioni assenti o altrui."""
    id_assente = uuid.uuid4()

    risposta = await client_amministratore.delete(
        f"/api/autenticazione/sessioni/{id_assente}"
    )

    assert risposta.status_code == 404
    assert risposta.json()["detail"] == "Sessione non trovata"


@pytest.mark.anyio
async def test_sessione_scaduta_rifiuta_il_token_ancora_firmato(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La scadenza persistente prevale sulla sola firma valida."""
    token = client_amministratore.headers["Authorization"].removeprefix(
        "Bearer "
    )
    dati = _token_decodificato(token)
    await mersenne_backend.persistenza.utente.SessioneUtente.filter(
        id=dati.id_sessione
    ).update(scade_il=1)

    risposta = await client_amministratore.get("/api/autenticazione/sessioni")

    assert risposta.status_code == 401


@pytest.mark.anyio
async def test_verifica_amministratore_rifiuta_sessione_revocata_nel_database(
    amministratore_preparato: None, crea_sessione_token: typing.Callable
) -> None:
    """Il controllo transazionale intercetta la revoca successiva al login."""
    del amministratore_preparato
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    token = await crea_sessione_token(amministratore)
    dati_token = _token_decodificato(token)
    sessione = await (
        mersenne_backend.persistenza.utente.SessioneUtente.filter(
            id=dati_token.id_sessione
        )
        .select_related("utente")
        .get()
    )
    await mersenne_backend.persistenza.utente.SessioneUtente.filter(
        id=sessione.id
    ).update(revocata_il=int(time.time()))

    async with tortoise.transactions.in_transaction() as connessione:
        with pytest.raises(fastapi.HTTPException) as errore:
            await (
                mersenne_backend.api.utente.verifica_amministratore_in_transazione
            )(sessione, connessione)

    assert errore.value.status_code == 401


@pytest.mark.anyio
async def test_rotazione_segreto_rifiuta_token_vecchi_con_sessione_persistente(
    client_amministratore: httpx.AsyncClient,
    client_pubblico: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La rotazione invalida la firma; le righe sessione restano persistenti."""
    utente = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    sessione = await mersenne_backend.persistenza.utente.SessioneUtente.filter(
        utente_id=utente.id
    ).first()
    assert sessione is not None
    token_precedente = client_amministratore.headers[
        "Authorization"
    ].removeprefix("Bearer ")
    segreto_ruotato = (
        "segreto-token-ruotato-sintetico-000000000000000000000000000000000"
    )
    monkeypatch.setattr(
        mersenne_backend.config.impostazioni.impostazioni,
        "TOKEN_SECRET",
        pydantic.SecretStr(segreto_ruotato),
    )
    token_nuovo = mersenne_backend.sicurezza.token.crea_token(
        utente.id, sessione.id, segreto_ruotato, sessione.scade_il
    )

    risposta_precedente = await client_pubblico.get(
        "/api/autenticazione/sessioni",
        headers={"Authorization": f"Bearer {token_precedente}"},
    )
    risposta_ruotata = await client_pubblico.get(
        "/api/autenticazione/sessioni",
        headers={"Authorization": f"Bearer {token_nuovo}"},
    )

    assert risposta_precedente.status_code == 401
    assert risposta_ruotata.status_code == 200
    assert sessione.id in {
        uuid.UUID(elemento["id"]) for elemento in risposta_ruotata.json()
    }
    await sessione.refresh_from_db()
    assert sessione.revocata_il is None


@pytest.mark.anyio
async def test_autenticazione_rifiuta_account_umano_persistente_incoerente(
    client_amministratore: httpx.AsyncClient,
    client_pubblico: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Login e sessioni attive rifiutano un account privo di ruolo."""
    utente = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    await mersenne_backend.persistenza.utente.Utente.filter(
        id=utente.id
    ).update(ruolo=None)

    async def verifica_sintetica(
        hash_password: str,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        del hash_password, password
        if prima_elaborazione is not None:
            await prima_elaborazione()
        return True

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica_sintetica,
    )
    risposta_login = await client_pubblico.post(
        "/api/autenticazione/login",
        json={"nome_utente": "admin", "password": _password_amministratore()},
    )
    risposta_sessione = await client_amministratore.get(
        "/api/autenticazione/sessioni"
    )

    assert risposta_login.status_code == 401
    assert risposta_sessione.status_code == 401


@pytest.mark.anyio
async def test_cambio_password_revoca_tutte_le_sessioni_dell_account(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il percorso persistente comune revoca le sessioni dell'utente mutato."""
    token = client_amministratore.headers["Authorization"].removeprefix(
        "Bearer "
    )
    dati = _token_decodificato(token)
    utente = await mersenne_backend.persistenza.utente.Utente.get(
        id=dati.id_utente
    )
    assert utente.hash_password is not None
    hash_nuovo = "hash-amministrativo-ruotato-sintetico"

    aggiornata = await (
        mersenne_backend.persistenza.utente.aggiorna_password_e_revoca_sessioni
    )(utente.id, utente.hash_password, hash_nuovo)
    risposta = await client_amministratore.get("/api/autenticazione/sessioni")

    assert aggiornata
    assert risposta.status_code == 401


@pytest.mark.anyio
async def test_ricreazione_stesso_nome_non_riattiva_la_sessione_precedente(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La cancellazione dell'account elimina le sue sessioni persistenti."""
    utente = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    await utente.delete()
    await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="admin",
        hash_password=utente.hash_password,
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )

    risposta = await client_amministratore.get("/api/autenticazione/sessioni")

    assert risposta.status_code == 401


@pytest.mark.anyio
async def test_account_tecnico_non_puo_autenticarsi_come_utente_umano(
    client_pubblico: httpx.AsyncClient, database: None
) -> None:
    """L'identità tecnica locale è esclusa dal login umano ordinario."""
    del database
    await mersenne_backend.persistenza.utente.crea_account_tecnico()

    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={
            "nome_utente": "sincronizzatore",
            "password": "password-sintetica-per-login",
        },
    )

    assert risposta.status_code == 401
    assert (
        await mersenne_backend.persistenza.utente.SessioneUtente.all().count()
        == 0
    )


@pytest.mark.anyio
async def test_login_non_emette_sessione_se_password_cambia_durante_pbkdf2(
    client_pubblico: httpx.AsyncClient,
    amministratore_preparato: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un login concorrente non usa credenziali divenute obsolete."""
    del amministratore_preparato
    utente = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )

    async def verifica_e_ruota_password(
        hash_password: str,
        password: str,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        if prima_elaborazione is not None:
            await prima_elaborazione()
        risultato = await asyncio.to_thread(
            mersenne_backend.sicurezza.password.verifica_password,
            hash_password,
            password,
        )
        await mersenne_backend.persistenza.utente.Utente.filter(
            id=utente.id
        ).update(hash_password="hash-obsoleto-dopo-verifica-sintetica")
        return risultato

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica_e_ruota_password,
    )
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={"nome_utente": "admin", "password": _password_amministratore()},
    )

    assert risposta.status_code == 401
    assert (
        await mersenne_backend.persistenza.utente.SessioneUtente.all().count()
        == 0
    )


@pytest.mark.anyio
async def test_login_rifiuta_disattivazione_concorrente(
    client_pubblico: httpx.AsyncClient,
    crea_inseritore: typing.Callable,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Una disattivazione concorrente prevale sulla verifica già iniziata."""
    inseritore = await crea_inseritore("inseritore-disattivato-concorrente")

    async def verifica_e_disattiva(
        hash_password: str | None,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        del hash_password, password
        if prima_elaborazione is not None:
            await prima_elaborazione()
        await mersenne_backend.persistenza.utente.Utente.filter(
            id=inseritore.id
        ).update(attivo=False)
        return True

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica_e_disattiva,
    )
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={
            "nome_utente": inseritore.nome_utente,
            "password": "password-sintetica-corrente",
        },
    )
    assert risposta.status_code == 401
    assert "access_token" not in risposta.text
    assert (
        await mersenne_backend.persistenza.utente.SessioneUtente.filter(
            utente_id=inseritore.id
        ).count()
        == 0
    )


@pytest.mark.anyio
async def test_token_valido_di_utente_inesistente_restituisce_401(
    client_pubblico: httpx.AsyncClient,
) -> None:
    """Un token firmato per un utente assente non autentica la richiesta."""
    token = mersenne_backend.sicurezza.token.crea_token(
        9_999_999,
        uuid.uuid4(),
        mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET.get_secret_value(),
        int(time.time()) + 3600,
    )
    risposta = await client_pubblico.post(
        "/api/utenti",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "nome_utente": "mai-creato",
            "password": "password-sintetica-lunga",
        },
    )

    assert risposta.status_code == 401
    assert risposta.json()["detail"] == "Sessione non valida o revocata"
    assert risposta.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.anyio
async def test_inseritore_non_crea_utenti(
    crea_inseritore: typing.Callable[..., typing.Awaitable[object]],
    crea_client_inseritore: typing.Callable[
        ..., typing.Awaitable[httpx.AsyncClient]
    ],
) -> None:
    """Un inseritore non può usare l'endpoint amministrativo degli utenti."""
    inseritore = await crea_inseritore("inseritore-utenti")
    client_inseritore = await crea_client_inseritore(inseritore)
    risposta = await client_inseritore.post(
        "/api/utenti",
        json={
            "nome_utente": "utente-non-creato",
            "password": "password-sintetica-lunga",
        },
    )

    assert risposta.status_code == 403
    assert not await mersenne_backend.persistenza.utente.Utente.exists(
        nome_utente="utente-non-creato"
    )


@pytest.mark.anyio
async def test_login_rifiuta_nome_utente_inesistente(
    client_pubblico: httpx.AsyncClient,
) -> None:
    """Il login rifiuta un nome utente che non esiste."""
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={"nome_utente": "utente-inesistente", "password": "password"},
    )

    assert risposta.status_code == 401
    assert risposta.json()["detail"] == "Credenziali non valide"
    assert risposta.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.anyio
async def test_login_rifiuta_password_errata_via_http(
    client_amministratore: httpx.AsyncClient, client_pubblico: httpx.AsyncClient
) -> None:
    """Il login HTTP rifiuta una password errata per un utente esistente."""
    del client_amministratore
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={"nome_utente": "admin", "password": "password-errata"},
    )

    assert risposta.status_code == 401
    assert risposta.json()["detail"] == "Credenziali non valide"
    assert risposta.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.anyio
async def test_login_falliti_usa_la_stessa_verifica_crittografica(
    client_amministratore: httpx.AsyncClient,
    client_pubblico: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Utente assente e password errata percorrono lo stesso verificatore."""
    del client_amministratore
    hash_verificati: list[str] = []

    async def verifica(
        hash_password: str | None,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        if prima_elaborazione is not None:
            await prima_elaborazione()
        del password
        if hash_password is None:
            hash_verificati.append(
                mersenne_backend.sicurezza.password.HASH_PASSWORD_UTENTE_ASSENTE
            )
        else:
            hash_verificati.append(hash_password)
        return False

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica,
    )
    risposte = []
    for nome_utente in ("utente-inesistente", "admin"):
        risposte.append(
            await client_pubblico.post(
                "/api/autenticazione/login",
                json={"nome_utente": nome_utente, "password": "errata"},
            )
        )

    assert [risposta.status_code for risposta in risposte] == [401, 401]
    assert risposte[0].json() == risposte[1].json()
    assert len(hash_verificati) == 2
    assert hash_verificati[0] == (
        mersenne_backend.sicurezza.password.HASH_PASSWORD_UTENTE_ASSENTE
    )
    assert hash_verificati[1] != hash_verificati[0]


@pytest.mark.anyio
async def test_login_blocca_dopo_cinque_errori_e_non_divulga_dati(
    client_pubblico: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dopo cinque verifiche la password non raggiunge più PBKDF2."""
    verifiche = 0

    async def verifica(
        hash_password: str,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        if prima_elaborazione is not None:
            await prima_elaborazione()
        nonlocal verifiche
        del hash_password, password
        verifiche += 1
        return False

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica,
    )
    risposte = []
    for _ in range(6):
        risposte.append(
            await client_pubblico.post(
                "/api/autenticazione/login",
                json={
                    "nome_utente": "utente-limite-sintetico",
                    "password": "password-sintetica-errata",
                },
            )
        )

    assert [risposta.status_code for risposta in risposte] == [
        401,
        401,
        401,
        401,
        401,
        429,
    ]
    assert int(risposte[-1].headers["Retry-After"]) > 0
    assert "password-sintetica-errata" not in risposte[-1].text
    assert verifiche == 5


@pytest.mark.anyio
async def test_account_limitato_non_esegue_pbkdf2(
    client_amministratore: httpx.AsyncClient,
    client_pubblico: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il limite rifiuta ogni verifica successiva fino alla scadenza."""
    verifiche = 0

    async def verifica(
        hash_password: str,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        if prima_elaborazione is not None:
            await prima_elaborazione()
        nonlocal verifiche
        del hash_password
        verifiche += 1
        return (
            password
            == (
                mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD
            ).get_secret_value()
        )

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica,
    )
    for _ in range(5):
        risposta = await client_pubblico.post(
            "/api/autenticazione/login",
            json={"nome_utente": "admin", "password": "errata-sintetica"},
        )
        assert risposta.status_code == 401

    risposta_valida = await client_pubblico.post(
        "/api/autenticazione/login",
        json={
            "nome_utente": "admin",
            "password": (
                mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD
            ).get_secret_value(),
        },
    )

    assert risposta_valida.status_code == 429
    assert "access_token" not in risposta_valida.json()
    assert verifiche == 5
    del client_amministratore


@pytest.mark.anyio
async def test_origine_condivisa_limitata_rifiuta_prima_di_pbkdf2(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """L'origine oltre soglia è rifiutata prima della verifica password."""
    istante = int(time.time())
    monkeypatch.setattr(
        mersenne_backend.persistenza.limite_tentativi.time,
        "time",
        lambda: istante,
    )
    segreto = (
        mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET
    ).get_secret_value()
    for indice in range(
        mersenne_backend.sicurezza.limite_tentativi.LIMITE_TENTATIVI_ORIGINE
    ):
        esito = await (
            mersenne_backend.persistenza.limite_tentativi
        ).registra_tentativo_accesso(
            f"utente-proxy-{indice}", "192.0.2.50", segreto
        )
        assert esito.attesa_secondi is None

    verifiche = 0

    async def verifica(
        hash_password: str,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        if prima_elaborazione is not None:
            await prima_elaborazione()
        nonlocal verifiche
        del hash_password
        verifiche += 1
        return (
            password
            == (
                mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD
            ).get_secret_value()
        )

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica,
    )
    richiesta = starlette.requests.Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/autenticazione/login",
            "raw_path": b"/api/autenticazione/login",
            "query_string": b"",
            "headers": [],
            "client": ("192.0.2.50", 1234),
            "server": ("test", 80),
        }
    )

    with pytest.raises(fastapi.HTTPException) as errore:
        await mersenne_backend.api.utente.login(
            mersenne_backend.api.utente.LoginDati(
                nome_utente="admin", password="password-errata-sintetica"
            ),
            richiesta,
        )
    assert errore.value.status_code == 429
    assert errore.value.headers is not None
    assert 1 <= int(errore.value.headers["Retry-After"]) <= 30
    assert verifiche == 0
    righe_dopo = (
        await (mersenne_backend.persistenza.limite_tentativi)
        .FinestraTentativiAccesso.all()
        .count()
    )
    assert righe_dopo == (
        mersenne_backend.sicurezza.limite_tentativi.LIMITE_TENTATIVI_ORIGINE + 1
    )
    del client_amministratore


@pytest.mark.anyio
async def test_validazione_login_non_divulga_password_nei_log(
    client_pubblico: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Gli errori HTTP e i log non contengono la password ricevuta."""
    password_sintetica = "valore-riservato-sintetico-" + "x" * 1025
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={
            "nome_utente": "utente-sintetico",
            "password": password_sintetica,
        },
    )

    assert risposta.status_code == 422
    assert password_sintetica not in risposta.text
    assert password_sintetica not in caplog.text


@pytest.mark.anyio
async def test_coda_satura_rifiuta_prima_di_contare(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La coda satura rifiuta prima di registrare il tentativo."""
    del database

    async def verifica(
        hash_password: str,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        del hash_password, password, prima_elaborazione
        raise mersenne_backend.sicurezza.crittografia.CodaCrittograficaEsaurita(
            "saturazione sintetica"
        )

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica,
    )
    richiesta = starlette.requests.Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/autenticazione/login",
            "raw_path": b"/api/autenticazione/login",
            "query_string": b"",
            "headers": [],
            "client": ("192.0.2.60", 1234),
            "server": ("test", 80),
        }
    )

    with pytest.raises(fastapi.HTTPException) as errore:
        await mersenne_backend.api.utente.login(
            mersenne_backend.api.utente.LoginDati(
                nome_utente="utente-sintetico",
                password="password-sintetica-errata",
            ),
            richiesta,
        )

    assert errore.value.status_code == 503
    assert all(
        finestra.conteggio == 0
        for finestra in await (
            mersenne_backend.persistenza.limite_tentativi
        ).FinestraTentativiAccesso.all()
    )


@pytest.mark.anyio
async def test_annullamento_in_coda_non_registra_tentativo(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un annullamento in coda precede il conteggio del tentativo."""
    del database
    attivi = 0
    blocco = threading.Lock()
    quattro_attivi = threading.Event()
    rilascio = threading.Event()

    def operazione_occupata() -> int:
        nonlocal attivi
        with blocco:
            attivi += 1
            if attivi == 4:
                quattro_attivi.set()
        rilascio.wait(timeout=5)
        with blocco:
            attivi -= 1
        return 1

    async def verifica(
        hash_password: str,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        del hash_password, password
        return (
            await (
                mersenne_backend.sicurezza.crittografia._esegui_operazione_crittografica
            )(operazione_occupata, prima_elaborazione=prima_elaborazione)
            == 1
        )

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica,
    )
    occupazioni = [
        asyncio.create_task(
            mersenne_backend.sicurezza.crittografia._esegui_operazione_crittografica(
                operazione_occupata
            )
        )
        for _ in range(4)
    ]
    assert await asyncio.to_thread(quattro_attivi.wait, 5)
    richiesta = starlette.requests.Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/autenticazione/login",
            "raw_path": b"/api/autenticazione/login",
            "query_string": b"",
            "headers": [],
            "client": ("192.0.2.72", 1234),
            "server": ("test", 80),
        }
    )
    attivita = asyncio.create_task(
        mersenne_backend.api.utente.login(
            mersenne_backend.api.utente.LoginDati(
                nome_utente="utente-in-coda", password="password-sintetica"
            ),
            richiesta,
        )
    )
    for _ in range(1000):
        if (
            mersenne_backend.sicurezza.crittografia._limitatore_crittografico().richieste_in_attesa
            == 1
        ):
            break
        await asyncio.sleep(0.001)
    assert (
        mersenne_backend.sicurezza.crittografia._limitatore_crittografico().richieste_in_attesa
        == 1
    )
    attivita.cancel()
    with pytest.raises(asyncio.CancelledError):
        await attivita
    assert all(
        finestra.conteggio == 0
        for finestra in await (
            mersenne_backend.persistenza.limite_tentativi
        ).FinestraTentativiAccesso.all()
    )
    rilascio.set()
    assert await asyncio.gather(*occupazioni) == [1, 1, 1, 1]


@pytest.mark.anyio
async def test_annullamento_dopo_avvio_conserva_il_conteggio(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un tentativo ammesso resta conteggiato dopo l'annullamento."""
    del database
    iniziata = threading.Event()
    rilascio = threading.Event()

    def operazione_occupata() -> bool:
        iniziata.set()
        rilascio.wait(timeout=5)
        return False

    async def verifica(
        hash_password: str,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        del hash_password, password
        return await (
            mersenne_backend.sicurezza.crittografia._esegui_operazione_crittografica
        )(operazione_occupata, prima_elaborazione=prima_elaborazione)

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica,
    )
    richiesta = starlette.requests.Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/autenticazione/login",
            "raw_path": b"/api/autenticazione/login",
            "query_string": b"",
            "headers": [],
            "client": ("192.0.2.73", 1234),
            "server": ("test", 80),
        }
    )
    attivita = asyncio.create_task(
        mersenne_backend.api.utente.login(
            mersenne_backend.api.utente.LoginDati(
                nome_utente="utente-attivo", password="password-sintetica"
            ),
            richiesta,
        )
    )
    assert await asyncio.to_thread(iniziata.wait, 5)
    attivita.cancel()
    await asyncio.sleep(0)
    rilascio.set()
    with pytest.raises(asyncio.CancelledError):
        await attivita
    finestre = await (
        mersenne_backend.persistenza.limite_tentativi
    ).FinestraTentativiAccesso.all()
    assert len(finestre) == 2
    assert all(finestra.conteggio == 1 for finestra in finestre)


@pytest.mark.anyio
async def test_creazione_utente_satura_restituisce_503(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La creazione non persiste un utente se la coda crittografica è piena."""

    async def crea_hash(password: str) -> str:
        del password
        raise mersenne_backend.sicurezza.crittografia.CodaCrittograficaEsaurita(
            "saturazione sintetica"
        )

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "crea_hash_password_non_bloccante",
        crea_hash,
    )
    risposta = await client_amministratore.post(
        "/api/utenti",
        json={
            "nome_utente": "utente-coda-satura",
            "password": "password-sintetica-lunga",
        },
    )

    assert risposta.status_code == 503
    assert not await mersenne_backend.persistenza.utente.Utente.exists(
        nome_utente="utente-coda-satura"
    )


@pytest.mark.anyio
async def test_gestore_validazione_rifiuta_eccezioni_non_http() -> None:
    """Il gestore HTTP non accetta eccezioni di tipo estraneo."""
    richiesta = starlette.requests.Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/autenticazione/login",
            "raw_path": b"/api/autenticazione/login",
            "query_string": b"",
            "headers": [],
            "client": ("192.0.2.70", 1234),
            "server": ("test", 80),
        }
    )

    with pytest.raises(TypeError, match="errore di validazione"):
        await mersenne_backend.api.eccezioni.richiesta_non_valida(
            richiesta, RuntimeError("errore sintetico")
        )


@pytest.mark.anyio
async def test_gestore_validazione_rimuove_dati_riservati() -> None:
    """Errori personalizzati non riflettono credenziali ricevute."""
    segreto_sintetico = "segreto-di-prova-non-da-riflettere"
    richiesta = starlette.requests.Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/autenticazione/login",
            "raw_path": b"/api/autenticazione/login",
            "query_string": b"",
            "headers": [],
            "client": ("192.0.2.71", 1234),
            "server": ("test", 80),
        }
    )
    errore = fastapi.exceptions.RequestValidationError(
        [
            {
                "type": "value_error",
                "loc": ("body", segreto_sintetico, "password"),
                "input": segreto_sintetico,
                "ctx": {"error": ValueError(segreto_sintetico)},
                "msg": f"Valore rifiutato: {segreto_sintetico}",
            },
            {
                "type": "value_error",
                "loc": ("body", "elementi", 3, "password"),
                "input": segreto_sintetico,
                "ctx": {"error": ValueError(segreto_sintetico)},
                "msg": f"Valore rifiutato: {segreto_sintetico}",
            },
        ],
        body={"password": segreto_sintetico},
    )

    risposta = await mersenne_backend.api.eccezioni.richiesta_non_valida(
        richiesta, errore
    )

    assert risposta.status_code == 422
    assert segreto_sintetico.encode() not in bytes(risposta.body)
    assert b"Valore non valido" in risposta.body
    assert b"campo" in risposta.body


@pytest.mark.anyio
async def test_gestore_validazione_conserva_campi_delle_altre_api() -> None:
    """La redazione password non nasconde la struttura delle altre API."""
    richiesta = starlette.requests.Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/gare/1",
            "raw_path": b"/api/gare/1",
            "query_string": b"",
            "headers": [],
            "client": ("192.0.2.72", 1234),
            "server": ("test", 80),
        }
    )
    errore = fastapi.exceptions.RequestValidationError(
        [
            {
                "type": "missing",
                "loc": ("body", "nome", "descrizione"),
                "input": None,
            }
        ]
    )

    risposta = await mersenne_backend.api.eccezioni.richiesta_non_valida(
        richiesta, errore
    )

    assert b"nome" in risposta.body
    assert b"descrizione" in risposta.body


@pytest.mark.anyio
async def test_validazione_password_con_id_utente_non_numerico_non_divulga_dati(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Anche gli identificatori invalidi instradati restano riservati."""
    password = "password-sintetica-riservata-per-id-invalido"
    risposta = await client_amministratore.put(
        "/api/utenti/non-numerico/password", json={"nuova_password": password}
    )

    assert risposta.status_code == 422
    assert password not in risposta.text


@pytest.mark.anyio
async def test_nome_utente_login_ha_lo_stesso_limite_della_creazione(
    client_pubblico: httpx.AsyncClient,
) -> None:
    """Il login rifiuta nomi oltre la lunghezza persistente massima."""
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={"nome_utente": "n" * 151, "password": "password-sintetica"},
    )

    assert risposta.status_code == 422


@pytest.mark.anyio
async def test_validazione_creazione_utente_non_divulga_password(
    client_amministratore: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    """La validazione di creazione non riporta la password in risposta o log."""
    password_sintetica = "valore-riservato-sintetico-" + "x" * 257
    risposta = await client_amministratore.post(
        "/api/utenti",
        json={
            "nome_utente": "utente-sintetico",
            "password": password_sintetica,
        },
    )

    assert risposta.status_code == 422
    assert password_sintetica not in risposta.text
    assert password_sintetica not in caplog.text


def test_modelli_http_normalizzano_unicode_prima_della_lunghezza() -> None:
    """Le forme canoniche equivalenti passano la stessa validazione."""
    password_composta = "a" * 14 + "é"
    password_decomposta = "a" * 14 + "e\u0301"

    dati_composti = mersenne_backend.api.utente.UtenteCreazione(
        nome_utente="utente-nfc", password=password_composta
    )
    dati_decomposti = mersenne_backend.api.utente.UtenteCreazione(
        nome_utente="utente-nfc", password=password_decomposta
    )

    assert dati_composti.password == dati_decomposti.password
    assert "password" not in repr(dati_composti)
    assert "password" not in repr(
        mersenne_backend.api.utente.LoginDati(
            nome_utente="utente-nfc", password=password_decomposta
        )
    )


@pytest.mark.parametrize(
    "modello",
    [
        mersenne_backend.api.utente.LoginDati,
        mersenne_backend.api.utente.UtenteCreazione,
    ],
)
def test_modelli_http_rifiutano_password_non_testuali(
    modello: type[pydantic.BaseModel],
) -> None:
    """Le password non testuali non sono convertite implicitamente."""
    with pytest.raises(pydantic.ValidationError):
        modello.model_validate(
            {"nome_utente": "utente-sintetico", "password": 7}
        )


@pytest.mark.anyio
async def test_login_riuscito_viene_conteggiato(
    client_amministratore: httpx.AsyncClient, client_pubblico: httpx.AsyncClient
) -> None:
    """Un login riuscito consuma un tentativo ammesso."""
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={
            "nome_utente": "admin",
            "password": (
                mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD
            ).get_secret_value(),
        },
    )
    finestre = await (
        mersenne_backend.persistenza.limite_tentativi
    ).FinestraTentativiAccesso.all()

    assert risposta.status_code == 200
    assert finestre
    assert all(finestra.conteggio == 1 for finestra in finestre)
    del client_amministratore


@pytest.mark.anyio
async def test_errore_durante_verifica_non_restituisce_quota(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un errore dopo l'ammissione non restituisce il conteggio."""
    del database

    async def verifica(
        hash_password: str,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        if prima_elaborazione is not None:
            await prima_elaborazione()
        del hash_password, password
        raise RuntimeError("errore sintetico di verifica")

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica,
    )
    richiesta = starlette.requests.Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/autenticazione/login",
            "raw_path": b"/api/autenticazione/login",
            "query_string": b"",
            "headers": [],
            "client": ("192.0.2.40", 1234),
            "server": ("test", 80),
        }
    )

    with pytest.raises(RuntimeError, match="errore sintetico"):
        await mersenne_backend.api.utente.login(
            mersenne_backend.api.utente.LoginDati(
                nome_utente="utente-errore-sintetico",
                password="password-sintetica-errata",
            ),
            richiesta,
        )

    finestre = await (
        mersenne_backend.persistenza.limite_tentativi
    ).FinestraTentativiAccesso.all()
    assert finestre
    assert all(finestra.conteggio == 1 for finestra in finestre)


@pytest.mark.anyio
async def test_login_restituisce_token_per_utente_valido(
    client_amministratore: httpx.AsyncClient, client_pubblico: httpx.AsyncClient
) -> None:
    """Il login HTTP restituisce un token per credenziali valide."""
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={
            "nome_utente": "admin",
            "password": (
                mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD
            ).get_secret_value(),
        },
    )

    assert risposta.status_code == 200
    assert risposta.json()["access_token"]
    assert risposta.json()["token_type"] == "bearer"
    del client_amministratore


@pytest.mark.anyio
async def test_creazione_utente_rifiuta_nome_duplicato(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La creazione HTTP rifiuta un nome utente già presente."""
    dati = {
        "nome_utente": "inseritore-duplicato",
        "password": "password-sintetica-lunga",
    }
    prima = await client_amministratore.post("/api/utenti", json=dati)
    seconda = await client_amministratore.post("/api/utenti", json=dati)

    assert prima.status_code == 201
    assert seconda.status_code == 409
    assert (
        await mersenne_backend.persistenza.utente.Utente.filter(
            nome_utente="inseritore-duplicato"
        ).count()
        == 1
    )


@pytest.mark.anyio
async def test_login_rifiuta_credenziali_errate(
    client_pubblico: httpx.AsyncClient,
) -> None:
    """Il login rifiuta una password non valida."""
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={"nome_utente": "admin", "password": "password-errata"},
    )
    assert risposta.status_code == 401


@pytest.mark.anyio
async def test_creazione_utente_hasha_la_password(
    database: None, crea_sessione_token: typing.Callable
) -> None:
    """Un utente creato conserva il ruolo e non la password in chiaro."""
    del database
    amministratore = await (
        mersenne_backend.persistenza.utente.sincronizza_account_amministratore(
            "password-amministratore"
        )
    )
    await crea_sessione_token(amministratore)
    sessione = await (
        mersenne_backend.persistenza.utente.SessioneUtente.filter(
            utente_id=amministratore.id
        )
        .select_related("utente")
        .get()
    )
    utente = await mersenne_backend.api.utente.crea_utente(
        mersenne_backend.api.utente.UtenteCreazione(
            nome_utente="inseritore", password="password-inseritore-sintetica"
        ),
        sessione,
    )

    assert utente.nome_utente == "inseritore"
    assert (
        utente.ruolo
        == mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE
    )
    salvato = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="inseritore"
    )
    assert salvato.hash_password != "password-inseritore-sintetica"


def test_creazione_utente_rifiuta_password_fuori_limite() -> None:
    """Le nuove password hanno lunghezza limitata senza troncamento."""
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.api.utente.UtenteCreazione(
            nome_utente="utente-sintetico", password="breve"
        )
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.api.utente.UtenteCreazione(
            nome_utente="utente-sintetico", password="x" * 257
        )
