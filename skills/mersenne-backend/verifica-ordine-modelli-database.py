#!/usr/bin/env python3
# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT

"""Verifica l'ordine alfabetico dei modelli Tortoise."""

import ast
import pathlib
import sys

PERCORSO_DATABASE = pathlib.Path(
    "backend/src/mersenne_backend/persistenza/database.py"
)


def main() -> int:
    """Verifica che l'elenco dei modelli persistenti sia ordinato."""
    albero = ast.parse(PERCORSO_DATABASE.read_text(encoding="utf-8"))
    modelli: list[str] | None = None

    for nodo in ast.walk(albero):
        if not isinstance(nodo, ast.Dict):
            continue
        for chiave, valore in zip(nodo.keys, nodo.values, strict=True):
            if (
                isinstance(chiave, ast.Constant)
                and chiave.value == "models"
                and isinstance(valore, ast.List)
            ):
                modelli = [
                    elemento.value
                    for elemento in valore.elts
                    if isinstance(elemento, ast.Constant)
                    and isinstance(elemento.value, str)
                ]

    if modelli is None:
        print(  # noqa: T201
            f"Non è stato trovato l'elenco dei modelli in {PERCORSO_DATABASE}",
            file=sys.stderr,
        )
        return 1

    if modelli != sorted(modelli):
        print(  # noqa: T201
            "I modelli persistenti in "
            f"{PERCORSO_DATABASE} non sono in ordine alfabetico.",
            file=sys.stderr,
        )
        print("Ordine attuale:", *modelli, sep="\n  ", file=sys.stderr)  # noqa: T201
        print(  # noqa: T201
            "Ordine richiesto:", *sorted(modelli), sep="\n  ", file=sys.stderr
        )
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
