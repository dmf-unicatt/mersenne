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
import mersenne_backend.persistenza.revisione_problema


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
        mersenne_backend.dominio.consegna.ConsegnaEvento(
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


async def proietta_consegne_con_esiti_effettivi_gara(
    gara_id: int,
    sequenza_massima: int | None = None,
) -> list[mersenne_backend.dominio.consegna.ConsegnaEvento]:
    """Restituisce le consegne con gli esiti dei problemi effettivi."""
    consegne = await proietta_consegne_effettive_gara(gara_id, sequenza_massima)
    problemi = await mersenne_backend.persistenza.problema.Problema.filter(
        gara_id=gara_id
    ).order_by("num")
    parametri_iniziali = {
        problema.id: mersenne_backend.dominio.problema.ParametriProblema(
            num=problema.num,
            nome=problema.nome,
            risposta_corretta=problema.risposta_corretta,
            valore_iniziale=problema.valore_iniziale,
        )
        for problema in problemi
    }
    revisioni = await mersenne_backend.persistenza.revisione_problema.RevisioneParametriProblema.filter(  # noqa: E501
        gara_id=gara_id
    ).order_by("sequenza")
    if sequenza_massima is not None:
        revisioni = [
            revisione
            for revisione in revisioni
            if revisione.sequenza <= sequenza_massima
        ]
    revisioni_dominio: dict[
        int, list[mersenne_backend.dominio.problema.RevisioneParametri]
    ] = {}
    for revisione in revisioni:
        await revisione.fetch_related("sostituisce")
        precedente = revisione.sostituisce
        revisione_dominio = (
            mersenne_backend.dominio.problema.RevisioneParametri(
                id=revisione.id,
                num=None,
                nome=revisione.nome,
                risposta_corretta=revisione.risposta_corretta,
                valore_iniziale=revisione.valore_iniziale,
                sequenza=revisione.sequenza,
                sostituisce_id=None if precedente is None else precedente.id,
            )
        )
        problema_id = typing.cast("int", revisione.__dict__["problema_id"])
        revisioni_dominio.setdefault(problema_id, []).append(revisione_dominio)
    return mersenne_backend.dominio.problema.ricalcola_esiti(
        consegne,
        parametri_iniziali,
        revisioni_dominio,
    )
