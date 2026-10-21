# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica il calcolo del tempo effettivo di gara."""

import datetime as dt

import pytest

import mersenne_backend.dominio.tempo

ISTANTE_INIZIO = dt.datetime(2026, 1, 1, 10, 0)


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
        cronologia, ISTANTE_INIZIO + dt.timedelta(minutes=25)
    ) == dt.timedelta(minutes=25)


def test_tempo_di_gara_esclude_sospensione_conclusa() -> None:
    """Una sospensione conclusa non contribuisce al tempo effettivo."""
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara(
        ISTANTE_INIZIO,
        (
            mersenne_backend.dominio.tempo.SospensioneGara(
                ISTANTE_INIZIO + dt.timedelta(minutes=10),
                ISTANTE_INIZIO + dt.timedelta(minutes=20),
            ),
        ),
    )

    assert mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        cronologia, ISTANTE_INIZIO + dt.timedelta(minutes=30)
    ) == dt.timedelta(minutes=20)


def test_tempo_di_gara_esclude_sospensione_attuale() -> None:
    """Una sospensione aperta interrompe il tempo effettivo."""
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara(
        ISTANTE_INIZIO,
        (
            mersenne_backend.dominio.tempo.SospensioneGara(
                ISTANTE_INIZIO + dt.timedelta(minutes=10), None
            ),
        ),
    )

    assert mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        cronologia, ISTANTE_INIZIO + dt.timedelta(minutes=30)
    ) == dt.timedelta(minutes=10)


def test_cronologia_rifiuta_sospensioni_non_ordinate() -> None:
    """Le sospensioni devono essere ordinate per istante di inizio."""
    with pytest.raises(ValueError, match="ordinate"):
        mersenne_backend.dominio.tempo.CronologiaGara(
            ISTANTE_INIZIO,
            (
                mersenne_backend.dominio.tempo.SospensioneGara(
                    ISTANTE_INIZIO + dt.timedelta(minutes=20),
                    ISTANTE_INIZIO + dt.timedelta(minutes=30),
                ),
                mersenne_backend.dominio.tempo.SospensioneGara(
                    ISTANTE_INIZIO + dt.timedelta(minutes=10),
                    ISTANTE_INIZIO + dt.timedelta(minutes=15),
                ),
            ),
        )


def test_cronologia_rifiuta_sospensione_conclusa_dopo_una_aperta() -> None:
    """Una sospensione aperta può essere soltanto l'ultima."""
    with pytest.raises(ValueError, match="ultima sospensione"):
        mersenne_backend.dominio.tempo.CronologiaGara(
            ISTANTE_INIZIO,
            (
                mersenne_backend.dominio.tempo.SospensioneGara(
                    ISTANTE_INIZIO + dt.timedelta(minutes=10), None
                ),
                mersenne_backend.dominio.tempo.SospensioneGara(
                    ISTANTE_INIZIO + dt.timedelta(minutes=20),
                    ISTANTE_INIZIO + dt.timedelta(minutes=30),
                ),
            ),
        )


def test_cronologia_rifiuta_sospensione_inversa() -> None:
    """Una sospensione deve iniziare prima della propria fine."""
    with pytest.raises(ValueError, match="iniziare prima"):
        mersenne_backend.dominio.tempo.CronologiaGara(
            ISTANTE_INIZIO,
            (
                mersenne_backend.dominio.tempo.SospensioneGara(
                    ISTANTE_INIZIO + dt.timedelta(minutes=20),
                    ISTANTE_INIZIO + dt.timedelta(minutes=10),
                ),
            ),
        )


def test_tempo_di_gara_prima_dell_inizio_non_esiste() -> None:
    """Prima dell'inizio il tempo di gara non è ancora disponibile."""
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara(ISTANTE_INIZIO)

    assert (
        mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
            cronologia, ISTANTE_INIZIO - dt.timedelta(seconds=1)
        )
        is None
    )


def test_tempo_di_gara_ignora_sospensione_precedente_all_inizio() -> None:
    """Una sospensione conclusa prima dell'inizio non riduce il tempo."""
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara(
        ISTANTE_INIZIO,
        (
            mersenne_backend.dominio.tempo.SospensioneGara(
                ISTANTE_INIZIO - dt.timedelta(minutes=20),
                ISTANTE_INIZIO - dt.timedelta(minutes=10),
            ),
        ),
    )

    assert mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        cronologia, ISTANTE_INIZIO + dt.timedelta(minutes=5)
    ) == dt.timedelta(minutes=5)


def test_eventi_temporali_generati_fino_al_tempo_finale() -> None:
    """Gli eventi temporali includono solo gli scatti entro il limite."""
    eventi = mersenne_backend.dominio.tempo.genera_eventi_temporali(
        dt.timedelta(seconds=0),
        dt.timedelta(seconds=35),
        dt.timedelta(seconds=11),
    )

    assert [evento.tempo_gara for evento in eventi] == [
        dt.timedelta(seconds=11),
        dt.timedelta(seconds=22),
        dt.timedelta(seconds=33),
    ]


def test_eventi_temporali_non_ripetono_lo_scatto_iniziale() -> None:
    """Un replay ripreso da uno scatto non rigenera quello già applicato."""
    eventi = mersenne_backend.dominio.tempo.genera_eventi_temporali(
        dt.timedelta(seconds=22),
        dt.timedelta(seconds=35),
        dt.timedelta(seconds=11),
    )

    assert [evento.tempo_gara for evento in eventi] == [
        dt.timedelta(seconds=33),
    ]


@pytest.mark.parametrize(
    ("tempo_iniziale", "tempo_finale", "intervallo", "messaggio"),
    (
        (
            dt.timedelta(seconds=-1),
            dt.timedelta(seconds=10),
            dt.timedelta(seconds=1),
            "iniziale",
        ),
        (
            dt.timedelta(seconds=10),
            dt.timedelta(seconds=9),
            dt.timedelta(seconds=1),
            "finale",
        ),
        (
            dt.timedelta(),
            dt.timedelta(seconds=10),
            dt.timedelta(),
            "positivo",
        ),
    ),
)
def test_eventi_temporali_rifiutano_intervalli_non_validi(
    tempo_iniziale: dt.timedelta,
    tempo_finale: dt.timedelta,
    intervallo: dt.timedelta,
    messaggio: str,
) -> None:
    """Gli eventi temporali richiedono limiti e intervallo validi."""
    with pytest.raises(ValueError, match=messaggio):
        mersenne_backend.dominio.tempo.genera_eventi_temporali(
            tempo_iniziale, tempo_finale, intervallo
        )
