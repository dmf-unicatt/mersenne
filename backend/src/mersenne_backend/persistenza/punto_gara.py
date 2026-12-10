# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Punto di gara risolto dalle proiezioni persistenti."""

import dataclasses
import typing

if typing.TYPE_CHECKING:
    import datetime as dt


@dataclasses.dataclass(frozen=True)
class PuntoGara:
    """Punto di gara risolto con sequenza e tempo autorevoli."""

    sequenza: int | None
    tempo: dt.timedelta | None
