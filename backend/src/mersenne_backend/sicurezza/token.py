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
import typing
import uuid


class DatiToken(typing.NamedTuple):
    """Dati firmati necessari a individuare una sessione persistente."""

    id_utente: int
    id_sessione: uuid.UUID
    scade_il: int


def crea_token(
    id_utente: int, id_sessione: uuid.UUID, chiave: str, scade_il: int
) -> str:
    """Crea un token firmato con scadenza."""
    dati = {
        "utente_id": id_utente,
        "sessione_id": str(id_sessione),
        "scade_il": scade_il,
    }
    contenuto = base64.urlsafe_b64encode(
        json.dumps(dati, separators=(",", ":")).encode("utf-8")
    ).rstrip(b"=")
    firma = hmac.new(chiave.encode("utf-8"), contenuto, hashlib.sha256).digest()
    firma_codificata = base64.urlsafe_b64encode(firma).rstrip(b"=")
    return f"{contenuto.decode('ascii')}.{firma_codificata.decode('ascii')}"


def verifica_token(token: str, chiave: str) -> DatiToken | None:
    """Verifica firma, durata e struttura del token."""
    try:
        if len(token) > 1024:
            return None
        contenuto_codificato, firma_codificata = token.split(".")
        contenuto = contenuto_codificato.encode("ascii")
        firma = base64.urlsafe_b64decode(firma_codificata + "==")
        firma_attesa = hmac.new(
            chiave.encode("utf-8"), contenuto, hashlib.sha256
        ).digest()
        if not hmac.compare_digest(firma, firma_attesa):
            return None
        dati = json.loads(
            base64.urlsafe_b64decode(contenuto + b"=" * (-len(contenuto) % 4))
        )
        scade_il = int(dati["scade_il"])
        id_utente = int(dati["utente_id"])
        id_sessione = uuid.UUID(str(dati["sessione_id"]))
        if scade_il <= int(time.time()) or id_utente < 1:
            return None
        return DatiToken(id_utente, id_sessione, scade_il)
    except KeyError, TypeError, ValueError, UnicodeError, json.JSONDecodeError:
        return None
