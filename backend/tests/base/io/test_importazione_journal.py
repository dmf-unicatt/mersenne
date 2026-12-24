# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test di parsing e importazione dei formati journal."""

import datetime as dt
import importlib.util
import json
import pathlib
import time
import typing
import unittest.mock

import httpx
import pytest
import tortoise.timezone

import mersenne_backend.api.bonus_manuale
import mersenne_backend.api.consegna
import mersenne_backend.api.gara
import mersenne_backend.api.jolly
import mersenne_backend.config.impostazioni
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.tempo
import mersenne_backend.io.esportazione_journal
import mersenne_backend.io.esportazione_json
import mersenne_backend.io.importazione_journal
import mersenne_backend.io.importazione_json
import mersenne_backend.io.json
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente
import mersenne_backend.sicurezza.token

_PERCORSO_MAIN = pathlib.Path(__file__).parents[3] / "main.py"
_SPEC_MAIN = importlib.util.spec_from_file_location(
    "main_importazione_journal", _PERCORSO_MAIN
)
if _SPEC_MAIN is None or _SPEC_MAIN.loader is None:
    raise ImportError("Impossibile caricare il modulo principale")
_MAIN = importlib.util.module_from_spec(_SPEC_MAIN)
_SPEC_MAIN.loader.exec_module(_MAIN)


def _json_canonico() -> dict[str, typing.Any]:
    """Estrae il JSON completo approvato dall'inventario."""
    percorso = (
        pathlib.Path(__file__).parents[4]
        / "docs"
        / "inventario-funzionalita-migrazione.md"
    )
    testo = percorso.read_text(encoding="utf-8")
    marcatore = "Esempio canonico completo:"
    inizio = testo.index("```json", testo.index(marcatore)) + len("```json")
    fine = testo.index("```", inizio)
    return typing.cast("dict[str, typing.Any]", json.loads(testo[inizio:fine]))


def cronologia_con_viste(
    documento: mersenne_backend.io.json.DocumentoJsonNativo,
) -> list[
    tuple[mersenne_backend.io.json.Cronologia, mersenne_backend.io.json.Viste]
]:
    """Materializza le viste soltanto per le piccole aspettative del test."""
    return list(
        zip(
            documento.cronologia,
            mersenne_backend.io.json.ricostruisci_viste(documento.cronologia),
            strict=True,
        )
    )


@pytest.fixture
async def client_amministratore_import_journal(
    amministratore_preparato: None,
) -> typing.AsyncGenerator[httpx.AsyncClient]:
    """Client amministratore per i test del journal."""
    del amministratore_preparato
    utente = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    istante = int(time.time())
    sessione = await mersenne_backend.persistenza.utente.SessioneUtente.create(
        utente=utente, creata_il=istante, scade_il=istante + 3600
    )
    token = mersenne_backend.sicurezza.token.crea_token(
        utente.id,
        sessione.id,
        mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET.get_secret_value(),
        sessione.scade_il,
    )
    transport = httpx.ASGITransport(app=_MAIN.app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        yield client


def _journal_minimo(nome_squadra: str = "Squadra") -> str:
    """Costruisce un journal minimo."""
    return "\n".join(
        [
            "--- 001 inizializzazione simulatore",
            "--- 002 1 1:10 1.2;1 10-0",
            "--- 011 0",
            "--- 012 0",
            "--- 004 1 5 0000 Problema",
            f"--- 005 1 0 {nome_squadra} (--)",
            "00:00:00.000 200 inizio gara",
            "00:01:00.000 101 aggiorna punteggio esercizi",
            "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
            "--- 999 fine simulatore",
        ]
    )


def _journal_con_jolly_duplicato(problema_secondo: int) -> str:
    """Costruisce un journal storico con due jolly della stessa squadra."""
    return (
        _journal_minimo()
        .replace("--- 002 1 1:10", "--- 002 2 2:10")
        .replace(
            "--- 004 1 5 0000 Problema",
            "--- 004 1 5 0000 Problema 1\n--- 004 2 5 0000 Problema 2",
        )
        .replace(
            "--- 005 1 0 Squadra",
            "--- 005 1 0 Squadra 1\n--- 005 2 0 Squadra 2",
        )
        .replace(
            "00:01:00.000 101 aggiorna punteggio esercizi\n"
            "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
            (
                "00:00:00.000 120 1 1 PROT:1 squadra 1 sceglie "
                "Problema 1 come jolly\n"
                f"00:00:00.000 120 1 {problema_secondo} PROT:2 squadra 1 "
                "sceglie "
                f"Problema {problema_secondo} come jolly"
            ),
        )
    )


@pytest.mark.anyio
async def test_importazioni_complete_usano_una_sola_esportazione_autorevole(
    client_amministratore_import_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """I callback journal riusano il documento JSON autorevole."""
    del client_amministratore_import_journal
    chiamate_json: list[int] = []
    cattura_viste = unittest.mock.AsyncMock()
    monkeypatch.setattr(
        mersenne_backend.io.esportazione_json, "_viste", cattura_viste
    )

    def conta_json_con(
        operazione: typing.Callable[
            [int, mersenne_backend.dominio.punto_gara.PuntoGara | None],
            typing.Awaitable[
                mersenne_backend.io.json.DocumentoJsonSorgenteModello
            ],
        ],
    ) -> typing.Callable[
        [int, mersenne_backend.dominio.punto_gara.PuntoGara | None],
        typing.Awaitable[mersenne_backend.io.json.DocumentoJsonSorgenteModello],
    ]:
        async def conta_json(
            gara_id: int,
            punto_finale: (
                mersenne_backend.dominio.punto_gara.PuntoGara | None
            ) = None,
        ) -> mersenne_backend.io.json.DocumentoJsonSorgenteModello:
            chiamate_json.append(gara_id)
            return await operazione(gara_id, punto_finale)

        return conta_json

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_json,
        "_esporta_json_sorgente_completo",
        conta_json_con(
            mersenne_backend.io.esportazione_json._esporta_json_sorgente_completo
        ),
    )
    await mersenne_backend.io.importazione_json.importa_json_completo(
        _json_canonico(), 1
    )
    assert len(chiamate_json) == 1

    chiamate_json.clear()
    chiamate_journal: list[int] = []

    def conta_journal_con(
        operazione: typing.Callable[
            [int, dict[str, object]], typing.Awaitable[str]
        ],
    ) -> typing.Callable[[int, dict[str, object]], typing.Awaitable[str]]:
        async def conta_journal(
            gara_id: int, documento: dict[str, object]
        ) -> str:
            chiamate_journal.append(gara_id)
            return await operazione(gara_id, documento)

        return conta_journal

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_esporta_journal_da_documento",
        conta_journal_con(
            mersenne_backend.io.esportazione_journal._esporta_journal_da_documento
        ),
    )
    await mersenne_backend.io.importazione_journal.importa_journal(
        _journal_minimo(), 1, "Import journal singolo export"
    )
    assert len(chiamate_json) == 1
    assert len(chiamate_journal) == 1

    chiamate_json.clear()
    assert cattura_viste.call_count == 0


@pytest.mark.parametrize("problema_secondo", [1, 2])
def test_parser_journal_rifiuta_jolly_duplicati(problema_secondo: int) -> None:
    """Il journal non ammette due jolly per la stessa squadra."""
    with pytest.raises(ValueError, match="più di un jolly"):
        mersenne_backend.io.importazione_journal.analizza_journal(
            _journal_con_jolly_duplicato(problema_secondo)
        )


def test_parser_journal_completo_conserva_dati_e_spazi_significativi() -> None:
    """Il parser journal ricostruisce setup, eventi e nomi senza modificarli."""
    testo = _journal_minimo(" Squadra  1 ")
    analisi = mersenne_backend.io.importazione_journal.analizza_journal(
        testo, riferimento_temporale=dt.datetime(2040, 1, 1, tzinfo=dt.UTC)
    )
    documento = analisi.documento.documento
    assert documento.modalita == "completo"
    assert documento.punto_finale.sequenza == 2
    assert documento.punto_finale.tempo == dt.timedelta(minutes=1)
    assert documento.squadre[0].nome == " Squadra  1 "
    assert documento.squadre[0].sequenza_creazione == 0
    assert documento.squadre[0].tempo_creazione is None
    assert documento.problemi[0].risposta_corretta == 0
    assert documento.problemi[0].valore_iniziale == 5
    assert documento.cronologia[0].evento.tipo == "avvio"
    virtuale = typing.cast(
        "mersenne_backend.io.json.EventoAvanzamentoTempo",
        documento.cronologia[1].evento,
    )
    assert virtuale.persistente is False
    assert virtuale.periodo_incremento == 1
    consegna = typing.cast(
        "mersenne_backend.io.json.EventoConsegna",
        documento.cronologia[2].evento,
    )
    assert consegna.corretta is True
    assert consegna.sequenza == 2


