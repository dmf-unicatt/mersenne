# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test della proiezione dei parametri dei problemi."""

import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.problema


def test_revisioni_parametri_parziali_sono_cumulative() -> None:
    """Le revisioni parziali si applicano senza perdere gli altri campi."""
    risultato = mersenne_backend.dominio.problema.proietta_parametri(
        mersenne_backend.dominio.problema.ParametriProblema(
            nome="Problema",
            risposta=41,
            punteggio=20,
        ),
        [
            mersenne_backend.dominio.problema.RevisioneParametri(
                id=1,
                nome=None,
                risposta=42,
                punteggio=None,
                sequenza=2,
            ),
            mersenne_backend.dominio.problema.RevisioneParametri(
                id=2,
                nome="Nuovo problema",
                risposta=None,
                punteggio=25,
                sequenza=3,
                sostituisce_id=1,
            ),
        ],
    )

    assert risultato == mersenne_backend.dominio.problema.ParametriProblema(
        nome="Nuovo problema",
        risposta=42,
        punteggio=25,
    )


def test_correttezza_usa_revisione_parametro_retroattiva() -> None:
    """Una revisione del parametro può correggere eventi precedenti."""
    consegne = [
        mersenne_backend.dominio.consegna.ConsegnaEvento(
            id=1,
            problema_id=1,
            risposta=42,
            giusta=False,
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.ConsegnaEvento(
            id=2,
            problema_id=1,
            risposta=42,
            giusta=False,
            sequenza=3,
        ),
    ]
    revisioni = {
        1: [
            mersenne_backend.dominio.problema.RevisioneParametri(
                id=1,
                nome=None,
                risposta=42,
                punteggio=None,
                sequenza=2,
            )
        ]
    }

    risultato = mersenne_backend.dominio.problema.ricalcola_correttezza(
        consegne,
        {1: mersenne_backend.dominio.problema.ParametriProblema("P", 41, 20)},
        revisioni,
    )

    assert [consegna.giusta for consegna in risultato] == [True, True]
