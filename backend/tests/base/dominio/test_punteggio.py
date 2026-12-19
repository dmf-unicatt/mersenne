# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test delle regole pure per il valore dei problemi."""

import datetime as dt
import hashlib

import pytest

import mersenne_backend.dominio.bonus_manuale
import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.gara
import mersenne_backend.dominio.jolly
import mersenne_backend.dominio.punteggio
import mersenne_backend.dominio.squadra


def test_punteggio_rifiuta_consegna_priva_di_esito() -> None:
    """Il calcolo rifiuta una consegna il cui esito non è ancora noto."""
    consegna = mersenne_backend.dominio.consegna.Consegna(
        id=1,
        problema_id=1,
        risposta_consegnata=41,
        corretta=None,
        sequenza=1,
        tempo_gara=dt.timedelta(seconds=1),
        squadra_id=1,
    )

    with pytest.raises(ValueError, match="esito determinato"):
        mersenne_backend.dominio.punteggio.calcola_contatori_per_squadra(
            [consegna],
            [mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)],
        )


def test_punteggio_considera_una_consegna_errata() -> None:
    """Un esito falso continua a rappresentare una risposta errata."""
    consegna = mersenne_backend.dominio.consegna.Consegna(
        id=1,
        problema_id=1,
        risposta_consegnata=40,
        corretta=False,
        sequenza=1,
        tempo_gara=dt.timedelta(seconds=1),
        squadra_id=1,
    )

    contatori = (
        mersenne_backend.dominio.punteggio.calcola_contatori_per_squadra
    )(
        [consegna],
        [mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)],
    )

    assert contatori[1].risposte_errate == 1


def test_contatori_per_squadra_possono_escludere_le_squadre_ospiti() -> None:
    """Il filtro degli ospiti conserva soltanto i contatori ufficiali."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(1, 1, "Ufficiale", False),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "Ospite", True),
    ]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=1,
            problema_id=1,
            risposta_consegnata=1,
            corretta=False,
            squadra_id=1,
            tempo_gara=dt.timedelta(seconds=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=2,
            problema_id=1,
            risposta_consegnata=1,
            corretta=False,
            squadra_id=2,
            tempo_gara=dt.timedelta(seconds=2),
            sequenza=2,
        ),
    ]

    contatori = (
        mersenne_backend.dominio.punteggio.calcola_contatori_per_squadra(
            consegne, squadre, False
        )
    )

    assert contatori[1].risposte_errate == 1
    assert 2 not in contatori


def test_premio_non_assegnato_senza_candidati() -> None:
    """Nessun contributo candidato non assegna il premio."""
    classifica = [
        (
            1,
            mersenne_backend.dominio.punteggio.ContributiSquadraGara(
                punti_iniziali=0,
                punti_problemi=0,
                penalita_punti_per_risposte_errate=0,
                bonus_punti_per_ordine_risposte_corrette=0,
                bonus_punti_per_soluzione_completa=0,
                bonus_manuali=0,
            ),
        )
    ]

    assert (
        mersenne_backend.dominio.punteggio.calcola_premi_migliore_risposta_esclusa_prima_classificata(
            classifica, {}, "migliore_risposta_esclusa_prima_classificata"
        )
        == {}
    )


def test_premio_non_assegnato_con_classifica_vuota() -> None:
    """Una classifica vuota non assegna il premio."""
    assert (
        mersenne_backend.dominio.punteggio.calcola_premi_migliore_risposta_esclusa_prima_classificata(
            [], {}, "migliore_risposta_esclusa_prima_classificata"
        )
        == {}
    )


def test_premio_ignora_contributo_senza_risposta_corretta() -> None:
    """Un contributo senza risposta corretta non è candidato."""
    contributo = mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
        contatori=mersenne_backend.dominio.punteggio.ContatoriProblema(),
        punti_problema=0,
        penalita_punti_per_risposte_errate=0,
        bonus_punti_per_ordine_risposte_corrette=0,
    )
    classifica = [
        (
            1,
            mersenne_backend.dominio.punteggio.ContributiSquadraGara(
                punti_iniziali=0,
                punti_problemi=0,
                penalita_punti_per_risposte_errate=0,
                bonus_punti_per_ordine_risposte_corrette=0,
                bonus_punti_per_soluzione_completa=0,
                bonus_manuali=0,
            ),
        )
    ]

    assert (
        mersenne_backend.dominio.punteggio.calcola_premi_migliore_risposta_esclusa_prima_classificata(
            classifica,
            {1: {1: contributo}},
            "migliore_risposta_esclusa_prima_classificata",
        )
        == {}
    )


def test_premio_ignora_contributo_senza_tempo() -> None:
    """Un contributo senza tempo di risposta non è candidato."""
    contributo = mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
        contatori=mersenne_backend.dominio.punteggio.ContatoriProblema(
            risposte_corrette=1
        ),
        punti_problema=10,
        penalita_punti_per_risposte_errate=0,
        bonus_punti_per_ordine_risposte_corrette=0,
    )
    classifica = [
        (
            1,
            mersenne_backend.dominio.punteggio.ContributiSquadraGara(
                punti_iniziali=0,
                punti_problemi=10,
                penalita_punti_per_risposte_errate=0,
                bonus_punti_per_ordine_risposte_corrette=0,
                bonus_punti_per_soluzione_completa=0,
                bonus_manuali=0,
            ),
        )
    ]

    assert (
        mersenne_backend.dominio.punteggio.calcola_premi_migliore_risposta_esclusa_prima_classificata(
            classifica,
            {1: {1: contributo}},
            "migliore_risposta_esclusa_prima_classificata",
        )
        == {}
    )


@pytest.mark.parametrize(
    ("candidato_precedente", "candidato_successivo", "atteso"),
    (
        ((2, 10, 10, 10), (3, 5, 20, 20), (2, 10)),
        ((2, 10, 10, 10), (3, 20, 20, 20), (3, 20)),
        ((2, 20, 20, 20), (3, 20, 30, 30), (2, 20)),
        ((2, 20, 20, 20), (3, 20, 10, 10), (3, 20)),
        ((2, 20, 10, 10), (3, 20, 10, 20), (2, 20)),
        ((2, 20, 10, 20), (3, 20, 10, 10), (3, 20)),
    ),
)
def test_premio_confronta_criteri_e_scarta_prima_squadra(
    candidato_precedente: tuple[int, int, int, int],
    candidato_successivo: tuple[int, int, int, int],
    atteso: tuple[int, int],
) -> None:
    """Il premio confronta punteggio, tempo e sequenza in modo indipendente."""

    def contributo(
        punti: int, secondi: int, sequenza: int
    ) -> mersenne_backend.dominio.punteggio.ContributiSquadraProblema:
        return mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
            contatori=mersenne_backend.dominio.punteggio.ContatoriProblema(
                risposte_corrette=1,
                tempo_prima_risposta_corretta=dt.timedelta(seconds=secondi),
                sequenza_prima_risposta_corretta=sequenza,
            ),
            punti_problema=punti,
            penalita_punti_per_risposte_errate=0,
            bonus_punti_per_ordine_risposte_corrette=0,
        )

    (
        problema_precedente,
        punti_precedenti,
        tempo_precedente,
        sequenza_precedente,
    ) = candidato_precedente
    (
        problema_successivo,
        punti_successivi,
        tempo_successivo,
        sequenza_successivo,
    ) = candidato_successivo
    contributi = {
        1: {1: contributo(100, 1, 1)},
        problema_precedente: {
            2: contributo(
                punti_precedenti, tempo_precedente, sequenza_precedente
            )
        },
        problema_successivo: {
            2: contributo(
                punti_successivi, tempo_successivo, sequenza_successivo
            )
        },
    }
    classifica = [
        (
            squadra_id,
            mersenne_backend.dominio.punteggio.ContributiSquadraGara(
                punti_iniziali=0,
                punti_problemi=0,
                penalita_punti_per_risposte_errate=0,
                bonus_punti_per_ordine_risposte_corrette=0,
                bonus_punti_per_soluzione_completa=0,
                bonus_manuali=0,
            ),
        )
        for squadra_id in (1, 2, 3)
    ]

    assert (
        mersenne_backend.dominio.punteggio.calcola_premi_migliore_risposta_esclusa_prima_classificata(
            classifica,
            contributi,
            "migliore_risposta_esclusa_prima_classificata",
        )
        == {2: atteso}
    )


def test_bonus_per_risposta_corretta_segue_ordine_e_ospiti() -> None:
    """Gli ospiti ricevono il bonus senza consumare una posizione ufficiale."""
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=10,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=2),
            sequenza=2,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=3),
            sequenza=3,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=2,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=4),
            sequenza=4,
        ),
    ]
    configurazione = mersenne_backend.dominio.gara.Gara(
        bonus_punti_per_ordine_risposte_corrette=(20, 15, 10)
    )

    squadre = [
        mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", False),
        mersenne_backend.dominio.squadra.Squadra(10, 10, "Ospite", True),
    ]

    assert (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_risposta_corretta(
            configurazione, consegne, squadre, 10
        )
        == 20
    )
    assert (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_risposta_corretta(
            configurazione, consegne, squadre, 1
        )
        == 20
    )
    assert (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_risposta_corretta(
            configurazione, consegne, squadre, 2
        )
        == 15
    )


def test_bonus_per_risposta_corretta_non_si_assegna_due_volte() -> None:
    """Una seconda risposta corretta della stessa squadra non dà bonus."""
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=2),
            sequenza=2,
        ),
    ]
    squadre = [mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)]

    assert (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_risposta_corretta(
            mersenne_backend.dominio.gara.Gara(), consegne, squadre, 1
        )
        == 20
    )


def test_bonus_per_risposta_corretta_collettivo_usa_la_prima_risposta() -> None:
    """Il percorso collettivo assegna il bonus una sola volta per squadra."""
    consegne = (
        mersenne_backend.dominio.consegna.Consegna(
            id=1,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=10,
            corretta=False,
            tempo_gara=dt.timedelta(seconds=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=2,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=10,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=2),
            sequenza=2,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=3,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=3),
            sequenza=3,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=4,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=4),
            sequenza=4,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=5,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=2,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=5),
            sequenza=5,
        ),
    )
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", False),
        mersenne_backend.dominio.squadra.Squadra(3, 3, "Tre", False),
        mersenne_backend.dominio.squadra.Squadra(10, 10, "Ospite", True),
    ]
    risultato = (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_risposta_corretta_squadre
    )(
        mersenne_backend.dominio.gara.Gara(
            bonus_punti_per_ordine_risposte_corrette=(20, 15, 10)
        ),
        (consegna for consegna in reversed(consegne)),
        squadre,
    )

    assert risultato == {1: 20, 2: 15, 3: 0, 10: 20}
    assert (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_risposta_corretta(
            mersenne_backend.dominio.gara.Gara(
                bonus_punti_per_ordine_risposte_corrette=(20, 15, 10)
            ),
            consegne,
            squadre,
            999,
        )
        == 0
    )


def test_bonus_per_risposta_corretta_collettivo_gestisce_bonus_vuoti() -> None:
    """Una lista di bonus vuota non altera l'insieme delle squadre."""
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", True),
    ]
    risultato = (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_risposta_corretta_squadre
    )(
        mersenne_backend.dominio.gara.Gara(
            bonus_punti_per_ordine_risposte_corrette=()
        ),
        [],
        squadre,
    )

    assert risultato == {1: 0, 2: 0}


