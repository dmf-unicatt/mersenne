# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modelli persistenti e proiezione dei jolly."""

import datetime as dt
import enum
import typing

import tortoise.backends.base
import tortoise.backends.base.client
import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.jolly
import mersenne_backend.persistenza
import mersenne_backend.persistenza.punto_gara

if typing.TYPE_CHECKING:
    import mersenne_backend.persistenza.contesto_proiezione  # noqa: TC004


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

    class Meta(tortoise.models.Model.Meta):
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
    tipo = tortoise.fields.CharEnumField(TipoRevisioneJolly, max_length=20)
    squadra = tortoise.fields.ForeignKeyField(
        "modelli.Squadra",
        related_name="revisioni_jolly_squadra",
        null=True,
        on_delete=tortoise.fields.OnDelete.RESTRICT,
        source_field="squadra_id",
    )
    problema_id = tortoise.fields.IntField(null=True)
    tempo_gara_millisecondi = tortoise.fields.IntField(null=True)
    sequenza = tortoise.fields.IntField()
    revisione_precedente = tortoise.fields.ForeignKeyField(
        "modelli.RevisioneJolly",
        related_name="sostituita_da",
        null=True,
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta(tortoise.models.Model.Meta):
        """Vincoli della cronologia persistita."""

        unique_together = (("gara", "sequenza"),)


async def proietta_jolly(
    gara_id: int,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
    *,
    contesto_operativo: (
        mersenne_backend.persistenza.contesto_proiezione.ContestoDatiOperativi
        | None
    ) = None,
) -> list[mersenne_backend.dominio.jolly.Jolly]:
    """Carica e proietta i jolly attivi applicando le revisioni ordinate."""
    limite_sequenza = punto_proiezione.sequenza
    if contesto_operativo is None:
        query_jolly = Jolly.filter(gara_id=gara_id)
        query_revisioni = RevisioneJolly.filter(gara_id=gara_id)
        if connessione is not None:
            query_jolly = query_jolly.using_db(connessione)
            query_revisioni = query_revisioni.using_db(connessione)
        jolly_persistiti = await query_jolly
        revisioni = await query_revisioni
    else:
        contesto_operativo.verifica_punto(gara_id, punto_proiezione)
        jolly_persistiti = contesto_operativo.jolly
        revisioni = contesto_operativo.revisioni_jolly
    jolly_dominio = [
        mersenne_backend.dominio.jolly.Jolly(
            id=jolly_persistito.id,
            squadra_id=typing.cast(
                "int", jolly_persistito.__dict__["squadra_id"]
            ),
            problema_id=jolly_persistito.problema_id,
            tempo_gara=dt.timedelta(
                milliseconds=jolly_persistito.tempo_gara_millisecondi
            ),
            sequenza=jolly_persistito.sequenza,
        )
        for jolly_persistito in jolly_persistiti
        if limite_sequenza is None
        or jolly_persistito.sequenza <= limite_sequenza
    ]
    revisioni_dominio = [
        mersenne_backend.dominio.jolly.RevisioneJolly(
            id=revisione.id,
            jolly_id=typing.cast("int", revisione.__dict__["jolly_id"]),
            tipo=mersenne_backend.dominio.jolly.TipoRevisioneJolly(
                revisione.tipo.value
            ),
            squadra_id=typing.cast(
                "int | None", revisione.__dict__["squadra_id"]
            ),
            problema_id=revisione.problema_id,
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
        if limite_sequenza is None or revisione.sequenza <= limite_sequenza
    ]
    return mersenne_backend.dominio.jolly.proietta_jolly(
        jolly_dominio, revisioni_dominio
    )
