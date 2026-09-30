# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente degli utenti del backend."""

import base64
import hashlib
import secrets

import tortoise.fields
import tortoise.models


class Utente(tortoise.models.Model):
    """Utente autenticabile dell'applicazione."""

    id = tortoise.fields.IntField(primary_key=True)
    nome_utente = tortoise.fields.CharField(max_length=150, unique=True)
    hash_password = tortoise.fields.CharField(max_length=256)


def crea_hash_password(password: str) -> str:
    """Crea un hash non reversibile della password con un salt casuale."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        600_000,
    )
    return ":".join(
        (
            "pbkdf2_sha256",
            base64.b64encode(salt).decode("ascii"),
            base64.b64encode(digest).decode("ascii"),
        )
    )


async def crea_amministratore_se_mancante(password: str) -> Utente:
    """Crea l'amministratore iniziale se non esiste ancora."""
    amministratore, _ = await Utente.get_or_create(
        nome_utente="admin",
        defaults={"hash_password": crea_hash_password(password)},
    )
    return amministratore
