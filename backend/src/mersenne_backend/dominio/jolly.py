# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Proiezione pura dello stato effettivo dei jolly."""

from __future__ import annotations

import dataclasses
import typing

if typing.TYPE_CHECKING:
    import datetime as dt


@dataclasses.dataclass(frozen=True)
class JollyEffettivo:
    """Scelta attiva di un jolly dopo aver applicato le revisioni."""

    id: int
    squadra_id: int
    problema_id: int
    tempo_gara: dt.timedelta
    sequenza: int


def proietta_jolly(
    jolly: typing.Iterable[JollyEffettivo],
    revisioni: typing.Iterable[tuple[int, int, int, dt.timedelta, str]],
) -> list[JollyEffettivo]:
    """Restituisce i jolly attivi dopo aver applicato le revisioni."""
    revisioni_per_jolly: dict[int, tuple[int, int, int, dt.timedelta, str]] = {}
    for revisione in sorted(revisioni, key=lambda elemento: elemento[0]):
        revisioni_per_jolly[revisione[1]] = revisione
    risultato = []
    for scelta in jolly:
        revisione = revisioni_per_jolly.get(scelta.id)
        if revisione is None:
            risultato.append(scelta)
        elif revisione[4] != "eliminazione":
            risultato.append(
                dataclasses.replace(
                    scelta,
                    problema_id=revisione[2],
                    tempo_gara=revisione[3],
                )
            )
    return risultato
