# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test dell'importazione del journal esteso completo."""

import datetime as dt
import importlib.util
import json
import pathlib
import re
import types
import typing
import unittest.mock

import httpx
import pytest
import test_journal_reali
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
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente

_PERCORSO_MAIN = pathlib.Path(__file__).parents[2] / "main.py"
_SPEC_MAIN = importlib.util.spec_from_file_location(
    "main_importazione_journal", _PERCORSO_MAIN
)
if _SPEC_MAIN is None or _SPEC_MAIN.loader is None:
    raise ImportError("Impossibile caricare il modulo principale")
_MAIN = importlib.util.module_from_spec(_SPEC_MAIN)
_SPEC_MAIN.loader.exec_module(_MAIN)
_PERCORSO_TEST_ESPORTAZIONE_JOURNAL = pathlib.Path(__file__).with_name(
    "test_esportazione_journal.py"
)
_SPEC_TEST_ESPORTAZIONE_JOURNAL = importlib.util.spec_from_file_location(
    "test_esportazione_journal_per_importazione",
    _PERCORSO_TEST_ESPORTAZIONE_JOURNAL,
)
if (
    _SPEC_TEST_ESPORTAZIONE_JOURNAL is None
    or _SPEC_TEST_ESPORTAZIONE_JOURNAL.loader is None
):
    raise ImportError("Impossibile caricare le aspettative del journal")
_TEST_ESPORTAZIONE_JOURNAL = importlib.util.module_from_spec(
    _SPEC_TEST_ESPORTAZIONE_JOURNAL
)
_SPEC_TEST_ESPORTAZIONE_JOURNAL.loader.exec_module(_TEST_ESPORTAZIONE_JOURNAL)


def _journal_canonico() -> str:
    """Restituisce il blocco journal completo usato dai test del parser."""
    percorso = (
        pathlib.Path(__file__).parents[3]
        / "docs"
        / "inventario-funzionalita-migrazione.md"
    )
    testo = percorso.read_text(encoding="utf-8")
    inizio = testo.index(
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "completo CHIAVE:101"
    )
    fine = testo.index("--- 999 fine simulatore", inizio) + len(
        "--- 999 fine simulatore"
    )
    return testo[inizio:fine]


def _sostituisci_una_volta(testo: str, originale: str, sostituita: str) -> str:
    """Applica un'alterazione solo se il frammento canonico è univoco."""
    assert originale
    assert testo.count(originale) == 1
    risultato = testo.replace(originale, sostituita, 1)
    assert risultato != testo
    return risultato


def _journal_esteso_con_jolly_duplicato(problema_secondo: int) -> str:
    """Costruisce un journal esteso con due jolly della stessa squadra."""
    testo_base = _journal_canonico()
    analisi_base = (
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            testo_base
        )
    )
    assert isinstance(
        analisi_base, mersenne_backend.io.json.DocumentoJsonSorgente
    )
    testo = re.sub(
        r"PROT:(\d+)",
        lambda corrispondenza: (
            f"PROT:{int(corrispondenza[1]) + 1}"
            if int(corrispondenza[1]) >= 10
            else corrispondenza[0]
        ),
        testo_base,
    )
    testo = _sostituisci_una_volta(
        testo, "Y=29@00:04:00.000", "Y=30@00:04:00.000"
    )
    linea = f"00:01:50.001 120 1 {problema_secondo} PROT:10"
    return _sostituisci_una_volta(
        testo,
        "00:01:55.000 121 fine inserimenti jolly PROT:11",
        f"{linea}\n00:01:55.000 121 fine inserimenti jolly PROT:11",
    )


@pytest.mark.parametrize("problema_secondo", [1, 2])
def test_parser_esteso_rifiuta_jolly_duplicati(problema_secondo: int) -> None:
    """Il journal esteso non ammette due jolly per la stessa squadra."""
    with pytest.raises(ValueError, match="più di un jolly"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            _journal_esteso_con_jolly_duplicato(problema_secondo)
        )


def test_parser_esteso_ammette_jolly_dopo_trasferimento_ed_eliminazione() -> (
    None
):
    """Il journal esteso libera la squadra dopo il rilascio del jolly."""
    testo = _journal_canonico()
    testo = _sostituisci_una_volta(
        testo,
        "completo CHIAVE:101 Y=29@00:04:00.000",
        "completo CHIAVE:101 Y=30@00:04:00.000",
    )
    testo = _sostituisci_una_volta(
        testo, "--- 002 2+1:NULL", "--- 002 3+1:NULL"
    )
    testo = _sostituisci_una_volta(
        testo,
        "--- 005 3 3 1 CREAZIONE:0@NULL Squadra Ospite (--)",
        "--- 005 3 3 1 CREAZIONE:0@NULL Squadra Ospite (--)\n"
        "--- 005 4 4 0 CREAZIONE:0@NULL Squadra Delta (--)",
    )
    testo = _sostituisci_una_volta(
        testo, "00:03:20.000 031 2+1:NULL", "00:03:20.000 031 3+1:NULL"
    )
    testo = _sostituisci_una_volta(
        testo,
        "00:02:50.000 122 PROT:7 00:01:50.000 1 1 PROT:16",
        "00:02:50.000 122 PROT:7 00:01:50.000 4 1 PROT:16",
    )
    testo = _sostituisci_una_volta(
        testo,
        "00:04:00.000 210 fine gara PROT:29",
        "00:03:55.000 120 4 2 PROT:29\n00:04:00.000 210 fine gara PROT:30",
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        testo
    )
    assert isinstance(analisi, mersenne_backend.io.json.DocumentoJsonSorgente)
    jolly = [
        evento.evento
        for evento in analisi.documento.cronologia
        if evento.evento.tipo == "jolly"
    ]
    assert [evento.riferimento for evento in jolly] == [
        "jolly:PROT:7",
        "jolly:PROT:8",
        "jolly:PROT:9",
        "jolly:PROT:29",
    ]
    assert jolly[-1].squadra == "squadra:origine:4"


