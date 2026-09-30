# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Proiezione pura dei parametri storici di un problema."""

from __future__ import annotations

import dataclasses
import typing
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import mersenne_backend.dominio.consegna


@dataclasses.dataclass(frozen=True)
class ParametriProblema:
    """Parametri effettivi di un problema a un punto della cronologia."""

    nome: str
    risposta: int
    punteggio: int


@dataclasses.dataclass(frozen=True)
class RevisioneParametri:
    """Modifica parziale e ordinata dei parametri."""

    id: int
    nome: str | None
    risposta: int | None
    punteggio: int | None
    sequenza: int
    sostituisce_id: int | None = None


def proietta_parametri(
    parametri: ParametriProblema,
    revisioni: typing.Iterable[RevisioneParametri],
) -> ParametriProblema:
    """Applica le revisioni in ordine e restituisce i parametri effettivi."""
    risultato = parametri
    attive: dict[int, RevisioneParametri] = {}
    for revisione in sorted(revisioni, key=lambda evento: evento.sequenza):
        if revisione.sostituisce_id is not None:
            precedente = attive.pop(revisione.sostituisce_id, None)
            if precedente is not None:
                revisione = dataclasses.replace(
                    revisione,
                    nome=(
                        precedente.nome
                        if revisione.nome is None
                        else revisione.nome
                    ),
                    risposta=(
                        precedente.risposta
                        if revisione.risposta is None
                        else revisione.risposta
                    ),
                    punteggio=(
                        precedente.punteggio
                        if revisione.punteggio is None
                        else revisione.punteggio
                    ),
                )
        attive[revisione.id] = revisione
    for revisione in sorted(
        attive.values(), key=lambda evento: evento.sequenza
    ):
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


def ricalcola_correttezza(
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.ConsegnaEvento],
    parametri_iniziali: dict[int, ParametriProblema],
    revisioni: typing.Mapping[int, typing.Iterable[RevisioneParametri]],
) -> list[mersenne_backend.dominio.consegna.ConsegnaEvento]:
    """Ricalcola gli esiti usando i parametri validi a ogni sequenza."""
    risultato: list[mersenne_backend.dominio.consegna.ConsegnaEvento] = []
    for consegna in sorted(consegne, key=lambda evento: evento.sequenza):
        parametri = proietta_parametri(
            parametri_iniziali[consegna.problema_id],
            revisioni.get(consegna.problema_id, ()),
        )
        risultato.append(
            dataclasses.replace(
                consegna,
                corretta=consegna.risposta == parametri.risposta,
            )
        )
    return risultato
