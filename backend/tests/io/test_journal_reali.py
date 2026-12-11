# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Regressioni riproducibili sui journal r25013 archiviati."""

import datetime as dt
import hashlib
import json
import pathlib
import typing

import pytest

import mersenne_backend.io.importazione_journal
import mersenne_backend.io.json

_PERCORSO_ARCHIVIO = pathlib.Path(__file__).parents[1] / "data"
_JOURNAL_ATTESI = {
    "2023/disfida.journal": (806, 707, 7290),
    "2024/DMFsfida.journal": (136, 136, 5425),
    "2024/disfida.journal": (802, 702, 7284),
    "2024/february_9_short_run.journal": (18, 10, 484),
    "2025/DreaMsfida.journal": (167, 167, 5404),
    "2025/disfida.journal": (742, 742, 7289),
    "2025/disfida_femminile.journal": (354, 354, 7200),
    "2025/smartematica.journal": (680, 680, 6084),
    "2026/DreaMsfida.journal": (86, 86, 6052),
    "2026/disfida.journal": (801, 801, 7250),
    "2026/smartematica.journal": (374, 374, 6038),
}
_OPERAZIONI_ATTESE = {
    "2023/disfida.journal": (
        704,
        "13acaf494c5d9c1fc4416a985b1ad5b67daa57198e68c1388cc36cec5ba19da3",
    ),
    "2024/DMFsfida.journal": (
        134,
        "92c7e3ce3cc6631f49156483784d49e43d07fea967bd1d5cb04207e998fc0f15",
    ),
    "2024/disfida.journal": (
        698,
        "8d1378a8dc1adcd1bee51e4ac13607ed4668f4157262dce2228d96ecee40709b",
    ),
    "2024/february_9_short_run.journal": (
        7,
        "7b30772dd75d6e75fe25233d6a528585717f0055afe67dca4dafb4153708ada5",
    ),
    "2025/DreaMsfida.journal": (
        165,
        "276d54623812af6dda36cd0c82b68fc208c04d9cf796cb9ea6ee02aab5894ebf",
    ),
    "2025/disfida.journal": (
        740,
        "6356bd39fe82c8ea51221776202f4dc9026e874b66d137311c3c414b9de08e3f",
    ),
    "2025/disfida_femminile.journal": (
        352,
        "38ad38d1b1055920912ee2fc4a72944dcb49ac9ef9b91f45b45f251f12e85d3a",
    ),
    "2025/smartematica.journal": (
        678,
        "e5b1eda9126fb35b471dd03a9fbdde43ccb0464fcb8f2439e9f9ccf8fd9aac4f",
    ),
    "2026/DreaMsfida.journal": (
        84,
        "0fce442f1030d8eac750ebfb44f26ca2629dc4eea10fcb42190448adf6ef5ba5",
    ),
    "2026/disfida.journal": (
        799,
        "d608ff42aa8135a0ffad54015b8557b3426c590568835e7af044f282a97fcd05",
    ),
    "2026/smartematica.journal": (
        372,
        "d71a2bb5d9a71e7bafa009ecb85fc6f1c1210d55cd597f3ee68af1f4143d8b24",
    ),
}

