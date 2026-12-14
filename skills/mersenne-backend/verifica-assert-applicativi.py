# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Rifiuta istruzioni assert nel codice applicativo."""

import ast
import pathlib
import sys


def controlla_file(percorso: pathlib.Path) -> list[str]:
    """Restituisce gli assert vietati presenti in un file applicativo."""
    albero = ast.parse(percorso.read_text(encoding="utf-8"), str(percorso))
    return [
        (
            f"{percorso}:{nodo.lineno}: "
            "istruzione assert vietata nel codice applicativo"
        )
        for nodo in ast.walk(albero)
        if isinstance(nodo, ast.Assert)
    ]


def main() -> int:
    """Controlla i file ricevuti da prek."""
    errori = []
    for nome in sys.argv[1:]:
        errori.extend(controlla_file(pathlib.Path(nome)))
    if errori:
        print("\n".join(errori))  # noqa: T201
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
