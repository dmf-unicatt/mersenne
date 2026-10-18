# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello di dominio delle consegne di una risposta."""

from __future__ import annotations

import dataclasses
import enum
import typing

if typing.TYPE_CHECKING:
    import datetime as dt

    import mersenne_backend.dominio.problema


@dataclasses.dataclass(frozen=True)
class Consegna:
    """Risposta registrata per una squadra e un problema."""

    id: int
    problema_id: int
    risposta_consegnata: int
    corretta: bool | None
    sequenza: int
    tempo_gara: dt.timedelta
    squadra_id: int = 0
    ospite: bool = False


class TipoRevisioneConsegna(enum.StrEnum):
    """Tipo di revisione applicabile a una consegna."""

    MODIFICA = "modifica"
    ELIMINAZIONE = "eliminazione"


@dataclasses.dataclass(frozen=True)
class RevisioneConsegna:
    """Revisione immutabile di una consegna già registrata."""

    consegna_id: int
    tipo: TipoRevisioneConsegna
    risposta_consegnata: int | None
    sequenza: int
    tempo_gara: dt.timedelta | None = None


def proietta_consegne(
    consegne: typing.Iterable[Consegna],
    revisioni: typing.Iterable[RevisioneConsegna],
    problemi: typing.Iterable[mersenne_backend.dominio.problema.Problema],
) -> list[Consegna]:
    """Proietta le consegne attive e calcola i loro esiti."""
    problemi_elenco = list(problemi)
    consegne_per_id = {consegna.id: consegna for consegna in consegne}
    ultime_revisioni: dict[int, RevisioneConsegna] = {}
    for revisione in sorted(revisioni, key=lambda evento: evento.sequenza):
        ultime_revisioni[revisione.consegna_id] = revisione
    risultato: list[Consegna] = []
    for consegna in consegne_per_id.values():
        revisione = ultime_revisioni.get(consegna.id)
        if revisione is None:
            consegna_effettiva = consegna
        elif revisione.tipo is TipoRevisioneConsegna.MODIFICA:
            consegna_effettiva = dataclasses.replace(
                consegna,
                risposta_consegnata=typing.cast(
                    "int", revisione.risposta_consegnata
                ),
                tempo_gara=(
                    revisione.tempo_gara
                    if revisione.tempo_gara is not None
                    else consegna.tempo_gara
                ),
            )
        else:
            continue
        problema = next(
            problema
            for problema in problemi_elenco
            if problema.id == consegna_effettiva.problema_id
        )
        risultato.append(
            dataclasses.replace(
                consegna_effettiva,
                corretta=(
                    consegna_effettiva.risposta_consegnata
                    == problema.risposta_corretta
                ),
            )
        )
    return sorted(
        risultato,
        key=lambda consegna: (consegna.tempo_gara, consegna.sequenza),
    )
