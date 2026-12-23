# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Politica e funzioni crittografiche per le password."""

import base64
import hashlib
import hmac
import secrets
import typing
import unicodedata

LUNGHEZZA_MINIMA_PASSWORD = 15
LUNGHEZZA_MASSIMA_PASSWORD = 256
LUNGHEZZA_MASSIMA_PASSWORD_LOGIN = 256
ITERAZIONI_PBKDF2_PASSWORD = 600_000
LUNGHEZZA_SALE_PASSWORD = 16
HASH_PASSWORD_UTENTE_ASSENTE = (
    "pbkdf2_sha256$600000$AAAAAAAAAAAAAAAAAAAAAA==$"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
)


def _normalizza_testo_password(password: str) -> str:
    """Normalizza una password testuale in forma Unicode NFC."""
    return unicodedata.normalize("NFC", password)


@typing.overload
def normalizza_password(valore: str) -> str: ...


@typing.overload
def normalizza_password(valore: object) -> object: ...


def normalizza_password(valore: object) -> object:
    """Normalizza le password in Unicode NFC senza alterare altri input."""
    if not isinstance(valore, str):
        return valore
    return _normalizza_testo_password(valore)


def crea_hash_password(password: str) -> str:
    """Crea un hash PBKDF2 versionato, normalizzato e salato."""
    sale = secrets.token_bytes(LUNGHEZZA_SALE_PASSWORD)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        _normalizza_testo_password(password).encode("utf-8"),
        sale,
        ITERAZIONI_PBKDF2_PASSWORD,
    )
    return "$".join(
        (
            "pbkdf2_sha256",
            str(ITERAZIONI_PBKDF2_PASSWORD),
            base64.b64encode(sale).decode("ascii"),
            base64.b64encode(digest).decode("ascii"),
        )
    )


def verifica_password(hash_password: str, password: str) -> bool:
    """Verifica il formato PBKDF2 esplicito senza confronti ordinari."""
    try:
        algoritmo, iterazioni_testuali, sale_codificato, digest_codificato = (
            hash_password.split("$")
        )
        iterazioni = int(iterazioni_testuali)
        if (
            algoritmo != "pbkdf2_sha256"
            or iterazioni != ITERAZIONI_PBKDF2_PASSWORD
        ):
            return False
        sale = base64.b64decode(sale_codificato, validate=True)
        digest = base64.b64decode(digest_codificato, validate=True)
    except TypeError, ValueError:
        return False
    if len(sale) != LUNGHEZZA_SALE_PASSWORD or len(digest) != 32:
        return False
    digest_calcolato = hashlib.pbkdf2_hmac(
        "sha256",
        _normalizza_testo_password(password).encode("utf-8"),
        sale,
        iterazioni,
    )
    return hmac.compare_digest(digest_calcolato, digest)
