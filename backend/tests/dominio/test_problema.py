# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test della proiezione dei parametri dei problemi."""

import dataclasses
import datetime as dt

import pytest

import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.gara
import mersenne_backend.dominio.jolly
import mersenne_backend.dominio.problema
import mersenne_backend.dominio.punteggio
import mersenne_backend.dominio.squadra


def test_eliminazione_problema_congela_il_numero_e_termina_la_catena() -> None:
    """L'eliminazione esclude il problema e riserva il numero effettivo."""
    problemi = [
        mersenne_backend.dominio.problema.Problema(
            id=1, num=5, nome="A", risposta_corretta=1, valore_iniziale=20
        ),
        mersenne_backend.dominio.problema.Problema(
            id=2, num=6, nome="B", risposta_corretta=2, valore_iniziale=20
        ),
    ]
    scambio = mersenne_backend.dominio.problema.RevisioneMultiariaProblema(
        id=10,
        problemi_id=(1, 2),
        num=(6, 5),
        nomi=(None, None),
        risposte_corrette=(None, None),
        valori_iniziali=(None, None),
        sequenza=1,
        revisioni_precedenti_tipo=(None, None),
        revisioni_precedenti_id=(None, None),
    )
    eliminazione = mersenne_backend.dominio.problema.RevisioneUnariaProblema(
        id=11,
        problema_id=1,
        num=None,
        nome=None,
        risposta_corretta=None,
        valore_iniziale=None,
        sequenza=2,
        revisione_precedente_tipo=(
            mersenne_backend.dominio.problema.TipoRevisioneProblema.MULTIARIA
        ),
        revisione_precedente_id=10,
        tipo=(
            mersenne_backend.dominio.problema.TipoOperazioneRevisioneProblema.ELIMINAZIONE
        ),
    )
    storico = mersenne_backend.dominio.problema.proietta_problemi(
        problemi, [], [scambio]
    )
    corrente = mersenne_backend.dominio.problema.proietta_problemi(
        problemi, [eliminazione], [scambio]
    )
    assert [(problema.id, problema.num) for problema in storico] == [
        (2, 5),
        (1, 6),
    ]
    assert [(problema.id, problema.num) for problema in corrente] == [(2, 5)]
    riuso = dataclasses.replace(
        eliminazione,
        id=12,
        problema_id=2,
        num=6,
        tipo=(
            mersenne_backend.dominio.problema.TipoOperazioneRevisioneProblema.MODIFICA
        ),
        revisione_precedente_tipo=(
            mersenne_backend.dominio.problema.TipoRevisioneProblema.MULTIARIA
        ),
        revisione_precedente_id=10,
        sequenza=3,
    )
    with pytest.raises(ValueError, match="stesso numero"):
        mersenne_backend.dominio.problema.proietta_problemi(
            problemi, [eliminazione, riuso], [scambio]
        )
    riuso_numero_storico_prima = dataclasses.replace(
        eliminazione,
        id=16,
        problema_id=2,
        num=7,
        tipo=(
            mersenne_backend.dominio.problema.TipoOperazioneRevisioneProblema.MODIFICA
        ),
        sequenza=3,
        revisione_precedente_tipo=(
            mersenne_backend.dominio.problema.TipoRevisioneProblema.MULTIARIA
        ),
        revisione_precedente_id=10,
    )
    riuso_numero_storico = dataclasses.replace(
        riuso_numero_storico_prima,
        id=17,
        num=5,
        sequenza=4,
        revisione_precedente_tipo=(
            mersenne_backend.dominio.problema.TipoRevisioneProblema.UNARIA
        ),
        revisione_precedente_id=16,
    )
    assert [
        problema.num
        for problema in mersenne_backend.dominio.problema.proietta_problemi(
            problemi,
            [eliminazione, riuso_numero_storico_prima, riuso_numero_storico],
            [scambio],
        )
    ] == [5]
    with pytest.raises(ValueError, match="parametri"):
        mersenne_backend.dominio.problema.proietta_problemi(
            problemi, [dataclasses.replace(eliminazione, num=3)], [scambio]
        )
    with pytest.raises(ValueError, match="eliminato"):
        mersenne_backend.dominio.problema.proietta_problemi(
            problemi,
            [
                eliminazione,
                dataclasses.replace(
                    eliminazione,
                    id=13,
                    num=4,
                    sequenza=3,
                    revisione_precedente_tipo=(
                        mersenne_backend.dominio.problema.TipoRevisioneProblema.UNARIA
                    ),
                    revisione_precedente_id=11,
                ),
            ],
            [scambio],
        )
    with pytest.raises(ValueError, match="parametro"):
        mersenne_backend.dominio.problema.proietta_problemi(
            problemi,
            [
                dataclasses.replace(
                    eliminazione,
                    tipo=(
                        mersenne_backend.dominio.problema.TipoOperazioneRevisioneProblema.MODIFICA
                    ),
                )
            ],
            [scambio],
        )
    with pytest.raises(ValueError, match="stesso numero"):
        mersenne_backend.dominio.problema.proietta_problemi(
            [*problemi, dataclasses.replace(problemi[0], id=3)], [], []
        )
    multiaria_dopo_eliminazione = dataclasses.replace(
        scambio,
        id=14,
        num=(7, 4),
        revisioni_precedenti_tipo=(
            mersenne_backend.dominio.problema.TipoRevisioneProblema.UNARIA,
            mersenne_backend.dominio.problema.TipoRevisioneProblema.MULTIARIA,
        ),
        revisioni_precedenti_id=(11, 10),
        sequenza=3,
    )
    with pytest.raises(ValueError, match="eliminato"):
        mersenne_backend.dominio.problema.proietta_problemi(
            problemi, [eliminazione], [scambio, multiaria_dopo_eliminazione]
        )


