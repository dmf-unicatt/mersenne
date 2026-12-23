# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Configurazione del gestore asincrono del database."""

import tortoise
import tortoise.transactions

import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.utente

CHIAVE_LOCK_BOOTSTRAP = int.from_bytes(b"MERSENNE", byteorder="big")


def _verifica_protocollo(url: str) -> None:
    """Verifica che l'URL usi un database supportato."""
    if not url.startswith(("sqlite://", "postgres://", "postgresql://")):
        raise ValueError(
            "Il database deve usare il protocollo sqlite, postgres o postgresql"
        )


def configurazione_database(url: str) -> dict[str, object]:
    """Restituisce la configurazione Tortoise per il backend."""
    _verifica_protocollo(url)
    return {
        "connections": {"default": url},
        "apps": {
            "modelli": {
                "models": [
                    "mersenne_backend.persistenza.bonus_manuale",
                    "mersenne_backend.persistenza.consegna",
                    "mersenne_backend.persistenza.gara",
                    "mersenne_backend.persistenza.identita",
                    "mersenne_backend.persistenza.jolly",
                    "mersenne_backend.persistenza.limite_tentativi",
                    "mersenne_backend.persistenza.problema",
                    "mersenne_backend.persistenza.sequenza_gara",
                    "mersenne_backend.persistenza.squadra",
                    "mersenne_backend.persistenza.tempo",
                    "mersenne_backend.persistenza.utente",
                ],
                "default_connection": "default",
            }
        },
    }


async def inizializza_database(url: str) -> None:
    """Inizializza il database e crea lo schema mancante."""
    await tortoise.Tortoise.init(config=configurazione_database(url))
    mersenne_backend.persistenza.identita.verifica_famiglie_evento()
    await tortoise.Tortoise.generate_schemas(safe=True)
    await mersenne_backend.persistenza.identita.inizializza_installazione()


async def inizializza_connessione_database(url: str) -> None:
    """Inizializza soltanto le connessioni di un worker applicativo."""
    await tortoise.Tortoise.init(
        config=configurazione_database(url), _enable_global_fallback=True
    )
    mersenne_backend.persistenza.identita.verifica_famiglie_evento()


async def inizializza_database_applicazione(
    url: str,
    password_amministratore: str,
    numero_utenti_giuria: int,
    password_giuria: str,
) -> None:
    """Inizializza lo schema e sincronizza gli account configurati."""
    try:
        await inizializza_connessione_database(url)
        if url.startswith(("postgres://", "postgresql://")):
            async with tortoise.transactions.in_transaction() as connessione:
                await connessione.execute_query(
                    "SELECT pg_advisory_xact_lock($1)", [CHIAVE_LOCK_BOOTSTRAP]
                )
                await tortoise.Tortoise.generate_schemas(safe=True)
                await (
                    mersenne_backend.persistenza.identita.inizializza_installazione
                )(connessione)
        else:
            await tortoise.Tortoise.generate_schemas(safe=True)
            await (
                mersenne_backend.persistenza.identita.inizializza_installazione
            )()
        await (
            mersenne_backend.persistenza.utente.sincronizza_account_amministratore
        )(password_amministratore)
        await (mersenne_backend.persistenza.utente.sincronizza_account_giuria)(
            numero_utenti_giuria, password_giuria
        )
        await mersenne_backend.persistenza.utente.crea_account_tecnico()
    except BaseException:
        await chiudi_database()
        raise


async def chiudi_database() -> None:
    """Chiude le connessioni asincrone del database."""
    await tortoise.Tortoise.close_connections()
