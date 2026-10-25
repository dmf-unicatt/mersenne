# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello di dominio e proiezione dei bonus manuali."""

import dataclasses
import datetime as dt
import enum
import typing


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

    id: int
    bonus_id: int
    tipo: TipoRevisioneBonusManuale
    punti: int | None
    tempo_gara: dt.timedelta | None
    sequenza: int
    revisione_precedente_id: int | None


def proietta_bonus_manuali(
    bonus_manuali: typing.Iterable[BonusManuale],
    revisioni: typing.Iterable[RevisioneBonusManuale],
) -> list[BonusManuale]:
    """Proietta i bonus manuali attivi applicando le revisioni ordinate."""
    bonus_per_id = {bonus.id: bonus for bonus in bonus_manuali}
    risultato = []
    for bonus in bonus_per_id.values():
        stati = {bonus.id: bonus}
        attivo = bonus.id
        for revisione in sorted(
            (r for r in revisioni if r.bonus_id == bonus.id),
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
            if revisione.tipo is TipoRevisioneBonusManuale.ELIMINAZIONE:
                stati.pop(attivo, None)
                attivo = revisione.id
                continue
            stato = dataclasses.replace(
                precedente,
                punti=(
                    precedente.punti
                    if revisione.punti is None
                    else revisione.punti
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
        key=lambda bonus: (bonus.tempo_gara, bonus.sequenza),
    )
