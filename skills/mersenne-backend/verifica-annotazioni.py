#!/usr/bin/env python3
# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Rifiuta virgolette e future import nelle annotazioni Python."""

import ast
import pathlib
import re
import sys
import tokenize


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


_SOPPRESSIONI_VIETATE = {"UP037", "TC002", "TC004"}


def _soppressioni_annotazioni(percorso: pathlib.Path) -> list[int]:
    """Individua soppressioni Ruff che aggirano le regole sulle annotazioni."""
    sorgente = percorso.read_text(encoding="utf-8")
    righe = sorgente.splitlines()
    risultato: list[int] = []
    file_contesto = percorso.as_posix().endswith(
        (
            "persistenza/bonus_manuale.py",
            "persistenza/consegna.py",
            "persistenza/gara.py",
            "persistenza/jolly.py",
            "persistenza/problema.py",
            "persistenza/squadra.py",
        )
    )
    for token in tokenize.generate_tokens(
        iter(sorgente.splitlines(True)).__next__
    ):
        if token.type != tokenize.COMMENT:
            continue
        corrispondenza = re.match(
            r"#\s*noqa(?:\s*:\s*([^#]*?))?(?:\s+-.*)?$",
            token.string,
            re.IGNORECASE,
        )
        if corrispondenza is None:
            continue
        elenco = corrispondenza.group(1)
        if elenco is None or not elenco.strip():
            risultato.append(token.start[0])
            continue
        codici = {
            codice.strip().upper()
            for codice in re.split(r"[,\s]+", elenco)
            if codice.strip()
        }
        vietato = codici.intersection(_SOPPRESSIONI_VIETATE)
        vietato.update(
            codice
            for codice in codici
            if codice in {"UP", "TC", "ANN"} or codice.startswith(("UP", "TC"))
        )
        riga_sorgente = righe[token.start[0] - 1].split("#", 1)[0].strip()
        contesto_type_checking = any(
            "if typing.TYPE_CHECKING:" in riga
            for riga in righe[max(0, token.start[0] - 4) : token.start[0] - 1]
        )
        if (
            file_contesto
            and codici == {"TC004"}
            and riga_sorgente
            == "import mersenne_backend.persistenza.contesto_proiezione"
            and contesto_type_checking
        ):
            continue
        if (
            percorso.as_posix().endswith("persistenza/identita.py")
            and codici == {"ANN401"}
            and "campi ORM dinamici" in token.string
        ):
            continue
        if vietato:
            risultato.append(token.start[0])
    return risultato


def main() -> int:
    """Controlla i file Python ricevuti da prek."""
    errore = False
    for nome in sys.argv[1:]:
        percorso = pathlib.Path(nome)
        if percorso.suffix != ".py":
            continue
        testo = percorso.read_text(encoding="utf-8")
        albero = ast.parse(testo, str(percorso))
        for riga in _soppressioni_annotazioni(percorso):
            print(  # noqa: T201
                f"{percorso}:{riga}: soppressione Ruff delle "
                "annotazioni non consentita"
            )
            errore = True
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
