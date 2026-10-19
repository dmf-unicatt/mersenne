# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Dati e proiezione di dominio dei jolly."""

from __future__ import annotations

import dataclasses
import enum
import typing

if typing.TYPE_CHECKING:
    import datetime as dt


@dataclasses.dataclass(frozen=True)
class Jolly:
    """Scelta del jolly per una squadra e un problema."""

    id: int
    squadra_id: int
    problema_id: int
    tempo_gara: dt.timedelta
    sequenza: int


class TipoRevisioneJolly(enum.StrEnum):
    """Operazione applicata a un jolly originario."""

    MODIFICA = "modifica"
    ELIMINAZIONE = "eliminazione"


@dataclasses.dataclass(frozen=True)
class RevisioneJolly:
    """Revisione di un jolly già registrato."""

    jolly_id: int
    tipo: TipoRevisioneJolly
    problema_id: int | None
    tempo_gara: dt.timedelta | None
    sequenza: int


def proietta_jolly(
    jolly: typing.Iterable[Jolly],
    revisioni: typing.Iterable[RevisioneJolly],
) -> list[Jolly]:
    """Proietta i jolly attivi applicando le revisioni ordinate."""
    revisioni_per_jolly: dict[int, RevisioneJolly] = {}
    for revisione in sorted(
        revisioni, key=lambda revisione: revisione.sequenza
    ):
        revisioni_per_jolly[revisione.jolly_id] = revisione
    risultato = []
    for jolly_originale in jolly:
        revisione = revisioni_per_jolly.get(jolly_originale.id)
        if revisione is None:
            risultato.append(jolly_originale)
        elif revisione.tipo is TipoRevisioneJolly.MODIFICA:
            risultato.append(
                dataclasses.replace(
                    jolly_originale,
                    problema_id=typing.cast("int", revisione.problema_id),
                    tempo_gara=typing.cast(
                        "dt.timedelta", revisione.tempo_gara
                    ),
                )
            )
    return sorted(
        risultato,
        key=lambda jolly: (jolly.tempo_gara, jolly.sequenza),
    )
