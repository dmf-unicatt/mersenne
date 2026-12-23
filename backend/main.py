# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Punto di ingresso dell'applicazione FastAPI per il backend di mersenne."""

import contextlib
import importlib.metadata
import typing

import fastapi

import mersenne_backend.api.bonus_manuale
import mersenne_backend.api.consegna
import mersenne_backend.api.eccezioni
import mersenne_backend.api.gara
import mersenne_backend.api.jolly
import mersenne_backend.api.problema
import mersenne_backend.api.punteggio
import mersenne_backend.api.punto_gara
import mersenne_backend.api.squadra
import mersenne_backend.api.utente
import mersenne_backend.config.impostazioni
import mersenne_backend.persistenza.database

metadata = importlib.metadata.metadata("mersenne-backend")


@contextlib.asynccontextmanager
async def ciclo_di_vita(app: fastapi.FastAPI) -> typing.AsyncGenerator[None]:
    """Gestisce l'apertura e la chiusura del database."""
    del app
    await (
        mersenne_backend.persistenza.database
    ).inizializza_database_applicazione(
        mersenne_backend.config.impostazioni.impostazioni.url_database,
        password_amministratore=(
            mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD
        ).get_secret_value(),
        numero_utenti_giuria=(
            mersenne_backend.config.impostazioni.impostazioni.GIURIA_NUMERO_UTENTI
        ),
        password_giuria=(
            mersenne_backend.config.impostazioni.impostazioni.GIURIA_PASSWORD
        ).get_secret_value(),
    )
    try:
        yield
    finally:
        await mersenne_backend.persistenza.database.chiudi_database()


app = fastapi.FastAPI(
    title=metadata["Name"],
    description=metadata["Summary"],
    version=metadata["Version"],
    lifespan=ciclo_di_vita,
)


mersenne_backend.api.eccezioni.registra_gestori_eccezioni(app)


app.include_router(mersenne_backend.api.utente.router)
app.include_router(mersenne_backend.api.gara.router)
app.include_router(mersenne_backend.api.problema.router)
app.include_router(mersenne_backend.api.squadra.router)
app.include_router(mersenne_backend.api.consegna.router)
app.include_router(mersenne_backend.api.jolly.router)
app.include_router(mersenne_backend.api.bonus_manuale.router)
app.include_router(mersenne_backend.api.punteggio.router)


# API health.


@app.get("/api/health")
async def health() -> dict[str, str]:
    """Restituisce lo stato minimo del backend."""
    return {"stato": "ok"}
