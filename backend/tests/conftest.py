# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Configurazione comune dei test del backend."""

from __future__ import annotations

import typing

if typing.TYPE_CHECKING:
    import pytest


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
