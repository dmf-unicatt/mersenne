# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Calcolo puro dello stato progressivo di un problema."""

import dataclasses
import typing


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
