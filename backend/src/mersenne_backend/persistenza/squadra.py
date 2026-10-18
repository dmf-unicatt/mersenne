# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente delle squadre."""

import typing

import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.squadra


class Squadra(tortoise.models.Model):
    """Squadra partecipante a una gara."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="squadre",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    num = tortoise.fields.SmallIntField()
    nome = tortoise.fields.CharField(max_length=200)
    ospite = tortoise.fields.BooleanField(default=False)
    inseritori = tortoise.fields.ManyToManyField(
        "modelli.Utente",
        related_name="squadre_inserite",
    )

    class Meta:
        """Vincoli della squadra nella singola gara."""

        unique_together = (("gara", "num"),)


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


async def proietta_squadre(
    gara_id: int,
    sequenza_massima: int | None = None,
) -> list[mersenne_backend.dominio.squadra.Squadra]:
    """Proietta le squadre persistite applicando le revisioni ordinate."""
    squadre = await Squadra.filter(gara_id=gara_id)
    revisioni = await RevisioneParametriSquadra.filter(gara_id=gara_id)
    if sequenza_massima is not None:
        revisioni = [
            revisione
            for revisione in revisioni
            if revisione.sequenza <= sequenza_massima
        ]
    squadre_dominio = [
        mersenne_backend.dominio.squadra.Squadra(
            id=squadra.id,
            num=squadra.num,
            nome=squadra.nome,
            ospite=squadra.ospite,
        )
        for squadra in squadre
    ]
    revisioni_dominio = [
        mersenne_backend.dominio.squadra.RevisioneSquadra(
            id=revisione.id,
            squadra_id=typing.cast("int", revisione.__dict__["squadra_id"]),
            num=revisione.num,
            nome=revisione.nome,
            ospite=revisione.ospite,
            sequenza=revisione.sequenza,
            sostituisce_id=typing.cast(
                "int | None", revisione.__dict__["sostituisce_id"]
            ),
        )
        for revisione in revisioni
    ]
    return mersenne_backend.dominio.squadra.proietta_squadre(
        squadre_dominio, revisioni_dominio
    )


async def proietta_squadra(
    squadra: Squadra,
    sequenza_massima: int | None = None,
) -> mersenne_backend.dominio.squadra.Squadra:
    """Proietta una squadra persistita con le revisioni effettive."""
    revisioni = await RevisioneParametriSquadra.filter(
        squadra_id=squadra.id
    ).order_by("sequenza")
    if sequenza_massima is not None:
        revisioni = [
            revisione
            for revisione in revisioni
            if revisione.sequenza <= sequenza_massima
        ]
    revisioni_dominio = [
        mersenne_backend.dominio.squadra.RevisioneSquadra(
            id=revisione.id,
            squadra_id=typing.cast("int", revisione.__dict__["squadra_id"]),
            num=revisione.num,
            nome=revisione.nome,
            ospite=revisione.ospite,
            sequenza=revisione.sequenza,
            sostituisce_id=typing.cast(
                "int | None", revisione.__dict__["sostituisce_id"]
            ),
        )
        for revisione in revisioni
    ]
    squadra_dominio = mersenne_backend.dominio.squadra.Squadra(
        id=squadra.id,
        num=squadra.num,
        nome=squadra.nome,
        ospite=squadra.ospite,
    )
    return mersenne_backend.dominio.squadra.proietta_squadra(
        squadra_dominio,
        revisioni_dominio,
    )
