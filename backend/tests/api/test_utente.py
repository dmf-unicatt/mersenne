# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica gli endpoint e le dipendenze HTTP degli utenti."""

import typing

import fastapi
import httpx
import pytest

import mersenne_backend.api.utente
import mersenne_backend.config.impostazioni
import mersenne_backend.persistenza.utente


@pytest.mark.anyio
async def test_token_valido_di_utente_inesistente_restituisce_401(
    client_pubblico: httpx.AsyncClient,
) -> None:
    """Un token firmato per un utente assente non autentica la richiesta."""
    token = mersenne_backend.persistenza.utente.crea_token(
        "utente-inesistente",
        mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD,
        3600,
    )
    risposta = await client_pubblico.post(
        "/api/utenti",
        headers={"Authorization": f"Bearer {token}"},
        json={"nome_utente": "mai-creato", "password": "password"},
    )

    assert risposta.status_code == 401
    assert risposta.json()["detail"] == "Utente non trovato"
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
        json={"nome_utente": "utente-non-creato", "password": "password"},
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
    client_pubblico: httpx.AsyncClient,
) -> None:
    """Il login HTTP rifiuta una password errata per un utente esistente."""
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={"nome_utente": "admin", "password": "password-errata"},
    )

    assert risposta.status_code == 401
    assert risposta.json()["detail"] == "Credenziali non valide"
    assert risposta.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.anyio
async def test_login_restituisce_token_per_utente_valido(
    client_amministratore: httpx.AsyncClient,
    client_pubblico: httpx.AsyncClient,
) -> None:
    """Il login HTTP restituisce un token per credenziali valide."""
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={
            "nome_utente": "admin",
            "password": (
                mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD
            ),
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
    dati = {"nome_utente": "inseritore-duplicato", "password": "password"}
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
async def test_login_rifiuta_credenziali_errate(database: None) -> None:
    """Il login rifiuta una password non valida."""
    del database
    await mersenne_backend.persistenza.utente.crea_amministratore_se_mancante(
        "password-segreta"
    )

    with pytest.raises(fastapi.HTTPException) as errore:
        await mersenne_backend.api.utente.login(
            mersenne_backend.api.utente.LoginDati(
                nome_utente="admin",
                password="password-errata",
            )
        )

    assert errore.value.status_code == 401


@pytest.mark.anyio
async def test_creazione_utente_hasha_la_password(database: None) -> None:
    """Un utente creato conserva il ruolo e non la password in chiaro."""
    del database
    amministratore = await (
        mersenne_backend.persistenza.utente.crea_amministratore_se_mancante(
            "password-amministratore"
        )
    )
    utente = await mersenne_backend.api.utente.crea_utente(
        mersenne_backend.api.utente.UtenteCreazione(
            nome_utente="inseritore",
            password="password-inseritore",
        ),
        amministratore,
    )

    assert utente.nome_utente == "inseritore"
    assert (
        utente.ruolo
        == mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE
    )
    salvato = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="inseritore"
    )
    assert salvato.hash_password != "password-inseritore"
