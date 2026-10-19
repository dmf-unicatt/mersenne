# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello di dominio e proiezione dei parametri di un problema."""

from __future__ import annotations

import dataclasses
import typing


@dataclasses.dataclass(frozen=True)
class Problema:
    """Parametri di un problema validi a un punto della cronologia."""

    id: int
    num: int
    nome: str
    risposta_corretta: int
    valore_iniziale: int


@dataclasses.dataclass(frozen=True)
class RevisioneProblema:
    """Modifica parziale e ordinata dei parametri di un problema."""

    id: int
    num: int | None
    nome: str | None
    risposta_corretta: int | None
    valore_iniziale: int | None
    sequenza: int
    sostituisce_id: int | None


def proietta_problema(
    problema: Problema,
    revisioni: typing.Iterable[RevisioneProblema],
) -> Problema:
    """Applica le revisioni e restituisce i parametri effettivi."""
    risultato = problema
    attive: dict[int, RevisioneProblema] = {}
    for revisione in sorted(
        revisioni, key=lambda revisione: revisione.sequenza
    ):
        if revisione.sostituisce_id is not None:
            precedente = attive.pop(revisione.sostituisce_id, None)
            if precedente is not None:
                revisione = dataclasses.replace(
                    revisione,
                    num=(
                        precedente.num
                        if revisione.num is None
                        else revisione.num
                    ),
                    nome=(
                        precedente.nome
                        if revisione.nome is None
                        else revisione.nome
                    ),
                    risposta_corretta=(
                        precedente.risposta_corretta
                        if revisione.risposta_corretta is None
                        else revisione.risposta_corretta
                    ),
                    valore_iniziale=(
                        precedente.valore_iniziale
                        if revisione.valore_iniziale is None
                        else revisione.valore_iniziale
                    ),
                )
        attive[revisione.id] = revisione
    for revisione in sorted(
        attive.values(), key=lambda revisione: revisione.sequenza
    ):
        risultato = dataclasses.replace(
            risultato,
            num=risultato.num if revisione.num is None else revisione.num,
            nome=risultato.nome if revisione.nome is None else revisione.nome,
            risposta_corretta=(
                risultato.risposta_corretta
                if revisione.risposta_corretta is None
                else revisione.risposta_corretta
            ),
            valore_iniziale=(
                risultato.valore_iniziale
                if revisione.valore_iniziale is None
                else revisione.valore_iniziale
            ),
        )
    return risultato


def proietta_problemi(
    problemi: typing.Iterable[Problema],
    revisioni_per_problema: typing.Mapping[
        int, typing.Iterable[RevisioneProblema]
    ],
) -> list[Problema]:
    """Applica le revisioni e restituisce i problemi effettivi ordinati."""
    risultato = [
        proietta_problema(
            problema,
            revisioni_per_problema.get(problema.id, []),
        )
        for problema in problemi
    ]
    return sorted(risultato, key=lambda problema: problema.num)
