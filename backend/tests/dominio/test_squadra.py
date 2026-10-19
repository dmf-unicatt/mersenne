# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica la proiezione delle revisioni di una squadra."""

import mersenne_backend.dominio.squadra


def test_proiezione_squadra_sostituisce_la_revisione_precedente() -> None:
    """Una revisione sostitutiva rimuove quella che sostituisce."""
    squadra = mersenne_backend.dominio.squadra.Squadra(
        id=1, num=1, nome="Originaria", ospite=False
    )
    revisioni = (
        mersenne_backend.dominio.squadra.RevisioneSquadra(
            id=10,
            squadra_id=1,
            num=1,
            nome="Prima",
            ospite=False,
            sequenza=1,
            sostituisce_id=None,
        ),
        mersenne_backend.dominio.squadra.RevisioneSquadra(
            id=11,
            squadra_id=1,
            num=1,
            nome="Seconda",
            ospite=False,
            sequenza=2,
            sostituisce_id=10,
        ),
    )

    risultato = mersenne_backend.dominio.squadra.proietta_squadra(
        squadra, revisioni
    )

    assert risultato.nome == "Seconda"
