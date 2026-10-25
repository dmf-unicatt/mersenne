# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello e proiezione di una gara."""

import dataclasses
import typing


@dataclasses.dataclass
class Gara:
    """Configurazione di una gara."""

    durata_secondi: int = 120 * 60
    durata_crescita_secondi: int = 100 * 60
    durata_oscuramento_secondi: int = 0
    intervallo_incremento_punti_problema_secondi: int = 60
    incremento_punti_problema_per_intervallo: int = 1
    blocco_incremento_punti_problema_dopo_soluzioni_corrette: int | None = 2
    incremento_punti_problema_per_risposta_errata: int = 2
    blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette: (  # noqa: E501
        int | None
    ) = 1
    max_risposte_errate_per_squadra_per_incremento_punti_problema: (
        int | None
    ) = 1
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
    )
    punti_iniziali_squadra: int | None = None
    moltiplicatore_jolly: int = 2
    criterio_assegnazione_premi: str | None = None

    def __post_init__(self) -> None:
        """Controlla i vincoli minimi della configurazione."""
        if self.criteri_spareggio is None:
            self.criteri_spareggio = (
                "punteggio_jolly",
                "punteggi_problemi",
            )
        campi_non_negativi = (
            self.durata_secondi,
            self.durata_crescita_secondi,
            self.durata_oscuramento_secondi,
            self.intervallo_incremento_punti_problema_secondi,
            self.incremento_punti_problema_per_intervallo,
            self.incremento_punti_problema_per_risposta_errata,
            self.penalita_punti_squadra_per_risposta_errata,
        )
        if any(valore < 0 for valore in campi_non_negativi):
            raise ValueError("I punteggi e i tempi non possono essere negativi")
        if self.intervallo_incremento_punti_problema_secondi <= 0:
            raise ValueError("L'intervallo di incremento deve essere positivo")
        if (
            self.punti_iniziali_squadra is not None
            and self.punti_iniziali_squadra < 0
        ):
            raise ValueError(
                "I punti iniziali della squadra non possono essere negativi"
            )
        if self.durata_crescita_secondi > self.durata_secondi:
            raise ValueError("La crescita non può durare più della gara")
        if (
            self.blocco_incremento_punti_problema_dopo_soluzioni_corrette
            is not None
            and self.blocco_incremento_punti_problema_dopo_soluzioni_corrette
            < 1
        ):
            raise ValueError(
                "Il blocco dell'incremento temporale deve essere almeno uno"
            )
        if (
            self.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
            is not None
            and self.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette  # noqa: E501
            < 0
        ):
            raise ValueError(
                "Il blocco dell'incremento per errore non può essere negativo"
            )
        if (
            self.max_risposte_errate_per_squadra_per_incremento_punti_problema
            is not None
            and self.max_risposte_errate_per_squadra_per_incremento_punti_problema  # noqa: E501
            < 0
        ):
            raise ValueError(
                "Il limite delle risposte errate per squadra non può essere "
                "negativo"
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
                "numero_problemi_risolti",
                "numero_risposte_errate",
            }
        )
        if any(
            criterio not in criteri_spareggio_supportati
            for criterio in self.criteri_spareggio
        ):
            raise ValueError("Criterio di spareggio non supportato")
        if len(set(self.criteri_spareggio)) != len(self.criteri_spareggio):
            raise ValueError("I criteri di spareggio non possono ripetersi")


@dataclasses.dataclass(frozen=True)
class RevisioneGara:
    """Revisione di uno o più parametri della gara."""

    id: int
    sequenza: int
    revisione_precedente_id: int | None
    campi_modificati: tuple[str, ...]
    durata_secondi: int | None = None
    durata_crescita_secondi: int | None = None
    durata_oscuramento_secondi: int | None = None
    intervallo_incremento_punti_problema_secondi: int | None = None
    incremento_punti_problema_per_intervallo: int | None = None
    blocco_incremento_punti_problema_dopo_soluzioni_corrette: int | None = None
    incremento_punti_problema_per_risposta_errata: int | None = None
    blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette: (  # noqa: E501
        int | None
    ) = None
    max_risposte_errate_per_squadra_per_incremento_punti_problema: (
        int | None
    ) = None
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
            campo.name for campo in dataclasses.fields(Gara)
        )
        campi_non_supportati = set(self.campi_modificati) - campi_configurazione
        if campi_non_supportati:
            raise ValueError(
                "Campi della configurazione non supportati: "
                + ", ".join(sorted(campi_non_supportati))
            )
        if not self.campi_modificati:
            raise ValueError("Una revisione deve modificare almeno un campo")


def proietta_gara(
    configurazione: Gara,
    revisioni: typing.Iterable[RevisioneGara],
) -> Gara:
    """Applica le revisioni alla configurazione di gara."""
    attive: dict[int, tuple[RevisioneGara, Gara]] = {}
    for revisione in sorted(
        revisioni, key=lambda revisione: revisione.sequenza
    ):
        stato_precedente = (
            attive.get(revisione.revisione_precedente_id)
            if revisione.revisione_precedente_id is not None
            else None
        )
        if (
            revisione.revisione_precedente_id is not None
            and stato_precedente is None
        ):
            continue
        base = (
            configurazione if stato_precedente is None else stato_precedente[1]
        )
        valori = {
            campo: getattr(revisione, campo)
            for campo in revisione.campi_modificati
        }
        stato = dataclasses.replace(base, **valori)
        if stato_precedente is not None:
            attive.pop(stato_precedente[0].id, None)
        attive[revisione.id] = (revisione, stato)

    risultato = configurazione
    for _revisione, stato in sorted(
        attive.values(), key=lambda valore: valore[0].sequenza
    ):
        risultato = stato
    return risultato
