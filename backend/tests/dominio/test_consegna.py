# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test della proiezione pura delle consegne."""

import datetime

import mersenne_backend.dominio.consegna


def test_ultima_revisione_modifica_lo_stato() -> None:
    """Solo l'ultima modifica determina lo stato effettivo."""
    consegna = mersenne_backend.dominio.consegna.ConsegnaEvento(
        id=1,
        problema_id=1,
        risposta_consegnata=41,
        corretta=False,
        sequenza=1,
        tempo_gara=datetime.timedelta(minutes=10),
    )
    revisioni = [
        mersenne_backend.dominio.consegna.RevisioneEvento(
            consegna_id=1,
            tipo=mersenne_backend.dominio.consegna.TipoRevisioneConsegna.MODIFICA,
            risposta_consegnata=43,
            corretta=False,
            sequenza=3,
        ),
        mersenne_backend.dominio.consegna.RevisioneEvento(
            consegna_id=1,
            tipo=mersenne_backend.dominio.consegna.TipoRevisioneConsegna.MODIFICA,
            risposta_consegnata=42,
            corretta=True,
            sequenza=2,
        ),
    ]

    risultato = mersenne_backend.dominio.consegna.proietta_consegne(
        [consegna], revisioni
    )

    assert risultato == [
        mersenne_backend.dominio.consegna.ConsegnaEvento(
            id=1,
            problema_id=1,
            risposta_consegnata=43,
            corretta=False,
            sequenza=1,
            tempo_gara=datetime.timedelta(minutes=10),
        )
    ]


def test_eliminazione_esclude_la_consegna() -> None:
    """Una eliminazione produce una consegna non attiva."""
    consegna = mersenne_backend.dominio.consegna.ConsegnaEvento(
        id=1,
        problema_id=1,
        risposta_consegnata=42,
        corretta=True,
        sequenza=1,
        tempo_gara=datetime.timedelta(minutes=10),
    )
    revisione = mersenne_backend.dominio.consegna.RevisioneEvento(
        consegna_id=1,
        tipo=mersenne_backend.dominio.consegna.TipoRevisioneConsegna.ELIMINAZIONE,
        risposta_consegnata=None,
        corretta=None,
        sequenza=2,
    )

    assert (
        mersenne_backend.dominio.consegna.proietta_consegne(
            [consegna], [revisione]
        )
        == []
    )


def test_modifica_sostituisce_il_tempo_solo_se_indicato() -> None:
    """Una revisione conserva il tempo originale se non ne indica uno nuovo."""
    consegna = mersenne_backend.dominio.consegna.ConsegnaEvento(
        id=1,
        problema_id=1,
        risposta_consegnata=41,
        corretta=False,
        sequenza=1,
        tempo_gara=datetime.timedelta(minutes=10),
    )
    revisione = mersenne_backend.dominio.consegna.RevisioneEvento(
        consegna_id=1,
        tipo=mersenne_backend.dominio.consegna.TipoRevisioneConsegna.MODIFICA,
        risposta_consegnata=42,
        corretta=True,
        sequenza=2,
        tempo_gara=datetime.timedelta(minutes=5),
    )

    risultato = mersenne_backend.dominio.consegna.proietta_consegne(
        [consegna], [revisione]
    )

    assert risultato[0].tempo_gara == datetime.timedelta(minutes=5)


def test_proiezione_ordina_per_tempo_di_gara() -> None:
    """Il tempo prevale sulla sequenza tecnica nell'ordine degli eventi."""
    consegne = [
        mersenne_backend.dominio.consegna.ConsegnaEvento(
            id=1,
            problema_id=1,
            risposta_consegnata=41,
            corretta=False,
            sequenza=1,
            tempo_gara=datetime.timedelta(minutes=20),
        ),
        mersenne_backend.dominio.consegna.ConsegnaEvento(
            id=2,
            problema_id=1,
            risposta_consegnata=42,
            corretta=True,
            sequenza=2,
            tempo_gara=datetime.timedelta(minutes=10),
        ),
    ]

    risultato = mersenne_backend.dominio.consegna.proietta_consegne(
        consegne, []
    )

    assert [consegna.id for consegna in risultato] == [2, 1]