@pytest.mark.parametrize(
    ("esito_journal", "corretta", "risposta_sintetica"),
    [(0, False, 1), (1, True, 0)],
)
def test_parser_journal_converte_la_codifica_storica_delle_consegne(
    esito_journal: int, corretta: bool, risposta_sintetica: int
) -> None:
    """La codifica storica viene convertita nella risposta sintetica nativa."""
    testo = _journal_minimo().replace(
        "110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
        (
            f"110 1 1 {esito_journal} PROT:5 squadra 1, Problema 1: "
            f"{'corretta' if corretta else 'errata'}"
        ),
    )
    consegna = typing.cast(
        "mersenne_backend.io.json.EventoConsegna",
        mersenne_backend.io.importazione_journal.analizza_journal(testo)
        .documento.documento.cronologia[2]
        .evento,
    )
    assert consegna.corretta is corretta
    assert consegna.risposta_consegnata == risposta_sintetica


def test_parser_journal_conserva_precisione_e_ordine() -> None:
    """Conserva millisecondi e ordine di lettura nel journal."""
    testo = _journal_minimo()
    testo = testo.replace("00:01:00.000 101", "00:01:00.000 101")
    testo = testo.replace("00:01:00.000 110", "00:01:10.000 110")
    analisi = mersenne_backend.io.importazione_journal.analizza_journal(
        testo, riferimento_temporale=dt.datetime(2026, 12, 7, 9, tzinfo=dt.UTC)
    )
    eventi = analisi.documento.documento.cronologia
    virtuale = typing.cast(
        "mersenne_backend.io.json.EventoAvanzamentoTempo", eventi[1].evento
    )
    consegna = typing.cast(
        "mersenne_backend.io.json.EventoConsegna", eventi[2].evento
    )
    assert virtuale.tempo_gara == dt.timedelta(seconds=60)
    assert consegna.tempo_gara == dt.timedelta(seconds=70)

    duplicato = testo.replace(
        "00:01:10.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
        "00:01:10.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta\n"
        "00:01:10.000 110 1 1 0 PROT:6 squadra 1, Problema 1: errata",
    )
    duplicata = mersenne_backend.io.importazione_journal.analizza_journal(
        duplicato
    ).documento.documento.cronologia
    prima_consegna = typing.cast(
        "mersenne_backend.io.json.EventoConsegna", duplicata[2].evento
    )
    seconda_consegna = typing.cast(
        "mersenne_backend.io.json.EventoConsegna", duplicata[3].evento
    )
    assert seconda_consegna.avvenuto_il == prima_consegna.avvenuto_il
    assert prima_consegna.tempo_gara == dt.timedelta(seconds=70)
    assert seconda_consegna.tempo_gara == dt.timedelta(seconds=70)
    assert seconda_consegna.tempo_registrazione == seconda_consegna.tempo_gara
    assert duplicata[-1].evento.punto.tempo == dt.timedelta(seconds=70)
    con_chiusura_jolly = duplicato.replace(
        "--- 999 fine simulatore",
        "00:01:10.000 121 fine inserimenti jolly\n--- 999 fine simulatore",
    )
    cronologia_con_chiusura = (
        (mersenne_backend.io.importazione_journal)
        .analizza_journal(con_chiusura_jolly)
        .documento.documento.cronologia
    )
    chiusura_jolly = typing.cast(
        "mersenne_backend.io.json.EventoStato",
        cronologia_con_chiusura[-1].evento,
    )
    assert chiusura_jolly.tempo_gara == dt.timedelta(seconds=70)
    avvio = typing.cast(
        "mersenne_backend.io.json.EventoStato", duplicata[0].evento
    )
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara(
        inizio=avvio.avvenuto_il
    )
    assert (
        mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
            cronologia, prima_consegna.avvenuto_il
        )
        == prima_consegna.tempo_gara
    )
    assert (
        mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
            cronologia, seconda_consegna.avvenuto_il
        )
        == seconda_consegna.tempo_gara
    )

    senza_101 = testo.replace(
        "00:01:00.000 101 aggiorna punteggio esercizi\n", ""
    )
    analisi_senza_101 = (
        mersenne_backend.io.importazione_journal.analizza_journal(senza_101)
    )
    assert (
        analisi_senza_101.documento.documento.punto_finale.tempo
        == dt.timedelta(seconds=70)
    )


def test_parser_journal_rifiuta_eventi_fuori_ordine_temporale() -> None:
    """Il parser journal rifiuta una cronologia temporalmente decrescente."""
    testo = _journal_minimo().replace("00:01:00.000 110", "00:00:59.999 110")
    with pytest.raises(ValueError, match="inversione temporale"):
        mersenne_backend.io.importazione_journal.analizza_journal(testo)


@pytest.mark.parametrize(
    ("valore", "atteso"),
    (
        ("00:09:03.000", dt.timedelta(minutes=9, seconds=3)),
        ("00:09:03.127", dt.timedelta(minutes=9, seconds=3, milliseconds=127)),
        ("00:09:03.999", dt.timedelta(minutes=9, seconds=3, milliseconds=999)),
    ),
)
def test_parser_journal_conserva_precisione_dei_timestamp(
    valore: str, atteso: dt.timedelta
) -> None:
    """I timestamp journal sono rappresentati con precisione al millisecondo."""
    assert (
        mersenne_backend.io.importazione_journal._tempo_journal(valore)
        == atteso
    )


def test_parser_journal_conserva_simultanei_al_primo_tempo() -> None:
    """Il primo evento simultaneo conserva il tempo zero e l'ordine."""
    testo = (
        _journal_minimo()
        .replace("00:00:00.000 200", "00:00:00.000 200")
        .replace("--- 002 1 1:10", "--- 002 2 1:10")
        .replace(
            "--- 005 1 0 Squadra",
            "--- 005 1 0 Squadra 1\n--- 005 2 0 Squadra 2",
        )
        .replace(
            "00:01:00.000 101 aggiorna punteggio esercizi\n"
            "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
            "00:00:00.000 120 1 1 PROT:1 squadra 1 sceglie "
            "Problema 1 come jolly\n"
            "00:00:00.000 120 2 1 PROT:2 squadra 2 sceglie "
            "Problema 1 come jolly",
        )
    )
    cronologia = (
        (mersenne_backend.io.importazione_journal)
        .analizza_journal(
            testo,
            riferimento_temporale=dt.datetime(2026, 12, 7, 9, tzinfo=dt.UTC),
        )
        .documento.documento.cronologia
    )
    jolly = [
        elemento.evento
        for elemento in cronologia
        if elemento.evento.tipo == "jolly"
    ]
    assert [evento.tempo_gara for evento in jolly] == [
        dt.timedelta(),
        dt.timedelta(),
    ]
    assert jolly[1].avvenuto_il == jolly[0].avvenuto_il
    assert [evento.sequenza for evento in jolly] == [2, 3]
    assert cronologia[-1].evento.punto.tempo == dt.timedelta()


@pytest.mark.parametrize(
    ("prima", "seconda", "tipi"),
    (
        (
            "00:01:10.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
            "00:01:10.000 120 1 1 PROT:6 "
            "squadra 1 sceglie Problema 1 come jolly",
            ("consegna", "jolly"),
        ),
        (
            "00:01:10.000 120 1 1 PROT:5 "
            "squadra 1 sceglie Problema 1 come jolly",
            "00:01:10.000 110 1 1 1 PROT:6 squadra 1, Problema 1: corretta",
            ("jolly", "consegna"),
        ),
    ),
    ids=("consegna-prima", "jolly-prima"),
)
def test_parser_journal_disambigua_famiglie_differenti(
    prima: str, seconda: str, tipi: tuple[str, str]
) -> None:
    """L'ordine fra famiglie diverse usa la sequenza a tempo uguale."""
    testo = _journal_minimo().replace(
        "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
        f"{prima}\n{seconda}",
    )
    documento = (
        mersenne_backend.io.importazione_journal.analizza_journal(testo)
    ).documento.documento
    eventi = [
        elemento.evento
        for elemento in documento.cronologia
        if isinstance(
            elemento.evento,
            (
                mersenne_backend.io.json.EventoConsegna,
                mersenne_backend.io.json.EventoJolly,
            ),
        )
    ]
    assert [evento.tipo for evento in eventi] == list(tipi)
    assert [evento.tempo_gara for evento in eventi] == [
        dt.timedelta(seconds=70),
        dt.timedelta(seconds=70),
    ]
    assert [evento.sequenza for evento in eventi] == [2, 3]


