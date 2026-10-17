# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Revisioni storiche delle scelte di jolly."""

import enum

import tortoise.fields
import tortoise.models


class TipoRevisioneJolly(enum.StrEnum):
    """Operazione applicata alla scelta originaria del jolly."""

    MODIFICA = "modifica"
    ELIMINAZIONE = "eliminazione"


class RevisioneJolly(tortoise.models.Model):
    """Modifica storica di un jolly senza sovrascrivere l'evento originale."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="revisioni_jolly",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    jolly = tortoise.fields.ForeignKeyField(
        "modelli.Jolly",
        related_name="revisioni",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    inseritore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="revisioni_jolly_effettuate",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    tipo = tortoise.fields.CharEnumField(
        TipoRevisioneJolly,
        max_length=20,
    )
    problema_id = tortoise.fields.IntField()
    tempo_gara_millisecondi = tortoise.fields.IntField()
    sequenza = tortoise.fields.IntField()
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia delle revisioni."""

        unique_together = (("gara", "sequenza"),)
