# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica il calcolo del tempo effettivo di gara."""

import datetime as dt

import pytest

import mersenne_backend.dominio.tempo


def test_punto_replay_distingue_sequenza_istante_e_stato_corrente() -> None:
    """Il punto di replay distingue i tre modi di selezionare lo stato."""
    istante_inizio = dt.datetime(2026, 1, 1, 10, 0)
    sequenza = mersenne_backend.dominio.tempo.ReplayASequenza(7)
    istante = mersenne_backend.dominio.tempo.ReplayAIstante(istante_inizio)
    corrente = mersenne_backend.dominio.tempo.ReplayCorrente()

    assert isinstance(sequenza, mersenne_backend.dominio.tempo.ReplayASequenza)
    assert isinstance(istante, mersenne_backend.dominio.tempo.ReplayAIstante)
    assert isinstance(corrente, mersenne_backend.dominio.tempo.ReplayCorrente)


def test_decodifica_punto_replay() -> None:
    """La decodifica costruisce il cursore richiesto dall'endpoint."""
    corrente = mersenne_backend.dominio.tempo.decodifica_punto_replay(None)
    sequenza = mersenne_backend.dominio.tempo.decodifica_punto_replay(
        "sequenza:7"
    )
    istante = mersenne_backend.dominio.tempo.decodifica_punto_replay(
        "istante:2026-01-01T10:00:00+00:00"
    )

    assert isinstance(corrente, mersenne_backend.dominio.tempo.ReplayCorrente)
    assert isinstance(sequenza, mersenne_backend.dominio.tempo.ReplayASequenza)
    assert sequenza.sequenza_massima == 7
    assert isinstance(istante, mersenne_backend.dominio.tempo.ReplayAIstante)
    assert istante.istante == dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)


@pytest.mark.parametrize(
    "valore",
    (
        "senza-separatore",
        "sequenza:",
        "sequenza:non-intero",
        "sequenza:-1",
        "istante:non-istanza",
        "sconosciuto:7",
    ),
)
def test_decodifica_punto_replay_rifiuta_valori_non_validi(
    valore: str,
) -> None:
    """La decodifica rifiuta i cursori privi di una forma valida."""
    with pytest.raises(ValueError):
        mersenne_backend.dominio.tempo.decodifica_punto_replay(valore)


def test_gara_non_iniziata_non_ha_tempo_di_gara() -> None:
    """Una gara senza inizio non ha tempo effettivo."""
    istante_inizio = dt.datetime(2026, 1, 1, 10, 0)
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara()

    assert (
        mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
            cronologia, istante_inizio
        )
        is None
    )


def test_tempo_di_gara_senza_sospensioni() -> None:
    """Il tempo coincide con quello trascorso senza sospensioni."""
    istante_inizio = dt.datetime(2026, 1, 1, 10, 0)
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara(istante_inizio)

    assert mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        cronologia, istante_inizio + dt.timedelta(minutes=25)
    ) == dt.timedelta(minutes=25)


def test_tempo_di_gara_esclude_sospensione_conclusa() -> None:
    """Una sospensione conclusa non contribuisce al tempo effettivo."""
    istante_inizio = dt.datetime(2026, 1, 1, 10, 0)
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara(
        istante_inizio,
        (
            mersenne_backend.dominio.tempo.SospensioneGara(
                istante_inizio + dt.timedelta(minutes=10),
                istante_inizio + dt.timedelta(minutes=20),
            ),
        ),
    )

    assert mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        cronologia, istante_inizio + dt.timedelta(minutes=30)
    ) == dt.timedelta(minutes=20)


def test_tempo_di_gara_esclude_sospensione_attuale() -> None:
    """Una sospensione aperta interrompe il tempo effettivo."""
    istante_inizio = dt.datetime(2026, 1, 1, 10, 0)
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara(
        istante_inizio,
        (
            mersenne_backend.dominio.tempo.SospensioneGara(
                istante_inizio + dt.timedelta(minutes=10), None
            ),
        ),
    )

    assert mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        cronologia, istante_inizio + dt.timedelta(minutes=30)
    ) == dt.timedelta(minutes=10)


def test_cronologia_rifiuta_sospensioni_non_ordinate() -> None:
    """Le sospensioni devono essere ordinate per istante di inizio."""
    istante_inizio = dt.datetime(2026, 1, 1, 10, 0)
    with pytest.raises(ValueError, match="ordinate"):
        mersenne_backend.dominio.tempo.CronologiaGara(
            istante_inizio,
            (
                mersenne_backend.dominio.tempo.SospensioneGara(
                    istante_inizio + dt.timedelta(minutes=20),
                    istante_inizio + dt.timedelta(minutes=30),
                ),
                mersenne_backend.dominio.tempo.SospensioneGara(
                    istante_inizio + dt.timedelta(minutes=10),
                    istante_inizio + dt.timedelta(minutes=15),
                ),
            ),
        )


def test_cronologia_rifiuta_sospensione_conclusa_dopo_una_aperta() -> None:
    """Una sospensione aperta può essere soltanto l'ultima."""
    istante_inizio = dt.datetime(2026, 1, 1, 10, 0)
    with pytest.raises(ValueError, match="ultima sospensione"):
        mersenne_backend.dominio.tempo.CronologiaGara(
            istante_inizio,
            (
                mersenne_backend.dominio.tempo.SospensioneGara(
                    istante_inizio + dt.timedelta(minutes=10), None
                ),
                mersenne_backend.dominio.tempo.SospensioneGara(
                    istante_inizio + dt.timedelta(minutes=20),
                    istante_inizio + dt.timedelta(minutes=30),
                ),
            ),
        )


def test_cronologia_rifiuta_sospensione_inversa() -> None:
    """Una sospensione deve iniziare prima della propria fine."""
    istante_inizio = dt.datetime(2026, 1, 1, 10, 0)
    with pytest.raises(ValueError, match="iniziare prima"):
        mersenne_backend.dominio.tempo.CronologiaGara(
            istante_inizio,
            (
                mersenne_backend.dominio.tempo.SospensioneGara(
                    istante_inizio + dt.timedelta(minutes=20),
                    istante_inizio + dt.timedelta(minutes=10),
                ),
            ),
        )


def test_tempo_di_gara_prima_dell_inizio_non_esiste() -> None:
    """Prima dell'inizio il tempo di gara non è ancora disponibile."""
    istante_inizio = dt.datetime(2026, 1, 1, 10, 0)
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara(istante_inizio)

    assert (
        mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
            cronologia, istante_inizio - dt.timedelta(seconds=1)
        )
        is None
    )


def test_tempo_di_gara_ignora_sospensione_precedente_all_inizio() -> None:
    """Una sospensione conclusa prima dell'inizio non riduce il tempo."""
    istante_inizio = dt.datetime(2026, 1, 1, 10, 0)
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara(
        istante_inizio,
        (
            mersenne_backend.dominio.tempo.SospensioneGara(
                istante_inizio - dt.timedelta(minutes=20),
                istante_inizio - dt.timedelta(minutes=10),
            ),
        ),
    )

    assert mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        cronologia, istante_inizio + dt.timedelta(minutes=5)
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
