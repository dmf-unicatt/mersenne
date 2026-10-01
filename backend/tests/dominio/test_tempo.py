# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica il calcolo del tempo effettivo di gara."""

import datetime

import pytest

import mersenne_backend.dominio.tempo

ISTANTE_INIZIO = datetime.datetime(2026, 1, 1, 10, 0)


def test_gara_non_iniziata_non_ha_tempo_di_gara() -> None:
    """Una gara senza inizio non ha tempo effettivo."""
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara()

    assert (
        mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
            cronologia, ISTANTE_INIZIO
        )
        is None
    )


def test_tempo_di_gara_senza_sospensioni() -> None:
    """Il tempo coincide con quello trascorso senza sospensioni."""
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara(ISTANTE_INIZIO)

    assert mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        cronologia, ISTANTE_INIZIO + datetime.timedelta(minutes=25)
    ) == datetime.timedelta(minutes=25)


def test_tempo_di_gara_esclude_sospensione_conclusa() -> None:
    """Una sospensione conclusa non contribuisce al tempo effettivo."""
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara(
        ISTANTE_INIZIO,
        (
            mersenne_backend.dominio.tempo.SospensioneGara(
                ISTANTE_INIZIO + datetime.timedelta(minutes=10),
                ISTANTE_INIZIO + datetime.timedelta(minutes=20),
            ),
        ),
    )

    assert mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        cronologia, ISTANTE_INIZIO + datetime.timedelta(minutes=30)
    ) == datetime.timedelta(minutes=20)


def test_tempo_di_gara_esclude_sospensione_attuale() -> None:
    """Una sospensione aperta interrompe il tempo effettivo."""
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara(
        ISTANTE_INIZIO,
        (
            mersenne_backend.dominio.tempo.SospensioneGara(
                ISTANTE_INIZIO + datetime.timedelta(minutes=10), None
            ),
        ),
    )

    assert mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        cronologia, ISTANTE_INIZIO + datetime.timedelta(minutes=30)
    ) == datetime.timedelta(minutes=10)


def test_cronologia_rifiuta_sospensioni_non_ordinate() -> None:
    """Le sospensioni devono essere ordinate per istante di inizio."""
    with pytest.raises(ValueError, match="ordinate"):
        mersenne_backend.dominio.tempo.CronologiaGara(
            ISTANTE_INIZIO,
            (
                mersenne_backend.dominio.tempo.SospensioneGara(
                    ISTANTE_INIZIO + datetime.timedelta(minutes=20),
                    ISTANTE_INIZIO + datetime.timedelta(minutes=30),
                ),
                mersenne_backend.dominio.tempo.SospensioneGara(
                    ISTANTE_INIZIO + datetime.timedelta(minutes=10),
                    ISTANTE_INIZIO + datetime.timedelta(minutes=15),
                ),
            ),
        )
