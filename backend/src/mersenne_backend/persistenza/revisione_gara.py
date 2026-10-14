# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Revisioni storiche dei parametri di una gara."""

import tortoise.fields
import tortoise.models


class RevisioneParametriGara(tortoise.models.Model):
    """Modifica storica, anche parziale, dei parametri di una gara."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="revisioni_parametri",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    inseritore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="revisioni_parametri_gara_effettuate",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    durata_secondi = tortoise.fields.IntField(null=True)
    durata_crescita_secondi = tortoise.fields.IntField(null=True)
    incremento_punti_problema_per_minuto = tortoise.fields.IntField(null=True)
    deriva = tortoise.fields.IntField(null=True)
    deriva_errate = tortoise.fields.IntField(null=True)
    incremento_punti_problema_per_risposta_errata = tortoise.fields.IntField(
        null=True
    )
    penalita_punti_squadra_per_risposta_errata = tortoise.fields.IntField(
        null=True
    )
    punti_iniziali_squadra = tortoise.fields.IntField(null=True)
    moltiplicatore_jolly = tortoise.fields.IntField(null=True)
    campi_modificati = tortoise.fields.JSONField(default=list)
    sequenza = tortoise.fields.IntField()
    sostituisce = tortoise.fields.ForeignKeyField(
        "modelli.RevisioneParametriGara",
        related_name="sostituita_da",
        null=True,
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)
