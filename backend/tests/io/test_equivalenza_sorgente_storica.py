# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica separatamente le importazioni persistenti dei dati sorgente."""

import copy
import datetime as dt
import pathlib
import typing

import pytest

import mersenne_backend.io.esportazione_json
import mersenne_backend.io.importazione_journal
import mersenne_backend.io.importazione_json
import mersenne_backend.io.json
import mersenne_backend.persistenza.gara

_PERCORSO_DATI = pathlib.Path(__file__).parents[1] / "data"
_GARE = (
    ("2023/disfida", "disfida"),
    ("2024/DMFsfida", "DMFsfida"),
    ("2024/disfida", "disfida"),
    ("2024/february_9_short_run", "february_9_short_run"),
    ("2025/DreaMsfida", "DreaMsfida"),
    ("2025/disfida", "disfida"),
    ("2025/disfida_femminile", "disfida_femminile"),
    ("2025/smartematica", "smartematica"),
    ("2026/DreaMsfida", "DreaMsfida"),
    ("2026/disfida", "disfida"),
    ("2026/smartematica", "smartematica"),
)
_TIPI_REVISIONE = (
    mersenne_backend.io.json.EventoRevisioneConsegna,
    mersenne_backend.io.json.EventoRevisioneJolly,
    mersenne_backend.io.json.EventoRevisioneBonusManuale,
    mersenne_backend.io.json.EventoRevisioneGara,
    mersenne_backend.io.json.EventoRevisioneProblema,
    mersenne_backend.io.json.EventoRevisioneSquadra,
    mersenne_backend.io.json.EventoRevisioneMultiariaProblemi,
    mersenne_backend.io.json.EventoRevisioneMultiariaSquadre,
)


def _carica_json_gold(
    gara_relativa: str, nome_gara_atteso: str
) -> mersenne_backend.io.json.DocumentoJsonSorgente:
    percorso = _PERCORSO_DATI / f"{gara_relativa}.arricchito.json"
    documento = mersenne_backend.io.json.valida_documento_json(
        percorso.read_bytes()
    )
    assert isinstance(documento, mersenne_backend.io.json.DocumentoJsonNativo)
    assert documento.formato == "mersenne"
    assert documento.versione_formato == 1
    assert documento.modalita == "completo"
    assert documento.gara.nome == nome_gara_atteso
    assert documento.gara.riferimento == "gara:origine"
    assert documento.cronologia
    assert documento.cronologia[0].viste is not None
    assert all(
        elemento.variazioni_viste is not None
        for elemento in documento.cronologia[1:]
    )
    sorgente = mersenne_backend.io.json.DocumentoJsonSorgente(documento)
    proiezione_attesa = typing.cast(
        "dict[str, object]", documento.model_dump(mode="json")
    )
    cronologia_attesa = typing.cast(
        "list[dict[str, object]]", proiezione_attesa["cronologia"]
    )
    assert "viste" in cronologia_attesa[0]
    cronologia_attesa[0].pop("viste")
    for elemento in cronologia_attesa[1:]:
        assert "variazioni_viste" in elemento
        elemento.pop("variazioni_viste")
    dati_sorgente = typing.cast(
        "dict[str, object]", sorgente.documento.model_dump(mode="json")
    )
    assert dati_sorgente == proiezione_attesa
    return sorgente


def _dati_sorgente(
    documento: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
) -> dict[str, object]:
    return typing.cast("dict[str, object]", documento.model_dump(mode="python"))


def _normalizza_percorso_journal(
    documento: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
) -> dict[str, object]:
    """Toglie solo i dati che il journal non codifica."""
    dati = copy.deepcopy(_dati_sorgente(documento))
    dati.pop("esportato_il")
    gara = typing.cast("dict[str, object]", dati["gara"])
    # Il nome è passato separatamente all'importatore: non proviene dal journal.
    gara.pop("nome")
    cronologia = typing.cast("list[dict[str, object]]", dati["cronologia"])
    for elemento, cronologia_dati in zip(
        documento.cronologia, cronologia, strict=True
    ):
        evento = elemento.evento
        evento_dati = typing.cast(
            "dict[str, object]", cronologia_dati["evento"]
        )
        if isinstance(evento, mersenne_backend.io.json.EventoStato):
            evento_dati.pop("avvenuto_il")
            evento_dati.pop("creato_il")
        elif isinstance(evento, mersenne_backend.io.json.EventoConsegna):
            evento_dati.pop("consegnata_il")
        elif isinstance(
            evento,
            (
                mersenne_backend.io.json.EventoJolly,
                mersenne_backend.io.json.EventoBonusManuale,
            ),
        ):
            evento_dati.pop("creato_il")
        elif isinstance(evento, _TIPI_REVISIONE):
            evento_dati.pop("creata_il")
            snapshot = typing.cast(
                "dict[str, object]", evento_dati.get("snapshot", {})
            )
            if isinstance(
                evento, mersenne_backend.io.json.EventoRevisioneConsegna
            ):
                snapshot.pop("consegnata_il")
            elif isinstance(
                evento,
                (
                    mersenne_backend.io.json.EventoRevisioneJolly,
                    mersenne_backend.io.json.EventoRevisioneBonusManuale,
                ),
            ):
                snapshot.pop("creato_il")
    return dati