def test_bonus_singolo_ospite_valida_consegne_successive() -> None:
    """Una richiesta ospite continua a validare l'intera cronologia."""
    configurazione = mersenne_backend.dominio.gara.Gara(
        bonus_punti_per_ordine_risposte_corrette=(20,)
    )
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(
            id=1, num=1, nome="Ospite", ospite=True
        )
    ]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=1,
            problema_id=1,
            risposta_consegnata=1,
            corretta=True,
            squadra_id=1,
            tempo_gara=dt.timedelta(seconds=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=2,
            problema_id=1,
            risposta_consegnata=1,
            corretta=True,
            squadra_id=99,
            tempo_gara=dt.timedelta(seconds=2),
            sequenza=2,
        ),
    ]

    with pytest.raises(KeyError):
        mersenne_backend.dominio.punteggio.calcola_bonus_per_risposta_corretta(
            configurazione, consegne, squadre, 1
        )


def test_contributi_problema_separano_bonus_da_valore_e_penalita() -> None:
    """Il bonus ordinato resta separato dagli altri contributi."""
    consegna = mersenne_backend.dominio.consegna.Consegna(
        id=0,
        problema_id=0,
        risposta_consegnata=0,
        squadra_id=1,
        corretta=True,
        tempo_gara=dt.timedelta(seconds=1),
        sequenza=1,
    )

    contributi = (
        mersenne_backend.dominio.punteggio.calcola_contributi_squadra_problema(
            mersenne_backend.dominio.gara.Gara(),
            [consegna],
            [mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)],
            1,
            20,
        )
    )

    assert contributi.punti_problema == 20
    assert contributi.bonus_punti_per_ordine_risposte_corrette == 20
    assert contributi.penalita_punti_per_risposte_errate == 0
    assert (
        mersenne_backend.dominio.punteggio.calcola_punteggio_per_premio(
            None, contributi
        )
        is None
    )
    assert (
        mersenne_backend.dominio.punteggio.calcola_punteggio_per_premio(
            "migliore_risposta_esclusa_prima_classificata", contributi
        )
        == 40
    )


@pytest.mark.parametrize("tempi_consegne", ((1, 3, 4), (2, 2, 2)))
def test_jolly_usa_il_moltiplicatore_configurato(
    tempi_consegne: tuple[int, int, int],
) -> None:
    """Il moltiplicatore configurato vale anche per penalità e bonus."""
    tempo_prima_errata, tempo_corretta_successiva, tempo_errata_successiva = (
        tempi_consegne
    )
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=1,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(seconds=tempo_prima_errata),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=2,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=tempo_corretta_successiva),
            sequenza=3,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=3,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(seconds=tempo_errata_successiva),
            sequenza=4,
        ),
    ]
    jolly = mersenne_backend.dominio.jolly.Jolly(
        id=1,
        problema_id=1,
        squadra_id=1,
        tempo_gara=dt.timedelta(seconds=2),
        sequenza=2,
    )

    contributi = (
        mersenne_backend.dominio.punteggio.calcola_contributi_squadra_problema(
            mersenne_backend.dominio.gara.Gara(moltiplicatore_jolly=3),
            consegne,
            [mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)],
            1,
            20,
            jolly,
        )
    )

    assert contributi.punti_problema == 60
    assert contributi.bonus_punti_per_ordine_risposte_corrette == 60
    assert contributi.penalita_punti_per_risposte_errate == -40
    assert contributi.jolly_utilizzato is True
    assert contributi.punteggio_jolly == 90
    contributi_moltiplicatore_unitario = (
        mersenne_backend.dominio.punteggio.calcola_contributi_squadra_problema(
            mersenne_backend.dominio.gara.Gara(moltiplicatore_jolly=1),
            consegne,
            [mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)],
            1,
            20,
            jolly,
        )
    )
    assert contributi_moltiplicatore_unitario.punti_problema == 20
    assert contributi_moltiplicatore_unitario.jolly_utilizzato is True
    assert contributi_moltiplicatore_unitario.punteggio_jolly == 30


