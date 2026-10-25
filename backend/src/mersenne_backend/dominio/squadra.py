# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello di dominio e proiezione delle squadre."""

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
    revisione_precedente_id: int | None


def proietta_squadra(
    squadra: Squadra,
    revisioni: typing.Iterable[RevisioneSquadra],
) -> Squadra:
    """Applica le revisioni e restituisce la squadra effettiva."""
    squadra_effettiva = squadra
    attive: dict[int, RevisioneSquadra] = {}
    for revisione in sorted(
        revisioni, key=lambda revisione: revisione.sequenza
    ):
        if revisione.revisione_precedente_id is not None:
            precedente = attive.pop(revisione.revisione_precedente_id, None)
            if precedente is None:
                continue
            revisione = dataclasses.replace(
                revisione,
                num=precedente.num if revisione.num is None else revisione.num,
                nome=(
                    precedente.nome
                    if revisione.nome is None
                    else revisione.nome
                ),
                ospite=(
                    precedente.ospite
                    if revisione.ospite is None
                    else revisione.ospite
                ),
            )
        attive[revisione.id] = revisione
    for revisione in sorted(
        attive.values(), key=lambda revisione: revisione.sequenza
    ):
        squadra_effettiva = dataclasses.replace(
            squadra_effettiva,
            num=(
                squadra_effettiva.num
                if revisione.num is None
                else revisione.num
            ),
            nome=(
                squadra_effettiva.nome
                if revisione.nome is None
                else revisione.nome
            ),
            ospite=(
                squadra_effettiva.ospite
                if revisione.ospite is None
                else revisione.ospite
            ),
        )
    return squadra_effettiva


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
