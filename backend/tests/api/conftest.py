# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Fixture condivisa dai test API."""

import collections.abc
import importlib.util
import pathlib
import typing

import httpx
import pytest

import mersenne_backend.config.impostazioni
import mersenne_backend.persistenza.utente

percorso_main = pathlib.Path(__file__).parents[2] / "main.py"
spec = importlib.util.spec_from_file_location("main", percorso_main)
if spec is None or spec.loader is None:
    raise ImportError("Impossibile caricare il modulo principale")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)


@pytest.fixture
async def client_amministratore(
    database: None,
) -> typing.AsyncGenerator[httpx.AsyncClient]:
    """Restituisce un client HTTP autenticato come amministratore."""
    del database
    await mersenne_backend.persistenza.utente.crea_amministratore_se_mancante(
        mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD
    )
    transport = httpx.ASGITransport(app=main.app)
    token = mersenne_backend.persistenza.utente.crea_token(
        "admin",
        mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD,
        3600,
    )
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    ) as c:
        yield c


@pytest.fixture
async def client_pubblico(
    database: None,
) -> typing.AsyncGenerator[httpx.AsyncClient]:
    """Restituisce un client HTTP senza autenticazione."""
    del database
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.app),
        base_url="http://test",
    ) as c:
        yield c


@pytest.fixture
async def crea_inseritore(
    database: None,
) -> collections.abc.Callable[
    [str],
    collections.abc.Awaitable[mersenne_backend.persistenza.utente.Utente],
]:
    """Crea utenti persistenti con ruolo inseritore, senza assegnazioni."""
    del database

    async def crea(
        nome_utente: str,
    ) -> mersenne_backend.persistenza.utente.Utente:
        return await mersenne_backend.persistenza.utente.Utente.create(
            nome_utente=nome_utente,
            hash_password=mersenne_backend.persistenza.utente.crea_hash_password(
                "password-inseritore"
            ),
            ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
        )

    return crea


@pytest.fixture
async def crea_client_inseritore(
    database: None,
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
        token = mersenne_backend.persistenza.utente.crea_token(
            inseritore.nome_utente,
            mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD,
            3600,
        )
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
