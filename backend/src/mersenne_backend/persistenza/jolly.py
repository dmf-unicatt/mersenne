# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modelli persistenti per i jolly e la loro chiusura."""

import tortoise.fields
import tortoise.models


class Jolly(tortoise.models.Model):
    """Scelta del jolly da parte di una squadra per un problema."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="jolly",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    squadra = tortoise.fields.ForeignKeyField(
        "modelli.Squadra",
        related_name="jolly",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    problema_id = tortoise.fields.IntField()
    inseritore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="jolly_inseriti",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    tempo_gara_millisecondi = tortoise.fields.IntField()
    sequenza = tortoise.fields.IntField()
    creato_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia dei jolly."""

        unique_together = (("gara", "sequenza"),)


class FineInserimentoJolly(tortoise.models.Model):
    """Comando amministrativo che rende efficaci i jolly nella classifica."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="fine_inserimenti_jolly",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    amministratore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="chiusure_inserimenti_jolly",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    sequenza = tortoise.fields.IntField()
    creato_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli del comando di chiusura."""

        unique_together = (("gara", "sequenza"),)