def _json_canonico() -> dict[str, typing.Any]:
    """Estrae il JSON completo approvato dall'inventario."""
    percorso = (
        pathlib.Path(__file__).parents[3]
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
    token = mersenne_backend.persistenza.utente.crea_token(
        "admin",
        mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD,
        3600,
    )
    transport = httpx.ASGITransport(app=_MAIN.app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        yield client


_GARE_STORICHE_JSON = (
    ("2023/disfida", 707, 707, 0, 0, 100),
    ("2024/DMFsfida", 138, 137, 1, 0, 70),
    ("2024/disfida", 701, 701, 0, 0, 100),
    ("2024/february_9_short_run", 10, 10, 0, 0, 8),
    ("2025/DreaMsfida", 168, 168, 0, 0, 70),
    ("2025/disfida", 744, 743, 1, 0, 100),
    ("2025/disfida_femminile", 367, 355, 6, 3, 100),
    ("2025/smartematica", 681, 681, 0, 0, 100),
    ("2026/DreaMsfida", 89, 87, 2, 0, 80),
    ("2026/disfida", 807, 802, 1, 2, 100),
    ("2026/smartematica", 380, 376, 2, 1, 80),
)

_EVENTI_AMMINISTRATIVI_ATTESI = {
    "2023/disfida": (
        ("avvio", dt.timedelta(), 1),
        ("fine_inserimento_jolly", dt.timedelta(minutes=10, seconds=19), 86),
        ("termine", dt.timedelta(hours=2, minutes=1, seconds=30), 707),
    ),
    "2024/DMFsfida": (
        ("avvio", dt.timedelta(), 1),
        ("fine_inserimento_jolly", dt.timedelta(minutes=10), 13),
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
    "2024/february_9_short_run": (
        ("avvio", dt.timedelta(), 1),
        ("fine_inserimento_jolly", dt.timedelta(minutes=5, seconds=2), 5),
        ("termine", dt.timedelta(minutes=8, seconds=4), 10),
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


def _normalizza_valore_legacy(valore: object) -> object:
    """Rende confrontabili i valori annidati della configurazione."""
    if isinstance(valore, dict):
        return tuple(
            sorted(
                (chiave, _normalizza_valore_legacy(elemento))
                for chiave, elemento in valore.items()
            )
        )
    if isinstance(valore, (list, tuple)):
        return tuple(_normalizza_valore_legacy(elemento) for elemento in valore)
    return valore


def _firma_legacy_r016(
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
    analisi = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(testo)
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
            (chiave, _normalizza_valore_legacy(valore))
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
            raise AssertionError(f"Evento legacy inatteso: {evento.tipo}")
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
    "base, persistenti_gold, persistenti_legacy, "
    "revisioni_modificative, eliminazioni, virtuali_legacy_attesi",
    _GARE_STORICHE_JSON,
)
@pytest.mark.regressione_storica
async def test_json_storici_importati_conservano_oracoli_legacy(
    client_amministratore_import_journal: httpx.AsyncClient,
    base: str,
    persistenti_gold: int,
    persistenti_legacy: int,
    revisioni_modificative: int,
    eliminazioni: int,
    virtuali_legacy_attesi: int,
) -> None:
    """Conserva digest e proprietà legacy indipendenti dal JSON sorgente."""
    del client_amministratore_import_journal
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
    virtuali_gold_attesi = test_journal_reali._CRONOLOGIA_ATTESA[base][3]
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
    riesportato = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
    )(gara.id, punto_finale)
    firma_riesportata = _firma_legacy_r016(riesportato)
    assert len(firma_riesportata[3]) == persistenti_legacy, base
    assert len(firma_riesportata[4]) == virtuali_legacy_attesi, base
    quantita_attesa, digest_atteso = test_journal_reali._OPERAZIONI_ATTESE[base]
    analisi_legacy = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(riesportato)
    documento_legacy = analisi_legacy.documento.documento
    configurazione_legacy = documento_legacy.gara.configurazione_iniziale
    setup_atteso = test_journal_reali._SETUP_ATTESO[base]
    firma_setup = (
        configurazione_legacy.durata_secondi,
        configurazione_legacy.durata_crescita_secondi,
        len(documento_legacy.squadre),
        sum(squadra.ospite for squadra in documento_legacy.squadre),
        len(documento_legacy.problemi),
        tuple(configurazione_legacy.bonus_punti_per_ordine_risposte_corrette),
        tuple(configurazione_legacy.bonus_punti_per_soluzione_completa),
        documento_legacy.problemi[0].valore_iniziale,
        configurazione_legacy.punti_iniziali_squadra,
        configurazione_legacy.blocco_incremento_punti_problema_dopo_soluzioni_corrette,
        configurazione_legacy.max_risposte_errate_per_squadra_per_incremento_punti_problema,
        configurazione_legacy.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette,
    )
    assert firma_setup == setup_atteso, base
    assert (
        _eventi_amministrativi(documento_legacy)
        == (_EVENTI_AMMINISTRATIVI_ATTESI[base])
    ), base
    assert tuple(squadra.num for squadra in documento_legacy.squadre) == tuple(
        range(1, setup_atteso[2] + 1)
    ), base
    assert tuple(
        (squadra.num, squadra.nome, squadra.ospite)
        for squadra in documento_legacy.squadre
    ) == tuple(
        (squadra.num, squadra.nome, squadra.ospite)
        for squadra in documento_gold.squadre
    ), base
    assert tuple(
        problema.num for problema in documento_legacy.problemi
    ) == tuple(range(1, setup_atteso[4] + 1)), base
    assert (
        tuple(
            problema.valore_iniziale for problema in documento_legacy.problemi
        )
        == (setup_atteso[7],) * setup_atteso[4]
    ), base
    assert test_journal_reali._digest_operazioni(documento_legacy) == (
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


@pytest.mark.anyio
async def test_importa_journal_esteso_completo_riesporta_la_gara(
    client_amministratore_import_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Una gara semplice conserva la sorgente nel round-trip del journal."""
    client = client_amministratore_import_journal
    gara = (
        await client.post(
            "/api/gare", json={"nome": "Import journal riesportato"}
        )
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    assert (
        await client.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    assert (
        await client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201
    testo = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
    )(gara["id"])

    cattura_callback = unittest.mock.Mock(
        wraps=mersenne_backend.io.esportazione_journal._esporta_journal_esteso_da_documento
    )
    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_esporta_journal_esteso_da_documento",
        cattura_callback,
    )

    with unittest.mock.patch.object(
        mersenne_backend.io.esportazione_json,
        "_viste",
        new=unittest.mock.AsyncMock(
            wraps=mersenne_backend.io.esportazione_json._viste
        ),
    ) as cattura_viste:
        importata = await (
            mersenne_backend.io.importazione_journal.importa_journal_esteso_completo
        )(testo, 1, "Import journal riesportato")
        assert cattura_viste.call_count == 0
    punto_finale = (
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            testo
        ).documento.punto_finale
    )
    riesportato = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
    )(
        typing.cast("mersenne_backend.persistenza.gara.Gara", importata).id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=punto_finale.sequenza, tempo=punto_finale.tempo
        ),
    )

    def righe_persistenti(valore: str) -> list[str]:
        return [
            riga
            for riga in valore.splitlines()
            if not riga.endswith(" 101 aggiorna punteggio esercizi")
        ]

    assert riesportato.splitlines() == testo.splitlines()
    assert righe_persistenti(riesportato) == righe_persistenti(testo)
    assert cattura_callback.call_count == 2
    assert (
        cattura_callback._mock_wraps(cattura_callback.call_args_list[0].args[0])
        == riesportato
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
    chiamate_legacy: list[int] = []

    def conta_legacy_con(
        operazione: typing.Callable[
            [int, dict[str, object]], typing.Awaitable[str]
        ],
    ) -> typing.Callable[[int, dict[str, object]], typing.Awaitable[str]]:
        async def conta_legacy(
            gara_id: int, documento: dict[str, object]
        ) -> str:
            chiamate_legacy.append(gara_id)
            return await operazione(gara_id, documento)

        return conta_legacy

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_esporta_journal_legacy_da_documento",
        conta_legacy_con(
            mersenne_backend.io.esportazione_journal._esporta_journal_legacy_da_documento
        ),
    )
    await (
        mersenne_backend.io.importazione_journal.importa_journal_legacy_completo
    )(_journal_legacy_minimo(), 1, "Import legacy singolo export")
    assert len(chiamate_json) == 1
    assert len(chiamate_legacy) == 1

    chiamate_json.clear()
    chiamate_esteso: list[dict[str, object]] = []

    def conta_esteso_con(
        operazione: typing.Callable[[dict[str, object]], str],
    ) -> typing.Callable[[dict[str, object]], str]:
        def conta_esteso(documento: dict[str, object]) -> str:
            chiamate_esteso.append(documento)
            return operazione(documento)

        return conta_esteso

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_esporta_journal_esteso_da_documento",
        conta_esteso_con(
            mersenne_backend.io.esportazione_journal._esporta_journal_esteso_da_documento
        ),
    )
    await (
        mersenne_backend.io.importazione_journal.importa_journal_esteso_completo
    )(_journal_canonico(), 1, "Import esteso singolo export")
    assert len(chiamate_json) == 1
    assert len(chiamate_esteso) == 1
    assert cattura_viste.call_count == 0


def test_parser_valida_token_e_payload_incrementali() -> None:
    """I token non rappresentabili vengono rifiutati prima della persistenza."""
    assert mersenne_backend.io.importazione_journal._protocollo("DEF:1") == 1
    assert mersenne_backend.io.importazione_journal._protocollo("PROT:4") == 4
    assert (
        mersenne_backend.io.importazione_journal._non_escapa(r"A\|B\\C")
        == "A|B\\C"
    )
    assert mersenne_backend.io.importazione_journal._parti_pipe(
        r"A\|B|C\\D"
    ) == [r"A\|B", r"C\\D"]

    casi = [
        (
            "Protocollo",
            lambda: mersenne_backend.io.importazione_journal._protocollo(
                "ALT:1"
            ),
        ),
        (
            "Escaping",
            lambda: mersenne_backend.io.importazione_journal._non_escapa(
                "A\\q"
            ),
        ),
        (
            "Escaping",
            lambda: mersenne_backend.io.importazione_journal._non_escapa("A\\"),
        ),
        (
            "Escaping",
            lambda: mersenne_backend.io.importazione_journal._parti_pipe("A\\"),
        ),
        (
            "cardinalità",
            lambda: (
                mersenne_backend.io.importazione_journal._configurazione_base(
                    ["0"]
                )
            ),
        ),
        (
            "Prefisso",
            lambda: (
                mersenne_backend.io.importazione_journal._configurazione_base(
                    [
                        "non valida",
                        "0:0",
                        "NULL.NULL;NULL",
                        "600-600",
                        "0",
                        "60",
                        "1",
                        "0",
                        "10",
                        "2",
                        "[]",
                        "NULL",
                    ]
                )
            ),
        ),
        (
            "Blocco",
            lambda: (
                mersenne_backend.io.importazione_journal._configurazione_base(
                    [
                        "0:NULL",
                        "0:0",
                        "non valida",
                        "600-600",
                        "0",
                        "60",
                        "1",
                        "0",
                        "10",
                        "2",
                        "[]",
                        "NULL",
                    ]
                )
            ),
        ),
        (
            "Criterio",
            lambda: (
                mersenne_backend.io.importazione_journal._configurazione_base(
                    [
                        "0:NULL",
                        "0:0",
                        "NULL.NULL;NULL",
                        "600-600",
                        "0",
                        "60",
                        "1",
                        "0",
                        "10",
                        "2",
                        "uno||due",
                        "NULL",
                    ]
                )
            ),
        ),
        (
            "Metadato",
            lambda: mersenne_backend.io.importazione_journal._creazione(
                "CREAZIONE:1@non-tempo"
            ),
        ),
    ]
    for messaggio, funzione in casi:
        with pytest.raises(ValueError, match=messaggio):
            funzione()

    righe = [
        ("Riga incrementale", "riga non valida"),
        ("Riga incrementale priva", "00:00:00.000 110 1 2 3"),
        ("Evento di stato", "00:00:00.000 200 avvio diverso PROT:1"),
        ("Evento operativo", "00:00:00.000 110 1 2 PROT:1"),
        ("Eliminazione", "00:00:00.000 112 PROT:1 X PROT:2"),
        (
            "Revisione operativa",
            "00:00:00.000 111 PROT:1 00:00:00.000 1 PROT:2",
        ),
        ("tempo effettivo", "00:00:00.000 111 PROT:1 NULL 1 2 3 PROT:2"),
        (
            "Payload operativo",
            "00:00:00.000 111 PROT:1 00:00:00.000 A 2 3 PROT:2",
        ),
    ]
    for messaggio, riga in righe:
        with pytest.raises(ValueError, match=messaggio):
            mersenne_backend.io.importazione_journal._valida_riga_incrementale(
                riga
            )
    with pytest.raises(ValueError, match="aggiornamento 101"):
        mersenne_backend.io.importazione_journal._valida_riga_incrementale(
            "NULL 101 aggiorna punteggio esercizi"
        )
    mersenne_backend.io.importazione_journal._valida_riga_incrementale(
        "00:00:00.000 200 inizio gara PROT:1"
    )
    mersenne_backend.io.importazione_journal._valida_riga_incrementale(
        "00:00:01.000 112 PROT:1 PROT:2"
    )
    mersenne_backend.io.importazione_journal._valida_riga_incrementale(
        "00:00:01.000 111 PROT:1 00:00:00.000 1 1 1 PROT:2"
    )


def test_parser_incrementale_verifica_invarianti_locali_residue() -> None:
    """Le invarianti locali non dipendono dalla gara di destinazione."""
    with pytest.raises(ValueError, match="delimitatore finale"):
        mersenne_backend.io.importazione_journal._valida_riga_incrementale(
            "00:00:00.000 033 2 | DEF:1 1 1 1 Nome PROT:1"
        )
    with pytest.raises(ValueError, match="precedere"):
        mersenne_backend.io.importazione_journal._valida_riga_incrementale(
            "00:00:00.000 111 PROT:2 00:00:00.000 1 1 1 PROT:1"
        )
    with pytest.raises(ValueError, match="Risposta"):
        mersenne_backend.io.importazione_journal._valida_riga_incrementale(
            "00:00:00.000 110 1 1 10000 PROT:1"
        )
    with pytest.raises(ValueError, match="Risposta"):
        mersenne_backend.io.importazione_journal._valida_riga_incrementale(
            "00:00:00.000 111 PROT:1 00:00:00.000 1 1 10000 PROT:2"
        )
    with pytest.raises(ValueError, match="precedere"):
        mersenne_backend.io.importazione_journal._valida_riga_incrementale(
            "00:00:00.000 033 2 | PROT:1 1 1 20 1 Uno "
            "| PROT:999 2 2 20 2 Due | PROT:3"
        )
    with pytest.raises(ValueError, match="operativa"):
        mersenne_backend.io.importazione_journal._valida_riga_incrementale(
            "00:00:00.000 111 DEF:1 00:00:00.000 1 1 1 PROT:2"
        )
    with pytest.raises(ValueError, match="Configurazione"):
        mersenne_backend.io.importazione_journal._valida_riga_incrementale(
            "00:00:00.000 031 0:NULL 0:0 NULL.NULL;NULL 600-600 "
            "0 0 1 0 10 2 [] NULL 0 0 PROT:1"
        )
    with pytest.raises(ValueError, match="Riga incrementale"):
        mersenne_backend.io.importazione_journal._valida_riga_incrementale(
            "00:00:00.000 EXTRA 101 aggiorna punteggio esercizi"
        )
    base = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:1 X=8@00:01:55.000 Y=9@00:02:10.000\n"
    )
    with pytest.raises(ValueError, match="X deve avere"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            base.replace("X=8@00:01:55.000", "X=NULL@NULL")
            + "--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="Chiave"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            base.replace("CHIAVE:1", "CHIAVE:2147483648")
            + "--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="non supera X"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            base
            + "00:01:55.000 101 aggiorna punteggio esercizi\n"
            + "--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="coprono esattamente"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            base.replace("Y=9@", "Y=10@")
            + "00:02:10.000 130 1 -5 PROT:9\n"
            + "--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="tipo incompatibile"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            "--- 001 inizializzazione simulatore, formato mersenne esteso "
            "incrementale CHIAVE:1 X=0@NULL Y=3@00:00:00.000\n"
            "00:00:00.000 200 inizio gara PROT:1\n"
            "00:00:00.000 110 1 1 1 PROT:2\n"
            "00:00:00.000 122 PROT:2 00:00:00.000 1 1 PROT:3\n"
            "--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="pre-avvio"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            "--- 001 inizializzazione simulatore, formato mersenne esteso "
            "incrementale CHIAVE:1 X=0@NULL Y=2@NULL\n"
            "00:00:00.000 110 1 1 1 PROT:1\n"
            "NULL 110 1 1 1 PROT:2\n"
            "--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="compatibile con Y"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            "--- 001 inizializzazione simulatore, formato mersenne esteso "
            "incrementale CHIAVE:1 X=0@NULL Y=1@00:00:01.000\n"
            "NULL 110 1 1 1 PROT:1\n"
            "--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="pre-avvio"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            "--- 001 inizializzazione simulatore, formato mersenne esteso "
            "incrementale CHIAVE:1 X=0@NULL Y=3@00:00:02.000\n"
            "NULL 032 DEF:1 1 1 20 1234 Prima PROT:1\n"
            "00:00:00.000 200 inizio gara PROT:2\n"
            "NULL 032 PROT:1 1 1 20 1234 Dopo PROT:3\n"
            "--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="operativo pre-avvio"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            "--- 001 inizializzazione simulatore, formato mersenne esteso "
            "incrementale CHIAVE:1 X=0@NULL Y=1@NULL\n"
            "NULL 110 1 1 1 PROT:1\n"
            "--- 999 fine simulatore"
        )
    assert (
        mersenne_backend.io.importazione_journal._predecessori_riga_incrementale(
            mersenne_backend.io.importazione_journal._valida_riga_incrementale(
                "00:00:00.000 032 PROT:1 1 1 20 1 Nome PROT:2"
            )
        )
        == ["PROT:1"]
    )
    riga_multiaria = (
        mersenne_backend.io.importazione_journal._valida_riga_incrementale(
            "00:00:00.000 033 2 | PROT:1 1 1 20 1 Uno "
            "| PROT:2 2 2 20 2 Due | PROT:3"
        )
    )
    assert (
        mersenne_backend.io.importazione_journal._predecessori_riga_incrementale(
            riga_multiaria
        )
        == ["PROT:1", "PROT:2"]
    )
    assert (
        mersenne_backend.io.importazione_journal._famiglia_riga_incrementale(
            "122"
        )
        == "jolly"
    )
    assert (
        mersenne_backend.io.importazione_journal._famiglia_riga_incrementale(
            "032"
        )
        == "problema"
    )
    assert (
        mersenne_backend.io.importazione_journal._famiglia_riga_incrementale(
            "035"
        )
        == "squadra"
    )
    assert (
        mersenne_backend.io.importazione_journal._famiglia_riga_incrementale(
            "101"
        )
        is None
    )


def test_parser_rifiuta_catene_e_definizioni_incoerenti() -> None:
    """Le definizioni e i predecessori devono appartenere alla stessa catena."""
    p = mersenne_backend.io.importazione_journal._Parser([], "test")
    with pytest.raises(ValueError, match="originaria"):
        p._inizializza_configurazione("--- 011 0")
    with pytest.raises(ValueError, match="Definizione 004"):
        p._parse_definizione("--- 004 non valida")
    with pytest.raises(ValueError, match="Definizione 005"):
        p._parse_definizione("--- 005 non valida")
    with pytest.raises(ValueError, match="non riconosciuta"):
        p._parse_definizione("--- 099 altra")
    p._registra(object(), 1)
    with pytest.raises(ValueError, match="duplicato"):
        p._registra(object(), 1)
    p = mersenne_backend.io.importazione_journal._Parser([], "test")
    p._registra(object(), 1)
    with pytest.raises(ValueError, match="consecutivi"):
        p._registra(object(), 3)

    definizione = "--- 004 1 20 1234 CREAZIONE:0@NULL Problema"
    p._parse_definizione(definizione)
    with pytest.raises(ValueError, match="duplicata"):
        p._parse_definizione(definizione)
    p = mersenne_backend.io.importazione_journal._Parser([], "test")
    p._parse_definizione("--- 005 1 1 0 CREAZIONE:0@NULL A (--)")
    with pytest.raises(ValueError, match="duplicata"):
        p._parse_definizione("--- 005 1 2 0 CREAZIONE:0@NULL B (--)")
    with pytest.raises(ValueError, match="Chiave"):
        p._parse_definizione("--- 005 2 1 0 CREAZIONE:0@NULL B (--)")
    with pytest.raises(ValueError, match="Predecessore"):
        p._origine_predecessore("NOPE")
    with pytest.raises(ValueError, match="inesistente"):
        p._origine_predecessore("DEF:99")
    assert p._origine_predecessore("DEF:1") == ("squadra:origine:1", "DEF:1")
    with pytest.raises(ValueError, match="inesistente"):
        p._snapshot_predecessore("DEF:99", "squadra", 99)
    with pytest.raises(ValueError, match="inesistente"):
        p._snapshot_predecessore("PROT:99", "squadra", 99)
    p.originario_protocollo[1] = "squadra:origine:1"
    p.snapshot_risorsa_protocollo[(1, "squadra:origine:1")] = {"nome": "A"}
    assert p._snapshot_predecessore("PROT:1", "squadra", 1) == (
        "squadra:origine:1",
        {"nome": "A"},
    )
    with pytest.raises(ValueError, match="Manca il problema"):
        p._snapshot_operativo(
            "jolly", 1, None, dt.timedelta(), None, None, True, 1
        )
    with pytest.raises(ValueError, match="tempo effettivo"):
        p._revisione_operativa("111", "DEF:1 NULL 1 1 1", 1, dt.timedelta())
    p = mersenne_backend.io.importazione_journal._Parser([], "test")
    p._parse_definizione("--- 004 1 20 1234 CREAZIONE:0@NULL Problema")
    assert p._origine_predecessore("DEF:1") == ("problema:origine:1", "DEF:1")
    p.origini["consegna:PROT:1"] = ("consegna", {}, 1)
    p.riferimento_protocollo[1] = "consegna:PROT:1"
    p.originario_protocollo[1] = "consegna:PROT:1"
    p.snapshot_protocollo[1] = typing.cast("dict[str, typing.Any]", None)
    with pytest.raises(ValueError, match="Snapshot predecessore"):
        p._revisione_operativa(
            "111", "PROT:1 00:00:01.000 1 1 1", 2, dt.timedelta()
        )


def test_parser_rifiuta_payload_strutturali_e_configurazioni_incomplete() -> (
    None
):
    """Revisioni strutturali e configurazioni rispettano le cardinalità."""
    p = mersenne_backend.io.importazione_journal._Parser([], "test")
    p._parse_definizione("--- 004 1 20 1234 CREAZIONE:0@NULL Problema")
    con_errori = [
        ("Eliminazione strutturale", "034", "DEF:1"),
        ("Revisione strutturale", "032", "DEF:1 1"),
        ("Revisione multiaria", "033", "uno"),
        ("Cardinalità multiaria", "033", "2 |"),
        ("Elemento multiario", "033", "1 | DEF:1 1"),
        ("Revisione di squadra", "035", "DEF:1 1 1 0 Nome"),
        ("Elemento squadra", "036", "1 | DEF:1 1 1 0 Nome"),
    ]
    for messaggio, codice, corpo in con_errori:
        with pytest.raises(ValueError, match=messaggio):
            p._evento_strutturale(codice, corpo, 1, dt.timedelta())
    for codice, corpo, messaggio in (
        ("032", "DEF:1 1 0 20 1234 Nome", "Numero della risorsa"),
        ("035", "DEF:1 1 1 2 Nome (--)", "Flag ospite"),
        ("032", "DEF:1 1 1 20 10000 Nome", "Risposta corretta"),
        ("034", "DEF:1 0", "Numero della risorsa"),
        ("033", "2 |", "Cardinalità multiaria"),
        ("033", "2 | DEF:1 1 1 20 1234 Uno | ", "Elemento multiario vuoto"),
    ):
        with pytest.raises(ValueError, match=messaggio):
            mersenne_backend.io.importazione_journal._valida_strutturale(
                codice, corpo
            )
    with pytest.raises(ValueError, match="due elementi"):
        p._evento_strutturale(
            "033", "1 | DEF:1 1 20 1234 999 Nome", 1, dt.timedelta()
        )

    tokens = [
        "0:NULL",
        "0:0",
        "NULL.NULL;NULL",
        "600-600",
        "0",
        "60",
        "1",
        "0",
        "10",
        "2",
        "[]",
        "NULL",
    ]
    p = mersenne_backend.io.importazione_journal._Parser([], "test")
    with pytest.raises(ValueError, match="Revisione della gara"):
        p._evento_configurazione("031", " ".join(tokens[:3]), 1, None)
    with pytest.raises(ValueError, match="Lista superbonus"):
        p._evento_configurazione("031", " ".join([*tokens, "1", "5"]), 1, None)
    with pytest.raises(ValueError, match="Payload della revisione"):
        p._evento_configurazione(
            "031", " ".join([*tokens, "0", "0", "999"]), 1, None
        )
    p.snapshot_configurazione = (
        mersenne_backend.io.importazione_journal._configurazione_base(tokens)
    )
    with pytest.raises(ValueError, match="Lista bonus"):
        p._evento_configurazione("041", "", 1, None)
    with pytest.raises(ValueError, match="Cardinalità della lista"):
        p._evento_configurazione("041", "2 5", 1, None)
    with pytest.raises(ValueError, match="Codice di configurazione"):
        p._evento_configurazione("099", "1", 1, None)


def test_parser_copre_i_rami_di_validazione_del_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Le validazioni locali coprono anche i payload non rappresentabili."""
    configurazione = (
        "0:NULL 0:0 NULL.NULL;NULL 600-600 0 60 1 0 10 2 [] NULL"
    ).split()
    base = configurazione[:12]
    con_bonus_negativi = [*base, "-1", "0"]
    con_superbonus_negativi = [*base, "0", "-1"]
    con_superbonus_mancante = [*base, "5", "1"]
    con_payload_extra = [*base, "0", "0", "999"]
    for tokens, messaggio in (
        (con_bonus_negativi, "Cardinalità bonus"),
        (con_superbonus_negativi, "Cardinalità superbonus"),
        (con_superbonus_mancante, "Lista superbonus"),
        (con_payload_extra, "Payload della revisione"),
    ):
        with pytest.raises(ValueError, match=messaggio):
            mersenne_backend.io.importazione_journal._valida_configurazione_generale(
                " ".join(tokens)
            )

    casi_strutturali = (
        ("032", "DEF:1 1", "Revisione strutturale"),
        ("032", "NOPE 1 1 2 3 Nome", "Predecessore strutturale"),
        ("032", "DEF:1 1 X 2 3 Nome", "Valore strutturale"),
        ("035", "DEF:1 1 1 0 Nome", "Revisione di squadra"),
        ("034", "DEF:1", "Eliminazione strutturale"),
        ("033", "2 |", "Cardinalità multiaria"),
    )
    for codice, corpo, messaggio in casi_strutturali:
        with pytest.raises(ValueError, match=messaggio):
            mersenne_backend.io.importazione_journal._valida_strutturale(
                codice, corpo
            )
    for corpo, messaggio in (
        ("", "Lista bonus"),
        ("2 5", "Cardinalità della lista"),
        ("1 X", "Valore della lista"),
    ):
        with pytest.raises(ValueError, match=messaggio):
            mersenne_backend.io.importazione_journal._valida_payload_evento(
                "041", corpo
            )

    p = mersenne_backend.io.importazione_journal._Parser([], "test")
    p._verifica_cardinalita(0)
    p.cardinalita_iniziale = (1, 0, 0)
    with pytest.raises(ValueError, match="ufficiali"):
        p._verifica_cardinalita(0)
    p.cardinalita_iniziale = (0, 2, 0)
    p.squadre[1] = mersenne_backend.io.json.SquadraIniziale.model_validate(
        {
            "riferimento": "squadra:origine:1",
            "chiave_sorteggio": 1,
            "num": 1,
            "nome": "Ospite",
            "ospite": True,
            "sequenza_creazione": 0,
            "tempo_creazione": None,
        }
    )
    with pytest.raises(ValueError, match="ospiti"):
        p._verifica_cardinalita(0)
    p.squadre.clear()
    p.cardinalita_iniziale = (0, 0, 1)
    with pytest.raises(ValueError, match="problemi"):
        p._verifica_cardinalita(0)

    configurazione_modello = (
        mersenne_backend.io.importazione_journal._configurazione(
            typing.cast("list[str]", configurazione)
        )
    )
    monkeypatch.setattr(
        mersenne_backend.io.importazione_journal,
        "_configurazione",
        lambda _: configurazione_modello,
    )
    with pytest.raises(ValueError, match="Prefisso"):
        p._inizializza_configurazione(
            "--- 002 non-valido 0:0 NULL.NULL;NULL 600-600 0 60 1 0 10 "
            "2 [] NULL"
        )
    monkeypatch.setattr(
        mersenne_backend.io.importazione_journal,
        "_valida_configurazione_generale",
        lambda _: None,
    )
    with pytest.raises(ValueError, match="Prefisso"):
        p._evento_configurazione(
            "031",
            "BAD 0:0 NULL.NULL;NULL 600-600 0 60 1 0 10 2 [] NULL 0 0",
            1,
            None,
        )

    p = mersenne_backend.io.importazione_journal._Parser([], "test")
    with pytest.raises(ValueError, match="Sospensione"):
        p._evento_stato("201", 1, dt.timedelta())
    with pytest.raises(ValueError, match="Ripresa"):
        p._evento_stato("202", 1, dt.timedelta())
    evento_termine = p._evento_stato("210", 1, dt.timedelta())
    assert isinstance(evento_termine, mersenne_backend.io.json.EventoStato)
    assert evento_termine.stato == "termine"

    monkeypatch.setattr(
        mersenne_backend.io.importazione_journal,
        "_valida_configurazione_generale",
        lambda _: None,
    )
    with pytest.raises(ValueError, match="Lista superbonus"):
        p._evento_configurazione(
            "031", " ".join(con_superbonus_mancante), 1, None
        )
    with pytest.raises(ValueError, match="Payload della revisione"):
        p._evento_configurazione("031", " ".join(con_payload_extra), 1, None)

    p._parse_evento("00:00:00.000 101 aggiorna punteggio esercizi")
    assert len(p.eventi) == 1
    with pytest.raises(ValueError, match="tempo nullo"):
        p._parse_evento("NULL 101 aggiorna punteggio esercizi")
    with pytest.raises(ValueError, match="Riga evento non valida"):
        p._parse_evento("riga non valida")
    with pytest.raises(ValueError, match="privo di protocollo"):
        p._parse_evento("00:00:00.000 200 inizio gara")
    with pytest.raises(ValueError, match="delimitatore finale"):
        p._parse_evento("00:00:00.000 033 2 | DEF:1 1 1 1 Nome PROT:1")
    with pytest.raises(ValueError, match="non ancora gestito"):
        p._parse_evento("00:00:00.000 999 evento PROT:1")


def test_roundtrip_journal_rifiuta_le_incoerenze_residue() -> None:
    """Il confronto del round-trip copre cronologia e virtuali."""
    sorgente = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        _journal_canonico()
    )
    assert isinstance(sorgente, mersenne_backend.io.json.DocumentoJsonSorgente)
    documento_vuoto = types.SimpleNamespace(cronologia=[])
    incrementale = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:1 X=0@NULL Y=0@NULL\n"
        "--- 999 fine simulatore"
    )
    with pytest.raises(ValueError, match="richiede un journal completo"):
        mersenne_backend.io.importazione_journal._firme_righe_journal(
            tuple(incrementale.splitlines()), "test"
        )
    with pytest.raises(ValueError, match="intestazione"):
        mersenne_backend.io.importazione_journal._verifica_roundtrip_journal(
            sorgente,
            _journal_canonico().replace("CHIAVE:101", "CHIAVE:102", 1),
            "test",
            sorgente.documento,
        )
    with pytest.raises(ValueError, match="chiusura"):
        mersenne_backend.io.importazione_journal._verifica_roundtrip_journal(
            sorgente,
            _journal_canonico().replace(
                "--- 999 fine simulatore", "--- 999 fine simulatore alterata"
            ),
            "test",
            sorgente.documento,
        )
    with pytest.raises(ValueError, match="modifica la cronologia"):
        mersenne_backend.io.importazione_journal._verifica_roundtrip_journal(
            sorgente,
            _journal_canonico().replace("Squadra Alfa", "Squadra Alterata", 1),
            "test",
            sorgente.documento,
        )

    virtuale = mersenne_backend.io.json.EventoAvanzamentoTempo.model_construct(
        tipo="avanzamento_tempo",
        persistente=False,
        sequenza=None,
        punto=mersenne_backend.io.importazione_journal._punto(
            8, dt.timedelta(seconds=120)
        ),
        punto_richiesto=mersenne_backend.io.importazione_journal._punto(
            8, dt.timedelta(seconds=120)
        ),
        operazione="avanzamento_tempo",
        tempo_gara=dt.timedelta(seconds=120),
        periodo_incremento=0,
    )
    documento_virtuale = types.SimpleNamespace(
        cronologia=[types.SimpleNamespace(evento=virtuale)]
    )
    with pytest.raises(ValueError, match="periodo"):
        mersenne_backend.io.importazione_journal._verifica_roundtrip_journal(
            sorgente,
            _journal_canonico(),
            "test",
            typing.cast(
                "mersenne_backend.io.json.DocumentoJsonNativo",
                documento_virtuale,
            ),
        )
    virtuale.periodo_incremento = 1
    virtuale.tempo_gara = dt.timedelta(seconds=119)
    with pytest.raises(ValueError, match="tempo"):
        mersenne_backend.io.importazione_journal._verifica_roundtrip_journal(
            sorgente,
            _journal_canonico(),
            "test",
            typing.cast(
                "mersenne_backend.io.json.DocumentoJsonNativo",
                documento_virtuale,
            ),
        )
    with pytest.raises(ValueError, match="non coincide con il calendario"):
        mersenne_backend.io.importazione_journal._verifica_roundtrip_journal(
            sorgente,
            _journal_canonico(),
            "test",
            typing.cast(
                "mersenne_backend.io.json.DocumentoJsonNativo", documento_vuoto
            ),
        )
    journal_virtuali = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "completo CHIAVE:1 Y=1@00:01:00.000\n"
        "--- 002 0:NULL 0:0 NULL.NULL;NULL 600-600 0 30 1 0 10 2 [] NULL\n"
        "--- 011 0\n"
        "--- 012 0\n"
        "00:00:00.000 200 inizio gara PROT:1\n"
        "00:00:30.000 101 aggiorna punteggio esercizi\n"
        "00:01:00.000 101 aggiorna punteggio esercizi\n"
        "--- 999 fine simulatore"
    )
    analisi_ordinata = (
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            journal_virtuali
        )
    )
    assert isinstance(
        analisi_ordinata, mersenne_backend.io.json.DocumentoJsonSorgente
    )
    documento_virtuali = typing.cast(
        "mersenne_backend.io.json.DocumentoJsonNativo",
        types.SimpleNamespace(
            cronologia=[
                types.SimpleNamespace(
                    evento=mersenne_backend.io.json.EventoAvanzamentoTempo.model_construct(
                        tipo="avanzamento_tempo",
                        persistente=False,
                        sequenza=None,
                        punto=mersenne_backend.io.importazione_journal._punto(
                            1, dt.timedelta(seconds=30)
                        ),
                        punto_richiesto=mersenne_backend.io.importazione_journal._punto(
                            1, dt.timedelta(seconds=30)
                        ),
                        operazione="avanzamento_tempo",
                        tempo_gara=dt.timedelta(seconds=30),
                        periodo_incremento=1,
                    )
                ),
                types.SimpleNamespace(
                    evento=mersenne_backend.io.json.EventoAvanzamentoTempo.model_construct(
                        tipo="avanzamento_tempo",
                        persistente=False,
                        sequenza=None,
                        punto=mersenne_backend.io.importazione_journal._punto(
                            1, dt.timedelta(seconds=60)
                        ),
                        punto_richiesto=mersenne_backend.io.importazione_journal._punto(
                            1, dt.timedelta(seconds=60)
                        ),
                        operazione="avanzamento_tempo",
                        tempo_gara=dt.timedelta(seconds=60),
                        periodo_incremento=2,
                    )
                ),
            ]
        ),
    )
    mersenne_backend.io.importazione_journal._verifica_roundtrip_journal(
        analisi_ordinata, journal_virtuali, "test", documento_virtuali
    )
    senza_virtuale_interno = journal_virtuali.replace(
        "00:01:00.000 101 aggiorna punteggio esercizi\n", ""
    )
    analisi_senza_virtuale = (
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            senza_virtuale_interno
        )
    )
    assert isinstance(
        analisi_senza_virtuale, mersenne_backend.io.json.DocumentoJsonSorgente
    )
    with pytest.raises(ValueError, match="calendario virtuale completo"):
        mersenne_backend.io.importazione_journal._verifica_roundtrip_journal(
            analisi_senza_virtuale,
            senza_virtuale_interno,
            "test",
            documento_virtuali,
        )
    con_virtuale_non_autorevole = journal_virtuali.replace(
        "00:01:00.000 101 aggiorna punteggio esercizi\n",
        "00:00:45.000 101 aggiorna punteggio esercizi\n"
        "00:01:00.000 101 aggiorna punteggio esercizi\n",
    )
    with pytest.raises(ValueError, match="calendario virtuale completo"):
        mersenne_backend.io.importazione_journal._verifica_roundtrip_journal(
            analisi_ordinata,
            con_virtuale_non_autorevole,
            "test",
            documento_virtuali,
        )
    righe_virtuali = journal_virtuali.splitlines()
    righe_virtuali[5], righe_virtuali[6] = righe_virtuali[6], righe_virtuali[5]
    analisi_invertita = mersenne_backend.io.json.DocumentoJsonSorgente(
        analisi_ordinata.documento,
        tuple(righe_virtuali),
        analisi_ordinata.virtuali_journal,
    )
    assert isinstance(
        analisi_invertita, mersenne_backend.io.json.DocumentoJsonSorgente
    )
    with pytest.raises(ValueError, match="virtuale"):
        mersenne_backend.io.importazione_journal._verifica_roundtrip_journal(
            analisi_invertita, journal_virtuali, "test", documento_virtuali
        )


def test_parser_eliminazione_usa_lo_snapshot_originario() -> None:
    """Una cancellazione può riferirsi all'evento originario senza revisione."""
    p = mersenne_backend.io.importazione_journal._Parser([], "test")
    snapshot = p._snapshot_operativo(
        "jolly", 1, 1, dt.timedelta(), None, None, True, 1
    )
    p.origini["jolly:PROT:1"] = ("jolly", snapshot, 1)
    p.riferimento_protocollo[1] = "jolly:PROT:1"
    p.originario_protocollo[1] = "jolly:PROT:1"
    p._parse_evento("00:00:01.000 123 PROT:1 PROT:2")
    evento = typing.cast(
        "mersenne_backend.io.json.EventoRevisioneJolly", p.eventi[0]
    )
    assert evento.operazione == "ELIMINAZIONE"


def test_parser_rifiuta_problema_operativo_inesistente() -> None:
    """Un'operazione non può riferirsi a un problema assente."""
    p = mersenne_backend.io.importazione_journal._Parser([], "test")
    with pytest.raises(ValueError, match="Problema operativo"):
        p._snapshot_operativo(
            "consegna", 1, 999, dt.timedelta(), 1, None, True, 1
        )


def test_parser_consegna_usa_la_risposta_del_problema_revisionato() -> None:
    """La correttezza deriva dallo snapshot strutturale effettivo."""
    p = mersenne_backend.io.importazione_journal._Parser([], "test")
    p._parse_definizione("--- 004 1 20 1234 CREAZIONE:0@NULL Problema 1")
    p._parse_definizione("--- 005 1 1 0 CREAZIONE:0@NULL Squadra 1 (--)")
    p._inizializza_configurazione(
        "--- 002 1:0 1:20 NULL.NULL;NULL 600-360 0 60 1 0 10 2 [] NULL"
    )
    p._evento_strutturale(
        "032", "DEF:1 1 1 20 4321 Problema 1", 2, dt.timedelta(seconds=10)
    )
    evento = p._evento_operativo(
        "110", ["1", "1", "4321"], 3, dt.timedelta(seconds=20)
    )
    assert typing.cast(
        "mersenne_backend.io.json.EventoConsegna", evento
    ).corretta


def test_parser_scambio_problemi_consegna_cancellazione() -> None:
    """Le risposte seguono l'origine anche dopo scambi e revisioni."""
    p = mersenne_backend.io.importazione_journal._Parser([], "test")
    p._parse_definizione("--- 004 1 20 1234 CREAZIONE:0@NULL Problema 1")
    p._parse_definizione("--- 004 2 20 2345 CREAZIONE:0@NULL Problema 2")
    p._parse_definizione("--- 005 1 1 0 CREAZIONE:0@NULL Squadra 1 (--)")
    p._inizializza_configurazione(
        "--- 002 1:0 2:20 NULL.NULL;NULL 600-360 0 60 1 0 10 2 [] NULL"
    )
    p._evento_strutturale(
        "033",
        "2 | DEF:1 1 2 20 1234 Problema 1 | DEF:2 2 1 20 2345 Problema 2",
        2,
        dt.timedelta(seconds=10),
    )
    consegna = p._evento_operativo(
        "110", ["1", "1", "1234"], 3, dt.timedelta(seconds=20)
    )
    p._registra(consegna, 3)
    assert typing.cast(
        "mersenne_backend.io.json.EventoConsegna", consegna
    ).corretta
    revisione_problema = p._evento_strutturale(
        "032", "PROT:2 1 2 20 4321 Problema 1", 4, dt.timedelta(seconds=30)
    )
    p._registra(revisione_problema, 4)
    p._parse_evento("00:00:40.000 112 PROT:3 PROT:5")
    cancellazione = typing.cast(
        "mersenne_backend.io.json.EventoRevisioneConsegna", p.eventi[-1]
    )
    assert cancellazione.operazione == "ELIMINAZIONE"
    assert cancellazione.corretta is False
    with pytest.raises(ValueError, match="famiglia incompatibile"):
        p._parse_evento("00:00:50.000 123 PROT:3 PROT:6")


def test_parser_scambio_multiario_mantiene_le_due_origini() -> None:
    """La correttezza non dipende dall'ordine degli elementi multiari."""

    def correttezze(segmenti: str) -> tuple[bool, bool]:
        p = mersenne_backend.io.importazione_journal._Parser([], "test")
        p._parse_definizione("--- 004 1 20 1234 CREAZIONE:0@NULL Problema 1")
        p._parse_definizione("--- 004 2 20 2345 CREAZIONE:0@NULL Problema 2")
        p._parse_definizione("--- 005 1 1 0 CREAZIONE:0@NULL Squadra 1 (--)")
        p._inizializza_configurazione(
            "--- 002 1:0 2:20 NULL.NULL;NULL 600-360 0 60 1 0 10 2 [] NULL"
        )
        p._evento_strutturale(
            "033", f"2 | {segmenti}", 2, dt.timedelta(seconds=10)
        )
        primo = p._evento_operativo(
            "110", ["1", "1", "1234"], 3, dt.timedelta(seconds=20)
        )
        secondo = p._evento_operativo(
            "110", ["1", "2", "2345"], 4, dt.timedelta(seconds=21)
        )
        return (
            typing.cast(
                "mersenne_backend.io.json.EventoConsegna", primo
            ).corretta,
            typing.cast(
                "mersenne_backend.io.json.EventoConsegna", secondo
            ).corretta,
        )

    assert correttezze(
        "DEF:1 1 2 20 1234 Problema 1 | DEF:2 2 1 20 2345 Problema 2"
    ) == (True, True)
    assert correttezze(
        "DEF:2 2 1 20 2345 Problema 2 | DEF:1 1 2 20 1234 Problema 1"
    ) == (True, True)


def test_parser_preserva_gli_spazi_significativi_dei_nomi() -> None:
    """Il separatore del protocollo non tronca il nome dell'elemento."""
    p = mersenne_backend.io.importazione_journal._Parser([], "test")
    p._parse_definizione("--- 004 1 20 1234 CREAZIONE:0@NULL Problema")
    p._parse_definizione("--- 005 1 1 0 CREAZIONE:0@NULL Squadra (--)")
    p._inizializza_configurazione(
        "--- 002 1:0 1:20 NULL.NULL;NULL 600-360 0 60 1 0 10 2 [] NULL"
    )
    p._parse_evento(
        "00:00:10.000 032 DEF:1 1 1 20 1234 Nome con spazio  PROT:2"
    )
    evento = typing.cast(
        "mersenne_backend.io.json.EventoRevisioneProblema", p.eventi[-1]
    )
    assert evento.snapshot.nome == "Nome con spazio "


def test_parser_preserva_spazi_unari_e_multiari() -> None:
    """Gli spazi dei nomi sopravvivono ai separatori della grammatica."""
    p = mersenne_backend.io.importazione_journal._Parser([], "test")
    p._parse_definizione("--- 004 1 20 1234 CREAZIONE:0@NULL Problema")
    p._parse_definizione("--- 004 2 20 2345 CREAZIONE:0@NULL Problema 2")
    p._parse_definizione("--- 005 1 1 0 CREAZIONE:0@NULL Squadra (--)")
    p._inizializza_configurazione(
        "--- 002 1:0 1:20 NULL.NULL;NULL 600-360 0 60 1 0 10 2 [] NULL"
    )
    p._parse_evento("00:00:10.000 032 DEF:1 1 1 20 1234  Nome  PROT:2")
    p._parse_evento(
        "00:00:11.000 033 2 | "
        "DEF:1 1 1 20 1234  Nome  |"
        r"DEF:2 2 1 20 2345 Nome\| \\Unicode  | PROT:3"
    )
    unaria = typing.cast(
        "mersenne_backend.io.json.EventoRevisioneProblema", p.eventi[0]
    )
    multiaria = typing.cast(
        "mersenne_backend.io.json.EventoRevisioneMultiariaProblemi", p.eventi[1]
    )
    assert unaria.snapshot.nome == " Nome "
    assert [elemento.snapshot.nome for elemento in multiaria.elementi] == [
        " Nome ",
        r"Nome| \Unicode ",
    ]


def test_parser_031_verifica_le_cardinalita_dichiarate() -> None:
    """Una 031 valida le cardinalità della propria configurazione."""
    p = mersenne_backend.io.importazione_journal._Parser([], "test")
    p._parse_definizione("--- 004 1 20 1234 CREAZIONE:0@NULL Problema 1")
    p._parse_definizione("--- 005 1 1 0 CREAZIONE:0@NULL Squadra 1 (--)")
    p._parse_definizione(
        "--- 005 2 2 0 CREAZIONE:1@00:00:10.000 Squadra 2 (--)"
    )
    p._inizializza_configurazione(
        "--- 002 1:0 1:20 NULL.NULL;NULL 600-360 0 60 1 0 10 2 [] NULL"
    )
    evento = p._evento_configurazione(
        "031",
        "2:0 1:20 NULL.NULL;NULL 600-360 0 60 1 0 10 2 [] NULL 0 0",
        2,
        dt.timedelta(seconds=10),
    )
    assert (
        typing.cast("mersenne_backend.io.json.EventoRevisioneGara", evento).tipo
        == "revisione_gara"
    )


def test_parser_rifiuta_documenti_completi_malformati() -> None:
    """Il completo rifiuta intestazioni, sezioni ed eventi incompleti."""
    with pytest.raises(TypeError, match="testuale"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            typing.cast("str", None)
        )
    with pytest.raises(ValueError, match="righe vuote"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso("\n")
    with pytest.raises(ValueError, match="Intestazione"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            "non valida\n--- 999 fine simulatore"
        )
    base = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "completo CHIAVE:1 Y=0@NULL\n"
    )
    with pytest.raises(ValueError, match="configurazione"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            base + "--- 999 fine simulatore"
        )
    configurazione = (
        "--- 002 0:NULL 0:0 NULL.NULL;NULL 600-600 0 60 1 0 10 2 [] NULL\n"
    )
    with pytest.raises(ValueError, match="011"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            base + configurazione + "--- 999 fine simulatore"
        )
    lista = "--- 011 0\n"
    with pytest.raises(ValueError, match="012"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            base + configurazione + lista + "--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="Cardinalità 011"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            base
            + configurazione
            + "--- 011 1\n--- 012 0\n--- 999 fine simulatore"
        )
    base_con_avvio = base.replace("Y=0@NULL", "Y=1@00:00:00.000")
    con_liste = base_con_avvio + configurazione + "--- 011 0\n--- 012 0\n"
    documento_vuoto = (
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            con_liste
            + "00:00:00.000 200 inizio gara PROT:1\n"
            + "--- 999 fine simulatore"
        )
    )
    assert isinstance(
        documento_vuoto, mersenne_backend.io.json.DocumentoJsonSorgente
    )
    assert documento_vuoto.documento.squadre == []
    with pytest.raises(ValueError, match="Riga incrementale"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            con_liste + "non evento\n--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="protocollo"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            con_liste + "00:00:00.000 200 inizio gara\n--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="non canonico"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            con_liste + "00:00:00.000 101 aggiorna punteggio esercizi PROT:1\n"
            "--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="aggiornamento 101"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            con_liste
            + "NULL 101 aggiorna punteggio esercizi\n--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="Codice incrementale"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            con_liste
            + "00:00:00.000 999 evento PROT:1\n--- 999 fine simulatore"
        )