def test_jolly_dopo_soluzione_moltiplica_solo_le_penalita_successive() -> None:
    """Una scelta tardiva non rivaluta la soluzione già assegnata."""
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=1,
            problema_id=1,
            risposta_consegnata=42,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=2,
            problema_id=1,
            risposta_consegnata=42,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=2),
            sequenza=3,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=3,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(seconds=2),
            sequenza=4,
        ),
    ]
    jolly = mersenne_backend.dominio.jolly.Jolly(
        id=1,
        problema_id=1,
        squadra_id=1,
        tempo_gara=dt.timedelta(seconds=2),
        sequenza=2,
    )

    contributi = (
        mersenne_backend.dominio.punteggio.calcola_contributi_squadra_problema(
            mersenne_backend.dominio.gara.Gara(),
            consegne,
            [mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)],
            1,
            20,
            jolly,
        )
    )

    assert contributi.punti_problema == 20
    assert contributi.bonus_punti_per_ordine_risposte_corrette == 20
    assert contributi.penalita_punti_per_risposte_errate == -20
    assert contributi.jolly_utilizzato is True
    assert contributi.punteggio_jolly == -20


def test_jolly_non_moltiplica_la_crescita_dopo_soluzione_precedente() -> None:
    """La prima risposta corretta determina gli incrementi successivi."""
    configurazione = mersenne_backend.dominio.gara.Gara(
        durata_crescita_secondi=120,
        intervallo_incremento_punti_problema_secondi=60,
        incremento_punti_problema_per_intervallo=5,
        blocco_incremento_punti_problema_dopo_soluzioni_corrette=None,
        incremento_punti_problema_per_risposta_errata=0,
    )
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(1, 1, "A", False),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "B", False),
    ]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=1,
            problema_id=1,
            risposta_consegnata=42,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=1),
            sequenza=2,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=2,
            problema_id=1,
            risposta_consegnata=42,
            squadra_id=2,
            corretta=True,
            tempo_gara=dt.timedelta(),
            sequenza=3,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=3,
            problema_id=1,
            risposta_consegnata=42,
            squadra_id=2,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=2),
            sequenza=5,
        ),
    ]
    jolly_a = mersenne_backend.dominio.jolly.Jolly(
        id=1, problema_id=1, squadra_id=1, tempo_gara=dt.timedelta(), sequenza=1
    )
    jolly_b = mersenne_backend.dominio.jolly.Jolly(
        id=2,
        problema_id=1,
        squadra_id=2,
        tempo_gara=dt.timedelta(seconds=1),
        sequenza=4,
    )
    risultati = []
    for secondi in (1, 60, 120):
        tempo = dt.timedelta(seconds=secondi)
        consegne_al_punto = [
            consegna
            for consegna in consegne
            if (consegna.tempo_gara, consegna.sequenza) <= (tempo, 10)
        ]
        contatori = (
            mersenne_backend.dominio.punteggio.calcola_contatori_problema
        )(
            consegne_al_punto,
            squadre,
            configurazione.durata_crescita_secondi,
            blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=(
                configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
            ),
            max_risposte_errate_per_squadra_per_incremento_punti_problema=(
                configurazione.max_risposte_errate_per_squadra_per_incremento_punti_problema
            ),
        )
        contributi_valore = (
            mersenne_backend.dominio.punteggio.calcola_contributi_valore_problema
        )(configurazione, contatori, 20, tempo)
        valore = (
            contributi_valore.valore_iniziale
            + contributi_valore.incremento_punti_per_risposte_errate
            + contributi_valore.crescita_punti_per_tempo
        )
        risultati.append(
            mersenne_backend.dominio.punteggio.calcola_contributi_squadre(
                configurazione,
                consegne_al_punto,
                squadre,
                valore,
                {1: jolly_a, 2: jolly_b},
            )
        )

    assert [risultato[1].punti_problema for risultato in risultati] == [
        40,
        50,
        60,
    ]
    assert [risultato[2].punti_problema for risultato in risultati] == [
        20,
        25,
        30,
    ]
    assert risultati[-1][2].jolly_utilizzato is True


