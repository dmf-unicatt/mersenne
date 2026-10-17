# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Rifiuta default e fallback impliciti nei calcoli del punteggio."""

import ast
import pathlib
import sys


NOMI_CONTRIBUTI = ("bonus", "contribut", "increment", "penalit", "punti")


def e_nome_contributo(nome: str) -> bool:
    """Indica se un nome rappresenta un contributo di punteggio."""
    return any(parola in nome.lower() for parola in NOMI_CONTRIBUTI)


def e_default_vietato(nodo: ast.expr) -> bool:
    """Indica se un'espressione è un default numerico o nullo."""
    return isinstance(nodo, ast.Constant) and nodo.value in (0, None)


def controlla_file(percorso: pathlib.Path) -> list[str]:
    """Restituisce gli errori rilevati nel modulo del punteggio."""
    albero = ast.parse(percorso.read_text(encoding="utf-8"), str(percorso))
    errori: list[str] = []
    for nodo in ast.walk(albero):
        if (
            isinstance(nodo, ast.AnnAssign)
            and isinstance(nodo.target, ast.Name)
            and nodo.target.id == "num"
            and percorso.name == "problema.py"
        ):
            if nodo.value is not None:
                errori.append(
                    f"{percorso}:{nodo.lineno}: il campo num del dominio "
                    "deve essere obbligatorio e non può avere un default"
                )
        if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
            argomenti = [
                *nodo.args.posonlyargs,
                *nodo.args.args,
                *nodo.args.kwonlyargs,
            ]
            valori = [
                *([None] * (len(argomenti) - len(nodo.args.defaults))),
                *nodo.args.defaults,
            ]
            for argomento, valore in zip(argomenti, valori, strict=True):
                if (
                    valore is not None
                    and e_nome_contributo(argomento.arg)
                    and e_default_vietato(valore)
                ):
                    errori.append(
                        f"{percorso}:{argomento.lineno}: default vietato per "
                        f"il contributo '{argomento.arg}'"
                    )
        if isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Attribute):
            if (
                nodo.func.attr == "get"
                and len(nodo.args) >= 2
                and e_default_vietato(nodo.args[1])
            ):
                errori.append(
                    f"{percorso}:{nodo.lineno}: fallback numerico o nullo "
                    "vietato in una chiamata .get"
                )
    return errori


def main() -> int:
    """Controlla i file ricevuti da prek."""
    errori = []
    for nome in sys.argv[1:]:
        percorso = pathlib.Path(nome)
        if percorso.name in ("punteggio.py", "problema.py"):
            errori.extend(controlla_file(percorso))
    if errori:
        print("\n".join(errori))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
