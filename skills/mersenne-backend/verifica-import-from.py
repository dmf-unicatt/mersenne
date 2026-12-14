# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Rifiuta gli import Python nella forma ``from ... import ...``."""

import ast
import pathlib
import sys


def controlla_file(percorso: pathlib.Path) -> list[str]:
    """Restituisce gli import vietati presenti nel file."""
    albero = ast.parse(percorso.read_text(encoding="utf-8"), str(percorso))
    return [
        f"{percorso}:{nodo.lineno}: import 'from ... import ...' vietato"
        for nodo in ast.walk(albero)
        if isinstance(nodo, ast.ImportFrom)
    ]


def main() -> int:
    """Controlla i file Python ricevuti da prek."""
    errori = []
    for nome in sys.argv[1:]:
        errori.extend(controlla_file(pathlib.Path(nome)))
    if errori:
        print("\n".join(errori))  # noqa: T201
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
