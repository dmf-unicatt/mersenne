# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica le proiezioni persistenti con un limite storico."""

import datetime as dt
import typing

import pytest
import tortoise

import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.database
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.utente


@pytest.fixture
async def database() -> typing.AsyncGenerator[None]:
    """Prepara un database SQLite isolato per il test."""
    await tortoise.Tortoise.init(
        config=mersenne_backend.persistenza.database.configurazione_database(
            "sqlite://:memory:"
        )
    )
    await tortoise.Tortoise.generate_schemas(safe=True)
    try:
        yield
    finally:
        await tortoise.Tortoise.close_connections()


@pytest.mark.anyio
async def test_proiezione_problemi_rispetta_la_sequenza_massima(
    database: None,
) -> None:
    """La proiezione multipla dei problemi rispetta il limite storico."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-problemi",
        hash_password="hash",
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara,
        num=1,
        nome="Problema",
        risposta_corretta=42,
    )
    await mersenne_backend.persistenza.problema.RevisioneProblema.create(
        gara=gara,
        problema=problema,
        inseritore=utente,
        risposta_corretta=43,
        sequenza=2,
    )

    problemi_storici = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara.id,
            sequenza_massima=1,
        )
    )

    assert problemi_storici[0].risposta_corretta == 42


@pytest.mark.anyio
async def test_proiezione_squadre_rispetta_la_sequenza_massima(
    database: None,
) -> None:
    """La proiezione multipla delle squadre rispetta il limite storico."""
    del database
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-squadre",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara,
        num=1,
        nome="Nome originario",
    )
    await mersenne_backend.persistenza.squadra.RevisioneSquadra.create(
        gara=gara,
        squadra=squadra,
        amministratore=amministratore,
        nome="Nome revisionato",
        sequenza=2,
    )

    squadre_storiche = (
        await mersenne_backend.persistenza.squadra.proietta_squadre(
            gara.id,
            sequenza_massima=1,
        )
    )

    assert squadre_storiche[0].nome == "Nome originario"


@pytest.mark.anyio
async def test_proiezione_jolly_rispetta_la_sequenza_massima(
    database: None,
) -> None:
    """La proiezione storica del jolly rispetta il limite."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-jolly", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    jolly = await mersenne_backend.persistenza.jolly.Jolly.create(
        gara=gara,
        squadra=squadra,
        problema_id=1,
        inseritore=utente,
        tempo_gara_millisecondi=1_000,
        sequenza=1,
    )
    await mersenne_backend.persistenza.jolly.RevisioneJolly.create(
        gara=gara,
        jolly=jolly,
        inseritore=utente,
        tipo=mersenne_backend.persistenza.jolly.TipoRevisioneJolly.MODIFICA,
        problema_id=2,
        tempo_gara_millisecondi=2_000,
        sequenza=2,
    )
    risultato = await mersenne_backend.persistenza.jolly.proietta_jolly(
        gara.id, sequenza_massima=1
    )

    assert risultato[0].problema_id == 1
    assert risultato[0].tempo_gara == dt.timedelta(seconds=1)


@pytest.mark.anyio
async def test_proiezione_bonus_manuali_rispetta_la_sequenza_massima(
    database: None,
) -> None:
    """La proiezione storica dei bonus manuali rispetta il limite."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-bonus", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    bonus = (
        await mersenne_backend.persistenza.bonus_manuale.BonusManuale.create(
            gara=gara,
            squadra=squadra,
            inseritore=utente,
            punti=10,
            tempo_gara_millisecondi=1_000,
            sequenza=1,
        )
    )
    await mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.create(  # noqa: E501
        gara=gara,
        bonus=bonus,
        inseritore=utente,
        tipo=(
            mersenne_backend.persistenza.bonus_manuale.TipoRevisioneBonusManuale.MODIFICA
        ),
        punti=20,
        tempo_gara_millisecondi=2_000,
        sequenza=2,
    )
    risultato = (
        await mersenne_backend.persistenza.bonus_manuale.proietta_bonus_manuali(
            gara.id, sequenza_massima=1
        )
    )

    assert risultato[0].punti == 10
    assert risultato[0].tempo_gara == dt.timedelta(seconds=1)


@pytest.mark.anyio
async def test_proiezione_problema_rispetta_la_sequenza_massima(
    database: None,
) -> None:
    """La proiezione storica del problema rispetta il limite."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-problema", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=42
    )
    await mersenne_backend.persistenza.problema.RevisioneProblema.create(
        gara=gara,
        problema=problema,
        inseritore=utente,
        risposta_corretta=43,
        sequenza=2,
    )
    risultato = await mersenne_backend.persistenza.problema.proietta_problema(
        problema, sequenza_massima=1
    )

    assert risultato.risposta_corretta == 42


@pytest.mark.anyio
async def test_proiezione_squadra_rispetta_la_sequenza_massima(
    database: None,
) -> None:
    """La proiezione storica della squadra rispetta il limite."""
    del database
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-squadra",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Nome originario"
    )
    await mersenne_backend.persistenza.squadra.RevisioneSquadra.create(
        gara=gara,
        squadra=squadra,
        amministratore=amministratore,
        nome="Nome revisionato",
        sequenza=2,
    )
    risultato = await mersenne_backend.persistenza.squadra.proietta_squadra(
        squadra, sequenza_massima=1
    )

    assert risultato.nome == "Nome originario"


@pytest.mark.anyio
async def test_proiezione_gara_rispetta_la_sequenza_massima(
    database: None,
) -> None:
    """La proiezione storica della gara rispetta il limite."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-gara", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara", durata_secondi=7_200
    )
    await mersenne_backend.persistenza.gara.RevisioneGara.create(
        gara=gara,
        inseritore=utente,
        durata_secondi=3_600,
        campi_modificati=["durata_secondi"],
        sequenza=2,
    )
    risultato = await mersenne_backend.persistenza.gara.proietta_gara(
        gara, sequenza_massima=1
    )

    assert risultato.durata_secondi == 7_200
