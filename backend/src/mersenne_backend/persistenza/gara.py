# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente minimo di una gara."""

from __future__ import annotations

import datetime as dt
import typing

import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.tempo


class Gara(tortoise.models.Model):
    """Gara con i soli parametri necessari al primo endpoint."""

    id = tortoise.fields.IntField(primary_key=True)
    nome = tortoise.fields.CharField(max_length=200)
    durata_secondi = tortoise.fields.IntField(default=120 * 60)
    durata_crescita_secondi = tortoise.fields.IntField(default=100 * 60)
    incremento_punti_problema_per_minuto = tortoise.fields.IntField(default=1)
    deriva = tortoise.fields.IntField(default=2, null=True)
    deriva_errate = tortoise.fields.IntField(default=0, null=True)
    incremento_punti_problema_per_risposta_errata = tortoise.fields.IntField(
        default=2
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
    iniziata_il = tortoise.fields.DatetimeField(null=True)
    terminata_il = tortoise.fields.DatetimeField(null=True)
    sospensioni = tortoise.fields.JSONField(default=list)
    ultima_sequenza_evento = tortoise.fields.IntField(default=0)
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)
    inseritori = tortoise.fields.ManyToManyField(
        "modelli.Utente",
        related_name="gare_inserite",
    )

    def cronologia_dominio(
        self,
    ) -> mersenne_backend.dominio.tempo.CronologiaGara:
        """Converte la cronologia JSON nella rappresentazione del dominio."""
        sospensioni: list[mersenne_backend.dominio.tempo.SospensioneGara] = []
        for dati in typing.cast("list[list[str | None]]", self.sospensioni):
            inizio, fine = dati
            if inizio is None:
                raise ValueError("L'inizio della sospensione è obbligatorio")
            sospensioni.append(
                mersenne_backend.dominio.tempo.SospensioneGara(
                    inizio=dt.datetime.fromisoformat(inizio),
                    fine=(
                        dt.datetime.fromisoformat(fine)
                        if fine is not None
                        else None
                    ),
                )
            )
        return mersenne_backend.dominio.tempo.CronologiaGara(
            inizio=self.iniziata_il,
            sospensioni=tuple(sospensioni),
        )

    def tempo_di_gara(self, consegnata_il: dt.datetime) -> dt.timedelta | None:
        """Calcola il tempo effettivo di gara per una consegna."""
        return mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
            self.cronologia_dominio(), consegnata_il
        )
