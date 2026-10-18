# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente delle consegne di una risposta."""

import datetime as dt
import enum

import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.consegna


class Consegna(tortoise.models.Model):
    """Risposta registrata per una squadra e un problema."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="consegne",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    squadra = tortoise.fields.ForeignKeyField(
        "modelli.Squadra",
        related_name="consegne",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    problema = tortoise.fields.ForeignKeyField(
        "modelli.Problema",
        related_name="consegne",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    inseritore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="consegne_inserite",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    risposta_consegnata = tortoise.fields.IntField()
    corretta = tortoise.fields.BooleanField()
    sequenza = tortoise.fields.IntField()
    tempo_gara_millisecondi = tortoise.fields.IntField()
    consegnata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia persistita."""

        unique_together = (("gara", "sequenza"),)

    @property
    def tempo_gara(self) -> dt.timedelta:
        """Restituisce il tempo di gara memorizzato in millisecondi."""
        return dt.timedelta(milliseconds=self.tempo_gara_millisecondi)


class TipoRevisioneConsegna(enum.StrEnum):
    """Operazione applicata a una consegna originaria."""

    MODIFICA = "modifica"
    ELIMINAZIONE = "eliminazione"


class RevisioneConsegna(tortoise.models.Model):
    """Revisione immutabile di una consegna già registrata."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="revisioni_consegne",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    consegna = tortoise.fields.ForeignKeyField(
        "modelli.Consegna",
        related_name="revisioni",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    inseritore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="revisioni_effettuate",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    tipo = tortoise.fields.CharEnumField(TipoRevisioneConsegna, max_length=20)
    risposta_consegnata = tortoise.fields.IntField(null=True)
    corretta = tortoise.fields.BooleanField(null=True)
    sequenza = tortoise.fields.IntField()
    tempo_gara_millisecondi = tortoise.fields.IntField(null=True)
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia persistita."""

        unique_together = (("gara", "sequenza"),)


async def proietta_consegne_effettive_gara(
    gara_id: int,
    sequenza_massima: int | None = None,
) -> list[mersenne_backend.dominio.consegna.ConsegnaEvento]:
    """Restituisce le consegne effettive dopo le revisioni."""
    import mersenne_backend.persistenza.revisione_consegna

    return await mersenne_backend.persistenza.revisione_consegna.proietta_consegne_effettive_gara(  # noqa: E501
        gara_id, sequenza_massima
    )


async def proietta_consegne_con_esiti_effettivi_gara(
    gara_id: int,
    sequenza_massima: int | None = None,
) -> list[mersenne_backend.dominio.consegna.ConsegnaEvento]:
    """Restituisce le consegne con gli esiti dei problemi effettivi."""
    import mersenne_backend.persistenza.revisione_consegna

    return await mersenne_backend.persistenza.revisione_consegna.proietta_consegne_con_esiti_effettivi_gara(  # noqa: E501
        gara_id, sequenza_massima
    )
