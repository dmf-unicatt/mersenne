# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Benchmark riproducibili delle proiezioni e delle esportazioni."""

import argparse
import asyncio
import dataclasses
import datetime as dt
import enum
import functools
import hashlib
import importlib.metadata
import json
import pathlib
import platform
import statistics
import subprocess
import sys
import time
import typing

import pydantic
import tortoise.backends.sqlite.client

import mersenne_backend
import mersenne_backend.api.punteggio
import mersenne_backend.api.punto_gara
import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.gara
import mersenne_backend.dominio.jolly
import mersenne_backend.dominio.problema
import mersenne_backend.dominio.punteggio
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.squadra
import mersenne_backend.io.esportazione_json
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.database
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punteggio
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente

Operation = typing.Callable[[], typing.Awaitable[object]]
OperationSincrona = typing.Callable[[], object]
RUNNER_VERSION = "9"
RIFERIMENTO_TEMPO = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
RIPETIZIONI_RISCALDAMENTO = 2


@dataclasses.dataclass(frozen=True)
class Scenario:
    """Gara pronta, con punti risolti e riferimenti deterministici."""

    identificatore: str
    gara_id: int
    punto_x: mersenne_backend.persistenza.punto_gara.PuntoGara
    punto_y: mersenne_backend.persistenza.punto_gara.PuntoGara
    punto_x_dominio: mersenne_backend.dominio.punto_gara.PuntoGara
    punto_y_dominio: mersenne_backend.dominio.punto_gara.PuntoGara
    riferimenti_squadre: dict[int, str]
    riferimenti_problemi: dict[int, str]
    cardinalita: dict[str, object]
    seed: int
    riferimento_tempo: str
    punti_extra: dict[str, mersenne_backend.persistenza.punto_gara.PuntoGara]


@dataclasses.dataclass(frozen=True)
class ScenarioSuperbonus:
    """Scenario puro per confrontare il calcolo dei superbonus."""

    identificatore: str
    configurazione: mersenne_backend.dominio.gara.Gara
    squadre: tuple[mersenne_backend.dominio.squadra.Squadra, ...]
    consegne_per_problema: dict[
        int, tuple[mersenne_backend.dominio.consegna.Consegna, ...]
    ]
    cardinalita: dict[str, object]


@dataclasses.dataclass(frozen=True)
class ScenarioContributi:
    """Scenario puro per confrontare i contributi di un problema."""

    identificatore: str
    configurazione: mersenne_backend.dominio.gara.Gara
    squadre: tuple[mersenne_backend.dominio.squadra.Squadra, ...]
    consegne: tuple[mersenne_backend.dominio.consegna.Consegna, ...]
    jolly_per_squadra: dict[int, mersenne_backend.dominio.jolly.Jolly]
    valore_problema: int
    squadra_richiesta_id: int
    cardinalita: dict[str, object]


@dataclasses.dataclass(frozen=True)
class ScenarioPunteggiStorici:
    """Scenario puro per confrontare i punteggi delle prime risposte."""

    identificatore: str
    configurazione: mersenne_backend.dominio.gara.Gara
    squadre: tuple[mersenne_backend.dominio.squadra.Squadra, ...]
    consegne: tuple[mersenne_backend.dominio.consegna.Consegna, ...]
    jolly_per_squadra: dict[int, mersenne_backend.dominio.jolly.Jolly]
    valore_iniziale: int
    cardinalita: dict[str, object]


class _Conteggio:
    def __init__(self) -> None:
        self.query: dict[str, int] = {}
        self.query_metodi: dict[str, int] = {}
        self.query_famiglie: dict[str, int] = {}
        self.operazioni_sql = 0
        self.scritture_sql: dict[str, int] = {}
        self.funzioni: dict[str, int] = {}


class _Strumentazione:
    """Strumentazione separata dalle misure temporali."""

    def __init__(self, conteggio: _Conteggio) -> None:
        self.conteggio = conteggio
        self._execute_query = (
            tortoise.backends.sqlite.client.SqliteClient.execute_query
        )
        self._execute_query_dict = (
            tortoise.backends.sqlite.client.SqliteClient.execute_query_dict
        )
        self._execute_insert = (
            tortoise.backends.sqlite.client.SqliteClient.execute_insert
        )
        self._execute_many = (
            tortoise.backends.sqlite.client.SqliteClient.execute_many
        )
        self._execute_script = (
            tortoise.backends.sqlite.client.SqliteClient.execute_script
        )
        self._ripristini: list[tuple[object, str, object]] = []

    def wrap_async(
        self, modulo: object, nome: str, etichetta: str | None = None
    ) -> None:
        if not hasattr(modulo, nome):
            return
        originale = getattr(modulo, nome)
        chiave = etichetta or nome

        @functools.wraps(originale)
        async def wrapper(*args: object, **kwargs: object) -> object:
            self.conteggio.funzioni[chiave] = (
                self.conteggio.funzioni.get(chiave, 0) + 1
            )
            return await originale(*args, **kwargs)

        setattr(modulo, nome, wrapper)
        self._ripristini.append((modulo, nome, originale))

    def wrap_sync(
        self, modulo: object, nome: str, etichetta: str | None = None
    ) -> None:
        originale = getattr(modulo, nome)
        chiave = etichetta or nome

        @functools.wraps(originale)
        def wrapper(*args: object, **kwargs: object) -> object:
            self.conteggio.funzioni[chiave] = (
                self.conteggio.funzioni.get(chiave, 0) + 1
            )
            return originale(*args, **kwargs)

        setattr(modulo, nome, wrapper)
        self._ripristini.append((modulo, nome, originale))

    def _registra_query(self, metodo: str, sql: object) -> None:
        self.conteggio.operazioni_sql += 1
        comando = str(sql).lstrip().split(maxsplit=1)[0].upper()
        self.conteggio.query[comando] = self.conteggio.query.get(comando, 0) + 1
        self.conteggio.query_metodi[metodo] = (
            self.conteggio.query_metodi.get(metodo, 0) + 1
        )
        testo = str(sql).lower()
        tabella = testo.split(" from ", 1)[-1].split()[0].strip('"')
        if tabella in {"sequenzagara", "statogara"}:
            famiglia = "temporali"
        elif "revisione" in tabella:
            if "squadra" in tabella:
                famiglia = "revisioni_squadre"
            elif "problema" in tabella:
                famiglia = "revisioni_problemi"
            elif "gara" in tabella:
                famiglia = "revisioni_gara"
            elif "consegna" in tabella:
                famiglia = "revisioni_consegne"
            elif "jolly" in tabella:
                famiglia = "revisioni_jolly"
            elif "bonus" in tabella:
                famiglia = "revisioni_bonus"
            else:
                famiglia = "revisioni_altre"
        elif "squadra" in tabella:
            famiglia = "squadre"
        elif "problema" in tabella:
            famiglia = "problemi"
        elif "gara" in tabella:
            famiglia = "gara"
        elif "consegna" in tabella:
            famiglia = "consegne"
        elif "jolly" in tabella:
            famiglia = "jolly"
        elif "bonus" in tabella:
            famiglia = "bonus"
        elif "stato" in tabella:
            famiglia = "stati"
        else:
            famiglia = "altre"
        self.conteggio.query_famiglie[famiglia] = (
            self.conteggio.query_famiglie.get(famiglia, 0) + 1
        )

    def _registra_scrittura(self, metodo: str) -> None:
        self.conteggio.operazioni_sql += 1
        self.conteggio.scritture_sql[metodo] = (
            self.conteggio.scritture_sql.get(metodo, 0) + 1
        )

    def __enter__(self) -> _Conteggio:
        async def execute_query(
            client: tortoise.backends.sqlite.client.SqliteClient,
            *args: object,
            **kwargs: object,
        ) -> object:
            self._registra_query("execute_query", args[0])
            return await self._execute_query(client, *args, **kwargs)

        async def execute_query_dict(
            client: tortoise.backends.sqlite.client.SqliteClient,
            *args: object,
            **kwargs: object,
        ) -> object:
            self._registra_query("execute_query_dict", args[0])
            return await self._execute_query_dict(client, *args, **kwargs)

        async def execute_insert(
            client: tortoise.backends.sqlite.client.SqliteClient,
            *args: object,
            **kwargs: object,
        ) -> object:
            self._registra_scrittura("execute_insert")
            return await self._execute_insert(client, *args, **kwargs)

        async def execute_many(
            client: tortoise.backends.sqlite.client.SqliteClient,
            *args: object,
            **kwargs: object,
        ) -> object:
            self._registra_scrittura("execute_many")
            return await self._execute_many(client, *args, **kwargs)

        async def execute_script(
            client: tortoise.backends.sqlite.client.SqliteClient,
            *args: object,
            **kwargs: object,
        ) -> object:
            self._registra_scrittura("execute_script")
            return await self._execute_script(client, *args, **kwargs)

        tortoise.backends.sqlite.client.SqliteClient.execute_query = (
            execute_query
        )
        tortoise.backends.sqlite.client.SqliteClient.execute_query_dict = (
            execute_query_dict
        )
        tortoise.backends.sqlite.client.SqliteClient.execute_insert = (
            execute_insert
        )
        tortoise.backends.sqlite.client.SqliteClient.execute_many = execute_many
        tortoise.backends.sqlite.client.SqliteClient.execute_script = (
            execute_script
        )
        return self.conteggio

    def __exit__(self, *_: object) -> None:
        tortoise.backends.sqlite.client.SqliteClient.execute_query = (
            self._execute_query
        )
        tortoise.backends.sqlite.client.SqliteClient.execute_query_dict = (
            self._execute_query_dict
        )
        tortoise.backends.sqlite.client.SqliteClient.execute_insert = (
            self._execute_insert
        )
        tortoise.backends.sqlite.client.SqliteClient.execute_many = (
            self._execute_many
        )
        tortoise.backends.sqlite.client.SqliteClient.execute_script = (
            self._execute_script
        )
        for modulo, nome, originale in reversed(self._ripristini):
            setattr(modulo, nome, originale)