def test_revisioni_problema_accumulano_modifiche_su_parametri_diversi() -> None:
    """Le revisioni su parametri diversi conservano tutti i valori."""
    problema = mersenne_backend.dominio.problema.Problema(
        id=1, nome="Problema", risposta_corretta=41, valore_iniziale=20, num=1
    )
    risultato = mersenne_backend.dominio.problema.proietta_problema(
        [problema],
        [
            mersenne_backend.dominio.problema.RevisioneUnariaProblema(
                id=1,
                problema_id=1,
                num=None,
                nome=None,
                risposta_corretta=42,
                valore_iniziale=None,
                sequenza=2,
                revisione_precedente_tipo=None,
                revisione_precedente_id=None,
            ),
            mersenne_backend.dominio.problema.RevisioneUnariaProblema(
                id=2,
                problema_id=1,
                num=None,
                nome="Nuovo problema",
                risposta_corretta=None,
                valore_iniziale=25,
                sequenza=3,
                revisione_precedente_tipo=(
                    mersenne_backend.dominio.problema.TipoRevisioneProblema.UNARIA
                ),
                revisione_precedente_id=1,
            ),
        ],
        [],
        1,
    )

    assert risultato == mersenne_backend.dominio.problema.Problema(
        id=1,
        nome="Nuovo problema",
        risposta_corretta=42,
        valore_iniziale=25,
        num=1,
    )


def test_proiezione_revisiona_numero_del_problema() -> None:
    """La proiezione applica anche il numero revisionato del problema."""
    problema = mersenne_backend.dominio.problema.Problema(
        id=1, nome="Problema", risposta_corretta=41, valore_iniziale=20, num=1
    )
    risultato = mersenne_backend.dominio.problema.proietta_problema(
        [problema],
        [
            mersenne_backend.dominio.problema.RevisioneUnariaProblema(
                id=1,
                problema_id=1,
                num=2,
                nome=None,
                risposta_corretta=None,
                valore_iniziale=None,
                sequenza=2,
                revisione_precedente_tipo=None,
                revisione_precedente_id=None,
            )
        ],
        [],
        1,
    )

    assert risultato.num == 2


def test_proiezione_problemi_ordina_i_problemi_effettivi() -> None:
    """La proiezione multipla ordina i problemi per numero."""
    problemi = [
        mersenne_backend.dominio.problema.Problema(
            id=2, num=2, nome="Due", risposta_corretta=2, valore_iniziale=20
        ),
        mersenne_backend.dominio.problema.Problema(
            id=1, num=1, nome="Uno", risposta_corretta=1, valore_iniziale=20
        ),
    ]
    assert [
        problema.id
        for problema in mersenne_backend.dominio.problema.proietta_problemi(
            problemi, [], []
        )
    ] == [1, 2]


def test_revisioni_problema_accumulano_modifiche_sullo_stesso_parametro() -> (
    None
):
    """La revisione più recente dello stesso campo prevale nella catena."""
    problema = mersenne_backend.dominio.problema.Problema(
        id=1, num=1, nome="Problema", risposta_corretta=41, valore_iniziale=20
    )
    revisioni = [
        mersenne_backend.dominio.problema.RevisioneUnariaProblema(
            id=1,
            problema_id=1,
            num=None,
            nome=None,
            risposta_corretta=42,
            valore_iniziale=None,
            sequenza=2,
            revisione_precedente_tipo=None,
            revisione_precedente_id=None,
        ),
        mersenne_backend.dominio.problema.RevisioneUnariaProblema(
            id=2,
            problema_id=1,
            num=None,
            nome=None,
            risposta_corretta=43,
            valore_iniziale=None,
            sequenza=3,
            revisione_precedente_tipo=(
                mersenne_backend.dominio.problema.TipoRevisioneProblema.UNARIA
            ),
            revisione_precedente_id=1,
        ),
    ]

    risultato = mersenne_backend.dominio.problema.proietta_problema(
        [problema], revisioni, [], 1
    )

    assert risultato.risposta_corretta == 43


