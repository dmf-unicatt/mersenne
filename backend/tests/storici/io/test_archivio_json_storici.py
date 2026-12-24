# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifiche indipendenti dell'archivio JSON storico."""

import datetime as dt
import pathlib

import oracoli_gare_storiche
import pytest

import mersenne_backend.io.esportazione_journal
import mersenne_backend.io.importazione_journal
import mersenne_backend.io.importazione_json
import mersenne_backend.io.json

_PERCORSO_DATI = pathlib.Path(__file__).parents[1] / "data"


def test_archivio_json_storici_conserva_cronologia_e_punti_finali() -> None:
    """I JSON gold conservano conteggi e punti finali indipendenti."""
    for nome, (
        persistenti_attesi,
        sequenza_attesa,
        secondi_attesi,
        virtuali_attesi,
    ) in oracoli_gare_storiche.CRONOLOGIA_ATTESA.items():
        documento = mersenne_backend.io.json.valida_documento_json(
            (_PERCORSO_DATI / f"{nome}.arricchito.json").read_bytes()
        )
        persistenti = [
            elemento.evento
            for elemento in documento.cronologia
            if elemento.evento.persistente
        ]
        virtuali = [
            elemento.evento
            for elemento in documento.cronologia
            if isinstance(
                elemento.evento, mersenne_backend.io.json.EventoAvanzamentoTempo
            )
        ]
        assert len(persistenti) == persistenti_attesi, nome
        assert documento.punto_finale.sequenza == sequenza_attesa, nome
        assert documento.punto_finale.tempo == dt.timedelta(
            seconds=secondi_attesi
        ), nome
        assert len(virtuali) == virtuali_attesi, nome
        assert len(documento.cronologia) == persistenti_attesi + virtuali_attesi


def test_archivio_dmfsfida_conserva_la_correzione_autorizzata() -> None:
    """Le ultime due scelte precedono la chiusura jolly corretta."""
    documento = mersenne_backend.io.json.valida_documento_json(
        (_PERCORSO_DATI / "2024/DMFsfida.arricchito.json").read_bytes()
    )
    termine = next(
        elemento.evento
        for elemento in documento.cronologia
        if isinstance(elemento.evento, mersenne_backend.io.json.EventoStato)
        and elemento.evento.tipo == "termine"
    )
    assert termine.tempo_gara == dt.timedelta(seconds=5425, milliseconds=487)
    assert documento.punto_finale.tempo == dt.timedelta(
        seconds=5425, milliseconds=487
    )
    chiusura = next(
        elemento.evento
        for elemento in documento.cronologia
        if isinstance(elemento.evento, mersenne_backend.io.json.EventoStato)
        and elemento.evento.tipo == "fine_inserimento_jolly"
    )
    tempo_chiusura = chiusura.tempo_gara
    assert tempo_chiusura is not None
    assert tempo_chiusura == dt.timedelta(
        minutes=10, seconds=44, milliseconds=649
    )
    assert chiusura.sequenza == 17
    jolly = [
        elemento.evento
        for elemento in documento.cronologia
        if isinstance(elemento.evento, mersenne_backend.io.json.EventoJolly)
    ]
    assert len(jolly) == 12
    tempi_jolly = [
        evento.tempo_gara for evento in jolly if evento.tempo_gara is not None
    ]
    assert len(tempi_jolly) == len(jolly)
    assert sum(tempo < tempo_chiusura for tempo in tempi_jolly) == 12
    assert [
        (evento.sequenza, evento.tempo_gara, evento.squadra, evento.problema)
        for evento in jolly[-2:]
    ] == [
        (
            15,
            dt.timedelta(minutes=10, seconds=29, milliseconds=452),
            "squadra:origine:5",
            "problema:origine:1",
        ),
        (
            16,
            dt.timedelta(minutes=10, seconds=44, milliseconds=648),
            "squadra:origine:4",
            "problema:origine:10",
        ),
    ]