def _serializza(valore: object) -> object:
    if isinstance(valore, pydantic.BaseModel):
        return _serializza(valore.model_dump(mode="python"))
    if dataclasses.is_dataclass(valore):
        return _serializza(
            dataclasses.asdict(typing.cast("typing.Any", valore))
        )
    if isinstance(valore, enum.Enum):
        return _serializza(valore.value)
    if isinstance(valore, dt.timedelta):
        return valore // dt.timedelta(milliseconds=1)
    if isinstance(valore, dt.datetime):
        return valore.isoformat()
    if isinstance(valore, dict):
        return {
            str(chiave): _serializza(elemento)
            for chiave, elemento in sorted(
                valore.items(), key=lambda coppia: str(coppia[0])
            )
        }
    if isinstance(valore, (set, frozenset)):
        return [
            _serializza(elemento)
            for elemento in sorted(valore, key=lambda elemento: repr(elemento))
        ]
    if isinstance(valore, (list, tuple)):
        return [_serializza(elemento) for elemento in valore]
    return valore


def _digest(valore: object) -> str:
    serializzato_valore = _normalizza_digest(_serializza(valore))
    serializzato = json.dumps(
        serializzato_valore,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(serializzato).hexdigest()


def _normalizza_digest(valore: object) -> object:
    if isinstance(valore, dict):
        return {
            chiave: _normalizza_digest(elemento)
            for chiave, elemento in valore.items()
            if chiave != "esportato_il"
        }
    if isinstance(valore, list):
        return [_normalizza_digest(elemento) for elemento in valore]
    if isinstance(valore, tuple):
        return tuple(_normalizza_digest(elemento) for elemento in valore)
    return valore


def _punto_dominio(
    punto: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> mersenne_backend.dominio.punto_gara.PuntoGara:
    return mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=punto.sequenza, tempo=punto.tempo
    )


async def _crea_gara_base(
    nome: str,
    numero_squadre: int,
    numero_problemi: int,
    ospiti: int = 0,
    criteri_spareggio: typing.Sequence[str] | None = None,
    bonus_punti_per_soluzione_completa: typing.Sequence[int] | None = None,
) -> tuple[
    mersenne_backend.persistenza.gara.Gara,
    list[mersenne_backend.persistenza.squadra.Squadra],
    list[mersenne_backend.persistenza.problema.Problema],
]:
    criteri = ["punteggio_jolly", "punteggi_problemi"]
    if criteri_spareggio is not None:
        criteri = list(criteri_spareggio)
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        id=1,
        chiave_sorteggio=101,
        nome=nome,
        durata_secondi=7200,
        durata_crescita_secondi=3600,
        intervallo_incremento_punti_problema_secondi=60,
        incremento_punti_problema_per_intervallo=1,
        bonus_punti_per_ordine_risposte_corrette=[20, 15, 10, 5, 3],
        bonus_punti_per_soluzione_completa=(
            [50, 40, 30, 20, 10]
            if bonus_punti_per_soluzione_completa is None
            else list(bonus_punti_per_soluzione_completa)
        ),
        criteri_spareggio=criteri,
        criterio_assegnazione_premi=(
            "migliore_risposta_esclusa_prima_classificata"
        ),
    )
    await mersenne_backend.persistenza.utente.Utente.create(
        id=1,
        nome_utente="benchmark",
        hash_password="benchmark",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    squadre = [
        await mersenne_backend.persistenza.squadra.Squadra.create(
            id=indice,
            gara_id=gara.id,
            chiave_sorteggio=indice * 17,
            num=indice,
            nome=f"Squadra {indice}",
            ospite=indice > numero_squadre - ospiti,
            sequenza_creazione=0,
            tempo_creazione_millisecondi=None,
        )
        for indice in range(1, numero_squadre + 1)
    ]
    problemi = [
        await mersenne_backend.persistenza.problema.Problema.create(
            id=indice,
            gara_id=gara.id,
            num=indice,
            nome=f"Problema {indice}",
            risposta_corretta=indice,
            valore_iniziale=20 + indice,
            sequenza_creazione=0,
            tempo_creazione_millisecondi=None,
        )
        for indice in range(1, numero_problemi + 1)
    ]
    avvio = await mersenne_backend.persistenza.tempo.StatoGara.create(
        id=1,
        gara_id=gara.id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=RIFERIMENTO_TEMPO,
        sequenza=1,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.filter(
        id=avvio.id
    ).update(creato_il=RIFERIMENTO_TEMPO)
    return gara, squadre, problemi


async def _imposta_timestamp_consegna(
    consegna_id: int, tempo: dt.datetime
) -> None:
    await mersenne_backend.persistenza.consegna.Consegna.filter(
        id=consegna_id
    ).update(consegnata_il=tempo)


async def _crea_scenario_controllato(
    numero_consegne: int,
    numero_squadre: int = 12,
    numero_problemi: int = 12,
    prefisso: str = "controllato",
) -> Scenario:
    gara, squadre, problemi = await _crea_gara_base(
        f"Scalabilità {numero_consegne}",
        numero_squadre,
        numero_problemi,
        ospiti=max(1, numero_squadre // 9),
    )
    numero_coppie = len(squadre) * len(problemi)
    for indice in range(numero_consegne):
        coppia = (indice * 17 + 3) % numero_coppie
        squadra = squadre[coppia // len(problemi)]
        problema = problemi[coppia % len(problemi)]
        sequenza = indice + 2
        corretta = indice % 5 != 0
        risposta = problema.risposta_corretta if corretta else 0
        await mersenne_backend.persistenza.consegna.Consegna.create(
            id=sequenza,
            gara_id=gara.id,
            squadra_id=squadra.id,
            problema_id=problema.id,
            inseritore_id=1,
            risposta_consegnata=risposta,
            sequenza=sequenza,
            tempo_gara_millisecondi=(indice + 1) * 1000,
        )
        await _imposta_timestamp_consegna(
            sequenza, RIFERIMENTO_TEMPO + dt.timedelta(seconds=indice + 1)
        )
    ultima = numero_consegne + 1
    await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.create(
        id=1, gara_id=gara.id, ultima=ultima
    )
    return await _finalizza_scenario(
        f"{prefisso}-{numero_consegne}",
        gara,
        squadre,
        problemi,
        ultima,
        1 + numero_consegne // 2,
        {"revisioni": 0, "eliminazioni": 0},
        1000 + numero_consegne,
    )


async def _crea_scenario_ricco() -> Scenario:
    gara, squadre, problemi = await _crea_gara_base(
        "Scenario semanticamente ricco", 4, 4, ospiti=1
    )
    sequenza = 2
    consegne: list[int] = []
    for squadra in squadre:
        for problema in problemi:
            corretta = not (squadra.num == 1 and problema.num == 1)
            risposta = problema.risposta_corretta if corretta else 0
            await mersenne_backend.persistenza.consegna.Consegna.create(
                id=sequenza,
                gara_id=gara.id,
                squadra_id=squadra.id,
                problema_id=problema.id,
                inseritore_id=1,
                risposta_consegnata=risposta,
                sequenza=sequenza,
                tempo_gara_millisecondi=(sequenza - 1) * 1000,
            )
            await _imposta_timestamp_consegna(
                sequenza, RIFERIMENTO_TEMPO + dt.timedelta(seconds=sequenza - 1)
            )
            consegne.append(sequenza)
            sequenza += 1
    jolly = await mersenne_backend.persistenza.jolly.Jolly.create(
        id=1,
        gara_id=gara.id,
        squadra_id=squadre[0].id,
        problema_id=problemi[0].id,
        inseritore_id=1,
        tempo_gara_millisecondi=18_000,
        sequenza=sequenza,
    )
    await mersenne_backend.persistenza.jolly.Jolly.filter(id=jolly.id).update(
        creato_il=RIFERIMENTO_TEMPO + dt.timedelta(seconds=18)
    )
    sequenza += 1
    chiusura_jolly = await mersenne_backend.persistenza.tempo.StatoGara.create(
        id=2,
        gara_id=gara.id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
        avvenuto_il=RIFERIMENTO_TEMPO + dt.timedelta(seconds=20),
        sequenza=sequenza,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.filter(
        id=chiusura_jolly.id
    ).update(creato_il=RIFERIMENTO_TEMPO + dt.timedelta(seconds=20))
    sequenza += 1
    bonus = (
        await mersenne_backend.persistenza.bonus_manuale.BonusManuale.create(
            id=1,
            gara_id=gara.id,
            squadra_id=squadre[0].id,
            inseritore_id=1,
            punti=7,
            sequenza=sequenza,
            tempo_gara_millisecondi=21_000,
        )
    )
    await mersenne_backend.persistenza.bonus_manuale.BonusManuale.filter(
        id=bonus.id
    ).update(creato_il=RIFERIMENTO_TEMPO + dt.timedelta(seconds=21))
    sequenza += 1
    revisione_bonus = await (
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale
    ).create(
        id=1,
        gara_id=gara.id,
        bonus_id=bonus.id,
        inseritore_id=1,
        tipo=mersenne_backend.persistenza.bonus_manuale.TipoRevisioneBonusManuale.MODIFICA,
        punti=9,
        tempo_gara_millisecondi=23_000,
        sequenza=sequenza,
    )
    await (
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.filter(
            id=revisione_bonus.id
        ).update(creata_il=RIFERIMENTO_TEMPO + dt.timedelta(seconds=23))
    )
    sequenza += 1
    revisione_consegna = await (
        mersenne_backend.persistenza.consegna.RevisioneConsegna
    ).create(
        id=1,
        gara_id=gara.id,
        consegna_id=consegne[0],
        inseritore_id=1,
        tipo=mersenne_backend.persistenza.consegna.TipoRevisioneConsegna.MODIFICA,
        risposta_consegnata=problemi[0].risposta_corretta,
        tempo_gara_millisecondi=25_000,
        sequenza=sequenza,
    )
    await mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
        id=revisione_consegna.id
    ).update(creata_il=RIFERIMENTO_TEMPO + dt.timedelta(seconds=25))
    sequenza += 1
    revisione_eliminazione = await (
        mersenne_backend.persistenza.consegna.RevisioneConsegna
    ).create(
        id=2,
        gara_id=gara.id,
        consegna_id=consegne[-1],
        inseritore_id=1,
        tipo=mersenne_backend.persistenza.consegna.TipoRevisioneConsegna.ELIMINAZIONE,
        risposta_consegnata=None,
        tempo_gara_millisecondi=None,
        sequenza=sequenza,
    )
    await mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
        id=revisione_eliminazione.id
    ).update(creata_il=RIFERIMENTO_TEMPO + dt.timedelta(seconds=26))
    ultima = sequenza
    await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.create(
        id=1, gara_id=gara.id, ultima=ultima
    )
    return await _finalizza_scenario(
        "ricco",
        gara,
        squadre,
        problemi,
        ultima,
        10,
        {"revisioni": 3, "eliminazioni": 1},
        2000,
        {
            "jolly_aperto": mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=18, tempo=None
            ),
            "jolly_chiuso": mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=19, tempo=None
            ),
        },
    )


async def _crea_scenario_strutturale() -> Scenario:
    """Gara piccola con revisioni nelle tre famiglie strutturali."""
    gara, squadre, problemi = await _crea_gara_base(
        "Scenario revisioni strutturali", 3, 3, ospiti=1
    )
    consegne = (
        (2, squadre[0], problemi[0], True),
        (6, squadre[1], problemi[1], True),
    )
    for sequenza, squadra, problema, corretta in consegne:
        await mersenne_backend.persistenza.consegna.Consegna.create(
            id=sequenza,
            gara_id=gara.id,
            squadra_id=squadra.id,
            problema_id=problema.id,
            inseritore_id=1,
            risposta_consegnata=(problema.risposta_corretta if corretta else 0),
            sequenza=sequenza,
            tempo_gara_millisecondi=sequenza * 1000,
        )
        await _imposta_timestamp_consegna(
            sequenza, RIFERIMENTO_TEMPO + dt.timedelta(seconds=sequenza)
        )
    revisione_squadra = await (
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.create(
            id=1,
            gara_id=gara.id,
            squadra_id=squadre[0].id,
            amministratore_id=1,
            nome="Squadra revisionata",
            sequenza=3,
            revisione_precedente_tipo=None,
            revisione_precedente_id=None,
        )
    )
    await mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.filter(
        id=revisione_squadra.id
    ).update(creata_il=RIFERIMENTO_TEMPO + dt.timedelta(seconds=3))
    revisione_gara = await (
        mersenne_backend.persistenza.gara.RevisioneGara.create(
            id=1,
            gara_id=gara.id,
            inseritore_id=1,
            durata_crescita_secondi=1_800,
            campi_modificati=["durata_crescita_secondi"],
            sequenza=4,
            revisione_precedente_id=None,
        )
    )
    await mersenne_backend.persistenza.gara.RevisioneGara.filter(
        id=revisione_gara.id
    ).update(creata_il=RIFERIMENTO_TEMPO + dt.timedelta(seconds=4))
    revisione_problema = await (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema.create(
            id=1,
            gara_id=gara.id,
            problema_id=problemi[0].id,
            inseritore_id=1,
            risposta_corretta=99,
            sequenza=5,
            revisione_precedente_tipo=None,
            revisione_precedente_id=None,
        )
    )
    await mersenne_backend.persistenza.problema.RevisioneUnariaProblema.filter(
        id=revisione_problema.id
    ).update(creata_il=RIFERIMENTO_TEMPO + dt.timedelta(seconds=5))
    await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.create(
        id=1, gara_id=gara.id, ultima=6
    )
    return await _finalizza_scenario(
        "strutturale",
        gara,
        squadre,
        problemi,
        6,
        2,
        {"revisioni": 3, "eliminazioni": 0},
        2306,
    )


async def _crea_scenario_spareggio_risposte() -> Scenario:
    gara, squadre, problemi = await _crea_gara_base(
        "Scenario spareggio prime risposte",
        2,
        2,
        criteri_spareggio=(
            "punteggio_jolly",
            "punteggi_risposte_corrette",
            "numero_squadra",
        ),
        bonus_punti_per_soluzione_completa=(),
    )
    ordine = (
        (squadre[0], problemi[0]),
        (squadre[1], problemi[0]),
        (squadre[1], problemi[1]),
        (squadre[0], problemi[1]),
    )
    for sequenza, (squadra, problema) in enumerate(ordine, start=2):
        await mersenne_backend.persistenza.consegna.Consegna.create(
            id=sequenza,
            gara_id=gara.id,
            squadra_id=squadra.id,
            problema_id=problema.id,
            inseritore_id=1,
            risposta_consegnata=problema.risposta_corretta,
            sequenza=sequenza,
            tempo_gara_millisecondi=10_000,
        )
        await _imposta_timestamp_consegna(
            sequenza, RIFERIMENTO_TEMPO + dt.timedelta(seconds=10)
        )
    await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.create(
        id=1, gara_id=gara.id, ultima=5
    )
    return await _finalizza_scenario(
        "spareggio-risposte",
        gara,
        squadre,
        problemi,
        5,
        3,
        {"revisioni": 0, "eliminazioni": 0},
        2026133,
    )


async def _conteggia_persistenti(gara_id: int) -> dict[str, int]:
    modelli = {
        "consegne": mersenne_backend.persistenza.consegna.Consegna,
        "revisioni_consegne": (
            mersenne_backend.persistenza.consegna.RevisioneConsegna
        ),
        "jolly": mersenne_backend.persistenza.jolly.Jolly,
        "bonus_manuali": (
            mersenne_backend.persistenza.bonus_manuale.BonusManuale
        ),
        "revisioni_bonus": (
            mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale
        ),
        "revisioni_gara": mersenne_backend.persistenza.gara.RevisioneGara,
        "revisioni_unarie_squadre": (
            mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra
        ),
        "revisioni_multiarie_squadre": (
            mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra
        ),
        "revisioni_unarie_problemi": (
            mersenne_backend.persistenza.problema.RevisioneUnariaProblema
        ),
        "revisioni_multiarie_problemi": (
            mersenne_backend.persistenza.problema.RevisioneMultiariaProblema
        ),
        "revisioni_jolly": (mersenne_backend.persistenza.jolly.RevisioneJolly),
        "stati": mersenne_backend.persistenza.tempo.StatoGara,
    }
    risultato = {
        nome: await modello.filter(gara_id=gara_id).count()
        for nome, modello in modelli.items()
    }
    risultato["eventi_persistenti_operativi"] = sum(
        risultato[nome]
        for nome in (
            "consegne",
            "revisioni_consegne",
            "jolly",
            "revisioni_jolly",
            "bonus_manuali",
            "revisioni_bonus",
            "stati",
        )
    )
    risultato["eventi_persistenti_strutturali"] = sum(
        risultato[nome]
        for nome in (
            "revisioni_gara",
            "revisioni_unarie_squadre",
            "revisioni_multiarie_squadre",
            "revisioni_unarie_problemi",
            "revisioni_multiarie_problemi",
        )
    )
    risultato["eventi_persistenti"] = (
        risultato["eventi_persistenti_operativi"]
        + risultato["eventi_persistenti_strutturali"]
    )
    return risultato


async def _finalizza_scenario(
    identificatore: str,
    gara: mersenne_backend.persistenza.gara.Gara,
    squadre: list[mersenne_backend.persistenza.squadra.Squadra],
    problemi: list[mersenne_backend.persistenza.problema.Problema],
    sequenza_finale: int,
    sequenza_x: int,
    extra: dict[str, int],
    seed: int,
    punti_extra_richiesti: dict[
        str, mersenne_backend.dominio.punto_gara.PuntoGara
    ]
    | None = None,
) -> Scenario:
    punto_x = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara.id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=sequenza_x, tempo=None
        ),
    )
    punto_y = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara.id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=sequenza_finale, tempo=None
        ),
    )
    conteggi = await _conteggia_persistenti(gara.id)
    consegne = await mersenne_backend.persistenza.consegna.Consegna.filter(
        gara_id=gara.id
    ).values("risposta_consegnata", "squadra_id", "problema_id")
    problemi_proiettati = await (
        mersenne_backend.persistenza.problema.proietta_problemi(
            gara.id, punto_y
        )
    )
    consegne_proiettate = (
        await mersenne_backend.persistenza.consegna.proietta_consegne(
            gara.id, problemi_proiettati, punto_y
        )
    )
    problemi_per_id = {problema.id: problema for problema in problemi}
    consegne_corrette_originarie = sum(
        consegna["risposta_consegnata"]
        == problemi_per_id[consegna["problema_id"]].risposta_corretta
        for consegna in consegne
    )
    consegne_corrette_proiettate = sum(
        consegna.corretta is True for consegna in consegne_proiettate
    )
    coppie = {
        (consegna["squadra_id"], consegna["problema_id"])
        for consegna in consegne
    }
    riferimenti_squadre = {
        squadra.id: f"squadra:origine:{squadra.num}" for squadra in squadre
    }
    riferimenti_problemi = {
        problema.id: f"problema:origine:{problema.num}" for problema in problemi
    }
    cronologia = await mersenne_backend.persistenza.tempo.cronologia_dominio(
        gara.id
    )
    eventi_persistenti = await mersenne_backend.io.esportazione_json._eventi(
        gara,
        punto_y,
        squadre,
        problemi,
        riferimenti_squadre,
        riferimenti_problemi,
        cronologia,
    )
    eventi_virtuali = (
        await mersenne_backend.io.esportazione_json._eventi_virtuali(
            gara, eventi_persistenti, punto_y
        )
    )
    punti_extra: dict[
        str, mersenne_backend.persistenza.punto_gara.PuntoGara
    ] = {}
    for nome, punto in (punti_extra_richiesti or {}).items():
        punti_extra[
            nome
        ] = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, punto
        )
    cardinalita: dict[str, object] = {
        **conteggi,
        "squadre_ufficiali": sum(not squadra.ospite for squadra in squadre),
        "squadre_ospiti": sum(squadra.ospite for squadra in squadre),
        "squadre": len(squadre),
        "problemi": len(problemi),
        "consegne_originarie": len(consegne),
        "consegne_proiettate": len(consegne_proiettate),
        "consegne_corrette_originarie": consegne_corrette_originarie,
        "consegne_errate_originarie": (
            len(consegne) - consegne_corrette_originarie
        ),
        "consegne_corrette_proiettate": consegne_corrette_proiettate,
        "coppie_squadra_problema": len(coppie),
        "eventi_virtuali": len(eventi_virtuali),
        **extra,
    }
    return Scenario(
        identificatore=identificatore,
        gara_id=gara.id,
        punto_x=punto_x,
        punto_y=punto_y,
        punto_x_dominio=_punto_dominio(punto_x),
        punto_y_dominio=_punto_dominio(punto_y),
        riferimenti_squadre=riferimenti_squadre,
        riferimenti_problemi=riferimenti_problemi,
        cardinalita=cardinalita,
        seed=seed,
        riferimento_tempo=RIFERIMENTO_TEMPO.isoformat(),
        punti_extra=punti_extra,
    )


