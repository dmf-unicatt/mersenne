# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente dei bonus manuali."""

import datetime as dt
import enum
import typing

import tortoise.backends.base.client
import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.bonus_manuale
import mersenne_backend.persistenza
import mersenne_backend.persistenza.punto_gara

if typing.TYPE_CHECKING:
    import mersenne_backend.persistenza.contesto_proiezione  # noqa: TC004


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

    class Meta(tortoise.models.Model.Meta):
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
    squadra = tortoise.fields.ForeignKeyField(
        "modelli.Squadra",
        related_name="revisioni_bonus_manuali_squadra",
        null=True,
        on_delete=tortoise.fields.OnDelete.RESTRICT,
        source_field="squadra_id",
    )
    punti = tortoise.fields.SmallIntField(null=True)
    tempo_gara_millisecondi = tortoise.fields.BigIntField(null=True)
    sequenza = tortoise.fields.IntField()
    revisione_precedente = tortoise.fields.ForeignKeyField(
        "modelli.RevisioneBonusManuale",
        related_name="sostituita_da",
        null=True,
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta(tortoise.models.Model.Meta):
        """Vincoli della cronologia delle revisioni."""

        unique_together = (("gara", "sequenza"),)


async def proietta_bonus_manuali(
    gara_id: int,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
    *,
    contesto_operativo: (
        mersenne_backend.persistenza.contesto_proiezione.ContestoDatiOperativi
        | None
    ) = None,
) -> list[mersenne_backend.dominio.bonus_manuale.BonusManuale]:
    """Proietta i bonus manuali persistiti applicando le revisioni."""
    limite_sequenza = punto_proiezione.sequenza
    if contesto_operativo is None:
        query_bonus = BonusManuale.filter(gara_id=gara_id)
        query_revisioni = RevisioneBonusManuale.filter(gara_id=gara_id)
        if connessione is not None:
            query_bonus = query_bonus.using_db(connessione)
            query_revisioni = query_revisioni.using_db(connessione)
        bonus = await query_bonus
        revisioni = await query_revisioni
    else:
        contesto_operativo.verifica_punto(gara_id, punto_proiezione)
        bonus = contesto_operativo.bonus_manuali
        revisioni = contesto_operativo.revisioni_bonus_manuali
    if limite_sequenza is not None:
        bonus = [
            bonus_manuale
            for bonus_manuale in bonus
            if bonus_manuale.sequenza <= limite_sequenza
        ]
        revisioni = [
            revisione
            for revisione in revisioni
            if revisione.sequenza <= limite_sequenza
        ]
    bonus_dominio = [
        mersenne_backend.dominio.bonus_manuale.BonusManuale(
            id=bonus_manuale.id,
            squadra_id=typing.cast("int", bonus_manuale.__dict__["squadra_id"]),
            punti=bonus_manuale.punti,
            tempo_gara=dt.timedelta(
                milliseconds=bonus_manuale.tempo_gara_millisecondi
            ),
            sequenza=bonus_manuale.sequenza,
        )
        for bonus_manuale in bonus
    ]
    revisioni_dominio = [
        mersenne_backend.dominio.bonus_manuale.RevisioneBonusManuale(
            id=revisione.id,
            bonus_id=typing.cast("int", revisione.__dict__["bonus_id"]),
            tipo=mersenne_backend.dominio.bonus_manuale.TipoRevisioneBonusManuale(
                revisione.tipo.value
            ),
            squadra_id=typing.cast(
                "int | None", revisione.__dict__["squadra_id"]
            ),
            punti=revisione.punti,
            tempo_gara=(
                None
                if revisione.tempo_gara_millisecondi is None
                else dt.timedelta(
                    milliseconds=revisione.tempo_gara_millisecondi
                )
            ),
            sequenza=revisione.sequenza,
            revisione_precedente_id=typing.cast(
                "int | None", revisione.__dict__["revisione_precedente_id"]
            ),
        )
        for revisione in revisioni
    ]
    return mersenne_backend.dominio.bonus_manuale.proietta_bonus_manuali(
        bonus_dominio, revisioni_dominio
    )
