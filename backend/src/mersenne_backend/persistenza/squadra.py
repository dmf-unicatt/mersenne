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
import mersenne_backend.persistenza
import mersenne_backend.persistenza.punto_gara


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


class RevisioneSquadra(tortoise.models.Model):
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
    revisione_precedente = tortoise.fields.ForeignKeyField(
        "modelli.RevisioneSquadra",
        related_name="sostituita_da",
        null=True,
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia persistita."""

        unique_together = (("gara", "sequenza"),)


async def proietta_squadra(
    squadra: Squadra,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> mersenne_backend.dominio.squadra.Squadra:
    """Proietta una squadra persistita con le revisioni effettive."""
    limite_sequenza = punto_proiezione.sequenza
    revisioni = await RevisioneSquadra.filter(squadra_id=squadra.id).order_by(
        "sequenza"
    )
    if limite_sequenza is not None:
        revisioni = [
            revisione
            for revisione in revisioni
            if revisione.sequenza <= limite_sequenza
        ]
    revisioni_dominio = [
        mersenne_backend.dominio.squadra.RevisioneSquadra(
            id=revisione.id,
            squadra_id=typing.cast("int", revisione.__dict__["squadra_id"]),
            num=revisione.num,
            nome=revisione.nome,
            ospite=revisione.ospite,
            sequenza=revisione.sequenza,
            revisione_precedente_id=typing.cast(
                "int | None", revisione.__dict__["revisione_precedente_id"]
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


async def proietta_squadre(
    gara_id: int,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> list[mersenne_backend.dominio.squadra.Squadra]:
    """Proietta le squadre persistite applicando le revisioni ordinate."""
    limite_sequenza = punto_proiezione.sequenza
    squadre = await Squadra.filter(gara_id=gara_id)
    revisioni = await RevisioneSquadra.filter(gara_id=gara_id)
    if limite_sequenza is not None:
        revisioni = [
            revisione
            for revisione in revisioni
            if revisione.sequenza <= limite_sequenza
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
            revisione_precedente_id=typing.cast(
                "int | None", revisione.__dict__["revisione_precedente_id"]
            ),
        )
        for revisione in revisioni
    ]
    return mersenne_backend.dominio.squadra.proietta_squadre(
        squadre_dominio, revisioni_dominio
    )
