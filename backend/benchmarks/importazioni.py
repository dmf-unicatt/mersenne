# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Benchmark isolati dell'importazione dei journal."""

import argparse
import asyncio
import contextlib
import dataclasses
import datetime as dt
import hashlib
import json
import pathlib
import platform
import statistics
import sys
import time
import types
import typing
import unittest.mock

import benchmarks.proiezioni
import mersenne_backend
import mersenne_backend.dominio.punto_gara
import mersenne_backend.io.esportazione_journal
import mersenne_backend.io.esportazione_json
import mersenne_backend.io.importazione_journal
import mersenne_backend.io.json
import mersenne_backend.persistenza.database
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.utente


@dataclasses.dataclass(frozen=True)
class Misurazione:
    """Una singola importazione, con o senza strumentazione."""

    tempo_reale: float
    tempo_cpu: float
    digest: str | None
    digest_completo: str | None
    journal_digest: str | None
    journal_righe: int | None
    conteggio: dict[str, object] | None


RIFERIMENTO_IMPORTAZIONE = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)


def _digest(valore: object) -> str:
    valore = _normalizza_digest(valore)
    serializzato = json.dumps(
        valore, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(serializzato).hexdigest()


def _digest_completo(valore: object) -> str:
    serializzato = json.dumps(
        _normalizza_digest_completo(valore),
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


def _normalizza_digest_completo(valore: object) -> object:
    if isinstance(valore, dict):
        return {
            chiave: _normalizza_digest_completo(elemento)
            for chiave, elemento in valore.items()
            if chiave != "esportato_il"
        }
    if isinstance(valore, list):
        return [_normalizza_digest_completo(elemento) for elemento in valore]
    if isinstance(valore, tuple):
        return tuple(
            _normalizza_digest_completo(elemento) for elemento in valore
        )
    return valore


def _dati_runner(
    commit: str | None, modalita_campagna: str
) -> dict[str, object]:
    return {
        "versione": "2",
        "runner_digest": _digest(
            pathlib.Path(__file__).read_bytes().decode("utf-8")
        ),
        "sorgente": benchmarks.proiezioni._informazioni_sorgente(commit, "si"),
        "python": sys.version,
        "sistema": platform.platform(),
        "processore": (
            platform.processor()
            or platform.uname().processor
            or platform.machine()
            or "non determinato"
        ),
        "database": "sqlite://:memory:",
        "riferimento_temporale": RIFERIMENTO_IMPORTAZIONE.isoformat(),
        "normalizzazione_digest": ["esportato_il"],
        "modalita_campagna": modalita_campagna,
        "dipendenze": benchmarks.proiezioni._versioni_dipendenze(),
    }


class _OrologioDeterministico:
    @classmethod
    def now(cls, tz: dt.tzinfo | None = None) -> dt.datetime:
        del tz
        return RIFERIMENTO_IMPORTAZIONE


@contextlib.contextmanager
def _riferimento_temporale_deterministico() -> typing.Generator[None]:
    with unittest.mock.patch.object(
        mersenne_backend.io.importazione_journal,
        "dt",
        typing.cast(
            "types.ModuleType",
            types.SimpleNamespace(
                UTC=dt.UTC,
                datetime=_OrologioDeterministico,
                timedelta=dt.timedelta,
            ),
        ),
    ):
        yield


def _punto_finale_sorgente(
    testo: str, tipo: str, modalita_temporale: str
) -> mersenne_backend.dominio.punto_gara.PuntoGara:
    if tipo == "legacy":
        analisi = mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo(  # noqa: E501
            testo,
            "Benchmark journal legacy",
            riferimento_temporale=RIFERIMENTO_IMPORTAZIONE,
            modalita_temporale=modalita_temporale,
        )
        punto = analisi.documento.documento.punto_finale
    else:
        documento = (
            mersenne_backend.io.importazione_journal.analizza_journal_esteso(
                testo,
                "Benchmark journal esteso",
                riferimento_temporale=RIFERIMENTO_IMPORTAZIONE,
            )
        )
        if not isinstance(
            documento, mersenne_backend.io.json.DocumentoJsonSorgente
        ):
            raise ValueError("Il benchmark richiede un journal completo")
        punto = documento.documento.punto_finale
    return mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=punto.sequenza, tempo=punto.tempo
    )


async def _importa(
    testo: str,
    tipo: str,
    strumentazione: object | None,
    modalita_temporale: str,
) -> mersenne_backend.persistenza.gara.Gara:
    del strumentazione
    if tipo == "legacy":
        return typing.cast(
            "mersenne_backend.persistenza.gara.Gara",
            await (
                mersenne_backend.io.importazione_journal.importa_journal_legacy_completo
            )(
                testo,
                1,
                "Benchmark journal legacy",
                modalita_temporale=modalita_temporale,
            ),
        )
    return typing.cast(
        "mersenne_backend.persistenza.gara.Gara",
        await (
            mersenne_backend.io.importazione_journal.importa_journal_esteso_completo
        )(testo, 1, "Benchmark journal esteso"),
    )


async def _esegui(
    testo: str,
    tipo: str,
    strumentata: bool,
    modalita_temporale: str,
    esporta: bool = True,
    strumentazione_durante_export: bool = False,
) -> Misurazione:
    punto_finale = _punto_finale_sorgente(testo, tipo, modalita_temporale)
    await mersenne_backend.persistenza.database.inizializza_database(
        "sqlite://:memory:"
    )
    try:
        await mersenne_backend.persistenza.utente.Utente.create(
            id=1,
            nome_utente="benchmark",
            hash_password="benchmark",
            ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
        )
        conteggio = benchmarks.proiezioni._Conteggio()
        strumentazione: object | None = None
        if strumentata:
            strumentazione = benchmarks.proiezioni._Strumentazione(conteggio)
            strumentazione.wrap_async(
                mersenne_backend.io.esportazione_json,
                "esporta_json_completo",
                "documento_arricchito",
            )
            if hasattr(
                mersenne_backend.io.esportazione_json,
                "_esporta_json_sorgente_completo",
            ):
                strumentazione.wrap_async(
                    mersenne_backend.io.esportazione_json,
                    "_esporta_json_sorgente_completo",
                    "documento_sorgente",
                )
            strumentazione.wrap_async(
                mersenne_backend.io.esportazione_json,
                "_costruisci_documento",
                "ricostruzione_autorevole",
            )
            strumentazione.wrap_async(
                mersenne_backend.io.esportazione_json, "_viste", "_viste"
            )
            if hasattr(
                mersenne_backend.io.esportazione_journal,
                "_esporta_journal_legacy_da_documento",
            ):
                strumentazione.wrap_async(
                    mersenne_backend.io.esportazione_journal,
                    "_esporta_journal_legacy_da_documento",
                    "journal_legacy",
                )
            else:
                strumentazione.wrap_async(
                    mersenne_backend.io.esportazione_journal,
                    "esporta_journal_legacy_completo",
                    "journal_legacy_pubblico",
                )
            if hasattr(
                mersenne_backend.io.esportazione_journal,
                "_esporta_journal_esteso_da_documento",
            ):
                strumentazione.wrap_sync(
                    mersenne_backend.io.esportazione_journal,
                    "_esporta_journal_esteso_da_documento",
                    "journal_esteso",
                )
            else:
                strumentazione.wrap_async(
                    mersenne_backend.io.esportazione_journal,
                    "esporta_journal_esteso_completo",
                    "journal_esteso_pubblico",
                )
            strumentazione.__enter__()
        try:
            inizio_reale = time.perf_counter()
            inizio_cpu = time.process_time()
            with _riferimento_temporale_deterministico():
                gara = await _importa(testo, tipo, None, modalita_temporale)
            tempo_reale = time.perf_counter() - inizio_reale
            tempo_cpu = time.process_time() - inizio_cpu
            if strumentazione is not None and not strumentazione_durante_export:
                strumentazione.__exit__(None, None, None)
                strumentazione = None
            if not esporta:
                dati_conteggio: dict[str, object] | None = None
                if strumentata:
                    dati_conteggio = {
                        "query": conteggio.query,
                        "query_metodi": conteggio.query_metodi,
                        "query_famiglie": conteggio.query_famiglie,
                        "operazioni_sql_intercettate": conteggio.operazioni_sql,
                        "scritture_sql_intercettate": conteggio.scritture_sql,
                        "funzioni": conteggio.funzioni,
                    }
                return Misurazione(
                    tempo_reale,
                    tempo_cpu,
                    None,
                    None,
                    None,
                    None,
                    dati_conteggio,
                )
            documento = await (
                mersenne_backend.io.esportazione_json.esporta_json_completo(
                    gara.id, punto_finale
                )
            )
            documento_dati = documento.model_dump(mode="json")
            digest = _digest(documento_dati)
            digest_completo = _digest_completo(documento_dati)
            if tipo == "legacy":
                journal = await (
                    mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
                )(gara.id, punto_finale)
            else:
                journal = await (
                    mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
                )(gara.id, punto_finale)
            journal_digest = hashlib.sha256(journal.encode("utf-8")).hexdigest()
            dati_conteggio = None
            if strumentata:
                dati_conteggio = {
                    "query": conteggio.query,
                    "query_metodi": conteggio.query_metodi,
                    "query_famiglie": conteggio.query_famiglie,
                    "operazioni_sql_intercettate": conteggio.operazioni_sql,
                    "scritture_sql_intercettate": conteggio.scritture_sql,
                    "funzioni": conteggio.funzioni,
                }
            return Misurazione(
                tempo_reale,
                tempo_cpu,
                digest,
                digest_completo,
                journal_digest,
                len(journal.splitlines()),
                dati_conteggio,
            )
        finally:
            if strumentazione is not None:
                strumentazione.__exit__(None, None, None)
    finally:
        await mersenne_backend.persistenza.database.chiudi_database()


def _statistiche(misure: list[Misurazione]) -> dict[str, object]:
    tempi_reali = [misura.tempo_reale for misura in misure]
    tempi_cpu = [misura.tempo_cpu for misura in misure]
    return {
        "tempo_reale": {
            "mediana": statistics.median(tempi_reali),
            "minimo": min(tempi_reali),
            "massimo": max(tempi_reali),
            "deviazione_standard": statistics.stdev(tempi_reali)
            if len(tempi_reali) > 1
            else 0.0,
        },
        "tempo_cpu": {
            "mediana": statistics.median(tempi_cpu),
            "minimo": min(tempi_cpu),
            "massimo": max(tempi_cpu),
            "deviazione_standard": statistics.stdev(tempi_cpu)
            if len(tempi_cpu) > 1
            else 0.0,
        },
    }


async def _esegui_workload(
    percorso: pathlib.Path,
    tipo: str,
    ripetizioni: int,
    warmup: int,
    modalita_temporale: str,
    modalita_campagna: str,
) -> dict[str, object]:
    testo = percorso.read_text(encoding="utf-8")
    if modalita_campagna == "separata":
        for _ in range(warmup):
            await _esegui(testo, tipo, False, modalita_temporale, esporta=False)
        misure = [
            await _esegui(testo, tipo, False, modalita_temporale, esporta=False)
            for _ in range(ripetizioni)
        ]
        verifica_funzionale = await _esegui(
            testo,
            tipo,
            True,
            modalita_temporale,
            strumentazione_durante_export=True,
        )
        strumentata = await _esegui(
            testo, tipo, True, modalita_temporale, esporta=False
        )
    else:
        for _ in range(warmup):
            await _esegui(testo, tipo, False, modalita_temporale)
        misure = [
            await _esegui(testo, tipo, False, modalita_temporale)
            for _ in range(ripetizioni)
        ]
        verifica_funzionale = None
        strumentata = await _esegui(testo, tipo, True, modalita_temporale)
    return {
        "tipo": tipo,
        "sorgente": str(percorso),
        "digest_sorgente": _digest(testo),
        "ripetizioni": ripetizioni,
        "riscaldamento": warmup,
        "modalita_campagna": modalita_campagna,
        "statistiche": _statistiche(misure),
        "misurazioni": [dataclasses.asdict(misura) for misura in misure],
        "digest_funzionali": [verifica_funzionale.digest]
        if verifica_funzionale is not None
        else sorted(
            misura.digest for misura in misure if misura.digest is not None
        ),
        "digest_journal": [verifica_funzionale.journal_digest]
        if verifica_funzionale is not None
        else sorted(
            misura.journal_digest
            for misura in misure
            if misura.journal_digest is not None
        ),
        "righe_journal": [verifica_funzionale.journal_righe]
        if verifica_funzionale is not None
        else sorted(
            misura.journal_righe
            for misura in misure
            if misura.journal_righe is not None
        ),
        "strumentazione": dataclasses.asdict(strumentata),
        "verifica_funzionale": (
            dataclasses.asdict(verifica_funzionale)
            if verifica_funzionale is not None
            else None
        ),
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=pathlib.Path, required=True)
    parser.add_argument("--source", type=pathlib.Path, required=True)
    parser.add_argument("--tipo", choices=("legacy", "esteso"), required=True)
    parser.add_argument("--ripetizioni", type=int, default=3)
    parser.add_argument("--riscaldamento", type=int, default=1)
    parser.add_argument(
        "--modalita-temporale",
        choices=("mersenne", "storica"),
        default="mersenne",
    )
    parser.add_argument(
        "--modalita-campagna",
        choices=("completa", "separata"),
        default="completa",
    )
    parser.add_argument("--commit")
    return parser


def main() -> None:
    """Esegue un benchmark di importazione e salva il risultato JSON."""
    argomenti = _parser().parse_args()
    risultati = {
        "runner": _dati_runner(argomenti.commit, argomenti.modalita_campagna),
        "workload": asyncio.run(
            _esegui_workload(
                argomenti.source,
                argomenti.tipo,
                argomenti.ripetizioni,
                argomenti.riscaldamento,
                argomenti.modalita_temporale,
                argomenti.modalita_campagna,
            )
        ),
    }
    argomenti.output.write_text(
        json.dumps(risultati, indent=2, sort_keys=True), encoding="utf-8"
    )
    sys.stdout.write(json.dumps(risultati, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
