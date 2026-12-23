# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Creazione e verifica dei token di autenticazione firmati."""

import base64
import hashlib
import hmac
import json
import time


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
    except KeyError, TypeError, ValueError, UnicodeError, json.JSONDecodeError:
        return None
