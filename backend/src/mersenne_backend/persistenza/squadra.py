# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente e proiezione delle squadre."""

import typing

import tortoise.backends.base.client
import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.squadra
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
        "modelli.Utente", related_name="squadre_inserite"
    )

    class Meta:
        """Vincoli della squadra nella singola gara."""

        unique_together = (("gara", "num"),)


class RevisioneUnariaSquadra(tortoise.models.Model):
    """Modifica storica e parziale di una squadra."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="revisioni_unarie_squadre",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    squadra = tortoise.fields.ForeignKeyField(
        "modelli.Squadra",
        related_name="revisioni_unarie",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    amministratore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="revisioni_unarie_squadre_effettuate",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    tipo = tortoise.fields.CharEnumField(
        mersenne_backend.dominio.squadra.TipoOperazioneRevisioneSquadra,
        default=mersenne_backend.dominio.squadra.TipoOperazioneRevisioneSquadra.MODIFICA,
    )
    num = tortoise.fields.SmallIntField(null=True)
    nome = tortoise.fields.CharField(max_length=200, null=True)
    ospite = tortoise.fields.BooleanField(null=True)
    sequenza = tortoise.fields.IntField()
    revisione_precedente_tipo = tortoise.fields.CharField(
        max_length=20, null=True
    )
    revisione_precedente_id = tortoise.fields.IntField(null=True)
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia persistita."""

        unique_together = (("gara", "sequenza"),)


class RevisioneMultiariaSquadra(tortoise.models.Model):
    """Modifica storica e atomica di più squadre."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="revisioni_multiarie_squadre",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    amministratore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="revisioni_multiarie_squadre_effettuate",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    squadre_id = tortoise.fields.JSONField()
    num = tortoise.fields.JSONField()
    nomi = tortoise.fields.JSONField()
    ospiti = tortoise.fields.JSONField()
    sequenza = tortoise.fields.IntField()
    revisioni_precedenti_tipo = tortoise.fields.JSONField()
    revisioni_precedenti_id = tortoise.fields.JSONField()
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia persistita."""

        unique_together = (("gara", "sequenza"),)


async def proietta_squadre(
    gara_id: int,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
) -> list[mersenne_backend.dominio.squadra.Squadra]:
    """Proietta le squadre persistite applicando le revisioni miste."""
    squadre_query = Squadra.filter(gara_id=gara_id)
    revisioni_unarie_query = RevisioneUnariaSquadra.filter(gara_id=gara_id)
    revisioni_multiarie_query = RevisioneMultiariaSquadra.filter(
        gara_id=gara_id
    )
    if connessione is not None:
        squadre_query = squadre_query.using_db(connessione)
        revisioni_unarie_query = revisioni_unarie_query.using_db(connessione)
        revisioni_multiarie_query = revisioni_multiarie_query.using_db(
            connessione
        )
    squadre = await squadre_query
    revisioni_unarie = await revisioni_unarie_query.order_by("sequenza")
    revisioni_multiarie = await revisioni_multiarie_query.order_by("sequenza")
    if punto_proiezione.sequenza is not None:
        revisioni_unarie = [
            revisione
            for revisione in revisioni_unarie
            if revisione.sequenza <= punto_proiezione.sequenza
        ]
        revisioni_multiarie = [
            revisione
            for revisione in revisioni_multiarie
            if revisione.sequenza <= punto_proiezione.sequenza
        ]
    return mersenne_backend.dominio.squadra.proietta_squadre(
        [
            mersenne_backend.dominio.squadra.Squadra(
                id=squadra.id,
                num=squadra.num,
                nome=squadra.nome,
                ospite=squadra.ospite,
            )
            for squadra in squadre
        ],
        [
            mersenne_backend.dominio.squadra.RevisioneUnariaSquadra(
                id=revisione.id,
                squadra_id=typing.cast("int", revisione.__dict__["squadra_id"]),
                num=revisione.num,
                nome=revisione.nome,
                ospite=revisione.ospite,
                sequenza=revisione.sequenza,
                revisione_precedente_tipo=(
                    None
                    if revisione.revisione_precedente_tipo is None
                    else mersenne_backend.dominio.squadra.TipoRevisioneSquadra(
                        revisione.revisione_precedente_tipo
                    )
                ),
                revisione_precedente_id=revisione.revisione_precedente_id,
                tipo=mersenne_backend.dominio.squadra.TipoOperazioneRevisioneSquadra(
                    revisione.tipo.value
                ),
            )
            for revisione in revisioni_unarie
        ],
        [
            mersenne_backend.dominio.squadra.RevisioneMultiariaSquadra(
                id=revisione.id,
                squadre_id=tuple(revisione.squadre_id),
                num=tuple(revisione.num),
                nomi=tuple(revisione.nomi),
                ospiti=tuple(revisione.ospiti),
                sequenza=revisione.sequenza,
                revisioni_precedenti_tipo=tuple(
                    None
                    if tipo is None
                    else mersenne_backend.dominio.squadra.TipoRevisioneSquadra(
                        tipo
                    )
                    for tipo in revisione.revisioni_precedenti_tipo
                ),
                revisioni_precedenti_id=tuple(
                    revisione.revisioni_precedenti_id
                ),
            )
            for revisione in revisioni_multiarie
        ],
    )


async def proietta_squadra(
    squadra: Squadra,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> mersenne_backend.dominio.squadra.Squadra:
    """Proietta una squadra usando la cronologia collettiva."""
    squadre = await proietta_squadre(
        typing.cast("int", squadra.__dict__["gara_id"]), punto_proiezione
    )
    return next(elemento for elemento in squadre if elemento.id == squadra.id)