def test_parser_journal_conserva_stati_simultanei_alle_consegne() -> None:
    """Una chiusura simultanea conserva ordine e tempo rappresentato."""
    testo = _journal_minimo().replace(
        "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
        "00:01:10.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta\n"
        "00:01:10.000 121 timeout jolly\n"
        "00:01:20.000 121 timeout jolly",
    )
    documento = (
        mersenne_backend.io.importazione_journal.analizza_journal(testo)
    ).documento.documento
    eventi = [
        (elemento.evento.tipo, elemento.evento.tempo_gara)
        for elemento in documento.cronologia
        if elemento.evento.persistente
        and isinstance(
            elemento.evento,
            (
                mersenne_backend.io.json.EventoStato,
                mersenne_backend.io.json.EventoConsegna,
            ),
        )
    ]
    assert eventi == [
        ("avvio", dt.timedelta()),
        ("consegna", dt.timedelta(seconds=70)),
        ("fine_inserimento_jolly", dt.timedelta(seconds=70)),
        ("fine_inserimento_jolly", dt.timedelta(seconds=80)),
    ]


@pytest.mark.parametrize(
    "evento",
    [
        "00:00:10.000 201 sospensione gara",
        "00:00:10.000 121 fine inserimenti jolly",
        "00:00:10.000 210 fine gara",
    ],
)
def test_parser_journal_rifiuta_inversioni_amministrative(evento: str) -> None:
    """Gli stati a un secondo precedente non vengono spostati in avanti."""
    testo = (
        _journal_minimo()
        .replace("00:00:00.000 200", "00:00:00.000 200")
        .replace("00:01:00.000 101", "00:01:10.000 101")
        .replace("00:01:00.000 110", "00:01:10.000 110")
        .replace(
            "--- 999 fine simulatore", f"{evento}\n--- 999 fine simulatore"
        )
    )
    with pytest.raises(ValueError, match="inversione temporale"):
        mersenne_backend.io.importazione_journal.analizza_journal(testo)


@pytest.mark.anyio
async def test_importa_journal_riesporta_precisione_temporale(
    client_amministratore_import_journal: httpx.AsyncClient,
) -> None:
    """Il round-trip storico conserva i millisecondi e l'ordine nativo."""
    testo = _journal_minimo().replace(
        "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
        "00:01:10.127 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta\n"
        "00:01:10.127 110 1 1 0 PROT:6 squadra 1, Problema 1: errata",
    )
    analisi_originale = (
        mersenne_backend.io.importazione_journal.analizza_journal(testo)
    )
    consegne_originali = [
        elemento.evento
        for elemento in analisi_originale.documento.documento.cronologia
        if elemento.evento.tipo == "consegna"
    ]
    tempo_atteso = dt.timedelta(seconds=70, milliseconds=127)
    assert len(consegne_originali) == 2
    assert [consegna.tempo_gara for consegna in consegne_originali] == [
        tempo_atteso,
        tempo_atteso,
    ]
    assert [consegna.sequenza for consegna in consegne_originali] == [2, 3]
    assert [consegna.corretta for consegna in consegne_originali] == [
        True,
        False,
    ]
    gara_importata = (
        await mersenne_backend.io.importazione_journal.importa_journal(
            testo, 1, "Journal storico disambiguato"
        )
    )
    consegne_persistite = await (
        mersenne_backend.persistenza.consegna.Consegna.filter(
            gara_id=gara_importata.id
        )
        .order_by("sequenza")
        .all()
    )
    assert len(consegne_persistite) == 2
    assert [consegna.tempo_gara for consegna in consegne_persistite] == [
        tempo_atteso,
        tempo_atteso,
    ]
    assert [consegna.sequenza for consegna in consegne_persistite] == [2, 3]
    assert [
        consegna.risposta_consegnata for consegna in consegne_persistite
    ] == [0, 1]
    riesportato = (
        await mersenne_backend.io.esportazione_journal.esporta_journal(
            gara_importata.id
        )
    )
    righe_consegne = [
        riga
        for riga in riesportato.splitlines()
        if len(riga.split()) > 1 and riga.split()[1] == "110"
    ]
    assert len(righe_consegne) == 2
    assert all(riga.startswith("00:01:10.127 110") for riga in righe_consegne)
    assert "corretta" in righe_consegne[0]
    assert "errata" in righe_consegne[1]
    assert "00:01:10.128 110" not in riesportato
    riesportata = mersenne_backend.io.importazione_journal.analizza_journal(
        riesportato
    )
    assert riesportata.documento.documento.punto_finale.tempo == tempo_atteso
    eventi = [
        elemento.evento
        for elemento in riesportata.documento.documento.cronologia
        if elemento.evento.tipo == "consegna"
    ]
    assert [evento.tempo_gara for evento in eventi] == [
        tempo_atteso,
        tempo_atteso,
    ]
    assert [evento.sequenza for evento in eventi] == [2, 3]
    assert [evento.corretta for evento in eventi] == [True, False]
    del client_amministratore_import_journal


@pytest.mark.anyio
async def test_importa_journal_conserva_tempi_eventi(
    client_amministratore_import_journal: httpx.AsyncClient,
) -> None:
    """Il round-trip ORM conserva i millisecondi di ogni famiglia journal."""
    del client_amministratore_import_journal
    testo = _journal_minimo().replace(
        "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
        "00:01:00.127 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta\n"
        "00:01:00.234 120 1 1 PROT:6 squadra 1 sceglie Problema 1 come jolly\n"
        "00:01:00.345 130 1 5 PROT:7 squadra 1 bonus manuale\n"
        "00:01:00.456 121 fine inserimenti jolly\n"
        "00:01:00.567 210 fine gara",
    )
    gara = await mersenne_backend.io.importazione_journal.importa_journal(
        testo, 1, "Journal storico con precisione completa"
    )
    riesportato = (
        await mersenne_backend.io.esportazione_journal.esporta_journal(gara.id)
    )
    assert "00:01:00.127 110" in riesportato
    assert "00:01:00.234 120" in riesportato
    assert "00:01:00.345 130" in riesportato
    assert "00:01:00.456 121 fine inserimenti jolly" in riesportato
    assert "00:01:00.567 210 fine gara" in riesportato
    analisi = mersenne_backend.io.importazione_journal.analizza_journal(
        riesportato
    )
    eventi = []
    for elemento in analisi.documento.documento.cronologia:
        evento = elemento.evento
        if (
            evento.persistente
            and isinstance(
                evento,
                (
                    mersenne_backend.io.json.EventoConsegna,
                    mersenne_backend.io.json.EventoJolly,
                    mersenne_backend.io.json.EventoBonusManuale,
                    mersenne_backend.io.json.EventoStato,
                ),
            )
            and evento.tipo
            in {
                "consegna",
                "jolly",
                "bonus_manuale",
                "fine_inserimento_jolly",
                "termine",
            }
        ):
            eventi.append((evento.tipo, evento.tempo_gara))
    assert eventi == [
        ("consegna", dt.timedelta(minutes=1, milliseconds=127)),
        ("jolly", dt.timedelta(minutes=1, milliseconds=234)),
        ("bonus_manuale", dt.timedelta(minutes=1, milliseconds=345)),
        ("fine_inserimento_jolly", dt.timedelta(minutes=1, milliseconds=456)),
        ("termine", dt.timedelta(minutes=1, milliseconds=567)),
    ]