def test_parser_copre_rami_di_validazione_secondari(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Copre rami di validazione non attraversati dai completi canonici."""
    p = mersenne_backend.io.importazione_journal._Parser([], "test")
    assert p._protocollo_origine("DEF:1") == 0
    p.riferimento_protocollo[1] = "consegna:PROT:1"
    with pytest.raises(ValueError, match="Predecessore inesistente"):
        p._origine_predecessore("PROT:2")
    assert p._origine_predecessore("PROT:1") == ("consegna:PROT:1", "PROT:1")
    with pytest.raises(ValueError, match="Revisione strutturale"):
        p._evento_strutturale("032", "DEF:1 1 1 2 3", 1, dt.timedelta())
    with pytest.raises(ValueError, match="configurazione precedente"):
        p._evento_configurazione("041", "0", 1, dt.timedelta())

    testo_negativo = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "completo CHIAVE:1 Y=-1@00:00:00.000\n"
        "--- 999 fine simulatore"
    )
    with pytest.raises(ValueError, match="negativa"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            testo_negativo
        )

    configurazione = (
        "--- 002 0:NULL 0:0 NULL.NULL;NULL 600-600 0 60 1 0 10 2 [] NULL\n"
    )
    testo_lista_errata = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "completo CHIAVE:1 Y=0@NULL\n"
        + configurazione
        + "--- 011 0\n--- 012 1\n--- 999 fine simulatore"
    )
    with pytest.raises(ValueError, match="Cardinalità 012"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            testo_lista_errata
        )

    parser_senza_configurazione = (
        mersenne_backend.io.importazione_journal._Parser(
            [
                "--- 001 inizializzazione simulatore, formato mersenne esteso "
                "completo CHIAVE:1 Y=0@NULL",
                configurazione.rstrip("\n"),
                "--- 011 0",
                "--- 012 0",
                "--- 999 fine simulatore",
            ],
            "test",
        )
    )
    monkeypatch.setattr(
        parser_senza_configurazione,
        "_inizializza_configurazione",
        lambda _: None,
    )
    with pytest.raises(ValueError, match="configurazione originaria"):
        parser_senza_configurazione.parse()

    parser_protocollo = mersenne_backend.io.importazione_journal._Parser(
        [
            "--- 001 inizializzazione simulatore, formato mersenne esteso "
            "completo CHIAVE:1 Y=1@00:00:00.000",
            configurazione.rstrip("\n"),
            "--- 011 0",
            "--- 012 0",
            "--- 999 fine simulatore",
        ],
        "test",
    )
    with pytest.raises(ValueError, match="protocolli"):
        parser_protocollo.parse()

    with pytest.raises(ValueError, match="Eliminazione operativa"):
        p._parse_evento("00:00:00.000 112 PROT:1 PROT:2 PROT:3")


@pytest.mark.anyio
async def test_importatore_completo_rifiuta_journal_incrementale() -> None:
    """L'analisi identifica un incrementale ma l'import completo lo rifiuta."""
    testo = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:101 X=0@NULL Y=0@NULL\n"
        "--- 999 fine simulatore\n"
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        testo
    )
    assert isinstance(
        analisi,
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    assert analisi.documento.modalita == "incrementale"
    with pytest.raises(ValueError, match="richiede un documento completo"):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            typing.cast("typing.Any", analisi), 1
        )
    with pytest.raises(ValueError, match="richiede un journal completo"):
        await (
            mersenne_backend.io.importazione_journal.importa_journal_esteso_completo
        )(testo, 1)


def test_parser_journal_esteso_incrementale_canonico_valida_righe() -> None:
    """L'incrementale canonico è riconosciuto senza applicare il delta."""
    percorso = (
        pathlib.Path(__file__).parents[3]
        / "docs"
        / "inventario-funzionalita-migrazione.md"
    )
    testo = percorso.read_text(encoding="utf-8")
    inizio = testo.index(
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:101"
    )
    fine = testo.index("--- 999 fine simulatore", inizio) + len(
        "--- 999 fine simulatore"
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        testo[inizio:fine]
    )
    assert isinstance(
        analisi,
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    assert analisi.documento.modalita == "incrementale"
    assert analisi.documento.punto_iniziale is not None
    assert analisi.documento.punto_iniziale.sequenza == 10
    assert analisi.documento.punto_finale.sequenza == 11
    assert len(analisi.eventi) == 2
    assert [evento.codice for evento in analisi.eventi] == ["101", "110"]
    assert analisi.eventi[1].protocollo == 11
    assert analisi.eventi[1].testo.endswith("2345 PROT:11")


def test_parser_incrementale_accetta_intervalli_del_completo_canonico() -> None:
    """Gli intervalli rappresentabili del completo restano validi in memoria."""
    completo = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        _journal_canonico()
    )
    assert isinstance(completo, mersenne_backend.io.json.DocumentoJsonSorgente)
    righe = _journal_canonico().splitlines()
    eventi = [riga for riga in righe[1:-1] if not riga.startswith("---")]
    punti_eventi: list[tuple[int, dt.timedelta]] = []
    ultimo_protocollo = 0
    for riga in eventi:
        evento = mersenne_backend.io.importazione_journal._scomponi_riga_evento(
            riga
        )
        if evento.protocollo is not None:
            ultimo_protocollo = evento.protocollo
        punti_eventi.append(
            (ultimo_protocollo, typing.cast("dt.timedelta", evento.tempo))
        )
    punti: list[tuple[int, dt.timedelta | None]] = [(0, None), *punti_eventi]

    def frammento(indice_x: int, indice_y: int) -> tuple[str, list[str]]:
        x_sequenza, x_tempo = punti[indice_x]
        y_sequenza, y_tempo = punti[indice_y]
        x_serializzato = (
            None
            if x_tempo is None
            else mersenne_backend.io.json._serializza_tempo(x_tempo)
        )
        y_serializzato = (
            None
            if y_tempo is None
            else mersenne_backend.io.json._serializza_tempo(y_tempo)
        )
        punto_x = mersenne_backend.io.json.PuntoRisposta(
            sequenza=x_sequenza, tempo=x_tempo
        )
        punto_y = mersenne_backend.io.json.PuntoRisposta(
            sequenza=y_sequenza, tempo=y_tempo
        )
        righe_delta: list[str] = []
        for punto, riga in zip(punti[1:], eventi, strict=True):
            punto_riga = mersenne_backend.io.json.PuntoRisposta(
                sequenza=punto[0], tempo=punto[1]
            )
            if (
                mersenne_backend.io.json._confronta_punti(punto_riga, punto_x)
                > 0
                and mersenne_backend.io.json._confronta_punti(
                    punto_riga, punto_y
                )
                <= 0
            ):
                righe_delta.append(riga)
        intestazione = (
            "--- 001 inizializzazione simulatore, formato mersenne esteso "
            "incrementale CHIAVE:101 "
            f"X={punto_x.sequenza}@{x_serializzato or 'NULL'} "
            f"Y={punto_y.sequenza}@{y_serializzato or 'NULL'}"
        )
        testo = "\n".join(
            [intestazione, *righe_delta, "--- 999 fine simulatore"]
        )
        return testo, righe_delta

    intervalli = [
        (indice_x, indice_y)
        for indice_x in range(len(punti))
        for indice_y in range(indice_x + 1, len(punti))
    ]
    assert len(intervalli) == 465
    for indice_x, indice_y in intervalli:
        testo, righe_delta = frammento(indice_x, indice_y)
        analisi = (
            mersenne_backend.io.importazione_journal.analizza_journal_esteso(
                testo
            )
        )
        assert isinstance(
            analisi,
            mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
        )
        assert [evento.testo for evento in analisi.eventi] == righe_delta
        assert all(
            re.search(r"(?:PROT:\d+|101)", riga) is not None
            for riga in righe_delta
        )


def test_parser_incrementale_verifica_jolly_con_base_esterna() -> None:
    """Le revisioni jolly locali verificano anche la squadra effettiva."""
    intestazione = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:1 X=13@00:02:35.000 Y=15@00:02:55.000\n"
    )
    conflitto = (
        intestazione
        + "00:02:40.000 122 PROT:7 00:01:50.000 2 1 PROT:14\n"
        + "00:02:50.000 122 PROT:8 00:01:50.000 2 1 PROT:15\n"
        + "--- 999 fine simulatore"
    )
    with pytest.raises(ValueError, match="più di un jolly"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            conflitto
        )

    liberato = (
        intestazione.replace("Y=15", "Y=16")
        + "00:02:40.000 122 PROT:7 00:01:50.000 2 1 PROT:14\n"
        + "00:02:45.000 123 PROT:14 PROT:15\n"
        + "00:02:50.000 120 2 1 PROT:16\n"
        + "--- 999 fine simulatore"
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        liberato
    )
    assert isinstance(
        analisi,
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    non_canonico = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:1 X=0@NULL Y=1@00:00:01.000\n"
        "00:00:00.000 101 aggiorna punteggio esercizi PROT:1\n"
        "--- 999 fine simulatore"
    )
    with pytest.raises(ValueError, match="non canonico"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            non_canonico
        )


