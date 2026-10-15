# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Eventi con cui gli inseritori revisionano una consegna."""

import enum

import tortoise.fields
import tortoise.models


class TipoRevisioneConsegna(enum.StrEnum):
    """Operazione applicata a un evento originario."""

    MODIFICA = "modifica"
    ELIMINAZIONE = "eliminazione"


class RevisioneConsegna(tortoise.models.Model):
    """Revisione immutabile di una consegna già registrata."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="revisioni_consegne",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    consegna = tortoise.fields.ForeignKeyField(
        "modelli.Consegna",
        related_name="revisioni",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    inseritore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="revisioni_effettuate",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    tipo = tortoise.fields.CharEnumField(
        TipoRevisioneConsegna,
        max_length=20,
    )
    risposta_consegnata = tortoise.fields.IntField(null=True)
    corretta = tortoise.fields.BooleanField(null=True)
    sequenza = tortoise.fields.IntField()
    tempo_gara_millisecondi = tortoise.fields.IntField(null=True)
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia persistita."""

        unique_together = (("gara", "sequenza"),)