def test_contributi_squadre_riusano_contatori_bonus_e_jolly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il calcolo collettivo non richiama il percorso singolo."""
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=1,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(seconds=1),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=2,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=3),
            sequenza=3,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=3,
            problema_id=1,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=False,
            tempo_gara=dt.timedelta(seconds=4),
            sequenza=4,
        ),
    ]
    jolly = mersenne_backend.dominio.jolly.Jolly(
        id=1,
        problema_id=1,
        squadra_id=1,
        tempo_gara=dt.timedelta(seconds=2),
        sequenza=2,
    )

    def percorso_singolo_non_ammesso(*_args: object, **_kwargs: object) -> int:
        raise AssertionError("il percorso collettivo ha richiamato il singolo")

    monkeypatch.setattr(
        mersenne_backend.dominio.punteggio,
        "calcola_contributi_squadra_problema",
        percorso_singolo_non_ammesso,
    )
    risultato = mersenne_backend.dominio.punteggio.calcola_contributi_squadre(
        mersenne_backend.dominio.gara.Gara(moltiplicatore_jolly=3),
        consegne,
        [
            mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
            mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", False),
        ],
        20,
        {1: jolly},
    )

    assert set(risultato) == {1}
    assert risultato[1].contatori.risposte_corrette == 1
    assert risultato[1].contatori.risposte_errate == 2
    assert risultato[1].punti_problema == 60
    assert risultato[1].bonus_punti_per_ordine_risposte_corrette == 60
    assert risultato[1].penalita_punti_per_risposte_errate == -40
    assert risultato[1].jolly_utilizzato is True


def test_punteggio_per_premio_rifiuta_criterio_sconosciuto() -> None:
    """Un criterio premio sconosciuto viene rifiutato esplicitamente."""
    contributi = mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
        contatori=mersenne_backend.dominio.punteggio.ContatoriProblema(),
        punti_problema=1,
        penalita_punti_per_risposte_errate=0,
        bonus_punti_per_ordine_risposte_corrette=0,
    )

    with pytest.raises(ValueError, match="non supportato"):
        mersenne_backend.dominio.punteggio.calcola_punteggio_per_premio(
            "criterio_sconosciuto", contributi
        )


def test_moltiplicatore_jolly_gestisce_assenza_duplicati_e_chiusura() -> None:
    """Il moltiplicatore considera chiusura e duplicati del jolly."""
    configurazione = mersenne_backend.dominio.gara.Gara()
    jolly = mersenne_backend.dominio.jolly.Jolly(
        id=1,
        squadra_id=1,
        problema_id=1,
        tempo_gara=dt.timedelta(seconds=1),
        sequenza=1,
    )

    assert (
        mersenne_backend.dominio.punteggio.calcola_moltiplicatore_jolly_squadra(
            configurazione, [], 1, None, True
        )
        == 1
    )
    assert (
        mersenne_backend.dominio.punteggio.calcola_moltiplicatore_jolly_squadra(
            configurazione, [jolly], 1, None, False
        )
        == 1
    )
    with pytest.raises(ValueError, match="più di un jolly"):
        mersenne_backend.dominio.punteggio.calcola_moltiplicatore_jolly_squadra(
            configurazione, [jolly, jolly], 1, None, True
        )
    assert (
        mersenne_backend.dominio.punteggio.calcola_moltiplicatore_jolly_squadra(
            configurazione,
            [jolly],
            1,
            mersenne_backend.dominio.consegna.Consegna(
                id=1,
                problema_id=1,
                risposta_consegnata=0,
                squadra_id=1,
                corretta=True,
                tempo_gara=dt.timedelta(seconds=1),
                sequenza=1,
            ),
            True,
        )
        == 1
    )
    assert (
        mersenne_backend.dominio.punteggio.calcola_moltiplicatore_jolly_squadra(
            configurazione,
            [jolly],
            1,
            mersenne_backend.dominio.consegna.Consegna(
                id=1,
                problema_id=1,
                risposta_consegnata=0,
                squadra_id=1,
                corretta=True,
                tempo_gara=dt.timedelta(seconds=1),
                sequenza=2,
            ),
            True,
        )
        == 2
    )
    assert (
        mersenne_backend.dominio.punteggio.calcola_moltiplicatore_jolly_squadra(
            configurazione,
            [
                mersenne_backend.dominio.jolly.Jolly(
                    id=2,
                    squadra_id=1,
                    problema_id=1,
                    tempo_gara=dt.timedelta(seconds=1),
                    sequenza=2,
                )
            ],
            1,
            mersenne_backend.dominio.consegna.Consegna(
                id=1,
                problema_id=1,
                risposta_consegnata=0,
                squadra_id=1,
                corretta=True,
                tempo_gara=dt.timedelta(seconds=1),
                sequenza=1,
            ),
            True,
        )
        == 1
    )


def test_bonus_per_soluzione_completa_richiede_tutti_i_problemi() -> None:
    """Il superbonus non compare finché manca una soluzione corretta."""
    consegne_per_problema = {
        1: [
            mersenne_backend.dominio.consegna.Consegna(
                1, 1, 0, True, 1, dt.timedelta(seconds=1), 1
            ),
            mersenne_backend.dominio.consegna.Consegna(
                2, 1, 0, True, 2, dt.timedelta(seconds=2), 2
            ),
        ],
        2: [
            mersenne_backend.dominio.consegna.Consegna(
                3, 2, 0, True, 3, dt.timedelta(seconds=3), 1
            ),
            mersenne_backend.dominio.consegna.Consegna(
                4, 2, 0, True, 4, dt.timedelta(seconds=4), 2
            ),
        ],
    }
    configurazione = mersenne_backend.dominio.gara.Gara()

    assert (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_soluzione_completa(
            configurazione,
            consegne_per_problema,
            [
                mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
                mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", False),
            ],
            1,
        )
        == 50
    )
    assert (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_soluzione_completa(
            configurazione,
            {1: consegne_per_problema[1], 2: []},
            [mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)],
            1,
        )
        == 0
    )


def test_superbonus_ospite_non_consuma_la_posizione_ufficiale() -> None:
    """Un ospite riceve il bonus corrente senza spostare quello ufficiale."""
    consegne = {
        1: [
            mersenne_backend.dominio.consegna.Consegna(
                1, 1, 0, True, 1, dt.timedelta(seconds=1), 10
            ),
            mersenne_backend.dominio.consegna.Consegna(
                2, 1, 0, True, 2, dt.timedelta(seconds=2), 20
            ),
        ]
    }
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(10, 1, "Ospite", True),
        mersenne_backend.dominio.squadra.Squadra(20, 2, "Ufficiale", False),
    ]
    configurazione = mersenne_backend.dominio.gara.Gara(
        bonus_punti_per_soluzione_completa=(50, 40)
    )

    assert (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_soluzione_completa(
            configurazione, consegne, squadre, 10
        )
        == 50
    )
    assert (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_soluzione_completa(
            configurazione, consegne, squadre, 20
        )
        == 50
    )


def test_superbonus_a_parita_di_tempo_usa_la_sequenza() -> None:
    """A parità di tempo il superbonus segue la sequenza degli eventi."""
    consegne = {
        1: [
            mersenne_backend.dominio.consegna.Consegna(
                1, 1, 0, True, 1, dt.timedelta(seconds=10), 3
            ),
            mersenne_backend.dominio.consegna.Consegna(
                2, 1, 0, True, 2, dt.timedelta(seconds=10), 4
            ),
        ],
        2: [
            mersenne_backend.dominio.consegna.Consegna(
                3, 2, 0, True, 3, dt.timedelta(seconds=20), 4
            ),
            mersenne_backend.dominio.consegna.Consegna(
                4, 2, 0, True, 4, dt.timedelta(seconds=20), 3
            ),
        ],
    }
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(3, 2, "Prima", False),
        mersenne_backend.dominio.squadra.Squadra(4, 1, "Seconda", False),
    ]
    configurazione = mersenne_backend.dominio.gara.Gara(
        bonus_punti_per_soluzione_completa=(50, 40)
    )

    assert (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_soluzione_completa(
            configurazione, consegne, squadre, 3
        )
        == 40
    )
    assert (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_soluzione_completa(
            configurazione, consegne, squadre, 4
        )
        == 50
    )


def test_superbonus_collettivo_ordina_ufficiali_e_ospiti() -> None:
    """Il calcolo collettivo assegna livelli condivisi agli ospiti."""
    configurazione = mersenne_backend.dominio.gara.Gara(
        bonus_punti_per_soluzione_completa=(100, 80)
    )
    consegne = {
        1: (
            consegna
            for consegna in (
                mersenne_backend.dominio.consegna.Consegna(
                    1, 1, 0, True, 1, dt.timedelta(seconds=5), 10
                ),
                mersenne_backend.dominio.consegna.Consegna(
                    2, 1, 0, False, 2, dt.timedelta(seconds=1), 20
                ),
                mersenne_backend.dominio.consegna.Consegna(
                    3, 1, 0, True, 3, dt.timedelta(seconds=2), 20
                ),
                mersenne_backend.dominio.consegna.Consegna(
                    4, 1, 0, True, 4, dt.timedelta(seconds=2), 20
                ),
                mersenne_backend.dominio.consegna.Consegna(
                    5, 1, 0, True, 5, dt.timedelta(seconds=7), 30
                ),
                mersenne_backend.dominio.consegna.Consegna(
                    6, 1, 0, True, 6, dt.timedelta(seconds=8), 40
                ),
                mersenne_backend.dominio.consegna.Consegna(
                    7, 1, 0, True, 7, dt.timedelta(seconds=9), 50
                ),
            )
        ),
        2: (
            consegna
            for consegna in (
                mersenne_backend.dominio.consegna.Consegna(
                    8, 2, 0, True, 8, dt.timedelta(seconds=10), 10
                ),
                mersenne_backend.dominio.consegna.Consegna(
                    9, 2, 0, True, 9, dt.timedelta(seconds=11), 20
                ),
                mersenne_backend.dominio.consegna.Consegna(
                    10, 2, 0, True, 10, dt.timedelta(seconds=12), 30
                ),
                mersenne_backend.dominio.consegna.Consegna(
                    11, 2, 0, True, 11, dt.timedelta(seconds=13), 40
                ),
            )
        ),
    }
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(10, 1, "Ospite 1", True),
        mersenne_backend.dominio.squadra.Squadra(20, 2, "Ufficiale 1", False),
        mersenne_backend.dominio.squadra.Squadra(30, 3, "Ospite 2", True),
        mersenne_backend.dominio.squadra.Squadra(40, 4, "Ufficiale 2", False),
        mersenne_backend.dominio.squadra.Squadra(50, 5, "Incompleta", False),
    ]

    assert (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_soluzione_completa_squadre(
            configurazione, consegne, squadre
        )
        == {10: 100, 20: 100, 30: 80, 40: 80, 50: 0}
    )


def test_contributi_gara_mantengono_separati_i_componenti() -> None:
    """L'aggregazione non somma componenti con significati diversi."""
    contributi = mersenne_backend.dominio.punteggio.calcola_contributi_gara(
        20,
        [
            mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
                contatori=mersenne_backend.dominio.punteggio.ContatoriProblema(
                    risposte_corrette=1
                ),
                punti_problema=35,
                penalita_punti_per_risposte_errate=-10,
                bonus_punti_per_ordine_risposte_corrette=0,
            )
        ],
        0,
        0,
    )

    assert contributi.punti_iniziali == 20
    assert contributi.punti_problemi == 35
    assert contributi.penalita_punti_per_risposte_errate == -10
    assert contributi.punteggio_totale == 45


def test_contributi_squadre_gara_aggregano_tutti_i_problemi() -> None:
    """L'aggregazione raccoglie tutti i problemi senza perdere i componenti."""
    contributi = (
        mersenne_backend.dominio.punteggio.calcola_contributi_squadre_gara
    )(
        {1: 20, 2: 20},
        [
            {
                1: mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
                    contatori=mersenne_backend.dominio.punteggio.ContatoriProblema(
                        risposte_corrette=1
                    ),
                    punti_problema=35,
                    penalita_punti_per_risposte_errate=-10,
                    bonus_punti_per_ordine_risposte_corrette=0,
                ),
                2: mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
                    contatori=mersenne_backend.dominio.punteggio.ContatoriProblema(),
                    punti_problema=0,
                    penalita_punti_per_risposte_errate=-20,
                    bonus_punti_per_ordine_risposte_corrette=0,
                ),
            },
            {
                1: mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
                    contatori=mersenne_backend.dominio.punteggio.ContatoriProblema(
                        risposte_corrette=1
                    ),
                    punti_problema=40,
                    penalita_punti_per_risposte_errate=0,
                    bonus_punti_per_ordine_risposte_corrette=0,
                )
            },
        ],
        {1: 0, 2: 0},
        {1: 0, 2: 0},
    )

    assert contributi[1].punti_iniziali == 20
    assert contributi[1].punti_problemi == 75
    assert contributi[1].penalita_punti_per_risposte_errate == -10
    assert contributi[1].punteggio_totale == 85
    assert contributi[2].punti_problemi == 0
    assert contributi[2].penalita_punti_per_risposte_errate == -20
    assert contributi[2].punteggio_totale == 0


