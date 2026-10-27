# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica il replay misto delle revisioni dei problemi."""

import dataclasses

import pytest

import mersenne_backend.dominio.problema


def test_revisione_multiaria_di_tre_problemi_e_proiezione_singola() -> None:
    """Proietta singolarmente tre problemi nello stesso evento."""
    problemi = [
        mersenne_backend.dominio.problema.Problema(
            id=1,
            num=1,
            nome="Problema 1",
            risposta_corretta=11,
            valore_iniziale=20,
        ),
        mersenne_backend.dominio.problema.Problema(
            id=2,
            num=2,
            nome="Problema 2",
            risposta_corretta=22,
            valore_iniziale=30,
        ),
        mersenne_backend.dominio.problema.Problema(
            id=3,
            num=3,
            nome="Problema 3",
            risposta_corretta=33,
            valore_iniziale=40,
        ),
    ]
    revisione_multiaria = (
        mersenne_backend.dominio.problema.RevisioneMultiariaProblema(
            id=10,
            problemi_id=(1, 2, 3),
            num=(2, 3, 1),
            nomi=(None, "Problema due aggiornato", None),
            risposte_corrette=(None, 222, None),
            valori_iniziali=(None, None, 44),
            sequenza=1,
            revisioni_precedenti_tipo=(None, None, None),
            revisioni_precedenti_id=(None, None, None),
        )
    )

    proiezione = mersenne_backend.dominio.problema.proietta_problemi(
        problemi,
        [],
        [revisione_multiaria],
    )

    assert [(problema.id, problema.num) for problema in proiezione] == [
        (3, 1),
        (1, 2),
        (2, 3),
    ]
    for problema in problemi:
        risultato = mersenne_backend.dominio.problema.proietta_problema(
            problemi,
            [],
            [revisione_multiaria],
            problema.id,
        )
        atteso = next(
            elemento for elemento in proiezione if elemento.id == problema.id
        )
        assert risultato == atteso


def test_revisione_multiaria_rifiuta_numeri_duplicati() -> None:
    """Rifiuta una revisione multiaria con numeri duplicati."""
    problemi = [
        mersenne_backend.dominio.problema.Problema(
            id=1,
            num=1,
            nome="Problema 1",
            risposta_corretta=11,
            valore_iniziale=20,
        ),
        mersenne_backend.dominio.problema.Problema(
            id=2,
            num=2,
            nome="Problema 2",
            risposta_corretta=22,
            valore_iniziale=30,
        ),
        mersenne_backend.dominio.problema.Problema(
            id=3,
            num=3,
            nome="Problema 3",
            risposta_corretta=33,
            valore_iniziale=40,
        ),
    ]
    revisione_multiaria = (
        mersenne_backend.dominio.problema.RevisioneMultiariaProblema(
            id=10,
            problemi_id=(1, 2, 3),
            num=(2, 2, 3),
            nomi=(None, None, None),
            risposte_corrette=(None, None, None),
            valori_iniziali=(None, None, None),
            sequenza=1,
            revisioni_precedenti_tipo=(None, None, None),
            revisioni_precedenti_id=(None, None, None),
        )
    )

    with pytest.raises(ValueError, match="stesso numero"):
        mersenne_backend.dominio.problema.proietta_problemi(
            problemi,
            [],
            [revisione_multiaria],
        )


def test_revisione_unaria_successiva_a_multiaria_usa_predecessore_tipizzato() -> (  # noqa: E501
    None
):
    """Conserva i valori multiari nella revisione unaria successiva."""
    problemi = [
        mersenne_backend.dominio.problema.Problema(
            id=1,
            num=1,
            nome="Problema 1",
            risposta_corretta=11,
            valore_iniziale=20,
        ),
        mersenne_backend.dominio.problema.Problema(
            id=2,
            num=2,
            nome="Problema 2",
            risposta_corretta=22,
            valore_iniziale=30,
        ),
        mersenne_backend.dominio.problema.Problema(
            id=3,
            num=3,
            nome="Problema 3",
            risposta_corretta=33,
            valore_iniziale=40,
        ),
    ]
    revisione_multiaria = (
        mersenne_backend.dominio.problema.RevisioneMultiariaProblema(
            id=10,
            problemi_id=(1, 2, 3),
            num=(2, 3, 1),
            nomi=(None, "Problema due aggiornato", None),
            risposte_corrette=(None, 222, None),
            valori_iniziali=(None, None, 44),
            sequenza=1,
            revisioni_precedenti_tipo=(None, None, None),
            revisioni_precedenti_id=(None, None, None),
        )
    )
    revisione_unaria = mersenne_backend.dominio.problema.RevisioneUnariaProblema(  # noqa: E501
        id=11,
        problema_id=2,
        num=None,
        nome="Problema due definitivo",
        risposta_corretta=None,
        valore_iniziale=None,
        sequenza=2,
        revisione_precedente_tipo=(
            mersenne_backend.dominio.problema.TipoRevisioneProblema.MULTIARIA
        ),
        revisione_precedente_id=10,
    )

    proiezione = mersenne_backend.dominio.problema.proietta_problemi(
        problemi,
        [revisione_unaria],
        [revisione_multiaria],
    )

    problema = next(elemento for elemento in proiezione if elemento.id == 2)
    assert problema.num == 3
    assert problema.nome == "Problema due definitivo"
    assert problema.risposta_corretta == 222


