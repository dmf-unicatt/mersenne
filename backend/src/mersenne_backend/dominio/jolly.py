# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Dati e proiezione di dominio dei jolly."""

import dataclasses
import datetime as dt
import enum
import typing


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

    id: int
    jolly_id: int
    tipo: TipoRevisioneJolly
    problema_id: int | None
    tempo_gara: dt.timedelta | None
    sequenza: int
    revisione_precedente_id: int | None


def proietta_jolly(
    jolly: typing.Iterable[Jolly],
    revisioni: typing.Iterable[RevisioneJolly],
) -> list[Jolly]:
    """Proietta i jolly attivi applicando le revisioni ordinate."""
    risultato = []
    for jolly_originale in jolly:
        stati = {jolly_originale.id: jolly_originale}
        attivo = jolly_originale.id
        for revisione in sorted(
            (r for r in revisioni if r.jolly_id == jolly_originale.id),
            key=lambda revisione: revisione.sequenza,
        ):
            riferimento = (
                attivo
                if revisione.revisione_precedente_id is None
                else revisione.revisione_precedente_id
            )
            precedente = stati.get(riferimento)
            if precedente is None or riferimento != attivo:
                continue
            if revisione.tipo is TipoRevisioneJolly.ELIMINAZIONE:
                stati.pop(attivo, None)
                attivo = revisione.id
                continue
            stato = dataclasses.replace(
                precedente,
                problema_id=(
                    precedente.problema_id
                    if revisione.problema_id is None
                    else revisione.problema_id
                ),
                tempo_gara=(
                    precedente.tempo_gara
                    if revisione.tempo_gara is None
                    else revisione.tempo_gara
                ),
            )
            stati.pop(attivo, None)
            stati[revisione.id] = stato
            attivo = revisione.id
        if attivo in stati:
            risultato.append(stati[attivo])
    return sorted(
        risultato,
        key=lambda jolly: (jolly.tempo_gara, jolly.sequenza),
    )
