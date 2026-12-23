# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica la politica e il formato delle password."""

import mersenne_backend.sicurezza.password


def test_verifica_password_rifiuta_formati_e_algoritmi_non_validi() -> None:
    """Un hash malformato o con algoritmo diverso non è accettato."""
    hash_password = mersenne_backend.sicurezza.password.crea_hash_password(
        "password"
    )

    assert mersenne_backend.sicurezza.password.verifica_password(
        hash_password, "password"
    )
    assert not mersenne_backend.sicurezza.password.verifica_password(
        hash_password, "altra-password"
    )
    assert not mersenne_backend.sicurezza.password.verifica_password(
        "algoritmo:salt:digest", "password"
    )
    assert not mersenne_backend.sicurezza.password.verifica_password(
        "hash-incompleto", "password"
    )


def test_hash_password_dichiara_algoritmo_costo_e_normalizzazione_unicode() -> (
    None
):
    """Il formato espone il costo e tratta in modo stabile Unicode NFC."""
    password = "password-sintetica-caffè"
    hash_password = mersenne_backend.sicurezza.password.crea_hash_password(
        password
    )
    campi = hash_password.split("$")

    assert campi[:2] == ["pbkdf2_sha256", "600000"]
    assert len(campi) == 4
    assert mersenne_backend.sicurezza.password.verifica_password(
        hash_password, "password-sintetica-caffe\u0300"
    )
    assert not mersenne_backend.sicurezza.password.verifica_password(
        "pbkdf2_sha256$1$eA==$eA==", password
    )
    assert not mersenne_backend.sicurezza.password.verifica_password(
        "pbkdf2_sha256$600000$eA==$eA==", password
    )
