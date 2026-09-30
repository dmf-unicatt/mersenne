# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica l'autenticazione e i token di accesso."""

import importlib.util
import pathlib
import typing

import fastapi
import pytest
import tortoise

import mersenne_backend.persistenza.database
import mersenne_backend.persistenza.utente

percorso_main = pathlib.Path(__file__).parents[2] / "main.py"
spec = importlib.util.spec_from_file_location("main", percorso_main)
if spec is None or spec.loader is None:
    raise ImportError("Impossibile caricare il modulo principale")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)


@pytest.fixture
async def database() -> typing.AsyncGenerator[None]:
    """Prepara un database SQLite isolato per il test."""
    await tortoise.Tortoise.init(
        config=mersenne_backend.persistenza.database.configurazione_database(
            "sqlite://:memory:"
        )
    )
    await tortoise.Tortoise.generate_schemas(safe=True)
    try:
        yield
    finally:
        await tortoise.Tortoise.close_connections()


@pytest.mark.anyio
async def test_verifica_password_e_token(database: None) -> None:
    """Verifica password corretta, password errata e token firmato."""
    del database
    hash_password = mersenne_backend.persistenza.utente.crea_hash_password(
        "password-segreta"
    )

    assert mersenne_backend.persistenza.utente.verifica_password(
        hash_password, "password-segreta"
    )
    assert not mersenne_backend.persistenza.utente.verifica_password(
        hash_password, "password-errata"
    )

    token = mersenne_backend.persistenza.utente.crea_token(
        "admin", "chiave-segreta", 3600
    )
    assert (
        mersenne_backend.persistenza.utente.verifica_token(
            token, "chiave-segreta"
        )
        == "admin"
    )
    assert (
        mersenne_backend.persistenza.utente.verifica_token(
            token, "chiave-errata"
        )
        is None
    )


@pytest.mark.anyio
async def test_login_rifiuta_credenziali_errate(database: None) -> None:
    """Il login rifiuta una password non valida."""
    del database
    await mersenne_backend.persistenza.utente.crea_amministratore_se_mancante(
        "password-segreta"
    )

    with pytest.raises(fastapi.HTTPException) as errore:
        await main.login(
            main.LoginDati(
                nome_utente="admin",
                password="password-errata",
            )
        )

    assert errore.value.status_code == 401


@pytest.mark.anyio
async def test_creazione_utente_hasha_la_password(database: None) -> None:
    """Un utente creato conserva il ruolo e non la password in chiaro."""
    del database
    crea_amministratore = (
        mersenne_backend.persistenza.utente.crea_amministratore_se_mancante
    )
    amministratore = await crea_amministratore("password-amministratore")
    utente = await main.crea_utente(
        main.UtenteCreazione(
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