def test_classifica_aggrega_il_superbonus_separatamente() -> None:
    """Il superbonus entra nel totale senza confondersi con gli altri punti."""
    contributi = (
        mersenne_backend.dominio.punteggio.calcola_classifica_squadre_gara
    )(
        {1: 20},
        [
            {
                1: mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
                    contatori=mersenne_backend.dominio.punteggio.ContatoriProblema(),
                    punti_problema=30,
                    penalita_punti_per_risposte_errate=-5,
                    bonus_punti_per_ordine_risposte_corrette=10,
                )
            }
        ],
        {1: 50},
        {1: 0},
    )

    assert contributi[0][1].punti_problemi == 30
    assert contributi[0][1].bonus_punti_per_ordine_risposte_corrette == 10
    assert contributi[0][1].bonus_punti_per_soluzione_completa == 50
    assert contributi[0][1].punteggio_totale == 105


def test_classifica_ordina_per_punteggio_e_poi_per_squadra() -> None:
    """La classifica usa il punteggio totale e un ordine stabile a parità."""
    contributi = {
        3: mersenne_backend.dominio.punteggio.ContributiSquadraGara(
            punti_iniziali=20,
            punti_problemi=30,
            penalita_punti_per_risposte_errate=0,
            bonus_punti_per_ordine_risposte_corrette=0,
            bonus_punti_per_soluzione_completa=0,
            bonus_manuali=0,
        ),
        1: mersenne_backend.dominio.punteggio.ContributiSquadraGara(
            punti_iniziali=20,
            punti_problemi=40,
            penalita_punti_per_risposte_errate=0,
            bonus_punti_per_ordine_risposte_corrette=0,
            bonus_punti_per_soluzione_completa=0,
            bonus_manuali=0,
        ),
        2: mersenne_backend.dominio.punteggio.ContributiSquadraGara(
            punti_iniziali=20,
            punti_problemi=30,
            penalita_punti_per_risposte_errate=0,
            bonus_punti_per_ordine_risposte_corrette=0,
            bonus_punti_per_soluzione_completa=0,
            bonus_manuali=0,
        ),
    }

    classifica = mersenne_backend.dominio.punteggio.ordina_classifica(
        contributi
    )

    assert [squadra_id for squadra_id, _ in classifica] == [1, 2, 3]


def test_classifica_ordina_per_punteggio_algebrico_se_visualizzato_zero() -> (
    None
):
    """A parità visuale a zero prevale il punteggio algebrico maggiore."""
    contributi = {
        squadra_id: mersenne_backend.dominio.punteggio.ContributiSquadraGara(
            punti_iniziali=0,
            punti_problemi=0,
            penalita_punti_per_risposte_errate=-penalita,
            bonus_punti_per_ordine_risposte_corrette=0,
            bonus_punti_per_soluzione_completa=0,
            bonus_manuali=0,
        )
        for squadra_id, penalita in ((1, 0), (2, 5), (3, 10))
    }

    classifica = mersenne_backend.dominio.punteggio.ordina_classifica(
        contributi
    )

    assert [squadra_id for squadra_id, _ in classifica] == [1, 2, 3]
    assert [contributo.punteggio_totale for _, contributo in classifica] == [
        0,
        -5,
        -10,
    ]


def test_bonus_manuali_resta_separato_ma_entra_nel_totale() -> None:
    """Il bonus manuale è separato e contribuisce al punteggio totale."""
    contributi = mersenne_backend.dominio.punteggio.ContributiSquadraGara(
        punti_iniziali=20,
        punti_problemi=30,
        penalita_punti_per_risposte_errate=-5,
        bonus_punti_per_ordine_risposte_corrette=10,
        bonus_punti_per_soluzione_completa=0,
        bonus_manuali=-12,
    )

    assert contributi.bonus_manuali == -12
    assert contributi.punteggio_totale == 43


def test_classifica_con_spareggi_usa_il_punteggio_jolly() -> None:
    """A parità prevale il punteggio del problema jolly configurato."""
    contributi = {
        squadra_id: mersenne_backend.dominio.punteggio.ContributiSquadraGara(
            punti_iniziali=0,
            punti_problemi=100,
            penalita_punti_per_risposte_errate=0,
            bonus_punti_per_ordine_risposte_corrette=0,
            bonus_punti_per_soluzione_completa=0,
            bonus_manuali=0,
        )
        for squadra_id in (1, 2)
    }
    dati = {
        1: mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
            punteggio_jolly=30,
            punteggi_risposte_corrette=(),
            punteggi_problemi=(),
            numero_squadra=1,
            chiave_sorteggio=1,
        ),
        2: mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
            punteggio_jolly=20,
            punteggi_risposte_corrette=(),
            punteggi_problemi=(),
            numero_squadra=2,
            chiave_sorteggio=2,
        ),
    }

    classifica = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi(
            1, contributi, dati, ("punteggio_jolly", "numero_squadra")
        )
    )

    assert [squadra_id for squadra_id, _ in classifica] == [1, 2]


def test_classifica_con_spareggi_usa_i_punteggi_delle_risposte() -> None:
    """A parità prevale la risposta corretta con il punteggio maggiore."""
    contributi = {
        squadra_id: mersenne_backend.dominio.punteggio.ContributiSquadraGara(
            punti_iniziali=0,
            punti_problemi=100,
            penalita_punti_per_risposte_errate=0,
            bonus_punti_per_ordine_risposte_corrette=0,
            bonus_punti_per_soluzione_completa=0,
            bonus_manuali=0,
        )
        for squadra_id in (1, 2)
    }
    dati = {
        1: mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
            punteggio_jolly=20,
            punteggi_risposte_corrette=(45, 30),
            punteggi_problemi=(),
            numero_squadra=1,
            chiave_sorteggio=1,
        ),
        2: mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
            punteggio_jolly=20,
            punteggi_risposte_corrette=(40, 35),
            punteggi_problemi=(),
            numero_squadra=2,
            chiave_sorteggio=2,
        ),
    }

    classifica = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi(
            1,
            contributi,
            dati,
            ("punteggio_jolly", "punteggi_risposte_corrette", "numero_squadra"),
        )
    )

    assert [squadra_id for squadra_id, _ in classifica] == [1, 2]


def test_classifica_con_spareggi_usa_numero_squadra_revisionato() -> None:
    """A parità usa il numero corrente, non l'identificativo persistente."""
    contributi = {
        squadra_id: mersenne_backend.dominio.punteggio.ContributiSquadraGara(
            punti_iniziali=0,
            punti_problemi=100,
            penalita_punti_per_risposte_errate=0,
            bonus_punti_per_ordine_risposte_corrette=0,
            bonus_punti_per_soluzione_completa=0,
            bonus_manuali=0,
        )
        for squadra_id in (1, 2)
    }
    dati = {
        1: mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
            punteggio_jolly=0,
            punteggi_risposte_corrette=(),
            punteggi_problemi=(),
            numero_squadra=2,
            chiave_sorteggio=101,
        ),
        2: mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
            punteggio_jolly=0,
            punteggi_risposte_corrette=(),
            punteggi_problemi=(),
            numero_squadra=1,
            chiave_sorteggio=102,
        ),
    }

    classifica = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi(
            1, contributi, dati, ("numero_squadra",)
        )
    )

    assert [squadra_id for squadra_id, _ in classifica] == [2, 1]