def test_esito_usa_revisione_parametro_retroattiva() -> None:
    """Una revisione del parametro può correggere consegne precedenti."""
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            squadra_id=1,
            id=1,
            problema_id=1,
            risposta_consegnata=42,
            corretta=False,
            sequenza=1,
            tempo_gara=dt.timedelta(minutes=1),
        ),
        mersenne_backend.dominio.consegna.Consegna(
            squadra_id=1,
            id=2,
            problema_id=1,
            risposta_consegnata=42,
            corretta=False,
            sequenza=3,
            tempo_gara=dt.timedelta(minutes=3),
        ),
    ]
    risultato = mersenne_backend.dominio.consegna.proietta_consegne(
        consegne,
        [],
        [
            mersenne_backend.dominio.problema.proietta_problema(
                [mersenne_backend.dominio.problema.Problema(1, 1, "P", 41, 20)],
                [
                    mersenne_backend.dominio.problema.RevisioneUnariaProblema(
                        id=1,
                        problema_id=1,
                        num=None,
                        nome=None,
                        risposta_corretta=42,
                        valore_iniziale=None,
                        sequenza=2,
                        revisione_precedente_tipo=None,
                        revisione_precedente_id=None,
                    )
                ],
                [],
                1,
            ),
            mersenne_backend.dominio.problema.proietta_problema(
                [mersenne_backend.dominio.problema.Problema(1, 1, "P", 41, 20)],
                [
                    mersenne_backend.dominio.problema.RevisioneUnariaProblema(
                        id=1,
                        problema_id=1,
                        num=None,
                        nome=None,
                        risposta_corretta=42,
                        valore_iniziale=None,
                        sequenza=2,
                        revisione_precedente_tipo=None,
                        revisione_precedente_id=None,
                    )
                ],
                [],
                1,
            ),
        ],
    )

    assert [consegna.corretta for consegna in risultato] == [True, True]


def test_jolly_valido_prima_della_prima_risposta_corretta() -> None:
    """Il jolly è valido se precede la prima risposta corretta."""
    risultato = (
        mersenne_backend.dominio.punteggio.calcola_moltiplicatore_jolly_squadra(
            mersenne_backend.dominio.gara.Gara(moltiplicatore_jolly=3),
            [
                mersenne_backend.dominio.jolly.Jolly(
                    id=0,
                    problema_id=0,
                    squadra_id=7,
                    tempo_gara=dt.timedelta(minutes=2),
                    sequenza=1,
                )
            ],
            squadra_id=7,
            prima_risposta_corretta=mersenne_backend.dominio.consegna.Consegna(
                id=1,
                problema_id=0,
                risposta_consegnata=42,
                squadra_id=7,
                corretta=True,
                tempo_gara=dt.timedelta(minutes=5),
                sequenza=2,
            ),
            inserimento_jolly_terminato=True,
        )
    )

    assert risultato == 3


def test_jolly_valido_anche_dopo_dieci_minuti() -> None:
    """Il tempo non chiude automaticamente gli inserimenti dei jolly."""
    risultato = (
        mersenne_backend.dominio.punteggio.calcola_moltiplicatore_jolly_squadra(
            mersenne_backend.dominio.gara.Gara(),
            [
                mersenne_backend.dominio.jolly.Jolly(
                    id=0,
                    problema_id=0,
                    squadra_id=7,
                    tempo_gara=dt.timedelta(minutes=10, seconds=1),
                    sequenza=1,
                )
            ],
            squadra_id=7,
            prima_risposta_corretta=None,
            inserimento_jolly_terminato=True,
        )
    )

    assert risultato == 2


def test_jolly_non_modifica_il_punteggio_prima_della_chiusura() -> None:
    """Prima della chiusura il jolly non produce ancora il moltiplicatore."""
    risultato = (
        mersenne_backend.dominio.punteggio.calcola_moltiplicatore_jolly_squadra(
            mersenne_backend.dominio.gara.Gara(moltiplicatore_jolly=3),
            [
                mersenne_backend.dominio.jolly.Jolly(
                    id=0,
                    problema_id=0,
                    squadra_id=7,
                    tempo_gara=dt.timedelta(minutes=2),
                    sequenza=1,
                )
            ],
            squadra_id=7,
            prima_risposta_corretta=None,
            inserimento_jolly_terminato=False,
        )
    )

    assert risultato == 1


def test_fine_inserimento_jolly_blocca_solo_l_inseritore() -> None:
    """Dopo la chiusura solo l'amministratore può modificare un jolly."""
    assert not (
        mersenne_backend.dominio.punteggio.inseritore_puo_modificare_jolly(
            inserimento_jolly_terminato=True, amministratore=False
        )
    )
    assert mersenne_backend.dominio.punteggio.inseritore_puo_modificare_jolly(
        inserimento_jolly_terminato=True, amministratore=True
    )