def test_parser_esteso_rifiuta_cancellazione_di_famiglia_diversa() -> None:
    """Una cancellazione operativa deve riferire la famiglia corretta."""
    casi = [
        ("112 PROT:14 PROT:15", "112 PROT:7 PROT:15"),
        ("112 PROT:14 PROT:15", "112 PROT:12 PROT:15"),
    ]
    for originale, sostituita in casi:
        base = _journal_canonico()
        assert isinstance(
            mersenne_backend.io.importazione_journal.analizza_journal_esteso(
                base
            ),
            mersenne_backend.io.json.DocumentoJsonSorgente,
        )
        testo = _sostituisci_una_volta(base, originale, sostituita)
        with pytest.raises(ValueError, match="famiglia incompatibile"):
            mersenne_backend.io.importazione_journal.analizza_journal_esteso(
                testo
            )


def test_parser_esteso_rifiuta_revisione_di_famiglia_diversa() -> None:
    """Una revisione operativa deve riferire la famiglia corretta."""
    base = _journal_canonico()
    assert isinstance(
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(base),
        mersenne_backend.io.json.DocumentoJsonSorgente,
    )
    testo = _sostituisci_una_volta(
        base,
        "111 PROT:4 00:01:10.000 1 1 1234 PROT:13",
        "111 PROT:7 00:01:10.000 1 1 1234 PROT:13",
    )
    with pytest.raises(ValueError, match="famiglia incompatibile"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(testo)


@pytest.mark.parametrize(
    ("originale", "sostituita"),
    [
        (
            "032 DEF:1 1 1 20 1234 Problema 1 revisionato PROT:20",
            "032 DEF:1 99 1 20 1234 Problema 1 revisionato PROT:20",
        ),
        (
            "DEF:2 2 1 20 2345 Problema 2 | PROT:25",
            "DEF:2 99 1 20 2345 Problema 2 | PROT:25",
        ),
        (
            "035 DEF:1 1 1 0 Squadra Alfa revisionata (--) PROT:21",
            "035 DEF:1 99 1 0 Squadra Alfa revisionata (--) PROT:21",
        ),
        ("034 PROT:25 1 PROT:26", "034 DEF:1 99 PROT:26"),
    ],
)
def test_parser_esteso_rifiuta_identita_def_incompatibile(
    originale: str, sostituita: str
) -> None:
    """DEF deve coincidere con l'identità dichiarata nella riga."""
    base = _journal_canonico()
    assert isinstance(
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(base),
        mersenne_backend.io.json.DocumentoJsonSorgente,
    )
    testo = _sostituisci_una_volta(base, originale, sostituita)
    with pytest.raises(ValueError, match="identità incompatibile"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(testo)


@pytest.mark.parametrize(
    ("riga", "origine", "numero", "nome"),
    [
        (
            "00:03:40.000 032 PROT:25 1 2 20 4321 Primo aggiornato PROT:26",
            "problema:origine:1",
            2,
            "Primo aggiornato",
        ),
        (
            "00:03:40.000 032 PROT:25 2 1 20 4321 Secondo aggiornato PROT:26",
            "problema:origine:2",
            1,
            "Secondo aggiornato",
        ),
    ],
)
def test_parser_esteso_risolve_snapshot_multiario(
    riga: str, origine: str, numero: int, nome: str
) -> None:
    """PROT multiario risolve la risorsa originaria richiesta."""
    base = _journal_canonico()
    assert isinstance(
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(base),
        mersenne_backend.io.json.DocumentoJsonSorgente,
    )
    testo = _sostituisci_una_volta(
        base, "00:03:40.000 034 PROT:25 1 PROT:26", riga
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        testo
    )
    assert isinstance(analisi, mersenne_backend.io.json.DocumentoJsonSorgente)
    documento = analisi.documento
    evento = typing.cast(
        "mersenne_backend.io.json.EventoRevisioneProblema",
        next(
            elemento.evento
            for elemento in documento.cronologia
            if getattr(elemento.evento, "riferimento", None)
            == "revisione-problema:PROT:26"
        ),
    )
    assert evento.riferimento_evento_originale == origine
    assert evento.snapshot.num_originario == int(origine.rsplit(":", 1)[1])
    assert evento.snapshot.num == numero
    assert evento.snapshot.nome == nome
    assert evento.snapshot.risposta_corretta == 4321
    assert evento.predecessore == "PROT:25"
    assert set(evento.campi_modificati) == {"nome", "risposta_corretta"}
    multiaria = typing.cast(
        "mersenne_backend.io.json.EventoRevisioneMultiariaProblemi",
        next(
            elemento.evento
            for elemento in documento.cronologia
            if getattr(elemento.evento, "riferimento", None)
            == "revisione-multiaria-problemi:PROT:25"
        ),
    )
    altro = next(
        elemento
        for elemento in multiaria.elementi
        if elemento.riferimento_evento_originale != origine
    )
    assert altro.snapshot.num_originario == (2 if numero == 2 else 1)
    assert altro.snapshot.num == (1 if numero == 2 else 2)


def test_parser_esteso_rifiuta_risorsa_assente_nella_multiaria() -> None:
    """PROT multiario non può riferire una risorsa diversa dalle sue."""
    base = _journal_canonico()
    assert isinstance(
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(base),
        mersenne_backend.io.json.DocumentoJsonSorgente,
    )
    testo = _sostituisci_una_volta(
        base,
        "00:03:40.000 034 PROT:25 1 PROT:26",
        "00:03:40.000 032 PROT:25 3 1 20 4321 Terzo aggiornato PROT:26",
    )
    with pytest.raises(ValueError, match="Snapshot predecessore inesistente"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(testo)


@pytest.mark.parametrize(
    ("descrizione", "modifica"),
    [
        (
            "risposta fuori intervallo",
            lambda testo: _sostituisci_una_volta(
                testo, "110 1 1 9999 PROT:4", "110 1 1 10000 PROT:4"
            ),
        ),
        (
            "squadra inesistente",
            lambda testo: _sostituisci_una_volta(
                testo, "110 1 1 9999 PROT:4", "110 999 1 9999 PROT:4"
            ),
        ),
        (
            "chiave fuori intervallo",
            lambda testo: _sostituisci_una_volta(
                testo,
                "--- 005 1 1 0 CREAZIONE:0@NULL Squadra Alfa (--)",
                "--- 005 1 2147483648 0 CREAZIONE:0@NULL Squadra Alfa (--)",
            ),
        ),
        (
            "predecessore non in testa",
            lambda testo: _sostituisci_una_volta(
                testo, "033 2 | PROT:20", "033 2 | DEF:1"
            ),
        ),
        (
            "predecessore unario con risorsa incoerente",
            lambda testo: _sostituisci_una_volta(
                testo,
                "033 2 | PROT:20 1 2 20 1234 Problema 1 revisionato",
                "033 2 | PROT:20 3 2 20 1234 Problema 1 revisionato",
            ),
        ),
    ],
)
def test_parser_rifiuta_controesempi_di_validazione(
    descrizione: str, modifica: typing.Callable[[str], str]
) -> None:
    """Il parser applica le stesse invarianti del modello JSON."""
    del descrizione
    base = _journal_canonico()
    assert isinstance(
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(base),
        mersenne_backend.io.json.DocumentoJsonSorgente,
    )
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            modifica(base)
        )


@pytest.mark.anyio
async def test_importatore_rivalida_il_documento_sorgente_del_journal() -> None:
    """Il wrapper interno non permette di saltare la validazione JSON."""
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        _journal_canonico()
    )
    assert isinstance(analisi, mersenne_backend.io.json.DocumentoJsonSorgente)
    documento = analisi.documento

    def documento_con_evento(
        indice: int, aggiornamenti: dict[str, object]
    ) -> mersenne_backend.io.json.DocumentoJsonSorgenteModello:
        cronologia = list(documento.cronologia)
        evento = cronologia[indice].evento.model_copy(update=aggiornamenti)
        cronologia[indice] = cronologia[indice].model_copy(
            update={"evento": evento}
        )
        return documento.model_copy(update={"cronologia": cronologia})

    indice_consegna = next(
        indice
        for indice, elemento in enumerate(documento.cronologia)
        if isinstance(elemento.evento, mersenne_backend.io.json.EventoConsegna)
    )
    indice_revisione = next(
        indice
        for indice, elemento in enumerate(documento.cronologia)
        if isinstance(
            elemento.evento, mersenne_backend.io.json.EventoRevisioneProblema
        )
        and elemento.evento.tipo == "eliminazione_problema"
    )
    casi = [
        documento_con_evento(indice_consegna, {"risposta_consegnata": 10000}),
        documento_con_evento(
            indice_consegna, {"squadra": "squadra:origine:999"}
        ),
        documento.model_copy(
            update={
                "gara": documento.gara.model_copy(
                    update={"chiave_sorteggio": 2147483648}
                )
            }
        ),
        documento_con_evento(indice_revisione, {"predecessore": "DEF:1"}),
    ]
    for caso in casi:
        with pytest.raises(ValueError):
            sorgente = mersenne_backend.io.json.DocumentoJsonSorgente(caso)
            await mersenne_backend.io.importazione_json.importa_json_completo(
                sorgente, 1
            )


def test_parser_journal_esteso_incrementale_rifiuta_codice_sconosciuto() -> (
    None
):
    """Un codice non previsto non viene ignorato nel frammento."""
    testo = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:101 X=8@00:01:55.000 Y=9@00:02:10.000\n"
        "00:02:00.000 999 evento PROT:9\n"
        "--- 999 fine simulatore"
    )
    with pytest.raises(ValueError, match="sconosciuto"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(testo)


def test_parser_rifiuta_grammatica_completa_incoerente() -> None:
    """Il completo rifiuta cardinalità, payload e intestazioni incoerenti."""
    base = _journal_canonico()
    casi = [
        (
            "cardinalità",
            _sostituisci_una_volta(
                base, "--- 002 2+1:NULL", "--- 002 99+1:NULL"
            ),
        ),
        (
            "stato",
            _sostituisci_una_volta(
                base, "200 inizio gara PROT:1", "200 garbage PROT:1"
            ),
        ),
        (
            "operazione",
            _sostituisci_una_volta(
                base, "110 1 1 9999 PROT:4", "110 1 1 9999 EXTRA PROT:4"
            ),
        ),
        (
            "multiaria",
            _sostituisci_una_volta(base, "033 2 | PROT:20", "033 2 PROT:20"),
        ),
        (
            "punto X",
            _sostituisci_una_volta(
                base,
                "completo CHIAVE:101 Y=",
                "completo CHIAVE:101 X=0@NULL Y=",
            ),
        ),
        (
            "avvio duplicato",
            _sostituisci_una_volta(
                base,
                "00:00:20.000 201 sospensione gara PROT:2",
                "00:00:20.000 200 inizio gara PROT:2\n"
                "00:00:20.000 201 sospensione gara PROT:3",
            ),
        ),
    ]
    for descrizione, testo in casi:
        del descrizione
        with pytest.raises(ValueError):
            mersenne_backend.io.importazione_journal.analizza_journal_esteso(
                testo
            )


def test_parser_incrementale_conserva_righe_e_verifica_intervallo() -> None:
    """L'incrementale conserva gli eventi e verifica i limiti locali."""
    base = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:101 X=8@00:01:55.000 Y=9@00:02:10.000\n"
    )
    base_senza_x = _sostituisci_una_volta(base, " X=8@00:01:55.000", "")
    base_con_punti_invertiti = _sostituisci_una_volta(
        _sostituisci_una_volta(base, "X=8@", "X=10@"), "Y=9@", "Y=8@"
    )
    evento = "00:02:10.000 130 1 -5 PROT:9\n"
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        base + evento + "--- 999 fine simulatore"
    )
    assert isinstance(
        analisi,
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    assert [riga.testo for riga in analisi.eventi] == [evento.rstrip("\n")]
    assert analisi.eventi[0].protocollo == 9
    with pytest.raises(ValueError, match="deve contenere X"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            base_senza_x + evento + "--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="duplicato"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            base
            + evento
            + evento.replace("130 1 -5", "130 1 4")
            + "--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="non può seguire Y"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            base_con_punti_invertiti + "--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="non sono ordinati"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            base
            + evento
            + evento.replace("PROT:9", "PROT:8")
            + "--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="coprono esattamente"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            base
            + evento.replace("PROT:9", "PROT:8")
            + "--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="supera Y"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            base
            + evento.replace("PROT:9", "PROT:10")
            + "--- 999 fine simulatore"
        )
    simultaneo = (
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            base
            + evento.replace("00:02:10.000", "00:01:55.000")
            + "--- 999 fine simulatore"
        )
    )
    assert isinstance(
        simultaneo,
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    with pytest.raises(ValueError, match="supera Y"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            base
            + evento.replace("00:02:10.000", "00:02:11.000")
            + "--- 999 fine simulatore"
        )


def test_parser_incrementale_verifica_tempo_ordine_e_virtuali() -> None:
    """I controlli locali distinguono sequenza, tempo e ordine dei virtuali."""
    base = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:101 X=8@00:01:55.000 Y=10@00:02:10.000\n"
    )
    valido = (
        base
        + "00:01:55.000 110 1 2 2345 PROT:9\n"
        + "00:02:00.000 101 aggiorna punteggio esercizi\n"
        + "00:02:10.000 110 1 2 2345 PROT:10\n"
        + "--- 999 fine simulatore"
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        valido
    )
    assert isinstance(
        analisi,
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    casi_negativi = (
        ("00:01:54.000 110 1 2 2345 PROT:9", "precede temporalmente"),
        ("00:02:11.000 110 1 2 2345 PROT:9", "supera temporalmente"),
        (
            "00:02:00.000 110 1 2 2345 PROT:9\n"
            "00:01:59.000 110 1 2 2345 PROT:10",
            "ordinati temporalmente",
        ),
        (
            "00:02:00.000 101 aggiorna punteggio esercizi\n"
            "00:02:00.000 101 aggiorna punteggio esercizi\n"
            "00:02:10.000 110 1 2 2345 PROT:9",
            "duplicato",
        ),
    )
    for righe, messaggio in casi_negativi:
        with pytest.raises(ValueError, match=messaggio):
            mersenne_backend.io.importazione_journal.analizza_journal_esteso(
                base + righe + "\n--- 999 fine simulatore"
            )
    with pytest.raises(ValueError, match="Y deve avere"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            base.replace("Y=10@00:02:10.000", "Y=NULL@00:02:10.000")
            + "--- 999 fine simulatore"
        )


def test_parser_incrementale_attraversa_l_avvio() -> None:
    """Un frammento può iniziare prima dell'avvio e terminarvi dopo."""
    testo = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:1 X=1@NULL Y=3@00:00:10.000\n"
        "NULL 032 DEF:1 1 1 20 1234 Nome PROT:2\n"
        "00:00:00.000 200 inizio gara PROT:3\n"
        "--- 999 fine simulatore"
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        testo
    )
    assert isinstance(
        analisi,
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    assert [evento.tempo for evento in analisi.eventi] == [None, dt.timedelta()]
    casi_negativi = (
        (testo.replace("X=1@NULL", "X=1@00:00:01.000"), "pre-avvio"),
        (testo.replace("Y=3@00:00:10.000", "Y=3@NULL"), "temporizzato"),
        (
            testo.replace(
                "00:00:00.000 200 inizio gara", "00:00:10.000 200 inizio gara"
            ),
            "zero",
        ),
        (
            testo.replace(
                "NULL 032 DEF:1 1 1 20 1234 Nome PROT:2",
                "NULL 110 1 1 1234 PROT:2",
            ),
            "compatibile con Y",
        ),
    )
    for caso, messaggio in casi_negativi:
        with pytest.raises(ValueError, match=messaggio):
            mersenne_backend.io.importazione_journal.analizza_journal_esteso(
                caso
            )
    with pytest.raises(ValueError, match="richiede un avvio"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            testo.replace(
                "NULL 032 DEF:1 1 1 20 1234 Nome PROT:2\n"
                "00:00:00.000 200 inizio gara PROT:3",
                "00:00:10.000 110 1 1 1234 PROT:2",
            )
        )
    with pytest.raises(ValueError, match="richiede un avvio"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            testo.replace(
                "NULL 032 DEF:1 1 1 20 1234 Nome PROT:2\n"
                "00:00:00.000 200 inizio gara PROT:3",
                "00:00:10.000 210 fine gara PROT:2",
            )
        )
    with pytest.raises(ValueError, match="già un avvio"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            "--- 001 inizializzazione simulatore, formato mersenne esteso "
            "incrementale CHIAVE:1 X=0@NULL Y=2@00:00:00.000\n"
            "00:00:00.000 200 inizio gara PROT:1\n"
            "00:00:00.000 200 inizio gara PROT:2\n"
            "--- 999 fine simulatore"
        )
    with pytest.raises(ValueError, match="già un avvio"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            "--- 001 inizializzazione simulatore, formato mersenne esteso "
            "incrementale CHIAVE:1 X=1@00:00:00.000 "
            "Y=2@00:00:10.000\n"
            "00:00:00.000 200 inizio gara PROT:2\n"
            "--- 999 fine simulatore"
        )


def test_parser_incrementale_rifiuta_predecessori_incompatibili() -> None:
    """Gli stati e le eliminazioni delimitano le catene locali."""
    base = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:1 X=0@NULL Y=4@00:00:10.000\n"
    )
    casi = (
        base
        + "00:00:00.000 200 inizio gara PROT:1\n"
        + "00:00:01.000 121 fine inserimenti jolly PROT:2\n"
        + "00:00:02.000 122 PROT:2 00:00:02.000 1 1 PROT:3\n"
        + "--- 999 fine simulatore",
        base
        + "00:00:00.000 200 inizio gara PROT:1\n"
        + "00:00:01.000 201 sospensione gara PROT:2\n"
        + "00:00:02.000 131 PROT:2 00:00:02.000 1 1 PROT:3\n"
        + "--- 999 fine simulatore",
        base
        + "00:00:00.000 200 inizio gara PROT:1\n"
        + "00:00:00.000 110 1 1 1 PROT:2\n"
        + "00:00:01.000 112 PROT:2 PROT:3\n"
        + "00:00:02.000 111 PROT:3 00:00:02.000 1 1 1 PROT:4\n"
        + "--- 999 fine simulatore",
    )
    for testo in casi:
        with pytest.raises(ValueError, match=r"incompatibile|eliminata|testa"):
            mersenne_backend.io.importazione_journal.analizza_journal_esteso(
                testo
            )

    with pytest.raises(ValueError, match="Numero della risorsa"):
        mersenne_backend.io.importazione_journal._valida_riga_incrementale(
            "00:00:01.000 110 -1 1 1 PROT:1"
        )
    with pytest.raises(ValueError, match="Numero della risorsa"):
        mersenne_backend.io.importazione_journal._valida_riga_incrementale(
            "00:00:01.000 032 DEF:1 -1 1 20 1234 Nome PROT:1"
        )
    with pytest.raises(ValueError, match="duplicata"):
        mersenne_backend.io.importazione_journal._valida_riga_incrementale(
            "00:00:01.000 033 2 | DEF:1 1 1 20 1234 Uno | "
            "DEF:1 1 2 20 2345 Due | PROT:1"
        )
    with pytest.raises(ValueError, match="Numero della squadra"):
        mersenne_backend.io.importazione_journal._valida_riga_incrementale(
            "00:00:01.000 130 0 -2 PROT:1"
        )
    with pytest.raises(ValueError, match="Numero della risorsa"):
        mersenne_backend.io.importazione_journal._valida_riga_incrementale(
            "00:00:01.000 122 PROT:1 00:00:01.000 0 1 PROT:2"
        )
    with pytest.raises(ValueError, match="Numero della squadra"):
        mersenne_backend.io.importazione_journal._valida_riga_incrementale(
            "00:00:01.000 131 PROT:1 00:00:01.000 0 -2 PROT:2"
        )
    with pytest.raises(ValueError, match="Elemento multiario"):
        mersenne_backend.io.importazione_journal._valida_strutturale(
            "033", "2 | DEF:1 | DEF:2"
        )


