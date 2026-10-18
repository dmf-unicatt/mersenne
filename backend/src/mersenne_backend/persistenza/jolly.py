# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modelli persistenti e proiezione dei jolly."""

import dataclasses
import datetime as dt
import typing

import tortoise.fields
import tortoise.models

import mersenne_backend.persistenza.revisione_jolly


@dataclasses.dataclass(frozen=True)
class JollyEffettivo:
    """Scelta attiva di un jolly dopo aver applicato le revisioni."""

    id: int
    squadra_id: int
    problema_id: int
    tempo_gara: dt.timedelta
    sequenza: int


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


async def jolly_effettivi_gara(
    gara_id: int,
    sequenza_massima: int | None = None,
) -> list[JollyEffettivo]:
    """Restituisce i jolly attivi dopo aver applicato le revisioni."""
    jolly = await Jolly.filter(gara_id=gara_id)
    risultato: list[JollyEffettivo] = []
    for scelta in jolly:
        if sequenza_massima is not None and scelta.sequenza > sequenza_massima:
            continue
        revisioni = await (
            mersenne_backend.persistenza.revisione_jolly.RevisioneJolly.filter(
                jolly_id=scelta.id
            )
        )
        if sequenza_massima is not None:
            revisioni = [
                revisione
                for revisione in revisioni
                if revisione.sequenza <= sequenza_massima
            ]
        revisione = max(
            revisioni,
            key=lambda evento: evento.sequenza,
            default=None,
        )
        if revisione is not None and revisione.tipo == (
            mersenne_backend.persistenza.revisione_jolly.TipoRevisioneJolly.ELIMINAZIONE
        ):
            continue
        risultato.append(
            JollyEffettivo(
                id=scelta.id,
                squadra_id=typing.cast("int", scelta.__dict__["squadra_id"]),
                problema_id=(
                    scelta.problema_id
                    if revisione is None
                    else revisione.problema_id
                ),
                tempo_gara=dt.timedelta(
                    milliseconds=(
                        scelta.tempo_gara_millisecondi
                        if revisione is None
                        else revisione.tempo_gara_millisecondi
                    )
                ),
                sequenza=scelta.sequenza,
            )
        )
    return risultato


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
