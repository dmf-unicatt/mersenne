# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente minimo dei problemi di una gara."""

import typing

import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.problema
import mersenne_backend.persistenza.consegna


class Problema(tortoise.models.Model):
    """Problema con risposta corretta per una gara."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="problemi",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    num = tortoise.fields.SmallIntField()
    nome = tortoise.fields.CharField(max_length=200)
    risposta_corretta = tortoise.fields.IntField()
    valore_iniziale = tortoise.fields.IntField(default=20)

    class Meta:
        """Vincoli del problema nella singola gara."""

        unique_together = (("gara", "num"),)


async def ricalcola_esiti(
    gara_id: int,
    sequenza_massima: int | None = None,
) -> list[mersenne_backend.dominio.consegna.Consegna]:
    """Ricalcola gli esiti persistiti usando i parametri revisionati."""
    import mersenne_backend.persistenza.revisione_problema

    consegne = await mersenne_backend.persistenza.consegna.proietta_consegne(
        gara_id, sequenza_massima
    )
    problemi = await Problema.filter(gara_id=gara_id).order_by("num")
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