def test_contatori_problema_rispettano_il_tempo_di_gara() -> None:
    """Il tempo di gara prevale sulla sequenza registrata."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", False),
    ]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(minutes=1),
            sequenza=3,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=2),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=2,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=4),
            sequenza=4,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=2,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=4),
            sequenza=4,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=5),
            sequenza=5,
        ),
    ]

    assert mersenne_backend.dominio.punteggio.calcola_contatori_problema(
        consegne,
        squadre,
        100 * 60,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=None,
        max_risposte_errate_per_squadra_per_incremento_punti_problema=None,
    ) == mersenne_backend.dominio.punteggio.ContatoriProblema(
        risposte_corrette=1,
        risposte_errate=4,
        risposte_errate_prima_della_prima_risposta_corretta=2,
        risposte_errate_che_aumentano_valore=2,
    )
    assert mersenne_backend.dominio.punteggio.calcola_contatori_per_squadra(
        consegne, squadre
    ) == {
        1: mersenne_backend.dominio.punteggio.ContatoriProblema(
            risposte_corrette=1,
            risposte_errate=2,
            risposte_errate_prima_della_prima_risposta_corretta=0,
            sequenza_prima_risposta_corretta=3,
            tempo_prima_risposta_corretta=dt.timedelta(minutes=1),
        ),
        2: mersenne_backend.dominio.punteggio.ContatoriProblema(
            risposte_corrette=0,
            risposte_errate=2,
            risposte_errate_prima_della_prima_risposta_corretta=2,
        ),
    }


def test_crescita_si_blocca_alla_soluzione_della_squadra_soglia() -> None:
    """La crescita temporale si arresta sulla soluzione della squadra soglia."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", False),
    ]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(minutes=3),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(minutes=4),
            sequenza=2,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=2,
            corretta=True,
            tempo_gara=dt.timedelta(minutes=5),
            sequenza=3,
        ),
    ]

    assert (
        mersenne_backend.dominio.punteggio.calcola_tempo_blocco_crescita_problema(
            consegne,
            squadre,
            blocco_incremento_punti_problema_dopo_soluzioni_corrette=2,
        )
        == dt.timedelta(minutes=5)
    )


def test_valore_statico_del_problema_dipende_dagli_errori() -> None:
    """Il valore statico usa il punteggio iniziale e gli errori registrati."""
    valore = mersenne_backend.dominio.punteggio.calcola_valore_statico_problema(
        mersenne_backend.dominio.gara.Gara(
            incremento_punti_problema_per_risposta_errata=2,
            blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=None,
        ),
        mersenne_backend.dominio.punteggio.ContatoriProblema(
            risposte_errate=3,
            risposte_errate_prima_della_prima_risposta_corretta=3,
            risposte_errate_che_aumentano_valore=3,
        ),
        20,
    )

    assert valore == 26


def test_contributi_valore_problema_restano_separati() -> None:
    """La proiezione conserva distinti valore iniziale, errori e tempo."""
    contributi = (
        mersenne_backend.dominio.punteggio.calcola_contributi_valore_problema
    )(
        mersenne_backend.dominio.gara.Gara(
            incremento_punti_problema_per_intervallo=1,
            incremento_punti_problema_per_risposta_errata=2,
            blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=None,
        ),
        mersenne_backend.dominio.punteggio.ContatoriProblema(
            risposte_errate=2,
            risposte_errate_prima_della_prima_risposta_corretta=2,
            risposte_errate_che_aumentano_valore=2,
        ),
        valore_iniziale=20,
        tempo_gara=dt.timedelta(minutes=4),
    )

    assert contributi == (
        mersenne_backend.dominio.punteggio.ContributiValoreProblema(
            valore_iniziale=20,
            incremento_punti_per_risposte_errate=4,
            crescita_punti_per_tempo=4,
        )
    )


def test_valore_problema_al_tempo_ignora_consegne_successive() -> None:
    """Il valore assegnato a una soluzione usa solo la cronologia precedente."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", False),
    ]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(minutes=3),
            sequenza=3,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=2,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=4),
            sequenza=3,
        ),
    ]

    valore = (
        mersenne_backend.dominio.punteggio.calcola_valore_problema_al_tempo
    )(
        mersenne_backend.dominio.gara.Gara(
            incremento_punti_problema_per_intervallo=1,
            incremento_punti_problema_per_risposta_errata=2,
            blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=None,
        ),
        consegne,
        squadre,
        valore_iniziale=20,
        tempo_gara=dt.timedelta(minutes=2),
        sequenza=2,
    )

    assert valore == 24


def test_incremento_per_errore_limita_valore_ma_non_penalita() -> None:
    """Il limite degli errori incrementanti non modifica tempo e penalità."""
    squadre = [mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(minutes=4),
            sequenza=4,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=3),
            sequenza=4,
        ),
    ]

    configurazione = mersenne_backend.dominio.gara.Gara(
        incremento_punti_problema_per_intervallo=1,
        incremento_punti_problema_per_risposta_errata=2,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=1,
        penalita_punti_squadra_per_risposta_errata=10,
    )
    valore = (
        mersenne_backend.dominio.punteggio.calcola_valore_problema_al_tempo(
            configurazione,
            consegne,
            squadre,
            valore_iniziale=20,
            tempo_gara=dt.timedelta(minutes=3),
            sequenza=3,
        )
    )
    contributi = mersenne_backend.dominio.punteggio.calcola_contributi_squadre(
        configurazione, consegne, squadre, valore_problema=20
    )

    assert valore == 25
    assert contributi[1].penalita_punti_per_risposte_errate == -20


def test_valore_al_tempo_ignora_consegne_successive_con_stesso_tempo() -> None:
    """Il valore di una risposta non include consegne successive a essa."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", False),
    ]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(minutes=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=2,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=1),
            sequenza=2,
        ),
    ]

    valore = (
        mersenne_backend.dominio.punteggio.calcola_valore_problema_al_tempo
    )(
        mersenne_backend.dominio.gara.Gara(
            incremento_punti_problema_per_intervallo=1,
            incremento_punti_problema_per_risposta_errata=2,
            blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=None,
        ),
        consegne,
        squadre,
        valore_iniziale=20,
        tempo_gara=dt.timedelta(minutes=1),
        sequenza=1,
    )

    assert valore == 21


