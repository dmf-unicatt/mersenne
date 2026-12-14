# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Testa il rifiuto degli import nella forma from-import."""

import typing

import pytest

if typing.TYPE_CHECKING:
    import collections.abc
    import pathlib
    import subprocess


@pytest.mark.parametrize(
    ("sorgente", "atteso"),
    [
        ("import mersenne_backend.dominio.punteggio\n", 0),
        ("from mersenne_backend.dominio import punteggio\n", 1),
        ("from typing import TYPE_CHECKING\n", 1),
        ("from .modulo import funzione\n", 1),
    ],
)
def test_entry_import_from(
    sorgente: str,
    atteso: int,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Accetta import assoluti e diagnostica ogni forma from-import."""
    percorso = tmp_path / "modulo.py"
    percorso.write_text(sorgente, encoding="utf-8")
    risultato = esegui_script("verifica-import-from.py", str(percorso))
    assert risultato.returncode == atteso
    if atteso:
        assert "import 'from ... import ...' vietato" in risultato.stdout
        assert ":1:" in risultato.stdout


def test_entry_controlla_tutti_i_file_ricevuti(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Non perde una violazione quando un altro file è conforme."""
    conforme = tmp_path / "conforme.py"
    non_conforme = tmp_path / "non_conforme.py"
    conforme.write_text("import json\n", encoding="utf-8")
    non_conforme.write_text("from json import loads\n", encoding="utf-8")
    risultato = esegui_script(
        "verifica-import-from.py", str(conforme), str(non_conforme)
    )
    assert risultato.returncode == 1
    assert "non_conforme.py:1" in risultato.stdout
