# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello di dominio delle consegne di una risposta."""

import dataclasses
import enum
import typing

if typing.TYPE_CHECKING:
    import datetime as dt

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
    squadra_id: int | None = None
    problema_id: int | None = None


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
        stato_attivo: Consegna | None = consegna
        ultima_revisione_id: int | None = None
        eliminata = False
        for revisione in sorted(
            (
                revisione
                for revisione in revisioni
                if revisione.consegna_id == consegna.id
            ),
            key=lambda revisione: revisione.sequenza,
        ):
            if eliminata:
                raise ValueError(
                    "Una consegna eliminata non può essere revisionata"
                )
            if revisione.revisione_precedente_id is None:
                if ultima_revisione_id is not None:
                    raise ValueError(
                        "La revisione della consegna non segue la catena"
                    )
                precedente = consegna
            else:
                if revisione.revisione_precedente_id != ultima_revisione_id:
                    raise ValueError(
                        "La revisione della consegna non segue la catena"
                    )
                precedente = typing.cast("Consegna", stato_attivo)
            if revisione.tipo is TipoRevisioneConsegna.ELIMINAZIONE:
                stato_attivo = None
                ultima_revisione_id = revisione.id
                eliminata = True
                continue
            consegna_effettiva = dataclasses.replace(
                precedente,
                squadra_id=(
                    precedente.squadra_id
                    if revisione.squadra_id is None
                    else revisione.squadra_id
                ),
                problema_id=(
                    precedente.problema_id
                    if revisione.problema_id is None
                    else revisione.problema_id
                ),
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
            stato_attivo = consegna_effettiva
            ultima_revisione_id = revisione.id
        consegna_effettiva = stato_attivo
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
