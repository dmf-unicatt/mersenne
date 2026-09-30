# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test della proiezione dei parametri dei problemi."""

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
                nome=None,
                risposta=42,
                punteggio=None,
                sequenza=2,
            ),
            mersenne_backend.dominio.problema.RevisioneParametri(
                nome="Nuovo problema",
                risposta=None,
                punteggio=25,
                sequenza=3,
            ),
        ],
    )

    assert risultato == mersenne_backend.dominio.problema.ParametriProblema(
        nome="Nuovo problema",
        risposta=42,
        punteggio=25,
    )
