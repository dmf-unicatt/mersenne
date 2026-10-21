# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Calcolo del tempo effettivo di gara, escluse le sospensioni."""

import dataclasses
import datetime as dt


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
