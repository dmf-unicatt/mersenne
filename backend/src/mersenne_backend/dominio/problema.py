# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Proiezione pura dei parametri storici di un problema."""

import dataclasses
import typing


@dataclasses.dataclass(frozen=True)
class ParametriProblema:
    """Parametri effettivi di un problema a un punto della cronologia."""

    nome: str
    risposta: int
    punteggio: int


@dataclasses.dataclass(frozen=True)
class RevisioneParametri:
    """Modifica parziale e ordinata dei parametri."""

    nome: str | None
    risposta: int | None
    punteggio: int | None
    sequenza: int


def proietta_parametri(
    parametri: ParametriProblema,
    revisioni: typing.Iterable[RevisioneParametri],
) -> ParametriProblema:
    """Applica le revisioni in ordine e restituisce i parametri effettivi."""
    risultato = parametri
    for revisione in sorted(revisioni, key=lambda evento: evento.sequenza):
        risultato = dataclasses.replace(
            risultato,
            nome=risultato.nome if revisione.nome is None else revisione.nome,
            risposta=(
                risultato.risposta
                if revisione.risposta is None
                else revisione.risposta
            ),
            punteggio=(
                risultato.punteggio
                if revisione.punteggio is None
                else revisione.punteggio
            ),
        )
    return risultato
