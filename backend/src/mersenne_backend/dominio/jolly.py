# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Dati e proiezione di dominio dei jolly."""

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

    id: int
    jolly_id: int
    tipo: TipoRevisioneJolly
    problema_id: int | None
    tempo_gara: dt.timedelta | None
    sequenza: int
    revisione_precedente_id: int | None
    squadra_id: int | None = None


def proietta_jolly(
    jolly: typing.Iterable[Jolly], revisioni: typing.Iterable[RevisioneJolly]
) -> list[Jolly]:
    """Proietta i jolly attivi applicando le revisioni ordinate."""
    risultato = []
    for jolly_originale in jolly:
        stato_attivo: Jolly | None = jolly_originale
        ultima_revisione_id: int | None = None
        eliminato = False
        for revisione in sorted(
            (r for r in revisioni if r.jolly_id == jolly_originale.id),
            key=lambda revisione: revisione.sequenza,
        ):
            if eliminato:
                raise ValueError(
                    "Un jolly eliminato non può essere revisionato"
                )
            riferimento = revisione.revisione_precedente_id
            if riferimento is None:
                if ultima_revisione_id is not None:
                    raise ValueError(
                        "La revisione del jolly non segue la catena"
                    )
                precedente = jolly_originale
            elif riferimento != ultima_revisione_id:
                raise ValueError("La revisione del jolly non segue la catena")
            else:
                precedente = typing.cast("Jolly", stato_attivo)
            if revisione.tipo is TipoRevisioneJolly.ELIMINAZIONE:
                stato_attivo = None
                ultima_revisione_id = revisione.id
                eliminato = True
                continue
            stato = dataclasses.replace(
                precedente,
                squadra_id=(
                    precedente.squadra_id
                    if revisione.squadra_id is None
                    else revisione.squadra_id
                ),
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
            stato_attivo = stato
            ultima_revisione_id = revisione.id
        if stato_attivo is not None:
            risultato.append(stato_attivo)
    return sorted(
        risultato, key=lambda jolly: (jolly.tempo_gara, jolly.sequenza)
    )
