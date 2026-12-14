#!/usr/bin/env python3
# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Rifiuta virgolette e future import nelle annotazioni Python."""

import ast
import pathlib
import sys


def _annotazioni(percorso: pathlib.Path) -> list[ast.expr]:
    """Restituisce le annotazioni dichiarate nel file."""
    albero = ast.parse(percorso.read_text(encoding="utf-8"), str(percorso))
    annotazioni: list[ast.expr] = []
    for nodo in ast.walk(albero):
        if isinstance(nodo, (ast.AnnAssign, ast.arg)) and nodo.annotation:
            annotazioni.append(nodo.annotation)
        elif isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
            nodo.returns is not None
        ):
            annotazioni.append(nodo.returns)
    return annotazioni


def main() -> int:
    """Controlla i file Python ricevuti da prek."""
    errore = False
    for nome in sys.argv[1:]:
        percorso = pathlib.Path(nome)
        if percorso.suffix != ".py":
            continue
        testo = percorso.read_text(encoding="utf-8")
        albero = ast.parse(testo, str(percorso))
        if any(
            isinstance(nodo, ast.ImportFrom)
            and nodo.module == "__future__"
            and any(alias.name == "annotations" for alias in nodo.names)
            for nodo in albero.body
        ):
            print(  # noqa: T201
                f"{percorso}: future import annotations non consentito"
            )
            errore = True
        for annotazione in _annotazioni(percorso):
            if isinstance(annotazione, ast.Constant) and isinstance(
                annotazione.value, str
            ):
                print(  # noqa: T201
                    f"{percorso}:{annotazione.lineno}:"
                    " annotazione tra virgolette non consentita"
                )
                errore = True
    return int(errore)


if __name__ == "__main__":
    raise SystemExit(main())
