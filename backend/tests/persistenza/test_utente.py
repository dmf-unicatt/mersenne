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
