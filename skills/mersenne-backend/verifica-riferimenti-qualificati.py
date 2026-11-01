# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Rifiuta alias locali per riferimenti qualificati a moduli o classi."""

import ast
import pathlib
import sys


def valore_senza_attesa(valore: ast.expr) -> ast.expr:
    """Rimuove un'attesa prima di analizzare il valore assegnato."""
    return valore.value if isinstance(valore, ast.Await) else valore


def radice_espressione(espressione: ast.expr) -> str | None:
    """Restituisce il nome radice di un riferimento qualificato."""
    while isinstance(espressione, ast.Attribute):
        espressione = espressione.value
    return espressione.id if isinstance(espressione, ast.Name) else None


def main(percorso: str) -> int:
    """Controlla un file Python e restituisce il codice di errore necessario."""
    file = pathlib.Path(percorso)
    righe = file.read_text(encoding="utf-8").splitlines()
    albero = ast.parse("\n".join(righe), str(file))
    radici_importate = {
        alias.asname or alias.name.split(".")[0]
        for nodo in albero.body
        if isinstance(nodo, ast.Import)
        for alias in nodo.names
    }
    errori: list[str] = []
    for nodo in ast.walk(albero):
        if not isinstance(nodo, ast.Assign):
            continue
        obiettivi = nodo.targets
        valore = valore_senza_attesa(nodo.value)
        if isinstance(valore, ast.Call):
            continue
        radice = radice_espressione(valore)
        riferimento_qualificato = radice in radici_importate
        for obiettivo in obiettivi:
            if not isinstance(obiettivo, ast.Name):
                continue
            riga_precedente = (
                righe[nodo.lineno - 2] if nodo.lineno > 1 else ""
            )
            consentito = (
                "alias-riferimento-qualificato-consentito" in riga_precedente
            )
            if riferimento_qualificato and not consentito:
                errori.append(
                    f"{file}:{nodo.lineno}: alias locale di riferimento qualificato "
                    f"non consentito: {obiettivo.id}"
                )
    for errore in errori:
        print(errore)
    return 1 if errori else 0


if __name__ == "__main__":
    sys.exit(max((main(percorso) for percorso in sys.argv[1:]), default=0))
