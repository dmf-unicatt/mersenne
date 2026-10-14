# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Configurazione delle regole variabili di una gara."""

import dataclasses


@dataclasses.dataclass
class ConfigurazioneGara:
    """Parametri che distinguono una gara da un'altra."""

    durata_secondi: int = 120 * 60
    durata_crescita_secondi: int = 100 * 60
    incremento_punti_problema_per_minuto: int = 1
    deriva: int | None = 2
    deriva_errate: int | None = 0
    incremento_punti_problema_per_risposta_errata: int = 2
    penalita_punti_squadra_per_risposta_errata: int = 10
    punti_iniziali_squadra: int | None = None
    moltiplicatore_jolly: int = 2

    def __post_init__(self) -> None:
        """Controlla i vincoli minimi della configurazione."""
        campi_non_negativi = (
            self.durata_secondi,
            self.durata_crescita_secondi,
            self.incremento_punti_problema_per_minuto,
            self.incremento_punti_problema_per_risposta_errata,
            self.penalita_punti_squadra_per_risposta_errata,
        )
        if any(valore < 0 for valore in campi_non_negativi):
            raise ValueError("I punteggi e i tempi non possono essere negativi")
        if (
            self.punti_iniziali_squadra is not None
            and self.punti_iniziali_squadra < 0
        ):
            raise ValueError(
                "I punti iniziali della squadra non possono essere negativi"
            )
        if self.durata_crescita_secondi > self.durata_secondi:
            raise ValueError("La crescita non può durare più della gara")
        if self.deriva is not None and self.deriva < 1:
            raise ValueError("La deriva deve essere almeno uno")
        if self.deriva_errate is not None and self.deriva_errate < 0:
            raise ValueError(
                "La deriva delle risposte errate non può essere negativa"
            )
        if self.moltiplicatore_jolly < 1:
            raise ValueError("Il moltiplicatore del jolly deve essere positivo")
