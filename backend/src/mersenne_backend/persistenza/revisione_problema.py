# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Revisioni storiche dei parametri di un problema."""

import tortoise.fields
import tortoise.models


class RevisioneParametriProblema(tortoise.models.Model):
    """Modifica storica, anche parziale, dei parametri di un problema."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="revisioni_risposte_problemi",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    problema = tortoise.fields.ForeignKeyField(
        "modelli.Problema",
        related_name="revisioni_risposta",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    inseritore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="revisioni_risposte_problemi_effettuate",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    nome = tortoise.fields.CharField(max_length=200, null=True)
    risposta = tortoise.fields.IntField(null=True)
    punteggio = tortoise.fields.IntField(null=True)
    sequenza = tortoise.fields.IntField()
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)
