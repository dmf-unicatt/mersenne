# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello di dominio e proiezione dei bonus manuali."""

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

    id: int
    bonus_id: int
    tipo: TipoRevisioneBonusManuale
    punti: int | None
    tempo_gara: dt.timedelta | None
    sequenza: int
    revisione_precedente_id: int | None
    squadra_id: int | None = None


def proietta_bonus_manuali(
    bonus_manuali: typing.Iterable[BonusManuale],
    revisioni: typing.Iterable[RevisioneBonusManuale],
) -> list[BonusManuale]:
    """Proietta i bonus manuali attivi applicando le revisioni ordinate."""
    bonus_per_id = {bonus.id: bonus for bonus in bonus_manuali}
    risultato = []
    for bonus in bonus_per_id.values():
        stato_attivo: BonusManuale | None = bonus
        ultima_revisione_id: int | None = None
        eliminato = False
        for revisione in sorted(
            (r for r in revisioni if r.bonus_id == bonus.id),
            key=lambda revisione: revisione.sequenza,
        ):
            if eliminato:
                raise ValueError(
                    "Un bonus manuale eliminato non può essere revisionato"
                )
            riferimento = revisione.revisione_precedente_id
            if riferimento is None:
                if ultima_revisione_id is not None:
                    raise ValueError(
                        "La revisione del bonus non segue la catena"
                    )
                precedente = bonus
            elif riferimento != ultima_revisione_id:
                raise ValueError("La revisione del bonus non segue la catena")
            else:
                precedente = typing.cast("BonusManuale", stato_attivo)
            if revisione.tipo is TipoRevisioneBonusManuale.ELIMINAZIONE:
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
            stato_attivo = stato
            ultima_revisione_id = revisione.id
        if stato_attivo is not None:
            risultato.append(stato_attivo)
    return sorted(
        risultato, key=lambda bonus: (bonus.tempo_gara, bonus.sequenza)
    )