def test_valore_statico_non_aumenta_con_blocco_per_errore_zero() -> None:
    """Il limite zero per gli errori lascia invariato il valore del problema."""
    valore = mersenne_backend.dominio.punteggio.calcola_valore_statico_problema(
        mersenne_backend.dominio.gara.Gara(
            incremento_punti_problema_per_risposta_errata=2,
            blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=0,
        ),
        mersenne_backend.dominio.punteggio.ContatoriProblema(
            risposte_errate=3, risposte_errate_che_aumentano_valore=0
        ),
        20,
    )

    assert valore == 20


def test_incremento_per_errore_limita_per_squadra_e_dopo_le_soluzioni() -> None:
    """Gli errori oltre le soglie non aumentano il valore del problema."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", False),
        mersenne_backend.dominio.squadra.Squadra(3, 3, "Tre", False),
    ]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=1,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=2,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=2,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=2),
            sequenza=2,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=3,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=2,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=3),
            sequenza=3,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=4,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(minutes=4),
            sequenza=4,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=5,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=3,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=5),
            sequenza=5,
        ),
    ]

    contatori = mersenne_backend.dominio.punteggio.calcola_contatori_problema(
        consegne,
        squadre,
        100 * 60,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=1,
        max_risposte_errate_per_squadra_per_incremento_punti_problema=1,
    )

    assert contatori.risposte_errate_che_aumentano_valore == 2


def test_incremento_per_errore_conta_squadre_distinte() -> None:
    """Una risposta corretta ripetuta non aumenta la soglia delle soluzioni."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", False),
        mersenne_backend.dominio.squadra.Squadra(3, 3, "Tre", False),
    ]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=1,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(minutes=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=2,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(minutes=2),
            sequenza=2,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=3,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=2,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=3),
            sequenza=3,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=4,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=3,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=4),
            sequenza=4,
        ),
    ]

    contatori = mersenne_backend.dominio.punteggio.calcola_contatori_problema(
        consegne,
        squadre,
        100 * 60,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=2,
        max_risposte_errate_per_squadra_per_incremento_punti_problema=None,
    )

    assert contatori.risposte_errate_che_aumentano_valore == 2


def test_errori_dopo_la_soluzione_non_incrementano_con_blocco_illimitato() -> (
    None
):
    """Gli errori dopo la soluzione restano penalità, non incrementi."""
    squadra = mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=1,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=2,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(minutes=2),
            sequenza=2,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=3,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=3),
            sequenza=3,
        ),
    ]

    contatori = mersenne_backend.dominio.punteggio.calcola_contatori_problema(
        consegne,
        [squadra],
        100 * 60,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=None,
        max_risposte_errate_per_squadra_per_incremento_punti_problema=None,
    )

    assert contatori.risposte_errate_che_aumentano_valore == 1
    assert contatori.risposte_errate == 2
    assert (
        mersenne_backend.dominio.punteggio.calcola_penalita_punti_squadra_per_risposte_errate(
            mersenne_backend.dominio.gara.Gara(
                penalita_punti_squadra_per_risposta_errata=10
            ),
            contatori,
        )
        == -20
    )


def test_zero_disattiva_gli_incrementi_per_errore() -> None:
    """La soglia zero non consente incrementi dovuti agli errori."""
    squadra = mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)
    consegna = mersenne_backend.dominio.consegna.Consegna(
        id=1,
        problema_id=1,
        risposta_consegnata=0,
        squadra_id=1,
        corretta=False,
        tempo_gara=dt.timedelta(minutes=1),
        sequenza=1,
    )

    contatori = mersenne_backend.dominio.punteggio.calcola_contatori_problema(
        [consegna],
        [squadra],
        100 * 60,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=0,
        max_risposte_errate_per_squadra_per_incremento_punti_problema=None,
    )

    assert contatori.risposte_errate_che_aumentano_valore == 0
    assert contatori.risposte_errate == 1


