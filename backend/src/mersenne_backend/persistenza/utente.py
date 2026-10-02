# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente degli utenti del backend."""

import base64
import enum
import hashlib
import hmac
import json
import secrets
import time

import tortoise.fields
import tortoise.models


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
        RuoloUtente,
        default=RuoloUtente.INSERITORE,
    )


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
        defaults={
            "hash_password": crea_hash_password(password),
            "ruolo": RuoloUtente.AMMINISTRATORE,
        },
    )
    return amministratore


def verifica_password(hash_password: str, password: str) -> bool:
    """Verifica una password senza esporre differenze di tempo."""
    try:
        algoritmo, salt_codificato, digest_codificato = hash_password.split(":")
        if algoritmo != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_codificato)
        digest = base64.b64decode(digest_codificato)
    except (TypeError, ValueError):
        return False
    digest_calcolato = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        600_000,
    )
    return hmac.compare_digest(digest_calcolato, digest)


def crea_token(nome_utente: str, chiave: str, durata_secondi: int) -> str:
    """Crea un token firmato con scadenza."""
    dati = {
        "nome_utente": nome_utente,
        "scade_il": int(time.time()) + durata_secondi,
    }
    contenuto = base64.urlsafe_b64encode(
        json.dumps(dati, separators=(",", ":")).encode("utf-8")
    ).rstrip(b"=")
    firma = hmac.new(chiave.encode("utf-8"), contenuto, hashlib.sha256).digest()
    firma_codificata = base64.urlsafe_b64encode(firma).rstrip(b"=")
    return f"{contenuto.decode('ascii')}.{firma_codificata.decode('ascii')}"


def verifica_token(token: str, chiave: str) -> str | None:
    """Verifica il token e restituisce il nome utente, se valido."""
    try:
        contenuto_codificato, firma_codificata = token.split(".")
        contenuto = contenuto_codificato.encode("ascii")
        firma = base64.urlsafe_b64decode(firma_codificata + "==")
        firma_attesa = hmac.new(
            chiave.encode("utf-8"), contenuto, hashlib.sha256
        ).digest()
        if not hmac.compare_digest(firma, firma_attesa):
            return None
        dati = json.loads(base64.urlsafe_b64decode(contenuto + b"=="))
        if int(dati["scade_il"]) <= int(time.time()):
            return None
        return str(dati["nome_utente"])
    except (
        KeyError,
        TypeError,
        ValueError,
        UnicodeError,
        json.JSONDecodeError,
    ):
        return None