def _configura_strumentazione(strumentazione: _Strumentazione) -> None:
    strumentazione.wrap_async(mersenne_backend.io.esportazione_json, "_viste")
    for nome in (
        "proietta_dati_contributi",
        "proietta_dati_punteggio",
        "calcola_dati_contatori_problemi",
        "contributi_squadre_problemi",
        "calcola_dati_classifica_squadre_gara",
    ):
        if hasattr(mersenne_backend.persistenza.punteggio, nome):
            strumentazione.wrap_async(
                mersenne_backend.persistenza.punteggio, nome
            )
    if hasattr(
        mersenne_backend.persistenza.punteggio,
        "calcola_dati_contatori_da_proiezione",
    ):
        strumentazione.wrap_sync(
            mersenne_backend.persistenza.punteggio,
            "calcola_dati_contatori_da_proiezione",
        )
    for nome in (
        "calcola_contatori_problema",
        "calcola_contributi_squadre",
        "calcola_punteggi_risposte_corrette",
    ):
        strumentazione.wrap_sync(mersenne_backend.dominio.punteggio, nome)
    strumentazione.wrap_sync(mersenne_backend.dominio.gara, "proietta_gara")
    strumentazione.wrap_sync(
        mersenne_backend.dominio.squadra, "proietta_squadre"
    )
    strumentazione.wrap_sync(
        mersenne_backend.dominio.problema, "proietta_problemi"
    )


