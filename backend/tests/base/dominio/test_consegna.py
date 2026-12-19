# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test della proiezione pura delle consegne."""

import dataclasses
import datetime as dt

import pytest

import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.problema


def test_revisione_consegna_puo_cambiare_squadra_e_problema() -> None:
    """La revisione conserva identità e sequenza della consegna originaria."""
    consegna = mersenne_backend.dominio.consegna.Consegna(
        id=1,
        squadra_id=1,
        problema_id=1,
        risposta_consegnata=7,
        corretta=False,
        sequenza=10,
        tempo_gara=dt.timedelta(seconds=5),
    )
    problemi = [
        mersenne_backend.dominio.problema.Problema(
            id=1, num=1, nome="Uno", risposta_corretta=8, valore_iniziale=10
        ),
        mersenne_backend.dominio.problema.Problema(
            id=2, num=2, nome="Due", risposta_corretta=7, valore_iniziale=20
        ),
    ]
    revisione = mersenne_backend.dominio.consegna.RevisioneConsegna(
        id=11,
        consegna_id=1,
        tipo=mersenne_backend.dominio.consegna.TipoRevisioneConsegna.MODIFICA,
        squadra_id=2,
        problema_id=2,
        risposta_consegnata=None,
        sequenza=20,
        tempo_gara=None,
        revisione_precedente_id=None,
    )

    risultato = mersenne_backend.dominio.consegna.proietta_consegne(
        [consegna], [revisione], problemi
    )

    assert risultato[0].id == 1
    assert risultato[0].sequenza == 10
    assert risultato[0].squadra_id == 2
    assert risultato[0].problema_id == 2
    assert risultato[0].corretta is True


def test_consegna_di_problema_eliminato_viene_esclusa() -> None:
    """Una consegna senza problema attivo non entra nella proiezione."""
    consegna = mersenne_backend.dominio.consegna.Consegna(
        id=1,
        squadra_id=1,
        problema_id=1,
        risposta_consegnata=42,
        corretta=False,
        sequenza=1,
        tempo_gara=dt.timedelta(minutes=1),
    )
    assert (
        mersenne_backend.dominio.consegna.proietta_consegne([consegna], [], [])
        == []
    )


def test_revisione_consegna_non_collegabile_fallisce() -> None:
    """Una revisione non collegabile fallisce esplicitamente."""
    consegna = mersenne_backend.dominio.consegna.Consegna(
        id=1,
        squadra_id=1,
        problema_id=1,
        risposta_consegnata=41,
        corretta=False,
        sequenza=1,
        tempo_gara=dt.timedelta(minutes=1),
    )
    revisione = mersenne_backend.dominio.consegna.RevisioneConsegna(
        id=2,
        consegna_id=1,
        tipo=mersenne_backend.dominio.consegna.TipoRevisioneConsegna.MODIFICA,
        risposta_consegnata=42,
        sequenza=2,
        tempo_gara=None,
        revisione_precedente_id=99,
    )
    with pytest.raises(ValueError, match=r"catena|collegabile"):
        mersenne_backend.dominio.consegna.proietta_consegne(
            [consegna],
            [revisione],
            [
                mersenne_backend.dominio.problema.Problema(
                    id=1,
                    num=1,
                    nome="Problema",
                    risposta_corretta=42,
                    valore_iniziale=20,
                )
            ],
        )


def test_revisioni_consegna_accumulano_modifiche_sullo_stesso_parametro() -> (
    None
):
    """La revisione più recente dello stesso parametro prevale nella catena."""
    consegna = mersenne_backend.dominio.consegna.Consegna(
        squadra_id=1,
        id=1,
        problema_id=1,
        risposta_consegnata=41,
        corretta=False,
        sequenza=1,
        tempo_gara=dt.timedelta(minutes=10),
    )
    revisioni = [
        mersenne_backend.dominio.consegna.RevisioneConsegna(
            id=3,
            consegna_id=1,
            tipo=mersenne_backend.dominio.consegna.TipoRevisioneConsegna.MODIFICA,
            risposta_consegnata=43,
            sequenza=3,
            tempo_gara=None,
            revisione_precedente_id=1,
        ),
        mersenne_backend.dominio.consegna.RevisioneConsegna(
            id=1,
            consegna_id=1,
            tipo=mersenne_backend.dominio.consegna.TipoRevisioneConsegna.MODIFICA,
            risposta_consegnata=42,
            sequenza=2,
            tempo_gara=None,
            revisione_precedente_id=None,
        ),
    ]

    risultato = mersenne_backend.dominio.consegna.proietta_consegne(
        [consegna],
        revisioni,
        [
            mersenne_backend.dominio.problema.Problema(
                id=1,
                num=1,
                nome="Problema",
                risposta_corretta=42,
                valore_iniziale=20,
            )
        ],
    )

    assert risultato == [
        mersenne_backend.dominio.consegna.Consegna(
            squadra_id=1,
            id=1,
            problema_id=1,
            risposta_consegnata=43,
            corretta=False,
            sequenza=1,
            tempo_gara=dt.timedelta(minutes=10),
        )
    ]
    revisione_senza_predecessore = dataclasses.replace(
        revisioni[0], id=4, sequenza=4, revisione_precedente_id=None
    )
    with pytest.raises(ValueError, match="catena"):
        mersenne_backend.dominio.consegna.proietta_consegne(
            [consegna],
            [*revisioni, revisione_senza_predecessore],
            [
                mersenne_backend.dominio.problema.Problema(
                    id=1,
                    num=1,
                    nome="Problema",
                    risposta_corretta=42,
                    valore_iniziale=20,
                )
            ],
        )


