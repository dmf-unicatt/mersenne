# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente degli eventi di bonus manuale."""

import tortoise.fields
import tortoise.models


class BonusManuale(tortoise.models.Model):
    """Assegnazione di punti manuali a una squadra durante una gara."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="bonus_manuali",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    squadra = tortoise.fields.ForeignKeyField(
        "modelli.Squadra",
        related_name="bonus_manuali",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    inseritore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="bonus_manuali_inseriti",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    punti = tortoise.fields.SmallIntField()
    sequenza = tortoise.fields.IntField()
    tempo_gara_millisecondi = tortoise.fields.BigIntField()
    creato_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia dei bonus manuali."""

        unique_together = (("gara", "sequenza"),)