async def _misura_temporale(
    operazione: Operation, ripetizioni: int, warmup: int
) -> dict[str, object]:
    for _ in range(warmup):
        await operazione()
    risultati: list[dict[str, float]] = []
    for _ in range(ripetizioni):
        inizio_reale = time.perf_counter()
        inizio_cpu = time.process_time()
        await operazione()
        risultati.append(
            {
                "reale_secondi": time.perf_counter() - inizio_reale,
                "cpu_secondi": time.process_time() - inizio_cpu,
            }
        )
    reali = [risultato["reale_secondi"] for risultato in risultati]
    cpu = [risultato["cpu_secondi"] for risultato in risultati]
    return {
        "ripetizioni": risultati,
        "reale": {
            "mediana_secondi": statistics.median(reali),
            "minimo_secondi": min(reali),
            "massimo_secondi": max(reali),
            "dispersione_secondi": statistics.pstdev(reali),
        },
        "cpu": {
            "mediana_secondi": statistics.median(cpu),
            "minimo_secondi": min(cpu),
            "massimo_secondi": max(cpu),
            "dispersione_secondi": statistics.pstdev(cpu),
        },
    }


async def _misura_strumentata(
    operazione: Operation, ripetizioni: int
) -> list[dict[str, object]]:
    risultati: list[dict[str, object]] = []
    for _ in range(ripetizioni):
        conteggio = _Conteggio()
        strumentazione = _Strumentazione(conteggio)
        _configura_strumentazione(strumentazione)
        with strumentazione:
            await operazione()
        risultati.append(
            {
                "query": conteggio.query,
                "query_metodi": conteggio.query_metodi,
                "query_famiglie": conteggio.query_famiglie,
                "funzioni": conteggio.funzioni,
            }
        )
    return risultati


def _misura_sincrona_strumentata(
    operazione: OperationSincrona, nomi_funzioni: tuple[str, ...]
) -> dict[str, object]:
    """Conta le funzioni pure in una esecuzione separata dal cronometro."""
    conteggio = _Conteggio()
    strumentazione = _Strumentazione(conteggio)
    for nome in nomi_funzioni:
        if hasattr(mersenne_backend.dominio.punteggio, nome):
            strumentazione.wrap_sync(mersenne_backend.dominio.punteggio, nome)
    with strumentazione:
        operazione()
    return {
        "query": conteggio.query,
        "query_metodi": conteggio.query_metodi,
        "query_famiglie": conteggio.query_famiglie,
        "funzioni": conteggio.funzioni,
    }


async def _misura_workload(
    nome: str,
    operazione: Operation,
    ripetizioni: int,
    ripetizioni_strumentate: int,
    solo_funzionale: bool = False,
) -> dict[str, object]:
    risultato = await operazione()
    risultato_funzione: dict[str, object] = {
        "nome": nome,
        "funzionale": {"digest": _digest(risultato)},
    }
    if solo_funzionale:
        return risultato_funzione
    risultato_funzione["temporale"] = await _misura_temporale(
        operazione, ripetizioni, RIPETIZIONI_RISCALDAMENTO
    )
    risultato_funzione["strumentazione"] = await _misura_strumentata(
        operazione, ripetizioni_strumentate
    )
    return risultato_funzione


