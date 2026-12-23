# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Fixture condivisa dai test API."""

import importlib.util
import pathlib
import time
import typing

import httpx
import pytest

if typing.TYPE_CHECKING:
    import collections.abc

import mersenne_backend.config.impostazioni
import mersenne_backend.persistenza.utente
import mersenne_backend.sicurezza.token

percorso_main = pathlib.Path(__file__).parents[3] / "main.py"
spec = importlib.util.spec_from_file_location("main", percorso_main)
if spec is None or spec.loader is None:
    raise ImportError("Impossibile caricare il modulo principale")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)


@pytest.fixture
async def client_amministratore(
    amministratore_preparato: None,
    crea_sessione_token: collections.abc.Callable[
        [mersenne_backend.persistenza.utente.Utente],
        collections.abc.Awaitable[str],
    ],
) -> typing.AsyncGenerator[httpx.AsyncClient]:
    """Restituisce un client HTTP autenticato come amministratore."""
    del amministratore_preparato
    utente = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    token = await crea_sessione_token(utente)
    transport = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    ) as c:
        yield c


@pytest.fixture
def crea_sessione_token(
    database: None,
) -> collections.abc.Callable[
    [mersenne_backend.persistenza.utente.Utente], collections.abc.Awaitable[str]
]:
    """Crea una sessione e un token sintetico per un account persistito."""
    del database

    async def crea(utente: mersenne_backend.persistenza.utente.Utente) -> str:
        if not utente.autenticabile:
            raise ValueError("La sessione di prova richiede un account umano")
        istante = int(time.time())
        sessione = (
            await mersenne_backend.persistenza.utente.SessioneUtente.create(
                utente=utente, creata_il=istante, scade_il=istante + 3600
            )
        )
        return mersenne_backend.sicurezza.token.crea_token(
            utente.id,
            sessione.id,
            mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET.get_secret_value(),
            sessione.scade_il,
        )

    return crea


@pytest.fixture
async def client_pubblico(
    database: None,
) -> typing.AsyncGenerator[httpx.AsyncClient]:
    """Restituisce un client HTTP senza autenticazione."""
    del database
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.app), base_url="http://test"
    ) as c:
        yield c


@pytest.fixture
async def crea_inseritore(
    database: None, hash_password_amministratore: str
) -> collections.abc.Callable[
    [str], collections.abc.Awaitable[mersenne_backend.persistenza.utente.Utente]
]:
    """Crea utenti persistenti con ruolo inseritore, senza assegnazioni."""
    del database

    async def crea(
        nome_utente: str,
    ) -> mersenne_backend.persistenza.utente.Utente:
        return await mersenne_backend.persistenza.utente.Utente.create(
            nome_utente=nome_utente,
            hash_password=hash_password_amministratore,
            ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
        )

    return crea


@pytest.fixture
async def crea_client_inseritore(
    database: None,
    crea_sessione_token: collections.abc.Callable[
        [mersenne_backend.persistenza.utente.Utente],
        collections.abc.Awaitable[str],
    ],
) -> typing.AsyncGenerator[
    collections.abc.Callable[
        [mersenne_backend.persistenza.utente.Utente],
        collections.abc.Awaitable[httpx.AsyncClient],
    ]
]:
    """Crea client autenticati per inseritori già persistiti."""
    del database
    clients: list[httpx.AsyncClient] = []

    async def crea(
        inseritore: mersenne_backend.persistenza.utente.Utente,
    ) -> httpx.AsyncClient:
        if (
            inseritore.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE
        ):
            raise ValueError("L'utente deve essere un inseritore")
        token = await crea_sessione_token(inseritore)
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app),
            base_url="http://test",
            headers={"Authorization": f"Bearer {token}"},
        )
        clients.append(client)
        return client

    try:
        yield crea
    finally:
        for client in clients:
            await client.aclose()
