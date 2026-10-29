# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica il calcolo del tempo effettivo di gara."""

import datetime as dt

import pytest

import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.tempo


def test_punto_gara_rifiuta_valori_negativi() -> None:
    """Un punto di gara non può contenere valori negativi."""
    with pytest.raises(ValueError, match="sequenza"):
        mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=-1)
    with pytest.raises(ValueError, match="tempo"):
        mersenne_backend.dominio.punto_gara.PuntoGara(
            tempo=dt.timedelta(seconds=-1)
        )


def test_calcola_istante_da_tempo_di_gara_gestisce_sospensioni() -> None:
    """La conversione inversa del tempo aggiunge le sospensioni trascorse."""
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara(
        inizio,
        (
            mersenne_backend.dominio.tempo.SospensioneGara(
                inizio + dt.timedelta(minutes=10),
                inizio + dt.timedelta(minutes=20),
            ),
        ),
    )

    assert mersenne_backend.dominio.tempo.calcola_istante_da_tempo_di_gara(
        cronologia, dt.timedelta(minutes=5)
    ) == inizio + dt.timedelta(minutes=5)
    assert mersenne_backend.dominio.tempo.calcola_istante_da_tempo_di_gara(
        cronologia, dt.timedelta(minutes=15)
    ) == inizio + dt.timedelta(minutes=25)

    cronologia_sospesa = mersenne_backend.dominio.tempo.CronologiaGara(
        inizio,
        (
            mersenne_backend.dominio.tempo.SospensioneGara(
                inizio + dt.timedelta(minutes=10), None
            ),
        ),
    )
    assert mersenne_backend.dominio.tempo.calcola_istante_da_tempo_di_gara(
        cronologia_sospesa, dt.timedelta(minutes=15)
    ) == inizio + dt.timedelta(minutes=10)


def test_calcola_istante_da_tempo_rifiuta_input_non_valido() -> None:
    """La conversione inversa richiede una gara iniziata e un tempo valido."""
    with pytest.raises(ValueError, match="negativo"):
        mersenne_backend.dominio.tempo.calcola_istante_da_tempo_di_gara(
            mersenne_backend.dominio.tempo.CronologiaGara(
                dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
            ),
            dt.timedelta(seconds=-1),
        )
    with pytest.raises(ValueError, match="non iniziata"):
        mersenne_backend.dominio.tempo.calcola_istante_da_tempo_di_gara(
            mersenne_backend.dominio.tempo.CronologiaGara(), dt.timedelta()
        )


def test_punto_gara_accetta_sequenza_tempo_o_nessun_limite() -> None:
    """Il punto di gara può contenere sequenza, tempo oppure nessun limite."""
    sequenza = mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=7)
    tempo = mersenne_backend.dominio.punto_gara.PuntoGara(
        tempo=dt.timedelta(minutes=17, seconds=35, milliseconds=250)
    )
    corrente = mersenne_backend.dominio.punto_gara.PuntoGara()

    assert sequenza.sequenza == 7
    assert sequenza.tempo is None
    assert tempo.sequenza is None
    assert tempo.tempo == dt.timedelta(minutes=17, seconds=35, milliseconds=250)
    assert corrente.sequenza is None
    assert corrente.tempo is None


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


def test_tempo_di_gara_rispetta_i_confini_della_sospensione_aperta() -> None:
    """Il tempo resta fermo dall'inizio di una sospensione aperta."""
    istante_inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    inizio_sospensione = istante_inizio + dt.timedelta(minutes=10)
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara(
        istante_inizio,
        (
            mersenne_backend.dominio.tempo.SospensioneGara(
                inizio_sospensione, None
            ),
        ),
    )

    assert mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        cronologia, inizio_sospensione
    ) == dt.timedelta(minutes=10)
    assert mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        cronologia, inizio_sospensione + dt.timedelta(minutes=5)
    ) == dt.timedelta(minutes=10)


def test_conversione_inversa_al_confine_sceglie_la_ripresa() -> None:
    """Al confine di una pausa conclusa viene scelta la ripresa."""
    istante_inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    ripresa = istante_inizio + dt.timedelta(minutes=20)
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara(
        istante_inizio,
        (
            mersenne_backend.dominio.tempo.SospensioneGara(
                istante_inizio + dt.timedelta(minutes=10), ripresa
            ),
        ),
    )

    assert (
        mersenne_backend.dominio.tempo.calcola_istante_da_tempo_di_gara(
            cronologia, dt.timedelta(minutes=10)
        )
        == ripresa
    )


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


def test_numero_incrementi_temporali_fino_al_tempo_finale() -> None:
    """Gli incrementi temporali includono solo gli scatti entro il limite."""
    numero_incrementi = (
        mersenne_backend.dominio.tempo.calcola_numero_incrementi_temporali(
            dt.timedelta(),
            dt.timedelta(seconds=35),
            dt.timedelta(seconds=11),
        )
    )

    assert numero_incrementi == 3


@pytest.mark.parametrize(
    ("secondi", "incrementi_attesi"),
    ((59, 0), (60, 1), (61, 1)),
)
def test_numero_incrementi_temporali_include_l_estremo_finale(
    secondi: int, incrementi_attesi: int
) -> None:
    """L'incremento scatta al tempo esatto dell'intervallo."""
    assert (
        mersenne_backend.dominio.tempo.calcola_numero_incrementi_temporali(
            dt.timedelta(),
            dt.timedelta(seconds=secondi),
            dt.timedelta(seconds=60),
        )
        == incrementi_attesi
    )


def test_numero_incrementi_temporali_esclude_il_punto_iniziale() -> None:
    """Una proiezione ripresa da uno scatto non conta quello già applicato."""
    numero_incrementi = (
        mersenne_backend.dominio.tempo.calcola_numero_incrementi_temporali(
            dt.timedelta(seconds=22),
            dt.timedelta(seconds=35),
            dt.timedelta(seconds=11),
        )
    )

    assert numero_incrementi == 1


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
def test_numero_incrementi_temporali_rifiuta_intervalli_non_validi(
    tempo_iniziale: dt.timedelta,
    tempo_finale: dt.timedelta,
    intervallo: dt.timedelta,
    messaggio: str,
) -> None:
    """Gli incrementi temporali richiedono limiti e intervallo validi."""
    with pytest.raises(ValueError, match=messaggio):
        mersenne_backend.dominio.tempo.calcola_numero_incrementi_temporali(
            tempo_iniziale, tempo_finale, intervallo
        )