def test_errori_dopo_la_crescita_non_incrementano_il_valore() -> None:
    """Gli errori oltre il limite restano contati ma non aumentano il valore."""
    squadra = mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=indice,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=minuto),
            sequenza=indice,
        )
        for indice, minuto in enumerate((90, 100, 105), start=1)
    ]

    contatori = mersenne_backend.dominio.punteggio.calcola_contatori_problema(
        consegne,
        [squadra],
        100 * 60,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=None,
        max_risposte_errate_per_squadra_per_incremento_punti_problema=None,
    )

    assert contatori.risposte_errate == 3
    assert contatori.risposte_errate_che_aumentano_valore == 2


def test_limite_individuale_zero_disattiva_gli_incrementi() -> None:
    """Il limite individuale zero non consente incrementi per errori."""
    squadra = mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)
    consegna = mersenne_backend.dominio.consegna.Consegna(
        id=1,
        problema_id=1,
        risposta_consegnata=0,
        squadra_id=1,
        corretta=False,
        tempo_gara=dt.timedelta(minutes=1),
        sequenza=1,
    )

    contatori = mersenne_backend.dominio.punteggio.calcola_contatori_problema(
        [consegna],
        [squadra],
        100 * 60,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=None,
        max_risposte_errate_per_squadra_per_incremento_punti_problema=0,
    )

    assert contatori.risposte_errate_che_aumentano_valore == 0
    assert contatori.risposte_errate == 1


def test_ospiti_non_producono_incrementi_per_errore() -> None:
    """Gli errori degli ospiti non aumentano il valore del problema."""
    squadra = mersenne_backend.dominio.squadra.Squadra(1, 1, "Ospite", True)
    consegna = mersenne_backend.dominio.consegna.Consegna(
        id=1,
        problema_id=1,
        risposta_consegnata=0,
        squadra_id=1,
        corretta=False,
        tempo_gara=dt.timedelta(minutes=1),
        sequenza=1,
    )

    contatori = mersenne_backend.dominio.punteggio.calcola_contatori_problema(
        [consegna],
        [squadra],
        100 * 60,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=None,
        max_risposte_errate_per_squadra_per_incremento_punti_problema=None,
    )

    assert contatori.risposte_errate_che_aumentano_valore == 0
    assert contatori.risposte_errate == 0


def test_stesso_tempo_usa_la_sequenza_per_le_soglie() -> None:
    """A parità di tempo la sequenza ordina le consegne per le soglie."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", False),
    ]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=1,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(minutes=1),
            sequenza=2,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=2,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=2,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=1),
            sequenza=1,
        ),
    ]

    contatori = mersenne_backend.dominio.punteggio.calcola_contatori_problema(
        consegne,
        squadre,
        100 * 60,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=1,
        max_risposte_errate_per_squadra_per_incremento_punti_problema=None,
    )

    assert contatori.risposte_errate_che_aumentano_valore == 1


def test_penalita_include_errori_dopo_risposta_corretta() -> None:
    """La penalità comprende ogni risposta errata della squadra."""
    penalita = (
        mersenne_backend.dominio.punteggio.calcola_penalita_punti_squadra_per_risposte_errate
    )(
        mersenne_backend.dominio.gara.Gara(
            penalita_punti_squadra_per_risposta_errata=10
        ),
        mersenne_backend.dominio.punteggio.ContatoriProblema(
            risposte_corrette=1, risposte_errate=3
        ),
    )

    assert penalita == -30


def test_contributi_squadra_problema_filtrano_la_squadra() -> None:
    """La proiezione di una squadra ignora le consegne delle altre squadre."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", False),
    ]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=2,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=2),
            sequenza=2,
        ),
    ]

    contributi = (
        mersenne_backend.dominio.punteggio.calcola_contributi_squadra_problema(
            mersenne_backend.dominio.gara.Gara(
                penalita_punti_squadra_per_risposta_errata=10
            ),
            consegne,
            squadre,
            squadra_id=1,
            valore_problema=20,
        )
    )

    assert contributi.contatori.risposte_errate == 1
    assert contributi.penalita_punti_per_risposte_errate == -10