def test_revisione_unaria_rifiuta_predecessore_errato_dopo_multiaria() -> None:
    """Rifiuta una revisione unaria con predecessore di categoria errata."""
    problemi = [
        mersenne_backend.dominio.problema.Problema(
            id=1,
            num=1,
            nome="Problema 1",
            risposta_corretta=11,
            valore_iniziale=20,
        ),
        mersenne_backend.dominio.problema.Problema(
            id=2,
            num=2,
            nome="Problema 2",
            risposta_corretta=22,
            valore_iniziale=30,
        ),
        mersenne_backend.dominio.problema.Problema(
            id=3,
            num=3,
            nome="Problema 3",
            risposta_corretta=33,
            valore_iniziale=40,
        ),
    ]
    revisione_multiaria = (
        mersenne_backend.dominio.problema.RevisioneMultiariaProblema(
            id=10,
            problemi_id=(1, 2, 3),
            num=(2, 3, 1),
            nomi=(None, None, None),
            risposte_corrette=(None, None, None),
            valori_iniziali=(None, None, None),
            sequenza=1,
            revisioni_precedenti_tipo=(None, None, None),
            revisioni_precedenti_id=(None, None, None),
        )
    )
    revisione_unaria = (
        mersenne_backend.dominio.problema.RevisioneUnariaProblema(
            id=11,
            problema_id=2,
            num=None,
            nome="Nome non applicabile",
            risposta_corretta=None,
            valore_iniziale=None,
            sequenza=2,
            revisione_precedente_tipo=(
                mersenne_backend.dominio.problema.TipoRevisioneProblema.UNARIA
            ),
            revisione_precedente_id=999,
        )
    )

    with pytest.raises(ValueError, match="catena"):
        mersenne_backend.dominio.problema.proietta_problemi(
            problemi,
            [revisione_unaria],
            [revisione_multiaria],
        )


def test_replay_rifiuta_revisione_unaria_sconosciuta_e_sequenza_duplicata() -> (
    None
):
    """Rifiuta revisioni unarie non riferite allo stato proiettato."""
    problema = mersenne_backend.dominio.problema.Problema(
        id=1,
        num=1,
        nome="Problema",
        risposta_corretta=42,
        valore_iniziale=20,
    )
    revisione_sconosciuta = (
        mersenne_backend.dominio.problema.RevisioneUnariaProblema(
            id=1,
            problema_id=2,
            num=None,
            nome="Nome",
            risposta_corretta=None,
            valore_iniziale=None,
            sequenza=1,
            revisione_precedente_tipo=None,
            revisione_precedente_id=None,
        )
    )
    with pytest.raises(ValueError, match="inesistente"):
        mersenne_backend.dominio.problema.proietta_problemi(
            [problema], [revisione_sconosciuta], []
        )

    revisione_valida = (
        mersenne_backend.dominio.problema.RevisioneUnariaProblema(
            id=2,
            problema_id=1,
            num=None,
            nome="Nome nuovo",
            risposta_corretta=None,
            valore_iniziale=None,
            sequenza=1,
            revisione_precedente_tipo=None,
            revisione_precedente_id=None,
        )
    )
    revisione_duplicata = dataclasses.replace(revisione_valida, id=3)
    with pytest.raises(ValueError, match="sequenze"):
        mersenne_backend.dominio.problema.proietta_problemi(
            [problema], [revisione_valida, revisione_duplicata], []
        )