def _normalizza_percorso_json(
    documento: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
) -> dict[str, object]:
    """Esclude solo l'istante variabile di generazione dell'export."""
    dati = copy.deepcopy(_dati_sorgente(documento))
    dati.pop("esportato_il")
    return dati


def _firma_virtuali(
    documento: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
) -> list[tuple[object, ...]]:
    """Descrive ordine, punti e periodi degli avanzamenti non persistenti."""
    risultato = []
    for indice, elemento in enumerate(documento.cronologia):
        evento = elemento.evento
        if not isinstance(
            evento, mersenne_backend.io.json.EventoAvanzamentoTempo
        ):
            continue
        risultato.append(
            (
                indice,
                evento.sequenza,
                evento.punto.sequenza,
                evento.punto.tempo,
                evento.punto_richiesto.sequenza,
                evento.punto_richiesto.tempo,
                evento.tempo_gara,
                evento.periodo_incremento,
            )
        )
    return risultato


def _normalizza_copia_modificata(
    documento: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    normalizzatore: typing.Callable[
        [mersenne_backend.io.json.DocumentoJsonSorgenteModello],
        dict[str, object],
    ],
    modifica: typing.Callable[
        [mersenne_backend.io.json.DocumentoJsonSorgenteModello], None
    ],
) -> dict[str, object]:
    """Normalizza una copia indipendente dopo una modifica tipizzata."""
    modificato = documento.model_copy(deep=True)
    modifica(modificato)
    return normalizzatore(modificato)


def _verifica_sensibilita(
    documento: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    normalizzatore: typing.Callable[
        [mersenne_backend.io.json.DocumentoJsonSorgenteModello],
        dict[str, object],
    ],
    rilevata: bool,
    modifiche: tuple[
        typing.Callable[
            [mersenne_backend.io.json.DocumentoJsonSorgenteModello], None
        ],
        ...,
    ],
) -> None:
    """Verifica modifiche indipendenti prima della normalizzazione."""
    atteso = normalizzatore(documento)
    for modifica in modifiche:
        ottenuto = _normalizza_copia_modificata(
            documento, normalizzatore, modifica
        )
        assert (ottenuto != atteso) is rilevata


@pytest.mark.anyio
@pytest.mark.regressione_storica
@pytest.mark.parametrize(
    "gara_relativa,nome_gara_atteso", _GARE, ids=[gara for gara, _ in _GARE]
)
async def test_journal_importato_persistente_equivale_al_json_sorgente(
    database: None,
    amministratore_preparato: None,
    gara_relativa: str,
    nome_gara_atteso: str,
) -> None:
    """Confronta journal importato e JSON gold dopo l'export persistente."""
    del database, amministratore_preparato
    sorgente_gold = _carica_json_gold(gara_relativa, nome_gara_atteso)
    percorso_journal = _PERCORSO_DATI / f"{gara_relativa}.extended_journal"
    testo_journal = percorso_journal.read_text(encoding="utf-8")
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        testo_journal, nome_gara_atteso
    )
    assert isinstance(analisi, mersenne_backend.io.json.DocumentoJsonSorgente)
    documento_journal = analisi.documento
    assert (
        documento_journal.punto_finale == sorgente_gold.documento.punto_finale
    )
    tempi_virtuali_gold = tuple(
        elemento.evento.tempo_gara
        for elemento in sorgente_gold.documento.cronologia
        if isinstance(
            elemento.evento, mersenne_backend.io.json.EventoAvanzamentoTempo
        )
    )
    righe_virtuali = typing.cast(
        "tuple[mersenne_backend.io.importazione_journal.RigaJournal, ...]",
        analisi.virtuali_journal,
    )
    assert tuple(riga.tempo for riga in righe_virtuali) == tempi_virtuali_gold

    gara_importata = await (
        mersenne_backend.io.importazione_journal.importa_journal_esteso_completo
    )(testo_journal, 1, nome_gara_atteso)
    gara_persistita = typing.cast(
        "mersenne_backend.persistenza.gara.Gara", gara_importata
    )
    sorgente_esportata = await (
        mersenne_backend.io.esportazione_json._esporta_json_sorgente_completo
    )(
        gara_persistita.id,
        mersenne_backend.io.importazione_json._punto_da_documento(
            documento_journal.punto_finale
        ),
    )
    assert isinstance(
        sorgente_esportata,
        mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    )

    # Nome e origine della gara sono forniti/canonicalizzati fuori dal journal.
    assert sorgente_esportata.gara.nome == nome_gara_atteso
    assert sorgente_esportata.gara.riferimento == "gara:origine"
    assert _normalizza_percorso_journal(
        sorgente_gold.documento
    ) == _normalizza_percorso_journal(sorgente_esportata)
    assert _firma_virtuali(sorgente_gold.documento) == _firma_virtuali(
        sorgente_esportata
    )