def test_parser_journal_accetta_jolly_senza_101() -> None:
    """Non richiede un avanzamento iniziale per jolly e bonus manuale."""
    testo = _journal_minimo().replace(
        "00:01:00.000 101 aggiorna punteggio esercizi\n"
        "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
        "00:00:20.000 120 1 1 PROT:5 squadra 1 sceglie Problema 1 come jolly",
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal(testo)
    assert analisi.documento.documento.punto_finale.tempo == dt.timedelta(
        seconds=20
    )


@pytest.mark.parametrize(
    "modifica, messaggio",
    [
        (
            lambda testo: testo.replace(
                "--- 004 1 5 0000 Problema", "--- 004 1 5 0 Problema"
            ),
            "placeholder 0000",
        ),
        (
            lambda testo: testo.replace("--- 002 1 1:10", "--- 002 2 1:10"),
            "cardinalità",
        ),
        (
            lambda testo: testo.replace(
                "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
                "00:01:00.000 110 2 1 1 PROT:5 squadra 2, Problema 1: corretta",
            ),
            "squadra inesistente",
        ),
        (
            lambda testo: testo.replace(
                "00:01:00.000 101 aggiorna punteggio esercizi",
                "00:01:00.000 999 evento sconosciuto",
            ),
            "Evento journal",
        ),
    ],
)
def test_parser_journal_completo_rifiuta_documenti_incoerenti(
    modifica: typing.Callable[[str], str], messaggio: str
) -> None:
    """Le incoerenze grammaticali e referenziali non vengono ignorate."""
    with pytest.raises(ValueError, match=messaggio):
        mersenne_backend.io.importazione_journal.analizza_journal(
            modifica(_journal_minimo())
        )


def test_parser_journal_non_applica_offset_al_primo_101() -> None:
    """Il primo 101 non trasla gli altri timestamp del journal."""
    testo = (
        _journal_minimo()
        .replace("00:01:00.000 101", "00:02:00.000 101")
        .replace("00:01:00.000 110", "00:02:10.127 110")
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal(testo)
    virtuale = typing.cast(
        "mersenne_backend.io.json.EventoAvanzamentoTempo",
        analisi.documento.documento.cronologia[1].evento,
    )
    consegna = typing.cast(
        "mersenne_backend.io.json.EventoConsegna",
        analisi.documento.documento.cronologia[2].evento,
    )
    assert virtuale.tempo_gara == dt.timedelta(seconds=120)
    assert consegna.tempo_gara == dt.timedelta(seconds=130, milliseconds=127)
    testo_senza_101 = testo.replace(
        "00:02:00.000 101 aggiorna punteggio esercizi\n", ""
    )
    assert mersenne_backend.io.importazione_journal.analizza_journal(
        testo_senza_101
    ).documento.documento.punto_finale.tempo == dt.timedelta(
        seconds=130, milliseconds=127
    )
    fuori_calendario = testo.replace(
        "00:02:00.000 101 aggiorna punteggio esercizi",
        "00:00:30.000 101 aggiorna punteggio esercizi",
    )
    with pytest.raises(ValueError, match=r"virtuale|calendario"):
        mersenne_backend.io.importazione_journal.analizza_journal(
            fuori_calendario
        )


def test_parser_journal_completo_accetta_setup_senza_eventi() -> None:
    """Un journal con sole configurazioni e definizioni ha punto (0, NULL)."""
    testo = (
        "--- 001 inizializzazione simulatore\n"
        "--- 002 0 0:10 1.2;1 10-0\n"
        "--- 011 0\n"
        "--- 012 0\n"
        "--- 999 fine simulatore"
    )
    documento = mersenne_backend.io.importazione_journal.analizza_journal(
        testo
    ).documento.documento
    assert documento.punto_finale.sequenza == 0
    assert documento.punto_finale.tempo is None


def test_parser_journal_accetta_varianti_r25013() -> None:
    """Le varianti r25013 note vengono adattate senza cambiare l'emissione."""
    esito_corretto = "giu" + "sto"
    testo = (
        "--- 001 inizializzazione simulatore\n"
        "# commento storico\n"
        "--- 002 1+0 1:20 1.1;1 2-0 -- squadre: 1 quesiti: 1\n"
        "--- 011 0 definizione dei problemi\n"
        "--- 012 0 definizione dei nomi\n"
        "--- 004 1 20 0000 quesito 1\n"
        "--- 005 1 0 Squadra storica (--)\n"
        "00:00:00.000 200 inizio gara\n"
        "00:01:00.000 101 aggiorna punteggio esercizi, orologio: 1\n"
        "00:01:10.000 110 1 1 1 PROT:1 "
        f"squadra 1, quesito 1: {esito_corretto}\n"
        "00:01:20.000 120 1 1 PROT:2 "
        "squadra 1 sceglie 1 come jolly\n"
        "00:01:30.000 130 1 -3 squadra 1 bonus -3 "
        "motivazione: correzione\n"
        "00:01:40.000 121 timeout jolly\n"
        "00:01:50.000 901 avanzamento estrapolato orologio: 110\n"
        "00:02:00.000 210 termine gara\n"
        "--- 999 fine simulatore"
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal(testo)
    documento = analisi.documento.documento
    configurazione = documento.gara.configurazione_iniziale
    assert len(documento.squadre) == 1
    assert sum(squadra.ospite for squadra in documento.squadre) == 0
    assert configurazione.punti_iniziali_squadra is None
    assert configurazione.durata_secondi == 120
    assert configurazione.durata_crescita_secondi == 120
    assert (
        configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette
        == 1
    )
    assert (
        configurazione.max_risposte_errate_per_squadra_per_incremento_punti_problema
        == 1
    )
    assert (
        configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
        == 1
    )
    assert documento.punto_finale.tempo == dt.timedelta(seconds=120)
    assert (
        sum(
            elemento.evento.tipo == "avanzamento_tempo"
            for elemento in documento.cronologia
        )
        == 1
    )
    assert len(documento.cronologia) == 7
    assert analisi.documento.righe_journal[5] == "--- 004 1 20 0000 quesito 1"


@pytest.mark.parametrize(
    "bonus, superbonus, atteso_bonus, atteso_superbonus",
    (
        ("0", "0", (), ()),
        (
            "0 definizione dei livelli di bonus",
            "0 definizione dei livelli di superbonus",
            (),
            (),
        ),
        ("3 5 3 2", "2 50 40", (5, 3, 2), (50, 40)),
        (
            "3 5 3 2 definizione dei 3 livelli di bonus",
            "2 50 40 definizione dei 2 livelli di superbonus",
            (5, 3, 2),
            (50, 40),
        ),
    ),
)
def test_parser_journal_interpreta_liste_con_descrizioni(
    bonus: str,
    superbonus: str,
    atteso_bonus: tuple[int, ...],
    atteso_superbonus: tuple[int, ...],
) -> None:
    """Le liste journal conservano valori con e senza descrizione."""
    testo = _journal_minimo()
    testo = testo.replace("--- 011 0", f"--- 011 {bonus}", 1)
    testo = testo.replace("--- 012 0", f"--- 012 {superbonus}", 1)
    documento = (
        mersenne_backend.io.importazione_journal.analizza_journal(testo)
    ).documento.documento
    assert (
        tuple(
            documento.gara.configurazione_iniziale.bonus_punti_per_ordine_risposte_corrette
        )
        == atteso_bonus
    )
    assert (
        tuple(
            documento.gara.configurazione_iniziale.bonus_punti_per_soluzione_completa
        )
        == atteso_superbonus
    )


def test_parser_journal_ignora_101_oltre_la_crescita() -> None:
    """Gli aggiornamenti oltre la crescita non sono virtuali nativi."""
    testo = _journal_minimo().replace(
        "--- 999 fine simulatore",
        "00:11:40.000 101 aggiorna punteggio esercizi\n--- 999 fine simulatore",
    )
    documento = mersenne_backend.io.importazione_journal.analizza_journal(
        testo
    ).documento.documento
    assert documento.punto_finale.tempo == dt.timedelta(seconds=700)
    assert all(
        elemento.evento.tipo != "avanzamento_tempo"
        or elemento.evento.tempo_gara != dt.timedelta(seconds=700)
        for elemento in documento.cronologia
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "consegna_dopo_crescita",
    (False, True),
    ids=("senza-consegna-dopo-crescita", "con-consegna-dopo-crescita"),
)
async def test_importa_journal_conserva_il_punto_storico_oltre_la_crescita(
    client_amministratore_import_journal: httpx.AsyncClient,
    consegna_dopo_crescita: bool,
) -> None:
    """Un marcatore oltre la crescita non causa un rollback."""
    del client_amministratore_import_journal
    consegna = (
        "00:01:30.000 110 1 1 1 PROT:1\n" if consegna_dopo_crescita else ""
    )
    testo = (
        "--- 001 inizializzazione simulatore\n"
        "--- 002 1 1:10 1.2;1 1-0\n"
        "--- 011 0\n"
        "--- 012 0\n"
        "--- 004 1 5 0000 Problema\n"
        "--- 005 1 0 Squadra (--)\n"
        "00:00:00.000 200 inizio gara\n"
        "00:01:00.000 101 aggiorna punteggio esercizi, orologio: 1\n"
        + consegna
        + "00:02:00.000 101 aggiorna punteggio esercizi, orologio: 2\n"
        "--- 999 fine simulatore"
    )
    sorgente = mersenne_backend.io.importazione_journal.analizza_journal(
        testo
    ).documento.documento
    analisi = mersenne_backend.io.importazione_journal.analizza_journal(testo)
    assert (
        mersenne_backend.io.importazione_journal._perdita_punto_finale_rappresentabile(
            analisi, sorgente, sorgente, sorgente
        )
        is False
    )
    punto_rigenerato = sorgente.punto_finale.model_copy(
        update={"tempo": dt.timedelta(seconds=60)}
    )
    rigenerata = sorgente.model_copy(update={"punto_finale": punto_rigenerato})
    analisi_senza_marcatore = (
        mersenne_backend.io.importazione_journal.AnalisiJournal(
            analisi.documento,
            tuple(
                evento
                for evento in analisi.eventi
                if evento.codice != "101"
                or evento.tempo <= dt.timedelta(seconds=60)
            ),
        )
    )
    assert (
        mersenne_backend.io.importazione_journal._perdita_punto_finale_rappresentabile(
            analisi_senza_marcatore, sorgente, rigenerata, sorgente
        )
        is False
    )
    assert [
        elemento.evento.tempo_gara
        for elemento in sorgente.cronologia
        if isinstance(
            elemento.evento, mersenne_backend.io.json.EventoAvanzamentoTempo
        )
    ] == [dt.timedelta(seconds=60)]
    gara = await mersenne_backend.io.importazione_journal.importa_journal(
        testo, 1
    )
    punto = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=2 if consegna_dopo_crescita else 1,
        tempo=dt.timedelta(seconds=120),
    )
    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara.id, punto
        )
    )
    assert documento.punto_finale.tempo == dt.timedelta(seconds=120)
    riesportato = (
        await mersenne_backend.io.esportazione_journal.esporta_journal(
            gara.id, punto
        )
    )
    assert "00:01:00.000 101 aggiorna punteggio esercizi" in riesportato
    assert ("00:01:30.000 110 1 1 1" in riesportato) is consegna_dopo_crescita
    assert "00:02:00.000 101 aggiorna punteggio esercizi" not in riesportato


