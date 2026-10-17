# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente minimo dei problemi di una gara."""

import tortoise.fields
import tortoise.models


class Problema(tortoise.models.Model):
    """Problema con risposta corretta per una gara."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="problemi",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    num = tortoise.fields.SmallIntField()
    nome = tortoise.fields.CharField(max_length=200)
    risposta_corretta = tortoise.fields.IntField()
    valore_iniziale = tortoise.fields.IntField(default=20)

    class Meta:
        """Vincoli del problema nella singola gara."""

        unique_together = (("gara", "num"),)
