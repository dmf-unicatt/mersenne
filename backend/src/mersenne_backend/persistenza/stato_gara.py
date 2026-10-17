# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Stati temporali persistenti di una gara."""

import enum

import tortoise.fields
import tortoise.models


class TipoStatoGara(enum.StrEnum):
    """Transizione temporale registrata per una gara."""

    AVVIO = "avvio"
    SOSPENSIONE = "sospensione"
    RIPRESA = "ripresa"
    TERMINE = "termine"


class StatoGara(tortoise.models.Model):
    """Stato immutabile nella cronologia temporale della gara."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="stati",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    tipo = tortoise.fields.CharEnumField(TipoStatoGara, max_length=20)
    avvenuto_il = tortoise.fields.DatetimeField()
    sequenza = tortoise.fields.IntField()
    creato_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia degli stati della gara."""

        unique_together = (("gara", "sequenza"),)
