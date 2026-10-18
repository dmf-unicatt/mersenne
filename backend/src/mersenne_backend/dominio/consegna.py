# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Proiezione pura dello stato effettivo delle consegne."""

from __future__ import annotations

import dataclasses
import enum
import typing
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import datetime as dt


class TipoRevisioneConsegna(enum.StrEnum):
    """Tipo di revisione applicabile a una consegna."""

    MODIFICA = "modifica"
    ELIMINAZIONE = "eliminazione"


@dataclasses.dataclass(frozen=True)
class ConsegnaEvento:
    """Dati della consegna necessari alla proiezione."""

    id: int
    problema_id: int
    risposta_consegnata: int
    corretta: bool
    sequenza: int
    tempo_gara: dt.timedelta
    squadra_id: int = 0
    ospite: bool = False


@dataclasses.dataclass(frozen=True)
class RevisioneConsegna:
    """Revisione ordinata di una consegna."""

    consegna_id: int
    tipo: TipoRevisioneConsegna
    risposta_consegnata: int | None
    corretta: bool | None
    sequenza: int
    tempo_gara: dt.timedelta | None = None


def proietta_consegne(
    consegne: typing.Iterable[ConsegnaEvento],
    revisioni: typing.Iterable[RevisioneConsegna],
) -> list[ConsegnaEvento]:
    """Restituisce le consegne attive dopo aver applicato le revisioni."""
    consegne_per_id = {consegna.id: consegna for consegna in consegne}
    ultime_revisioni: dict[int, RevisioneConsegna] = {}
    for revisione in sorted(revisioni, key=lambda evento: evento.sequenza):
        ultime_revisioni[revisione.consegna_id] = revisione
    risultato: list[ConsegnaEvento] = []
    for consegna in consegne_per_id.values():
        revisione = ultime_revisioni.get(consegna.id)
        if revisione is None:
            risultato.append(consegna)
        elif revisione.tipo is TipoRevisioneConsegna.MODIFICA:
            risultato.append(
                dataclasses.replace(
                    consegna,
                    risposta_consegnata=typing.cast(
                        "int", revisione.risposta_consegnata
                    ),
                    corretta=typing.cast("bool", revisione.corretta),
                    tempo_gara=(
                        revisione.tempo_gara
                        if revisione.tempo_gara is not None
                        else consegna.tempo_gara
                    ),
                )
            )
    return sorted(
        risultato,
        key=lambda consegna: (consegna.tempo_gara, consegna.sequenza),
    )
