# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente e operazioni di bootstrap degli utenti."""

import enum

import tortoise.fields
import tortoise.models

import mersenne_backend.sicurezza.crittografia


class RuoloUtente(enum.StrEnum):
    """Ruoli disponibili per un utente autenticato."""

    INSERITORE = "inseritore"
    AMMINISTRATORE = "amministratore"


class Utente(tortoise.models.Model):
    """Utente autenticabile dell'applicazione."""

    id = tortoise.fields.IntField(primary_key=True)
    nome_utente = tortoise.fields.CharField(max_length=150, unique=True)
    hash_password = tortoise.fields.CharField(max_length=256)
    ruolo = tortoise.fields.CharEnumField(
        RuoloUtente, default=RuoloUtente.INSERITORE
    )


async def crea_amministratore_se_mancante(password: str) -> Utente:
    """Crea l'amministratore iniziale se non esiste ancora."""
    amministratore, _ = await Utente.get_or_create(
        nome_utente="admin",
        defaults={
            "hash_password": await (
                mersenne_backend.sicurezza.crittografia
            ).crea_hash_password_non_bloccante(password),
            "ruolo": RuoloUtente.AMMINISTRATORE,
        },
    )
    return amministratore
