# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica le regole sulle annotazioni statiche."""

import pytest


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
    nome, sorgente, atteso, diagnostica, esegui_script, tmp_path
):
    """Rifiuta annotazioni testuali e future import, ignorando file non Python."""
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
    sorgente, riga, esegui_script, tmp_path
):
    """La diagnostica individua la riga dell'annotazione non conforme."""
    percorso = tmp_path / "modulo.py"
    percorso.write_text(sorgente, encoding="utf-8")
    risultato = esegui_script("verifica-annotazioni.py", str(percorso))
    assert risultato.returncode == 1
    assert f":{riga}: annotazione tra virgolette" in risultato.stdout
