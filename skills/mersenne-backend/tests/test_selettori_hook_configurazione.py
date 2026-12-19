# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica la selezione degli hook per file Python e configurazioni."""

import pathlib
import subprocess
import sys

import pytest

RADICE = pathlib.Path(__file__).resolve().parents[3]
PREK = pathlib.Path(sys.prefix) / "bin" / "prek"

RUFF_FILE = "Verifica Ruff sul codice Python"
RUFF_FORMAT_FILE = "Formatta il codice Python con Ruff"
TY_FILE = "Verifica i tipi del codice Python con Ty"
RUFF_CONFIG = "Esegui Ruff check globale dopo modifiche alla configurazione"
RUFF_FORMAT_CONFIG = (
    "Verifica il formatter Ruff globale dopo modifiche alla configurazione"
)
TY_CONFIG = (
    "Verifica Ty sull'intero codice Python dopo modifiche alla configurazione"
)
PREK_CONFIG = "Valida prek.toml dopo modifiche alla configurazione degli hook"

HOOK_PYTHON = (RUFF_FILE, RUFF_FORMAT_FILE, TY_FILE)
HOOK_CONFIG = (RUFF_CONFIG, RUFF_FORMAT_CONFIG, TY_CONFIG)
HOOK_INTERESSATI = frozenset((*HOOK_PYTHON, *HOOK_CONFIG, PREK_CONFIG))


@pytest.mark.parametrize(
    ("caso", "percorsi", "tutti_i_file", "attesi"),
    [
        (
            "sorgente applicativo",
            ("backend/src/mersenne_backend/api/gara.py",),
            False,
            (*HOOK_PYTHON,),
        ),
        (
            "test applicativo",
            ("backend/tests/base/test_main.py",),
            False,
            (*HOOK_PYTHON,),
        ),
        (
            "script skill",
            ("skills/mersenne-backend/verifica-annotazioni.py",),
            False,
            (*HOOK_PYTHON,),
        ),
        (
            "test strumenti",
            ("skills/mersenne-backend/tests/test_annotazioni.py",),
            False,
            (*HOOK_PYTHON,),
        ),
        (
            "configurazione Ruff radice",
            ("pyproject.toml",),
            False,
            (*HOOK_CONFIG,),
        ),
        (
            "configurazione Ruff backend",
            ("backend/pyproject.toml",),
            False,
            (*HOOK_CONFIG,),
        ),
        ("configurazione Prek", ("prek.toml",), False, (PREK_CONFIG,)),
        (
            "configurazione e Python",
            (
                "pyproject.toml",
                "skills/mersenne-backend/tests/test_annotazioni.py",
            ),
            False,
            (*HOOK_CONFIG, *HOOK_PYTHON),
        ),
        (
            "documentazione non pertinente",
            ("docs/inventario-funzionalita-migrazione.md",),
            False,
            (),
        ),
        ("tutti i file", (), True, (*HOOK_CONFIG, *HOOK_PYTHON, PREK_CONFIG)),
    ],
)
def test_seleziona_hook_per_file_e_configurazione(
    caso: str,
    percorsi: tuple[str, ...],
    tutti_i_file: bool,
    attesi: tuple[str, ...],
) -> None:
    """La selezione Prek segue il perimetro effettivo delle modifiche."""
    assert PREK.is_file(), f"Prek del venv ufficiale non trovato: {PREK}"
    for percorso in percorsi:
        assert (RADICE / percorso).is_file(), (
            f"File di prova mancante: {percorso}"
        )

    comando = [
        str(PREK),
        "run",
        "--config",
        str(RADICE / "prek.toml"),
        "--dry-run",
        "--no-progress",
    ]
    if tutti_i_file:
        comando.append("--all-files")
    else:
        comando.extend(("--files", *percorsi))

    risultato = subprocess.run(
        comando, cwd=RADICE, capture_output=True, check=False, text=True
    )
    output = risultato.stdout + risultato.stderr
    assert risultato.returncode == 0, f"{caso}: {output}"

    selezionati = {
        riga.split("Dry Run", maxsplit=1)[0].strip().rstrip(".")
        for riga in output.splitlines()
        if "Dry Run" in riga
    }
    hook_selezionati = selezionati.intersection(HOOK_INTERESSATI)
    assert hook_selezionati == set(attesi), (
        f"{caso}: insieme di hook inatteso; "
        f"attesi={sorted(attesi)}, selezionati={sorted(hook_selezionati)}\n"
        f"{output}"
    )
