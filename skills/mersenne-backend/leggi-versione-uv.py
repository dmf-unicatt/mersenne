# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Legge la versione uv dal riferimento immagine nel Dockerfile."""

import argparse
import pathlib
import re
import sys

IMMAGINE_UV = "ghcr.io/astral-sh/uv"
RADICE_REPOSITORY = pathlib.Path(__file__).resolve().parents[2]
DOCKERFILE_PREDEFINITO = RADICE_REPOSITORY / "backend/docker/Dockerfile"
ISTRUZIONE_FROM = re.compile(r"^\s*FROM(?:\s|$)", re.IGNORECASE)
RIGA_FROM = re.compile(
    r"^\s*FROM\s+(?:(?:--platform=\S+)\s+)?"
    r"(?P<immagine>\S+)"
    r"(?:\s+[Aa][Ss]\s+[A-Za-z0-9._-]+)?\s*$",
    re.IGNORECASE,
)
TAG_UV = re.compile(
    r"(?P<versione>(?:0|[1-9][0-9]*)\."
    r"(?:0|[1-9][0-9]*)\."
    r"(?:0|[1-9][0-9]*))"
    r"-[A-Za-z0-9][A-Za-z0-9._-]*"
)


def estrai_versione(contenuto: str) -> str:
    """Estrae una sola versione esplicita da un'immagine FROM uv."""
    riferimenti: list[tuple[int, str]] = []
    for numero_riga, riga in enumerate(contenuto.splitlines(), start=1):
        senza_spazi = riga.lstrip()
        if not senza_spazi or senza_spazi.startswith("#"):
            continue
        if ISTRUZIONE_FROM.match(riga) is None:
            continue
        corrispondenza = RIGA_FROM.fullmatch(riga)
        if corrispondenza is None:
            raise ValueError(
                f"Sintassi FROM non supportata alla riga {numero_riga}"
            )
        immagine = corrispondenza.group("immagine")
        if (
            immagine == IMMAGINE_UV
            or immagine.startswith(f"{IMMAGINE_UV}:")
            or immagine.startswith(f"{IMMAGINE_UV}@")
        ):
            riferimenti.append((numero_riga, immagine))

    if not riferimenti:
        raise ValueError(
            f"Nessun riferimento FROM all'immagine {IMMAGINE_UV!r}"
        )
    if len(riferimenti) != 1:
        righe = ", ".join(str(numero) for numero, _ in riferimenti)
        raise ValueError(
            f"Riferimenti uv multipli e ambigui alle righe {righe}"
        )

    numero_riga, immagine = riferimenti[0]
    _, separatore, tag = immagine.partition(":")
    if not separatore or not tag or "@" in tag:
        raise ValueError(
            f"Tag uv assente o non supportato alla riga {numero_riga}"
        )
    corrispondenza_tag = TAG_UV.fullmatch(tag)
    if corrispondenza_tag is None:
        raise ValueError(
            f"Tag uv non deterministico o malformato alla riga {numero_riga}"
        )
    return corrispondenza_tag.group("versione")


def main(argv: list[str] | None = None) -> int:
    """Stampa la versione ricavata dal Dockerfile senza modificarlo."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dockerfile",
        type=pathlib.Path,
        default=DOCKERFILE_PREDEFINITO,
        help="Dockerfile da analizzare (default: backend/docker/Dockerfile)",
    )
    argomenti = parser.parse_args(argv)
    try:
        contenuto = argomenti.dockerfile.read_text(encoding="utf-8")
        versione = estrai_versione(contenuto)
    except (OSError, UnicodeError, ValueError) as errore:
        sys.stderr.write(f"Errore nella lettura della versione uv: {errore}\n")
        return 1
    sys.stdout.write(f"{versione}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