def test_contributi_problema_per_squadra_includono_le_ospiti() -> None:
    """La proiezione per problema assegna i punti anche alle squadre ospiti."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "Ospite", True),
    ]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(minutes=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=2,
            corretta=True,
            tempo_gara=dt.timedelta(minutes=2),
            sequenza=2,
        ),
    ]

    contributi = mersenne_backend.dominio.punteggio.calcola_contributi_squadre(
        mersenne_backend.dominio.gara.Gara(),
        consegne,
        squadre,
        valore_problema=20,
    )

    assert set(contributi) == {1, 2}
    assert contributi[1].contatori.risposte_corrette == 1
    assert contributi[1].punti_problema == 20
    assert contributi[2].contatori.risposte_corrette == 1
    assert contributi[2].punti_problema == 20


def test_jolly_moltiplica_solo_le_consegne_successive() -> None:
    """Il jolly moltiplica solo le risposte successive alla scelta."""
    squadre = [mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(minutes=4),
            sequenza=4,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=3),
            sequenza=3,
        ),
    ]

    contributi = (
        mersenne_backend.dominio.punteggio.calcola_contributi_squadra_problema(
            mersenne_backend.dominio.gara.Gara(
                incremento_punti_problema_per_risposta_errata=0
            ),
            consegne,
            squadre,
            squadra_id=1,
            valore_problema=20,
            jolly=mersenne_backend.dominio.jolly.Jolly(
                id=0,
                problema_id=0,
                squadra_id=1,
                tempo_gara=dt.timedelta(minutes=3),
                sequenza=2,
            ),
        )
    )

    assert contributi.punti_problema == 40
    assert contributi.penalita_punti_per_risposte_errate == -30


def test_punti_problema_squadra_sono_assegnati_alla_risposta_corretta() -> None:
    """Il valore del problema entra nel punteggio dopo una risposta corretta."""
    assert (
        mersenne_backend.dominio.punteggio.calcola_punti_problema_squadra(
            24,
            mersenne_backend.dominio.punteggio.ContatoriProblema(
                risposte_corrette=1
            ),
        )
        == 24
    )
    assert (
        mersenne_backend.dominio.punteggio.calcola_punti_problema_squadra(
            24, mersenne_backend.dominio.punteggio.ContatoriProblema()
        )
        == 0
    )


def test_contributi_squadra_gara_mantengono_separati_i_componenti() -> None:
    """L'aggregazione della gara non nasconde l'origine dei punti."""
    contributi = mersenne_backend.dominio.punteggio.calcola_contributi_gara(
        50,
        [
            mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
                contatori=mersenne_backend.dominio.punteggio.ContatoriProblema(),
                punti_problema=20,
                penalita_punti_per_risposte_errate=-10,
                bonus_punti_per_ordine_risposte_corrette=0,
            ),
            mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
                contatori=mersenne_backend.dominio.punteggio.ContatoriProblema(),
                punti_problema=24,
                penalita_punti_per_risposte_errate=-20,
                bonus_punti_per_ordine_risposte_corrette=0,
            ),
        ],
        0,
        0,
    )

    assert contributi == (
        mersenne_backend.dominio.punteggio.ContributiSquadraGara(
            punti_iniziali=50,
            punti_problemi=44,
            penalita_punti_per_risposte_errate=-30,
            bonus_punti_per_ordine_risposte_corrette=0,
            bonus_punti_per_soluzione_completa=0,
            bonus_manuali=0,
        )
    )


def test_punti_iniziali_squadra_usano_il_default_derivato() -> None:
    """Il default iniziale vale dieci punti per problema."""
    assert (
        mersenne_backend.dominio.punteggio.calcola_punti_iniziali_squadra(
            7, None
        )
        == 70
    )
    assert (
        mersenne_backend.dominio.punteggio.calcola_punti_iniziali_squadra(7, 19)
        == 19
    )


def test_contatori_problema_ignorano_le_risposte_ospiti() -> None:
    """Le risposte ospiti non entrano nei contatori della gara."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(1, 1, "Ospite", True),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", False),
    ]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=2,
            corretta=True,
            tempo_gara=dt.timedelta(minutes=2),
            sequenza=2,
        ),
    ]

    assert mersenne_backend.dominio.punteggio.calcola_contatori_problema(
        consegne,
        squadre,
        100 * 60,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=None,
        max_risposte_errate_per_squadra_per_incremento_punti_problema=None,
    ) == mersenne_backend.dominio.punteggio.ContatoriProblema(
        risposte_corrette=1,
        risposte_errate=0,
        risposte_errate_che_aumentano_valore=0,
    )


def test_limite_individuale_conserva_le_penalita() -> None:
    """Il limite individuale esclude incrementi, ma non penalità."""
    squadra = mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=indice,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=indice),
            sequenza=indice,
        )
        for indice in (1, 2, 3)
    ]
    configurazione = mersenne_backend.dominio.gara.Gara(
        incremento_punti_problema_per_risposta_errata=2,
        max_risposte_errate_per_squadra_per_incremento_punti_problema=2,
        penalita_punti_squadra_per_risposta_errata=10,
    )
    contatori = mersenne_backend.dominio.punteggio.calcola_contatori_problema(
        consegne,
        [squadra],
        100 * 60,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=None,
        max_risposte_errate_per_squadra_per_incremento_punti_problema=2,
    )
    contributi = mersenne_backend.dominio.punteggio.calcola_contributi_squadre(
        configurazione, consegne, [squadra], valore_problema=20
    )

    assert contatori.risposte_errate_che_aumentano_valore == 2
    assert contributi[1].penalita_punti_per_risposte_errate == -30
    assert (
        mersenne_backend.dominio.punteggio.calcola_valore_statico_problema(
            configurazione, contatori, valore_iniziale=20
        )
        == 24
    )


