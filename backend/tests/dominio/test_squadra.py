# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica la proiezione delle revisioni di una squadra."""

import mersenne_backend.dominio.squadra


def test_revisioni_squadra_accumulano_modifiche_su_parametri_diversi() -> None:
    """Le revisioni su parametri diversi conservano tutti i valori."""
    squadra = mersenne_backend.dominio.squadra.Squadra(
        id=1, num=1, nome="Originaria", ospite=False
    )
    revisioni = (
        mersenne_backend.dominio.squadra.RevisioneSquadra(
            id=10,
            squadra_id=1,
            num=2,
            nome="Prima",
            ospite=None,
            sequenza=1,
            revisione_precedente_id=None,
        ),
        mersenne_backend.dominio.squadra.RevisioneSquadra(
            id=11,
            squadra_id=1,
            num=None,
            nome="Seconda",
            ospite=True,
            sequenza=2,
            revisione_precedente_id=10,
        ),
    )

    risultato = mersenne_backend.dominio.squadra.proietta_squadra(
        squadra, revisioni
    )

    assert risultato.nome == "Seconda"
    assert risultato.num == 2
    assert risultato.ospite is True


def test_revisioni_squadra_accumulano_modifiche_sullo_stesso_parametro() -> (
    None
):
    """La revisione più recente dello stesso parametro prevale nella catena."""
    squadra = mersenne_backend.dominio.squadra.Squadra(
        id=1, num=1, nome="Originaria", ospite=False
    )
    revisioni = (
        mersenne_backend.dominio.squadra.RevisioneSquadra(
            id=10,
            squadra_id=1,
            num=1,
            nome="Prima",
            ospite=None,
            sequenza=1,
            revisione_precedente_id=None,
        ),
        mersenne_backend.dominio.squadra.RevisioneSquadra(
            id=11,
            squadra_id=1,
            num=2,
            nome=None,
            ospite=None,
            sequenza=2,
            revisione_precedente_id=10,
        ),
    )

    risultato = mersenne_backend.dominio.squadra.proietta_squadra(
        squadra, revisioni
    )

    assert risultato.num == 2
