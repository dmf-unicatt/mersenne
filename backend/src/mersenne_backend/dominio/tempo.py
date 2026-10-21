# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Calcolo del tempo effettivo di gara, escluse le sospensioni."""

import dataclasses
import datetime as dt


@dataclasses.dataclass(frozen=True)
class ReplayASequenza:
    """Punto di replay identificato dall'ultima sequenza persistita."""

    sequenza_massima: int


@dataclasses.dataclass(frozen=True)
class ReplayAIstante:
    """Punto di replay identificato da un istante temporale."""

    istante: dt.datetime


@dataclasses.dataclass(frozen=True)
class ReplayCorrente:
    """Punto di replay corrispondente allo stato corrente della gara."""


PuntoReplay = ReplayASequenza | ReplayAIstante | ReplayCorrente


def decodifica_punto_replay(valore: str | None) -> PuntoReplay:
    """Decodifica il cursore di replay usato dagli endpoint."""
    if valore is None:
        return ReplayCorrente()
    prefisso, separatore, contenuto = valore.partition(":")
    if not separatore or not contenuto:
        raise ValueError("Il punto di replay deve avere prefisso e valore")
    if prefisso == "sequenza":
        try:
            sequenza = int(contenuto)
        except ValueError as errore:
            raise ValueError(
                "La sequenza del replay deve essere un intero"
            ) from errore
        if sequenza < 0:
            raise ValueError("La sequenza del replay non può essere negativa")
        return ReplayASequenza(sequenza)
    if prefisso == "istante":
        try:
            return ReplayAIstante(dt.datetime.fromisoformat(contenuto))
        except ValueError as errore:
            raise ValueError("L'istante del replay non è valido") from errore
    raise ValueError("Il prefisso del replay deve essere sequenza o istante")


@dataclasses.dataclass(frozen=True)
class SospensioneGara:
    """Intervallo di sospensione della gara."""

    inizio: dt.datetime
    fine: dt.datetime | None


@dataclasses.dataclass(frozen=True)
class CronologiaGara:
    """Stati temporali che definiscono il tempo effettivo della gara."""

    inizio: dt.datetime | None = None
    sospensioni: tuple[SospensioneGara, ...] = ()
    terminata: bool = False

    def __post_init__(self) -> None:
        """Verifica ordine e forma degli intervalli di sospensione."""
        precedente: SospensioneGara | None = None
        for sospensione in self.sospensioni:
            if (
                sospensione.fine is not None
                and sospensione.inizio >= sospensione.fine
            ):
                raise ValueError(
                    "La sospensione deve iniziare prima della fine"
                )
            if (
                precedente is not None
                and sospensione.inizio < precedente.inizio
            ):
                raise ValueError("Le sospensioni devono essere ordinate")
            if precedente is not None and precedente.fine is None:
                raise ValueError("Solo l'ultima sospensione può essere aperta")
            precedente = sospensione


@dataclasses.dataclass(frozen=True)
class EventoTemporale:
    """Evento virtuale generato dal trascorrere del tempo di gara."""

    tempo_gara: dt.timedelta


def genera_eventi_temporali(
    tempo_iniziale: dt.timedelta,
    tempo_finale: dt.timedelta,
    intervallo: dt.timedelta,
) -> tuple[EventoTemporale, ...]:
    """Genera gli eventi temporali entro un intervallo di replay.

    Gli eventi non sono persistiti: vengono ricostruiti ogni volta usando la
    configurazione effettiva dell'intervallo di cronologia considerato.
    L'estremo iniziale è escluso e quello finale è incluso.
    """
    if tempo_iniziale < dt.timedelta():
        raise ValueError("Il tempo iniziale non può essere negativo")
    if tempo_finale < tempo_iniziale:
        raise ValueError("Il tempo finale non può precedere quello iniziale")
    if intervallo <= dt.timedelta():
        raise ValueError("L'intervallo deve essere positivo")
    eventi: list[EventoTemporale] = []
    tempo = tempo_iniziale + intervallo
    while tempo <= tempo_finale:
        eventi.append(EventoTemporale(tempo_gara=tempo))
        tempo += intervallo
    return tuple(eventi)


def calcola_tempo_di_gara(
    cronologia: CronologiaGara,
    istante: dt.datetime,
) -> dt.timedelta | None:
    """Calcola il tempo trascorso fino a un istante, saltando le sospensioni."""
    if cronologia.inizio is None or istante < cronologia.inizio:
        return None
    tempo_trascorso = istante - cronologia.inizio
    for sospensione in cronologia.sospensioni:
        fine = sospensione.fine or istante
        if fine <= cronologia.inizio:
            continue
        inizio = max(sospensione.inizio, cronologia.inizio)
        fine = min(fine, istante)
        if fine > inizio:
            tempo_trascorso -= fine - inizio
    return max(tempo_trascorso, dt.timedelta())
