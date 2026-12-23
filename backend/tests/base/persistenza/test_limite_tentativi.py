# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica i contatori persistenti dei tentativi di autenticazione."""

import asyncio

import pytest

import mersenne_backend.config.impostazioni
import mersenne_backend.persistenza.limite_tentativi
import mersenne_backend.sicurezza.limite_tentativi


def test_segnaposto_sql_per_postgresql_e_sqlite() -> None:
    """Il limitatore usa il segnaposto previsto da ciascun dialetto."""
    assert (
        mersenne_backend.persistenza.limite_tentativi._segnaposto("postgres", 2)
        == "$2"
    )
    assert (
        mersenne_backend.persistenza.limite_tentativi._segnaposto("sqlite", 2)
        == "?"
    )


@pytest.mark.anyio
async def test_conta_tentativi_per_account_e_origine_senza_incrementi_parziali(
    database: None,
) -> None:
    """Il rifiuto account annulla l'incremento origine atomicamente."""
    del database
    segreto = (
        mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET
    ).get_secret_value()
    for _ in range(
        mersenne_backend.sicurezza.limite_tentativi.LIMITE_TENTATIVI_UTENTE
    ):
        risultato = await (
            mersenne_backend.persistenza.limite_tentativi
        ).registra_tentativo_accesso(
            "utente-contatore", "192.0.2.41", segreto, adesso=1_000
        )
        assert risultato.attesa_secondi is None

    rifiutato = await (
        mersenne_backend.persistenza.limite_tentativi
    ).registra_tentativo_accesso(
        "utente-contatore", "192.0.2.41", segreto, adesso=1_000
    )
    chiave_utente = mersenne_backend.sicurezza.limite_tentativi.chiave_finestra(
        segreto, "utente", "utente-contatore", 990
    )
    chiave_origine = (
        mersenne_backend.sicurezza.limite_tentativi.chiave_finestra(
            segreto, "origine", "192.0.2.41", 990
        )
    )

    assert rifiutato.utente_limitato
    assert rifiutato.attesa_secondi == 20
    assert (
        await (
            mersenne_backend.persistenza.limite_tentativi
        ).FinestraTentativiAccesso.get(chiave=chiave_utente)
    ).conteggio == 5
    assert (
        await (
            mersenne_backend.persistenza.limite_tentativi
        ).FinestraTentativiAccesso.get(chiave=chiave_origine)
    ).conteggio == 5


@pytest.mark.anyio
async def test_origine_satura_non_crea_righe_per_nomi_utente_arbitrari(
    database: None,
) -> None:
    """Il rifiuto origine precede l'inserimento del contatore dell'account."""
    del database
    segreto = (
        mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET
    ).get_secret_value()
    for indice in range(
        mersenne_backend.sicurezza.limite_tentativi.LIMITE_TENTATIVI_ORIGINE
    ):
        risultato = await (
            mersenne_backend.persistenza.limite_tentativi
        ).registra_tentativo_accesso(
            f"utente-origine-{indice}", "192.0.2.42", segreto, adesso=1_000
        )
        assert risultato.attesa_secondi is None

    rifiutato = await (
        mersenne_backend.persistenza.limite_tentativi
    ).registra_tentativo_accesso(
        "utente-non-registrato", "192.0.2.42", segreto, adesso=1_000
    )
    chiave_utente = mersenne_backend.sicurezza.limite_tentativi.chiave_finestra(
        segreto, "utente", "utente-non-registrato", 990
    )

    assert rifiutato.origine_limitata
    assert rifiutato.attesa_secondi == 20
    assert not await (
        mersenne_backend.persistenza.limite_tentativi
    ).FinestraTentativiAccesso.exists(chiave=chiave_utente)


@pytest.mark.anyio
async def test_concorrenza_non_supera_la_soglia_account(database: None) -> None:
    """Connessioni concorrenti non ammettono più verifiche della soglia."""
    del database
    segreto = (
        mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET
    ).get_secret_value()
    risultati = await asyncio.gather(
        *(
            mersenne_backend.persistenza.limite_tentativi.registra_tentativo_accesso(
                "utente-concorrente", "192.0.2.43", segreto, adesso=1_000
            )
            for _ in range(10)
        )
    )

    assert sum(risultato.attesa_secondi is None for risultato in risultati) == 5
    assert sum(risultato.utente_limitato for risultato in risultati) == 5
    finestra_utente = (
        mersenne_backend.sicurezza.limite_tentativi.chiave_finestra(
            segreto, "utente", "utente-concorrente", 990
        )
    )
    assert (
        await (
            mersenne_backend.persistenza.limite_tentativi
        ).FinestraTentativiAccesso.get(chiave=finestra_utente)
    ).conteggio == 5


@pytest.mark.anyio
async def test_origine_non_disponibile_ha_una_soglia_condivisa(
    database: None,
) -> None:
    """L'origine mancante usa un contatore condiviso e limitato."""
    del database
    segreto = (
        mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET
    ).get_secret_value()
    for indice in range(
        mersenne_backend.sicurezza.limite_tentativi.LIMITE_TENTATIVI_ORIGINE
    ):
        risultato = await (
            mersenne_backend.persistenza.limite_tentativi
        ).registra_tentativo_accesso(
            f"utente-senza-origine-{indice}", None, segreto, adesso=1_000
        )
        assert risultato.attesa_secondi is None

    rifiutato = await (
        mersenne_backend.persistenza.limite_tentativi
    ).registra_tentativo_accesso(
        "utente-senza-origine-nuovo", None, segreto, adesso=1_000
    )

    assert rifiutato.origine_limitata


@pytest.mark.anyio
async def test_scadenza_elimina_solo_finestre_passate(database: None) -> None:
    """Una richiesta al confine temporale crea solo le coordinate correnti."""
    del database
    segreto = (
        mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET
    ).get_secret_value()
    prima = await (
        mersenne_backend.persistenza.limite_tentativi
    ).registra_tentativo_accesso(
        "utente-confine", "192.0.2.44", segreto, adesso=1_019
    )
    assert prima.attesa_secondi is None
    dopo = await (
        mersenne_backend.persistenza.limite_tentativi
    ).registra_tentativo_accesso(
        "utente-confine", "192.0.2.44", segreto, adesso=1_020
    )

    assert dopo.attesa_secondi is None
    assert (
        await (mersenne_backend.persistenza.limite_tentativi)
        .FinestraTentativiAccesso.all()
        .count()
    ) == 2
    assert all(
        finestra.scade_il == 1_050
        for finestra in await (
            mersenne_backend.persistenza.limite_tentativi
        ).FinestraTentativiAccesso.all()
    )
