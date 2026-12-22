# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Conversione delle eccezioni applicative nelle risposte API."""

import fastapi
import fastapi.responses

import mersenne_backend.persistenza.identita


async def scrittura_locale_negata(
    richiesta: fastapi.Request, errore: Exception
) -> fastapi.responses.JSONResponse:
    """Espone il rifiuto di autorità senza confonderlo con l'accesso utente."""
    del richiesta
    return fastapi.responses.JSONResponse(
        status_code=409, content={"detail": str(errore)}
    )


def registra_gestori_eccezioni(app: fastapi.FastAPI) -> None:
    """Registra i gestori HTTP comuni dell'applicazione."""
    app.add_exception_handler(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata,
        scrittura_locale_negata,
    )
