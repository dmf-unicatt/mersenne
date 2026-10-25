# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test della rappresentabilità dei vettori bonus."""

import datetime as dt

import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.gara
import mersenne_backend.dominio.punteggio
import mersenne_backend.dominio.squadra


def test_bonus_oltre_i_livelli_configurati_restituisce_zero() -> None:
    """Le risposte oltre il vettore configurato non ricevono bonus."""
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=squadra_id,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=squadra_id,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=squadra_id),
            sequenza=squadra_id,
        )
        for squadra_id in (1, 2, 3)
    ]
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(
            squadra_id, squadra_id, str(squadra_id), False
        )
        for squadra_id in (1, 2, 3)
    ]
    configurazione = mersenne_backend.dominio.gara.Gara(
        bonus_punti_per_ordine_risposte_corrette=(30,)
    )

    assert (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_risposta_corretta(
            configurazione, consegne, squadre, 1
        )
        == 30
    )
    assert (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_risposta_corretta(
            configurazione, consegne, squadre, 2
        )
        == 0
    )


def test_bonus_supporta_vettore_vuoto() -> None:
    """Un vettore vuoto disattiva il bonus per l'ordine."""
    consegna = mersenne_backend.dominio.consegna.Consegna(
        id=1,
        problema_id=1,
        risposta_consegnata=0,
        squadra_id=1,
        corretta=True,
        tempo_gara=dt.timedelta(seconds=1),
        sequenza=1,
    )

    assert (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_risposta_corretta(
            mersenne_backend.dominio.gara.Gara(
                bonus_punti_per_ordine_risposte_corrette=()
            ),
            [consegna],
            [mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)],
            1,
        )
        == 0
    )