def test_seconda_soluzione_blocca_gli_incrementi_per_errore() -> None:
    """La seconda soluzione blocca gli incrementi, non le penalità."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", False),
        mersenne_backend.dominio.squadra.Squadra(3, 3, "Tre", False),
    ]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=indice,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=squadra_id,
            corretta=corretta,
            tempo_gara=dt.timedelta(minutes=indice),
            sequenza=indice,
        )
        for indice, squadra_id, corretta in (
            (1, 1, False),
            (2, 1, True),
            (3, 2, False),
            (4, 2, True),
            (5, 3, False),
        )
    ]
    contatori = mersenne_backend.dominio.punteggio.calcola_contatori_problema(
        consegne,
        squadre,
        100 * 60,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=2,
        max_risposte_errate_per_squadra_per_incremento_punti_problema=None,
    )
    configurazione = mersenne_backend.dominio.gara.Gara(
        incremento_punti_problema_per_risposta_errata=3,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=2,
    )

    assert contatori.risposte_errate_che_aumentano_valore == 2
    assert contatori.risposte_errate == 3
    assert (
        mersenne_backend.dominio.punteggio.calcola_valore_statico_problema(
            configurazione, contatori, valore_iniziale=20
        )
        == 26
    )


def test_contributi_problema_includono_le_risposte_ospiti() -> None:
    """Le squadre ospiti ricevono i propri punti e penalità."""
    squadre = [mersenne_backend.dominio.squadra.Squadra(1, 1, "Ospite", True)]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(minutes=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(minutes=2),
            sequenza=2,
        ),
    ]

    contributi = mersenne_backend.dominio.punteggio.calcola_contributi_squadre(
        mersenne_backend.dominio.gara.Gara(),
        consegne,
        squadre,
        valore_problema=20,
    )

    assert contributi[1].contatori.risposte_corrette == 1
    assert contributi[1].contatori.risposte_errate == 1
    assert contributi[1].punti_problema == 20
    assert contributi[1].penalita_punti_per_risposte_errate == -10


def test_contatori_da_consegne_filtrano_il_problema() -> None:
    """Il calcolo dalle consegne considera soltanto il problema richiesto."""
    squadre = [mersenne_backend.dominio.squadra.Squadra(4, 4, "Quattro", False)]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=1,
            problema_id=1,
            risposta_consegnata=10,
            corretta=False,
            sequenza=1,
            tempo_gara=dt.timedelta(minutes=1),
            squadra_id=4,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=2,
            problema_id=2,
            risposta_consegnata=20,
            corretta=True,
            sequenza=2,
            tempo_gara=dt.timedelta(minutes=2),
            squadra_id=5,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=3,
            problema_id=1,
            risposta_consegnata=11,
            corretta=True,
            sequenza=3,
            tempo_gara=dt.timedelta(minutes=3),
            squadra_id=4,
        ),
    ]

    assert mersenne_backend.dominio.punteggio.calcola_contatori_da_consegne(
        consegne, squadre, problema_id=1, durata_crescita_secondi=100 * 60
    ) == mersenne_backend.dominio.punteggio.ContatoriProblema(
        risposte_corrette=1,
        risposte_errate=1,
        risposte_errate_prima_della_prima_risposta_corretta=1,
        risposte_errate_che_aumentano_valore=1,
    )


def test_contatori_usano_lesito_ricalcolato() -> None:
    """Una revisione retroattiva aggiorna i contatori del problema."""
    squadre = [mersenne_backend.dominio.squadra.Squadra(4, 4, "Quattro", False)]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=1,
            problema_id=1,
            risposta_consegnata=42,
            corretta=False,
            sequenza=1,
            tempo_gara=dt.timedelta(minutes=1),
            squadra_id=4,
        )
    ]
    parametri = {
        1: mersenne_backend.dominio.problema.Problema(
            id=1,
            nome="Problema",
            risposta_corretta=41,
            valore_iniziale=20,
            num=1,
        )
    }
    consegne_ricalcolate = mersenne_backend.dominio.consegna.proietta_consegne(
        consegne,
        [],
        [
            mersenne_backend.dominio.problema.proietta_problema(
                [parametri[1]],
                [
                    mersenne_backend.dominio.problema.RevisioneUnariaProblema(
                        id=1,
                        problema_id=1,
                        num=None,
                        nome=None,
                        risposta_corretta=42,
                        valore_iniziale=None,
                        sequenza=2,
                        revisione_precedente_tipo=None,
                        revisione_precedente_id=None,
                    )
                ],
                [],
                1,
            )
        ],
    )

    assert mersenne_backend.dominio.punteggio.calcola_contatori_da_consegne(
        consegne_ricalcolate,
        squadre,
        problema_id=1,
        durata_crescita_secondi=100 * 60,
    ) == mersenne_backend.dominio.punteggio.ContatoriProblema(
        risposte_corrette=1,
        risposte_errate=0,
        risposte_errate_che_aumentano_valore=0,
    )
