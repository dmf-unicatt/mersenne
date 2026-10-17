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

    num: int
    nome: str
    risposta_corretta: int
    valore_iniziale: int


@dataclasses.dataclass(frozen=True)
class RevisioneParametri:
    """Modifica parziale e ordinata dei parametri."""

    id: int
    nome: str | None
    risposta_corretta: int | None
    valore_iniziale: int | None
    sequenza: int
    num: int | None = None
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
        attive.values(), key=lambda evento: evento.sequenza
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


def ricalcola_esiti(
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
                corretta=(
                    consegna.risposta_consegnata == parametri.risposta_corretta
                ),
            )
        )
    return risultato
