# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Rifiuta alias locali per moduli o classi del backend."""

import ast
import pathlib
import sys


def valore_senza_attesa(valore: ast.expr) -> ast.expr:
    """Rimuove un'attesa prima di analizzare il valore assegnato."""
    return valore.value if isinstance(valore, ast.Await) else valore


def main(percorso: str) -> int:
    """Controlla un file Python e restituisce il codice di errore necessario."""
    file = pathlib.Path(percorso)
    albero = ast.parse(file.read_text(encoding="utf-8"), str(file))
    errori: list[str] = []
    for nodo in ast.walk(albero):
        if not isinstance(nodo, (ast.Assign, ast.AnnAssign)):
            continue
        obiettivi = nodo.targets if isinstance(nodo, ast.Assign) else [nodo.target]
        valore = valore_senza_attesa(nodo.value)
        if isinstance(valore, ast.Call):
            continue
        for obiettivo in obiettivi:
            if isinstance(obiettivo, ast.Name) and obiettivo.id.startswith(
                ("modello_", "modulo_")
            ):
                errori.append(
                    f"{file}:{nodo.lineno}: alias locale di modulo o classe "
                    f"non consentito: {obiettivo.id}"
                )
    for errore in errori:
        print(errore)
    return 1 if errori else 0


if __name__ == "__main__":
    sys.exit(max((main(percorso) for percorso in sys.argv[1:]), default=0))
