# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Configurazione comune dei test del backend."""

import asyncio
import datetime as dt
import os
import pathlib
import socket
import typing
import urllib.parse

import asyncpg
import pytest

import mersenne_backend.config.impostazioni
import mersenne_backend.persistenza.database
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.utente
import mersenne_backend.sicurezza.password


def pytest_sessionstart(session: pytest.Session) -> None:
    """Impedisce di avviare per errore i test nel sandbox di Codex."""
    del session
    repository = pathlib.Path.cwd()
    while repository != repository.parent:
        if (repository / ".git").exists():
            break
        repository = repository.parent
    if os.environ.get("CODEX_CI") == "1" and not os.access(
        repository / ".git", os.W_OK
    ):
        raise pytest.UsageError(
            "I test del database non possono essere eseguiti nel sandbox "
            "di Codex; eseguili fuori dal sandbox con il venv del progetto."
        )


def pytest_addoption(parser: pytest.Parser) -> None:
    """Aggiunge la scelta del database usato dai test."""
    parser.addoption(
        "--database",
        choices=("auto", "postgres", "sqlite"),
        default="auto",
        help=(
            "Database dei test: auto sceglie PostgreSQL se disponibile, "
            "altrimenti SQLite; postgres e sqlite impongono la scelta."
        ),
    )


@pytest.fixture(scope="session")
def hash_password_amministratore() -> str:
    """Calcola una volta l'hash autentico usato dai client amministratore."""
    return mersenne_backend.sicurezza.password.crea_hash_password(
        (
            mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD
        ).get_secret_value()
    )


@pytest.fixture
async def amministratore_preparato(
    database: None, hash_password_amministratore: str
) -> None:
    """Prepara un amministratore nuovo nel database isolato del test."""
    del database
    await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="admin",
        hash_password=hash_password_amministratore,
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
        gestione=mersenne_backend.persistenza.utente.GestioneAccount.CONFIGURAZIONE,
    )


def _url_database_postgres() -> str | None:
    """Restituisce l'URL PostgreSQL temporaneo configurato."""
    impostazioni = mersenne_backend.config.impostazioni.Impostazioni()
    variabili_postgres = (
        impostazioni.POSTGRES_USER,
        impostazioni.POSTGRES_PASSWORD,
        impostazioni.POSTGRES_DB,
    )
    if not all(variabili_postgres):
        return None
    url = impostazioni.url_database
    if url.startswith(("postgres://", "postgresql://")):
        parti = urllib.parse.urlsplit(url)
        nome = parti.path.lstrip("/")
        suffisso = dt.datetime.now(dt.UTC).strftime("%Y%m%d%H%M%S%f")
        url_test = parti._replace(path=f"/{nome}_test_{suffisso}")
        return urllib.parse.urlunsplit(url_test)
    raise ValueError("Il database dei test deve usare SQLite o PostgreSQL")


async def _crea_database_postgres(url: str) -> str:
    """Crea il database temporaneo e restituisce il suo nome."""
    parti = urllib.parse.urlsplit(url)
    nome = parti.path.lstrip("/")
    amministrazione = await asyncpg.connect(
        urllib.parse.urlunsplit(parti._replace(path="/postgres")), timeout=3
    )
    try:
        await amministrazione.execute(f'CREATE DATABASE "{nome}"')
    finally:
        await amministrazione.close()
    return nome


async def _elimina_database_postgres(url: str) -> None:
    """Elimina il database temporaneo dopo il test."""
    parti = urllib.parse.urlsplit(url)
    nome = parti.path.lstrip("/")
    amministrazione = await asyncpg.connect(
        urllib.parse.urlunsplit(parti._replace(path="/postgres"))
    )
    try:
        await amministrazione.execute(f'DROP DATABASE "{nome}"')
    finally:
        await amministrazione.close()


@pytest.fixture
async def database(
    request: pytest.FixtureRequest,
) -> typing.AsyncGenerator[None]:
    """Inizializza il database scelto dall'opzione pytest."""
    scelta = request.config.getoption("database")
    url_postgres = None if scelta == "sqlite" else _url_database_postgres()
    if url_postgres is not None:
        parti_postgres = urllib.parse.urlsplit(url_postgres)
        try:
            socket.getaddrinfo(
                parti_postgres.hostname,
                parti_postgres.port or 5432,
                type=socket.SOCK_STREAM,
            )
        except OSError as errore:
            if scelta == "postgres":
                raise RuntimeError(
                    "PostgreSQL richiesto ma l'host non è raggiungibile"
                ) from errore
            url_postgres = None
    url = "sqlite://:memory:"
    database_postgres = False
    if scelta in ("auto", "postgres") and url_postgres is not None:
        try:
            await asyncio.wait_for(
                _crea_database_postgres(url_postgres), timeout=5
            )
            await asyncio.wait_for(
                mersenne_backend.persistenza.database.inizializza_database(
                    url_postgres
                ),
                timeout=5,
            )
            url = url_postgres
            database_postgres = True
        except (OSError, TimeoutError, asyncpg.PostgresError) as errore:
            await mersenne_backend.persistenza.database.chiudi_database()
            if scelta == "postgres":
                raise RuntimeError(
                    "PostgreSQL richiesto ma non disponibile"
                ) from errore
    elif scelta == "postgres":
        raise RuntimeError(
            "PostgreSQL richiesto ma non configurato nelle impostazioni"
        )
    if not database_postgres:
        await mersenne_backend.persistenza.database.inizializza_database(url)
    try:
        yield
    finally:
        await mersenne_backend.persistenza.database.chiudi_database()
        if database_postgres:
            await _elimina_database_postgres(url)


@pytest.fixture
def crea_evento_sintetico() -> typing.Callable[..., typing.Awaitable[object]]:
    """Crea eventi storici di fixture tramite l'ingresso d'importazione."""

    async def crea(
        modello: type[mersenne_backend.persistenza.identita.Evento],
        *,
        avvenuto_il: dt.datetime,
        gara: mersenne_backend.persistenza.gara.Gara | None = None,
        gara_id: int | None = None,
        **campi: typing.Any,  # noqa: ANN401 - payload ORM dinamico
    ) -> object:
        if (gara is None) == (gara_id is None):
            raise ValueError("Indicare esattamente una gara o gara_id")
        id_gara = gara.id if gara is not None else gara_id
        if id_gara is None:
            raise ValueError("La gara della fixture non è disponibile")
        contatore = (
            await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
                gara_id=id_gara
            )
        )
        if gara is not None:
            campi["gara"] = gara
        else:
            campi["gara_id"] = id_gara
        return await modello.crea_importato(
            contatore.ultima + 1, avvenuto_il=avvenuto_il, **campi
        )

    return crea
