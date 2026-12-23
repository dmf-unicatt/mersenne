# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica creazione, rotazione e validazione dei token."""

import time
import uuid

import pydantic
import pytest

import mersenne_backend.config.impostazioni
import mersenne_backend.sicurezza.password
import mersenne_backend.sicurezza.token


def test_verifica_token_rifiuta_token_non_validi(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La verifica rifiuta firma, scadenza e formato non validi."""
    monkeypatch.setattr(
        mersenne_backend.sicurezza.token.time, "time", lambda: 1_000
    )
    id_sessione = uuid.uuid4()
    token = mersenne_backend.sicurezza.token.crea_token(
        7, id_sessione, "chiave", 1_060
    )

    assert mersenne_backend.sicurezza.token.verifica_token(
        token, "chiave"
    ) == mersenne_backend.sicurezza.token.DatiToken(7, id_sessione, 1_060)
    assert (
        mersenne_backend.sicurezza.token.verifica_token(token, "altra-chiave")
        is None
    )
    assert (
        mersenne_backend.sicurezza.token.verifica_token(
            "token-malformato", "chiave"
        )
        is None
    )
    assert (
        mersenne_backend.sicurezza.token.verifica_token("x" * 1025, "chiave")
        is None
    )

    token_scaduto = mersenne_backend.sicurezza.token.crea_token(
        7, id_sessione, "chiave", 1_000
    )
    assert (
        mersenne_backend.sicurezza.token.verifica_token(token_scaduto, "chiave")
        is None
    )


@pytest.mark.anyio
def test_verifica_password_e_token() -> None:
    """Verifica password corretta, password errata e token firmato."""
    hash_password = mersenne_backend.sicurezza.password.crea_hash_password(
        "password-segreta"
    )

    assert mersenne_backend.sicurezza.password.verifica_password(
        hash_password, "password-segreta"
    )
    assert not mersenne_backend.sicurezza.password.verifica_password(
        hash_password, "password-errata"
    )

    token = mersenne_backend.sicurezza.token.crea_token(
        7, uuid.uuid4(), "chiave-segreta", int(time.time()) + 3600
    )
    assert (
        mersenne_backend.sicurezza.token.verifica_token(token, "chiave-segreta")
        is not None
    )
    assert (
        mersenne_backend.sicurezza.token.verifica_token(token, "chiave-errata")
        is None
    )


def test_rotazione_password_amministratore_non_ruota_token() -> None:
    """La firma dipende dal segreto token, non dalla password amministrativa."""
    segreto_token = "segreto-token-sintetico-00000000000000000000000000000000"
    impostazioni_iniziali = (
        mersenne_backend.config.impostazioni.Impostazioni.model_construct(
            ADMIN_PASSWORD=pydantic.SecretStr(
                "password-amministratore-iniziale"
            ),
            MERSENNE_ENVIRONMENT="test",
            TOKEN_SECRET=pydantic.SecretStr(segreto_token),
        )
    )
    impostazioni_password_ruotata = (
        mersenne_backend.config.impostazioni.Impostazioni.model_construct(
            ADMIN_PASSWORD=pydantic.SecretStr(
                "password-amministratore-ruotata"
            ),
            MERSENNE_ENVIRONMENT="test",
            TOKEN_SECRET=pydantic.SecretStr(segreto_token),
        )
    )
    impostazioni_segreto_ruotato = (
        mersenne_backend.config.impostazioni.Impostazioni.model_construct(
            ADMIN_PASSWORD=pydantic.SecretStr(
                "password-amministratore-iniziale"
            ),
            MERSENNE_ENVIRONMENT="test",
            TOKEN_SECRET=pydantic.SecretStr(
                "segreto-token-ruotato-000000000000000000000000000000000"
            ),
        )
    )
    token = mersenne_backend.sicurezza.token.crea_token(
        7,
        uuid.uuid4(),
        impostazioni_iniziali.TOKEN_SECRET.get_secret_value(),
        int(time.time()) + 3600,
    )

    assert (
        impostazioni_iniziali.ADMIN_PASSWORD.get_secret_value()
        != impostazioni_password_ruotata.ADMIN_PASSWORD.get_secret_value()
    )
    assert (
        mersenne_backend.sicurezza.token.verifica_token(
            token, impostazioni_password_ruotata.TOKEN_SECRET.get_secret_value()
        )
        is not None
    )
    assert (
        mersenne_backend.sicurezza.token.verifica_token(
            token, impostazioni_segreto_ruotato.TOKEN_SECRET.get_secret_value()
        )
        is None
    )
