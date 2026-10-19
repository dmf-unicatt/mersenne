# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello di dominio e proiezione dei bonus manuali."""

from __future__ import annotations

import dataclasses
import enum
import typing

if typing.TYPE_CHECKING:
    import datetime as dt


@dataclasses.dataclass(frozen=True)
class BonusManuale:
    """Assegnazione di punti manuali a una squadra durante una gara."""

    id: int
    squadra_id: int
    punti: int
    tempo_gara: dt.timedelta
    sequenza: int


class TipoRevisioneBonusManuale(enum.StrEnum):
    """Tipo di revisione applicabile a un bonus manuale."""

    MODIFICA = "modifica"
    ELIMINAZIONE = "eliminazione"


@dataclasses.dataclass(frozen=True)
class RevisioneBonusManuale:
    """Revisione immutabile di un bonus manuale."""

    bonus_id: int
    tipo: TipoRevisioneBonusManuale
    punti: int | None
    tempo_gara: dt.timedelta | None
    sequenza: int


def proietta_bonus_manuali(
    bonus_manuali: typing.Iterable[BonusManuale],
    revisioni: typing.Iterable[RevisioneBonusManuale],
) -> list[BonusManuale]:
    """Proietta i bonus manuali attivi applicando le revisioni ordinate."""
    bonus_per_id = {bonus.id: bonus for bonus in bonus_manuali}
    ultime_revisioni: dict[int, RevisioneBonusManuale] = {}
    for revisione in sorted(
        revisioni, key=lambda revisione: revisione.sequenza
    ):
        ultime_revisioni[revisione.bonus_id] = revisione
    risultato = []
    for bonus in bonus_per_id.values():
        revisione = ultime_revisioni.get(bonus.id)
        if revisione is None:
            risultato.append(bonus)
        elif revisione.tipo is TipoRevisioneBonusManuale.MODIFICA:
            risultato.append(
                dataclasses.replace(
                    bonus,
                    punti=typing.cast("int", revisione.punti),
                    tempo_gara=typing.cast(
                        "dt.timedelta", revisione.tempo_gara
                    ),
                )
            )
    return sorted(
        risultato,
        key=lambda bonus: (bonus.tempo_gara, bonus.sequenza),
    )
