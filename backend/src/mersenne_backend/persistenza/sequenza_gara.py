# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Contatore tecnico della cronologia di una gara."""

import tortoise.fields
import tortoise.models


class SequenzaGara(tortoise.models.Model):
    """Ultima sequenza assegnata agli eventi di una gara."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.OneToOneField(
        "modelli.Gara",
        related_name="sequenza_cronologia",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    ultima = tortoise.fields.IntField(default=0)
