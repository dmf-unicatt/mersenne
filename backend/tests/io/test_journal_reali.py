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
    "2023/disfida.extended_journal": (707, 707, 7290, 100),
    "2024/DMFsfida.extended_journal": (138, 138, 5425.487, 70),
    "2024/disfida.extended_journal": (701, 701, 7284, 100),
    "2024/february_9_short_run.extended_journal": (10, 10, 484, 8),
    "2025/DreaMsfida.extended_journal": (168, 168, 5404.601, 70),
    "2025/disfida.extended_journal": (744, 744, 7289.564, 100),
    "2025/disfida_femminile.extended_journal": (367, 367, 7200, 100),
    "2025/smartematica.extended_journal": (681, 681, 6084.226, 100),
    "2026/DreaMsfida.extended_journal": (89, 89, 6052.988, 80),
    "2026/disfida.extended_journal": (807, 807, 7250.372, 100),
    "2026/smartematica.extended_journal": (380, 380, 6038.066, 80),
}
_OPERAZIONI_ATTESE = {
    "2023/disfida": (
        704,
        "ec29654ff8cd1922c1160e9cd4a0b3320c44174fb5d3cbe7d0666dba012ea51a",
    ),
    "2024/DMFsfida": (
        134,
        "3f25f33f08ca6e5b49c5fddad8d27a23a8e6ffc900258ce8e264985d05b28285",
    ),
    "2024/disfida": (
        698,
        "d219ae6628fde06c8d63a1c5049f4ca308bc2d3e66ff733a0e8d562f2e2ae55d",
    ),
    "2024/february_9_short_run": (
        7,
        "7b30772dd75d6e75fe25233d6a528585717f0055afe67dca4dafb4153708ada5",
    ),
    "2025/DreaMsfida": (
        165,
        "2a43b9d82860124437eecd90050f27e7dbda207c0860c1ca18a13748b1b9be4b",
    ),
    "2025/disfida": (
        740,
        "8d7606f0cbb8ce8a9be23643aadfeedb9255646567cc9149c479f12cd234bc3c",
    ),
    "2025/disfida_femminile": (
        352,
        "f54f017e099b98c9cf0803ee1af0f1e20fecd5a31442d9898e3c1ea6938a3ef9",
    ),
    "2025/smartematica": (
        678,
        "ad570d80f07d3efbb249121849afe225550c9a21ebfabfbd2496dfac4065c3bc",
    ),
    "2026/DreaMsfida": (
        84,
        "7a76e99e2c5b9f83c6a60df09858b914a0b572423603e5891b7f6c9b95970258",
    ),
    "2026/disfida": (
        799,
        "177f04a94c16b30338a7dec65666980fc7104fa05d4ab97e73011bec5a4ec878",
    ),
    "2026/smartematica": (
        373,
        "fe7d0ae70f7cba727c9f2f7a5809424a898c7507cb2b1e0142dd39883e4a95f0",
    ),
}

_SETUP_ATTESO = {
    "2023/disfida.extended_journal": (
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
        1,
        1,
    ),
    "2024/DMFsfida.extended_journal": (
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
        1,
        1,
    ),
    "2024/disfida.extended_journal": (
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
        1,
        1,
    ),
    "2024/february_9_short_run.extended_journal": (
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
        1,
        1,
    ),
    "2025/DreaMsfida.extended_journal": (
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
        1,
        1,
    ),
    "2025/disfida.extended_journal": (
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
        1,
        1,
    ),
    "2025/disfida_femminile.extended_journal": (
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
        1,
        1,
    ),
    "2025/smartematica.extended_journal": (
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
        1,
        1,
    ),
    "2026/DreaMsfida.extended_journal": (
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
        1,
        1,
    ),
    "2026/disfida.extended_journal": (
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
        1,
        1,
    ),
    "2026/smartematica.extended_journal": (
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
        1,
        1,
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


@pytest.mark.regressione_storica
def test_archivio_journal_r25013_viene_analizzato_integralmente() -> None:
    """I journal archiviati mantengono cronologia e punto finale attesi."""
    for nome, (
        elementi_attesi,
        sequenza_attesa,
        secondi_attesi,
        virtuali_attesi,
    ) in _JOURNAL_ATTESI.items():
        testo = (_PERCORSO_ARCHIVIO / nome).read_text(encoding="utf-8")
        analisi = (
            mersenne_backend.io.importazione_journal.analizza_journal_esteso(
                testo, nome.removesuffix(".extended_journal")
            )
        )
        analisi = typing.cast(
            "mersenne_backend.io.json.DocumentoJsonSorgente", analisi
        )
        documento = analisi.documento
        assert len(documento.cronologia) == elementi_attesi, nome
        assert documento.punto_finale.sequenza == sequenza_attesa, nome
        assert documento.punto_finale.tempo == dt.timedelta(
            seconds=secondi_attesi
        ), nome
        assert len(analisi.virtuali_journal) == virtuali_attesi, nome


@pytest.mark.regressione_storica
def test_archivio_dmfsfida_conserva_la_correzione_autorizzata() -> None:
    """La fixture conserva la sola correzione manuale autorizzata."""
    testo = (_PERCORSO_ARCHIVIO / "2024/DMFsfida.extended_journal").read_text(
        encoding="utf-8"
    )
    assert "01:30:25.487 210 fine gara PROT:138" in testo
    assert "01:30:00.000 210 fine gara" not in testo
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        testo, "2024/DMFsfida"
    )
    assert analisi.documento.punto_finale.tempo == dt.timedelta(
        seconds=5425, milliseconds=487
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
        "00:00:00.000 200 inizio gara\n"
        "00:01:10.000 110 1 1 1 PROT:1\n"
        "00:00:10.000 210 termine gara\n"
        "--- 999 fine simulatore"
    )
    with pytest.raises(ValueError, match="inversione temporale"):
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
            testo
        )


