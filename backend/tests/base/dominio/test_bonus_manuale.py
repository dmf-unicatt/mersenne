# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test della proiezione dei bonus manuali."""

import dataclasses
import datetime as dt

import pytest

import mersenne_backend.dominio.bonus_manuale


def test_revisione_bonus_puo_cambiare_squadra() -> None:
    """La revisione del bonus aggiorna la squadra senza mutare l'origine."""
    bonus = mersenne_backend.dominio.bonus_manuale.BonusManuale(
        id=1,
        squadra_id=1,
        punti=5,
        tempo_gara=dt.timedelta(seconds=1),
        sequenza=4,
    )
    revisione = mersenne_backend.dominio.bonus_manuale.RevisioneBonusManuale(
        id=2,
        bonus_id=1,
        tipo=mersenne_backend.dominio.bonus_manuale.TipoRevisioneBonusManuale.MODIFICA,
        squadra_id=2,
        punti=None,
        tempo_gara=None,
        sequenza=8,
        revisione_precedente_id=None,
    )

    risultato = mersenne_backend.dominio.bonus_manuale.proietta_bonus_manuali(
        [bonus], [revisione]
    )

    assert risultato[0].id == 1
    assert risultato[0].sequenza == 4
    assert risultato[0].squadra_id == 2
    assert bonus.squadra_id == 1


def test_revisione_bonus_non_collegabile_fallisce() -> None:
    """Una revisione non collegabile fallisce esplicitamente."""
    bonus = mersenne_backend.dominio.bonus_manuale.BonusManuale(
        id=1,
        squadra_id=2,
        punti=5,
        tempo_gara=dt.timedelta(seconds=1),
        sequenza=1,
    )
    revisione = mersenne_backend.dominio.bonus_manuale.RevisioneBonusManuale(
        id=1,
        bonus_id=1,
        tipo=mersenne_backend.dominio.bonus_manuale.TipoRevisioneBonusManuale.MODIFICA,
        punti=8,
        tempo_gara=None,
        sequenza=2,
        revisione_precedente_id=99,
    )
    with pytest.raises(ValueError, match=r"catena|collegabile"):
        mersenne_backend.dominio.bonus_manuale.proietta_bonus_manuali(
            [bonus], [revisione]
        )


def test_revisioni_bonus_accumulano_modifiche_su_parametri_diversi() -> None:
    """Le revisioni su parametri diversi conservano tutti i valori."""
    bonus = mersenne_backend.dominio.bonus_manuale.BonusManuale(
        id=1,
        squadra_id=2,
        punti=5,
        tempo_gara=dt.timedelta(seconds=1),
        sequenza=1,
    )
    revisione = mersenne_backend.dominio.bonus_manuale.RevisioneBonusManuale(
        id=2,
        bonus_id=1,
        tipo=mersenne_backend.dominio.bonus_manuale.TipoRevisioneBonusManuale.MODIFICA,
        punti=8,
        tempo_gara=dt.timedelta(seconds=2),
        sequenza=2,
        revisione_precedente_id=None,
    )

    risultato = mersenne_backend.dominio.bonus_manuale.proietta_bonus_manuali(
        [bonus], [revisione]
    )

    assert risultato == [
        mersenne_backend.dominio.bonus_manuale.BonusManuale(
            id=1,
            squadra_id=2,
            punti=8,
            tempo_gara=dt.timedelta(seconds=2),
            sequenza=1,
        )
    ]


def test_eliminazione_esclude_il_bonus() -> None:
    """Una revisione di eliminazione esclude il bonus dalla proiezione."""
    bonus = mersenne_backend.dominio.bonus_manuale.BonusManuale(
        id=1,
        squadra_id=2,
        punti=5,
        tempo_gara=dt.timedelta(seconds=1),
        sequenza=1,
    )
    revisione = mersenne_backend.dominio.bonus_manuale.RevisioneBonusManuale(
        id=2,
        bonus_id=1,
        tipo=mersenne_backend.dominio.bonus_manuale.TipoRevisioneBonusManuale.ELIMINAZIONE,
        punti=None,
        tempo_gara=None,
        sequenza=2,
        revisione_precedente_id=None,
    )

    assert (
        mersenne_backend.dominio.bonus_manuale.proietta_bonus_manuali(
            [bonus], [revisione]
        )
        == []
    )
    revisione_successiva = dataclasses.replace(
        revisione,
        id=3,
        tipo=mersenne_backend.dominio.bonus_manuale.TipoRevisioneBonusManuale.MODIFICA,
        punti=8,
        sequenza=3,
        revisione_precedente_id=1,
    )
    with pytest.raises(ValueError, match="eliminato"):
        mersenne_backend.dominio.bonus_manuale.proietta_bonus_manuali(
            [bonus], [revisione, revisione_successiva]
        )


def test_revisioni_bonus_accumulano_modifiche_sullo_stesso_parametro() -> None:
    """L'ultima revisione dello stesso campo prevale mantenendo la catena."""
    bonus = mersenne_backend.dominio.bonus_manuale.BonusManuale(
        id=1,
        squadra_id=2,
        punti=5,
        tempo_gara=dt.timedelta(seconds=1),
        sequenza=1,
    )
    revisioni = [
        mersenne_backend.dominio.bonus_manuale.RevisioneBonusManuale(
            id=1,
            bonus_id=1,
            tipo=mersenne_backend.dominio.bonus_manuale.TipoRevisioneBonusManuale.MODIFICA,
            punti=8,
            tempo_gara=None,
            sequenza=2,
            revisione_precedente_id=None,
        ),
        mersenne_backend.dominio.bonus_manuale.RevisioneBonusManuale(
            id=3,
            bonus_id=1,
            tipo=mersenne_backend.dominio.bonus_manuale.TipoRevisioneBonusManuale.MODIFICA,
            punti=11,
            tempo_gara=None,
            sequenza=3,
            revisione_precedente_id=1,
        ),
    ]

    risultato = mersenne_backend.dominio.bonus_manuale.proietta_bonus_manuali(
        [bonus], revisioni
    )

    assert risultato[0].punti == 11
    revisione_senza_predecessore = dataclasses.replace(
        revisioni[-1], id=4, sequenza=4, revisione_precedente_id=None
    )
    with pytest.raises(ValueError, match="catena"):
        mersenne_backend.dominio.bonus_manuale.proietta_bonus_manuali(
            [bonus], [*revisioni, revisione_senza_predecessore]
        )