@pytest.mark.anyio
@pytest.mark.regressione_storica
@pytest.mark.parametrize(
    "gara_relativa,nome_gara_atteso", _GARE, ids=[gara for gara, _ in _GARE]
)
async def test_json_gold_importato_persistente_conserva_i_dati_sorgente(
    database: None,
    amministratore_preparato: None,
    gara_relativa: str,
    nome_gara_atteso: str,
) -> None:
    """Confronta JSON gold e riesportazione, conservando i timestamp storici."""
    del database, amministratore_preparato
    sorgente_gold = _carica_json_gold(gara_relativa, nome_gara_atteso)
    gara_importata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            sorgente_gold, 1
        )
    )
    sorgente_esportata = await (
        mersenne_backend.io.esportazione_json._esporta_json_sorgente_completo
    )(
        gara_importata.id,
        mersenne_backend.io.importazione_json._punto_da_documento(
            sorgente_gold.documento.punto_finale
        ),
    )
    assert isinstance(
        sorgente_esportata,
        mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    )

    assert sorgente_esportata.gara.nome == nome_gara_atteso
    assert _normalizza_percorso_json(
        sorgente_gold.documento
    ) == _normalizza_percorso_json(sorgente_esportata)
    assert _firma_virtuali(sorgente_gold.documento) == _firma_virtuali(
        sorgente_esportata
    )


