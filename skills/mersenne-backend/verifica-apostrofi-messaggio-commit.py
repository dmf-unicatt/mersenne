# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Rifiuta alcuni apostrofi italiani mancanti nei messaggi di commit."""

import pathlib
import re
import sys


PATTERN_APOSTROFO_MANCANTE = re.compile(
    r"\b(?:l|d|nell|sull|all|dell)\s*(?:inventario|aggiornamento|assistenza|immutabilita|esecuzione|inizio|ordine|errore|evento|eliminazione|inserimento|applicazione|esposizione|implementazione|importazione|integrazione|oscuramento|assegnazione|autenticazione|amministratore)\b",
    re.IGNORECASE,
)


def main() -> int:
    """Controlla il file del messaggio di commit indicato da git."""
    if len(sys.argv) != 2:
        print("Uso: verifica-apostrofi-messaggio-commit.py FILE_MESSAGGIO")
        return 2

    percorso = pathlib.Path(sys.argv[1])
    messaggio = percorso.read_text(encoding="utf-8")
    violazioni = PATTERN_APOSTROFO_MANCANTE.findall(messaggio)
    if violazioni:
        print("Apostrofo probabilmente mancante nel messaggio di commit:")
        for violazione in sorted(set(violazioni)):
            print(f"- {violazione}")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