def test_parser_incrementale_rispetta_le_identita_multiarie() -> None:
    """Un'eliminazione multiaria chiude una sola identità originaria."""
    base = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:1 X=1@00:00:00.000 "
        "Y=4@00:00:30.000\n"
    )
    positivo = (
        base + "00:00:10.000 033 2 | DEF:1 1 2 20 1234 Uno | "
        "DEF:2 2 1 20 2345 Due | PROT:2\n"
        + "00:00:20.000 034 PROT:2 1 PROT:3\n"
        + "00:00:30.000 032 PROT:2 2 1 20 2345 Due revisionato PROT:4\n"
        + "--- 999 fine simulatore"
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        positivo
    )
    assert isinstance(
        analisi,
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    assert [evento.protocollo for evento in analisi.eventi] == [2, 3, 4]
    negativi = (
        positivo.replace("032 PROT:2 2 1 20 2345", "032 PROT:2 1 1 20 1234"),
        positivo.replace("032 PROT:2 2 1 20 2345", "032 DEF:2 1 1 20 1234"),
    )
    for testo in negativi:
        with pytest.raises(ValueError, match=r"identità|eliminata"):
            mersenne_backend.io.importazione_journal.analizza_journal_esteso(
                testo
            )

    squadre = (
        base + "00:00:10.000 036 2 | DEF:1 1 1 0 Uno (--) | "
        "DEF:2 2 2 0 Due (--) | PROT:2\n"
        + "00:00:20.000 037 PROT:2 1 PROT:3\n"
        + "00:00:30.000 035 PROT:2 2 2 0 Due revisionato (--) PROT:4\n"
        + "--- 999 fine simulatore"
    )
    analisi_squadre = (
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            squadre
        )
    )
    assert isinstance(
        analisi_squadre,
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    with pytest.raises(ValueError, match=r"identità|eliminata"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            squadre.replace(
                "035 PROT:2 2 2 0 Due revisionato",
                "035 PROT:2 1 1 0 Uno revisionato",
            )
        )


def test_parser_esteso_ammette_stati_amministrativi_pre_avvio() -> None:
    """121 e TERMINE possono essere registrati prima dell'avvio."""
    completo = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "completo CHIAVE:1 Y=2@NULL\n"
        "--- 002 0:NULL 0:0 NULL.NULL;NULL 600-600 0 60 1 0 10 2 [] NULL\n"
        "--- 011 0\n"
        "--- 012 0\n"
        "NULL 121 fine inserimenti jolly PROT:1\n"
        "NULL 210 fine gara PROT:2\n"
        "--- 999 fine simulatore"
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        completo
    )
    assert isinstance(analisi, mersenne_backend.io.json.DocumentoJsonSorgente)
    assert [evento.evento.tipo for evento in analisi.documento.cronologia] == [
        "fine_inserimento_jolly",
        "termine",
    ]
    with pytest.raises(ValueError, match="Termine non valido"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            completo.replace(
                "NULL 210 fine gara PROT:2",
                "NULL 210 fine gara PROT:2\nNULL 210 fine gara PROT:3",
            )
        )


@pytest.mark.anyio
async def test_importa_journal_esteso_roundtrip_preserva_pre_avvio(
    client_amministratore_import_journal: httpx.AsyncClient,
) -> None:
    """Gli eventi NULL restano anteriori all'avvio nel round-trip reale."""
    del client_amministratore_import_journal
    testo = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "completo CHIAVE:1 Y=5@00:00:01.000\n"
        "--- 002 1:0 1:20 NULL.NULL;NULL 600-600 0 60 1 0 10 2 [] NULL\n"
        "--- 011 0\n"
        "--- 012 0\n"
        "--- 004 1 20 1234 CREAZIONE:0@NULL Problema\n"
        "--- 005 1 1 0 CREAZIONE:0@NULL Squadra (--)\n"
        "NULL 032 DEF:1 1 1 20 4321 Problema pre PROT:1\n"
        "NULL 121 fine inserimenti jolly PROT:2\n"
        "NULL 210 fine gara PROT:3\n"
        "00:00:00.000 200 inizio gara PROT:4\n"
        "00:00:01.000 110 1 1 4321 PROT:5\n"
        "--- 999 fine simulatore"
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        testo
    )
    assert isinstance(analisi, mersenne_backend.io.json.DocumentoJsonSorgente)
    importata = await (
        mersenne_backend.io.importazione_journal.importa_journal_esteso_completo
    )(testo, 1, "Round-trip pre-avvio")
    riesportato = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
    )(
        typing.cast("mersenne_backend.persistenza.gara.Gara", importata).id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=analisi.documento.punto_finale.sequenza,
            tempo=analisi.documento.punto_finale.tempo,
        ),
    )
    risultato_analizzato = (
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            riesportato
        )
    )
    assert isinstance(
        risultato_analizzato, mersenne_backend.io.json.DocumentoJsonSorgente
    )
    documento_analizzato = risultato_analizzato.documento
    revisione = documento_analizzato.cronologia[0].evento
    chiusura = documento_analizzato.cronologia[1].evento
    termine = documento_analizzato.cronologia[2].evento
    avvio = documento_analizzato.cronologia[3].evento
    consegna = documento_analizzato.cronologia[4].evento
    assert isinstance(
        revisione, mersenne_backend.io.json.EventoRevisioneProblema
    )
    assert isinstance(chiusura, mersenne_backend.io.json.EventoStato)
    assert isinstance(termine, mersenne_backend.io.json.EventoStato)
    assert isinstance(avvio, mersenne_backend.io.json.EventoStato)
    assert isinstance(consegna, mersenne_backend.io.json.EventoConsegna)
    assert revisione.tempo_registrazione is None
    assert chiusura.tempo_gara is None
    assert termine.tempo_gara is None
    assert avvio.tempo_gara == dt.timedelta()
    assert consegna.tempo_gara == dt.timedelta(seconds=1)
    assert revisione.creata_il < avvio.avvenuto_il
    assert chiusura.avvenuto_il < avvio.avvenuto_il
    assert termine.avvenuto_il < avvio.avvenuto_il
    assert riesportato.splitlines() == testo.splitlines()
    assert [
        riga.split()[1]
        for riga in riesportato.splitlines()
        if not riga.startswith("---")
    ] == ["032", "121", "210", "200", "110"]


def test_parser_completo_e_incrementale_allineano_termine_e_avvio() -> None:
    """Una gara terminata prima dell'avvio conserva l'ordine nativo."""
    completo = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "completo CHIAVE:1 Y=2@00:00:00.000\n"
        "--- 002 0:NULL 0:0 NULL.NULL;NULL 600-600 0 60 1 0 10 2 [] NULL\n"
        "--- 011 0\n"
        "--- 012 0\n"
        "00:00:00.000 210 fine gara PROT:1\n"
        "00:00:00.000 200 inizio gara PROT:2\n"
        "--- 999 fine simulatore"
    )
    analisi_completa = (
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            completo
        )
    )
    assert isinstance(
        analisi_completa, mersenne_backend.io.json.DocumentoJsonSorgente
    )
    incrementale = completo.replace(
        "completo CHIAVE:1 Y=2@00:00:00.000",
        "incrementale CHIAVE:1 X=0@NULL Y=2@00:00:00.000",
    ).replace(
        "--- 002 0:NULL 0:0 NULL.NULL;NULL 600-600 0 60 1 0 10 2 [] NULL\n"
        "--- 011 0\n"
        "--- 012 0\n",
        "",
    )
    analisi_incrementale = (
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            incrementale
        )
    )
    assert isinstance(
        analisi_incrementale,
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    assert [evento.codice for evento in analisi_incrementale.eventi] == [
        "210",
        "200",
    ]


def test_parser_incrementale_ammette_stati_amministrativi_pre_avvio() -> None:
    """121 e TERMINE nulli sono ammessi anche nel delta pre-avvio."""
    testo = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:1 X=0@NULL Y=2@NULL\n"
        "NULL 121 fine inserimenti jolly PROT:1\n"
        "NULL 210 fine gara PROT:2\n"
        "--- 999 fine simulatore"
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        testo
    )
    assert isinstance(
        analisi,
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    assert [evento.codice for evento in analisi.eventi] == ["121", "210"]
    with pytest.raises(ValueError, match="già un termine"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            testo.replace(
                "NULL 210 fine gara PROT:2",
                "NULL 210 fine gara PROT:2\nNULL 210 fine gara PROT:3",
            ).replace("Y=2@NULL", "Y=3@NULL")
        )


def test_parser_incrementale_registra_le_teste_delle_configurazioni() -> None:
    """Un predecessore 041 presente non può essere usato da una 111."""
    testo = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:1 X=0@NULL Y=3@00:00:10.000\n"
        "00:00:00.000 200 inizio gara PROT:1\n"
        "00:00:01.000 041 0 PROT:2\n"
        "00:00:02.000 111 PROT:2 00:00:02.000 1 1 1234 PROT:3\n"
        "--- 999 fine simulatore"
    )
    with pytest.raises(ValueError, match=r"tipo incompatibile|testa"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(testo)


def test_parser_incrementale_distingue_le_catene_operativa() -> None:
    """Eventi omogenei indipendenti mantengono teste e identità separate."""
    consegne = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:1 X=1@00:00:00.000 Y=4@00:00:30.000\n"
        "00:00:10.000 110 1 1 1111 PROT:2\n"
        "00:00:20.000 110 1 1 2222 PROT:3\n"
        "00:00:30.000 111 PROT:2 00:00:10.000 1 1 3333 PROT:4\n"
        "--- 999 fine simulatore"
    )
    assert isinstance(
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            consegne
        ),
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    bonus = consegne.replace(
        "00:00:10.000 110 1 1 1111 PROT:2\n"
        "00:00:20.000 110 1 1 2222 PROT:3\n"
        "00:00:30.000 111 PROT:2 00:00:10.000 1 1 3333 PROT:4",
        "00:00:10.000 130 1 1 PROT:2\n"
        "00:00:20.000 130 1 2 PROT:3\n"
        "00:00:30.000 131 PROT:2 00:00:10.000 1 3 PROT:4",
    )
    assert isinstance(
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(bonus),
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    jolly = consegne.replace(
        "00:00:10.000 110 1 1 1111 PROT:2\n"
        "00:00:20.000 110 1 1 2222 PROT:3\n"
        "00:00:30.000 111 PROT:2 00:00:10.000 1 1 3333 PROT:4",
        "00:00:10.000 120 1 1 PROT:2\n"
        "00:00:20.000 120 2 1 PROT:3\n"
        "00:00:30.000 122 PROT:2 00:00:10.000 1 2 PROT:4",
    )
    assert isinstance(
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(jolly),
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    testa_superata = consegne.replace(
        "00:00:10.000 110 1 1 1111 PROT:2\n"
        "00:00:20.000 110 1 1 2222 PROT:3\n"
        "00:00:30.000 111 PROT:2 00:00:10.000 1 1 3333 PROT:4",
        "00:00:10.000 111 PROT:1 00:00:00.000 1 1 1111 PROT:2\n"
        "00:00:20.000 111 PROT:1 00:00:00.000 1 1 2222 PROT:3\n"
        "00:00:30.000 111 PROT:2 00:00:10.000 1 1 3333 PROT:4",
    )
    with pytest.raises(ValueError, match="non è più testa"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            testa_superata
        )
    testa_nota_superata = consegne.replace(
        "00:00:10.000 110 1 1 1111 PROT:2\n"
        "00:00:20.000 110 1 1 2222 PROT:3\n"
        "00:00:30.000 111 PROT:2 00:00:10.000 1 1 3333 PROT:4",
        "00:00:10.000 110 1 1 1111 PROT:2\n"
        "00:00:20.000 111 PROT:2 00:00:10.000 1 1 2222 PROT:3\n"
        "00:00:30.000 111 PROT:2 00:00:10.000 1 1 3333 PROT:4",
    )
    with pytest.raises(ValueError, match="non è più testa"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            testa_nota_superata
        )


def test_parser_incrementale_rifiuta_teste_strutturali_superate() -> None:
    """DEF e PROT già superati non possono riaprire una catena locale."""
    base = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:1 X=1@00:00:00.000 Y=3@00:00:30.000\n"
    )
    for corpo in (
        "00:00:10.000 032 DEF:1 1 1 20 1234 Uno PROT:2\n"
        "00:00:20.000 032 DEF:1 1 1 20 1234 Due PROT:3\n",
        "00:00:10.000 034 DEF:1 1 PROT:2\n"
        "00:00:20.000 032 DEF:1 1 1 20 1234 Due PROT:3\n",
        "00:00:10.000 111 PROT:1 00:00:00.000 1 1 1234 PROT:2\n"
        "00:00:20.000 111 PROT:1 00:00:00.000 1 1 2345 PROT:3\n",
    ):
        with pytest.raises(ValueError, match=r"testa|eliminata"):
            mersenne_backend.io.importazione_journal.analizza_journal_esteso(
                base + corpo + "--- 999 fine simulatore"
            )


def test_parser_incrementale_verifica_la_sospensione_locale() -> None:
    """Una sospensione nota congela gli eventi e il punto finale."""
    positivo = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:1 X=1@00:00:00.000 Y=3@00:00:10.000\n"
        "00:00:10.000 201 sospensione gara PROT:2\n"
        "00:00:10.000 202 ripresa gara PROT:3\n"
        "--- 999 fine simulatore"
    )
    assert isinstance(
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            positivo
        ),
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    con_evento_fuori_tempo = positivo.replace(
        "Y=3@00:00:10.000", "Y=3@00:00:20.000"
    ).replace(
        "00:00:10.000 202 ripresa gara",
        "00:00:20.000 121 fine inserimenti jolly",
    )
    with pytest.raises(ValueError, match="tempo congelato"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            con_evento_fuori_tempo
        )
    con_punto_finale_fuori_tempo = positivo.replace(
        "Y=3@00:00:10.000", "Y=3@00:00:30.000"
    ).replace("\n00:00:10.000 202 ripresa gara PROT:3", "")
    with pytest.raises(ValueError, match="tempo congelato"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            con_punto_finale_fuori_tempo
        )
    sospensione_duplicata = positivo.replace(
        "00:00:10.000 202 ripresa gara PROT:3",
        "00:00:10.000 201 sospensione gara PROT:3",
    )
    with pytest.raises(ValueError, match="Sospensione incrementale"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            sospensione_duplicata
        )
    ripresa_fuori_tempo = positivo.replace(
        "00:00:10.000 202 ripresa gara", "00:00:11.000 202 ripresa gara"
    ).replace("Y=3@00:00:10.000", "Y=3@00:00:11.000")
    with pytest.raises(ValueError, match="tempo congelato"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            ripresa_fuori_tempo
        )
    due_riprese = positivo.replace(
        "X=1@00:00:00.000 Y=3@00:00:10.000", "X=1@00:00:10.000 Y=3@00:00:10.000"
    ).replace(
        "00:00:10.000 201 sospensione gara PROT:2\n"
        "00:00:10.000 202 ripresa gara PROT:3",
        "00:00:10.000 202 ripresa gara PROT:2\n"
        "00:00:10.000 202 ripresa gara PROT:3",
    )
    with pytest.raises(ValueError, match="senza sospensione"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            due_riprese
        )