@pytest.mark.regressione_storica
def test_normalizzazione_journal_conserva_i_dati_sorgente_significativi() -> (
    None
):
    """Verifica che le modifiche sorgente pertinenti restino distinguibili."""
    sorgente = _carica_json_gold("2024/DMFsfida", "DMFsfida").documento
    delta = dt.timedelta(seconds=1)

    def consegna(
        documento: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> mersenne_backend.io.json.EventoConsegna:
        return next(
            elemento.evento
            for elemento in documento.cronologia
            if isinstance(
                elemento.evento, mersenne_backend.io.json.EventoConsegna
            )
        )

    def revisione_problema(
        documento: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> mersenne_backend.io.json.EventoRevisioneProblema:
        return next(
            elemento.evento
            for elemento in documento.cronologia
            if isinstance(
                elemento.evento,
                mersenne_backend.io.json.EventoRevisioneProblema,
            )
        )

    def avanzamento(
        documento: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> mersenne_backend.io.json.EventoAvanzamentoTempo:
        return next(
            elemento.evento
            for elemento in documento.cronologia
            if isinstance(
                elemento.evento, mersenne_backend.io.json.EventoAvanzamentoTempo
            )
        )

    def modifica_risposta(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        evento = consegna(copia)
        assert evento.risposta_consegnata is not None
        evento.risposta_consegnata += 1

    def modifica_punto_virtuale(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        punto = avanzamento(copia).punto
        assert punto.tempo is not None
        punto.tempo += delta

    def modifica_punto_richiesto_virtuale(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        punto = avanzamento(copia).punto_richiesto
        assert punto.tempo is not None
        punto.tempo += delta

    def elimina_evento(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        copia.cronologia.pop(1)

    _verifica_sensibilita(
        sorgente,
        _normalizza_percorso_journal,
        True,
        (
            lambda copia: setattr(
                copia.gara.configurazione_iniziale,
                "durata_secondi",
                copia.gara.configurazione_iniziale.durata_secondi + 1,
            ),
            lambda copia: setattr(copia.squadre[0], "nome", "nome differente"),
            lambda copia: setattr(
                copia.problemi[0],
                "risposta_corretta",
                copia.problemi[0].risposta_corretta + 1,
            ),
            lambda copia: setattr(
                consegna(copia), "riferimento", "consegna:origine:inesistente"
            ),
            modifica_risposta,
            lambda copia: setattr(
                consegna(copia), "problema", "problema:origine:999"
            ),
            lambda copia: setattr(
                consegna(copia),
                "tempo_gara",
                consegna(copia).tempo_gara + delta,
            ),
            lambda copia: setattr(
                revisione_problema(copia), "predecessore", "DEF:999"
            ),
            lambda copia: setattr(
                revisione_problema(copia).snapshot,
                "nome",
                "snapshot differente",
            ),
            lambda copia: setattr(
                avanzamento(copia),
                "periodo_incremento",
                avanzamento(copia).periodo_incremento + 1,
            ),
            modifica_punto_virtuale,
            modifica_punto_richiesto_virtuale,
            elimina_evento,
        ),
    )

    def cambia_tempo_creazione(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        definizione = copia.squadre[0]
        assert definizione.sequenza_creazione == 0
        assert definizione.tempo_creazione is None
        definizione.tempo_creazione = dt.timedelta()

    # La cronologia reale ha un avanzamento e una chiusura simultanei:
    # l'ordine relativo deve restare significativo.
    indice_virtuale = next(
        indice
        for indice, elemento in enumerate(sorgente.cronologia)
        if isinstance(
            elemento.evento, mersenne_backend.io.json.EventoAvanzamentoTempo
        )
        and elemento.evento.tempo_gara == dt.timedelta(minutes=10)
    )
    indice_chiusura = next(
        indice
        for indice, elemento in enumerate(sorgente.cronologia)
        if isinstance(elemento.evento, mersenne_backend.io.json.EventoStato)
        and elemento.evento.tipo == "fine_inserimento_jolly"
        and elemento.evento.tempo_gara == dt.timedelta(minutes=10)
    )
    assert indice_chiusura == indice_virtuale + 1

    def scambia_eventi_simultanei(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        copia.cronologia[indice_virtuale], copia.cronologia[indice_chiusura] = (
            copia.cronologia[indice_chiusura],
            copia.cronologia[indice_virtuale],
        )

    def modifica_timestamp_consegna(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        evento = consegna(copia)
        evento.consegnata_il += dt.timedelta(seconds=1)

    def modifica_esportato_il(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        assert isinstance(copia.esportato_il, dt.datetime)
        copia.esportato_il += dt.timedelta(seconds=1)

    _verifica_sensibilita(
        sorgente,
        _normalizza_percorso_journal,
        False,
        (modifica_esportato_il, modifica_timestamp_consegna),
    )
    _verifica_sensibilita(
        sorgente,
        _normalizza_percorso_journal,
        True,
        (cambia_tempo_creazione, scambia_eventi_simultanei),
    )


@pytest.mark.regressione_storica
def test_normalizzazione_json_conserva_timestamp_assoluti_e_relativi() -> None:
    """Il percorso JSON→database non ignora timestamp storici."""
    sorgente = _carica_json_gold("2026/smartematica", "smartematica").documento
    delta = dt.timedelta(seconds=1)

    def consegna(
        documento: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> mersenne_backend.io.json.EventoConsegna:
        return next(
            elemento.evento
            for elemento in documento.cronologia
            if isinstance(
                elemento.evento, mersenne_backend.io.json.EventoConsegna
            )
        )

    def stato_avvio(
        documento: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> mersenne_backend.io.json.EventoStato:
        return next(
            elemento.evento
            for elemento in documento.cronologia
            if isinstance(elemento.evento, mersenne_backend.io.json.EventoStato)
            and elemento.evento.tipo == "avvio"
        )

    def revisione_consegna(
        documento: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> mersenne_backend.io.json.EventoRevisioneConsegna:
        return next(
            elemento.evento
            for elemento in documento.cronologia
            if isinstance(
                elemento.evento,
                mersenne_backend.io.json.EventoRevisioneConsegna,
            )
        )

    def modifica_timestamp_consegna(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        evento = consegna(copia)
        evento.consegnata_il += delta

    def modifica_tempo_consegna(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        evento = consegna(copia)
        evento.tempo_gara += delta

    def modifica_timestamp_avvio(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        evento = stato_avvio(copia)
        evento.avvenuto_il += delta

    def modifica_esportato_il(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        assert isinstance(copia.esportato_il, dt.datetime)
        copia.esportato_il += delta

    def modifica_tempo_creazione(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        definizione = copia.squadre[0]
        assert definizione.sequenza_creazione == 0
        assert definizione.tempo_creazione is None
        definizione.tempo_creazione = dt.timedelta()

    _verifica_sensibilita(
        sorgente,
        _normalizza_percorso_json,
        True,
        (
            modifica_timestamp_consegna,
            modifica_tempo_consegna,
            modifica_timestamp_avvio,
            lambda copia: setattr(
                revisione_consegna(copia),
                "creata_il",
                revisione_consegna(copia).creata_il + delta,
            ),
            modifica_tempo_creazione,
        ),
    )
    _verifica_sensibilita(
        sorgente, _normalizza_percorso_json, False, (modifica_esportato_il,)
    )
