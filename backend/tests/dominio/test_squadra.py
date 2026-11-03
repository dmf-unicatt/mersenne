# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica la proiezione delle revisioni di una squadra."""

import dataclasses

import pytest

import mersenne_backend.dominio.squadra


def test_eliminazione_squadra_congela_il_numero_e_termina_la_catena() -> None:
    """L'eliminazione esclude la squadra e riserva il numero effettivo."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(
            id=1, num=5, nome="A", ospite=False
        ),
        mersenne_backend.dominio.squadra.Squadra(
            id=2, num=6, nome="B", ospite=False
        ),
    ]
    scambio = mersenne_backend.dominio.squadra.RevisioneMultiariaSquadra(
        id=10,
        squadre_id=(1, 2),
        num=(6, 5),
        nomi=(None, None),
        ospiti=(None, None),
        sequenza=1,
        revisioni_precedenti_tipo=(None, None),
        revisioni_precedenti_id=(None, None),
    )
    eliminazione = mersenne_backend.dominio.squadra.RevisioneUnariaSquadra(
        id=11,
        squadra_id=1,
        num=None,
        nome=None,
        ospite=None,
        sequenza=2,
        revisione_precedente_tipo=(
            mersenne_backend.dominio.squadra.TipoRevisioneSquadra.MULTIARIA
        ),
        revisione_precedente_id=10,
        tipo=(
            mersenne_backend.dominio.squadra.TipoOperazioneRevisioneSquadra.ELIMINAZIONE
        ),
    )
    storico = mersenne_backend.dominio.squadra.proietta_squadre(
        squadre, [], [scambio]
    )
    corrente = mersenne_backend.dominio.squadra.proietta_squadre(
        squadre, [eliminazione], [scambio]
    )
    assert [(squadra.id, squadra.num) for squadra in storico] == [
        (2, 5),
        (1, 6),
    ]
    assert [(squadra.id, squadra.num) for squadra in corrente] == [(2, 5)]
    riuso = dataclasses.replace(
        eliminazione,
        id=12,
        squadra_id=2,
        num=6,
        tipo=(
            mersenne_backend.dominio.squadra.TipoOperazioneRevisioneSquadra.MODIFICA
        ),
        revisione_precedente_tipo=(
            mersenne_backend.dominio.squadra.TipoRevisioneSquadra.MULTIARIA
        ),
        revisione_precedente_id=10,
        sequenza=3,
    )
    with pytest.raises(ValueError, match="stesso numero"):
        mersenne_backend.dominio.squadra.proietta_squadre(
            squadre, [eliminazione, riuso], [scambio]
        )
    riuso_numero_storico_prima = dataclasses.replace(
        eliminazione,
        id=16,
        squadra_id=2,
        num=7,
        tipo=(
            mersenne_backend.dominio.squadra.TipoOperazioneRevisioneSquadra.MODIFICA
        ),
        sequenza=3,
        revisione_precedente_tipo=(
            mersenne_backend.dominio.squadra.TipoRevisioneSquadra.MULTIARIA
        ),
        revisione_precedente_id=10,
    )
    riuso_numero_storico = dataclasses.replace(
        riuso_numero_storico_prima,
        id=17,
        num=5,
        sequenza=4,
        revisione_precedente_tipo=(
            mersenne_backend.dominio.squadra.TipoRevisioneSquadra.UNARIA
        ),
        revisione_precedente_id=16,
    )
    assert [
        squadra.num
        for squadra in mersenne_backend.dominio.squadra.proietta_squadre(
            squadre,
            [eliminazione, riuso_numero_storico_prima, riuso_numero_storico],
            [scambio],
        )
    ] == [5]
    with pytest.raises(ValueError, match="parametri"):
        mersenne_backend.dominio.squadra.proietta_squadre(
            squadre, [dataclasses.replace(eliminazione, num=3)], [scambio]
        )
    with pytest.raises(ValueError, match="eliminata"):
        mersenne_backend.dominio.squadra.proietta_squadre(
            squadre,
            [
                eliminazione,
                dataclasses.replace(
                    eliminazione,
                    id=13,
                    num=4,
                    sequenza=3,
                    revisione_precedente_tipo=(
                        mersenne_backend.dominio.squadra.TipoRevisioneSquadra.UNARIA
                    ),
                    revisione_precedente_id=11,
                ),
            ],
            [scambio],
        )
    with pytest.raises(ValueError, match="parametro"):
        mersenne_backend.dominio.squadra.proietta_squadre(
            squadre,
            [
                dataclasses.replace(
                    eliminazione,
                    tipo=(
                        mersenne_backend.dominio.squadra.TipoOperazioneRevisioneSquadra.MODIFICA
                    ),
                )
            ],
            [scambio],
        )
    with pytest.raises(ValueError, match="stesso numero"):
        mersenne_backend.dominio.squadra.proietta_squadre(
            [*squadre, dataclasses.replace(squadre[0], id=3)], [], []
        )
    multiaria_dopo_eliminazione = dataclasses.replace(
        scambio,
        id=14,
        num=(7, 4),
        revisioni_precedenti_tipo=(
            mersenne_backend.dominio.squadra.TipoRevisioneSquadra.UNARIA,
            mersenne_backend.dominio.squadra.TipoRevisioneSquadra.MULTIARIA,
        ),
        revisioni_precedenti_id=(11, 10),
        sequenza=3,
    )
    with pytest.raises(ValueError, match="eliminata"):
        mersenne_backend.dominio.squadra.proietta_squadre(
            squadre, [eliminazione], [scambio, multiaria_dopo_eliminazione]
        )


def test_revisione_squadra_con_predecessore_errato_viene_rifiutata() -> None:
    """Una revisione che non segue la catena attiva viene rifiutata."""
    squadra = mersenne_backend.dominio.squadra.Squadra(
        id=1, num=1, nome="Originaria", ospite=False
    )
    revisione = mersenne_backend.dominio.squadra.RevisioneUnariaSquadra(
        id=2,
        squadra_id=1,
        num=2,
        nome=None,
        ospite=None,
        sequenza=2,
        revisione_precedente_tipo=(
            mersenne_backend.dominio.squadra.TipoRevisioneSquadra.UNARIA
        ),
        revisione_precedente_id=99,
    )
    with pytest.raises(ValueError, match="catena"):
        mersenne_backend.dominio.squadra.proietta_squadre(
            [squadra], [revisione], []
        )


def test_revisioni_squadra_accumulano_modifiche_su_parametri_diversi() -> None:
    """Le revisioni su parametri diversi conservano tutti i valori."""
    squadra = mersenne_backend.dominio.squadra.Squadra(
        id=1, num=1, nome="Originaria", ospite=False
    )
    revisioni = (
        mersenne_backend.dominio.squadra.RevisioneUnariaSquadra(
            id=10,
            squadra_id=1,
            num=2,
            nome="Prima",
            ospite=None,
            sequenza=1,
            revisione_precedente_tipo=None,
            revisione_precedente_id=None,
        ),
        mersenne_backend.dominio.squadra.RevisioneUnariaSquadra(
            id=11,
            squadra_id=1,
            num=None,
            nome="Seconda",
            ospite=True,
            sequenza=2,
            revisione_precedente_tipo=(
                mersenne_backend.dominio.squadra.TipoRevisioneSquadra.UNARIA
            ),
            revisione_precedente_id=10,
        ),
    )

    risultato = mersenne_backend.dominio.squadra.proietta_squadra(
        [squadra], revisioni, [], 1
    )

    assert risultato.nome == "Seconda"
    assert risultato.num == 2
    assert risultato.ospite is True


def test_revisioni_squadra_accumulano_modifiche_sullo_stesso_parametro() -> (
    None
):
    """La revisione più recente dello stesso parametro prevale nella catena."""
    squadra = mersenne_backend.dominio.squadra.Squadra(
        id=1, num=1, nome="Originaria", ospite=False
    )
    revisioni = (
        mersenne_backend.dominio.squadra.RevisioneUnariaSquadra(
            id=10,
            squadra_id=1,
            num=1,
            nome="Prima",
            ospite=None,
            sequenza=1,
            revisione_precedente_tipo=None,
            revisione_precedente_id=None,
        ),
        mersenne_backend.dominio.squadra.RevisioneUnariaSquadra(
            id=11,
            squadra_id=1,
            num=2,
            nome=None,
            ospite=None,
            sequenza=2,
            revisione_precedente_tipo=(
                mersenne_backend.dominio.squadra.TipoRevisioneSquadra.UNARIA
            ),
            revisione_precedente_id=10,
        ),
    )

    risultato = mersenne_backend.dominio.squadra.proietta_squadra(
        [squadra], revisioni, [], 1
    )

    assert risultato.num == 2


def test_proiezione_squadre_ordina_le_squadre_effettive() -> None:
    """La proiezione multipla ordina le squadre per numero."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(
            id=2, num=2, nome="Due", ospite=False
        ),
        mersenne_backend.dominio.squadra.Squadra(
            id=1, num=1, nome="Uno", ospite=False
        ),
    ]
    assert [
        squadra.id
        for squadra in mersenne_backend.dominio.squadra.proietta_squadre(
            squadre, [], []
        )
    ] == [1, 2]


