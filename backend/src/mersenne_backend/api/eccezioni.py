# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Conversione delle eccezioni applicative nelle risposte API."""

import fastapi
import fastapi.encoders
import fastapi.exceptions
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


async def richiesta_non_valida(
    richiesta: fastapi.Request, errore: Exception
) -> fastapi.responses.JSONResponse:
    """Restituisce errori di validazione senza includere i valori ricevuti."""
    if not isinstance(errore, fastapi.exceptions.RequestValidationError):
        raise TypeError("Il gestore richiede un errore di validazione HTTP")
    dettagli: list[dict[str, object]] = []
    messaggi = {
        "missing": "Campo obbligatorio",
        "string_too_short": "Valore troppo corto",
        "string_too_long": "Valore troppo lungo",
        "int_parsing": "Intero non valido",
        "float_parsing": "Numero non valido",
        "bool_parsing": "Valore booleano non valido",
    }
    posizioni_struttura = {"body", "query", "path", "header", "cookie"}
    rotta = richiesta.scope.get("route")
    percorsi_con_credenziali = {
        "/api/autenticazione/login",
        "/api/utenti",
        "/api/utenti/me/password",
        "/api/utenti/{id_utente}/password",
    }
    oscura_percorso = (
        isinstance(rotta, fastapi.routing.APIRoute)
        and rotta.path in percorsi_con_credenziali
    )
    if rotta is None:
        segmenti_percorso = richiesta.url.path.strip("/").split("/")
        oscura_percorso = richiesta.url.path in percorsi_con_credenziali or (
            len(segmenti_percorso) == 4
            and segmenti_percorso[:2] == ["api", "utenti"]
            and segmenti_percorso[3] == "password"
        )
    for errore_pydantic in errore.errors():
        posizione: list[str | int] = []
        for indice, parte in enumerate(errore_pydantic["loc"]):
            if isinstance(parte, int):
                posizione.append(parte)
            elif indice == 0 and parte in posizioni_struttura:
                posizione.append(parte)
            elif oscura_percorso:
                posizione.append("campo")
            else:
                posizione.append(str(parte))
        tipo = str(errore_pydantic["type"])
        dettagli.append(
            {
                "type": tipo,
                "loc": posizione,
                "msg": messaggi.get(tipo, "Valore non valido"),
            }
        )
    return fastapi.responses.JSONResponse(
        status_code=422,
        content={"detail": fastapi.encoders.jsonable_encoder(dettagli)},
    )


def registra_gestori_eccezioni(app: fastapi.FastAPI) -> None:
    """Registra i gestori HTTP comuni dell'applicazione."""
    app.add_exception_handler(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata,
        scrittura_locale_negata,
    )
    app.add_exception_handler(
        fastapi.exceptions.RequestValidationError, richiesta_non_valida
    )