def test_classifica_con_spareggio_sorteggio_deterministico_per_gruppo() -> None:
    """Il sorteggio stabile agisce solo sul gruppo ancora in parità."""
    contributi = {
        squadra_id: mersenne_backend.dominio.punteggio.ContributiSquadraGara(
            punti_iniziali=0,
            punti_problemi=100 if squadra_id < 4 else 90,
            penalita_punti_per_risposte_errate=0,
            bonus_punti_per_ordine_risposte_corrette=0,
            bonus_punti_per_soluzione_completa=0,
            bonus_manuali=0,
        )
        for squadra_id in (1, 2, 3, 4)
    }
    dati = {
        squadra_id: mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
            punteggio_jolly=0,
            punteggi_risposte_corrette=(),
            punteggi_problemi=(),
            numero_squadra=squadra_id,
            chiave_sorteggio=squadra_id,
        )
        for squadra_id in contributi
    }

    classifica = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi(
            1, contributi, dati, ()
        )
    )
    classifica_ripetuta = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi(
            1, dict(reversed(tuple(contributi.items()))), dati, ()
        )
    )

    assert [squadra_id for squadra_id, _ in classifica] == [3, 1, 2, 4]
    assert [squadra_id for squadra_id, _ in classifica_ripetuta] == [3, 1, 2, 4]


def test_classifica_con_sorteggio_dipende_dalla_gara_e_dalle_squadre() -> None:
    """Il risultato cambia quando cambia il gruppo o la gara di riferimento."""
    contributi = {
        squadra_id: mersenne_backend.dominio.punteggio.ContributiSquadraGara(
            punti_iniziali=0,
            punti_problemi=100,
            penalita_punti_per_risposte_errate=0,
            bonus_punti_per_ordine_risposte_corrette=0,
            bonus_punti_per_soluzione_completa=0,
            bonus_manuali=0,
        )
        for squadra_id in (1, 2, 3)
    }
    dati = {
        squadra_id: mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
            punteggio_jolly=0,
            punteggi_risposte_corrette=(),
            punteggi_problemi=(),
            numero_squadra=squadra_id,
            chiave_sorteggio=squadra_id,
        )
        for squadra_id in contributi
    }

    classifica_gara_1 = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi(
            1, contributi, dati, ()
        )
    )
    classifica_gara_2 = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi(
            2, contributi, dati, ()
        )
    )
    contributi_con_quattro = dict(contributi)
    contributi_con_quattro[4] = contributi[1]
    dati_con_quattro = dict(dati)
    dati_con_quattro[4] = dati[1]
    classifica_con_quattro = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi(
            1, contributi_con_quattro, dati_con_quattro, ()
        )
    )

    assert [squadra_id for squadra_id, _ in classifica_gara_1] == [3, 1, 2]
    assert [squadra_id for squadra_id, _ in classifica_gara_2] == [2, 1, 3]
    assert [squadra_id for squadra_id, _ in classifica_con_quattro] == [
        1,
        4,
        3,
        2,
    ]


def test_sorteggio_usa_le_chiavi_e_non_gli_id_orm() -> None:
    """La formula usa chiavi persistenti e produce un risultato noto."""
    contributi = {
        identificativo: (
            mersenne_backend.dominio.punteggio.ContributiSquadraGara(
                punti_iniziali=0,
                punti_problemi=100,
                penalita_punti_per_risposte_errate=0,
                bonus_punti_per_ordine_risposte_corrette=0,
                bonus_punti_per_soluzione_completa=0,
                bonus_manuali=0,
            )
        )
        for identificativo in (101, 202, 303)
    }
    chiavi = {101: 11, 202: 22, 303: 33}
    dati = {
        identificativo: mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
            punteggio_jolly=0,
            punteggi_risposte_corrette=(),
            punteggi_problemi=(),
            numero_squadra=numero,
            chiave_sorteggio=chiavi[identificativo],
        )
        for numero, identificativo in enumerate(contributi, start=1)
    }
    seed = hashlib.sha256(b"77:11,22,33").hexdigest()
    atteso_chiavi = sorted(
        chiavi.values(),
        key=lambda chiave: hashlib.sha256(
            f"{seed}:{chiave}".encode("ascii")
        ).digest(),
    )
    risultato = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi(
            77, contributi, dati, ()
        )
    )
    assert [chiavi[identificativo] for identificativo, _ in risultato] == (
        atteso_chiavi
    )

    contributi_rinumerati = {
        1001: contributi[101],
        2002: contributi[202],
        3003: contributi[303],
    }
    dati_rinumerati = {1001: dati[101], 2002: dati[202], 3003: dati[303]}
    risultato_rinumerato = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi(
            77, contributi_rinumerati, dati_rinumerati, ()
        )
    )
    assert [
        chiavi[{1001: 101, 2002: 202, 3003: 303}[identificativo]]
        for identificativo, _ in risultato_rinumerato
    ] == atteso_chiavi


def test_sorteggio_conserva_distinzioni_del_criterio_precedente() -> None:
    """Il sorteggio non altera le distinzioni già ottenute dal jolly."""
    contributi = {
        squadra_id: mersenne_backend.dominio.punteggio.ContributiSquadraGara(
            punti_iniziali=0,
            punti_problemi=100,
            penalita_punti_per_risposte_errate=0,
            bonus_punti_per_ordine_risposte_corrette=0,
            bonus_punti_per_soluzione_completa=0,
            bonus_manuali=0,
        )
        for squadra_id in (1, 2, 3)
    }
    dati = {
        1: mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
            punteggio_jolly=30,
            punteggi_risposte_corrette=(),
            punteggi_problemi=(),
            numero_squadra=1,
            chiave_sorteggio=1,
        ),
        2: mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
            punteggio_jolly=20,
            punteggi_risposte_corrette=(),
            punteggi_problemi=(),
            numero_squadra=2,
            chiave_sorteggio=2,
        ),
        3: mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
            punteggio_jolly=10,
            punteggi_risposte_corrette=(),
            punteggi_problemi=(),
            numero_squadra=3,
            chiave_sorteggio=3,
        ),
    }

    classifica = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi(
            1, contributi, dati, ("punteggio_jolly",)
        )
    )

    assert [squadra_id for squadra_id, _ in classifica] == [1, 2, 3]


def test_classifica_supporta_problemi_risolti_ed_errori() -> None:
    """I criteri storici usano i contatori della squadra."""
    contributi = {
        1: mersenne_backend.dominio.punteggio.ContributiSquadraGara(
            punti_iniziali=0,
            punti_problemi=100,
            penalita_punti_per_risposte_errate=0,
            bonus_punti_per_ordine_risposte_corrette=0,
            bonus_punti_per_soluzione_completa=0,
            bonus_manuali=0,
        ),
        2: mersenne_backend.dominio.punteggio.ContributiSquadraGara(
            punti_iniziali=0,
            punti_problemi=100,
            penalita_punti_per_risposte_errate=0,
            bonus_punti_per_ordine_risposte_corrette=0,
            bonus_punti_per_soluzione_completa=0,
            bonus_manuali=0,
        ),
    }
    dati = {
        1: mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
            punteggio_jolly=0,
            punteggi_risposte_corrette=(),
            punteggi_problemi=(),
            numero_squadra=1,
            chiave_sorteggio=1,
            numero_problemi_risolti=3,
            numero_risposte_errate=2,
        ),
        2: mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
            punteggio_jolly=0,
            punteggi_risposte_corrette=(),
            punteggi_problemi=(),
            numero_squadra=2,
            chiave_sorteggio=2,
            numero_problemi_risolti=3,
            numero_risposte_errate=4,
        ),
    }

    classifica = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi(
            1,
            contributi,
            dati,
            ("numero_problemi_risolti", "numero_risposte_errate"),
        )
    )

    assert [squadra_id for squadra_id, _ in classifica] == [1, 2]


