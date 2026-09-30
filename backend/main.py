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
import pydantic

import mersenne_backend.config
import mersenne_backend.persistenza.database
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.utente

metadata = importlib.metadata.metadata("mersenne-backend")
impostazioni = mersenne_backend.config.Impostazioni()


@contextlib.asynccontextmanager
async def ciclo_di_vita(
    app: fastapi.FastAPI,
) -> typing.AsyncIterator[None]:
    """Gestisce l'apertura e la chiusura del database."""
    del app
    await mersenne_backend.persistenza.database.inizializza_database(
        impostazioni.url_database
    )
    await mersenne_backend.persistenza.utente.crea_amministratore_se_mancante(
        impostazioni.ADMIN_PASSWORD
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


class GaraCreazione(pydantic.BaseModel):
    """Dati necessari per creare una gara."""

    nome: str = pydantic.Field(min_length=1, max_length=200)


class GaraRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica minima di una gara."""

    id: int
    nome: str
    durata_secondi: int
    secondi_crescita: int

    model_config = pydantic.ConfigDict(from_attributes=True)


@app.get("/api/gare", response_model=list[GaraRisposta])
async def elenca_gare() -> list[GaraRisposta]:
    """Elenca le gare ordinate dalla più recente."""
    gare = await mersenne_backend.persistenza.gara.Gara.all().order_by("-id")
    return [GaraRisposta.model_validate(gara) for gara in gare]


@app.post("/api/gare", response_model=GaraRisposta, status_code=201)
async def crea_gara(dati: GaraCreazione) -> GaraRisposta:
    """Crea una gara con i parametri predefiniti."""
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome=dati.nome)
    return GaraRisposta.model_validate(gara)


@app.get("/api/health")
async def health() -> dict[str, str]:
    """Restituisce lo stato minimo del backend."""
    return {"stato": "ok"}
