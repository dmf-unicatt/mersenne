# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente delle consegne di una risposta."""

import datetime as dt
import enum
import typing

import tortoise.backends.base.client
import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.problema
import mersenne_backend.persistenza
import mersenne_backend.persistenza.punto_gara

if typing.TYPE_CHECKING:
    import mersenne_backend.persistenza.contesto_proiezione  # noqa: TC004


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
    sequenza = tortoise.fields.IntField()
    tempo_gara_millisecondi = tortoise.fields.IntField()
    consegnata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta(tortoise.models.Model.Meta):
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
    squadra = tortoise.fields.ForeignKeyField(
        "modelli.Squadra",
        related_name="revisioni_consegne_squadra",
        null=True,
        on_delete=tortoise.fields.OnDelete.RESTRICT,
        source_field="squadra_id",
    )
    problema_id = tortoise.fields.IntField(null=True)
    risposta_consegnata = tortoise.fields.IntField(null=True)
    sequenza = tortoise.fields.IntField()
    tempo_gara_millisecondi = tortoise.fields.IntField(null=True)
    revisione_precedente = tortoise.fields.ForeignKeyField(
        "modelli.RevisioneConsegna",
        related_name="sostituita_da",
        null=True,
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta(tortoise.models.Model.Meta):
        """Vincoli della cronologia persistita."""

        unique_together = (("gara", "sequenza"),)


async def proietta_consegne(
    gara_id: int,
    problemi: list[mersenne_backend.dominio.problema.Problema],
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
    *,
    contesto_operativo: (
        mersenne_backend.persistenza.contesto_proiezione.ContestoDatiOperativi
        | None
    ) = None,
) -> list[mersenne_backend.dominio.consegna.Consegna]:
    """Proietta le consegne attive del database applicando le revisioni."""
    limite_sequenza = punto_proiezione.sequenza
    if contesto_operativo is None:
        query_consegne = Consegna.filter(gara_id=gara_id)
        query_revisioni = RevisioneConsegna.filter(gara_id=gara_id)
        if connessione is not None:
            query_consegne = query_consegne.using_db(connessione)
            query_revisioni = query_revisioni.using_db(connessione)
        consegne = await query_consegne
        revisioni = await query_revisioni
    else:
        contesto_operativo.verifica_punto(gara_id, punto_proiezione)
        consegne = contesto_operativo.consegne
        revisioni = contesto_operativo.revisioni_consegne
    if limite_sequenza is not None:
        consegne = [
            consegna
            for consegna in consegne
            if consegna.sequenza <= limite_sequenza
        ]
        revisioni = [
            revisione
            for revisione in revisioni
            if revisione.sequenza <= limite_sequenza
        ]
    consegne_dominio = [
        mersenne_backend.dominio.consegna.Consegna(
            id=consegna.id,
            problema_id=typing.cast("int", consegna.__dict__["problema_id"]),
            risposta_consegnata=consegna.risposta_consegnata,
            corretta=None,
            sequenza=consegna.sequenza,
            tempo_gara=consegna.tempo_gara,
            squadra_id=typing.cast("int", consegna.__dict__["squadra_id"]),
        )
        for consegna in consegne
    ]
    revisioni_dominio = [
        mersenne_backend.dominio.consegna.RevisioneConsegna(
            id=revisione.id,
            consegna_id=typing.cast("int", revisione.__dict__["consegna_id"]),
            tipo=mersenne_backend.dominio.consegna.TipoRevisioneConsegna(
                revisione.tipo.value
            ),
            squadra_id=typing.cast(
                "int | None", revisione.__dict__["squadra_id"]
            ),
            problema_id=revisione.problema_id,
            risposta_consegnata=revisione.risposta_consegnata,
            sequenza=revisione.sequenza,
            tempo_gara=(
                None
                if revisione.tempo_gara_millisecondi is None
                else dt.timedelta(
                    milliseconds=revisione.tempo_gara_millisecondi
                )
            ),
            revisione_precedente_id=typing.cast(
                "int | None", revisione.__dict__["revisione_precedente_id"]
            ),
        )
        for revisione in revisioni
    ]
    return mersenne_backend.dominio.consegna.proietta_consegne(
        consegne_dominio, revisioni_dominio, problemi
    )