def test_punto_finale_journal_richiede_ultima_coda() -> None:
    """Gli avanzamenti mancanti non consentono di troncare il calendario."""
    sorgente_testo = (
        _journal_minimo()
        .replace("--- 002 1 1:10 1.2;1 10-0", "--- 002 1 1:10 1.2;1 3-0")
        .replace(
            "00:01:00.000 101 aggiorna punteggio esercizi\n"
            "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta\n",
            "",
        )
        .replace(
            "--- 999 fine simulatore",
            "00:01:00.000 101 aggiorna punteggio esercizi\n"
            "00:04:00.000 101 aggiorna punteggio esercizi\n"
            "--- 999 fine simulatore",
        )
    )
    rigenerazioni = (
        (60, "00:01:00.000 101 aggiorna punteggio esercizi\n"),
        (
            120,
            "00:01:00.000 101 aggiorna punteggio esercizi\n"
            "00:02:00.000 101 aggiorna punteggio esercizi\n",
        ),
        (
            180,
            "00:01:00.000 101 aggiorna punteggio esercizi\n"
            "00:02:00.000 101 aggiorna punteggio esercizi\n"
            "00:03:00.000 101 aggiorna punteggio esercizi\n",
        ),
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal(
        sorgente_testo
    )
    sorgente = analisi.documento.documento
    documento_autorevole = (
        mersenne_backend.io.importazione_journal.analizza_journal(
            sorgente_testo.replace(
                "00:01:00.000 101 aggiorna punteggio esercizi\n"
                "00:04:00.000 101 aggiorna punteggio esercizi\n",
                "00:01:00.000 101 aggiorna punteggio esercizi\n"
                "00:02:00.000 101 aggiorna punteggio esercizi\n"
                "00:03:00.000 101 aggiorna punteggio esercizi\n",
            )
        ).documento.documento
    )
    for tempo, marcatori in rigenerazioni:
        testo = sorgente_testo.replace(
            "00:01:00.000 101 aggiorna punteggio esercizi\n"
            "00:04:00.000 101 aggiorna punteggio esercizi\n",
            marcatori,
        )
        rigenerata = mersenne_backend.io.importazione_journal.analizza_journal(
            testo
        ).documento.documento
        assert (
            mersenne_backend.io.importazione_journal._perdita_punto_finale_rappresentabile(
                analisi, sorgente, rigenerata, documento_autorevole
            )
            is (tempo == 180)
        )
    assert (
        mersenne_backend.io.importazione_journal._perdita_punto_finale_rappresentabile(
            analisi,
            sorgente,
            rigenerata,
            documento_autorevole.model_copy(update={"cronologia": []}),
        )
        is False
    )


@pytest.mark.anyio
async def test_importa_journal_rifiuta_riesportazione_con_coda_troncata(
    client_amministratore_import_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il callback rifiuta una riesportazione che perde virtuali nativi."""
    del client_amministratore_import_journal
    testo = (
        _journal_minimo()
        .replace("--- 002 1 1:10 1.2;1 10-0", "--- 002 1 1:10 1.2;1 3-0")
        .replace(
            "00:01:00.000 101 aggiorna punteggio esercizi\n"
            "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta\n",
            "",
        )
        .replace(
            "--- 999 fine simulatore",
            "00:01:00.000 101 aggiorna punteggio esercizi\n"
            "00:04:00.000 101 aggiorna punteggio esercizi\n"
            "--- 999 fine simulatore",
        )
    )
    riesportazione_incompleta = (
        "--- 001 inizializzazione simulatore\n"
        "--- 002 1 1:10 1.2;1 3-0\n"
        "--- 011 0\n"
        "--- 012 0\n"
        "--- 004 1 5 0000 Problema\n"
        "--- 005 1 0 Squadra (--)\n"
        "00:00:00.000 200 inizio gara\n"
        "00:01:00.000 101 aggiorna punteggio esercizi\n"
        "--- 999 fine simulatore\n"
    )

    async def esporta_incompleta(
        gara_id: int, documento: dict[str, object]
    ) -> str:
        del gara_id, documento
        return riesportazione_incompleta

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_esporta_journal_da_documento",
        esporta_incompleta,
    )
    prima = await mersenne_backend.persistenza.gara.Gara.all().count()
    with pytest.raises(ValueError, match="round-trip"):
        await mersenne_backend.io.importazione_journal.importa_journal(testo, 1)
    assert await mersenne_backend.persistenza.gara.Gara.all().count() == prima


def test_parser_journal_accetta_101_ridondanti_oltre_la_crescita() -> None:
    """I marker 101 oltre crescita restano annotazioni non persistenti."""
    testo = (
        _journal_minimo()
        .replace("--- 002 1 1:10 1.2;1 10-0", "--- 002 1 1:10 1.2;1 1-0")
        .replace(
            "--- 999 fine simulatore",
            "00:02:00.000 101 aggiorna punteggio esercizi\n"
            "00:02:00.000 101 aggiorna punteggio esercizi\n"
            "--- 999 fine simulatore",
        )
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal(testo)
    assert sum(evento.codice == "101" for evento in analisi.eventi) == 3
    assert (
        sum(
            elemento.evento.tipo == "avanzamento_tempo"
            for elemento in analisi.documento.documento.cronologia
        )
        == 1
    )
    assert analisi.documento.documento.punto_finale.tempo == dt.timedelta(
        seconds=120
    )


@pytest.mark.parametrize(
    "riga",
    (
        "00:00:00.000 101 aggiornamento",
        "00:00:00.000 110 1 1 1 descrizione",
        ("00:00:00.000 110 1 1 1 squadra 1, quesito 1: " + "sbagli" + "ato"),
        "00:00:00.000 120 1 1 descrizione",
        "00:00:00.000 130 1 1 descrizione",
        "00:00:00.000 121 chiusura",
        "00:00:00.000 210 termine",
        "00:00:00.000 901 timer",
    ),
)
def test_parser_journal_rifiuta_varianti_non_documentate(riga: str) -> None:
    """Le forme journal non documentate non vengono accettate in silenzio."""
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._normalizza_riga(riga)
    assert mersenne_backend.io.importazione_journal._normalizza_riga("") is None
    assert (
        mersenne_backend.io.importazione_journal._normalizza_riga("# commento")
        is None
    )


@pytest.mark.anyio
async def test_importa_journal_e_riesporta_semanticamente(
    client_amministratore_import_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un journal prodotto dal backend viene importato e riesportato."""

    class Orologio(dt.datetime):
        corrente = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)

        @classmethod
        def now(cls, tz: dt.tzinfo | None = None) -> typing.Self:
            if tz is None:
                return typing.cast(
                    "typing.Self", cls.corrente.replace(tzinfo=None)
                )
            return typing.cast("typing.Self", cls.corrente.astimezone(tz))

    class OrologioModulo:
        datetime = Orologio

        def __getattr__(self, nome: str) -> object:
            return getattr(dt, nome)

    for modulo in (
        mersenne_backend.api.consegna,
        mersenne_backend.api.bonus_manuale,
        mersenne_backend.api.gara,
        mersenne_backend.api.jolly,
        mersenne_backend.persistenza.tempo,
        mersenne_backend.io.esportazione_json,
        mersenne_backend.io.importazione_journal,
    ):
        monkeypatch.setattr(modulo, "dt", OrologioModulo())
    monkeypatch.setattr(
        mersenne_backend.persistenza.identita,
        "ora_corrente_utc",
        lambda: Orologio.corrente,
    )

    def imposta_tempo(secondi: int) -> None:
        Orologio.corrente = dt.datetime(
            2030, 1, 1, tzinfo=dt.UTC
        ) + dt.timedelta(seconds=secondi)

    def localtime_deterministico(
        valore: dt.datetime | None = None,
        timezone: dt.tzinfo | str | None = None,
    ) -> dt.datetime:
        del timezone
        return valore if valore is not None else Orologio.corrente

    monkeypatch.setattr(
        tortoise.timezone, "localtime", localtime_deterministico
    )
    client = client_amministratore_import_journal
    gara = (
        await client.post(
            "/api/gare",
            json={
                "nome": "Round-trip journal",
                "durata_secondi": 900,
                "durata_crescita_secondi": 600,
                "intervallo_incremento_punti_problema_secondi": 60,
            },
        )
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema journal", "risposta_corretta": 42},
        )
    ).json()
    problema_secondo = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={
                "nome": "Problema con valore diverso",
                "risposta_corretta": 7,
                "valore_iniziale": 20,
            },
        )
    ).json()
    problema_jolly = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema jolly", "risposta_corretta": 9},
        )
    ).json()
    squadra = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra journal"},
        )
    ).json()
    squadra_ospite = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 2, "nome": "Squadra ospite journal", "ospite": True},
        )
    ).json()
    imposta_tempo(0)
    assert (
        await client.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    imposta_tempo(1)
    jolly = await client.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
        json={"problema_id": problema_jolly["id"]},
    )
    assert jolly.status_code == 201, jolly.text
    imposta_tempo(70)
    assert (
        await client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201
    assert (
        await client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra_ospite['id']}/consegne",
            json={
                "problema_id": problema_secondo["id"],
                "risposta_consegnata": 0,
            },
        )
    ).status_code == 201
    assert (
        await client.post(f"/api/gare/{gara['id']}/fine-inserimenti-jolly")
    ).status_code == 204
    assert (
        await client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/bonus-manuali",
            json={"punti": 5},
        )
    ).status_code == 201
    assert (
        await client.post(
            f"/api/gare/{gara['id']}"
            f"/squadre/{squadra_ospite['id']}/bonus-manuali",
            json={"punti": -3},
        )
    ).status_code == 201
    imposta_tempo(125)
    testo = await mersenne_backend.io.esportazione_journal.esporta_journal(
        gara["id"]
    )
    assert "00:01:00.000 101 aggiorna punteggio esercizi" in testo
    assert "00:02:00.000 101 aggiorna punteggio esercizi" in testo
    analisi = mersenne_backend.io.importazione_journal.analizza_journal(
        testo, riferimento_temporale=dt.datetime(2040, 1, 1, tzinfo=dt.UTC)
    )
    protocolli = [
        evento.protocollo
        for evento in analisi.eventi
        if evento.protocollo is not None
    ]
    assert protocolli == sorted(protocolli)
    assert len(protocolli) == len(set(protocolli))
    gara_importata = (
        await mersenne_backend.io.importazione_journal.importa_journal(
            testo, 1, "Round-trip journal"
        )
    )
    senza_virtuale = testo.replace(
        "00:01:00.000 101 aggiorna punteggio esercizi\n", ""
    )
    assert senza_virtuale != testo
    assert "00:01:00.000 101 aggiorna punteggio esercizi" not in senza_virtuale
    assert "00:02:00.000 101 aggiorna punteggio esercizi" in senza_virtuale
    gara_senza_virtuale = (
        await mersenne_backend.io.importazione_journal.importa_journal(
            senza_virtuale, 1, "Round-trip journal senza virtuale"
        )
    )
    riesportato_senza_virtuale = (
        await mersenne_backend.io.esportazione_journal.esporta_journal(
            gara_senza_virtuale.id
        )
    )
    assert "00:01:00.000 101 aggiorna punteggio esercizi" in (
        riesportato_senza_virtuale
    )
    analisi_senza_virtuale = (
        mersenne_backend.io.importazione_journal.analizza_journal(
            riesportato_senza_virtuale
        )
    )
    assert mersenne_backend.io.importazione_journal._firma_persistente(
        analisi.documento.documento
    ) == mersenne_backend.io.importazione_journal._firma_persistente(
        analisi_senza_virtuale.documento.documento
    )
    riesportato = (
        await mersenne_backend.io.esportazione_journal.esporta_journal(
            gara_importata.id
        )
    )
    riesportata = mersenne_backend.io.importazione_journal.analizza_journal(
        riesportato,
        riferimento_temporale=analisi.documento.documento.esportato_il,
    )
    assert mersenne_backend.io.importazione_journal._firma_documento(
        analisi.documento.documento
    ) == mersenne_backend.io.importazione_journal._firma_documento(
        riesportata.documento.documento
    )
    assert (
        await client.get(f"/api/gare/{gara_importata.id}")
    ).status_code == 200
    squadra_importata = await (
        mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=gara_importata.id, num=1
        ).first()
    )
    problema_importato = await (
        mersenne_backend.persistenza.problema.Problema.filter(
            gara_id=gara_importata.id, num=1
        ).first()
    )
    assert squadra_importata is not None
    assert problema_importato is not None
    ultima_prima = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_importata.id
        )
    ).ultima
    imposta_tempo(140)
    nuova_consegna = await client.post(
        f"/api/gare/{gara_importata.id}"
        f"/squadre/{squadra_importata.id}/consegne",
        json={"problema_id": problema_importato.id, "risposta_consegnata": 0},
    )
    assert nuova_consegna.status_code == 201, nuova_consegna.text
    revisione = await client.post(
        f"/api/gare/{gara_importata.id}"
        f"/consegne/{nuova_consegna.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )
    assert revisione.status_code == 201, revisione.text
    ultima_dopo = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_importata.id
        )
    ).ultima
    assert ultima_dopo == ultima_prima + 2
    punto_corrente = (
        await client.get(f"/api/gare/{gara_importata.id}")
    ).json()["punto_corrente"]
    assert punto_corrente["sequenza"] == ultima_dopo
    assert punto_corrente["tempo"] == "00:02:15.000"
    classifica = await client.get(
        f"/api/gare/{gara_importata.id}/classifica-squadre"
    )
    assert classifica.status_code == 200
    esportato_proseguito = await (
        mersenne_backend.io.esportazione_json.esporta_json_completo
    )(gara_importata.id)
    attesa_classifica = json.loads(
        json.dumps(
            cronologia_con_viste(esportato_proseguito)[-1][
                1
            ].classifica_squadre,
            default=lambda valore: valore.model_dump(mode="json"),
        )
    )
    riferimenti_squadre_proseguite = {
        f"squadra:origine:{squadra.num}": squadra.id
        for squadra in await (
            mersenne_backend.persistenza.squadra.Squadra
        ).filter(gara_id=gara_importata.id)
    }
    riferimenti_problemi_proseguite = {
        f"problema:origine:{problema.num}": problema.id
        for problema in await (
            mersenne_backend.persistenza.problema.Problema
        ).filter(gara_id=gara_importata.id)
    }
    for voce in attesa_classifica:
        voce["squadra_id"] = riferimenti_squadre_proseguite.pop(
            voce.pop("squadra")
        )
        premio = voce.pop("premio_problema")
        voce["premio_problema_id"] = (
            None if premio is None else riferimenti_problemi_proseguite[premio]
        )
    assert classifica.json()["dati"] == attesa_classifica
    riesportato_proseguito = (
        await mersenne_backend.io.esportazione_journal.esporta_journal(
            gara_importata.id
        )
    )
    assert "00:02:15.000 110" in riesportato_proseguito


