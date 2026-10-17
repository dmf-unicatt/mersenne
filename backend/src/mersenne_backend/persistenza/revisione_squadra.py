# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Revisioni storiche dei parametri di una squadra."""

import tortoise.fields
import tortoise.models

import mersenne_backend.persistenza.squadra


class RevisioneParametriSquadra(tortoise.models.Model):
    """Modifica storica, anche parziale, dei parametri di una squadra."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="revisioni_squadre",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    squadra = tortoise.fields.ForeignKeyField(
        "modelli.Squadra",
        related_name="revisioni_parametri",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    amministratore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="revisioni_squadre_effettuate",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    num = tortoise.fields.SmallIntField(null=True)
    nome = tortoise.fields.CharField(max_length=200, null=True)
    ospite = tortoise.fields.BooleanField(null=True)
    sequenza = tortoise.fields.IntField()
    sostituisce = tortoise.fields.ForeignKeyField(
        "modelli.RevisioneParametriSquadra",
        related_name="sostituita_da",
        null=True,
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia persistita."""

        unique_together = (("gara", "sequenza"),)


async def parametri_effettivi(
    squadra: mersenne_backend.persistenza.squadra.Squadra,
) -> tuple[int, str, bool]:
    """Restituisce i parametri senza modificare il record originario."""
    num = squadra.num
    nome = squadra.nome
    ospite = squadra.ospite
    revisioni = await RevisioneParametriSquadra.filter(
        squadra_id=squadra.id
    ).order_by("sequenza")
    for revisione in revisioni:
        if revisione.num is not None:
            num = revisione.num
        if revisione.nome is not None:
            nome = revisione.nome
        if revisione.ospite is not None:
            ospite = revisione.ospite
    return num, nome, ospite
