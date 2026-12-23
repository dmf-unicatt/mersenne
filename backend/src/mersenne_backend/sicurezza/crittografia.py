# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Esecuzione limitata delle operazioni crittografiche costose."""

import asyncio
import dataclasses
import threading
import typing
import weakref

import mersenne_backend.sicurezza.password

NUMERO_OPERAZIONI_CRITTOGRAFICHE_ATTIVE = 4
NUMERO_OPERAZIONI_CRITTOGRAFICHE_IN_ATTESA = 12


class CodaCrittograficaEsaurita(Exception):  # noqa: N818
    """Indica che il numero massimo di richieste crittografiche è raggiunto."""


class OperazioneCrittograficaAnnullata(asyncio.CancelledError):
    """Indica se l'annullamento è avvenuto prima dell'avvio della verifica."""

    def __init__(self, elaborazione_avviata: bool) -> None:
        """Registra se il calcolo è già iniziato nel thread di lavoro."""
        super().__init__()
        self.elaborazione_avviata = elaborazione_avviata


@dataclasses.dataclass
class StatoLimiteCrittografico:
    """Limita lavori attivi e richieste accodate nel ciclo asincrono."""

    semaforo: asyncio.Semaphore
    richieste_in_attesa: int = 0


_LIMITATORI_CRITTOGRAFICI: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, StatoLimiteCrittografico
] = weakref.WeakKeyDictionary()
_BLOCCO_LIMITATORI_CRITTOGRAFICI = threading.Lock()


def _limitatore_crittografico() -> StatoLimiteCrittografico:
    """Restituisce il limite condiviso dalle richieste dello stesso ciclo."""
    ciclo = asyncio.get_running_loop()
    with _BLOCCO_LIMITATORI_CRITTOGRAFICI:
        limitatore = _LIMITATORI_CRITTOGRAFICI.get(ciclo)
        if limitatore is None:
            limitatore = StatoLimiteCrittografico(
                asyncio.Semaphore(NUMERO_OPERAZIONI_CRITTOGRAFICHE_ATTIVE)
            )
            _LIMITATORI_CRITTOGRAFICI[ciclo] = limitatore
    return limitatore


async def _esegui_operazione_crittografica[TIPO_CRITTOGRAFICO](
    funzione: typing.Callable[..., TIPO_CRITTOGRAFICO],
    *argomenti: object,
    prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
    | None = None,
) -> TIPO_CRITTOGRAFICO:
    """Esegue una derivazione limitata fuori dal ciclo asincrono."""
    limitatore = _limitatore_crittografico()
    in_attesa = limitatore.semaforo.locked()
    if in_attesa:
        if (
            limitatore.richieste_in_attesa
            >= NUMERO_OPERAZIONI_CRITTOGRAFICHE_IN_ATTESA
        ):
            raise CodaCrittograficaEsaurita(
                "Capacità di autenticazione temporaneamente esaurita"
            )
        limitatore.richieste_in_attesa += 1
    try:
        await limitatore.semaforo.acquire()
    except asyncio.CancelledError as errore:
        raise OperazioneCrittograficaAnnullata(False) from errore
    finally:
        if in_attesa:
            limitatore.richieste_in_attesa -= 1
    try:
        if prima_elaborazione is not None:
            await prima_elaborazione()
        elaborazione_avviata = threading.Event()

        def esegui() -> TIPO_CRITTOGRAFICO:
            elaborazione_avviata.set()
            return funzione(*argomenti)

        operazione = asyncio.get_running_loop().run_in_executor(None, esegui)
        try:
            return await asyncio.shield(operazione)
        except asyncio.CancelledError as errore:
            while not operazione.done():
                try:
                    await asyncio.shield(operazione)
                except asyncio.CancelledError:
                    continue
                except Exception:
                    break
            raise OperazioneCrittograficaAnnullata(
                elaborazione_avviata.is_set()
            ) from errore
    finally:
        limitatore.semaforo.release()


async def crea_hash_password_non_bloccante(password: str) -> str:
    """Crea un hash password senza bloccare il ciclo della richiesta."""
    return await _esegui_operazione_crittografica(
        mersenne_backend.sicurezza.password.crea_hash_password, password
    )


async def verifica_password_non_bloccante(
    hash_password: str | None,
    password: str,
    *,
    prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
    | None = None,
) -> bool:
    """Verifica una password senza bloccare il ciclo della richiesta."""
    return await _esegui_operazione_crittografica(
        mersenne_backend.sicurezza.password.verifica_password,
        hash_password
        if hash_password is not None
        else mersenne_backend.sicurezza.password.HASH_PASSWORD_UTENTE_ASSENTE,
        password,
        prima_elaborazione=prima_elaborazione,
    )