@pytest.mark.anyio
async def test_importa_journal_gestisce_sospensione_aperta_e_termine(
    client_amministratore_import_journal: httpx.AsyncClient,
) -> None:
    """Le sospensioni aperte e TERMINE fanno round-trip."""
    client = client_amministratore_import_journal

    async def crea_e_sospendi(nome: str) -> int:
        gara = (
            await client.post(
                "/api/gare",
                json={
                    "nome": nome,
                    "durata_secondi": 900,
                    "durata_crescita_secondi": 600,
                },
            )
        ).json()
        assert (
            await client.post(f"/api/gare/{gara['id']}/inizia")
        ).status_code == 204
        assert (
            await client.post(f"/api/gare/{gara['id']}/sospendi")
        ).status_code == 204
        return typing.cast("int", gara["id"])

    gara_aperta = await crea_e_sospendi("journal sospesa")
    journal_aperto = (
        await mersenne_backend.io.esportazione_journal.esporta_journal(
            gara_aperta
        )
    )
    analisi_aperta = mersenne_backend.io.importazione_journal.analizza_journal(
        journal_aperto
    )
    assert analisi_aperta.documento.documento.cronologia[-1].evento.tipo == (
        "sospensione"
    )
    importata_aperta = (
        await mersenne_backend.io.importazione_journal.importa_journal(
            journal_aperto, 1, "journal sospesa importata"
        )
    )
    assert importata_aperta is not None

    gara_terminata = await crea_e_sospendi("journal terminata in sospensione")
    assert (
        await client.post(f"/api/gare/{gara_terminata}/termina")
    ).status_code == 204
    journal_terminato = (
        await mersenne_backend.io.esportazione_journal.esporta_journal(
            gara_terminata
        )
    )
    analisi_terminata = (
        mersenne_backend.io.importazione_journal.analizza_journal(
            journal_terminato
        )
    )
    assert analisi_terminata.documento.documento.cronologia[-1].evento.tipo == (
        "termine"
    )
    assert (
        await mersenne_backend.io.importazione_journal.importa_journal(
            journal_terminato, 1, "journal terminata importata"
        )
        is not None
    )


