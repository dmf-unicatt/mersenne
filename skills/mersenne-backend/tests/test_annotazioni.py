# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica le regole sulle annotazioni statiche."""

import typing

import pytest

if typing.TYPE_CHECKING:
    import collections.abc
    import pathlib
    import subprocess


@pytest.mark.parametrize(
    ("nome", "sorgente", "atteso", "diagnostica"),
    [
        ("modulo.py", "valore: int = 1\n", 0, ""),
        (
            "modulo.py",
            'def calcola(valore: "int") -> int:\n    return 1\n',
            1,
            "annotazione tra virgolette",
        ),
        (
            "modulo.py",
            "from __future__ import annotations\n",
            1,
            "future import annotations",
        ),
        ("testo.txt", "def sintassi non valida(:\n", 0, ""),
    ],
)
def test_entry_annotazioni(
    nome: str,
    sorgente: str,
    atteso: int,
    diagnostica: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Rifiuta annotazioni testuali e future import; ignora file non Python."""
    percorso = tmp_path / nome
    percorso.write_text(sorgente, encoding="utf-8")
    risultato = esegui_script("verifica-annotazioni.py", str(percorso))
    assert risultato.returncode == atteso
    if diagnostica:
        assert diagnostica in risultato.stdout


@pytest.mark.parametrize(
    ("sorgente", "riga"),
    [
        ('def f(valore: "int") -> int:\n    return 1\n', 1),
        ('valore: "int" = 1\n', 1),
    ],
)
def test_annotazioni_quoted_identificano_la_riga(
    sorgente: str,
    riga: int,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """La diagnostica individua la riga dell'annotazione non conforme."""
    percorso = tmp_path / "modulo.py"
    percorso.write_text(sorgente, encoding="utf-8")
    risultato = esegui_script("verifica-annotazioni.py", str(percorso))
    assert risultato.returncode == 1
    assert f":{riga}: annotazione tra virgolette" in risultato.stdout


@pytest.mark.parametrize(
    "soppressione",
    [
        "# noqa: UP037",
        "# noqa: TC002",
        "# noqa: TC004",
        "# noqa: E501, UP037, TC002",
        "# noqa",
        "# noqa: TC",
        "# noqa: ANN",
    ],
)
def test_soppressioni_non_aggirano_le_convenzioni_annotazioni(
    soppressione: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Rifiuta soppressioni specifiche, multiple e generiche."""
    percorso = tmp_path / "modulo.py"
    percorso.write_text(f"valore: int = 1  {soppressione}\n", encoding="utf-8")
    risultato = esegui_script("verifica-annotazioni.py", str(percorso))
    assert risultato.returncode == 1
    assert (
        "soppressione Ruff delle annotazioni non consentita" in risultato.stdout
    )