def test_eliminazione_esclude_la_consegna() -> None:
    """Una eliminazione produce una consegna non attiva."""
    consegna = mersenne_backend.dominio.consegna.Consegna(
        squadra_id=1,
        id=1,
        problema_id=1,
        risposta_consegnata=42,
        corretta=True,
        sequenza=1,
        tempo_gara=dt.timedelta(minutes=10),
    )
    revisione = mersenne_backend.dominio.consegna.RevisioneConsegna(
        id=2,
        consegna_id=1,
        tipo=mersenne_backend.dominio.consegna.TipoRevisioneConsegna.ELIMINAZIONE,
        risposta_consegnata=None,
        sequenza=2,
        tempo_gara=None,
        revisione_precedente_id=None,
    )

    assert (
        mersenne_backend.dominio.consegna.proietta_consegne(
            [consegna],
            [revisione],
            [
                mersenne_backend.dominio.problema.Problema(
                    id=1,
                    num=1,
                    nome="Problema",
                    risposta_corretta=42,
                    valore_iniziale=20,
                )
            ],
        )
        == []
    )
    revisione_successiva = dataclasses.replace(
        revisione,
        id=3,
        tipo=mersenne_backend.dominio.consegna.TipoRevisioneConsegna.MODIFICA,
        risposta_consegnata=43,
        sequenza=3,
        revisione_precedente_id=2,
    )
    with pytest.raises(ValueError, match="eliminata"):
        mersenne_backend.dominio.consegna.proietta_consegne(
            [consegna],
            [revisione, revisione_successiva],
            [
                mersenne_backend.dominio.problema.Problema(
                    id=1,
                    num=1,
                    nome="Problema",
                    risposta_corretta=42,
                    valore_iniziale=20,
                )
            ],
        )


def test_modifica_sostituisce_il_tempo_solo_se_indicato() -> None:
    """Una revisione conserva il tempo originale se non ne indica uno nuovo."""
    consegna = mersenne_backend.dominio.consegna.Consegna(
        squadra_id=1,
        id=1,
        problema_id=1,
        risposta_consegnata=41,
        corretta=False,
        sequenza=1,
        tempo_gara=dt.timedelta(minutes=10),
    )
    revisione = mersenne_backend.dominio.consegna.RevisioneConsegna(
        id=2,
        consegna_id=1,
        tipo=mersenne_backend.dominio.consegna.TipoRevisioneConsegna.MODIFICA,
        risposta_consegnata=42,
        sequenza=2,
        tempo_gara=dt.timedelta(minutes=5),
        revisione_precedente_id=None,
    )

    risultato = mersenne_backend.dominio.consegna.proietta_consegne(
        [consegna],
        [revisione],
        [
            mersenne_backend.dominio.problema.Problema(
                id=1,
                num=1,
                nome="Problema",
                risposta_corretta=42,
                valore_iniziale=20,
            )
        ],
    )

    assert risultato[0].tempo_gara == dt.timedelta(minutes=5)


def test_proiezione_ordina_per_tempo_di_gara() -> None:
    """Il tempo prevale sulla sequenza tecnica nell'ordine delle consegne."""
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            squadra_id=1,
            id=1,
            problema_id=1,
            risposta_consegnata=41,
            corretta=None,
            sequenza=1,
            tempo_gara=dt.timedelta(minutes=20),
        ),
        mersenne_backend.dominio.consegna.Consegna(
            squadra_id=1,
            id=2,
            problema_id=1,
            risposta_consegnata=42,
            corretta=True,
            sequenza=2,
            tempo_gara=dt.timedelta(minutes=10),
        ),
    ]

    risultato = mersenne_backend.dominio.consegna.proietta_consegne(
        consegne,
        [],
        [
            mersenne_backend.dominio.problema.Problema(
                id=1,
                num=1,
                nome="Problema",
                risposta_corretta=42,
                valore_iniziale=20,
            )
        ],
    )

    assert [consegna.id for consegna in risultato] == [2, 1]


def test_revisione_consegna_accumula_modifiche_a_parametri_diversi() -> None:
    """Le revisioni successive conservano le modifiche precedenti."""
    consegna = mersenne_backend.dominio.consegna.Consegna(
        squadra_id=1,
        id=1,
        problema_id=1,
        risposta_consegnata=41,
        corretta=False,
        sequenza=1,
        tempo_gara=dt.timedelta(minutes=10),
    )
    revisioni = [
        mersenne_backend.dominio.consegna.RevisioneConsegna(
            id=2,
            consegna_id=1,
            tipo=mersenne_backend.dominio.consegna.TipoRevisioneConsegna.MODIFICA,
            risposta_consegnata=42,
            sequenza=2,
            tempo_gara=None,
            revisione_precedente_id=None,
        ),
        mersenne_backend.dominio.consegna.RevisioneConsegna(
            id=3,
            consegna_id=1,
            tipo=mersenne_backend.dominio.consegna.TipoRevisioneConsegna.MODIFICA,
            risposta_consegnata=None,
            sequenza=3,
            tempo_gara=dt.timedelta(minutes=5),
            revisione_precedente_id=2,
        ),
    ]

    risultato = mersenne_backend.dominio.consegna.proietta_consegne(
        [consegna],
        revisioni,
        [
            mersenne_backend.dominio.problema.Problema(
                id=1,
                num=1,
                nome="Problema",
                risposta_corretta=42,
                valore_iniziale=20,
            )
        ],
    )

    assert risultato[0].risposta_consegnata == 42
    assert risultato[0].tempo_gara == dt.timedelta(minutes=5)