def test_parser_journal_esercita_grammatica_e_validazioni_locali() -> None:
    """Le forme non rappresentabili vengono rifiutate senza essere scartate."""
    con_configurazione = "--- 002 1 1:10 1.2;1 10-0"
    for riga in (
        "--- 002 non valida",
        "--- 002 1 1:10 1.2;2 10-0",
        "--- 002 1 1:10 1.2;1 1-2",
    ):
        with pytest.raises(ValueError):
            mersenne_backend.io.importazione_journal._configurazione(riga)
    for riga, codice in (
        ("--- 011", "011"),
        ("--- 011 X", "011"),
        ("--- 011 2 1", "011"),
    ):
        with pytest.raises(ValueError):
            mersenne_backend.io.importazione_journal._lista(riga, codice)
    for riga in (
        "--- 004 1 1 0000 ",
        "--- 004 1 1 1234 Problema",
        "--- 005 1 0 Squadra",
        "--- 005 1 0  (--)",
    ):
        with pytest.raises(ValueError):
            mersenne_backend.io.importazione_journal._definizione(riga, 1)
    assert mersenne_backend.io.importazione_journal._protocollo("ALT:1") is None
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._protocollo("PROT:0")
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._evento("NULL 200 inizio gara")
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._evento(
            "00:00:00.000 200 avvio"
        )
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._evento(
            "00:00:00.000 101 avvio"
        )
    with pytest.raises(ValueError, match="Aggiornamento timer secondario"):
        mersenne_backend.io.importazione_journal._evento(
            "00:00:00.000 901 timer"
        )
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._evento(
            "00:00:00.000 110 squadra"
        )
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._evento(
            "00:00:00.000 110 1 1 2 PROT:1 squadra 1, Problema 1: errata"
        )
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._evento(
            "00:00:00.000 110 1 1 0 PROT:1 errato"
        )
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._tempo_journal("00:00:00")
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._tempo_journal("543")
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._tempo_journal("NULL")
    eventi_storici = [
        mersenne_backend.io.importazione_journal._evento(
            "00:01:00.000 101 aggiorna punteggio esercizi"
        ),
        mersenne_backend.io.importazione_journal._evento(
            "00:01:10.000 110 1 1 1 PROT:1"
        ),
        mersenne_backend.io.importazione_journal._evento(
            "00:01:05.000 121 fine inserimenti jolly"
        ),
    ]
    with pytest.raises(ValueError, match="inversione temporale"):
        mersenne_backend.io.importazione_journal._normalizza_tempi(
            eventi_storici
        )
    assert con_configurazione.startswith("--- 002")


def test_journal_rifiuta_virtuali_duplicati_fuori_calendario_o_posizione() -> (
    None
):
    """I virtuali presenti devono appartenere al calendario e all'ordine."""
    base = _journal_minimo()
    duplicato = base.replace(
        "00:01:00.000 101 aggiorna punteggio esercizi\n",
        "00:01:00.000 101 aggiorna punteggio esercizi\n"
        "00:01:00.000 101 aggiorna punteggio esercizi\n",
    )
    fuori_crescita = base.replace("10-0", "10-10")
    posizione_errata = base.replace(
        "00:01:00.000 101 aggiorna punteggio esercizi\n00:01:00.000 110",
        "00:01:00.000 110",
    ).replace(
        "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta\n",
        "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta\n"
        "00:01:00.000 101 aggiorna punteggio esercizi\n",
    )
    for testo in (duplicato, posizione_errata):
        with pytest.raises(ValueError, match=r"virtuale|calendario"):
            (mersenne_backend.io.importazione_journal.analizza_journal(testo))
    documento_fuori_crescita = (
        mersenne_backend.io.importazione_journal.analizza_journal(
            fuori_crescita
        ).documento.documento
    )
    assert all(
        elemento.evento.tipo != "avanzamento_tempo"
        for elemento in documento_fuori_crescita.cronologia
    )
    duplicato_protocollo = base.replace(
        "00:01:00.000 101 aggiorna punteggio esercizi\n",
        "00:01:00.000 101 aggiorna punteggio esercizi\n"
        "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta\n",
    )
    with pytest.raises(ValueError, match="duplicato"):
        mersenne_backend.io.importazione_journal.analizza_journal(
            duplicato_protocollo
        )