def test_archivio_confronta_configurazioni_e_definizioni_indipendenti() -> None:
    """Il JSON gold conserva setup e definizioni indipendenti."""
    for nome, atteso in oracoli_gare_storiche.SETUP_ATTESO.items():
        documento = mersenne_backend.io.json.valida_documento_json(
            (_PERCORSO_DATI / f"{nome}.arricchito.json").read_bytes()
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
            (
                configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette
            ),
            (
                configurazione.max_risposte_errate_per_squadra_per_incremento_punti_problema
            ),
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

    documento = mersenne_backend.io.json.valida_documento_json(
        (_PERCORSO_DATI / "2026/smartematica.arricchito.json").read_bytes()
    )
    jolly_squadra_dieci = next(
        elemento.evento
        for elemento in documento.cronologia
        if isinstance(elemento.evento, mersenne_backend.io.json.EventoJolly)
        and elemento.evento.squadra == "squadra:origine:10"
    )
    assert jolly_squadra_dieci.sequenza == 40
    assert jolly_squadra_dieci.problema == "problema:origine:1"
    cancellazione = next(
        elemento.evento
        for elemento in documento.cronologia
        if isinstance(
            elemento.evento, mersenne_backend.io.json.EventoRevisioneConsegna
        )
        and elemento.evento.tipo == "eliminazione_consegna"
        and elemento.evento.riferimento_evento_originale == "consegna:PROT:20"
    )
    assert cancellazione.sequenza == 55
    assert cancellazione.tempo_gara == dt.timedelta(
        minutes=7, seconds=56, milliseconds=447
    )
    assert cancellazione.tempo_registrazione == dt.timedelta(
        minutes=14, seconds=33
    )
    assert cancellazione.punto.tempo == dt.timedelta(minutes=14, seconds=33)
    assert cancellazione.snapshot.attiva is False


_EVENTI_AMMINISTRATIVI_ATTESI = {
    "2023/disfida": (
        ("avvio", dt.timedelta(), 1),
        ("fine_inserimento_jolly", dt.timedelta(minutes=10, seconds=19), 86),
        ("termine", dt.timedelta(hours=2, minutes=1, seconds=30), 707),
    ),
    "2024/DMFsfida": (
        ("avvio", dt.timedelta(), 1),
        (
            "fine_inserimento_jolly",
            dt.timedelta(minutes=10, seconds=44, milliseconds=649),
            17,
        ),
        (
            "termine",
            dt.timedelta(hours=1, minutes=30, seconds=25, milliseconds=487),
            137,
        ),
    ),
    "2024/disfida": (
        ("avvio", dt.timedelta(), 1),
        ("fine_inserimento_jolly", dt.timedelta(minutes=12, seconds=5), 100),
        ("termine", dt.timedelta(hours=2, minutes=1, seconds=24), 701),
    ),
    "2025/DreaMsfida": (
        ("avvio", dt.timedelta(), 1),
        ("fine_inserimento_jolly", dt.timedelta(minutes=12), 24),
        (
            "termine",
            dt.timedelta(hours=1, minutes=30, seconds=4, milliseconds=601),
            168,
        ),
    ),
    "2025/disfida": (
        ("avvio", dt.timedelta(), 1),
        (
            "fine_inserimento_jolly",
            dt.timedelta(minutes=11, seconds=24, milliseconds=523),
            86,
        ),
        (
            "termine",
            dt.timedelta(hours=2, minutes=1, seconds=29, milliseconds=564),
            743,
        ),
    ),
    "2025/disfida_femminile": (
        ("avvio", dt.timedelta(), 1),
        ("fine_inserimento_jolly", dt.timedelta(minutes=10), 35),
        ("termine", dt.timedelta(hours=2), 355),
    ),
    "2025/smartematica": (
        ("avvio", dt.timedelta(), 1),
        (
            "fine_inserimento_jolly",
            dt.timedelta(minutes=12, seconds=9, milliseconds=714),
            75,
        ),
        (
            "termine",
            dt.timedelta(hours=1, minutes=41, seconds=24, milliseconds=226),
            681,
        ),
    ),
    "2026/DreaMsfida": (
        ("avvio", dt.timedelta(), 1),
        ("fine_inserimento_jolly", dt.timedelta(minutes=12), 13),
        (
            "termine",
            dt.timedelta(hours=1, minutes=40, seconds=52, milliseconds=988),
            87,
        ),
    ),
    "2026/disfida": (
        ("avvio", dt.timedelta(), 1),
        ("fine_inserimento_jolly", dt.timedelta(minutes=12), 151),
        ("termine", dt.timedelta(hours=2, seconds=50, milliseconds=372), 802),
    ),
    "2026/smartematica": (
        ("avvio", dt.timedelta(), 1),
        ("fine_inserimento_jolly", dt.timedelta(minutes=12), 40),
        (
            "termine",
            dt.timedelta(hours=1, minutes=40, seconds=38, milliseconds=66),
            376,
        ),
    ),
}


def _normalizza_valore_journal(valore: object) -> object:
    """Rende confrontabili i valori annidati della configurazione."""
    if isinstance(valore, dict):
        return tuple(
            sorted(
                (chiave, _normalizza_valore_journal(elemento))
                for chiave, elemento in valore.items()
            )
        )

    if isinstance(valore, (list, tuple)):
        return tuple(
            _normalizza_valore_journal(elemento) for elemento in valore
        )

    return valore


def _firma_journal(
    testo: str,
) -> tuple[
    tuple[tuple[object, ...], ...],
    tuple[tuple[object, ...], ...],
    tuple[tuple[str, object], ...],
    tuple[tuple[object, ...], ...],
    tuple[tuple[int | None, dt.timedelta], ...],
]:
    """Estrae una firma semantica indipendente dalle righe descrittive.

    Il parser applicativo fornisce il documento strutturato, mentre il test

    confronta esplicitamente l'ordine degli eventi e non costruisce un replay

    alternativo della gara.  Sono esclusi soltanto i nomi dei problemi e il

    valore predefinito compatto, che i due formati possono rappresentare in

    modo diverso.

    """
    analisi = mersenne_backend.io.importazione_journal.analizza_journal(testo)

    documento = analisi.documento.documento

    squadre = tuple(
        sorted(
            (squadra.num, squadra.nome, squadra.ospite)
            for squadra in documento.squadre
        )
    )

    problemi = tuple(
        sorted(
            (problema.num, problema.valore_iniziale, problema.risposta_corretta)
            for problema in documento.problemi
        )
    )

    configurazione = documento.gara.configurazione_iniziale.model_dump(
        mode="python"
    )

    configurazione.pop("valore_iniziale_predefinito", None)

    firma_configurazione = tuple(
        sorted(
            (chiave, _normalizza_valore_journal(valore))
            for chiave, valore in configurazione.items()
        )
    )

    numeri_squadre = {
        squadra.riferimento: squadra.num for squadra in documento.squadre
    }

    numeri_problemi = {
        problema.riferimento: problema.num for problema in documento.problemi
    }

    eventi: list[tuple[object, ...]] = []

    virtuali: list[tuple[int | None, dt.timedelta]] = []

    for elemento in documento.cronologia:
        evento = elemento.evento

        if isinstance(evento, mersenne_backend.io.json.EventoAvanzamentoTempo):
            virtuali.append((evento.punto.sequenza, evento.tempo_gara))

        elif isinstance(evento, mersenne_backend.io.json.EventoStato):
            eventi.append((evento.tipo, evento.tempo_gara))

        elif isinstance(evento, mersenne_backend.io.json.EventoConsegna):
            eventi.append(
                (
                    "110",
                    evento.tempo_gara,
                    numeri_squadre[evento.squadra],
                    numeri_problemi[evento.problema],
                    int(evento.corretta),
                )
            )

        elif isinstance(evento, mersenne_backend.io.json.EventoJolly):
            eventi.append(
                (
                    "120",
                    evento.tempo_gara,
                    numeri_squadre[evento.squadra],
                    numeri_problemi[evento.problema],
                )
            )

        elif isinstance(evento, mersenne_backend.io.json.EventoBonusManuale):
            eventi.append(
                (
                    "130",
                    evento.tempo_gara,
                    numeri_squadre[evento.squadra],
                    evento.punti,
                )
            )

        else:
            raise AssertionError(f"Evento journal inatteso: {evento.tipo}")

    return (
        squadre,
        problemi,
        firma_configurazione,
        tuple(eventi),
        tuple(virtuali),
    )


def _virtuali_riesportati_sono_nel_calendario(
    sorgente: tuple[dt.timedelta, ...],
    riesportata: tuple[tuple[int | None, dt.timedelta], ...],
) -> None:
    """Verifica i virtuali riesportati rispetto al calendario esteso."""
    posizione = 0

    for virtuale in (tempo for _, tempo in riesportata):
        try:
            posizione = sorgente.index(virtuale, posizione) + 1

        except ValueError as errore:
            raise AssertionError(
                "Aggiornamento virtuale non presente nel calendario: "
                f"{virtuale!r}"
            ) from errore


def _eventi_amministrativi(
    documento: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
) -> tuple[tuple[str, dt.timedelta, int], ...]:
    """Estrae tipo, tempo e posizione degli stati persistenti."""
    posizione = 0

    risultati: list[tuple[str, dt.timedelta, int]] = []

    for elemento in documento.cronologia:
        evento = elemento.evento

        if not evento.persistente:
            continue

        posizione += 1

        if isinstance(evento, mersenne_backend.io.json.EventoStato):
            if evento.tempo_gara is None:
                raise AssertionError(
                    "Uno stato amministrativo richiede un tempo"
                )

            risultati.append((evento.tipo, evento.tempo_gara, posizione))

    return tuple(risultati)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "base, persistenti_gold, persistenti_journal, "
    "revisioni_modificative, eliminazioni, virtuali_journal_attesi",
    oracoli_gare_storiche.GARE_JSON_JOURNAL_ATTESE,
)
async def test_json_storici_importati_conservano_oracoli_journal(
    database: None,
    amministratore_preparato: None,
    base: str,
    persistenti_gold: int,
    persistenti_journal: int,
    revisioni_modificative: int,
    eliminazioni: int,
    virtuali_journal_attesi: int,
) -> None:
    """Conserva digest e proprietà journal indipendenti dal JSON sorgente."""
    del database, amministratore_preparato

    documento_gold = mersenne_backend.io.json.valida_documento_json(
        (
            pathlib.Path(__file__).parents[1]
            / "data"
            / f"{base}.arricchito.json"
        ).read_bytes()
    )

    sorgente_gold = mersenne_backend.io.json.DocumentoJsonSorgente(
        documento_gold
    )

    eventi_gold = [
        elemento.evento
        for elemento in documento_gold.cronologia
        if elemento.evento.persistente
    ]

    virtuali_gold_attesi = oracoli_gare_storiche.CRONOLOGIA_ATTESA[base][3]

    assert len(eventi_gold) == persistenti_gold, base

    assert len(documento_gold.cronologia) == (
        persistenti_gold + virtuali_gold_attesi
    ), base

    assert (
        sum(
            isinstance(
                elemento.evento, mersenne_backend.io.json.EventoAvanzamentoTempo
            )
            for elemento in documento_gold.cronologia
        )
        == virtuali_gold_attesi
    ), base

    assert (
        sum(evento.tipo.startswith("revisione_") for evento in eventi_gold)
        == revisioni_modificative
    ), base

    assert (
        sum(evento.tipo.startswith("eliminazione_") for evento in eventi_gold)
        == eliminazioni
    ), base

    importata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            sorgente_gold, 1
        )
    )

    gara = importata

    punto_finale = mersenne_backend.io.importazione_json._punto_da_documento(
        documento_gold.punto_finale
    )

    riesportato = (
        await mersenne_backend.io.esportazione_journal.esporta_journal(
            gara.id, punto_finale
        )
    )

    firma_riesportata = _firma_journal(riesportato)

    assert len(firma_riesportata[3]) == persistenti_journal, base

    assert len(firma_riesportata[4]) == virtuali_journal_attesi, base

    quantita_attesa, digest_atteso = oracoli_gare_storiche.OPERAZIONI_ATTESE[
        base
    ]

    analisi_journal = mersenne_backend.io.importazione_journal.analizza_journal(
        riesportato
    )

    documento_journal = analisi_journal.documento.documento

    configurazione = documento_journal.gara.configurazione_iniziale

    setup_atteso = oracoli_gare_storiche.SETUP_ATTESO[base]

    firma_setup = (
        configurazione.durata_secondi,
        configurazione.durata_crescita_secondi,
        len(documento_journal.squadre),
        sum(squadra.ospite for squadra in documento_journal.squadre),
        len(documento_journal.problemi),
        tuple(configurazione.bonus_punti_per_ordine_risposte_corrette),
        tuple(configurazione.bonus_punti_per_soluzione_completa),
        documento_journal.problemi[0].valore_iniziale,
        configurazione.punti_iniziali_squadra,
        configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette,
        (
            configurazione.max_risposte_errate_per_squadra_per_incremento_punti_problema
        ),
        configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette,
    )

    assert firma_setup == setup_atteso, base

    assert (
        _eventi_amministrativi(documento_journal)
        == (_EVENTI_AMMINISTRATIVI_ATTESI[base])
    ), base

    assert tuple(squadra.num for squadra in documento_journal.squadre) == tuple(
        range(1, setup_atteso[2] + 1)
    ), base

    assert tuple(
        (squadra.num, squadra.nome, squadra.ospite)
        for squadra in documento_journal.squadre
    ) == tuple(
        (squadra.num, squadra.nome, squadra.ospite)
        for squadra in documento_gold.squadre
    ), base

    assert tuple(
        problema.num for problema in documento_journal.problemi
    ) == tuple(range(1, setup_atteso[4] + 1)), base

    assert (
        tuple(
            problema.valore_iniziale for problema in documento_journal.problemi
        )
        == (setup_atteso[7],) * setup_atteso[4]
    ), base

    assert oracoli_gare_storiche._digest_operazioni(documento_journal) == (
        quantita_attesa,
        digest_atteso,
    ), base

    calendario_gold = tuple(
        elemento.evento.tempo_gara
        for elemento in documento_gold.cronologia
        if isinstance(
            elemento.evento, mersenne_backend.io.json.EventoAvanzamentoTempo
        )
    )

    _virtuali_riesportati_sono_nel_calendario(
        calendario_gold, firma_riesportata[4]
    )
