# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello di dominio e proiezione delle squadre."""

from __future__ import annotations

import dataclasses
import typing


@dataclasses.dataclass(frozen=True)
class Squadra:
    """Parametri di una squadra validi a un punto della cronologia."""

    id: int
    num: int
    nome: str
    ospite: bool


@dataclasses.dataclass(frozen=True)
class RevisioneSquadra:
    """Modifica parziale e ordinata dei parametri di una squadra."""

    id: int
    squadra_id: int
    num: int | None
    nome: str | None
    ospite: bool | None
    sequenza: int
    sostituisce_id: int | None


def proietta_squadra(
    squadra: Squadra,
    revisioni: typing.Iterable[RevisioneSquadra],
) -> Squadra:
    """Applica le revisioni e restituisce la squadra effettiva."""
    parametri = squadra
    attive: dict[int, RevisioneSquadra] = {}
    for revisione in sorted(revisioni, key=lambda evento: evento.sequenza):
        if revisione.sostituisce_id is not None:
            attive.pop(revisione.sostituisce_id, None)
        attive[revisione.id] = revisione
    for revisione in sorted(
        attive.values(), key=lambda evento: evento.sequenza
    ):
        parametri = dataclasses.replace(
            parametri,
            num=parametri.num if revisione.num is None else revisione.num,
            nome=parametri.nome if revisione.nome is None else revisione.nome,
            ospite=(
                parametri.ospite
                if revisione.ospite is None
                else revisione.ospite
            ),
        )
    return parametri


def proietta_squadre(
    squadre: typing.Iterable[Squadra],
    revisioni: typing.Iterable[RevisioneSquadra],
) -> list[Squadra]:
    """Applica le revisioni e restituisce le squadre effettive ordinate."""
    revisioni_per_squadra: dict[int, list[RevisioneSquadra]] = {}
    for revisione in revisioni:
        revisioni_per_squadra.setdefault(revisione.squadra_id, []).append(
            revisione
        )
    risultato = [
        proietta_squadra(
            squadra,
            revisioni_per_squadra.get(squadra.id, []),
        )
        for squadra in squadre
    ]
    return sorted(risultato, key=lambda squadra: squadra.num)
