# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente delle consegne di una risposta."""

import datetime as dt
import enum
import typing

import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.problema
import mersenne_backend.persistenza.problema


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
    """Tipo di revisione applicabile a una consegna."""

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


async def proietta_consegne(
    gara_id: int,
    sequenza_massima: int | None = None,
) -> list[mersenne_backend.dominio.consegna.Consegna]:
    """Proietta le consegne attive del database applicando le revisioni."""
    consegne = await Consegna.filter(gara_id=gara_id).prefetch_related(
        "squadra"
    )
    revisioni = await RevisioneConsegna.filter(gara_id=gara_id)
    if sequenza_massima is not None:
        consegne = [
            consegna
            for consegna in consegne
            if consegna.sequenza <= sequenza_massima
        ]
        revisioni = [
            revisione
            for revisione in revisioni
            if revisione.sequenza <= sequenza_massima
        ]
    consegne_dominio = [
        mersenne_backend.dominio.consegna.Consegna(
            id=consegna.id,
            problema_id=typing.cast("int", consegna.__dict__["problema_id"]),
            risposta_consegnata=consegna.risposta_consegnata,
            corretta=consegna.corretta,
            sequenza=consegna.sequenza,
            tempo_gara=consegna.tempo_gara,
            squadra_id=typing.cast("int", consegna.__dict__["squadra_id"]),
            ospite=consegna.squadra.ospite,
        )
        for consegna in consegne
    ]
    revisioni_dominio = [
        mersenne_backend.dominio.consegna.RevisioneConsegna(
            consegna_id=typing.cast("int", revisione.__dict__["consegna_id"]),
            tipo=mersenne_backend.dominio.consegna.TipoRevisioneConsegna(
                revisione.tipo.value
            ),
            risposta_consegnata=revisione.risposta_consegnata,
            corretta=revisione.corretta,
            sequenza=revisione.sequenza,
            tempo_gara=(
                None
                if revisione.tempo_gara_millisecondi is None
                else dt.timedelta(
                    milliseconds=revisione.tempo_gara_millisecondi
                )
            ),
        )
        for revisione in revisioni
    ]
    return mersenne_backend.dominio.consegna.proietta_consegne(
        consegne_dominio, revisioni_dominio
    )


async def ricalcola_esiti(
    gara_id: int,
    sequenza_massima: int | None = None,
) -> list[mersenne_backend.dominio.consegna.Consegna]:
    """Proietta le consegne e ricalcola i loro esiti con i parametri attivi."""
    consegne = await proietta_consegne(gara_id, sequenza_massima)
    problemi_per_consegna = {}
    for consegna in consegne:
        problema = await mersenne_backend.persistenza.problema.Problema.get(
            gara_id=gara_id, id=consegna.problema_id
        )
        problemi_per_consegna[
            consegna.id
        ] = await mersenne_backend.persistenza.problema.proietta_problema(
            problema
        )
    return mersenne_backend.dominio.consegna.ricalcola_esiti(
        consegne, problemi_per_consegna
    )