def _workload(scenario: Scenario) -> dict[str, Operation]:
    gara_id = scenario.gara_id
    punto_x = scenario.punto_x
    punto_y = scenario.punto_y

    async def classifica() -> object:
        return await (
            mersenne_backend.api.punteggio._elenca_classifica_squadre_gara
        )(gara_id, punto_y)

    async def contatori() -> object:
        return await (
            mersenne_backend.api.punteggio._prepara_dati_contatori_problemi
        )(gara_id, punto_y)

    async def classifica_unica() -> object:
        return await (
            mersenne_backend.api.punteggio._elenca_dati_classifica_unica
        )(gara_id, None, punto_y)

    async def classifica_unica_incrementale() -> object:
        richiesta = typing.cast(
            "type[mersenne_backend.api.punto_gara.RichiestaProiezioneIncrementale]",
            mersenne_backend.api.punto_gara.RichiestaProiezioneIncrementale,
        )(
            punto_iniziale=mersenne_backend.api.punto_gara.PuntoGaraRichiesta(
                sequenza=punto_x.sequenza, tempo=punto_x.tempo
            ),
            punto_finale=mersenne_backend.api.punto_gara.PuntoGaraRichiesta(
                sequenza=punto_y.sequenza, tempo=punto_y.tempo
            ),
        )
        return await (
            mersenne_backend.api.punteggio.elenca_dati_classifica_unica_incrementale
        )(gara_id, richiesta, None)

    async def viste() -> object:
        return await mersenne_backend.io.esportazione_json._viste(
            gara_id,
            punto_y,
            scenario.riferimenti_squadre,
            scenario.riferimenti_problemi,
        )

    async def esportazione_completa() -> object:
        return (
            await mersenne_backend.io.esportazione_json.esporta_json_completo(
                gara_id, scenario.punto_y_dominio
            )
        )

    async def esportazione_incrementale() -> object:
        return await (
            mersenne_backend.io.esportazione_json.esporta_json_incrementale
        )(gara_id, scenario.punto_x_dominio, scenario.punto_y_dominio)

    async def contributi() -> object:
        problemi = (
            await mersenne_backend.persistenza.problema.proietta_problemi(
                gara_id, punto_y
            )
        )
        return await (
            mersenne_backend.persistenza.punteggio.contributi_squadre_problemi
        )(gara_id, problemi, punto_y)

    return {
        "classifica_squadre": classifica,
        "contatori_problemi": contatori,
        "classifica_unica": classifica_unica,
        "classifica_unica_incrementale": classifica_unica_incrementale,
        "viste": viste,
        "export_completo": esportazione_completa,
        "export_incrementale": esportazione_incrementale,
        "contributi_squadre_problemi": contributi,
    }


def _workload_punto(
    scenario: Scenario, punto: mersenne_backend.persistenza.punto_gara.PuntoGara
) -> dict[str, Operation]:
    async def classifica() -> object:
        return await (
            mersenne_backend.api.punteggio._elenca_classifica_squadre_gara
        )(scenario.gara_id, punto)

    async def contatori() -> object:
        return await (
            mersenne_backend.api.punteggio._prepara_dati_contatori_problemi
        )(scenario.gara_id, punto)

    return {"classifica_singola": classifica, "contatori_singoli": contatori}


