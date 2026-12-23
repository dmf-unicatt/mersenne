# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica la creazione dell'amministratore iniziale."""

import pytest

import mersenne_backend.persistenza.utente


@pytest.mark.anyio
async def test_crea_amministratore_se_mancante(database: None) -> None:
    """Crea admin e non sostituisce la password a ogni avvio."""
    del database
    amministratore = await (
        mersenne_backend.persistenza.utente.crea_amministratore_se_mancante(
            "prima-password"
        )
    )
    hash_iniziale = amministratore.hash_password

    stesso_amministratore = await (
        mersenne_backend.persistenza.utente.crea_amministratore_se_mancante(
            "seconda-password"
        )
    )

    assert stesso_amministratore.id == amministratore.id
    assert stesso_amministratore.hash_password == hash_iniziale
    assert (
        stesso_amministratore.ruolo
        == mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
    )
    assert hash_iniziale != "prima-password"