def test_parser_journal_esercita_validazioni_del_documento() -> None:
    """Il completo verifica setup, cardinalità, ordine e stato temporale."""
    base = _journal_minimo()
    casi = (
        "--- 001 inizializzazione simulatore\n"
        "--- 002 1 1:10 1.2;1 10-10\n"
        "--- 011 0\n"
        "--- 999 fine simulatore",
        base.replace("--- 999 fine simulatore", ""),
        base.replace("--- 001 inizializzazione simulatore", "--- 000 errato"),
        base.replace("--- 012 0", "--- 012 0\n--- 004 1 5 0000 Duplicato"),
        base.replace("--- 002 1 1:10", "--- 002 2 1:10"),
        base.replace("--- 002 1 1:10", "--- 002 1+1 1:10"),
        base.replace("--- 002 1 1:10", "--- 002 1 2:10"),
        base.replace("--- 004 1 5", "--- 004 2 5"),
        base.replace("--- 005 1 0", "--- 005 2 0"),
        base.replace(
            "00:01:00.000 101 aggiorna punteggio esercizi",
            "00:01:01.000 101 aggiorna punteggio esercizi",
        ),
        base.replace(
            "00:00:00.000 200 inizio gara",
            "00:00:00.000 200 inizio gara\n00:00:00.000 200 inizio gara",
        ),
        base.replace(
            "00:00:00.000 200 inizio gara", "00:00:00.000 201 sospensione gara"
        ),
        base.replace(
            "00:01:00.000 101 aggiorna punteggio esercizi",
            "00:00:00.000 202 ripresa gara",
        ),
        base.replace(
            "00:01:00.000 101 aggiorna punteggio esercizi",
            "00:00:10.000 201 sospensione gara",
        ).replace("00:01:00.000 110", "00:00:11.000 110"),
        base.replace(
            "00:01:00.000 101 aggiorna punteggio esercizi",
            "00:00:10.000 201 sospensione gara\n"
            "00:00:11.000 110 1 1 1 PROT:5 squadra 1, "
            "Problema 1: corretta",
        ),
        base.replace(
            "00:00:00.000 200 inizio gara", "00:00:00.000 210 fine gara"
        ).replace(
            "00:01:00.000 101 aggiorna punteggio esercizi",
            "00:00:00.000 200 inizio gara",
        ),
        base.replace(
            "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
            "00:01:00.000 110 1 2 1 PROT:5 squadra 1, Problema 2: corretta",
        ),
    )
    for testo in casi:
        with pytest.raises(ValueError):
            mersenne_backend.io.importazione_journal.analizza_journal(testo)
    aperta = base.replace(
        "00:01:00.000 101 aggiorna punteggio esercizi\n"
        "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
        "00:00:10.000 201 sospensione gara",
    )
    analisi_aperta = mersenne_backend.io.importazione_journal.analizza_journal(
        aperta
    )
    assert (
        analisi_aperta.documento.documento.punto_finale.tempo
        == dt.timedelta(seconds=10)
    )
    sospesa = base.replace(
        "00:01:00.000 101 aggiorna punteggio esercizi",
        "00:00:10.000 201 sospensione gara\n"
        "00:00:10.000 110 1 1 1 PROT:6 squadra 1, "
        "Problema 1: corretta\n"
        "00:00:10.000 202 ripresa gara",
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal(sospesa)
    assert len(analisi.documento.documento.cronologia) == 5
    assert mersenne_backend.io.importazione_journal._firma_documento(
        analisi.documento.documento
    )
    assert mersenne_backend.io.importazione_journal._firma_documento(
        mersenne_backend.io.importazione_journal.analizza_journal(
            base
        ).documento.documento
    )
    documento_json = mersenne_backend.io.json.valida_documento_json(
        json.dumps(_json_canonico())
    )
    with pytest.raises(ValueError, match="non rappresentabile nel journal"):
        mersenne_backend.io.importazione_journal._firma_documento(
            documento_json
        )
    virtuale_zero = base.replace(
        "00:00:00.000 200 inizio gara\n",
        "00:00:00.000 101 aggiorna punteggio esercizi\n",
    )
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal.analizza_journal(virtuale_zero)


@pytest.mark.anyio
async def test_importa_journal_rollbacka_se_il_round_trip_diverge(
    client_amministratore_import_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Una divergenza della verifica journal annulla la transazione."""
    del client_amministratore_import_journal
    testo = _journal_minimo()
    modelli = (
        mersenne_backend.persistenza.gara.Gara,
        mersenne_backend.persistenza.squadra.Squadra,
        mersenne_backend.persistenza.problema.Problema,
        mersenne_backend.persistenza.consegna.Consegna,
        mersenne_backend.persistenza.consegna.RevisioneConsegna,
        mersenne_backend.persistenza.jolly.Jolly,
        mersenne_backend.persistenza.jolly.RevisioneJolly,
        mersenne_backend.persistenza.bonus_manuale.BonusManuale,
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale,
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara,
        mersenne_backend.persistenza.tempo.StatoGara,
        mersenne_backend.persistenza.gara.RevisioneGara,
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema,
        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema,
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra,
        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra,
    )
    prima = {modello: await modello.all().count() for modello in modelli}
    prima_record = {
        modello: await modello.all().order_by("id").values()
        for modello in modelli
    }

    async def esporta_divergente(
        gara_id: int, documento: dict[str, object]
    ) -> str:
        del gara_id, documento
        return testo.replace(
            "110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
            "110 1 1 0 PROT:5 squadra 1, Problema 1: errata",
        )

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_esporta_journal_da_documento",
        esporta_divergente,
    )
    with pytest.raises(ValueError, match="round-trip"):
        await mersenne_backend.io.importazione_journal.importa_journal(
            testo, 1, "Journal divergente"
        )
    assert {
        modello: await modello.all().count() for modello in modelli
    } == prima
    assert {
        modello: await modello.all().order_by("id").values()
        for modello in modelli
    } == prima_record


@pytest.mark.anyio
async def test_importa_journal_rifiuta_virtuale_sorgente_scomparso(
    client_amministratore_import_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La verifica transazionale rifiuta la perdita di un virtuale presente."""
    del client_amministratore_import_journal
    testo = _journal_minimo()

    async def esporta_senza_virtuale(
        gara_id: int, documento: dict[str, object]
    ) -> str:
        del gara_id, documento
        return testo.replace(
            "00:01:00.000 101 aggiorna punteggio esercizi\n", ""
        )

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_esporta_journal_da_documento",
        esporta_senza_virtuale,
    )
    with pytest.raises(ValueError, match="perde o sposta un virtuale"):
        await mersenne_backend.io.importazione_journal.importa_journal(
            testo, 1, "Journal virtuale perso"
        )


@pytest.mark.anyio
async def test_importa_journal_rifiuta_calendario_virtuale_incompleto(
    client_amministratore_import_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il callback rifiuta la perdita di un virtuale omesso dal sorgente."""
    del client_amministratore_import_journal
    testo = _journal_minimo().replace(
        "00:01:00.000 101 aggiorna punteggio esercizi\n", ""
    )
    modelli = (
        mersenne_backend.persistenza.gara.Gara,
        mersenne_backend.persistenza.squadra.Squadra,
        mersenne_backend.persistenza.problema.Problema,
        mersenne_backend.persistenza.consegna.Consegna,
        mersenne_backend.persistenza.consegna.RevisioneConsegna,
        mersenne_backend.persistenza.jolly.Jolly,
        mersenne_backend.persistenza.jolly.RevisioneJolly,
        mersenne_backend.persistenza.bonus_manuale.BonusManuale,
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale,
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara,
        mersenne_backend.persistenza.tempo.StatoGara,
        mersenne_backend.persistenza.gara.RevisioneGara,
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema,
        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema,
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra,
        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra,
    )
    prima = {modello: await modello.all().count() for modello in modelli}
    prima_record = {
        modello: await modello.all().order_by("id").values()
        for modello in modelli
    }

    async def esporta_incompleto(
        gara_id: int, documento: dict[str, object]
    ) -> str:
        del gara_id, documento
        return testo

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_esporta_journal_da_documento",
        esporta_incompleto,
    )
    with pytest.raises(ValueError, match="calendario virtuale completo"):
        await mersenne_backend.io.importazione_journal.importa_journal(
            testo, 1, "Journal calendario virtuale incompleto"
        )
    assert {
        modello: await modello.all().count() for modello in modelli
    } == prima
    assert {
        modello: await modello.all().order_by("id").values()
        for modello in modelli
    } == prima_record


# Casi sintetici del parser journal mantenuti nella raccolta applicativa.


def test_inversione_temporale_journal_rimane_rifiutata() -> None:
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
        mersenne_backend.io.importazione_journal.analizza_journal(testo)


def test_901_e_forme_journal_conservano_la_semantica_temporale() -> None:
    """901 è un'annotazione valida e non modifica il punto persistente."""
    evento = mersenne_backend.io.importazione_journal._evento(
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
    documento = mersenne_backend.io.importazione_journal.analizza_journal(
        testo
    ).documento.documento
    assert documento.punto_finale.tempo == dt.timedelta(seconds=60)


def test_forme_journal_sintetiche_e_901_malformato_vengono_verificati() -> None:
    """Le forme sintetiche e le annotazioni storiche hanno payload validi."""
    assert (
        mersenne_backend.io.importazione_journal._normalizza_riga(
            "00:01:10.000 110 1 1 1 PROT:1"
        )
        == "00:01:10.000 110 1 1 1 PROT:1"
    )
    with pytest.raises(ValueError, match="Aggiornamento timer secondario"):
        mersenne_backend.io.importazione_journal._evento(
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
        mersenne_backend.io.importazione_journal._normalizza_riga(riga)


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
        mersenne_backend.io.importazione_journal.analizza_journal(testo)
