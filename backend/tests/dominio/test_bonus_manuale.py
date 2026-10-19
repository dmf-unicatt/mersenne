# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test della proiezione dei bonus manuali."""

import datetime as dt

import mersenne_backend.dominio.bonus_manuale


def test_ultima_revisione_modifica_punti_e_tempo() -> None:
    """La revisione più recente sostituisce i dati del bonus."""
    bonus = mersenne_backend.dominio.bonus_manuale.BonusManuale(
        id=1,
        squadra_id=2,
        punti=5,
        tempo_gara=dt.timedelta(seconds=1),
        sequenza=1,
    )
    revisione = mersenne_backend.dominio.bonus_manuale.RevisioneBonusManuale(
        bonus_id=1,
        tipo=mersenne_backend.dominio.bonus_manuale.TipoRevisioneBonusManuale.MODIFICA,
        punti=8,
        tempo_gara=dt.timedelta(seconds=2),
        sequenza=2,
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
        bonus_id=1,
        tipo=mersenne_backend.dominio.bonus_manuale.TipoRevisioneBonusManuale.ELIMINAZIONE,
        punti=None,
        tempo_gara=None,
        sequenza=2,
    )

    assert (
        mersenne_backend.dominio.bonus_manuale.proietta_bonus_manuali(
            [bonus], [revisione]
        )
        == []
    )
