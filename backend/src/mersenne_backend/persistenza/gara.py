# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente minimo di una gara."""

import tortoise.fields
import tortoise.models


class Gara(tortoise.models.Model):
    """Gara con i soli parametri necessari al primo endpoint."""

    id = tortoise.fields.IntField(primary_key=True)
    nome = tortoise.fields.CharField(max_length=200)
    durata_secondi = tortoise.fields.IntField(default=120 * 60)
    secondi_crescita = tortoise.fields.IntField(default=100 * 60)
    deriva = tortoise.fields.IntField(default=2, null=True)
    deriva_errate = tortoise.fields.IntField(default=0, null=True)
    incremento_risposta_errata = tortoise.fields.IntField(default=2)
    iniziata_il = tortoise.fields.DatetimeField(null=True)
    sospensioni = tortoise.fields.JSONField(default=list)
    ultima_sequenza_evento = tortoise.fields.IntField(default=0)
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)
    inseritori = tortoise.fields.ManyToManyField(
        "modelli.Utente",
        related_name="gare_inserite",
    )
