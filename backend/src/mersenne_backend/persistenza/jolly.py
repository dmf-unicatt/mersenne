# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modelli persistenti e proiezione dei jolly."""

import datetime as dt
import enum
import typing

import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.jolly


class Jolly(tortoise.models.Model):
    """Scelta del jolly per una squadra e un problema."""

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


class TipoRevisioneJolly(enum.StrEnum):
    """Operazione applicata a un jolly originario."""

    MODIFICA = "modifica"
    ELIMINAZIONE = "eliminazione"


class RevisioneJolly(tortoise.models.Model):
    """Revisione di un jolly già registrato."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="revisioni_jolly",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    jolly = tortoise.fields.ForeignKeyField(
        "modelli.Jolly",
        related_name="revisioni",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    inseritore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="revisioni_jolly_effettuate",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    tipo = tortoise.fields.CharEnumField(
        TipoRevisioneJolly,
        max_length=20,
    )
    problema_id = tortoise.fields.IntField()
    tempo_gara_millisecondi = tortoise.fields.IntField()
    sequenza = tortoise.fields.IntField()
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia persistita."""

        unique_together = (("gara", "sequenza"),)


async def proietta_jolly(
    gara_id: int,
    sequenza_massima: int | None = None,
) -> list[mersenne_backend.dominio.jolly.Jolly]:
    """Carica e proietta i jolly attivi applicando le revisioni ordinate."""
    jolly = await Jolly.filter(gara_id=gara_id)
    jolly_dominio = [
        mersenne_backend.dominio.jolly.Jolly(
            id=scelta.id,
            squadra_id=typing.cast("int", scelta.__dict__["squadra_id"]),
            problema_id=scelta.problema_id,
            tempo_gara=dt.timedelta(
                milliseconds=scelta.tempo_gara_millisecondi
            ),
            sequenza=scelta.sequenza,
        )
        for scelta in jolly
        if sequenza_massima is None or scelta.sequenza <= sequenza_massima
    ]
    revisioni = await RevisioneJolly.filter(gara_id=gara_id)
    revisioni_dominio = [
        mersenne_backend.dominio.jolly.RevisioneJolly(
            jolly_id=typing.cast("int", revisione.__dict__["jolly_id"]),
            tipo=mersenne_backend.dominio.jolly.TipoRevisioneJolly(
                revisione.tipo.value
            ),
            problema_id=revisione.problema_id,
            tempo_gara=dt.timedelta(
                milliseconds=revisione.tempo_gara_millisecondi
            ),
            sequenza=revisione.sequenza,
        )
        for revisione in revisioni
        if sequenza_massima is None or revisione.sequenza <= sequenza_massima
    ]
    return mersenne_backend.dominio.jolly.proietta_jolly(
        jolly_dominio,
        revisioni_dominio,
    )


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
