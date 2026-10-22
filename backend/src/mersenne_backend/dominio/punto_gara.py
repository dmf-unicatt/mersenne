# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Punto di gara usato dalle richieste di proiezione del dominio."""

import dataclasses
import datetime as dt


@dataclasses.dataclass(frozen=True)
class PuntoGara:
    """Punto di gara identificato da sequenza e tempo eventualmente presenti."""

    sequenza: int | None = None
    tempo: dt.timedelta | None = None

    def __post_init__(self) -> None:
        """Verifica i valori eventualmente presenti nel punto."""
        if self.sequenza is not None and self.sequenza < 0:
            raise ValueError("La sequenza non può essere negativa")
        if self.tempo is not None and self.tempo < dt.timedelta():
            raise ValueError("Il tempo di gara non può essere negativo")