def test_revisione_multiaria_di_tre_squadre_e_proiezioni_singole() -> None:
    """Una revisione multiaria aggiorna tre squadre senza stati intermedi."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(
            id=1, num=1, nome="Uno", ospite=False
        ),
        mersenne_backend.dominio.squadra.Squadra(
            id=2, num=2, nome="Due", ospite=False
        ),
        mersenne_backend.dominio.squadra.Squadra(
            id=3, num=3, nome="Tre", ospite=False
        ),
    ]
    revisione = mersenne_backend.dominio.squadra.RevisioneMultiariaSquadra(
        id=20,
        squadre_id=(1, 2, 3),
        num=(3, 1, 2),
        nomi=("Uno nuovo", "Due nuovo", "Tre nuovo"),
        ospiti=(False, True, False),
        sequenza=1,
        revisioni_precedenti_tipo=(None, None, None),
        revisioni_precedenti_id=(None, None, None),
    )
    proiettate = mersenne_backend.dominio.squadra.proietta_squadre(
        squadre, [], [revisione]
    )

    assert [(squadra.id, squadra.num) for squadra in proiettate] == [
        (2, 1),
        (3, 2),
        (1, 3),
    ]
    assert (
        mersenne_backend.dominio.squadra.proietta_squadra(
            squadre, [], [revisione], 1
        ).nome
        == "Uno nuovo"
    )
    assert (
        mersenne_backend.dominio.squadra.proietta_squadra(
            squadre, [], [revisione], 2
        ).ospite
        is True
    )
    assert (
        mersenne_backend.dominio.squadra.proietta_squadra(
            squadre, [], [revisione], 3
        ).num
        == 2
    )


def test_revisione_squadra_rifiuta_invarianti_non_valide() -> None:
    """Il replay rifiuta valori, sequenze e predecessori incoerenti."""
    squadra = mersenne_backend.dominio.squadra.Squadra(
        id=1, num=1, nome="Uno", ospite=False
    )
    revisione_numero = mersenne_backend.dominio.squadra.RevisioneUnariaSquadra(
        id=2,
        squadra_id=1,
        num=0,
        nome=None,
        ospite=None,
        sequenza=1,
        revisione_precedente_tipo=None,
        revisione_precedente_id=None,
    )
    revisione_nome = dataclasses.replace(revisione_numero, num=None, nome=" ")
    with pytest.raises(ValueError):
        mersenne_backend.dominio.squadra.proietta_squadre(
            [squadra], [revisione_numero], []
        )
    with pytest.raises(ValueError):
        mersenne_backend.dominio.squadra.proietta_squadre(
            [squadra], [revisione_nome], []
        )

    revisione_duplicata = dataclasses.replace(revisione_numero, id=3, num=2)
    with pytest.raises(ValueError):
        mersenne_backend.dominio.squadra.proietta_squadre(
            [squadra], [revisione_numero, revisione_duplicata], []
        )

    revisione_squadra_inesistente = dataclasses.replace(
        revisione_numero, squadra_id=99
    )
    with pytest.raises(ValueError):
        mersenne_backend.dominio.squadra.proietta_squadre(
            [squadra], [revisione_squadra_inesistente], []
        )

    altra_squadra = mersenne_backend.dominio.squadra.Squadra(
        id=2, num=2, nome="Due", ospite=False
    )
    revisione_numero = dataclasses.replace(revisione_numero, num=2)
    with pytest.raises(ValueError):
        mersenne_backend.dominio.squadra.proietta_squadre(
            [squadra, altra_squadra], [revisione_numero], []
        )


def test_revisione_multiaria_rifiuta_dati_incoerenti() -> None:
    """Il replay valida i dati multiari prima di applicarli."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(
            id=1, num=1, nome="Uno", ospite=False
        ),
        mersenne_backend.dominio.squadra.Squadra(
            id=2, num=2, nome="Due", ospite=False
        ),
    ]
    revisione = mersenne_backend.dominio.squadra.RevisioneMultiariaSquadra(
        id=10,
        squadre_id=(1, 1),
        num=(2, 1),
        nomi=(None, None),
        ospiti=(None, None),
        sequenza=1,
        revisioni_precedenti_tipo=(None, None),
        revisioni_precedenti_id=(None, None),
    )
    with pytest.raises(ValueError):
        mersenne_backend.dominio.squadra.proietta_squadre(
            squadre, [], [revisione]
        )

    revisione = dataclasses.replace(
        revisione,
        squadre_id=(1, 2),
        num=(2, 1),
        revisioni_precedenti_tipo=(
            mersenne_backend.dominio.squadra.TipoRevisioneSquadra.UNARIA,
            None,
        ),
        revisioni_precedenti_id=(99, None),
    )
    with pytest.raises(ValueError):
        mersenne_backend.dominio.squadra.proietta_squadre(
            squadre, [], [revisione]
        )

    revisione = dataclasses.replace(
        revisione, squadre_id=(1, 2), num=(2,), nomi=(None, None)
    )
    with pytest.raises(ValueError):
        mersenne_backend.dominio.squadra.proietta_squadre(
            squadre, [], [revisione]
        )

    revisione = dataclasses.replace(
        revisione,
        num=(2, 1),
        squadre_id=(1, 3),
        revisioni_precedenti_tipo=(None, None),
        revisioni_precedenti_id=(None, None),
    )
    with pytest.raises(ValueError):
        mersenne_backend.dominio.squadra.proietta_squadre(
            squadre, [], [revisione]
        )


def test_proiezione_squadra_rifiuta_squadra_inesistente() -> None:
    """La proiezione singola rifiuta una squadra assente dal contesto."""
    squadra = mersenne_backend.dominio.squadra.Squadra(
        id=1, num=1, nome="Uno", ospite=False
    )
    with pytest.raises(ValueError):
        mersenne_backend.dominio.squadra.proietta_squadra([squadra], [], [], 99)