def _crea_scenario_superbonus(
    identificatore: str,
    numero_squadre: int,
    numero_problemi: int,
    numero_completanti: int,
    numero_ospiti: int,
) -> ScenarioSuperbonus:
    configurazione = mersenne_backend.dominio.gara.Gara(
        bonus_punti_per_soluzione_completa=(100, 80, 60, 40, 20, 10)
    )
    squadre = tuple(
        mersenne_backend.dominio.squadra.Squadra(
            id=indice,
            num=indice,
            nome=f"Squadra {indice}",
            ospite=indice <= numero_ospiti,
        )
        for indice in range(1, numero_squadre + 1)
    )
    consegne_per_problema: dict[
        int, list[mersenne_backend.dominio.consegna.Consegna]
    ] = {problema_id: [] for problema_id in range(1, numero_problemi + 1)}
    sequenza = 1
    for squadra in squadre:
        problemi_risolti = (
            numero_problemi
            if squadra.num <= numero_completanti
            else max(1, numero_problemi // 2)
        )
        for problema_id in range(1, problemi_risolti + 1):
            if (squadra.id + problema_id) % 3 == 0:
                consegne_per_problema[problema_id].append(
                    mersenne_backend.dominio.consegna.Consegna(
                        id=sequenza,
                        problema_id=problema_id,
                        risposta_consegnata=0,
                        corretta=False,
                        squadra_id=squadra.id,
                        tempo_gara=dt.timedelta(seconds=sequenza),
                        sequenza=sequenza,
                    )
                )
                sequenza += 1
            consegne_per_problema[problema_id].append(
                mersenne_backend.dominio.consegna.Consegna(
                    id=sequenza,
                    problema_id=problema_id,
                    risposta_consegnata=problema_id,
                    corretta=True,
                    squadra_id=squadra.id,
                    tempo_gara=dt.timedelta(seconds=sequenza),
                    sequenza=sequenza,
                )
            )
            sequenza += 1
    consegne_finali = {
        problema_id: tuple(reversed(consegne))
        for problema_id, consegne in consegne_per_problema.items()
    }
    numero_consegne = sum(
        len(consegne) for consegne in consegne_finali.values()
    )
    return ScenarioSuperbonus(
        identificatore=identificatore,
        configurazione=configurazione,
        squadre=squadre,
        consegne_per_problema=consegne_finali,
        cardinalita={
            "squadre": numero_squadre,
            "problemi": numero_problemi,
            "consegne": numero_consegne,
            "squadre_completanti": numero_completanti,
            "squadre_incomplete": numero_squadre - numero_completanti,
            "squadre_ospiti": numero_ospiti,
            "percentuale_completanti": (
                100 * numero_completanti / numero_squadre
            ),
        },
    )


def _scenari_superbonus() -> tuple[ScenarioSuperbonus, ...]:
    return (
        _crea_scenario_superbonus("piccolo", 6, 4, 3, 1),
        _crea_scenario_superbonus("dimensione_reale", 36, 22, 18, 6),
        _crea_scenario_superbonus("molti_completanti", 24, 18, 24, 4),
        _crea_scenario_superbonus("molti_incompleti", 36, 22, 4, 6),
    )


def _crea_scenario_contributi(
    identificatore: str,
    numero_squadre: int,
    numero_squadre_attive: int,
    numero_errori: int,
    numero_ospiti: int,
    ripetizioni_corrette: bool,
) -> ScenarioContributi:
    configurazione = mersenne_backend.dominio.gara.Gara(
        moltiplicatore_jolly=3,
        bonus_punti_per_ordine_risposte_corrette=(20, 15, 10, 5),
        penalita_punti_squadra_per_risposta_errata=2,
    )
    squadre = tuple(
        mersenne_backend.dominio.squadra.Squadra(
            id=indice,
            num=indice,
            nome=f"Squadra {indice}",
            ospite=indice <= numero_ospiti,
        )
        for indice in range(1, numero_squadre + 1)
    )
    consegne: list[mersenne_backend.dominio.consegna.Consegna] = []
    jolly_per_squadra: dict[int, mersenne_backend.dominio.jolly.Jolly] = {}
    sequenza = 1
    for squadra in squadre[:numero_squadre_attive]:
        jolly_prima = squadra.id % 3 == 0
        for indice_errore in range(numero_errori):
            consegne.append(
                mersenne_backend.dominio.consegna.Consegna(
                    id=sequenza,
                    problema_id=1,
                    risposta_consegnata=0,
                    corretta=False,
                    squadra_id=squadra.id,
                    tempo_gara=dt.timedelta(seconds=sequenza),
                    sequenza=sequenza,
                )
            )
            sequenza += 1
            if indice_errore == 0 and jolly_prima:
                jolly_per_squadra[squadra.id] = (
                    mersenne_backend.dominio.jolly.Jolly(
                        id=squadra.id,
                        problema_id=1,
                        squadra_id=squadra.id,
                        tempo_gara=dt.timedelta(seconds=sequenza),
                        sequenza=sequenza,
                    )
                )
                sequenza += 1
        consegne.append(
            mersenne_backend.dominio.consegna.Consegna(
                id=sequenza,
                problema_id=1,
                risposta_consegnata=1,
                corretta=True,
                squadra_id=squadra.id,
                tempo_gara=dt.timedelta(seconds=sequenza),
                sequenza=sequenza,
            )
        )
        sequenza += 1
        if not jolly_prima and squadra.id % 4 == 0:
            jolly_per_squadra[squadra.id] = (
                mersenne_backend.dominio.jolly.Jolly(
                    id=squadra.id,
                    problema_id=1,
                    squadra_id=squadra.id,
                    tempo_gara=dt.timedelta(seconds=sequenza),
                    sequenza=sequenza,
                )
            )
            sequenza += 1
        if ripetizioni_corrette:
            consegne.append(
                mersenne_backend.dominio.consegna.Consegna(
                    id=sequenza,
                    problema_id=1,
                    risposta_consegnata=1,
                    corretta=True,
                    squadra_id=squadra.id,
                    tempo_gara=dt.timedelta(seconds=sequenza),
                    sequenza=sequenza,
                )
            )
            sequenza += 1
        consegne.append(
            mersenne_backend.dominio.consegna.Consegna(
                id=sequenza,
                problema_id=1,
                risposta_consegnata=0,
                corretta=False,
                squadra_id=squadra.id,
                tempo_gara=dt.timedelta(seconds=sequenza),
                sequenza=sequenza,
            )
        )
        sequenza += 1
    return ScenarioContributi(
        identificatore=identificatore,
        configurazione=configurazione,
        squadre=squadre,
        consegne=tuple(reversed(consegne)),
        jolly_per_squadra=jolly_per_squadra,
        valore_problema=30,
        squadra_richiesta_id=1,
        cardinalita={
            "squadre": numero_squadre,
            "squadre_attive": numero_squadre_attive,
            "squadre_inattive": numero_squadre - numero_squadre_attive,
            "squadre_ospiti": numero_ospiti,
            "consegne": len(consegne),
            "jolly": len(jolly_per_squadra),
            "risposte_corrette": sum(
                consegna.corretta is True for consegna in consegne
            ),
            "risposte_errate": sum(
                consegna.corretta is False for consegna in consegne
            ),
        },
    )


def _scenari_contributi() -> tuple[ScenarioContributi, ...]:
    return (
        _crea_scenario_contributi("piccolo", 6, 4, 1, 1, False),
        _crea_scenario_contributi("dimensione_reale", 38, 30, 1, 4, False),
        _crea_scenario_contributi("denso", 40, 40, 4, 5, True),
        _crea_scenario_contributi("sparso", 40, 8, 1, 5, False),
    )


def _crea_scenario_punteggi_storici(
    identificatore: str,
    numero_squadre: int,
    numero_consegne: int,
    numero_risolventi: int,
    numero_ospiti: int,
    seed: int,
) -> ScenarioPunteggiStorici:
    configurazione = mersenne_backend.dominio.gara.Gara(
        durata_secondi=1800,
        durata_crescita_secondi=600,
        intervallo_incremento_punti_problema_secondi=60,
        incremento_punti_problema_per_intervallo=1,
        incremento_punti_problema_per_risposta_errata=2,
        blocco_incremento_punti_problema_dopo_soluzioni_corrette=3,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=2,
        max_risposte_errate_per_squadra_per_incremento_punti_problema=2,
        bonus_punti_per_ordine_risposte_corrette=(20, 15, 10, 5),
        moltiplicatore_jolly=2,
    )
    squadre = tuple(
        mersenne_backend.dominio.squadra.Squadra(
            id=squadra_id,
            num=squadra_id,
            nome=f"Squadra {squadra_id}",
            ospite=squadra_id <= numero_ospiti,
        )
        for squadra_id in range(1, numero_squadre + 1)
    )
    consegne: list[mersenne_backend.dominio.consegna.Consegna] = []
    risolventi_desiderati = [
        *range(1, min(numero_ospiti, numero_risolventi) + 1),
        *range(
            numero_ospiti + 1,
            numero_ospiti + 1 + max(numero_risolventi - numero_ospiti, 0),
        ),
    ]
    for indice in range(numero_consegne):
        corretta = numero_risolventi > 0 and indice % 4 == 0
        if corretta:
            indice_risolvente = indice // 4
            squadra_id = risolventi_desiderati[
                indice_risolvente % len(risolventi_desiderati)
            ]
        else:
            squadra_id = (indice * 7 + seed) % numero_squadre + 1
        tempo_secondi = (indice * 37 + seed * 11) % 900
        sequenza = indice // 2 + 1
        if indice and indice % 13 == 0:
            precedente = consegne[-1]
            tempo_secondi = precedente.tempo_gara // dt.timedelta(seconds=1)
            sequenza = precedente.sequenza
        consegne.append(
            mersenne_backend.dominio.consegna.Consegna(
                id=indice + 1,
                problema_id=1,
                risposta_consegnata=1 if corretta else 0,
                corretta=corretta,
                squadra_id=squadra_id,
                tempo_gara=dt.timedelta(seconds=tempo_secondi),
                sequenza=sequenza,
            )
        )
    jolly_per_squadra = {
        squadra.id: mersenne_backend.dominio.jolly.Jolly(
            id=squadra.id,
            squadra_id=squadra.id,
            problema_id=1,
            tempo_gara=dt.timedelta(seconds=90 + squadra.id * 7),
            sequenza=squadra.id,
        )
        for squadra in squadre
        if squadra.id % 5 == 0
    }
    return ScenarioPunteggiStorici(
        identificatore=identificatore,
        configurazione=configurazione,
        squadre=squadre,
        consegne=tuple(reversed(consegne)),
        jolly_per_squadra=jolly_per_squadra,
        valore_iniziale=40 + seed,
        cardinalita={
            "squadre": numero_squadre,
            "squadre_ufficiali": numero_squadre - numero_ospiti,
            "squadre_ospiti": numero_ospiti,
            "squadre_risolventi": len(
                {
                    consegna.squadra_id
                    for consegna in consegne
                    if consegna.corretta
                }
            ),
            "squadre_risolventi_ufficiali": len(
                {
                    consegna.squadra_id
                    for consegna in consegne
                    if consegna.corretta and consegna.squadra_id > numero_ospiti
                }
            ),
            "squadre_risolventi_ospiti": len(
                {
                    consegna.squadra_id
                    for consegna in consegne
                    if consegna.corretta
                    and consegna.squadra_id <= numero_ospiti
                }
            ),
            "consegne": numero_consegne,
            "jolly": len(jolly_per_squadra),
            "punti_temporali": len(
                {
                    (consegna.tempo_gara, consegna.sequenza)
                    for consegna in consegne
                }
            ),
        },
    )


def _scenari_punteggi_storici() -> tuple[ScenarioPunteggiStorici, ...]:
    return (
        _crea_scenario_punteggi_storici("piccolo", 6, 24, 3, 1, 13),
        _crea_scenario_punteggi_storici(
            "realistica_problema", 36, 600, 24, 4, 17
        ),
        _crea_scenario_punteggi_storici("denso", 24, 280, 18, 3, 29),
        _crea_scenario_punteggi_storici("sparso", 40, 180, 4, 5, 37),
        _crea_scenario_punteggi_storici("nessun_risolvente", 36, 220, 0, 4, 43),
    )


def _strumentazione_punteggi_storici(
    operazione: OperationSincrona,
) -> dict[str, object]:
    return _misura_sincrona_strumentata(
        operazione,
        (
            "calcola_punteggi_risposte_corrette",
            "calcola_valore_problema_al_tempo",
            "calcola_contatori_problema",
            "calcola_contatori_per_squadra",
            "calcola_bonus_per_risposta_corretta",
            "calcola_bonus_per_risposta_corretta_squadre",
            "calcola_contributi_valore_problema",
            "calcola_incremento_temporale_problema",
        ),
    )


def _misura_punteggi_storici(
    scenario: ScenarioPunteggiStorici, ripetizioni: int, solo_funzionale: bool
) -> list[dict[str, object]]:
    punto_finale = max(
        (consegna.tempo_gara, consegna.sequenza)
        for consegna in scenario.consegne
    )
    operazioni: tuple[tuple[str, OperationSincrona], ...] = (
        (
            "punteggi_storici",
            lambda: (
                mersenne_backend.dominio.punteggio.calcola_punteggi_risposte_corrette(
                    scenario.configurazione,
                    iter(scenario.consegne),
                    scenario.squadre,
                    scenario.valore_iniziale,
                    scenario.jolly_per_squadra,
                )
            ),
        ),
        (
            "contatori_problema",
            lambda: (
                mersenne_backend.dominio.punteggio.calcola_contatori_problema(
                    iter(scenario.consegne),
                    scenario.squadre,
                    scenario.configurazione.durata_crescita_secondi,
                    scenario.configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette,
                    scenario.configurazione.max_risposte_errate_per_squadra_per_incremento_punti_problema,
                )
            ),
        ),
        (
            "valore_problema_al_punto_finale",
            lambda: (
                mersenne_backend.dominio.punteggio.calcola_valore_problema_al_tempo(
                    scenario.configurazione,
                    iter(scenario.consegne),
                    scenario.squadre,
                    scenario.valore_iniziale,
                    punto_finale[0],
                    punto_finale[1],
                )
            ),
        ),
    )
    risultati: list[dict[str, object]] = []
    for nome, operazione in operazioni:
        risultato = operazione()
        misurazione: dict[str, object] = {
            "nome": nome,
            "funzionale": {"digest": _digest(risultato)},
            "numero_consegne_input": len(scenario.consegne),
            "strumentazione": _strumentazione_punteggi_storici(operazione),
        }
        if not solo_funzionale:
            misurazione["temporale"] = _misura_temporale_sincrona(
                operazione, ripetizioni, RIPETIZIONI_RISCALDAMENTO
            )
        risultati.append(misurazione)
    return risultati


def _esegui_punteggi_storici(
    selezione: set[str] | None, ripetizioni: int, solo_funzionale: bool
) -> list[dict[str, object]]:
    risultati: list[dict[str, object]] = []
    for scenario in _scenari_punteggi_storici():
        workload = _misura_punteggi_storici(
            scenario, ripetizioni, solo_funzionale
        )
        if selezione is not None:
            workload = [
                misura for misura in workload if misura["nome"] in selezione
            ]
        risultati.append(
            {
                "identificatore": scenario.identificatore,
                "cardinalita": scenario.cardinalita,
                "workload": workload,
            }
        )
    return risultati


def _calcola_bonus_contributi(
    scenario: ScenarioContributi,
) -> tuple[dict[int, int], str, int]:
    if hasattr(
        mersenne_backend.dominio.punteggio,
        "calcola_bonus_per_risposta_corretta_squadre",
    ):
        return (
            mersenne_backend.dominio.punteggio.calcola_bonus_per_risposta_corretta_squadre(
                scenario.configurazione, scenario.consegne, scenario.squadre
            ),
            "calcola_bonus_per_risposta_corretta_squadre",
            1,
        )
    return (
        {
            squadra.id: (
                mersenne_backend.dominio.punteggio.calcola_bonus_per_risposta_corretta(
                    scenario.configurazione,
                    scenario.consegne,
                    scenario.squadre,
                    squadra.id,
                )
            )
            for squadra in scenario.squadre
        },
        "calcola_bonus_per_risposta_corretta",
        len(scenario.squadre),
    )


def _calcola_contributi_scenario(
    scenario: ScenarioContributi,
) -> tuple[typing.Mapping[int, object], str, int]:
    risultati = mersenne_backend.dominio.punteggio.calcola_contributi_squadre(
        scenario.configurazione,
        scenario.consegne,
        scenario.squadre,
        scenario.valore_problema,
        scenario.jolly_per_squadra,
    )
    numero_attive = int(
        typing.cast("int", scenario.cardinalita["squadre_attive"])
    )
    if hasattr(
        mersenne_backend.dominio.punteggio,
        "calcola_bonus_per_risposta_corretta_squadre",
    ):
        return risultati, "calcola_contributi_squadre", 1
    return risultati, "calcola_contributi_squadra_problema", numero_attive


def _misura_contributi(
    scenario: ScenarioContributi, ripetizioni: int, solo_funzionale: bool
) -> list[dict[str, object]]:
    risultati: list[dict[str, object]] = []
    operazioni: list[
        tuple[
            str, OperationSincrona, typing.Callable[[], tuple[object, str, int]]
        ]
    ] = [
        (
            "bonus_ordine_completo",
            lambda: _calcola_bonus_contributi(scenario)[0],
            lambda: _calcola_bonus_contributi(scenario),
        ),
        (
            "contributi_completi",
            lambda: _calcola_contributi_scenario(scenario)[0],
            lambda: _calcola_contributi_scenario(scenario),
        ),
        (
            "contributo_squadra_singola",
            lambda: (
                mersenne_backend.dominio.punteggio.calcola_contributi_squadra_problema(
                    scenario.configurazione,
                    scenario.consegne,
                    scenario.squadre,
                    scenario.squadra_richiesta_id,
                    scenario.valore_problema,
                    scenario.jolly_per_squadra.get(
                        scenario.squadra_richiesta_id
                    ),
                )
            ),
            lambda: (
                mersenne_backend.dominio.punteggio.calcola_contributi_squadra_problema(
                    scenario.configurazione,
                    scenario.consegne,
                    scenario.squadre,
                    scenario.squadra_richiesta_id,
                    scenario.valore_problema,
                    scenario.jolly_per_squadra.get(
                        scenario.squadra_richiesta_id
                    ),
                ),
                "calcola_contributi_squadra_problema",
                1,
            ),
        ),
    ]
    for nome, operazione, acquisisci in operazioni:
        risultato, funzione, invocazioni = acquisisci()
        conteggio_effettivo = _misura_sincrona_strumentata(
            operazione,
            (
                "calcola_bonus_per_risposta_corretta",
                "calcola_bonus_per_risposta_corretta_squadre",
                "calcola_contributi_squadra_problema",
                "calcola_contributi_squadre",
                "calcola_punteggi_risposte_corrette",
                "calcola_valore_problema_al_tempo",
                "calcola_contatori_problema",
                "calcola_contatori_per_squadra",
                "calcola_contributi_valore_problema",
                "calcola_incremento_temporale_problema",
            ),
        )
        misura: dict[str, object] = {
            "nome": nome,
            "funzionale": {"digest": _digest(risultato)},
            "numero_consegne_input": len(scenario.consegne),
            "strumentazione": conteggio_effettivo,
            "conteggi_teorici": {"funzioni": {funzione: invocazioni}},
        }
        if not solo_funzionale:
            misura["temporale"] = _misura_temporale_sincrona(
                operazione, ripetizioni, RIPETIZIONI_RISCALDAMENTO
            )
        risultati.append(misura)
    return risultati


def _esegui_contributi(
    selezione: set[str] | None, ripetizioni: int, solo_funzionale: bool
) -> list[dict[str, object]]:
    risultati: list[dict[str, object]] = []
    for scenario in _scenari_contributi():
        workload = _misura_contributi(scenario, ripetizioni, solo_funzionale)
        if selezione is not None:
            workload = [
                misura for misura in workload if misura["nome"] in selezione
            ]
        risultati.append(
            {
                "identificatore": scenario.identificatore,
                "cardinalita": scenario.cardinalita,
                "workload": workload,
            }
        )
    return risultati


def _calcola_superbonus_scenario(
    scenario: ScenarioSuperbonus,
) -> tuple[dict[int, int], str, int]:
    if hasattr(
        mersenne_backend.dominio.punteggio,
        "calcola_bonus_per_soluzione_completa_squadre",
    ):
        return (
            mersenne_backend.dominio.punteggio.calcola_bonus_per_soluzione_completa_squadre(
                scenario.configurazione,
                scenario.consegne_per_problema,
                scenario.squadre,
            ),
            "calcola_bonus_per_soluzione_completa_squadre",
            1,
        )
    return (
        {
            squadra.id: (
                mersenne_backend.dominio.punteggio.calcola_bonus_per_soluzione_completa(
                    scenario.configurazione,
                    scenario.consegne_per_problema,
                    scenario.squadre,
                    squadra.id,
                )
            )
            for squadra in scenario.squadre
        },
        "calcola_bonus_per_soluzione_completa",
        len(scenario.squadre),
    )


def _misura_temporale_sincrona(
    operazione: OperationSincrona, ripetizioni: int, warmup: int
) -> dict[str, object]:
    for _ in range(warmup):
        operazione()
    risultati: list[dict[str, float]] = []
    for _ in range(ripetizioni):
        inizio_reale = time.perf_counter()
        inizio_cpu = time.process_time()
        operazione()
        risultati.append(
            {
                "reale_secondi": time.perf_counter() - inizio_reale,
                "cpu_secondi": time.process_time() - inizio_cpu,
            }
        )
    reali = [risultato["reale_secondi"] for risultato in risultati]
    cpu = [risultato["cpu_secondi"] for risultato in risultati]
    return {
        "ripetizioni": risultati,
        "reale": {
            "mediana_secondi": statistics.median(reali),
            "minimo_secondi": min(reali),
            "massimo_secondi": max(reali),
            "dispersione_secondi": statistics.pstdev(reali),
        },
        "cpu": {
            "mediana_secondi": statistics.median(cpu),
            "minimo_secondi": min(cpu),
            "massimo_secondi": max(cpu),
            "dispersione_secondi": statistics.pstdev(cpu),
        },
    }


def _misura_superbonus(
    scenario: ScenarioSuperbonus, ripetizioni: int, solo_funzionale: bool
) -> dict[str, object]:
    def operazione() -> object:
        return _calcola_superbonus_scenario(scenario)[0]

    risultato, funzione, invocazioni = _calcola_superbonus_scenario(scenario)
    misurazione: dict[str, object] = {
        "nome": "superbonus_completo",
        "funzionale": {"digest": _digest(risultato)},
        "numero_consegne_input": int(
            typing.cast("int", scenario.cardinalita["consegne"])
        ),
        "strumentazione": {"query": {}, "funzioni": {funzione: invocazioni}},
    }
    if not solo_funzionale:
        misurazione["temporale"] = _misura_temporale_sincrona(
            operazione, ripetizioni, RIPETIZIONI_RISCALDAMENTO
        )
    return misurazione


def _esegui_superbonus(
    selezione: set[str] | None, ripetizioni: int, solo_funzionale: bool
) -> list[dict[str, object]]:
    risultati: list[dict[str, object]] = []
    for scenario in _scenari_superbonus():
        workload = _misura_superbonus(scenario, ripetizioni, solo_funzionale)
        if selezione is None or workload["nome"] in selezione:
            risultati.append(
                {
                    "identificatore": scenario.identificatore,
                    "cardinalita": scenario.cardinalita,
                    "workload": [workload],
                }
            )
    return risultati


def _versioni_dipendenze() -> dict[str, str]:
    risultato: dict[str, str] = {}
    for nome in ("fastapi", "httpx", "pydantic", "tortoise-orm", "aiosqlite"):
        try:
            risultato[nome] = importlib.metadata.version(nome)
        except importlib.metadata.PackageNotFoundError:
            risultato[nome] = "non installato"
    return risultato


def _informazioni_sorgente(
    commit: str | None, working_tree_modificato: str | None
) -> dict[str, object]:
    radice = pathlib.Path.cwd().parent
    if commit is None:
        try:
            commit = subprocess.run(
                ["git", "-C", str(radice), "rev-parse", "HEAD"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            commit = "non determinato"
    if working_tree_modificato is None:
        try:
            stato = subprocess.run(
                ["git", "-C", str(radice), "status", "--porcelain"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout
            working_tree_modificato = "si" if stato else "no"
        except (OSError, subprocess.CalledProcessError):
            working_tree_modificato = "non determinato"
    percorso_applicazione = (
        pathlib.Path(mersenne_backend.__file__).resolve().parent
    )
    percorso_runner = pathlib.Path(__file__).resolve()

    def digest_percorso(percorso: pathlib.Path) -> str:
        digest = hashlib.sha256()
        if percorso.is_file():
            file_da_leggere = [percorso]
            radice = percorso.parent
        else:
            file_da_leggere = sorted(percorso.rglob("*.py"))
            radice = percorso
        for file in file_da_leggere:
            digest.update(str(file.relative_to(radice)).encode("utf-8"))
            digest.update(file.read_bytes())
        return digest.hexdigest()

    return {
        "commit": commit,
        "working_tree_modificato": working_tree_modificato,
        "percorso_mersenne_backend": str(percorso_applicazione),
        "digest_sorgente_applicazione": digest_percorso(percorso_applicazione),
        "digest_sorgente_runner": digest_percorso(percorso_runner),
    }


async def _esegui_scenario(
    scenario: Scenario,
    selezione: set[str] | None,
    ripetizioni: int,
    ripetizioni_strumentate: int,
    limite_export: int,
    solo_funzionale: bool,
    solo_punti_extra: bool,
) -> dict[str, object]:
    risultati: list[dict[str, object]] = []
    if not solo_punti_extra:
        for nome, operazione in _workload(scenario).items():
            if selezione is not None and nome not in selezione:
                continue
            if (
                nome in {"export_completo", "export_incrementale"}
                and int(typing.cast("int", scenario.cardinalita["consegne"]))
                > limite_export
            ):
                risultati.append({"nome": nome, "saltato": "costo richiesto"})
                continue
            numero_ripetizioni = (
                3 if nome.startswith("export_") else ripetizioni
            )
            risultati.append(
                await _misura_workload(
                    nome,
                    operazione,
                    numero_ripetizioni,
                    ripetizioni_strumentate,
                    solo_funzionale,
                )
            )
    risultati_punti_extra: list[dict[str, object]] = []
    for nome_punto, punto in scenario.punti_extra.items():
        workload_punto: list[dict[str, object]] = []
        for nome, operazione in _workload_punto(scenario, punto).items():
            if selezione is not None and nome not in selezione:
                continue
            workload_punto.append(
                await _misura_workload(
                    f"{nome}_{nome_punto}",
                    operazione,
                    ripetizioni,
                    ripetizioni_strumentate,
                    solo_funzionale,
                )
            )
        risultati_punti_extra.append(
            {
                "nome": nome_punto,
                "punto": _serializza(punto),
                "workload": workload_punto,
            }
        )
    return {
        "identificatore": scenario.identificatore,
        "seed": scenario.seed,
        "riferimento_tempo": scenario.riferimento_tempo,
        "cardinalita": scenario.cardinalita,
        "punti": {
            "X": _serializza(scenario.punto_x),
            "Y": _serializza(scenario.punto_y),
            "extra": {
                nome: _serializza(punto)
                for nome, punto in scenario.punti_extra.items()
            },
        },
        "workload": risultati,
        "punti_extra": risultati_punti_extra,
    }


async def _esegui(
    scenario_nome: str,
    dimensione: int | None,
    selezione: set[str] | None,
    ripetizioni: int,
    ripetizioni_strumentate: int,
    limite_export: int,
    solo_funzionale: bool,
    solo_punti_extra: bool,
) -> dict[str, object]:
    await mersenne_backend.persistenza.database.inizializza_database(
        "sqlite://:memory:"
    )
    try:
        if scenario_nome in {"controllato", "realistica"}:
            if dimensione is None:
                raise ValueError(
                    "La dimensione manca per lo scenario controllato"
                )
            if scenario_nome == "realistica":
                scenario = await _crea_scenario_controllato(
                    dimensione, 36, 22, "realistica"
                )
            else:
                scenario = await _crea_scenario_controllato(dimensione)
        elif scenario_nome == "spareggio-risposte":
            scenario = await _crea_scenario_spareggio_risposte()
        elif scenario_nome == "strutturale":
            scenario = await _crea_scenario_strutturale()
        else:
            scenario = await _crea_scenario_ricco()
        return await _esegui_scenario(
            scenario,
            selezione,
            ripetizioni,
            ripetizioni_strumentate,
            limite_export,
            solo_funzionale,
            solo_punti_extra,
        )
    finally:
        await mersenne_backend.persistenza.database.chiudi_database()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=pathlib.Path, required=True)
    parser.add_argument(
        "--scenario",
        choices=(
            "controllato",
            "realistica",
            "ricco",
            "strutturale",
            "spareggio-risposte",
            "superbonus",
            "contributi",
            "punteggi-storici",
        ),
        default="controllato",
    )
    parser.add_argument(
        "--sizes", type=int, nargs="+", default=[20, 80, 200, 750]
    )
    parser.add_argument("--workload", action="append")
    parser.add_argument("--ripetizioni", type=int, default=5)
    parser.add_argument("--ripetizioni-strumentate", type=int, default=2)
    parser.add_argument("--limite-export", type=int, default=200)
    parser.add_argument("--solo-funzionale", action="store_true")
    parser.add_argument("--solo-punti-extra", action="store_true")
    parser.add_argument("--commit")
    parser.add_argument(
        "--working-tree-modificato", choices=("si", "no", "non determinato")
    )
    return parser


def main() -> None:
    """Esegue i workload e scrive risultati strutturati."""
    argomenti = _parser().parse_args()
    selezione = None if argomenti.workload is None else set(argomenti.workload)
    scenari: list[dict[str, object]] = []
    if argomenti.scenario == "contributi":
        scenari = _esegui_contributi(
            selezione, argomenti.ripetizioni, argomenti.solo_funzionale
        )
    elif argomenti.scenario == "superbonus":
        scenari = _esegui_superbonus(
            selezione, argomenti.ripetizioni, argomenti.solo_funzionale
        )
    elif argomenti.scenario == "punteggi-storici":
        scenari = _esegui_punteggi_storici(
            selezione, argomenti.ripetizioni, argomenti.solo_funzionale
        )
    elif argomenti.scenario in {"ricco", "strutturale", "spareggio-risposte"}:
        scenari.append(
            asyncio.run(
                _esegui(
                    argomenti.scenario,
                    None,
                    selezione,
                    argomenti.ripetizioni,
                    argomenti.ripetizioni_strumentate,
                    argomenti.limite_export,
                    argomenti.solo_funzionale,
                    argomenti.solo_punti_extra,
                )
            )
        )
    else:
        for dimensione in argomenti.sizes:
            scenari.append(
                asyncio.run(
                    _esegui(
                        argomenti.scenario,
                        dimensione,
                        selezione,
                        argomenti.ripetizioni,
                        argomenti.ripetizioni_strumentate,
                        argomenti.limite_export,
                        argomenti.solo_funzionale,
                        argomenti.solo_punti_extra,
                    )
                )
            )
    risultati = {
        "runner": {
            "versione": RUNNER_VERSION,
            "sorgente": _informazioni_sorgente(
                argomenti.commit, argomenti.working_tree_modificato
            ),
            "python": sys.version,
            "dipendenze": _versioni_dipendenze(),
            "sistema": platform.platform(),
            "processore": (
                platform.processor()
                or platform.uname().processor
                or platform.machine()
                or "non determinato"
            ),
            "database": "sqlite://:memory:",
            "ripetizioni": argomenti.ripetizioni,
            "ripetizioni_strumentate": argomenti.ripetizioni_strumentate,
            "riscaldamento": RIPETIZIONI_RISCALDAMENTO,
            "ripetizioni_export": 3,
            "limite_export": argomenti.limite_export,
            "solo_funzionale": argomenti.solo_funzionale,
            "solo_punti_extra": argomenti.solo_punti_extra,
        },
        "scenari": scenari,
    }
    argomenti.output.parent.mkdir(parents=True, exist_ok=True)
    argomenti.output.write_text(
        json.dumps(risultati, indent=2, sort_keys=True), encoding="utf-8"
    )
    sys.stdout.write(json.dumps(risultati, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
