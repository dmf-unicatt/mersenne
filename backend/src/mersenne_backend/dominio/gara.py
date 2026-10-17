# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Configurazione delle regole variabili di una gara."""

import dataclasses
import typing


@dataclasses.dataclass(frozen=True)
class RevisioneConfigurazioneGara:
    """Modifica storica di uno o più parametri della gara."""

    id: int
    sequenza: int
    sostituisce_id: int | None
    campi_modificati: tuple[str, ...]
    durata_secondi: int | None = None
    durata_crescita_secondi: int | None = None
    durata_oscuramento_secondi: int | None = None
    incremento_punti_problema_per_minuto: int | None = None
    deriva: int | None = None
    deriva_errate: int | None = None
    incremento_punti_problema_per_risposta_errata: int | None = None
    penalita_punti_squadra_per_risposta_errata: int | None = None
    bonus_punti_per_ordine_risposte_corrette: tuple[int, ...] | None = None
    bonus_punti_per_soluzione_completa: tuple[int, ...] | None = None
    criteri_spareggio: tuple[str, ...] | None = None
    punti_iniziali_squadra: int | None = None
    moltiplicatore_jolly: int | None = None
    criterio_assegnazione_premi: str | None = None

    def __post_init__(self) -> None:
        """Controlla che i nomi dei campi modificati siano supportati."""
        campi_configurazione = frozenset(
            campo.name for campo in dataclasses.fields(ConfigurazioneGara)
        )
        campi_non_supportati = set(self.campi_modificati) - campi_configurazione
        if campi_non_supportati:
            raise ValueError(
                "Campi della configurazione non supportati: "
                + ", ".join(sorted(campi_non_supportati))
            )
        if not self.campi_modificati:
            raise ValueError("Una revisione deve modificare almeno un campo")


def proietta_configurazione(
    configurazione: "ConfigurazioneGara",
    revisioni: typing.Iterable[RevisioneConfigurazioneGara],
) -> "ConfigurazioneGara":
    """Applica le revisioni alla configurazione in ordine di sequenza."""
    attive: dict[int, RevisioneConfigurazioneGara] = {}
    for revisione in sorted(revisioni, key=lambda evento: evento.sequenza):
        if revisione.sostituisce_id is not None:
            attive.pop(revisione.sostituisce_id, None)
        attive[revisione.id] = revisione

    risultato = configurazione
    for revisione in sorted(
        attive.values(), key=lambda evento: evento.sequenza
    ):
        valori = {
            campo: getattr(revisione, campo)
            for campo in revisione.campi_modificati
        }
        risultato = dataclasses.replace(risultato, **valori)
    return risultato


@dataclasses.dataclass
class ConfigurazioneGara:
    """Parametri che distinguono una gara da un'altra."""

    durata_secondi: int = 120 * 60
    durata_crescita_secondi: int = 100 * 60
    durata_oscuramento_secondi: int = 0
    incremento_punti_problema_per_minuto: int = 1
    deriva: int | None = 2
    deriva_errate: int | None = 0
    incremento_punti_problema_per_risposta_errata: int = 2
    penalita_punti_squadra_per_risposta_errata: int = 10
    bonus_punti_per_ordine_risposte_corrette: tuple[int, ...] = (
        20,
        15,
        10,
        5,
        3,
    )
    bonus_punti_per_soluzione_completa: tuple[int, ...] = (
        50,
        40,
        30,
        20,
        10,
    )
    criteri_spareggio: tuple[str, ...] | None = (
        "punteggio_jolly",
        "punteggi_problemi",
        "numero_squadra",
    )
    punti_iniziali_squadra: int | None = None
    moltiplicatore_jolly: int = 2
    criterio_assegnazione_premi: str | None = None

    def __post_init__(self) -> None:
        """Controlla i vincoli minimi della configurazione."""
        if self.criteri_spareggio is None:
            self.criteri_spareggio = ("numero_squadra",)
        campi_non_negativi = (
            self.durata_secondi,
            self.durata_crescita_secondi,
            self.durata_oscuramento_secondi,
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
        if self.criterio_assegnazione_premi not in {
            None,
            "migliore_risposta_esclusa_prima_classificata",
        }:
            raise ValueError("Criterio di assegnazione premi non supportato")
        if any(
            valore < 0
            for valore in self.bonus_punti_per_ordine_risposte_corrette
        ):
            raise ValueError("I bonus non possono essere negativi")
        if any(
            valore < 0 for valore in self.bonus_punti_per_soluzione_completa
        ):
            raise ValueError("I bonus non possono essere negativi")
        criteri_spareggio_supportati = frozenset(
            {
                "punteggio_jolly",
                "punteggi_risposte_corrette",
                "punteggi_problemi",
                "numero_squadra",
            }
        )
        if any(
            criterio not in criteri_spareggio_supportati
            for criterio in self.criteri_spareggio
        ):
            raise ValueError("Criterio di spareggio non supportato")
        if len(set(self.criteri_spareggio)) != len(self.criteri_spareggio):
            raise ValueError("I criteri di spareggio non possono ripetersi")
