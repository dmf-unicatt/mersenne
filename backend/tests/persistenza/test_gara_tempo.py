# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica il tempo di gara derivato dalla persistenza."""

import datetime

import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara


def test_tempo_di_gara_derivato_da_inizio_e_sospensioni() -> None:
    """Il tempo esclude la sospensione memorizzata nella gara."""
    inizio = datetime.datetime(2026, 1, 1, 10, 0, tzinfo=datetime.UTC)
    gara = mersenne_backend.persistenza.gara.Gara(
        iniziata_il=inizio,
        sospensioni=[
            [
                (inizio + datetime.timedelta(minutes=10)).isoformat(),
                (inizio + datetime.timedelta(minutes=20)).isoformat(),
            ]
        ],
    )

    assert gara.tempo_di_gara(inizio + datetime.timedelta(minutes=30)) == (
        datetime.timedelta(minutes=20)
    )


def test_tempo_gara_della_consegna_conserva_i_millisecondi() -> None:
    """Il tempo persistito mantiene la precisione dei millisecondi."""
    consegna = mersenne_backend.persistenza.consegna.Consegna(
        tempo_gara_millisecondi=1234,
    )

    assert consegna.tempo_gara == datetime.timedelta(milliseconds=1234)
