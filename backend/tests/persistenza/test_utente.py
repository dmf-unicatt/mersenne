# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica la creazione dell'amministratore iniziale."""

import typing

import pytest
import tortoise

import mersenne_backend.persistenza.database
import mersenne_backend.persistenza.utente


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
async def test_crea_amministratore_se_mancante(database: None) -> None:
    """Crea admin e non sostituisce la password a ogni avvio."""
    del database
    crea_amministratore = (
        mersenne_backend.persistenza.utente.crea_amministratore_se_mancante
    )
    amministratore = await crea_amministratore("prima-password")
    hash_iniziale = amministratore.hash_password

    stesso_amministratore = await crea_amministratore("seconda-password")

    assert stesso_amministratore.id == amministratore.id
    assert stesso_amministratore.hash_password == hash_iniziale
    assert (
        stesso_amministratore.ruolo
        == mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
    )
    assert hash_iniziale != "prima-password"


def test_verifica_password_rifiuta_formati_e_algoritmi_non_validi() -> None:
    """Un hash malformato o con algoritmo diverso non è accettato."""
    hash_password = mersenne_backend.persistenza.utente.crea_hash_password(
        "password"
    )

    assert mersenne_backend.persistenza.utente.verifica_password(
        hash_password, "password"
    )
    assert not mersenne_backend.persistenza.utente.verifica_password(
        hash_password, "altra-password"
    )
    assert not mersenne_backend.persistenza.utente.verifica_password(
        "algoritmo:salt:digest", "password"
    )
    assert not mersenne_backend.persistenza.utente.verifica_password(
        "hash-incompleto", "password"
    )


def test_verifica_token_rifiuta_token_non_validi(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La verifica rifiuta firma, scadenza e formato non validi."""
    monkeypatch.setattr(
        mersenne_backend.persistenza.utente.time,
        "time",
        lambda: 1_000,
    )
    token = mersenne_backend.persistenza.utente.crea_token(
        "admin", "chiave", 60
    )

    assert (
        mersenne_backend.persistenza.utente.verifica_token(token, "chiave")
        == "admin"
    )
    assert (
        mersenne_backend.persistenza.utente.verifica_token(
            token, "altra-chiave"
        )
        is None
    )
    assert (
        mersenne_backend.persistenza.utente.verifica_token(
            "token-malformato", "chiave"
        )
        is None
    )

    token_scaduto = mersenne_backend.persistenza.utente.crea_token(
        "admin", "chiave", 0
    )
    assert (
        mersenne_backend.persistenza.utente.verifica_token(
            token_scaduto, "chiave"
        )
        is None
    )
