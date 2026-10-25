# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente e proiezione dei parametri di un problema."""

import typing

import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.problema
import mersenne_backend.persistenza
import mersenne_backend.persistenza.punto_gara


class Problema(tortoise.models.Model):
    """Problema persistito con i parametri originari della gara."""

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


class RevisioneProblema(tortoise.models.Model):
    """Modifica storica e parziale dei parametri di un problema."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="revisioni_risposte_problemi",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    problema = tortoise.fields.ForeignKeyField(
        "modelli.Problema",
        related_name="revisioni_risposta",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    inseritore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="revisioni_risposte_problemi_effettuate",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    num = tortoise.fields.SmallIntField(null=True)
    nome = tortoise.fields.CharField(max_length=200, null=True)
    risposta_corretta = tortoise.fields.IntField(null=True)
    valore_iniziale = tortoise.fields.IntField(null=True)
    sequenza = tortoise.fields.IntField()
    revisione_precedente = tortoise.fields.ForeignKeyField(
        "modelli.RevisioneProblema",
        related_name="sostituita_da",
        null=True,
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia persistita."""

        unique_together = (("gara", "sequenza"),)


async def proietta_problema(
    problema: Problema,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> mersenne_backend.dominio.problema.Problema:
    """Carica e proietta i parametri effettivi del problema."""
    limite_sequenza = punto_proiezione.sequenza
    revisioni = await RevisioneProblema.filter(
        problema_id=problema.id
    ).order_by("sequenza")
    if limite_sequenza is not None:
        revisioni = [
            revisione
            for revisione in revisioni
            if revisione.sequenza <= limite_sequenza
        ]
    revisioni_dominio = []
    for revisione in revisioni:
        await revisione.fetch_related("revisione_precedente")
        sostituita = revisione.revisione_precedente
        revisioni_dominio.append(
            mersenne_backend.dominio.problema.RevisioneProblema(
                num=revisione.num,
                nome=revisione.nome,
                risposta_corretta=revisione.risposta_corretta,
                valore_iniziale=revisione.valore_iniziale,
                sequenza=revisione.sequenza,
                id=revisione.id,
                revisione_precedente_id=(
                    None if sostituita is None else sostituita.id
                ),
            )
        )
    return mersenne_backend.dominio.problema.proietta_problema(
        mersenne_backend.dominio.problema.Problema(
            id=problema.id,
            num=problema.num,
            nome=problema.nome,
            risposta_corretta=problema.risposta_corretta,
            valore_iniziale=problema.valore_iniziale,
        ),
        revisioni_dominio,
    )


async def proietta_problemi(
    gara_id: int,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> list[mersenne_backend.dominio.problema.Problema]:
    """Proietta tutti i problemi di una gara con le revisioni effettive."""
    limite_sequenza = punto_proiezione.sequenza
    problemi = await Problema.filter(gara_id=gara_id)
    revisioni = await RevisioneProblema.filter(gara_id=gara_id).order_by(
        "sequenza"
    )
    if limite_sequenza is not None:
        revisioni = [
            revisione
            for revisione in revisioni
            if revisione.sequenza <= limite_sequenza
        ]
    revisioni_per_problema: dict[
        int, list[mersenne_backend.dominio.problema.RevisioneProblema]
    ] = {}
    for revisione in revisioni:
        await revisione.fetch_related("revisione_precedente")
        revisioni_per_problema.setdefault(
            typing.cast("int", revisione.__dict__["problema_id"]), []
        ).append(
            mersenne_backend.dominio.problema.RevisioneProblema(
                num=revisione.num,
                nome=revisione.nome,
                risposta_corretta=revisione.risposta_corretta,
                valore_iniziale=revisione.valore_iniziale,
                sequenza=revisione.sequenza,
                id=revisione.id,
                revisione_precedente_id=(
                    None
                    if revisione.revisione_precedente is None
                    else revisione.revisione_precedente.id
                ),
            )
        )
    problemi_dominio = [
        mersenne_backend.dominio.problema.Problema(
            id=problema.id,
            num=problema.num,
            nome=problema.nome,
            risposta_corretta=problema.risposta_corretta,
            valore_iniziale=problema.valore_iniziale,
        )
        for problema in problemi
    ]
    return mersenne_backend.dominio.problema.proietta_problemi(
        problemi_dominio,
        revisioni_per_problema,
    )
