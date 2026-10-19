# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Configurazione comune dei test del backend."""

from __future__ import annotations

import os
import pathlib

import pytest


def pytest_sessionstart(session: pytest.Session) -> None:
    """Impedisce di avviare per errore i test nel sandbox di Codex."""
    del session
    repository = pathlib.Path.cwd()
    while repository != repository.parent:
        if (repository / ".git").exists():
            break
        repository = repository.parent
    if os.environ.get("CODEX_CI") == "1" and not os.access(
        repository / ".git", os.W_OK
    ):
        raise pytest.UsageError(
            "I test del database non possono essere eseguiti nel sandbox "
            "di Codex; eseguili fuori dal sandbox con il venv del progetto."
        )


def pytest_addoption(parser: pytest.Parser) -> None:
    """Aggiunge la scelta del database usato dai test."""
    parser.addoption(
        "--database",
        choices=("auto", "postgres", "sqlite"),
        default="auto",
        help=(
            "Database dei test: auto sceglie PostgreSQL se disponibile, "
            "altrimenti SQLite; postgres e sqlite impongono la scelta."
        ),
    )
