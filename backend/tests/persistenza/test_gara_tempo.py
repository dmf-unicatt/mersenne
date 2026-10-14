# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica il tempo di gara derivato dalla persistenza."""

import datetime as dt

import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara


def test_tempo_di_gara_derivato_da_inizio_e_sospensioni() -> None:
    """Il tempo esclude la sospensione memorizzata nella gara."""
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    gara = mersenne_backend.persistenza.gara.Gara(
        iniziata_il=inizio,
        sospensioni=[
            [
                (inizio + dt.timedelta(minutes=10)).isoformat(),
                (inizio + dt.timedelta(minutes=20)).isoformat(),
            ]
        ],
    )

    assert gara.tempo_di_gara(inizio + dt.timedelta(minutes=30)) == (
        dt.timedelta(minutes=20)
    )


def test_tempo_gara_della_consegna_conserva_i_millisecondi() -> None:
    """Il tempo persistito mantiene la precisione dei millisecondi."""
    consegna = mersenne_backend.persistenza.consegna.Consegna(
        tempo_gara_millisecondi=1234,
    )

    assert consegna.tempo_gara == dt.timedelta(milliseconds=1234)
