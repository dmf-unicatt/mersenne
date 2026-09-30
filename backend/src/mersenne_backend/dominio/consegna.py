# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Proiezione pura dello stato effettivo delle consegne."""

import dataclasses
import enum
import typing


class TipoRevisioneConsegna(enum.StrEnum):
    """Tipo di revisione applicabile a una consegna."""

    MODIFICA = "modifica"
    ELIMINAZIONE = "eliminazione"


@dataclasses.dataclass(frozen=True)
class ConsegnaEvento:
    """Dati della consegna necessari alla proiezione."""

    id: int
    problema_id: int
    risposta: int
    corretta: bool
    sequenza: int
    squadra_id: int = 0
    ospite: bool = False


@dataclasses.dataclass(frozen=True)
class RevisioneEvento:
    """Revisione ordinata di una consegna."""

    consegna_id: int
    tipo: TipoRevisioneConsegna
    risposta: int | None
    corretta: bool | None
    sequenza: int


def proietta_consegne(
    consegne: typing.Iterable[ConsegnaEvento],
    revisioni: typing.Iterable[RevisioneEvento],
) -> list[ConsegnaEvento]:
    """Restituisce le consegne attive dopo aver applicato le revisioni."""
    eventi = {consegna.id: consegna for consegna in consegne}
    ultime_revisioni: dict[int, RevisioneEvento] = {}
    for revisione in sorted(revisioni, key=lambda evento: evento.sequenza):
        ultime_revisioni[revisione.consegna_id] = revisione
    risultato: list[ConsegnaEvento] = []
    for consegna in eventi.values():
        revisione = ultime_revisioni.get(consegna.id)
        if revisione is None:
            risultato.append(consegna)
        elif revisione.tipo is TipoRevisioneConsegna.MODIFICA:
            risultato.append(
                dataclasses.replace(
                    consegna,
                    risposta=typing.cast("int", revisione.risposta),
                    corretta=typing.cast("bool", revisione.corretta),
                )
            )
    return sorted(risultato, key=lambda consegna: consegna.sequenza)