def test_replay_rifiuta_valori_invalidi_del_problema() -> None:
    """Rifiuta numeri, risposte e valori iniziali non validi."""
    problema = mersenne_backend.dominio.problema.Problema(
        id=1,
        num=1,
        nome="Problema",
        risposta_corretta=42,
        valore_iniziale=20,
    )
    revisioni = (
        mersenne_backend.dominio.problema.RevisioneUnariaProblema(
            id=1,
            problema_id=1,
            num=0,
            nome=None,
            risposta_corretta=None,
            valore_iniziale=None,
            sequenza=1,
            revisione_precedente_tipo=None,
            revisione_precedente_id=None,
        ),
        mersenne_backend.dominio.problema.RevisioneUnariaProblema(
            id=2,
            problema_id=1,
            num=None,
            nome=None,
            risposta_corretta=10000,
            valore_iniziale=None,
            sequenza=1,
            revisione_precedente_tipo=None,
            revisione_precedente_id=None,
        ),
        mersenne_backend.dominio.problema.RevisioneUnariaProblema(
            id=3,
            problema_id=1,
            num=None,
            nome=None,
            risposta_corretta=None,
            valore_iniziale=-1,
            sequenza=1,
            revisione_precedente_tipo=None,
            revisione_precedente_id=None,
        ),
    )
    for revisione, messaggio in zip(
        revisioni,
        ("positivo", "valida", "negativo"),
        strict=True,
    ):
        with pytest.raises(ValueError, match=messaggio):
            mersenne_backend.dominio.problema.proietta_problemi(
                [problema], [revisione], []
            )


def test_replay_rifiuta_multiaria_non_allineata_o_incompleta() -> None:
    """Rifiuta tuple multiarie non allineate e oggetti sconosciuti."""
    problema = mersenne_backend.dominio.problema.Problema(
        id=1,
        num=1,
        nome="Problema",
        risposta_corretta=42,
        valore_iniziale=20,
    )
    revisione_non_allineata = (
        mersenne_backend.dominio.problema.RevisioneMultiariaProblema(
            id=1,
            problemi_id=(1, 2),
            num=(2,),
            nomi=(None, None),
            risposte_corrette=(None, None),
            valori_iniziali=(None, None),
            sequenza=1,
            revisioni_precedenti_tipo=(None, None),
            revisioni_precedenti_id=(None, None),
        )
    )
    with pytest.raises(ValueError, match="allineate"):
        mersenne_backend.dominio.problema.proietta_problemi(
            [problema], [], [revisione_non_allineata]
        )

    revisione_sconosciuta = dataclasses.replace(
        revisione_non_allineata,
        num=(2, 3),
    )
    with pytest.raises(ValueError, match="inesistente"):
        mersenne_backend.dominio.problema.proietta_problemi(
            [problema], [], [revisione_sconosciuta]
        )


def test_replay_rifiuta_id_duplicati_nella_revisione_multiaria() -> None:
    """Una revisione multiaria richiede problemi distinti."""
    problemi = [
        mersenne_backend.dominio.problema.Problema(
            id=1,
            num=1,
            nome="Problema 1",
            risposta_corretta=11,
            valore_iniziale=20,
        ),
        mersenne_backend.dominio.problema.Problema(
            id=2,
            num=2,
            nome="Problema 2",
            risposta_corretta=22,
            valore_iniziale=30,
        ),
    ]
    revisione = mersenne_backend.dominio.problema.RevisioneMultiariaProblema(
        id=1,
        problemi_id=(1, 1),
        num=(2, 2),
        nomi=(None, None),
        risposte_corrette=(None, None),
        valori_iniziali=(None, None),
        sequenza=1,
        revisioni_precedenti_tipo=(None, None),
        revisioni_precedenti_id=(None, None),
    )
    with pytest.raises(ValueError, match="distinti"):
        mersenne_backend.dominio.problema.proietta_problemi(
            problemi, [], [revisione]
        )


def test_replay_rifiuta_predecessore_multiario_incoerente() -> None:
    """Una revisione multiaria deve seguire ogni catena coinvolta."""
    problemi = [
        mersenne_backend.dominio.problema.Problema(
            id=1,
            num=1,
            nome="Problema 1",
            risposta_corretta=11,
            valore_iniziale=20,
        ),
        mersenne_backend.dominio.problema.Problema(
            id=2,
            num=2,
            nome="Problema 2",
            risposta_corretta=22,
            valore_iniziale=30,
        ),
    ]
    revisione = mersenne_backend.dominio.problema.RevisioneMultiariaProblema(
        id=1,
        problemi_id=(1, 2),
        num=(2, 1),
        nomi=(None, None),
        risposte_corrette=(None, None),
        valori_iniziali=(None, None),
        sequenza=1,
        revisioni_precedenti_tipo=(
            mersenne_backend.dominio.problema.TipoRevisioneProblema.UNARIA,
            None,
        ),
        revisioni_precedenti_id=(99, None),
    )
    with pytest.raises(ValueError, match="catena"):
        mersenne_backend.dominio.problema.proietta_problemi(
            problemi, [], [revisione]
        )


def test_proiezione_singola_rifiuta_problema_assente() -> None:
    """La proiezione singola rifiuta un identificativo assente."""
    problema = mersenne_backend.dominio.problema.Problema(
        id=1,
        num=1,
        nome="Problema",
        risposta_corretta=42,
        valore_iniziale=20,
    )
    with pytest.raises(ValueError, match="richiesto"):
        mersenne_backend.dominio.problema.proietta_problema(
            [problema], [], [], 2
        )