_SETUP_ATTESO = {
    "2023/disfida.journal": (
        7200,
        6000,
        37,
        0,
        21,
        (20, 15, 10, 8, 6, 5, 4, 3, 2, 1),
        (100, 60, 40, 30, 20, 10),
        20,
        210,
        4,
    ),
    "2024/DMFsfida.journal": (
        5400,
        4200,
        12,
        0,
        16,
        (20, 15, 10, 8, 6, 5, 4, 3, 2, 1),
        (100, 60, 40, 30, 20, 10),
        40,
        160,
        3,
    ),
    "2024/disfida.journal": (
        7200,
        6000,
        34,
        0,
        21,
        (5, 3, 2),
        (100, 60, 40, 30, 20, 10),
        40,
        210,
        2,
    ),
    "2024/february_9_short_run.journal": (
        7200,
        6000,
        26,
        0,
        21,
        (20, 15, 10, 8, 6, 5, 4, 3, 2, 1),
        (100, 60, 40, 30, 20, 10),
        20,
        210,
        4,
    ),
    "2025/DreaMsfida.journal": (
        5400,
        4200,
        11,
        0,
        16,
        (20, 15, 10, 8, 6, 5, 4, 3, 2, 1),
        (100, 60, 40, 30, 20, 10),
        20,
        160,
        2,
    ),
    "2025/disfida.journal": (
        7200,
        6000,
        36,
        0,
        21,
        (5, 3, 2),
        (50, 40, 30, 20, 10),
        20,
        210,
        3,
    ),
    "2025/disfida_femminile.journal": (
        7200,
        6000,
        19,
        0,
        21,
        (20, 15, 10, 8, 6, 5, 4, 3, 2, 1),
        (100, 60, 40, 30, 20, 10),
        20,
        210,
        3,
    ),
    "2025/smartematica.journal": (
        6000,
        6000,
        19,
        0,
        26,
        (20, 15, 10, 8, 6, 5, 4, 3, 2, 1),
        (100, 60, 40, 30, 20, 10),
        20,
        260,
        3,
    ),
    "2026/DreaMsfida.journal": (
        6000,
        4800,
        7,
        0,
        21,
        (5, 3, 2),
        (50, 30, 20),
        20,
        None,
        2,
    ),
    "2026/disfida.journal": (
        7200,
        6000,
        38,
        0,
        21,
        (5, 3, 2),
        (50, 40, 30, 20, 10),
        20,
        None,
        3,
    ),
    "2026/smartematica.journal": (
        6000,
        4800,
        16,
        0,
        24,
        (20, 15, 10, 8, 6, 5, 4, 3, 2, 1),
        (100, 60, 40, 30, 20, 10),
        20,
        None,
        4,
    ),
}


def _digest_operazioni(documento: object) -> tuple[int, str]:
    """Calcola il digest indipendente delle operazioni rappresentate."""
    documento = typing.cast(
        "mersenne_backend.io.json.DocumentoJsonNativo", documento
    )
    numeri_squadre = {
        squadra.riferimento: squadra.num for squadra in documento.squadre
    }
    numeri_problemi = {
        problema.riferimento: problema.num for problema in documento.problemi
    }
    operazioni: list[list[object]] = []
    for elemento in documento.cronologia:
        evento = elemento.evento
        if isinstance(evento, mersenne_backend.io.json.EventoConsegna):
            operazioni.append(
                [
                    "Consegna",
                    numeri_squadre[evento.squadra],
                    numeri_problemi[evento.problema],
                    int(evento.corretta),
                    evento.tempo_gara.total_seconds(),
                ]
            )
        elif isinstance(evento, mersenne_backend.io.json.EventoJolly):
            operazioni.append(
                [
                    "Jolly",
                    numeri_squadre[evento.squadra],
                    numeri_problemi[evento.problema],
                    None,
                    evento.tempo_gara.total_seconds(),
                ]
            )
        elif isinstance(evento, mersenne_backend.io.json.EventoBonusManuale):
            operazioni.append(
                [
                    "Bonus",
                    numeri_squadre[evento.squadra],
                    None,
                    evento.punti,
                    evento.tempo_gara.total_seconds(),
                ]
            )
    contenuto = json.dumps(
        operazioni, separators=(",", ":"), ensure_ascii=False
    ).encode()
    return len(operazioni), hashlib.sha256(contenuto).hexdigest()