def test_sorteggio_riordina_soltanto_il_sottogruppo_pari() -> None:
    """Il sorteggio finale non sposta la squadra già distinta."""
    contributi = {
        squadra_id: mersenne_backend.dominio.punteggio.ContributiSquadraGara(
            punti_iniziali=0,
            punti_problemi=100,
            penalita_punti_per_risposte_errate=0,
            bonus_punti_per_ordine_risposte_corrette=0,
            bonus_punti_per_soluzione_completa=0,
            bonus_manuali=0,
        )
        for squadra_id in (1, 2, 3)
    }
    dati = {
        squadra_id: mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
            punteggio_jolly=30 if squadra_id == 1 else 20,
            punteggi_risposte_corrette=(),
            punteggi_problemi=(),
            numero_squadra=squadra_id,
            chiave_sorteggio=squadra_id,
        )
        for squadra_id in contributi
    }

    classifica = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi(
            1, contributi, dati, ("punteggio_jolly",)
        )
    )

    assert [squadra_id for squadra_id, _ in classifica] == [1, 3, 2]


def test_contributi_gara_rifiutano_squadra_non_inizializzata() -> None:
    """I contributi non possono introdurre squadre non inizializzate."""
    with pytest.raises(ValueError, match="non ha punti iniziali"):
        mersenne_backend.dominio.punteggio.calcola_contributi_squadre_gara(
            {1: 20},
            [
                {
                    2: (
                        mersenne_backend.dominio.punteggio.ContributiSquadraProblema
                    )(
                        contatori=mersenne_backend.dominio.punteggio.ContatoriProblema(),
                        punti_problema=0,
                        penalita_punti_per_risposte_errate=0,
                        bonus_punti_per_ordine_risposte_corrette=0,
                    )
                }
            ],
            {1: 0, 2: 0},
            {1: 0, 2: 0},
        )


def test_classifica_aggrega_e_ordina_i_contributi() -> None:
    """La classifica completa combina aggregazione e ordinamento."""
    classifica = (
        mersenne_backend.dominio.punteggio.calcola_classifica_squadre_gara
    )(
        {1: 20, 2: 20},
        [
            {
                1: mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
                    contatori=mersenne_backend.dominio.punteggio.ContatoriProblema(),
                    punti_problema=10,
                    penalita_punti_per_risposte_errate=0,
                    bonus_punti_per_ordine_risposte_corrette=0,
                ),
                2: mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
                    contatori=mersenne_backend.dominio.punteggio.ContatoriProblema(),
                    punti_problema=30,
                    penalita_punti_per_risposte_errate=-5,
                    bonus_punti_per_ordine_risposte_corrette=0,
                ),
            }
        ],
        {1: 0, 2: 0},
        {1: 0, 2: 0},
    )

    assert [squadra_id for squadra_id, _ in classifica] == [2, 1]
    assert classifica[0][1].punteggio_totale == 45
    assert classifica[1][1].punteggio_totale == 30


def test_classifica_senza_squadre_e_vuota() -> None:
    """Una gara senza squadre produce una classifica vuota."""
    classifica = (
        mersenne_backend.dominio.punteggio.calcola_classifica_squadre_gara(
            {}, [], {}, {}
        )
    )

    assert classifica == []


def test_crescita_temporale_si_arresta_alla_fine_della_fase() -> None:
    """La crescita si ferma alla fine della fase configurata."""
    configurazione = mersenne_backend.dominio.gara.Gara(
        durata_secondi=7200, durata_crescita_secondi=6000
    )

    incremento = (
        mersenne_backend.dominio.punteggio.calcola_incremento_temporale_problema
    )(configurazione, dt.timedelta(minutes=40))

    assert incremento == 40


@pytest.mark.parametrize(
    ("secondi", "incremento_atteso"), ((5999, 99), (6000, 100), (6001, 100))
)
def test_crescita_temporale_rispetta_gli_estremi_della_fase(
    secondi: int, incremento_atteso: int
) -> None:
    """La crescita include l'estremo finale della fase e non lo supera."""
    configurazione = mersenne_backend.dominio.gara.Gara(
        durata_secondi=7200, durata_crescita_secondi=6000
    )

    incremento = (
        mersenne_backend.dominio.punteggio.calcola_incremento_temporale_problema
    )(configurazione, dt.timedelta(seconds=secondi))

    assert incremento == incremento_atteso


@pytest.mark.parametrize(
    ("secondi", "incremento_atteso"), ((59, 0), (60, 1), (61, 1))
)
def test_crescita_temporale_si_blocca_al_tempo_della_soluzione(
    secondi: int, incremento_atteso: int
) -> None:
    """Il blocco include l'incremento maturato.

    L'incremento maturato nello stesso istante della soluzione è incluso.
    """
    configurazione = mersenne_backend.dominio.gara.Gara()

    incremento = (
        mersenne_backend.dominio.punteggio.calcola_incremento_temporale_problema
    )(configurazione, dt.timedelta(seconds=secondi), dt.timedelta(seconds=60))

    assert incremento == incremento_atteso


def test_crescita_temporale_si_arresta_al_limite_configurato() -> None:
    """La crescita si ferma alla soglia temporale configurata."""
    configurazione = mersenne_backend.dominio.gara.Gara()

    incremento = (
        mersenne_backend.dominio.punteggio.calcola_incremento_temporale_problema
    )(configurazione, dt.timedelta(minutes=40), dt.timedelta(minutes=15))

    assert incremento == 15


def test_crescita_temporale_non_supera_un_blocco_non_allineato() -> None:
    """La crescita non conta periodi iniziati dopo la soglia configurata."""
    configurazione = mersenne_backend.dominio.gara.Gara(
        intervallo_incremento_punti_problema_secondi=11,
        incremento_punti_problema_per_intervallo=3,
    )

    incremento = (
        mersenne_backend.dominio.punteggio.calcola_incremento_temporale_problema
    )(configurazione, dt.timedelta(seconds=40), dt.timedelta(seconds=15))

    assert incremento == 3


def test_crescita_temporale_usa_l_intervallo_configurato() -> None:
    """La crescita usa l'intervallo temporale configurato."""
    configurazione = mersenne_backend.dominio.gara.Gara(
        intervallo_incremento_punti_problema_secondi=11,
        incremento_punti_problema_per_intervallo=3,
    )

    incremento = (
        mersenne_backend.dominio.punteggio.calcola_incremento_temporale_problema
    )(configurazione, dt.timedelta(minutes=4))

    assert incremento == 63


@pytest.mark.parametrize("tempo_gara", (dt.timedelta(minutes=-1),))
def test_crescita_temporale_rifiuta_tempo_negativo(
    tempo_gara: dt.timedelta,
) -> None:
    """Un tempo negativo non può entrare nel calcolo."""
    with pytest.raises(ValueError, match="non può essere negativo"):
        mersenne_backend.dominio.punteggio.calcola_incremento_temporale_problema(
            mersenne_backend.dominio.gara.Gara(), tempo_gara
        )


def test_calcola_punteggi_delle_risposte_corrette() -> None:
    """Calcola i punteggi individuali usati dallo spareggio di Cesenatico."""
    configurazione = mersenne_backend.dominio.gara.Gara(
        incremento_punti_problema_per_intervallo=1,
        incremento_punti_problema_per_risposta_errata=0,
    )
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=1,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=10),
            sequenza=1,
        ),
        mersenne_backend.dominio.consegna.Consegna(
            id=0,
            problema_id=0,
            risposta_consegnata=0,
            squadra_id=2,
            corretta=True,
            tempo_gara=dt.timedelta(seconds=20),
            sequenza=2,
        ),
    ]

    punteggi = (
        mersenne_backend.dominio.punteggio.calcola_punteggi_risposte_corrette(
            configurazione,
            consegne,
            [
                mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
                mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", False),
            ],
            40,
            {},
        )
    )

    assert punteggi == {1: (60,), 2: (55,)}