def test_parser_incrementale_verifica_lo_stato_finale_di_y() -> None:
    """Y temporizzato richiede un avvio anche quando il delta è vuoto."""
    testo = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:1 X=0@NULL Y=0@00:00:30.000\n"
        "--- 999 fine simulatore"
    )
    with pytest.raises(ValueError, match="Y temporizzato"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(testo)
    tempo_nullo = testo.replace(
        "X=0@NULL Y=0@00:00:30.000", "X=1@00:00:00.000 Y=2@NULL"
    )
    with pytest.raises(ValueError, match="Y pre-avvio"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            tempo_nullo
        )


def test_parser_incrementale_rifiuta_famiglie_incompatibili_nella_base() -> (
    None
):
    """Un protocollo esterno non può cambiare famiglia nel frammento."""
    testo = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:1 X=1@00:00:00.000 Y=3@00:00:20.000\n"
        "00:00:10.000 111 PROT:1 00:00:00.000 1 1 1234 PROT:2\n"
        "00:00:20.000 131 PROT:1 00:00:00.000 1 3 PROT:3\n"
        "--- 999 fine simulatore"
    )
    with pytest.raises(ValueError, match="tipo incompatibile"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(testo)


def test_parser_incrementale_ripresa_della_sospensione_della_base() -> None:
    """Una ripresa esterna deve coincidere con il tempo di X."""
    valido = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:1 X=1@00:00:00.000 Y=2@00:00:00.000\n"
        "00:00:00.000 202 ripresa gara PROT:2\n"
        "--- 999 fine simulatore"
    )
    assert isinstance(
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            valido
        ),
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    invalido = valido.replace("Y=2@00:00:00.000", "Y=2@00:00:10.000").replace(
        "00:00:00.000 202", "00:00:10.000 202"
    )
    with pytest.raises(ValueError, match="tempo di X"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            invalido
        )


def test_parser_incrementale_copre_i_rami_delle_identita_locali() -> None:
    """Le identità simboliche coprono anche eliminazioni e catene ambigue."""
    riga_incompleta = mersenne_backend.io.importazione_journal.RigaJournal(
        testo="", tempo=None, codice="032", corpo="DEF:1", protocollo=1
    )
    assert (
        mersenne_backend.io.importazione_journal._identita_righe_incrementali(
            riga_incompleta
        )
        == []
    )
    eliminata = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:1 X=1@00:00:00.000 Y=4@00:00:30.000\n"
        "00:00:10.000 111 PROT:1 00:00:00.000 1 1 1234 PROT:2\n"
        "00:00:20.000 112 PROT:2 PROT:3\n"
        "00:00:30.000 111 PROT:1 00:00:00.000 1 1 2345 PROT:4\n"
        "--- 999 fine simulatore"
    )
    with pytest.raises(ValueError, match="catena eliminata"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            eliminata
        )
    ambigua = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:1 X=1@00:00:00.000 Y=4@00:00:30.000\n"
        "00:00:10.000 033 2 | DEF:1 1 1 20 1234 Uno | "
        "DEF:2 2 1 20 2345 Due | PROT:2\n"
        "00:00:20.000 032 PROT:2 3 1 20 2345 Tre PROT:3\n"
        "00:00:30.000 032 PROT:2 2 1 20 2345 Due PROT:4\n"
        "--- 999 fine simulatore"
    )
    with pytest.raises(ValueError, match="identità incompatibile"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            ambigua
        )


def test_parser_journal_esteso_canonico_valida_tutte_le_famiglie() -> None:
    """Il parser ricostruisce tutte le famiglie del journal canonico."""
    percorso = (
        pathlib.Path(__file__).parents[3]
        / "docs"
        / "inventario-funzionalita-migrazione.md"
    )
    testo = percorso.read_text(encoding="utf-8")
    inizio = testo.index(
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "completo CHIAVE:101"
    )
    fine = testo.index("--- 999 fine simulatore", inizio) + len(
        "--- 999 fine simulatore"
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        testo[inizio:fine]
    )
    assert isinstance(analisi, mersenne_backend.io.json.DocumentoJsonSorgente)
    documento = analisi.documento
    assert len(documento.cronologia) == 29
    assert len(analisi.virtuali_journal) == 1
    assert {elemento.evento.tipo for elemento in documento.cronologia} >= {
        "revisione_gara",
        "revisione_problema",
        "revisione_squadra",
        "revisione_multiaria_problemi",
        "revisione_multiaria_squadre",
        "eliminazione_problema",
        "eliminazione_squadra",
    }
    validato = (
        mersenne_backend.io.json.DocumentoJsonSorgenteModello.model_validate(
            documento.model_dump(mode="python")
        )
    )
    assert len(validato.cronologia) == 29
    with pytest.raises(ValueError, match="non rappresentabile"):
        mersenne_backend.io.importazione_journal._firma_documento_legacy(
            validato
        )


def test_parser_journal_esteso_rifiuta_grammatica_incompleta() -> None:
    """Una chiusura mancante non viene accettata come journal."""
    with pytest.raises(ValueError, match="terminare con 999"):
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            "--- 001 inizializzazione simulatore, formato mersenne esteso "
            "completo CHIAVE:101 Y=0@NULL\n"
        )


@pytest.mark.anyio
async def test_importa_journal_esteso_canonico_completo(
    client_amministratore_import_journal: httpx.AsyncClient,
) -> None:
    """Il completo canonico attraversa importazione e riesportazione."""
    client = client_amministratore_import_journal
    percorso = (
        pathlib.Path(__file__).parents[3]
        / "docs"
        / "inventario-funzionalita-migrazione.md"
    )
    testo_inventario = percorso.read_text(encoding="utf-8")
    inizio = testo_inventario.index(
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "completo CHIAVE:101"
    )
    fine = testo_inventario.index("--- 999 fine simulatore", inizio) + len(
        "--- 999 fine simulatore"
    )
    testo = testo_inventario[inizio:fine]
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        testo, "Gara canonica del journal"
    )
    assert isinstance(analisi, mersenne_backend.io.json.DocumentoJsonSorgente)
    importata = await (
        mersenne_backend.io.importazione_journal.importa_journal_esteso_completo
    )(testo, 1, "Gara canonica del journal")
    punto = analisi.documento.punto_finale
    riesportato = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
    )(
        typing.cast("mersenne_backend.persistenza.gara.Gara", importata).id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=punto.sequenza, tempo=punto.tempo
        ),
    )

    def righe_persistenti(valore: str) -> list[str]:
        return [
            riga
            for riga in valore.splitlines()
            if not riga.endswith(" 101 aggiorna punteggio esercizi")
        ]

    assert righe_persistenti(riesportato) == righe_persistenti(testo)
    righe_virtuali = [
        riga
        for riga in riesportato.splitlines()
        if riga.endswith(" 101 aggiorna punteggio esercizi")
    ]
    assert len(righe_virtuali) == 7
    assert [riga.split()[0] for riga in righe_virtuali] == [
        "00:00:30.000",
        "00:01:00.000",
        "00:01:30.000",
        "00:02:00.000",
        "00:02:30.000",
        "00:03:00.000",
        "00:03:30.000",
    ]
    assert len(riesportato.splitlines()) == 46
    assert riesportato.splitlines() == (
        _TEST_ESPORTAZIONE_JOURNAL.righe_canoniche_indipendenti()
    )

    documento_json = await (
        mersenne_backend.io.esportazione_json.esporta_json_completo
    )(
        typing.cast("mersenne_backend.persistenza.gara.Gara", importata).id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=punto.sequenza, tempo=punto.tempo
        ),
    )
    canonico_json = _json_canonico()
    esportato_json = documento_json.model_dump(mode="json")
    esportato_modello = (
        mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
            esportato_json
        )
    )
    canonico_modello = (
        mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
            canonico_json
        )
    )
    viste_esportate_per_elemento = cronologia_con_viste(esportato_modello)
    viste_canoniche_per_elemento = cronologia_con_viste(canonico_modello)
    persistenti_canonici = [
        elemento
        for elemento in canonico_json["cronologia"]
        if elemento["evento"].get("persistente") is True
    ]
    persistenti_esportati = [
        elemento
        for elemento in esportato_json["cronologia"]
        if elemento["evento"].get("persistente") is True
    ]
    assert len(persistenti_canonici) == len(persistenti_esportati) == 29
    confronti_viste_persistenti = 0
    for atteso, _effettivo in zip(
        persistenti_canonici, persistenti_esportati, strict=True
    ):
        sequenza = atteso["evento"]["sequenza"]
        elemento_modello = next(
            elemento
            for elemento in esportato_modello.cronologia
            if elemento.evento.sequenza == sequenza
        )
        elemento_canonico = next(
            elemento
            for elemento in canonico_modello.cronologia
            if elemento.evento.sequenza == sequenza
        )
        viste_effettive = next(
            viste
            for candidato, viste in viste_esportate_per_elemento
            if candidato is elemento_modello
        ).model_dump(mode="json")
        viste_attese = next(
            viste
            for candidato, viste in viste_canoniche_per_elemento
            if candidato is elemento_canonico
        ).model_dump(mode="json")
        for nome_vista in (
            "classifica_squadre",
            "stato_problemi",
            "contatori_problemi",
            "punteggi_problemi",
        ):
            assert viste_attese[nome_vista] == viste_effettive[nome_vista]
            confronti_viste_persistenti += 1
    assert confronti_viste_persistenti == 116
    virtuali_json = [
        elemento.evento
        for elemento in documento_json.cronologia
        if isinstance(
            elemento.evento, mersenne_backend.io.json.EventoAvanzamentoTempo
        )
    ]
    assert [
        (evento.periodo_incremento, evento.tempo_gara)
        for evento in virtuali_json
    ] == [
        (periodo, dt.timedelta(seconds=periodo * 30)) for periodo in range(1, 8)
    ]
    assert len(documento_json.cronologia) == 36
    assert (
        sum(
            elemento.evento.persistente
            for elemento in documento_json.cronologia
        )
        == 29
    )
    assert (
        sum(
            not elemento.evento.persistente
            for elemento in documento_json.cronologia
        )
        == 7
    )
    virtuale_canonica = next(
        elemento
        for elemento in canonico_json["cronologia"]
        if elemento["evento"].get("persistente") is False
    )
    virtuale_canonica_modello = next(
        elemento
        for elemento in canonico_modello.cronologia
        if not elemento.evento.persistente
        and elemento.evento.periodo_incremento
        == virtuale_canonica["evento"]["periodo_incremento"]
    )
    viste_virtuale_canonica = next(
        viste
        for candidato, viste in viste_canoniche_per_elemento
        if candidato is virtuale_canonica_modello
    ).model_dump(mode="json")
    virtuali_esportati = [
        elemento
        for elemento in esportato_json["cronologia"]
        if elemento["evento"].get("persistente") is False
    ]
    virtuale_periodo_4 = next(
        elemento
        for elemento in virtuali_esportati
        if elemento["evento"]["periodo_incremento"] == 4
    )
    virtuale_periodo_4_modello = next(
        elemento
        for elemento in esportato_modello.cronologia
        if not elemento.evento.persistente
        and elemento.evento.periodo_incremento == 4
    )
    viste_virtuale_periodo_4 = next(
        viste
        for candidato, viste in viste_esportate_per_elemento
        if candidato is virtuale_periodo_4_modello
    ).model_dump(mode="json")
    assert (
        virtuale_periodo_4["evento"]["punto"]
        == virtuale_canonica["evento"]["punto"]
    )
    assert virtuale_periodo_4["evento"]["periodo_incremento"] == 4
    assert (
        viste_virtuale_periodo_4["classifica_squadre"]
        == viste_virtuale_canonica["classifica_squadre"]
    )
    assert (
        viste_virtuale_periodo_4["stato_problemi"]
        == viste_virtuale_canonica["stato_problemi"]
    )
    assert (
        viste_virtuale_periodo_4["contatori_problemi"]
        == viste_virtuale_canonica["contatori_problemi"]
    )
    assert (
        viste_virtuale_periodo_4["punteggi_problemi"]
        == viste_virtuale_canonica["punteggi_problemi"]
    )
    confronti_viste_virtuali = 4
    gara_importata = typing.cast(
        "mersenne_backend.persistenza.gara.Gara", importata
    )
    riferimenti_squadre = {
        f"squadra:origine:{squadra.num}": squadra.id
        for squadra in await (
            mersenne_backend.persistenza.squadra.Squadra
        ).filter(gara_id=gara_importata.id)
    }
    riferimenti_problemi = {
        f"problema:origine:{problema.num}": problema.id
        for problema in await (
            mersenne_backend.persistenza.problema.Problema
        ).filter(gara_id=gara_importata.id)
    }

    def vista_endpoint(vista: dict[str, typing.Any]) -> dict[str, typing.Any]:
        risultato = json.loads(json.dumps(vista))
        for voce in risultato["classifica_squadre"]:
            voce["squadra_id"] = riferimenti_squadre[voce.pop("squadra")]
            premio = voce.pop("premio_problema")
            voce["premio_problema_id"] = (
                None if premio is None else riferimenti_problemi[premio]
            )
        for voce in risultato["stato_problemi"]:
            voce["problema_id"] = riferimenti_problemi[voce.pop("problema")]
            voce["squadra_id"] = riferimenti_squadre[voce.pop("squadra")]
        for voce in risultato["contatori_problemi"]:
            voce["problema_id"] = riferimenti_problemi[voce.pop("problema")]
            voce["per_squadra"] = {
                str(riferimenti_squadre[chiave]): dati
                for chiave, dati in voce["per_squadra"].items()
            }
        for voce in risultato["punteggi_problemi"]:
            voce["problema_id"] = riferimenti_problemi[voce.pop("problema")]
        return risultato

    for virtuale in virtuali_esportati:
        if virtuale["evento"]["periodo_incremento"] == 4:
            continue
        elemento_virtuale_modello = next(
            elemento
            for elemento in esportato_modello.cronologia
            if not elemento.evento.persistente
            and elemento.evento.periodo_incremento
            == virtuale["evento"]["periodo_incremento"]
        )
        viste_virtuale = next(
            viste
            for candidato, viste in viste_esportate_per_elemento
            if candidato is elemento_virtuale_modello
        ).model_dump(mode="json")
        for nome_vista, percorso_vista in (
            ("classifica_squadre", "classifica-squadre"),
            ("stato_problemi", "stato-problemi"),
            ("contatori_problemi", "contatori-problemi"),
            ("punteggi_problemi", "punteggi-problemi"),
        ):
            risposta = await client.post(
                f"/api/gare/{gara_importata.id}/{percorso_vista}/incrementale",
                json={"punto_finale": virtuale["evento"]["punto"]},
            )
            assert risposta.status_code == 200
            atteso = vista_endpoint(viste_virtuale)[nome_vista]
            assert risposta.json()["dati"] == atteso
            confronti_viste_virtuali += 1
    assert confronti_viste_virtuali == 28


@pytest.mark.anyio
async def test_gara_importata_in_corso_prosegue_via_api(
    client_amministratore_import_journal: httpx.AsyncClient,
) -> None:
    """Una gara importata in corso resta utilizzabile dalle API."""
    client = client_amministratore_import_journal
    gara = (
        await client.post("/api/gare", json={"nome": "Sorgente in corso"})
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema iniziale", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra iniziale"},
        )
    ).json()
    assert (
        await client.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegna = await client.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201
    testo = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
    )(gara["id"])
    importata = await (
        mersenne_backend.io.importazione_journal.importa_journal_esteso_completo
    )(testo, 1, "Sorgente in corso")
    gara_importata = typing.cast(
        "mersenne_backend.persistenza.gara.Gara", importata
    )
    squadra_importata = await (
        mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=gara_importata.id
        ).first()
    )
    problema_importato = await (
        mersenne_backend.persistenza.problema.Problema.filter(
            gara_id=gara_importata.id
        ).first()
    )
    assert squadra_importata is not None
    assert problema_importato is not None
    ultima_prima = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_importata.id
        )
    ).ultima
    nuova_consegna = await client.post(
        f"/api/gare/{gara_importata.id}/squadre/{squadra_importata.id}/consegne",
        json={"problema_id": problema_importato.id, "risposta_consegnata": 41},
    )
    assert nuova_consegna.status_code == 201
    revisione = await client.post(
        f"/api/gare/{gara_importata.id}/consegne/{nuova_consegna.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )
    assert revisione.status_code == 201
    nuovo_problema = await client.post(
        f"/api/gare/{gara_importata.id}/problemi",
        json={"nome": "Problema successivo", "risposta_corretta": 7},
    )
    nuova_squadra = await client.post(
        f"/api/gare/{gara_importata.id}/squadre",
        json={"num": 2, "nome": "Squadra successiva"},
    )
    assert nuovo_problema.status_code == 201
    assert nuova_squadra.status_code == 201
    ultima_dopo = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_importata.id
        )
    ).ultima
    assert ultima_dopo > ultima_prima
    riesportato = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
    )(gara_importata.id)
    assert "Squadra successiva" in riesportato
    assert "Problema successivo" in riesportato
    reimportata = await (
        mersenne_backend.io.importazione_journal.importa_journal_esteso_completo
    )(riesportato, 1, "Sorgente in corso ripetuta")
    reimportata_gara = typing.cast(
        "mersenne_backend.persistenza.gara.Gara", reimportata
    )
    assert {
        squadra.nome
        for squadra in await (
            mersenne_backend.persistenza.squadra.Squadra
        ).filter(gara_id=reimportata_gara.id)
    } >= {"Squadra iniziale", "Squadra successiva"}
    assert {
        problema.nome
        for problema in await (
            mersenne_backend.persistenza.problema.Problema
        ).filter(gara_id=reimportata_gara.id)
    } >= {"Problema iniziale", "Problema successivo"}


