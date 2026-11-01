# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica l'autenticazione e i token di accesso."""

import pytest

import mersenne_backend.persistenza.utente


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