def test_archivio_journal_r25013_viene_analizzato_integralmente() -> None:
    """I journal archiviati mantengono cronologia e punto finale attesi."""
    riferimento = dt.datetime(2040, 1, 1, tzinfo=dt.UTC)
    for nome, (
        elementi_attesi,
        sequenza_attesa,
        secondi_attesi,
    ) in _JOURNAL_ATTESI.items():
        testo = (_PERCORSO_ARCHIVIO / nome).read_text(encoding="utf-8")
        analisi = (
            mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
        )(
            testo,
            riferimento_temporale=riferimento,
            modalita_temporale="storica",
            strict=False,
        )
        documento = analisi.documento.documento
        assert len(documento.cronologia) == elementi_attesi, nome
        assert documento.punto_finale.sequenza == sequenza_attesa, nome
        assert documento.punto_finale.tempo == dt.timedelta(
            seconds=secondi_attesi
        ), nome


def test_archivio_dmfsfida_conserva_la_correzione_autorizzata() -> None:
    """La fixture conserva la sola correzione manuale autorizzata."""
    testo = (_PERCORSO_ARCHIVIO / "2024/DMFsfida.journal").read_text(
        encoding="utf-8"
    )
    assert "01:30:25.487 210 termine gara" in testo
    assert "01:30:00.000 210 termine gara" not in testo
    analisi = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(testo, modalita_temporale="storica", strict=False)
    assert analisi.documento.documento.punto_finale.tempo == dt.timedelta(
        seconds=5425
    )


def test_inversione_temporale_legacy_rimane_rifiutata() -> None:
    """Un TERMINE anteriore a un evento operativo resta non rappresentabile."""
    testo = (
        "--- 001 inizializzazione simulatore\n"
        "--- 002 1 1:10 1.2;1 10-0\n"
        "--- 011 0\n"
        "--- 012 0\n"
        "--- 004 1 5 0000 Problema\n"
        "--- 005 1 0 Squadra\n"
        "0 200 inizio gara\n"
        "70 110 1 1 1 PROT:1\n"
        "10 210 termine gara\n"
        "--- 999 fine simulatore"
    )
    with pytest.raises(ValueError, match="inversione temporale"):
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
            testo, modalita_temporale="storica", strict=False
        )


def test_archivio_confronta_le_operazioni_con_aspettative_indipendenti() -> (
    None
):
    """Confronta famiglia, riferimenti, esiti, punti, tempi e ordine.

    I digest sono stati calcolati dal reader r25013 esterno alla revisione
    ``fa170a5b7d6514af39bc6f2a5e47fc0db14897b4`` e poi congelati qui.
    """
    riferimento = dt.datetime(2040, 1, 1, tzinfo=dt.UTC)
    for nome, (quantita_attesa, digest_atteso) in _OPERAZIONI_ATTESE.items():
        testo = (_PERCORSO_ARCHIVIO / nome).read_text(encoding="utf-8")
        documento = (
            mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
        )(
            testo,
            riferimento_temporale=riferimento,
            modalita_temporale="storica",
            strict=False,
        ).documento.documento
        assert _digest_operazioni(documento) == (
            quantita_attesa,
            digest_atteso,
        ), nome


def test_archivio_confronta_configurazioni_e_definizioni_indipendenti() -> None:
    """Confronta setup, liste, cardinalità e valori iniziali indipendenti."""
    riferimento = dt.datetime(2040, 1, 1, tzinfo=dt.UTC)
    for nome, atteso in _SETUP_ATTESO.items():
        testo = (_PERCORSO_ARCHIVIO / nome).read_text(encoding="utf-8")
        documento = (
            mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
        )(
            testo,
            riferimento_temporale=riferimento,
            modalita_temporale="storica",
            strict=False,
        ).documento.documento
        configurazione = documento.gara.configurazione_iniziale
        firma = (
            configurazione.durata_secondi,
            configurazione.durata_crescita_secondi,
            len(documento.squadre),
            sum(squadra.ospite for squadra in documento.squadre),
            len(documento.problemi),
            tuple(configurazione.bonus_punti_per_ordine_risposte_corrette),
            tuple(configurazione.bonus_punti_per_soluzione_completa),
            documento.problemi[0].valore_iniziale,
            configurazione.punti_iniziali_squadra,
            configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette,
        )
        assert firma == atteso, nome
        assert tuple(squadra.num for squadra in documento.squadre) == tuple(
            range(1, atteso[2] + 1)
        ), nome
        assert tuple(problema.num for problema in documento.problemi) == tuple(
            range(1, atteso[4] + 1)
        ), nome
        assert (
            tuple(problema.valore_iniziale for problema in documento.problemi)
            == (atteso[7],) * atteso[4]
        ), nome
        assert all(
            problema.risposta_corretta == 0 for problema in documento.problemi
        ), nome