@pytest.mark.anyio
async def test_gara_importata_con_sospensione_prosegue_via_api(
    client_amministratore_import_journal: httpx.AsyncClient,
) -> None:
    """Una sospensione chiusa non impedisce la prosecuzione importata."""
    testo = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "completo CHIAVE:1 Y=4@00:00:20.000\n"
        "--- 002 1:0 1:20 NULL.NULL;NULL 600-600 0 60 1 0 10 2 [] NULL\n"
        "--- 011 0\n"
        "--- 012 0\n"
        "--- 004 1 20 42 CREAZIONE:0@NULL Problema 1\n"
        "--- 005 1 1 0 CREAZIONE:0@NULL Squadra 1 (--)\n"
        "00:00:00.000 200 inizio gara PROT:1\n"
        "00:00:20.000 201 sospensione gara PROT:2\n"
        "00:00:20.000 121 fine inserimenti jolly PROT:3\n"
        "00:00:20.000 202 ripresa gara PROT:4\n"
        "--- 999 fine simulatore"
    )
    importata = await (
        mersenne_backend.io.importazione_journal.importa_journal_esteso_completo
    )(testo, 1, "Gara sospesa importata")
    gara_importata = typing.cast(
        "mersenne_backend.persistenza.gara.Gara", importata
    )
    squadra = await mersenne_backend.persistenza.squadra.Squadra.get(
        gara_id=gara_importata.id
    )
    problema = await mersenne_backend.persistenza.problema.Problema.get(
        gara_id=gara_importata.id
    )
    risposta = await client_amministratore_import_journal.post(
        f"/api/gare/{gara_importata.id}/squadre/{squadra.id}/consegne",
        json={"problema_id": problema.id, "risposta_consegnata": 42},
    )
    assert risposta.status_code == 201
    riesportato = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
    )(gara_importata.id)
    assert "00:00:20.000 202 ripresa gara" in riesportato


@pytest.mark.anyio
async def test_importa_journal_scambio_problemi_consegna_e_cancellazione(
    client_amministratore_import_journal: httpx.AsyncClient,
) -> None:
    """Il backend conserva correttezza e identità dopo lo scambio numerico."""
    del client_amministratore_import_journal
    testo = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "completo CHIAVE:1 Y=8@00:00:40.000\n"
        "--- 002 1:0 2:20 NULL.NULL;NULL 600-600 0 60 1 0 10 2 [] NULL\n"
        "--- 011 0\n"
        "--- 012 0\n"
        "--- 004 1 20 1234 CREAZIONE:0@NULL Problema 1\n"
        "--- 004 2 20 2345 CREAZIONE:0@NULL Problema 2\n"
        "--- 005 1 1 0 CREAZIONE:0@NULL Squadra 1 (--)\n"
        "00:00:00.000 200 inizio gara PROT:1\n"
        "00:00:10.000 033 2 | DEF:1 1 2 20 1234 Problema 1 "
        "| DEF:2 2 1 20 2345 Problema 2 | PROT:2\n"
        "00:00:20.000 110 1 1 1234 PROT:3\n"
        "00:00:21.000 110 1 2 2345 PROT:4\n"
        "00:00:25.000 032 PROT:2 1 2 20 4321 Problema 1 PROT:5\n"
        "00:00:30.000 111 PROT:3 00:00:30.000 1 1 4321 PROT:6\n"
        "00:00:35.000 032 PROT:5 1 2 20 2345 Problema 1 PROT:7\n"
        "00:00:40.000 112 PROT:6 PROT:8\n"
        "--- 999 fine simulatore"
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        testo, riferimento_temporale=dt.datetime(2040, 1, 1, tzinfo=dt.UTC)
    )
    assert isinstance(analisi, mersenne_backend.io.json.DocumentoJsonSorgente)
    consegne = [
        elemento.evento
        for elemento in analisi.documento.cronologia
        if isinstance(elemento.evento, mersenne_backend.io.json.EventoConsegna)
    ]
    revisioni = [
        elemento.evento
        for elemento in analisi.documento.cronologia
        if isinstance(
            elemento.evento, mersenne_backend.io.json.EventoRevisioneConsegna
        )
    ]
    assert [consegna.corretta for consegna in consegne[:2]] == [True, True]
    assert revisioni[0].snapshot.corretta is True
    assert revisioni[-1].snapshot.corretta is False
    importata = await (
        mersenne_backend.io.importazione_journal.importa_journal_esteso_completo
    )(testo, 1, "Scambio problemi integrato")
    documento = await (
        mersenne_backend.io.esportazione_json.esporta_json_completo
    )(
        typing.cast("mersenne_backend.persistenza.gara.Gara", importata).id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=8, tempo=dt.timedelta(seconds=40)
        ),
    )
    tipi = [evento.evento.tipo for evento in documento.cronologia]
    assert tipi.count("revisione_consegna") == 1
    assert tipi.count("eliminazione_consegna") == 1


def test_parser_ripresa_non_confusa_dalla_chiusura_dei_jolly() -> None:
    """Una chiusura amministrativa non chiude una sospensione aperta."""
    testo = (
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "completo CHIAVE:1 Y=4@00:00:20.000\n"
        "--- 002 0:NULL 0:0 NULL.NULL;NULL 600-600 0 60 1 0 10 2 [] NULL\n"
        "--- 011 0\n"
        "--- 012 0\n"
        "00:00:00.000 200 inizio gara PROT:1\n"
        "00:00:20.000 201 sospensione gara PROT:2\n"
        "00:00:20.000 121 fine inserimenti jolly PROT:3\n"
        "00:00:20.000 202 ripresa gara PROT:4\n"
        "--- 999 fine simulatore"
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        testo, riferimento_temporale=dt.datetime(2040, 1, 1, tzinfo=dt.UTC)
    )
    assert isinstance(analisi, mersenne_backend.io.json.DocumentoJsonSorgente)
    eventi = [elemento.evento for elemento in analisi.documento.cronologia]
    sospensione = typing.cast("mersenne_backend.io.json.EventoStato", eventi[1])
    ripresa = typing.cast("mersenne_backend.io.json.EventoStato", eventi[3])
    assert sospensione.tempo_gara == dt.timedelta(seconds=20)
    assert ripresa.tempo_gara == dt.timedelta(seconds=20)
    assert ripresa.avvenuto_il == dt.datetime(2040, 1, 1, tzinfo=dt.UTC)
    assert ripresa.avvenuto_il - sospensione.avvenuto_il == dt.timedelta(
        microseconds=1
    )
    assert analisi.documento.esportato_il == dt.datetime(
        2040, 1, 1, tzinfo=dt.UTC
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "modifica",
    [
        pytest.param(
            lambda testo: testo.replace(
                "00:02:00.000 101 aggiorna punteggio esercizi",
                "00:01:59.000 101 aggiorna punteggio esercizi",
            ),
            id="virtuale-impossibile",
        ),
        pytest.param(
            lambda testo: testo.replace(
                "00:02:00.000 101 aggiorna punteggio esercizi",
                "00:02:00.000 101 aggiorna punteggio esercizi\n"
                "00:02:00.000 101 aggiorna punteggio esercizi",
            ),
            id="virtuale-duplicato",
        ),
        pytest.param(
            lambda testo: testo.replace(
                "00:02:00.000 101 aggiorna punteggio esercizi\n", ""
            ).replace(
                "00:02:10.000 110 1 2 2345 PROT:11\n",
                "00:02:10.000 110 1 2 2345 PROT:11\n"
                "00:02:00.000 101 aggiorna punteggio esercizi\n",
            ),
            id="virtuale-posizione-errata",
        ),
    ],
)
async def test_importa_journal_rifiuta_virtuali_incoerenti_con_rollback(
    client_amministratore_import_journal: httpx.AsyncClient,
    modifica: typing.Callable[[str], str],
) -> None:
    """I virtuali incoerenti annullano tutta la transazione d'importazione."""
    del client_amministratore_import_journal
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
    with pytest.raises(
        ValueError, match=r"virtuale|calendario|round-trip|ordinati"
    ):
        await (
            mersenne_backend.io.importazione_journal.importa_journal_esteso_completo
        )(modifica(_journal_canonico()), 1, "Journal virtuale incoerente")
    dopo = {modello: await modello.all().count() for modello in modelli}
    assert dopo == prima
    assert {
        modello: await modello.all().order_by("id").values()
        for modello in modelli
    } == prima_record


def _journal_legacy_minimo(nome_squadra: str = "Squadra") -> str:
    """Costruisce un journal legacy completo minimo."""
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


def _journal_legacy_con_jolly_duplicato(problema_secondo: int) -> str:
    """Costruisce un legacy storico con due jolly della stessa squadra."""
    return (
        _journal_legacy_minimo()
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


@pytest.mark.parametrize("problema_secondo", [1, 2])
def test_parser_legacy_rifiuta_jolly_duplicati(problema_secondo: int) -> None:
    """Il legacy non ammette due jolly per la stessa squadra."""
    with pytest.raises(ValueError, match="più di un jolly"):
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
            _journal_legacy_con_jolly_duplicato(problema_secondo)
        )


def test_parser_legacy_completo_conserva_dati_e_spazi_significativi() -> None:
    """Il parser legacy ricostruisce setup, eventi e nomi senza modificarli."""
    testo = _journal_legacy_minimo(" Squadra  1 ")
    analisi = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(testo, riferimento_temporale=dt.datetime(2040, 1, 1, tzinfo=dt.UTC))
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
    ("esito_legacy", "corretta", "risposta_sintetica"),
    [(0, False, 1), (1, True, 0)],
)
def test_parser_legacy_converte_la_codifica_storica_delle_consegne(
    esito_legacy: int, corretta: bool, risposta_sintetica: int
) -> None:
    """La codifica storica viene convertita nella risposta sintetica nativa."""
    testo = _journal_legacy_minimo().replace(
        "110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
        (
            f"110 1 1 {esito_legacy} PROT:5 squadra 1, Problema 1: "
            f"{'corretta' if corretta else 'errata'}"
        ),
    )
    consegna = typing.cast(
        "mersenne_backend.io.json.EventoConsegna",
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
            testo
        )
        .documento.documento.cronologia[2]
        .evento,
    )
    assert consegna.corretta is corretta
    assert consegna.risposta_consegnata == risposta_sintetica


def test_parser_legacy_conserva_precisione_e_ordine() -> None:
    """Conserva millisecondi e ordine di lettura nel journal legacy."""
    testo = _journal_legacy_minimo()
    testo = testo.replace("00:01:00.000 101", "00:01:00.000 101")
    testo = testo.replace("00:01:00.000 110", "00:01:10.000 110")
    analisi = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(testo, riferimento_temporale=dt.datetime(2026, 12, 7, 9, tzinfo=dt.UTC))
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
    duplicata = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(duplicato).documento.documento.cronologia
    prima_consegna = typing.cast(
        "mersenne_backend.io.json.EventoConsegna", duplicata[2].evento
    )
    seconda_consegna = typing.cast(
        "mersenne_backend.io.json.EventoConsegna", duplicata[3].evento
    )
    assert seconda_consegna.consegnata_il == prima_consegna.consegnata_il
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
        .analizza_journal_legacy_completo(con_chiusura_jolly)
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
            cronologia, prima_consegna.consegnata_il
        )
        == prima_consegna.tempo_gara
    )
    assert (
        mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
            cronologia, seconda_consegna.consegnata_il
        )
        == seconda_consegna.tempo_gara
    )

    senza_101 = testo.replace(
        "00:01:00.000 101 aggiorna punteggio esercizi\n", ""
    )
    analisi_senza_101 = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(senza_101)
    assert (
        analisi_senza_101.documento.documento.punto_finale.tempo
        == dt.timedelta(seconds=70)
    )


def test_parser_legacy_rifiuta_eventi_fuori_ordine_temporale() -> None:
    """Il parser legacy rifiuta una cronologia temporalmente decrescente."""
    testo = _journal_legacy_minimo().replace(
        "00:01:00.000 110", "00:00:59.999 110"
    )
    with pytest.raises(ValueError, match="inversione temporale"):
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
            testo
        )


@pytest.mark.parametrize(
    ("valore", "atteso"),
    (
        ("00:09:03.000", dt.timedelta(minutes=9, seconds=3)),
        ("00:09:03.127", dt.timedelta(minutes=9, seconds=3, milliseconds=127)),
        ("00:09:03.999", dt.timedelta(minutes=9, seconds=3, milliseconds=999)),
    ),
)
def test_parser_legacy_conserva_precisione_dei_timestamp(
    valore: str, atteso: dt.timedelta
) -> None:
    """I timestamp legacy sono rappresentati con precisione al millisecondo."""
    assert (
        mersenne_backend.io.importazione_journal._tempo_legacy(valore) == atteso
    )


def test_parser_legacy_conserva_simultanei_al_primo_tempo() -> None:
    """Il primo evento simultaneo conserva il tempo zero e l'ordine."""
    testo = (
        _journal_legacy_minimo()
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
        .analizza_journal_legacy_completo(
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
    assert jolly[1].creato_il == jolly[0].creato_il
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
def test_parser_legacy_disambigua_famiglie_differenti(
    prima: str, seconda: str, tipi: tuple[str, str]
) -> None:
    """L'ordine fra famiglie diverse usa la sequenza a tempo uguale."""
    testo = _journal_legacy_minimo().replace(
        "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
        f"{prima}\n{seconda}",
    )
    documento = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
            testo
        )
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


def test_parser_legacy_conserva_stati_simultanei_alle_consegne() -> None:
    """Una chiusura simultanea conserva ordine e tempo rappresentato."""
    testo = _journal_legacy_minimo().replace(
        "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
        "00:01:10.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta\n"
        "00:01:10.000 121 timeout jolly\n"
        "00:01:20.000 121 timeout jolly",
    )
    documento = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
            testo
        )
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
def test_parser_legacy_rifiuta_inversioni_amministrative(evento: str) -> None:
    """Gli stati a un secondo precedente non vengono spostati in avanti."""
    testo = (
        _journal_legacy_minimo()
        .replace("00:00:00.000 200", "00:00:00.000 200")
        .replace("00:01:00.000 101", "00:01:10.000 101")
        .replace("00:01:00.000 110", "00:01:10.000 110")
        .replace(
            "--- 999 fine simulatore", f"{evento}\n--- 999 fine simulatore"
        )
    )
    with pytest.raises(ValueError, match="inversione temporale"):
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
            testo
        )


@pytest.mark.anyio
async def test_importa_journal_legacy_riesporta_precisione_temporale(
    client_amministratore_import_journal: httpx.AsyncClient,
) -> None:
    """Il round-trip storico conserva i millisecondi e l'ordine nativo."""
    testo = _journal_legacy_minimo().replace(
        "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
        "00:01:10.127 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta\n"
        "00:01:10.127 110 1 1 0 PROT:6 squadra 1, Problema 1: errata",
    )
    analisi_originale = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(testo)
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
    importata = await (
        mersenne_backend.io.importazione_journal.importa_journal_legacy_completo
    )(testo, 1, "Journal storico disambiguato")
    gara_importata = typing.cast(
        "mersenne_backend.persistenza.gara.Gara", importata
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
    riesportato = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
    )(gara_importata.id)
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
    riesportata = (
        mersenne_backend.io.importazione_journal
    ).analizza_journal_legacy_completo(riesportato)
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
async def test_importa_legacy_conserva_tempi_eventi(
    client_amministratore_import_journal: httpx.AsyncClient,
) -> None:
    """Il round-trip ORM conserva i millisecondi di ogni famiglia legacy."""
    del client_amministratore_import_journal
    testo = _journal_legacy_minimo().replace(
        "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
        "00:01:00.127 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta\n"
        "00:01:00.234 120 1 1 PROT:6 squadra 1 sceglie Problema 1 come jolly\n"
        "00:01:00.345 130 1 5 PROT:7 squadra 1 bonus manuale\n"
        "00:01:00.456 121 fine inserimenti jolly\n"
        "00:01:00.567 210 fine gara",
    )
    importata = await (
        mersenne_backend.io.importazione_journal.importa_journal_legacy_completo
    )(testo, 1, "Journal storico con precisione completa")
    gara = typing.cast("mersenne_backend.persistenza.gara.Gara", importata)
    riesportato = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
    )(gara.id)
    assert "00:01:00.127 110" in riesportato
    assert "00:01:00.234 120" in riesportato
    assert "00:01:00.345 130" in riesportato
    assert "00:01:00.456 121 fine inserimenti jolly" in riesportato
    assert "00:01:00.567 210 fine gara" in riesportato
    analisi = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(riesportato)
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


@pytest.mark.anyio
@pytest.mark.regressione_storica
async def test_importa_json_gold_short_run_e_riesporta_legacy(
    client_amministratore_import_journal: httpx.AsyncClient,
) -> None:
    """La short run gold conserva i due tipi di evento nel round-trip."""
    del client_amministratore_import_journal
    documento = mersenne_backend.io.json.valida_documento_json(
        (
            pathlib.Path(__file__).parents[1]
            / "data"
            / "2024"
            / "february_9_short_run.arricchito.json"
        ).read_bytes()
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
    assert len(persistenti) == 10
    assert len(virtuali) == 8
    assert len(documento.cronologia) == 18
    sorgente = mersenne_backend.io.json.DocumentoJsonSorgente(documento)
    importata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            sorgente, 1
        )
    )
    gara_importata = importata
    punto_finale = mersenne_backend.io.importazione_json._punto_da_documento(
        documento.punto_finale
    )
    riesportato = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
    )(gara_importata.id, punto_finale)
    riesportata = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(riesportato).documento.documento
    firma_riesportata = _firma_legacy_r016(riesportato)
    assert len(firma_riesportata[3]) == 10
    assert len(firma_riesportata[4]) == 8
    assert (
        sum(
            elemento.evento.persistente
            for elemento in sorgente.documento.cronologia
        )
        == 10
    )
    assert (
        sum(
            isinstance(
                elemento.evento, mersenne_backend.io.json.EventoAvanzamentoTempo
            )
            for elemento in sorgente.documento.cronologia
        )
        == 8
    )
    assert len(riesportata.cronologia) == 18
    assert (
        sum(
            elemento.evento.tipo == "consegna"
            for elemento in riesportata.cronologia
        )
        == 4
    )
    assert (
        sum(
            elemento.evento.tipo == "jolly"
            for elemento in riesportata.cronologia
        )
        == 3
    )


