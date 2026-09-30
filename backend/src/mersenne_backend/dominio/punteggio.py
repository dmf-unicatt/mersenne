# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Calcolo puro dello stato progressivo di un problema."""

from __future__ import annotations

import dataclasses
import typing
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import mersenne_backend.dominio.consegna


@dataclasses.dataclass(frozen=True)
class EventoRispostaProblema:
    """Risposta di una squadra a un problema nella cronologia della gara."""

    squadra_id: int
    giusta: bool
    ospite: bool
    sequenza: int


@dataclasses.dataclass(frozen=True)
class ContatoriProblema:
    """Contatori derivati dalle risposte non ospiti di un problema."""

    risposte_corrette: int = 0
    risposte_sbagliate: int = 0


def calcola_contatori_problema(
    eventi: typing.Iterable[EventoRispostaProblema],
) -> ContatoriProblema:
    """Calcola i contatori riproducendo gli eventi nel loro ordine effettivo.

    Una squadra contribuisce con i propri errori fino alla prima risposta
    corretta. Le risposte ospiti non modificano i contatori della gara.
    """
    squadre_risolte: set[int] = set()
    corrette = 0
    sbagliate = 0
    for evento in sorted(eventi, key=lambda evento: evento.sequenza):
        if evento.ospite or evento.squadra_id in squadre_risolte:
            continue
        if evento.giusta:
            corrette += 1
            squadre_risolte.add(evento.squadra_id)
        else:
            sbagliate += 1
    return ContatoriProblema(
        risposte_corrette=corrette,
        risposte_sbagliate=sbagliate,
    )


def calcola_contatori_da_consegne(
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.ConsegnaEvento],
    problema_id: int,
) -> ContatoriProblema:
    """Calcola i contatori filtrando le consegne di un problema."""
    eventi = (
        EventoRispostaProblema(
            squadra_id=consegna.squadra_id,
            giusta=consegna.giusta,
            ospite=consegna.ospite,
            sequenza=consegna.sequenza,
        )
        for consegna in consegne
        if consegna.problema_id == problema_id
    )
    return calcola_contatori_problema(eventi)