def test_901_e_forme_storiche_non_vengono_accettati_in_mersenne() -> None:
    """901 appartiene alla sola grammatica storica e non aggiorna il punto."""
    with pytest.raises(ValueError, match="Evento legacy non valido"):
        mersenne_backend.io.importazione_journal._evento_legacy(
            "00:00:00.000 901 aggiornamento timer secondario"
        )
    testo = (
        "--- 001 inizializzazione simulatore\n"
        "--- 002 1 1:10 1.2;1 10-0\n"
        "--- 011 0\n"
        "--- 012 0\n"
        "--- 004 1 5 0000 Problema\n"
        "--- 005 1 0 Squadra (--)\n"
        "0 200 inizio gara\n"
        "60 101 aggiorna punteggio esercizi\n"
        "70 901 avanzamento estrapolato orologio: 1\n"
        "--- 999 fine simulatore"
    )
    documento = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(testo, modalita_temporale="storica").documento.documento
    assert documento.punto_finale.tempo == dt.timedelta(seconds=60)


def test_forme_storiche_sintetiche_e_901_malformato_vengono_verificati() -> (
    None
):
    """Le forme sintetiche e le annotazioni storiche hanno payload validi."""
    assert (
        mersenne_backend.io.importazione_journal._normalizza_riga_storica(
            "70 110 1 1 1 PROT:1"
        )
        == "70 110 1 1 1 PROT:1"
    )
    with pytest.raises(ValueError, match="Aggiornamento timer secondario"):
        mersenne_backend.io.importazione_journal._evento_legacy(
            "70 901 timer", modalita_temporale="storica"
        )


@pytest.mark.parametrize(
    "riga",
    [
        "70 110 1 1 1 PROT:1 squadra 2, quesito 1: " + "giu" + "sto",
        "70 120 1 1 PROT:1 squadra 2 sceglie 1 come jolly",
        "70 130 1 -3 PROT:1 squadra 2 bonus -3",
        "70 130 1 -3 PROT:1 squadra 1 bonus 4",
    ],
)
def test_descrizioni_storiche_contraddittorie_vengono_rifiutate(
    riga: str,
) -> None:
    """I riferimenti numerici ridondanti devono coincidere col payload."""
    with pytest.raises(ValueError, match="incoerent"):
        mersenne_backend.io.importazione_journal._normalizza_riga_storica(riga)


def test_901_successivo_a_termine_non_elude_il_controllo_temporale() -> None:
    """Un'annotazione storica dopo TERMINE non viene scartata in silenzio."""
    testo = (
        "--- 001 inizializzazione simulatore\n"
        "--- 002 1 1:10 1.2;1 10-0\n"
        "--- 011 0\n"
        "--- 012 0\n"
        "--- 999 fine simulatore"
    )
    # Il caso completo è costruito dalla fixture minima per mantenere il test
    # locale e verificare il controllo sulla posizione dell'annotazione.
    testo = testo.replace(
        "--- 011 0\n--- 012 0",
        "--- 011 0\n--- 012 0\n--- 004 1 5 0000 Problema\n"
        "--- 005 1 0 Squadra (--)\n0 200 inizio gara\n"
        "0 210 fine gara\n1 901 avanzamento estrapolato orologio: 1",
    )
    with pytest.raises(ValueError, match="dopo TERMINE"):
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
            testo, modalita_temporale="storica"
        )
