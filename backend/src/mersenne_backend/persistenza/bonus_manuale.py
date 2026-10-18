# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente degli eventi di bonus manuale."""

import enum
import typing

import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.bonus_manuale


class BonusManuale(tortoise.models.Model):
    """Assegnazione di punti manuali a una squadra durante una gara."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="bonus_manuali",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    squadra = tortoise.fields.ForeignKeyField(
        "modelli.Squadra",
        related_name="bonus_manuali",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    inseritore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="bonus_manuali_inseriti",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    punti = tortoise.fields.SmallIntField()
    sequenza = tortoise.fields.IntField()
    tempo_gara_millisecondi = tortoise.fields.BigIntField()
    creato_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia dei bonus manuali."""

        unique_together = (("gara", "sequenza"),)


class TipoRevisioneBonusManuale(enum.StrEnum):
    """Tipo di revisione applicabile a un bonus manuale."""

    MODIFICA = "modifica"
    ELIMINAZIONE = "eliminazione"


class RevisioneBonusManuale(tortoise.models.Model):
    """Revisione immutabile di un bonus manuale."""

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


async def proietta_bonus_manuali(
    gara_id: int,
    sequenza_massima: int | None = None,
) -> list[mersenne_backend.dominio.bonus_manuale.BonusManuale]:
    """Proietta i bonus manuali persistiti applicando le revisioni."""
    bonus = await BonusManuale.filter(gara_id=gara_id)
    revisioni = await RevisioneBonusManuale.filter(gara_id=gara_id)
    if sequenza_massima is not None:
        bonus = [
            evento for evento in bonus if evento.sequenza <= sequenza_massima
        ]
        revisioni = [
            revisione
            for revisione in revisioni
            if revisione.sequenza <= sequenza_massima
        ]
    bonus_dominio = [
        mersenne_backend.dominio.bonus_manuale.BonusManuale(
            id=evento.id,
            squadra_id=typing.cast("int", evento.__dict__["squadra_id"]),
            punti=evento.punti,
            tempo_gara_millisecondi=evento.tempo_gara_millisecondi,
            sequenza=evento.sequenza,
        )
        for evento in bonus
    ]
    revisioni_dominio = [
        mersenne_backend.dominio.bonus_manuale.RevisioneBonusManuale(
            bonus_id=typing.cast("int", revisione.__dict__["bonus_id"]),
            tipo=mersenne_backend.dominio.bonus_manuale.TipoRevisioneBonusManuale(
                revisione.tipo.value
            ),
            punti=revisione.punti,
            tempo_gara_millisecondi=revisione.tempo_gara_millisecondi,
            sequenza=revisione.sequenza,
        )
        for revisione in revisioni
    ]
    return mersenne_backend.dominio.bonus_manuale.proietta_bonus_manuali(
        bonus_dominio, revisioni_dominio
    )
