# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica la coda delle operazioni crittografiche."""

import asyncio
import threading

import pytest

import mersenne_backend.sicurezza.crittografia


@pytest.mark.anyio
async def test_crittografia_non_bloccante_concorrenza_limitata() -> None:
    """Le derivazioni usano thread con al massimo quattro lavori attivi."""
    attivi = 0
    massimo = 0
    blocco = threading.Lock()
    quattro_attivi = threading.Event()
    rilascio = threading.Event()

    def operazione() -> int:
        nonlocal attivi, massimo
        with blocco:
            attivi += 1
            massimo = max(massimo, attivi)
            if attivi == 4:
                quattro_attivi.set()
        rilascio.wait(timeout=5)
        with blocco:
            attivi -= 1
        return 1

    attivita = [
        asyncio.create_task(
            mersenne_backend.sicurezza.crittografia._esegui_operazione_crittografica(
                operazione
            )
        )
        for _ in range(8)
    ]
    assert await asyncio.to_thread(quattro_attivi.wait, 5)
    assert attivi == 4
    rilascio.set()
    assert await asyncio.gather(*attivita) == [1] * 8
    assert massimo == 4


@pytest.mark.anyio
async def test_annullamento_attende_operazione_crittografica() -> None:
    """L'annullamento non abbandona il thread né trattiene il semaforo."""
    iniziata = threading.Event()
    rilascio = threading.Event()

    def operazione() -> int:
        iniziata.set()
        rilascio.wait(timeout=5)
        return 1

    attivita = asyncio.create_task(
        mersenne_backend.sicurezza.crittografia._esegui_operazione_crittografica(
            operazione
        )
    )
    assert await asyncio.to_thread(iniziata.wait, 5)
    attivita.cancel()
    rilascio.set()
    with pytest.raises(asyncio.CancelledError):
        await attivita

    risultato = await (
        mersenne_backend.sicurezza.crittografia._esegui_operazione_crittografica
    )(lambda: 2)
    assert risultato == 2


@pytest.mark.anyio
async def test_annullamento_ripetuto_attende_un_operazione_fallita() -> None:
    """L'annullamento attende la fine del lavoro anche in caso di errore."""
    iniziata = threading.Event()
    rilascio = threading.Event()

    def operazione() -> int:
        iniziata.set()
        rilascio.wait(timeout=5)
        raise RuntimeError("errore sintetico del lavoro crittografico")

    attivita = asyncio.create_task(
        mersenne_backend.sicurezza.crittografia._esegui_operazione_crittografica(
            operazione
        )
    )
    assert await asyncio.to_thread(iniziata.wait, 5)
    attivita.cancel()
    await asyncio.sleep(0)
    attivita.cancel()
    rilascio.set()

    with pytest.raises(asyncio.CancelledError):
        await attivita

    risultato = await (
        mersenne_backend.sicurezza.crittografia
    )._esegui_operazione_crittografica(lambda: 2)
    assert risultato == 2


@pytest.mark.anyio
async def test_coda_crittografica_ha_capacita_limitata_e_annullabile() -> None:
    """La coda è limitata e annullare un'attesa libera subito un posto."""
    attivi = 0
    blocco = threading.Lock()
    quattro_attivi = threading.Event()
    rilascio = threading.Event()

    def operazione() -> int:
        nonlocal attivi
        with blocco:
            attivi += 1
            if attivi == 4:
                quattro_attivi.set()
        rilascio.wait(timeout=10)
        with blocco:
            attivi -= 1
        return 1

    operazioni_attive = [
        asyncio.create_task(
            mersenne_backend.sicurezza.crittografia._esegui_operazione_crittografica(
                operazione
            )
        )
        for _ in range(4)
    ]
    assert await asyncio.to_thread(quattro_attivi.wait, 5)
    operazioni_in_attesa = [
        asyncio.create_task(
            mersenne_backend.sicurezza.crittografia._esegui_operazione_crittografica(
                operazione
            )
        )
        for _ in range(
            mersenne_backend.sicurezza.crittografia.NUMERO_OPERAZIONI_CRITTOGRAFICHE_IN_ATTESA
        )
    ]
    limitatore = (
        mersenne_backend.sicurezza.crittografia._limitatore_crittografico()
    )
    while (
        limitatore.richieste_in_attesa
        < (
            mersenne_backend.sicurezza.crittografia
        ).NUMERO_OPERAZIONI_CRITTOGRAFICHE_IN_ATTESA
    ):
        await asyncio.sleep(0)

    with pytest.raises(
        mersenne_backend.sicurezza.crittografia.CodaCrittograficaEsaurita
    ):
        await (
            mersenne_backend.sicurezza.crittografia._esegui_operazione_crittografica
        )(operazione)

    operazioni_in_attesa[0].cancel()
    with pytest.raises(asyncio.CancelledError):
        await operazioni_in_attesa[0]
    assert limitatore.richieste_in_attesa == 11
    rilascio.set()
    assert (
        await asyncio.gather(*operazioni_attive, *operazioni_in_attesa[1:])
        == [1] * 15
    )
    assert limitatore.richieste_in_attesa == 0
