# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica gli header SPDX dei file regolari tracciati da Git."""

import argparse
import os
import pathlib
import re
import stat
import subprocess
import sys

ESCLUSIONI = re.compile(
    r"^(?:uv\.lock|backend/src/mersenne_backend/py\.typed|AUTHORS|LICENSE|"
    r"backend/tests/storici/data/.*\.(?:journal|extended_journal)|"
    r"backend/tests/storici/data/\d{4}/[^/]+\.arricchito\.json)$"
)
IDENTIFICATIVO_SPDX = b"SPDX-License-Identifier:"


def _percorso_escluso(nome: str) -> bool:
    """Indica se il percorso ricade nel perimetro escluso attuale."""
    return ESCLUSIONI.search(nome) is not None


def _root_ripetitivo() -> pathlib.Path:
    """Restituisce la radice del repository che contiene questo script."""
    return pathlib.Path(__file__).resolve().parents[2]


def _leggi_header(percorso: pathlib.Path) -> bool:
    """Cerca l'identificativo SPDX nelle prime sette righe."""
    with percorso.open("rb") as file:
        for _ in range(7):
            riga = file.readline()
            if not riga:
                break
            if IDENTIFICATIVO_SPDX in riga:
                return True
    return False


def controlla_repository(radice: pathlib.Path) -> int:
    """Controlla i file tracciati e propaga gli errori operativi."""
    try:
        enumerazione = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=radice,
            capture_output=True,
            check=False,
        )
    except OSError as errore:
        sys.stderr.write(f"Errore nell'esecuzione di git ls-files: {errore}\n")
        return 1
    if enumerazione.returncode != 0:
        codice = enumerazione.returncode
        sys.stderr.write(f"Errore Git ls-files (exit {codice})\n")
        if enumerazione.stderr:
            sys.stderr.write(os.fsdecode(enumerazione.stderr))
        return 1

    controllati = 0
    esclusi = 0
    assenti = 0
    non_regolari = 0
    mancanti: list[str] = []
    errori = False
    for voce in enumerazione.stdout.split(b"\0"):
        if not voce:
            continue
        nome = os.fsdecode(voce)
        if _percorso_escluso(nome):
            esclusi += 1
            continue
        percorso = radice / nome
        try:
            informazioni = percorso.stat()
        except FileNotFoundError:
            # Git elenca file rimossi e link simbolici non più risolti.
            assenti += 1
            continue
        except OSError as errore:
            sys.stderr.write(f"Errore nei metadati di {nome!r}: {errore}\n")
            errori = True
            continue
        if not stat.S_ISREG(informazioni.st_mode):
            non_regolari += 1
            continue
        controllati += 1
        try:
            header_presente = _leggi_header(percorso)
        except OSError as errore:
            sys.stderr.write(f"Errore lettura {nome!r}: {errore}\n")
            errori = True
            continue
        if not header_presente:
            mancanti.append(nome)

    for nome in mancanti:
        sys.stdout.write(f"SPDX mancante: {nome!r}\n")
    sys.stdout.write(
        "SPDX: "
        f"controllati={controllati}; esclusi={esclusi}; "
        f"assenti={assenti}; non_regolari={non_regolari}; "
        f"mancanti={len(mancanti)}\n"
    )
    return 1 if errori or mancanti else 0


def main() -> int:
    """Esegue il controllo sul repository corrente o sulla radice di test."""
    argomenti = argparse.ArgumentParser(description=__doc__)
    argomenti.add_argument("--repository-root", type=pathlib.Path)
    valori = argomenti.parse_args()
    radice = (
        valori.repository_root.resolve()
        if valori.repository_root is not None
        else _root_ripetitivo()
    )
    return controlla_repository(radice)


if __name__ == "__main__":
    raise SystemExit(main())
