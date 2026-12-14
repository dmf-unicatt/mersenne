# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica i limiti di accesso ai campi originari revisionabili."""

import typing

import pytest

if typing.TYPE_CHECKING:
    import collections.abc
    import pathlib
    import subprocess

FAMIGLIE = [
    ("Gara", "persistenza.gara.Gara", "durata_secondi", "RevisioneGara"),
    ("Problema", "persistenza.problema.Problema", "num", "RevisioneProblema"),
    ("Squadra", "persistenza.squadra.Squadra", "nome", "RevisioneSquadra"),
    (
        "Consegna",
        "persistenza.consegna.Consegna",
        "corretta",
        "RevisioneConsegna",
    ),
    ("Jolly", "persistenza.jolly.Jolly", "problema_id", "RevisioneJolly"),
    (
        "BonusManuale",
        "persistenza.bonus_manuale.BonusManuale",
        "punti",
        "RevisioneBonusManuale",
    ),
]


def scrivi(percorso: pathlib.Path, sorgente: str) -> pathlib.Path:
    """Scrive un modulo temporaneo nella cartella richiesta dal caso."""
    percorso.parent.mkdir(parents=True, exist_ok=True)
    percorso.write_text(sorgente, encoding="utf-8")
    return percorso


@pytest.mark.parametrize("modello,annotazione,campo,_revisione", FAMIGLIE)
def test_accesso_originario_fuori_proiezione_rifiutato(
    modello: str,
    annotazione: str,
    campo: str,
    _revisione: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Il controllo copre campi revisionabili delle sei famiglie."""
    percorso = scrivi(
        tmp_path / "lettura.py",
        f"def leggi(oggetto: {annotazione}):\n    return oggetto.{campo}\n",
    )
    risultato = esegui_script(
        "verifica-accessi-parametri-originari.py", str(percorso)
    )
    assert risultato.returncode == 1
    assert f"{modello}.{campo}" in risultato.stdout
    assert "fuori dalla proiezione" in risultato.stdout


@pytest.mark.parametrize("modello,annotazione,campo,_revisione", FAMIGLIE[:3])
def test_accessi_ammessi_nelle_proiezioni_di_parametri(
    modello: str,
    annotazione: str,
    campo: str,
    _revisione: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Consente i campi configurati nelle tre proiezioni di parametri."""
    percorso_file = f"{modello.lower()}.py"
    nome_funzione = f"proietta_{modello.lower()}"
    percorso = scrivi(
        tmp_path / percorso_file,
        f"def {nome_funzione}(oggetto: {annotazione}):\n"
        f"    return oggetto.{campo}\n",
    )
    risultato = esegui_script(
        "verifica-accessi-parametri-originari.py", str(percorso)
    )
    assert risultato.returncode == 0, risultato.stdout + risultato.stderr


@pytest.mark.parametrize("_modello,annotazione,campo,revisione", FAMIGLIE[3:])
def test_accessi_ammessi_nelle_proiezioni_operazioni(
    _modello: str,
    annotazione: str,
    campo: str,
    revisione: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """La revisione della stessa famiglia identifica il contesto proiettato."""
    percorso = scrivi(
        tmp_path / "proiezione_operativa.py",
        f"def proietta(oggetto: {annotazione}, revisione: {revisione}):\n"
        f"    return oggetto.{campo}\n",
    )
    risultato = esegui_script(
        "verifica-accessi-parametri-originari.py", str(percorso)
    )
    assert risultato.returncode == 0, risultato.stdout + risultato.stderr


def test_accesso_api_autorizzato_solo_con_commento_immediato(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Applica la specifica eccezione testuale usata nei test API."""
    percorso = scrivi(
        tmp_path / "api" / "test_gara.py",
        "def verifica(gara: persistenza.gara.Gara):\n"
        "    # accesso-parametro-originario-consentito\n"
        "    return gara.durata_secondi\n",
    )
    risultato = esegui_script(
        "verifica-accessi-parametri-originari.py", str(percorso)
    )
    assert risultato.returncode == 0, risultato.stdout + risultato.stderr


def test_accesso_api_senza_commento_autorizzativo_rifiutato(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Non concede l'eccezione API in assenza del commento previsto."""
    percorso = scrivi(
        tmp_path / "api" / "test_gara.py",
        "def verifica(gara: persistenza.gara.Gara):\n"
        "    return gara.durata_secondi\n",
    )
    risultato = esegui_script(
        "verifica-accessi-parametri-originari.py", str(percorso)
    )
    assert risultato.returncode == 1
    assert "Gara.durata_secondi" in risultato.stdout


def test_istanza_creata_nel_flusso_corrente_e_ammessa(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Non tratta come parametri originari i campi di una nuova istanza."""
    percorso = scrivi(
        tmp_path / "creazione.py",
        "async def crea():\n"
        "    gara = await persistenza.gara.Gara.create()\n"
        "    return gara.durata_secondi\n",
    )
    risultato = esegui_script(
        "verifica-accessi-parametri-originari.py", str(percorso)
    )
    assert risultato.returncode == 0, risultato.stdout + risultato.stderr
