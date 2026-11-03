# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello di dominio delle consegne di una risposta."""

import dataclasses
import datetime as dt
import enum
import typing

import mersenne_backend.dominio.problema


@dataclasses.dataclass(frozen=True)
class Consegna:
    """Risposta registrata per una squadra e un problema."""

    id: int
    problema_id: int
    risposta_consegnata: int
    corretta: bool | None
    sequenza: int
    tempo_gara: dt.timedelta
    squadra_id: int


class TipoRevisioneConsegna(enum.StrEnum):
    """Tipo di revisione applicabile a una consegna."""

    MODIFICA = "modifica"
    ELIMINAZIONE = "eliminazione"


@dataclasses.dataclass(frozen=True)
class RevisioneConsegna:
    """Revisione immutabile di una consegna già registrata."""

    id: int
    consegna_id: int
    tipo: TipoRevisioneConsegna
    risposta_consegnata: int | None
    sequenza: int
    tempo_gara: dt.timedelta | None
    revisione_precedente_id: int | None


def proietta_consegne(
    consegne: typing.Iterable[Consegna],
    revisioni: typing.Iterable[RevisioneConsegna],
    problemi: typing.Iterable[mersenne_backend.dominio.problema.Problema],
) -> list[Consegna]:
    """Proietta le consegne attive e calcola i loro esiti."""
    problemi_elenco = list(problemi)
    consegne_per_id = {consegna.id: consegna for consegna in consegne}
    risultato: list[Consegna] = []
    for consegna in consegne_per_id.values():
        stati: dict[int, Consegna] = {consegna.id: consegna}
        attivo = consegna.id
        for revisione in sorted(
            (
                revisione
                for revisione in revisioni
                if revisione.consegna_id == consegna.id
            ),
            key=lambda revisione: revisione.sequenza,
        ):
            if revisione.revisione_precedente_id is not None:
                precedente = stati.get(revisione.revisione_precedente_id)
                if (
                    precedente is None
                    or revisione.revisione_precedente_id != attivo
                ):
                    continue
            else:
                precedente = stati[consegna.id]
            if revisione.tipo is TipoRevisioneConsegna.ELIMINAZIONE:
                stati.pop(attivo, None)
                attivo = revisione.id
                continue
            consegna_effettiva = dataclasses.replace(
                precedente,
                risposta_consegnata=(
                    precedente.risposta_consegnata
                    if revisione.risposta_consegnata is None
                    else revisione.risposta_consegnata
                ),
                tempo_gara=(
                    precedente.tempo_gara
                    if revisione.tempo_gara is None
                    else revisione.tempo_gara
                ),
            )
            stati.pop(attivo, None)
            stati[revisione.id] = consegna_effettiva
            attivo = revisione.id
        consegna_effettiva = stati.get(attivo)
        if consegna_effettiva is None:
            continue
        problema = next(
            (
                problema
                for problema in problemi_elenco
                if problema.id == consegna_effettiva.problema_id
            ),
            None,
        )
        if problema is None:
            continue
        risultato.append(
            dataclasses.replace(
                consegna_effettiva,
                corretta=(
                    consegna_effettiva.risposta_consegnata
                    == problema.risposta_corretta
                ),
            )
        )
    return sorted(
        risultato, key=lambda consegna: (consegna.tempo_gara, consegna.sequenza)
    )
