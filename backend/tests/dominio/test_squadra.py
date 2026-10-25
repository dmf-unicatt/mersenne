# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica la proiezione delle revisioni di una squadra."""

import mersenne_backend.dominio.squadra


def test_revisione_squadra_non_collegabile_viene_ignorata() -> None:
    """Una revisione che non segue la catena attiva viene ignorata."""
    squadra = mersenne_backend.dominio.squadra.Squadra(
        id=1, num=1, nome="Originaria", ospite=False
    )
    revisione = mersenne_backend.dominio.squadra.RevisioneSquadra(
        id=2,
        squadra_id=1,
        num=2,
        nome=None,
        ospite=None,
        sequenza=2,
        revisione_precedente_id=99,
    )
    assert (
        mersenne_backend.dominio.squadra.proietta_squadra(squadra, [revisione])
        == squadra
    )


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


def test_proiezione_squadre_ordina_le_squadre_effettive() -> None:
    """La proiezione multipla ordina le squadre per numero."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(
            id=2, num=2, nome="Due", ospite=False
        ),
        mersenne_backend.dominio.squadra.Squadra(
            id=1, num=1, nome="Uno", ospite=False
        ),
    ]
    assert [
        squadra.id
        for squadra in mersenne_backend.dominio.squadra.proietta_squadre(
            squadre, []
        )
    ] == [
        1,
        2,
    ]
