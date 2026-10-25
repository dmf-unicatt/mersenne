# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente di una gara."""

import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.gara
import mersenne_backend.persistenza
import mersenne_backend.persistenza.punto_gara


class Gara(tortoise.models.Model):
    """Configurazione di una gara."""

    id = tortoise.fields.IntField(primary_key=True)
    nome = tortoise.fields.CharField(max_length=200)
    durata_secondi = tortoise.fields.IntField(default=120 * 60)
    durata_crescita_secondi = tortoise.fields.IntField(default=100 * 60)
    durata_oscuramento_secondi = tortoise.fields.IntField(default=0)
    intervallo_incremento_punti_problema_secondi = tortoise.fields.IntField(
        default=60
    )
    incremento_punti_problema_per_intervallo = tortoise.fields.IntField(
        default=1
    )
    blocco_incremento_punti_problema_dopo_soluzioni_corrette = (
        tortoise.fields.IntField(default=2, null=True)
    )
    incremento_punti_problema_per_risposta_errata = tortoise.fields.IntField(
        default=2
    )
    blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette = tortoise.fields.IntField(  # noqa: E501
        default=1, null=True
    )
    max_risposte_errate_per_squadra_per_incremento_punti_problema = (
        tortoise.fields.IntField(default=1, null=True)
    )
    penalita_punti_squadra_per_risposta_errata = tortoise.fields.IntField(
        default=10
    )
    bonus_punti_per_ordine_risposte_corrette = tortoise.fields.JSONField(
        default=lambda: [20, 15, 10, 5, 3]
    )
    bonus_punti_per_soluzione_completa = tortoise.fields.JSONField(
        default=lambda: [50, 40, 30, 20, 10]
    )
    criteri_spareggio = tortoise.fields.JSONField(
        default=lambda: [
            "punteggio_jolly",
            "punteggi_problemi",
            "numero_squadra",
        ]
    )
    punti_iniziali_squadra = tortoise.fields.IntField(null=True)
    moltiplicatore_jolly = tortoise.fields.IntField(default=2)
    criterio_assegnazione_premi = tortoise.fields.CharField(
        max_length=64, null=True
    )
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)
    inseritori = tortoise.fields.ManyToManyField(
        "modelli.Utente",
        related_name="gare_inserite",
    )


class RevisioneGara(tortoise.models.Model):
    """Revisione di uno o più parametri della gara."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="revisioni_parametri",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    inseritore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="revisioni_parametri_gara_effettuate",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    durata_secondi = tortoise.fields.IntField(null=True)
    durata_crescita_secondi = tortoise.fields.IntField(null=True)
    durata_oscuramento_secondi = tortoise.fields.IntField(null=True)
    intervallo_incremento_punti_problema_secondi = tortoise.fields.IntField(
        null=True
    )
    incremento_punti_problema_per_intervallo = tortoise.fields.IntField(
        null=True
    )
    blocco_incremento_punti_problema_dopo_soluzioni_corrette = (
        tortoise.fields.IntField(null=True)
    )
    incremento_punti_problema_per_risposta_errata = tortoise.fields.IntField(
        null=True
    )
    blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette = tortoise.fields.IntField(  # noqa: E501
        null=True
    )
    max_risposte_errate_per_squadra_per_incremento_punti_problema = (
        tortoise.fields.IntField(null=True)
    )
    penalita_punti_squadra_per_risposta_errata = tortoise.fields.IntField(
        null=True
    )
    bonus_punti_per_ordine_risposte_corrette = tortoise.fields.JSONField(
        null=True
    )
    bonus_punti_per_soluzione_completa = tortoise.fields.JSONField(null=True)
    criteri_spareggio = tortoise.fields.JSONField(null=True)
    punti_iniziali_squadra = tortoise.fields.IntField(null=True)
    moltiplicatore_jolly = tortoise.fields.IntField(null=True)
    criterio_assegnazione_premi = tortoise.fields.CharField(
        max_length=64, null=True
    )
    campi_modificati = tortoise.fields.JSONField(default=list)
    sequenza = tortoise.fields.IntField()
    revisione_precedente = tortoise.fields.ForeignKeyField(
        "modelli.RevisioneGara",
        related_name="sostituita_da",
        null=True,
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia persistita."""

        unique_together = (("gara", "sequenza"),)


