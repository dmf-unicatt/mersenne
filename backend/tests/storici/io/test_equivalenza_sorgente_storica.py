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

import oracoli_gare_storiche
import pytest

import mersenne_backend.io.esportazione_json
import mersenne_backend.io.importazione_json
import mersenne_backend.io.json
import mersenne_backend.persistenza.gara

_PERCORSO_DATI = pathlib.Path(__file__).parents[1] / "data"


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


def _normalizza_percorso_json(
    documento: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
) -> dict[str, object]:
    """Esclude metadati generati senza alterare il confronto sportivo."""
    dati = copy.deepcopy(_dati_sorgente(documento))
    dati.pop("esportato_il")

    def rimuovi_identita_evento(valore: object) -> None:
        if isinstance(valore, dict):
            valore.pop("esecuzione_id", None)
            valore.pop("linea_autorita_id", None)
            valore.pop("identita", None)
            for elemento in valore.values():
                rimuovi_identita_evento(elemento)
        elif isinstance(valore, list):
            for elemento in valore:
                rimuovi_identita_evento(elemento)

    rimuovi_identita_evento(dati)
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
@pytest.mark.parametrize(
    "gara_relativa,nome_gara_atteso",
    oracoli_gare_storiche.GARE_STORICHE,
    ids=[gara for gara, _ in oracoli_gare_storiche.GARE_STORICHE],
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


def test_normalizzazione_json_conserva_dati_sorgente_e_timestamp() -> None:
    """La normalizzazione JSON ignora solo il timestamp di esportazione."""
    sorgente = _carica_json_gold("2024/DMFsfida", "DMFsfida").documento
    sorgente_timestamp = _carica_json_gold(
        "2026/smartematica", "smartematica"
    ).documento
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

    def modifica_tempo_consegna(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        consegna(copia).tempo_gara += delta

    def modifica_riferimento_consegna(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        consegna(copia).riferimento = "consegna:origine:inesistente"

    def modifica_problema_consegna(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        consegna(copia).problema = "problema:origine:999"

    def modifica_predecessore(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        revisione_problema(copia).predecessore = "DEF:999"

    def modifica_snapshot(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        revisione_problema(copia).snapshot.nome = "snapshot differente"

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

    def modifica_periodo_virtuale(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        avanzamento(copia).periodo_incremento += 1

    def elimina_evento(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        copia.cronologia.pop(1)

    sequenza_finale = sorgente.punto_finale.sequenza
    assert sequenza_finale is not None
    indice_consegna_finale = next(
        indice
        for indice, elemento in enumerate(sorgente.cronologia)
        if isinstance(elemento.evento, mersenne_backend.io.json.EventoConsegna)
        and elemento.evento.sequenza == sequenza_finale - 1
    )
    indice_termine = next(
        indice
        for indice, elemento in enumerate(sorgente.cronologia)
        if isinstance(elemento.evento, mersenne_backend.io.json.EventoStato)
        and elemento.evento.tipo == "termine"
    )
    consegna_finale = sorgente.cronologia[indice_consegna_finale].evento
    termine = sorgente.cronologia[indice_termine].evento
    assert isinstance(consegna_finale, mersenne_backend.io.json.EventoConsegna)
    assert isinstance(termine, mersenne_backend.io.json.EventoStato)
    assert consegna_finale.punto.tempo == termine.punto.tempo
    assert indice_termine == indice_consegna_finale + 1

    def scambia_eventi_simultanei(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        (
            copia.cronologia[indice_consegna_finale],
            copia.cronologia[indice_termine],
        ) = (
            copia.cronologia[indice_termine],
            copia.cronologia[indice_consegna_finale],
        )

    def modifica_esportato_il(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        assert isinstance(copia.esportato_il, dt.datetime)
        copia.esportato_il += delta

    def modifica_timestamp_consegna(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        consegna(copia).avvenuto_il += delta

    def modifica_timestamp_avvio(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        evento = next(
            elemento.evento
            for elemento in copia.cronologia
            if isinstance(elemento.evento, mersenne_backend.io.json.EventoStato)
            and elemento.evento.tipo == "avvio"
        )
        evento.avvenuto_il += delta

    def modifica_timestamp_revisione(
        copia: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        revisione = next(
            elemento.evento
            for elemento in copia.cronologia
            if isinstance(
                elemento.evento,
                mersenne_backend.io.json.EventoRevisioneConsegna,
            )
        )
        revisione.avvenuto_il += delta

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
            modifica_risposta,
            modifica_tempo_consegna,
            modifica_riferimento_consegna,
            modifica_problema_consegna,
            modifica_predecessore,
            modifica_snapshot,
            modifica_punto_virtuale,
            modifica_punto_richiesto_virtuale,
            modifica_periodo_virtuale,
            elimina_evento,
            scambia_eventi_simultanei,
            modifica_tempo_creazione,
        ),
    )
    _verifica_sensibilita(
        sorgente_timestamp,
        _normalizza_percorso_json,
        True,
        (
            modifica_timestamp_consegna,
            modifica_timestamp_avvio,
            modifica_timestamp_revisione,
        ),
    )
    _verifica_sensibilita(
        sorgente, _normalizza_percorso_json, False, (modifica_esportato_il,)
    )
