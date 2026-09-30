# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente minimo delle squadre."""

import tortoise.fields
import tortoise.models


class Squadra(tortoise.models.Model):
    """Squadra partecipante a una gara."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="squadre",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    num = tortoise.fields.SmallIntField()
    nome = tortoise.fields.CharField(max_length=200)
    ospite = tortoise.fields.BooleanField(default=False)
    inseritori = tortoise.fields.ManyToManyField(
        "modelli.Utente",
        related_name="squadre_inserite",
    )

    class Meta:
        """Vincoli della squadra nella singola gara."""

        unique_together = (("gara", "num"),)
