# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica la configurazione del dominio della gara."""

import pytest

import mersenne_backend.dominio.gara


def test_configurazione_predefinita_della_disfida() -> None:
    """La configurazione predefinita riflette il regolamento della Disfida."""
    configurazione = mersenne_backend.dominio.gara.ConfigurazioneGara()

    assert configurazione.durata_secondi == 7200
    assert configurazione.durata_crescita_secondi == 6000
    assert configurazione.incremento_punti_problema_per_minuto == 1
    assert configurazione.deriva == 2
    assert configurazione.deriva_errate == 0


def test_configurazione_puo_cambiare() -> None:
    """I parametri possono essere modificati in casi eccezionali."""
    configurazione = mersenne_backend.dominio.gara.ConfigurazioneGara()

    configurazione.deriva = 3

    assert configurazione.deriva == 3


def test_configurazione_ammette_deriva_senza_limite() -> None:
    """Entrambe le derive possono non avere un limite."""
    configurazione = mersenne_backend.dominio.gara.ConfigurazioneGara(
        deriva=None,
        deriva_errate=None,
    )

    assert configurazione.deriva is None
    assert configurazione.deriva_errate is None


def test_configurazione_ammette_punti_iniziali_squadra() -> None:
    """La configurazione può fissare i punti iniziali della squadra."""
    configurazione = mersenne_backend.dominio.gara.ConfigurazioneGara(
        punti_iniziali_squadra=19
    )

    assert configurazione.punti_iniziali_squadra == 19


@pytest.mark.parametrize(
    "campo, valore",
    [
        ("durata_secondi", -1),
        ("durata_crescita_secondi", 7201),
        ("incremento_punti_problema_per_minuto", -1),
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


def test_configurazione_rifiuta_deriva_errate_negativa() -> None:
    """Una deriva delle risposte errate negativa non è ammissibile."""
    with pytest.raises(ValueError, match="deriva delle risposte errate"):
        mersenne_backend.dominio.gara.ConfigurazioneGara(deriva_errate=-1)
