# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test della proiezione dei jolly."""

import datetime as dt

import mersenne_backend.dominio.jolly


def test_revisione_jolly_non_collegabile_viene_ignorata() -> None:
    """Una revisione che non segue la catena attiva viene ignorata."""
    jolly = mersenne_backend.dominio.jolly.Jolly(
        id=1,
        squadra_id=1,
        problema_id=1,
        tempo_gara=dt.timedelta(seconds=1),
        sequenza=1,
    )
    revisione = mersenne_backend.dominio.jolly.RevisioneJolly(
        id=2,
        jolly_id=1,
        tipo=mersenne_backend.dominio.jolly.TipoRevisioneJolly.MODIFICA,
        problema_id=2,
        tempo_gara=None,
        sequenza=2,
        revisione_precedente_id=99,
    )
    assert mersenne_backend.dominio.jolly.proietta_jolly(
        [jolly], [revisione]
    ) == [jolly]


def test_eliminazione_jolly_esclude_il_jolly() -> None:
    """Una revisione di eliminazione esclude il jolly dalla proiezione."""
    jolly = mersenne_backend.dominio.jolly.Jolly(
        id=1,
        squadra_id=1,
        problema_id=1,
        tempo_gara=dt.timedelta(seconds=1),
        sequenza=1,
    )
    revisione = mersenne_backend.dominio.jolly.RevisioneJolly(
        id=2,
        jolly_id=1,
        tipo=mersenne_backend.dominio.jolly.TipoRevisioneJolly.ELIMINAZIONE,
        problema_id=None,
        tempo_gara=None,
        sequenza=2,
        revisione_precedente_id=None,
    )
    assert (
        mersenne_backend.dominio.jolly.proietta_jolly([jolly], [revisione])
        == []
    )


def test_revisioni_jolly_accumulano_modifiche_sullo_stesso_parametro() -> None:
    """La revisione più recente del problema scelto prevale nella catena."""
    jolly = mersenne_backend.dominio.jolly.Jolly(
        id=1,
        squadra_id=1,
        problema_id=1,
        tempo_gara=dt.timedelta(seconds=10),
        sequenza=1,
    )
    revisioni = [
        mersenne_backend.dominio.jolly.RevisioneJolly(
            id=2,
            jolly_id=1,
            tipo=mersenne_backend.dominio.jolly.TipoRevisioneJolly.MODIFICA,
            problema_id=2,
            tempo_gara=None,
            sequenza=2,
            revisione_precedente_id=None,
        ),
        mersenne_backend.dominio.jolly.RevisioneJolly(
            id=3,
            jolly_id=1,
            tipo=mersenne_backend.dominio.jolly.TipoRevisioneJolly.MODIFICA,
            problema_id=3,
            tempo_gara=None,
            sequenza=3,
            revisione_precedente_id=2,
        ),
    ]

    risultato = mersenne_backend.dominio.jolly.proietta_jolly(
        [jolly], revisioni
    )

    assert risultato[0].problema_id == 3


def test_revisione_jolly_accumula_problema_e_tempo() -> None:
    """Una revisione successiva conserva la modifica del problema precedente."""
    jolly = mersenne_backend.dominio.jolly.Jolly(
        id=1,
        squadra_id=1,
        problema_id=1,
        tempo_gara=dt.timedelta(seconds=10),
        sequenza=1,
    )
    revisioni = [
        mersenne_backend.dominio.jolly.RevisioneJolly(
            id=2,
            jolly_id=1,
            tipo=mersenne_backend.dominio.jolly.TipoRevisioneJolly.MODIFICA,
            problema_id=2,
            tempo_gara=None,
            sequenza=2,
            revisione_precedente_id=None,
        ),
        mersenne_backend.dominio.jolly.RevisioneJolly(
            id=3,
            jolly_id=1,
            tipo=mersenne_backend.dominio.jolly.TipoRevisioneJolly.MODIFICA,
            problema_id=None,
            tempo_gara=dt.timedelta(seconds=20),
            sequenza=3,
            revisione_precedente_id=2,
        ),
    ]

    risultato = mersenne_backend.dominio.jolly.proietta_jolly(
        [jolly], revisioni
    )

    assert risultato[0].problema_id == 2
    assert risultato[0].tempo_gara == dt.timedelta(seconds=20)
