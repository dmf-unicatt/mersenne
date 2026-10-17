# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente delle consegne di una risposta."""

import datetime as dt
import typing

import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.problema
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.revisione_consegna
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


async def eventi_effettivi_gara(
    gara_id: int,
) -> list[mersenne_backend.dominio.consegna.ConsegnaEvento]:
    """Carica gli eventi di consegna attivi dopo le revisioni."""
    consegne = await Consegna.filter(gara_id=gara_id).prefetch_related(
        "squadra"
    )
    revisioni = await mersenne_backend.persistenza.revisione_consegna.RevisioneConsegna.filter(  # noqa: E501
        gara_id=gara_id
    )
    eventi = [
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
        mersenne_backend.dominio.consegna.RevisioneEvento(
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
        eventi, revisioni_dominio
    )


async def eventi_con_esiti_effettivi_gara(
    gara_id: int,
) -> list[mersenne_backend.dominio.consegna.ConsegnaEvento]:
    """Ricalcola gli esiti dopo aver applicato le revisioni dei problemi."""
    eventi = await eventi_effettivi_gara(gara_id)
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
        eventi,
        parametri_iniziali,
        revisioni_dominio,
    )
