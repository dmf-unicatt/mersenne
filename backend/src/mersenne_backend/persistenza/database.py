# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Configurazione del gestore asincrono del database."""

import tortoise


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
                    "mersenne_backend.persistenza.jolly",
                    "mersenne_backend.persistenza.problema",
                    "mersenne_backend.persistenza.revisione_bonus_manuale",
                    "mersenne_backend.persistenza.revisione_consegna",
                    "mersenne_backend.persistenza.revisione_gara",
                    "mersenne_backend.persistenza.revisione_jolly",
                    "mersenne_backend.persistenza.revisione_problema",
                    "mersenne_backend.persistenza.revisione_squadra",
                    "mersenne_backend.persistenza.sequenza_gara",
                    "mersenne_backend.persistenza.squadra",
                    "mersenne_backend.persistenza.stato_gara",
                    "mersenne_backend.persistenza.utente",
                ],
                "default_connection": "default",
            }
        },
    }


async def inizializza_database(url: str) -> None:
    """Inizializza il database e crea lo schema mancante."""
    await tortoise.Tortoise.init(config=configurazione_database(url))
    await tortoise.Tortoise.generate_schemas(safe=True)


async def chiudi_database() -> None:
    """Chiude le connessioni asincrone del database."""
    await tortoise.Tortoise.close_connections()
