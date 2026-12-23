# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica la configurazione e l'inizializzazione del database."""

import contextlib
import typing

import pytest
import tortoise

import mersenne_backend.persistenza.database
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.utente


def test_configurazione_database_rifiuta_protocollo_non_supportato() -> None:
    """La configurazione rifiuta un protocollo database sconosciuto."""
    with pytest.raises(ValueError, match="protocollo sqlite"):
        mersenne_backend.persistenza.database.configurazione_database(
            "mysql://localhost/database"
        )


class _ConnessioneFinta:
    """Connessione minima per verificare l'uso del lock transazionale."""

    def __init__(self, chiamate: list[str]) -> None:
        self.chiamate = chiamate

    async def execute_query(
        self, query: str, values: list[int]
    ) -> tuple[int, list[dict[str, object]]]:
        self.chiamate.append(f"query:{query}:{values}")
        return 0, []


@pytest.mark.anyio
async def test_inizializzazione_applicazione_protegge_schema_e_amministratore(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Schema e amministratore usano la stessa sezione critica PostgreSQL."""
    chiamate: list[str] = []
    connessione = _ConnessioneFinta(chiamate)

    @contextlib.asynccontextmanager
    async def transazione() -> typing.AsyncGenerator[_ConnessioneFinta]:
        chiamate.append("acquisizione")
        try:
            yield connessione
        finally:
            chiamate.append("rilascio")

    async def inizializza_connessione(url: str) -> None:
        del url
        chiamate.append("connessione")

    async def genera_schema(*, safe: bool) -> None:
        assert safe
        chiamate.append("schema")

    async def sincronizza_amministratore(password_amministratore: str) -> None:
        del password_amministratore
        chiamate.append("amministratore")

    async def sincronizza_giuria(
        numero_utenti: int, password_giuria: str
    ) -> None:
        assert numero_utenti == 0
        del password_giuria
        chiamate.append("giuria")

    async def crea_tecnico() -> None:
        chiamate.append("tecnico")

    async def inizializza_installazione(
        connessione: object | None = None,
    ) -> None:
        assert connessione is not None
        chiamate.append("installazione")

    monkeypatch.setattr(
        mersenne_backend.persistenza.database,
        "inizializza_connessione_database",
        inizializza_connessione,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.database.tortoise.transactions,
        "in_transaction",
        transazione,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.database.tortoise.Tortoise,
        "generate_schemas",
        genera_schema,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.identita,
        "inizializza_installazione",
        inizializza_installazione,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.utente,
        "sincronizza_account_amministratore",
        sincronizza_amministratore,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.utente,
        "sincronizza_account_giuria",
        sincronizza_giuria,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.utente,
        "crea_account_tecnico",
        crea_tecnico,
    )

    await (
        mersenne_backend.persistenza.database.inizializza_database_applicazione
    )(
        "postgres://database",
        password_amministratore="password-amministrativa-sintetica",
        numero_utenti_giuria=0,
        password_giuria="password-giuria-sintetica",
    )

    assert chiamate == [
        "connessione",
        "acquisizione",
        (
            "query:SELECT pg_advisory_xact_lock($1):"
            f"[{mersenne_backend.persistenza.database.CHIAVE_LOCK_BOOTSTRAP}]"
        ),
        "schema",
        "installazione",
        "rilascio",
        "amministratore",
        "giuria",
        "tecnico",
    ]


@pytest.mark.anyio
async def test_inizializzazione_applicazione_chiude_dopo_un_errore(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un errore nella sezione critica rilascia lock e connessioni."""
    chiamate: list[str] = []

    @contextlib.asynccontextmanager
    async def transazione() -> typing.AsyncGenerator[_ConnessioneFinta]:
        chiamate.append("acquisizione")
        try:
            yield _ConnessioneFinta(chiamate)
        finally:
            chiamate.append("rilascio")

    async def genera_schema(*, safe: bool) -> None:
        del safe
        raise RuntimeError("errore di prova")

    async def chiudi_database() -> None:
        chiamate.append("chiusura")

    monkeypatch.setattr(
        mersenne_backend.persistenza.database,
        "inizializza_connessione_database",
        lambda url: _registra_connessione(url, chiamate),
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.database.tortoise.transactions,
        "in_transaction",
        transazione,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.database.tortoise.Tortoise,
        "generate_schemas",
        genera_schema,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.database,
        "chiudi_database",
        chiudi_database,
    )

    with pytest.raises(RuntimeError, match="errore di prova"):
        await (
            mersenne_backend.persistenza.database.inizializza_database_applicazione
        )(
            "postgres://database",
            password_amministratore="password-amministrativa-sintetica",
            numero_utenti_giuria=0,
            password_giuria="password-giuria-sintetica",
        )

    assert chiamate == [
        "connessione",
        "acquisizione",
        (
            "query:SELECT pg_advisory_xact_lock($1):"
            f"[{mersenne_backend.persistenza.database.CHIAVE_LOCK_BOOTSTRAP}]"
        ),
        "rilascio",
        "chiusura",
    ]


async def _registra_connessione(url: str, chiamate: list[str]) -> None:
    """Registra l'inizializzazione della connessione in un test."""
    del url
    chiamate.append("connessione")


@pytest.mark.anyio
async def test_inizializzazione_applicazione_sqlite_non_usa_il_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SQLite conserva il percorso senza advisory lock PostgreSQL."""
    chiamate: list[str] = []

    async def inizializza_connessione(url: str) -> None:
        del url
        chiamate.append("connessione")

    async def genera_schema(*, safe: bool) -> None:
        assert safe
        chiamate.append("schema")

    async def sincronizza_amministratore(password_amministratore: str) -> None:
        del password_amministratore
        chiamate.append("amministratore")

    async def sincronizza_giuria(
        numero_utenti: int, password_giuria: str
    ) -> None:
        assert numero_utenti == 0
        del password_giuria
        chiamate.append("giuria")

    async def crea_tecnico() -> None:
        chiamate.append("tecnico")

    async def inizializza_installazione(
        connessione: object | None = None,
    ) -> None:
        assert connessione is None
        chiamate.append("installazione")

    monkeypatch.setattr(
        mersenne_backend.persistenza.database,
        "inizializza_connessione_database",
        inizializza_connessione,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.database.tortoise.Tortoise,
        "generate_schemas",
        genera_schema,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.identita,
        "inizializza_installazione",
        inizializza_installazione,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.utente,
        "sincronizza_account_amministratore",
        sincronizza_amministratore,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.utente,
        "sincronizza_account_giuria",
        sincronizza_giuria,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.utente,
        "crea_account_tecnico",
        crea_tecnico,
    )

    await (
        mersenne_backend.persistenza.database.inizializza_database_applicazione
    )(
        "sqlite://:memory:",
        password_amministratore="password-amministrativa-sintetica",
        numero_utenti_giuria=0,
        password_giuria="password-giuria-sintetica",
    )

    assert chiamate == [
        "connessione",
        "schema",
        "installazione",
        "amministratore",
        "giuria",
        "tecnico",
    ]


@pytest.mark.anyio
async def test_inizializza_connessione_abilita_fallback_globale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Le connessioni dei worker sono visibili alle richieste applicative."""
    configurazione: dict[str, object] = {}
    fallback: list[bool] = []

    async def inizializza(
        *, config: dict[str, object], _enable_global_fallback: bool
    ) -> None:
        configurazione.update(config)
        fallback.append(_enable_global_fallback)

    monkeypatch.setattr(tortoise.Tortoise, "init", inizializza)
    monkeypatch.setattr(
        mersenne_backend.persistenza.identita,
        "verifica_famiglie_evento",
        lambda: None,
    )

    await (
        mersenne_backend.persistenza.database.inizializza_connessione_database(
            "sqlite://:memory:"
        )
    )

    assert configurazione["connections"] == {"default": "sqlite://:memory:"}
    assert fallback == [True]
