# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Revisioni storiche dei bonus manuali."""

import enum

import tortoise.fields
import tortoise.models


class TipoRevisioneBonusManuale(enum.StrEnum):
    """Operazioni storiche applicabili a un bonus manuale."""

    MODIFICA = "modifica"
    ELIMINAZIONE = "eliminazione"


class RevisioneBonusManuale(tortoise.models.Model):
    """Modifica storica di un bonus senza sovrascrivere l'evento originale."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="revisioni_bonus_manuali",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    bonus = tortoise.fields.ForeignKeyField(
        "modelli.BonusManuale",
        related_name="revisioni",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    inseritore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="revisioni_bonus_manuali_effettuate",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    tipo = tortoise.fields.CharEnumField(TipoRevisioneBonusManuale)
    punti = tortoise.fields.SmallIntField(null=True)
    tempo_gara_millisecondi = tortoise.fields.BigIntField(null=True)
    sequenza = tortoise.fields.IntField()
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia delle revisioni."""

        unique_together = (("gara", "sequenza"),)