@pytest.mark.regressione_storica
def test_archivio_confronta_configurazioni_e_definizioni_indipendenti() -> None:
    """Confronta setup, liste, cardinalità e valori iniziali indipendenti."""
    for nome, atteso in _SETUP_ATTESO.items():
        testo = (_PERCORSO_ARCHIVIO / nome).read_text(encoding="utf-8")
        documento = (
            mersenne_backend.io.importazione_journal.analizza_journal_esteso(
                testo, nome.removesuffix(".extended_journal")
            ).documento
        )
        documento = typing.cast(
            "mersenne_backend.io.json.DocumentoJsonSorgenteModello", documento
        )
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
            configurazione.max_risposte_errate_per_squadra_per_incremento_punti_problema,
            configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette,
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


def test_901_e_forme_legacy_conservano_la_semantica_temporale() -> None:
    """901 è un'annotazione valida e non modifica il punto persistente."""
    evento = mersenne_backend.io.importazione_journal._evento_legacy(
        "00:00:00.000 901 aggiornamento timer secondario"
    )
    assert evento.codice == "901"
    testo = (
        "--- 001 inizializzazione simulatore\n"
        "--- 002 1 1:10 1.2;1 10-0\n"
        "--- 011 0\n"
        "--- 012 0\n"
        "--- 004 1 5 0000 Problema\n"
        "--- 005 1 0 Squadra (--)\n"
        "00:00:00.000 200 inizio gara\n"
        "00:01:00.000 101 aggiorna punteggio esercizi\n"
        "00:01:10.000 901 aggiornamento timer secondario\n"
        "--- 999 fine simulatore"
    )
    documento = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(testo).documento.documento
    assert documento.punto_finale.tempo == dt.timedelta(seconds=60)


def test_forme_legacy_sintetiche_e_901_malformato_vengono_verificati() -> None:
    """Le forme sintetiche e le annotazioni storiche hanno payload validi."""
    assert (
        mersenne_backend.io.importazione_journal._normalizza_riga_legacy(
            "00:01:10.000 110 1 1 1 PROT:1"
        )
        == "00:01:10.000 110 1 1 1 PROT:1"
    )
    with pytest.raises(ValueError, match="Aggiornamento timer secondario"):
        mersenne_backend.io.importazione_journal._evento_legacy(
            "00:01:10.000 901 timer"
        )


@pytest.mark.parametrize(
    "riga",
    [
        "00:01:10.000 110 1 1 1 PROT:1 squadra 2, quesito 1: " + "giu" + "sto",
        "00:01:10.000 120 1 1 PROT:1 squadra 2 sceglie 1 come jolly",
        "00:01:10.000 130 1 -3 PROT:1 squadra 2 bonus -3",
        "00:01:10.000 130 1 -3 PROT:1 squadra 1 bonus 4",
    ],
)
def test_descrizioni_storiche_contraddittorie_vengono_rifiutate(
    riga: str,
) -> None:
    """I riferimenti numerici ridondanti devono coincidere col payload."""
    with pytest.raises(ValueError, match="incoerent"):
        mersenne_backend.io.importazione_journal._normalizza_riga_legacy(riga)


def test_901_successivo_a_termine_non_elude_il_controllo_temporale() -> None:
    """Un'annotazione dopo TERMINE non viene scartata in silenzio."""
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
        "--- 005 1 0 Squadra (--)\n00:00:00.000 200 inizio gara\n"
        "00:00:00.000 210 fine gara\n"
        "00:00:01.000 901 aggiornamento timer secondario",
    )
    with pytest.raises(ValueError, match="dopo TERMINE"):
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
            testo
        )