def test_parser_legacy_accetta_jolly_senza_101() -> None:
    """Non richiede un avanzamento iniziale per jolly e bonus manuale."""
    testo = _journal_legacy_minimo().replace(
        "00:01:00.000 101 aggiorna punteggio esercizi\n"
        "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
        "00:00:20.000 120 1 1 PROT:5 squadra 1 sceglie Problema 1 come jolly",
    )
    analisi = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(testo)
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
            "Evento legacy",
        ),
    ],
)
def test_parser_legacy_completo_rifiuta_documenti_incoerenti(
    modifica: typing.Callable[[str], str], messaggio: str
) -> None:
    """Le incoerenze grammaticali e referenziali non vengono ignorate."""
    with pytest.raises(ValueError, match=messaggio):
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
            modifica(_journal_legacy_minimo())
        )


def test_parser_legacy_non_applica_offset_al_primo_101() -> None:
    """Il primo 101 non trasla gli altri timestamp del journal."""
    testo = (
        _journal_legacy_minimo()
        .replace("00:01:00.000 101", "00:02:00.000 101")
        .replace("00:01:00.000 110", "00:02:10.127 110")
    )
    analisi = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(testo)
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
    assert (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
            testo_senza_101
        ).documento.documento.punto_finale.tempo
        == dt.timedelta(seconds=130, milliseconds=127)
    )
    fuori_calendario = testo.replace(
        "00:02:00.000 101 aggiorna punteggio esercizi",
        "00:00:30.000 101 aggiorna punteggio esercizi",
    )
    with pytest.raises(ValueError, match=r"virtuale|calendario"):
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
            fuori_calendario
        )


def test_parser_legacy_completo_accetta_setup_senza_eventi() -> None:
    """Un journal con sole configurazioni e definizioni ha punto (0, NULL)."""
    testo = (
        "--- 001 inizializzazione simulatore\n"
        "--- 002 0 0:10 1.2;1 10-0\n"
        "--- 011 0\n"
        "--- 012 0\n"
        "--- 999 fine simulatore"
    )
    documento = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(testo).documento.documento
    assert documento.punto_finale.sequenza == 0
    assert documento.punto_finale.tempo is None


def test_parser_legacy_accetta_varianti_r25013() -> None:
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
    analisi = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(testo)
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
def test_parser_legacy_interpreta_liste_con_descrizioni(
    bonus: str,
    superbonus: str,
    atteso_bonus: tuple[int, ...],
    atteso_superbonus: tuple[int, ...],
) -> None:
    """Le liste legacy conservano valori con e senza descrizione."""
    testo = _journal_legacy_minimo()
    testo = testo.replace("--- 011 0", f"--- 011 {bonus}", 1)
    testo = testo.replace("--- 012 0", f"--- 012 {superbonus}", 1)
    documento = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
            testo
        )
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


def test_parser_legacy_ignora_101_oltre_la_crescita() -> None:
    """Gli aggiornamenti oltre la crescita non sono virtuali nativi."""
    testo = _journal_legacy_minimo().replace(
        "--- 999 fine simulatore",
        "00:11:40.000 101 aggiorna punteggio esercizi\n--- 999 fine simulatore",
    )
    documento = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(testo).documento.documento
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
async def test_importa_legacy_conserva_il_punto_storico_oltre_la_crescita(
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
    sorgente = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(testo).documento.documento
    analisi = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(testo)
    assert (
        mersenne_backend.io.importazione_journal._perdita_punto_finale_legacy_rappresentabile
    )(analisi, sorgente, sorgente, sorgente) is False
    punto_rigenerato = sorgente.punto_finale.model_copy(
        update={"tempo": dt.timedelta(seconds=60)}
    )
    rigenerata = sorgente.model_copy(update={"punto_finale": punto_rigenerato})
    analisi_senza_marcatore = (
        mersenne_backend.io.importazione_journal.AnalisiJournalLegacy(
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
        mersenne_backend.io.importazione_journal._perdita_punto_finale_legacy_rappresentabile(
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
    importata = await (
        mersenne_backend.io.importazione_journal.importa_journal_legacy_completo
    )(testo, 1)
    gara = typing.cast("mersenne_backend.persistenza.gara.Gara", importata)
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
    riesportato = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
    )(gara.id, punto)
    assert "00:01:00.000 101 aggiorna punteggio esercizi" in riesportato
    assert ("00:01:30.000 110 1 1 1" in riesportato) is consegna_dopo_crescita
    assert "00:02:00.000 101 aggiorna punteggio esercizi" not in riesportato


def test_punto_finale_legacy_richiede_ultima_coda() -> None:
    """Gli avanzamenti mancanti non consentono di troncare il calendario."""
    sorgente_testo = (
        _journal_legacy_minimo()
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
    analisi = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(sorgente_testo)
    sorgente = analisi.documento.documento
    documento_autorevole = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(
        sorgente_testo.replace(
            "00:01:00.000 101 aggiorna punteggio esercizi\n"
            "00:04:00.000 101 aggiorna punteggio esercizi\n",
            "00:01:00.000 101 aggiorna punteggio esercizi\n"
            "00:02:00.000 101 aggiorna punteggio esercizi\n"
            "00:03:00.000 101 aggiorna punteggio esercizi\n",
        )
    ).documento.documento
    for tempo, marcatori in rigenerazioni:
        testo = sorgente_testo.replace(
            "00:01:00.000 101 aggiorna punteggio esercizi\n"
            "00:04:00.000 101 aggiorna punteggio esercizi\n",
            marcatori,
        )
        rigenerata = (
            mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
        )(testo).documento.documento
        assert (
            mersenne_backend.io.importazione_journal._perdita_punto_finale_legacy_rappresentabile(
                analisi, sorgente, rigenerata, documento_autorevole
            )
            is (tempo == 180)
        )
    assert (
        mersenne_backend.io.importazione_journal._perdita_punto_finale_legacy_rappresentabile(
            analisi,
            sorgente,
            rigenerata,
            documento_autorevole.model_copy(update={"cronologia": []}),
        )
        is False
    )


@pytest.mark.anyio
async def test_importa_legacy_rifiuta_riesportazione_con_coda_troncata(
    client_amministratore_import_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il callback rifiuta una riesportazione che perde virtuali nativi."""
    del client_amministratore_import_journal
    testo = (
        _journal_legacy_minimo()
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
        "_esporta_journal_legacy_da_documento",
        esporta_incompleta,
    )
    prima = await mersenne_backend.persistenza.gara.Gara.all().count()
    with pytest.raises(ValueError, match="round-trip"):
        await (
            mersenne_backend.io.importazione_journal.importa_journal_legacy_completo
        )(testo, 1)
    assert await mersenne_backend.persistenza.gara.Gara.all().count() == prima


def test_parser_legacy_accetta_101_ridondanti_oltre_la_crescita() -> None:
    """I marker 101 oltre crescita restano annotazioni non persistenti."""
    testo = (
        _journal_legacy_minimo()
        .replace("--- 002 1 1:10 1.2;1 10-0", "--- 002 1 1:10 1.2;1 1-0")
        .replace(
            "--- 999 fine simulatore",
            "00:02:00.000 101 aggiorna punteggio esercizi\n"
            "00:02:00.000 101 aggiorna punteggio esercizi\n"
            "--- 999 fine simulatore",
        )
    )
    analisi = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(testo)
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
def test_parser_legacy_rifiuta_varianti_non_documentate(riga: str) -> None:
    """Le forme legacy non documentate non vengono accettate in silenzio."""
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._normalizza_riga_legacy(riga)
    assert (
        mersenne_backend.io.importazione_journal._normalizza_riga_legacy("")
        is None
    )
    assert (
        mersenne_backend.io.importazione_journal._normalizza_riga_legacy(
            "# commento"
        )
        is None
    )


@pytest.mark.anyio
async def test_importa_journal_legacy_completo_e_riesporta_semanticamente(
    client_amministratore_import_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un journal legacy prodotto dal backend viene importato e riesportato."""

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
                "nome": "Round-trip legacy completo",
                "durata_secondi": 900,
                "durata_crescita_secondi": 600,
                "intervallo_incremento_punti_problema_secondi": 60,
            },
        )
    ).json()
    problema = (
        await client.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema legacy", "risposta_corretta": 42},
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
            json={"num": 1, "nome": "Squadra legacy"},
        )
    ).json()
    squadra_ospite = (
        await client.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 2, "nome": "Squadra ospite legacy", "ospite": True},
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
            f"/api/gare/{gara['id']}/squadre/{squadra_ospite['id']}/bonus-manuali",
            json={"punti": -3},
        )
    ).status_code == 201
    imposta_tempo(125)
    testo = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
    )(gara["id"])
    assert "00:01:00.000 101 aggiorna punteggio esercizi" in testo
    assert "00:02:00.000 101 aggiorna punteggio esercizi" in testo
    analisi = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(testo, riferimento_temporale=dt.datetime(2040, 1, 1, tzinfo=dt.UTC))
    protocolli = [
        evento.protocollo
        for evento in analisi.eventi
        if evento.protocollo is not None
    ]
    assert protocolli == sorted(protocolli)
    assert len(protocolli) == len(set(protocolli))
    incrementale = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_incrementale
    )(
        gara["id"],
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=1, tempo=dt.timedelta(seconds=0)
        ),
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=analisi.documento.documento.punto_finale.sequenza,
            tempo=analisi.documento.documento.punto_finale.tempo,
        ),
    )
    righe_complete = testo.splitlines()
    indice_evento = next(
        indice
        for indice, riga in enumerate(righe_complete)
        if not riga.startswith("--- ")
    )
    righe_incrementali = incrementale.splitlines()
    composto_incrementali = "\n".join(
        [
            *righe_complete[:indice_evento],
            righe_complete[indice_evento],
            *righe_incrementali[1:-1],
            righe_complete[-1],
        ]
    )
    analisi_composta = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(composto_incrementali)
    assert mersenne_backend.io.importazione_journal._firma_persistente_legacy(
        analisi_composta.documento.documento
    ) == mersenne_backend.io.importazione_journal._firma_persistente_legacy(
        analisi.documento.documento
    )
    importata = await (
        mersenne_backend.io.importazione_journal.importa_journal_legacy_completo
    )(testo, 1, "Round-trip legacy completo")
    senza_virtuale = testo.replace(
        "00:01:00.000 101 aggiorna punteggio esercizi\n", ""
    )
    assert senza_virtuale != testo
    assert "00:01:00.000 101 aggiorna punteggio esercizi" not in senza_virtuale
    assert "00:02:00.000 101 aggiorna punteggio esercizi" in senza_virtuale
    importata_senza_virtuale = await (
        mersenne_backend.io.importazione_journal.importa_journal_legacy_completo
    )(senza_virtuale, 1, "Round-trip legacy senza virtuale")
    gara_senza_virtuale = typing.cast(
        "mersenne_backend.persistenza.gara.Gara", importata_senza_virtuale
    )
    riesportato_senza_virtuale = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
    )(gara_senza_virtuale.id)
    assert "00:01:00.000 101 aggiorna punteggio esercizi" in (
        riesportato_senza_virtuale
    )
    analisi_senza_virtuale = (
        mersenne_backend.io.importazione_journal
    ).analizza_journal_legacy_completo(riesportato_senza_virtuale)
    assert mersenne_backend.io.importazione_journal._firma_persistente_legacy(
        analisi.documento.documento
    ) == mersenne_backend.io.importazione_journal._firma_persistente_legacy(
        analisi_senza_virtuale.documento.documento
    )
    riesportato = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
    )(typing.cast("mersenne_backend.persistenza.gara.Gara", importata).id)
    riesportata = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(
        riesportato,
        riferimento_temporale=analisi.documento.documento.esportato_il,
    )
    assert mersenne_backend.io.importazione_journal._firma_documento_legacy(
        analisi.documento.documento
    ) == mersenne_backend.io.importazione_journal._firma_documento_legacy(
        riesportata.documento.documento
    )
    gara_importata = typing.cast(
        "mersenne_backend.persistenza.gara.Gara", importata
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
        f"/api/gare/{gara_importata.id}/squadre/{squadra_importata.id}/consegne",
        json={"problema_id": problema_importato.id, "risposta_consegnata": 0},
    )
    assert nuova_consegna.status_code == 201, nuova_consegna.text
    revisione = await client.post(
        f"/api/gare/{gara_importata.id}/consegne/{nuova_consegna.json()['id']}/revisioni",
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
    riesportato_proseguito = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
    )(gara_importata.id)
    assert "00:02:15.000 110" in riesportato_proseguito


@pytest.mark.anyio
async def test_importa_journal_legacy_gestisce_sospensione_aperta_e_termine(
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

    gara_aperta = await crea_e_sospendi("Legacy sospesa")
    journal_aperto = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
    )(gara_aperta)
    analisi_aperta = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(journal_aperto)
    assert analisi_aperta.documento.documento.cronologia[-1].evento.tipo == (
        "sospensione"
    )
    importata_aperta = await (
        mersenne_backend.io.importazione_journal.importa_journal_legacy_completo
    )(journal_aperto, 1, "Legacy sospesa importata")
    assert importata_aperta is not None

    gara_terminata = await crea_e_sospendi("Legacy terminata in sospensione")
    assert (
        await client.post(f"/api/gare/{gara_terminata}/termina")
    ).status_code == 204
    journal_terminato = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
    )(gara_terminata)
    analisi_terminata = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(journal_terminato)
    assert analisi_terminata.documento.documento.cronologia[-1].evento.tipo == (
        "termine"
    )
    assert (
        await (
            mersenne_backend.io.importazione_journal.importa_journal_legacy_completo
        )(journal_terminato, 1, "Legacy terminata importata")
        is not None
    )


def test_parser_legacy_esercita_grammatica_e_validazioni_locali() -> None:
    """Le forme non rappresentabili vengono rifiutate senza essere scartate."""
    con_configurazione = "--- 002 1 1:10 1.2;1 10-0"
    for riga in (
        "--- 002 non valida",
        "--- 002 1 1:10 1.2;2 10-0",
        "--- 002 1 1:10 1.2;1 1-2",
    ):
        with pytest.raises(ValueError):
            mersenne_backend.io.importazione_journal._configurazione_legacy(
                riga
            )
    for riga, codice in (
        ("--- 011", "011"),
        ("--- 011 X", "011"),
        ("--- 011 2 1", "011"),
    ):
        with pytest.raises(ValueError):
            mersenne_backend.io.importazione_journal._lista_legacy(riga, codice)
    for riga in (
        "--- 004 1 1 0000 ",
        "--- 004 1 1 1234 Problema",
        "--- 005 1 0 Squadra",
        "--- 005 1 0  (--)",
    ):
        with pytest.raises(ValueError):
            mersenne_backend.io.importazione_journal._definizione_legacy(
                riga, 1
            )
    assert (
        mersenne_backend.io.importazione_journal._protocollo_legacy("ALT:1")
        is None
    )
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._protocollo_legacy("PROT:0")
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._evento_legacy(
            "NULL 200 inizio gara"
        )
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._evento_legacy(
            "00:00:00.000 200 avvio"
        )
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._evento_legacy(
            "00:00:00.000 101 avvio"
        )
    with pytest.raises(ValueError, match="Aggiornamento timer secondario"):
        mersenne_backend.io.importazione_journal._evento_legacy(
            "00:00:00.000 901 timer"
        )
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._evento_legacy(
            "00:00:00.000 110 squadra"
        )
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._evento_legacy(
            "00:00:00.000 110 1 1 2 PROT:1 squadra 1, Problema 1: errata"
        )
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._evento_legacy(
            "00:00:00.000 110 1 1 0 PROT:1 errato"
        )
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._tempo_legacy("00:00:00")
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._tempo_legacy("543")
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal._tempo_legacy("NULL")
    eventi_storici = [
        mersenne_backend.io.importazione_journal._evento_legacy(
            "00:01:00.000 101 aggiorna punteggio esercizi"
        ),
        mersenne_backend.io.importazione_journal._evento_legacy(
            "00:01:10.000 110 1 1 1 PROT:1"
        ),
        mersenne_backend.io.importazione_journal._evento_legacy(
            "00:01:05.000 121 fine inserimenti jolly"
        ),
    ]
    with pytest.raises(ValueError, match="inversione temporale"):
        mersenne_backend.io.importazione_journal._normalizza_tempi_legacy(
            eventi_storici
        )
    assert con_configurazione.startswith("--- 002")


def test_legacy_rifiuta_virtuali_duplicati_fuori_calendario_o_posizione() -> (
    None
):
    """I virtuali presenti devono appartenere al calendario e all'ordine."""
    base = _journal_legacy_minimo()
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
            (
                mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
                    testo
                )
            )
    documento_fuori_crescita = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(fuori_crescita).documento.documento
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
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
            duplicato_protocollo
        )


def test_parser_legacy_esercita_validazioni_del_documento() -> None:
    """Il completo verifica setup, cardinalità, ordine e stato temporale."""
    base = _journal_legacy_minimo()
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
            mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
                testo
            )
    aperta = base.replace(
        "00:01:00.000 101 aggiorna punteggio esercizi\n"
        "00:01:00.000 110 1 1 1 PROT:5 squadra 1, Problema 1: corretta",
        "00:00:10.000 201 sospensione gara",
    )
    analisi_aperta = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(aperta)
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
    analisi = (
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
    )(sospesa)
    assert len(analisi.documento.documento.cronologia) == 5
    assert mersenne_backend.io.importazione_journal._firma_documento_legacy(
        analisi.documento.documento
    )
    assert mersenne_backend.io.importazione_journal._firma_documento_legacy(
        mersenne_backend.io.importazione_journal.analizza_journal_legacy(
            base
        ).documento.documento
    )
    virtuale_zero = base.replace(
        "00:00:00.000 200 inizio gara\n",
        "00:00:00.000 101 aggiorna punteggio esercizi\n",
    )
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(
            virtuale_zero
        )


@pytest.mark.anyio
async def test_importa_journal_legacy_rollbacka_se_il_round_trip_diverge(
    client_amministratore_import_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Una divergenza della verifica legacy annulla la transazione."""
    del client_amministratore_import_journal
    testo = _journal_legacy_minimo()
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
        "_esporta_journal_legacy_da_documento",
        esporta_divergente,
    )
    with pytest.raises(ValueError, match="round-trip"):
        await mersenne_backend.io.importazione_journal.importa_journal_legacy(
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
async def test_importa_journal_legacy_rifiuta_virtuale_sorgente_scomparso(
    client_amministratore_import_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La verifica transazionale rifiuta la perdita di un virtuale presente."""
    del client_amministratore_import_journal
    testo = _journal_legacy_minimo()

    async def esporta_senza_virtuale(
        gara_id: int, documento: dict[str, object]
    ) -> str:
        del gara_id, documento
        return testo.replace(
            "00:01:00.000 101 aggiorna punteggio esercizi\n", ""
        )

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_esporta_journal_legacy_da_documento",
        esporta_senza_virtuale,
    )
    with pytest.raises(ValueError, match="perde o sposta un virtuale"):
        await mersenne_backend.io.importazione_journal.importa_journal_legacy(
            testo, 1, "Journal virtuale perso"
        )


@pytest.mark.anyio
async def test_importa_journal_legacy_rifiuta_calendario_virtuale_incompleto(
    client_amministratore_import_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il callback rifiuta la perdita di un virtuale omesso dal sorgente."""
    del client_amministratore_import_journal
    testo = _journal_legacy_minimo().replace(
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
        "_esporta_journal_legacy_da_documento",
        esporta_incompleto,
    )
    with pytest.raises(ValueError, match="calendario virtuale completo"):
        await mersenne_backend.io.importazione_journal.importa_journal_legacy(
            testo, 1, "Journal calendario virtuale incompleto"
        )
    assert {
        modello: await modello.all().count() for modello in modelli
    } == prima
    assert {
        modello: await modello.all().order_by("id").values()
        for modello in modelli
    } == prima_record