async def proietta_gara(
    gara: Gara,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> mersenne_backend.dominio.gara.Gara:
    """Applica le revisioni alla configurazione di gara."""
    limite_sequenza = punto_proiezione.sequenza
    configurazione = mersenne_backend.dominio.gara.Gara(
        durata_secondi=gara.durata_secondi,
        durata_crescita_secondi=gara.durata_crescita_secondi,
        durata_oscuramento_secondi=gara.durata_oscuramento_secondi,
        intervallo_incremento_punti_problema_secondi=(
            gara.intervallo_incremento_punti_problema_secondi
        ),
        incremento_punti_problema_per_intervallo=(
            gara.incremento_punti_problema_per_intervallo
        ),
        blocco_incremento_punti_problema_dopo_soluzioni_corrette=(
            gara.blocco_incremento_punti_problema_dopo_soluzioni_corrette
        ),
        incremento_punti_problema_per_risposta_errata=(
            gara.incremento_punti_problema_per_risposta_errata
        ),
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=(
            gara.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
        ),
        max_risposte_errate_per_squadra_per_incremento_punti_problema=(
            gara.max_risposte_errate_per_squadra_per_incremento_punti_problema
        ),
        penalita_punti_squadra_per_risposta_errata=(
            gara.penalita_punti_squadra_per_risposta_errata
        ),
        bonus_punti_per_ordine_risposte_corrette=tuple(
            gara.bonus_punti_per_ordine_risposte_corrette
        ),
        bonus_punti_per_soluzione_completa=tuple(
            gara.bonus_punti_per_soluzione_completa
        ),
        criteri_spareggio=tuple(gara.criteri_spareggio),
        punti_iniziali_squadra=gara.punti_iniziali_squadra,
        moltiplicatore_jolly=gara.moltiplicatore_jolly,
        criterio_assegnazione_premi=gara.criterio_assegnazione_premi,
    )
    revisioni = await RevisioneGara.filter(gara_id=gara.id).order_by("sequenza")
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
            mersenne_backend.dominio.gara.RevisioneGara(
                id=revisione.id,
                sequenza=revisione.sequenza,
                revisione_precedente_id=(
                    None if sostituita is None else sostituita.id
                ),
                campi_modificati=tuple(revisione.campi_modificati),
                durata_secondi=revisione.durata_secondi,
                durata_crescita_secondi=revisione.durata_crescita_secondi,
                durata_oscuramento_secondi=revisione.durata_oscuramento_secondi,
                intervallo_incremento_punti_problema_secondi=(
                    revisione.intervallo_incremento_punti_problema_secondi
                ),
                incremento_punti_problema_per_intervallo=(
                    revisione.incremento_punti_problema_per_intervallo
                ),
                blocco_incremento_punti_problema_dopo_soluzioni_corrette=(
                    revisione.blocco_incremento_punti_problema_dopo_soluzioni_corrette
                ),
                incremento_punti_problema_per_risposta_errata=(
                    revisione.incremento_punti_problema_per_risposta_errata
                ),
                blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=(
                    revisione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
                ),
                max_risposte_errate_per_squadra_per_incremento_punti_problema=(
                    revisione.max_risposte_errate_per_squadra_per_incremento_punti_problema
                ),
                penalita_punti_squadra_per_risposta_errata=(
                    revisione.penalita_punti_squadra_per_risposta_errata
                ),
                bonus_punti_per_ordine_risposte_corrette=(
                    None
                    if revisione.bonus_punti_per_ordine_risposte_corrette
                    is None
                    else tuple(
                        revisione.bonus_punti_per_ordine_risposte_corrette
                    )
                ),
                bonus_punti_per_soluzione_completa=(
                    None
                    if revisione.bonus_punti_per_soluzione_completa is None
                    else tuple(revisione.bonus_punti_per_soluzione_completa)
                ),
                criteri_spareggio=(
                    None
                    if revisione.criteri_spareggio is None
                    else tuple(revisione.criteri_spareggio)
                ),
                punti_iniziali_squadra=revisione.punti_iniziali_squadra,
                moltiplicatore_jolly=revisione.moltiplicatore_jolly,
                criterio_assegnazione_premi=revisione.criterio_assegnazione_premi,
            )
        )
    return mersenne_backend.dominio.gara.proietta_gara(
        configurazione, revisioni_dominio
    )
