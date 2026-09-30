# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica la configurazione del dominio della gara."""

import dataclasses
import typing

import pytest

import mersenne_backend.dominio.gara


def test_configurazione_predefinita_della_disfida() -> None:
    """La configurazione predefinita riflette il regolamento della Disfida."""
    configurazione = mersenne_backend.dominio.gara.ConfigurazioneGara()

    assert configurazione.durata_secondi == 7200
    assert configurazione.secondi_crescita == 6000
    assert configurazione.punti_iniziali_problema == 20
    assert configurazione.deriva == 2


def test_configurazione_immutabile() -> None:
    """Una configurazione non può cambiare durante il calcolo della gara."""
    configurazione = mersenne_backend.dominio.gara.ConfigurazioneGara()

    with pytest.raises(dataclasses.FrozenInstanceError):
        typing.cast("typing.Any", configurazione).deriva = 3


@pytest.mark.parametrize(
    "campo, valore",
    [
        ("durata_secondi", -1),
        ("secondi_crescita", 7201),
        ("deriva", 0),
        ("moltiplicatore_jolly", 0),
    ],
)
def test_configurazione_rifiuta_valori_non_validi(
    campo: str,
    valore: int,
) -> None:
    """I parametri incompatibili con il dominio vengono rifiutati."""
    with pytest.raises(ValueError):
        mersenne_backend.dominio.gara.ConfigurazioneGara(**{campo: valore})
