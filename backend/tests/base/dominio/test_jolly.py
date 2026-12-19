# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test della proiezione dei jolly."""

import dataclasses
import datetime as dt

import pytest

import mersenne_backend.dominio.jolly


def test_revisione_jolly_puo_cambiare_squadra_e_problema() -> None:
    """Una revisione del jolly aggiorna entrambe le risorse effettive."""
    jolly = mersenne_backend.dominio.jolly.Jolly(
        id=1,
        squadra_id=1,
        problema_id=1,
        tempo_gara=dt.timedelta(seconds=1),
        sequenza=4,
    )
    revisione = mersenne_backend.dominio.jolly.RevisioneJolly(
        id=2,
        jolly_id=1,
        tipo=mersenne_backend.dominio.jolly.TipoRevisioneJolly.MODIFICA,
        squadra_id=2,
        problema_id=3,
        tempo_gara=None,
        sequenza=8,
        revisione_precedente_id=None,
    )

    risultato = mersenne_backend.dominio.jolly.proietta_jolly(
        [jolly], [revisione]
    )

    assert risultato[0].id == 1
    assert risultato[0].sequenza == 4
    assert risultato[0].squadra_id == 2
    assert risultato[0].problema_id == 3


def test_revisione_jolly_non_collegabile_fallisce() -> None:
    """Una revisione non collegabile fallisce esplicitamente."""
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
    with pytest.raises(ValueError, match=r"catena|collegabile"):
        mersenne_backend.dominio.jolly.proietta_jolly([jolly], [revisione])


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
    revisione_successiva = dataclasses.replace(
        revisione,
        id=3,
        tipo=mersenne_backend.dominio.jolly.TipoRevisioneJolly.MODIFICA,
        problema_id=2,
        sequenza=3,
        revisione_precedente_id=2,
    )
    with pytest.raises(ValueError, match="eliminato"):
        mersenne_backend.dominio.jolly.proietta_jolly(
            [jolly], [revisione, revisione_successiva]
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
            id=1,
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
            revisione_precedente_id=1,
        ),
    ]

    risultato = mersenne_backend.dominio.jolly.proietta_jolly(
        [jolly], revisioni
    )

    assert risultato[0].problema_id == 3
    revisione_senza_predecessore = dataclasses.replace(
        revisioni[-1], id=4, sequenza=4, revisione_precedente_id=None
    )
    with pytest.raises(ValueError, match="catena"):
        mersenne_backend.dominio.jolly.proietta_jolly(
            [jolly], [*revisioni, revisione_senza_predecessore]
        )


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
