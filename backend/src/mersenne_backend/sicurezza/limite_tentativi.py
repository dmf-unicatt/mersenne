# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Politica e coordinate pseudonime del limite di autenticazione."""

import dataclasses
import hashlib
import hmac

FINESTRA_TENTATIVI_SECONDI = 30
LIMITE_TENTATIVI_UTENTE = 5
LIMITE_TENTATIVI_ORIGINE = 60
ORIGINE_NON_DISPONIBILE = "origine-non-disponibile"


def intervallo_finestra(istante: int) -> tuple[int, int]:
    """Restituisce gli estremi della finestra fissa dell'istante."""
    inizio = (
        istante // FINESTRA_TENTATIVI_SECONDI
    ) * FINESTRA_TENTATIVI_SECONDI
    return inizio, inizio + FINESTRA_TENTATIVI_SECONDI


@dataclasses.dataclass(frozen=True)
class EsitoTentativoAccesso:
    """Esito dell'ammissione atomica a una verifica crittografica."""

    attesa_secondi: int | None
    utente_limitato: bool = False
    origine_limitata: bool = False


def chiave_finestra(
    segreto: str, tipo: str, valore: str, inizio_finestra: int
) -> str:
    """Pseudonimizza una coordinata con una chiave dedicata alla finalità."""
    chiave_derivata = hmac.new(
        b"mersenne-derivazione-chiavi-v1", segreto.encode(), hashlib.sha256
    ).digest()
    chiave_pseudonimizzazione = hmac.new(
        chiave_derivata, b"limitazione-tentativi-accesso-v1\x01", hashlib.sha256
    ).digest()
    materiale = f"{tipo}\0{valore}\0{inizio_finestra}".encode()
    return hmac.new(
        chiave_pseudonimizzazione, materiale, hashlib.sha256
    ).hexdigest()
