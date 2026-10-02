# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test delle regole pure per il valore dei problemi."""

import datetime

import pytest

import mersenne_backend.dominio.gara
import mersenne_backend.dominio.punteggio


def test_crescita_temporale_si_arresta_prima_della_fine() -> None:
    """La crescita si ferma alla soglia temporale della gara."""
    configurazione = mersenne_backend.dominio.gara.ConfigurazioneGara(
        durata_secondi=7200,
        secondi_crescita=6000,
    )

    calcola_incremento = (
        mersenne_backend.dominio.punteggio.calcola_incremento_temporale_problema
    )
    incremento = calcola_incremento(
        configurazione,
        datetime.timedelta(minutes=40),
    )

    assert incremento == 20


def test_crescita_temporale_si_arresta_al_blocco_per_deriva() -> None:
    """La crescita si ferma al blocco determinato dalla deriva."""
    configurazione = mersenne_backend.dominio.gara.ConfigurazioneGara()

    calcola_incremento = (
        mersenne_backend.dominio.punteggio.calcola_incremento_temporale_problema
    )
    incremento = calcola_incremento(
        configurazione,
        datetime.timedelta(minutes=40),
        datetime.timedelta(minutes=15),
    )

    assert incremento == 15


def test_crescita_temporale_usa_i_punti_configurati() -> None:
    """La crescita usa il numero configurato di punti per minuto."""
    configurazione = mersenne_backend.dominio.gara.ConfigurazioneGara(
        incremento_punti_problema_per_minuto=3,
    )

    calcola_incremento = (
        mersenne_backend.dominio.punteggio.calcola_incremento_temporale_problema
    )
    incremento = calcola_incremento(
        configurazione,
        datetime.timedelta(minutes=4),
    )

    assert incremento == 12


@pytest.mark.parametrize(
    "tempo_gara",
    (datetime.timedelta(minutes=-1),),
)
def test_crescita_temporale_rifiuta_tempo_negativo(
    tempo_gara: datetime.timedelta,
) -> None:
    """Un tempo negativo non può entrare nel calcolo."""
    with pytest.raises(ValueError, match="non può essere negativo"):
        mersenne_backend.dominio.punteggio.calcola_incremento_temporale_problema(
            mersenne_backend.dominio.gara.ConfigurazioneGara(),
            tempo_gara,
        )
