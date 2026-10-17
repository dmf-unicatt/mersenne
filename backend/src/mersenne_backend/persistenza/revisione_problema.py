# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Revisioni storiche dei parametri di un problema."""

import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.problema
import mersenne_backend.persistenza.problema


class RevisioneParametriProblema(tortoise.models.Model):
    """Modifica storica, anche parziale, dei parametri di un problema."""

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
    sostituisce = tortoise.fields.ForeignKeyField(
        "modelli.RevisioneParametriProblema",
        related_name="sostituita_da",
        null=True,
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia persistita."""

        unique_together = (("gara", "sequenza"),)


async def parametri_effettivi(
    problema: mersenne_backend.persistenza.problema.Problema,
) -> mersenne_backend.dominio.problema.ParametriProblema:
    """Carica i parametri effettivi applicando le revisioni storiche."""
    revisioni = await RevisioneParametriProblema.filter(
        problema_id=problema.id
    ).order_by("sequenza")
    revisioni_dominio = []
    for revisione in revisioni:
        await revisione.fetch_related("sostituisce")
        sostituita = revisione.sostituisce
        revisioni_dominio.append(
            mersenne_backend.dominio.problema.RevisioneParametri(
                num=revisione.num,
                nome=revisione.nome,
                risposta_corretta=revisione.risposta_corretta,
                valore_iniziale=revisione.valore_iniziale,
                sequenza=revisione.sequenza,
                id=revisione.id,
                sostituisce_id=None if sostituita is None else sostituita.id,
            )
        )
    return mersenne_backend.dominio.problema.proietta_parametri(
        mersenne_backend.dominio.problema.ParametriProblema(
            num=problema.num,
            nome=problema.nome,
            risposta_corretta=problema.risposta_corretta,
            valore_iniziale=problema.valore_iniziale,
        ),
        revisioni_dominio,
    )