def test_calcola_punteggi_senza_consegne_restituisce_mappa_vuota() -> None:
    """Una cronologia vuota evita l'ordinamento senza saltare la validazione."""
    punteggi = (
        mersenne_backend.dominio.punteggio.calcola_punteggi_risposte_corrette(
            mersenne_backend.dominio.gara.Gara(),
            [],
            [mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)],
            40,
            {},
        )
    )

    assert punteggi == {}


def test_punteggi_solo_risposte_errate_mappa_vuota() -> None:
    """Le sole risposte errate non richiedono la scansione ordinata."""
    consegna = mersenne_backend.dominio.consegna.Consegna(
        1, 1, 0, False, 1, dt.timedelta(seconds=1), 1
    )
    punteggi = (
        mersenne_backend.dominio.punteggio.calcola_punteggi_risposte_corrette(
            mersenne_backend.dominio.gara.Gara(),
            (consegna,),
            [mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)],
            40,
            {},
        )
    )

    assert punteggi == {}


def test_calcola_punteggi_risposte_corrette_condivide_prefissi_e_parita() -> (
    None
):
    """Il punteggio storico include il gruppo completo del punto autorevole."""
    configurazione = mersenne_backend.dominio.gara.Gara(
        durata_secondi=300,
        durata_crescita_secondi=120,
        intervallo_incremento_punti_problema_secondi=60,
        incremento_punti_problema_per_intervallo=1,
        incremento_punti_problema_per_risposta_errata=2,
        blocco_incremento_punti_problema_dopo_soluzioni_corrette=2,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=None,
        max_risposte_errate_per_squadra_per_incremento_punti_problema=None,
        bonus_punti_per_ordine_risposte_corrette=(20, 15),
        moltiplicatore_jolly=2,
    )
    squadre = [
        mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", False),
        mersenne_backend.dominio.squadra.Squadra(3, 3, "Ospite", True),
    ]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            1, 1, 0, False, 1, dt.timedelta(seconds=30), 1
        ),
        mersenne_backend.dominio.consegna.Consegna(
            2, 1, 0, True, 1, dt.timedelta(seconds=60), 1
        ),
        mersenne_backend.dominio.consegna.Consegna(
            3, 1, 0, False, 1, dt.timedelta(seconds=60), 2
        ),
        mersenne_backend.dominio.consegna.Consegna(
            4, 1, 0, True, 3, dt.timedelta(seconds=90), 3
        ),
        mersenne_backend.dominio.consegna.Consegna(
            5, 1, 0, True, 4, dt.timedelta(seconds=90), 2
        ),
    ]
    jolly = {
        1: mersenne_backend.dominio.jolly.Jolly(
            1, 1, 1, dt.timedelta(seconds=20), 0
        )
    }

    punteggi = (
        mersenne_backend.dominio.punteggio.calcola_punteggi_risposte_corrette(
            configurazione, reversed(consegne), squadre, 10, jolly
        )
    )

    assert punteggi == {1: (70,), 3: (30,), 2: (30,)}


def test_calcola_punteggi_risposte_corrette_non_ricalcola_i_prefissi(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il percorso storico non richiama i calcoli completi per ogni squadra."""
    configurazione = mersenne_backend.dominio.gara.Gara()
    squadre = [mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)]
    consegne = [
        mersenne_backend.dominio.consegna.Consegna(
            1, 1, 0, True, 1, dt.timedelta(seconds=1), 1
        )
    ]

    def percorso_non_atteso(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("percorso storico ripetuto")

    monkeypatch.setattr(
        mersenne_backend.dominio.punteggio,
        "calcola_valore_problema_al_tempo",
        percorso_non_atteso,
    )
    monkeypatch.setattr(
        mersenne_backend.dominio.punteggio,
        "calcola_contatori_problema",
        percorso_non_atteso,
    )
    monkeypatch.setattr(
        mersenne_backend.dominio.punteggio,
        "calcola_bonus_per_risposta_corretta",
        percorso_non_atteso,
    )

    assert (
        mersenne_backend.dominio.punteggio.calcola_punteggi_risposte_corrette(
            configurazione, consegne, squadre, 20, {}
        )
        == {1: (40,)}
    )


def test_bonus_manuale_conserva_squadra_punti_e_sequenza() -> None:
    """Il bonus manuale conserva squadra, punti e sequenza."""
    bonus = mersenne_backend.dominio.bonus_manuale.BonusManuale(
        squadra_id=4, punti=-98, id=1, tempo_gara=dt.timedelta(), sequenza=12
    )

    assert bonus.squadra_id == 4
    assert bonus.punti == -98
    assert bonus.sequenza == 12


def test_rami_di_validazione_del_calcolo_punteggio() -> None:
    """Verifica i limiti e i dati mancanti dei calcoli del punteggio."""
    contributi = {
        1: mersenne_backend.dominio.punteggio.ContributiSquadraGara(
            punti_iniziali=0,
            punti_problemi=0,
            penalita_punti_per_risposte_errate=0,
            bonus_punti_per_ordine_risposte_corrette=0,
            bonus_punti_per_soluzione_completa=0,
            bonus_manuali=0,
        )
    }
    dati = {}
    with pytest.raises(ValueError, match="coprire tutte"):
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi(
            1, contributi, dati, ()
        )

    dati[1] = mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
        punteggio_jolly=0,
        punteggi_risposte_corrette=(),
        punteggi_problemi=(),
        numero_squadra=1,
        chiave_sorteggio=1,
    )
    with pytest.raises(ValueError, match="non supportato"):
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi(
            1, contributi, dati, ("criterio_sconosciuto",)
        )
    with pytest.raises(ValueError, match="non può essere negativo"):
        mersenne_backend.dominio.punteggio.calcola_punti_iniziali_squadra(
            -1, None
        )
    with pytest.raises(ValueError, match="non può essere negativo"):
        mersenne_backend.dominio.punteggio.calcola_incremento_temporale_problema(
            mersenne_backend.dominio.gara.Gara(),
            dt.timedelta(),
            dt.timedelta(minutes=-1),
        )
    assert (
        mersenne_backend.dominio.punteggio.calcola_tempo_blocco_crescita_problema(
            [], [], None
        )
        is None
    )


def test_valore_statico_rifiuta_contatori_privi_di_incrementi() -> None:
    """Il valore statico richiede contatori cronologici completi."""
    with pytest.raises(ValueError, match="contatori cronologici"):
        mersenne_backend.dominio.punteggio.calcola_valore_statico_problema(
            mersenne_backend.dominio.gara.Gara(),
            mersenne_backend.dominio.punteggio.ContatoriProblema(
                risposte_errate_che_aumentano_valore=None
            ),
            20,
        )


def test_incremento_per_errori_rifiuta_contatori_privi_di_incrementi() -> None:
    """L'incremento per errore richiede contatori cronologici completi."""
    with pytest.raises(ValueError, match="contatori cronologici"):
        mersenne_backend.dominio.punteggio.calcola_incremento_punti_per_risposte_errate(
            mersenne_backend.dominio.gara.Gara(),
            mersenne_backend.dominio.punteggio.ContatoriProblema(
                risposte_errate_che_aumentano_valore=None
            ),
        )


def test_bonus_soluzione_completa_non_assegna_posizioni_assenti() -> None:
    """Una posizione oltre i bonus configurati non assegna punti."""
    consegna = mersenne_backend.dominio.consegna.Consegna(
        id=1,
        problema_id=1,
        risposta_consegnata=1,
        squadra_id=1,
        corretta=True,
        tempo_gara=dt.timedelta(seconds=1),
        sequenza=1,
    )
    assert (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_soluzione_completa(
            mersenne_backend.dominio.gara.Gara(
                bonus_punti_per_soluzione_completa=()
            ),
            {1: [consegna]},
            [mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False)],
            1,
        )
        == 0
    )


def test_superbonus_senza_problemi_restituisce_zero() -> None:
    """Senza problemi non si assegna il superbonus."""
    assert (
        mersenne_backend.dominio.punteggio.calcola_bonus_per_soluzione_completa(
            mersenne_backend.dominio.gara.Gara(), {}, [], 1
        )
        == 0
    )
