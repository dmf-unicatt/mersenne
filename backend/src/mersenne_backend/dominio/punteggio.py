# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Calcolo puro dello stato progressivo di un problema."""

import dataclasses
import datetime as dt
import hashlib
import typing

import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.gara
import mersenne_backend.dominio.jolly
import mersenne_backend.dominio.problema
import mersenne_backend.dominio.squadra
import mersenne_backend.dominio.tempo


def verifica_esiti_consegne(
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
) -> list[mersenne_backend.dominio.consegna.Consegna]:
    """Verifica che tutte le consegne abbiano già un esito determinato."""
    consegne_materializzate = list(consegne)
    if any(consegna.corretta is None for consegna in consegne_materializzate):
        raise ValueError(
            "Il calcolo del punteggio richiede consegne con esito determinato"
        )
    return consegne_materializzate


@dataclasses.dataclass(frozen=True)
class ContatoriProblema:
    """Contatori derivati dalle risposte non ospiti di un problema."""

    risposte_corrette: int = 0
    risposte_errate: int = 0
    risposte_errate_prima_della_prima_risposta_corretta: int = 0
    risposte_errate_che_aumentano_valore: int | None = None
    sequenza_prima_risposta_corretta: int | None = None
    tempo_prima_risposta_corretta: dt.timedelta | None = None


@dataclasses.dataclass
class _StatoContatoriProblema:
    """Stato mutabile locale durante la scansione di un problema."""

    risposte_corrette: int = 0
    risposte_errate: int = 0
    risposte_errate_prima_della_prima_risposta_corretta: int = 0
    risposte_errate_che_aumentano_valore: int = 0
    errori_per_squadra: dict[int, int] = dataclasses.field(default_factory=dict)
    squadre_che_hanno_risolto: set[int] = dataclasses.field(default_factory=set)


def _aggiorna_stato_contatori_problema(
    stato: _StatoContatoriProblema,
    consegna: mersenne_backend.dominio.consegna.Consegna,
    squadra: mersenne_backend.dominio.squadra.Squadra,
    durata_crescita_secondi: int,
    soglia_errori_dopo_soluzioni: int | None,
    max_risposte_errate_per_squadra_per_incremento_punti_problema: int | None,
) -> bool:
    """Aggiorna i contatori e indica una nuova soluzione ufficiale."""
    if squadra.ospite:
        return False
    if consegna.corretta:
        if consegna.squadra_id in stato.squadre_che_hanno_risolto:
            return False
        stato.squadre_che_hanno_risolto.add(consegna.squadra_id)
        stato.risposte_corrette += 1
        return True

    numero_errori_squadra = stato.errori_per_squadra.setdefault(
        consegna.squadra_id, 0
    )
    soglia_soluzioni_rispettata = soglia_errori_dopo_soluzioni is None or len(
        stato.squadre_che_hanno_risolto
    ) < (soglia_errori_dopo_soluzioni)
    limite_squadra_rispettato = (
        consegna.squadra_id not in stato.squadre_che_hanno_risolto
        and (
            max_risposte_errate_per_squadra_per_incremento_punti_problema
            is None
            or numero_errori_squadra
            < max_risposte_errate_per_squadra_per_incremento_punti_problema
        )
    )
    if (
        consegna.tempo_gara <= dt.timedelta(seconds=durata_crescita_secondi)
        and soglia_soluzioni_rispettata
        and limite_squadra_rispettato
    ):
        stato.risposte_errate_che_aumentano_valore += 1
    stato.risposte_errate += 1
    if consegna.squadra_id not in stato.squadre_che_hanno_risolto:
        stato.risposte_errate_prima_della_prima_risposta_corretta += 1
    stato.errori_per_squadra[consegna.squadra_id] = numero_errori_squadra + 1
    return False


def _contatori_da_stato(stato: _StatoContatoriProblema) -> ContatoriProblema:
    """Converte lo stato progressivo nel risultato immutabile pubblico."""
    return ContatoriProblema(
        risposte_corrette=stato.risposte_corrette,
        risposte_errate=stato.risposte_errate,
        risposte_errate_prima_della_prima_risposta_corretta=(
            stato.risposte_errate_prima_della_prima_risposta_corretta
        ),
        risposte_errate_che_aumentano_valore=(
            stato.risposte_errate_che_aumentano_valore
        ),
    )


@dataclasses.dataclass(frozen=True)
class ContributiValoreProblema:
    """Contributi distinti che compongono il valore di un problema."""

    valore_iniziale: int
    incremento_punti_per_risposte_errate: int
    crescita_punti_per_tempo: int


@dataclasses.dataclass(frozen=True)
class ContributiSquadraProblema:
    """Contributi di un singolo problema per una squadra."""

    contatori: ContatoriProblema
    punti_problema: int
    penalita_punti_per_risposte_errate: int
    bonus_punti_per_ordine_risposte_corrette: int
    jolly_utilizzato: bool = False
    punteggio_jolly: int = 0


@dataclasses.dataclass(frozen=True)
class DatiContatoriProblema:
    """Risultati calcolati per i contatori di un problema."""

    configurazione: mersenne_backend.dominio.gara.Gara
    problema: mersenne_backend.dominio.problema.Problema
    contatori: ContatoriProblema
    contributi_valore: ContributiValoreProblema
    contributi_squadre: dict[int, ContributiSquadraProblema]
    squadre_con_jolly: set[int]
    valore_problema: int
    bonus_punti_per_ordine_risposte_corrette: int
    bloccato: bool
    punteggi_per_premio: dict[int, int | None]
    squadre: tuple[mersenne_backend.dominio.squadra.Squadra, ...]


def calcola_punteggio_per_premio(
    criterio_assegnazione_premi: str | None,
    contributi: ContributiSquadraProblema,
) -> int | None:
    """Calcola il punteggio usato dal criterio di assegnazione del premio."""
    if criterio_assegnazione_premi is None:
        return None
    if criterio_assegnazione_premi == (
        "migliore_risposta_esclusa_prima_classificata"
    ):
        return (
            contributi.punti_problema
            + contributi.bonus_punti_per_ordine_risposte_corrette
        )
    raise ValueError(
        "Criterio di assegnazione premi non supportato: "
        + criterio_assegnazione_premi
    )


@dataclasses.dataclass(frozen=True)
class ContributiSquadraGara:
    """Contributi separati di una squadra nell'intera gara."""

    punti_iniziali: int
    punti_problemi: int
    penalita_punti_per_risposte_errate: int
    bonus_punti_per_ordine_risposte_corrette: int
    bonus_punti_per_soluzione_completa: int
    bonus_manuali: int

    @property
    def punteggio_totale(self) -> int:
        """Somma i contributi solo per la rappresentazione del punteggio."""
        return (
            self.punti_iniziali
            + self.punti_problemi
            + self.bonus_punti_per_ordine_risposte_corrette
            + self.bonus_punti_per_soluzione_completa
            + self.penalita_punti_per_risposte_errate
            + self.bonus_manuali
        )


def calcola_premi_migliore_risposta_esclusa_prima_classificata(
    classifica: list[tuple[int, ContributiSquadraGara]],
    contributi_per_problema: dict[int, dict[int, ContributiSquadraProblema]],
    criterio_assegnazione_premi: str | None,
) -> dict[int, tuple[int, int]]:
    """Seleziona il premio senza accedere alla persistenza."""
    if not classifica or criterio_assegnazione_premi is None:
        return {}
    candidati: dict[int, tuple[int, int, dt.timedelta, int]] = {}
    for problema_id, contributi in contributi_per_problema.items():
        for squadra_id, contributo in contributi.items():
            tempo = contributo.contatori.tempo_prima_risposta_corretta
            sequenza = contributo.contatori.sequenza_prima_risposta_corretta
            if tempo is None or sequenza is None:
                continue
            punteggio = calcola_punteggio_per_premio(
                criterio_assegnazione_premi, contributo
            )
            punteggio_candidato = typing.cast("int", punteggio)
            candidato = (problema_id, punteggio_candidato, tempo, sequenza)
            precedente = candidati.get(squadra_id)
            if precedente is None or (
                punteggio_candidato > precedente[1]
                or (
                    punteggio == precedente[1]
                    and (tempo, sequenza) < (precedente[2], precedente[3])
                )
            ):
                candidati[squadra_id] = candidato
    candidati.pop(classifica[0][0], None)
    if not candidati:
        return {}
    vincitore = min(
        candidati,
        key=lambda squadra_id: (
            -candidati[squadra_id][1],
            candidati[squadra_id][2],
            candidati[squadra_id][3],
        ),
    )
    return {vincitore: (candidati[vincitore][0], candidati[vincitore][1])}


@dataclasses.dataclass(frozen=True)
class DatiSpareggioSquadra:
    """Contributi distinti usati per risolvere una parità."""

    punteggio_jolly: int
    punteggi_risposte_corrette: tuple[int, ...]
    punteggi_problemi: tuple[int, ...]
    numero_squadra: int
    chiave_sorteggio: int
    numero_problemi_risolti: int = 0
    numero_risposte_errate: int = 0


def calcola_punti_problema_squadra(
    valore_problema: int, contatori: ContatoriProblema
) -> int:
    """Restituisce il valore del problema se la squadra lo ha risolto."""
    return valore_problema if contatori.risposte_corrette else 0


def calcola_moltiplicatore_jolly_squadra(
    configurazione: mersenne_backend.dominio.gara.Gara,
    jolly_attivati: typing.Iterable[mersenne_backend.dominio.jolly.Jolly],
    squadra_id: int,
    prima_risposta_corretta: mersenne_backend.dominio.consegna.Consegna | None,
    inserimento_jolly_terminato: bool,
) -> int:
    """Restituisce il moltiplicatore del jolly se la squadra lo ha attivato.

    Il jolly raddoppia la prima risposta corretta soltanto se la precede
    nell'ordinamento degli eventi. Il relativo effetto entra nel punteggio
    soltanto dopo la chiusura degli inserimenti.
    """
    jolly_squadra = sorted(
        (jolly for jolly in jolly_attivati if jolly.squadra_id == squadra_id),
        key=lambda jolly: (jolly.tempo_gara, jolly.sequenza),
    )
    if len(jolly_squadra) > 1:
        raise ValueError("Una squadra non può attivare più di un jolly")
    if not jolly_squadra:
        return 1
    if not inserimento_jolly_terminato:
        return 1

    jolly = jolly_squadra[0]
    if prima_risposta_corretta is not None and (
        jolly.tempo_gara,
        jolly.sequenza,
    ) >= (prima_risposta_corretta.tempo_gara, prima_risposta_corretta.sequenza):
        return 1
    return configurazione.moltiplicatore_jolly


def inseritore_puo_modificare_jolly(
    inserimento_jolly_terminato: bool, amministratore: bool
) -> bool:
    """Indica se un utente può inserire o modificare un jolly."""
    return amministratore or not inserimento_jolly_terminato


def calcola_contributi_gara(
    punti_iniziali: int,
    contributi_problemi: typing.Iterable[ContributiSquadraProblema],
    bonus_punti_per_soluzione_completa: int,
    bonus_manuali: int,
) -> ContributiSquadraGara:
    """Aggrega i contributi di una squadra senza sommare componenti diverse."""
    problemi = list(contributi_problemi)
    return ContributiSquadraGara(
        punti_iniziali=punti_iniziali,
        punti_problemi=sum(problema.punti_problema for problema in problemi),
        bonus_punti_per_ordine_risposte_corrette=sum(
            problema.bonus_punti_per_ordine_risposte_corrette
            for problema in problemi
        ),
        bonus_punti_per_soluzione_completa=bonus_punti_per_soluzione_completa,
        penalita_punti_per_risposte_errate=sum(
            problema.penalita_punti_per_risposte_errate for problema in problemi
        ),
        bonus_manuali=bonus_manuali,
    )


def calcola_contributi_squadre_gara(
    punti_iniziali_per_squadra: dict[int, int],
    contributi_per_problema: typing.Iterable[
        dict[int, ContributiSquadraProblema]
    ],
    bonus_punti_per_soluzione_completa_per_squadra: typing.Mapping[int, int],
    bonus_manuali_per_squadra: typing.Mapping[int, int],
) -> dict[int, ContributiSquadraGara]:
    """Aggrega i contributi di tutti i problemi per ciascuna squadra."""
    contributi_per_squadra: dict[int, list[ContributiSquadraProblema]] = {
        squadra_id: [] for squadra_id in punti_iniziali_per_squadra
    }
    for contributi_problema in contributi_per_problema:
        for squadra_id, contributi in contributi_problema.items():
            if squadra_id not in contributi_per_squadra:
                raise ValueError("La squadra non ha punti iniziali")
            contributi_per_squadra[squadra_id].append(contributi)
    return {
        squadra_id: calcola_contributi_gara(
            punti_iniziali_per_squadra[squadra_id],
            contributi,
            bonus_punti_per_soluzione_completa_per_squadra[squadra_id],
            bonus_manuali_per_squadra[squadra_id],
        )
        for squadra_id, contributi in contributi_per_squadra.items()
    }


def ordina_classifica(
    contributi_per_squadra: dict[int, ContributiSquadraGara],
) -> list[tuple[int, ContributiSquadraGara]]:
    """Ordina le squadre per punteggio totale decrescente."""
    return sorted(
        contributi_per_squadra.items(),
        key=lambda elemento: (-elemento[1].punteggio_totale, elemento[0]),
    )


def ordina_classifica_con_spareggi(
    chiave_sorteggio_gara: int,
    contributi_per_squadra: dict[int, ContributiSquadraGara],
    dati_spareggio_per_squadra: typing.Mapping[int, DatiSpareggioSquadra],
    criteri_spareggio: tuple[str, ...],
) -> list[tuple[int, ContributiSquadraGara]]:
    """Ordina la classifica applicando i criteri configurati."""
    if set(contributi_per_squadra) != set(dati_spareggio_per_squadra):
        raise ValueError("I dati di spareggio devono coprire tutte le squadre")

    def valore_criterio(
        squadra_id: int, criterio: str
    ) -> int | tuple[int, ...]:
        dati = dati_spareggio_per_squadra[squadra_id]
        if criterio == "punteggio_jolly":
            return -dati.punteggio_jolly
        if criterio == "punteggi_risposte_corrette":
            return tuple(-valore for valore in dati.punteggi_risposte_corrette)
        if criterio == "punteggi_problemi":
            return tuple(-valore for valore in dati.punteggi_problemi)
        if criterio == "numero_squadra":
            return dati.numero_squadra
        if criterio == "numero_problemi_risolti":
            return -dati.numero_problemi_risolti
        if criterio == "numero_risposte_errate":
            return dati.numero_risposte_errate
        raise ValueError("Criterio di spareggio non supportato")

    classifica = sorted(
        contributi_per_squadra.items(),
        key=lambda elemento: -elemento[1].punteggio_totale,
    )
    criteri_applicati: list[tuple[object, ...]] = [
        (-elemento[1].punteggio_totale,) for elemento in classifica
    ]
    for criterio in (*criteri_spareggio, "sorteggio"):
        gruppi: list[list[int]] = []
        gruppo_corrente: list[int] = []
        for indice, (squadra_id, _) in enumerate(classifica):
            if (
                indice == 0
                or criteri_applicati[indice] == criteri_applicati[indice - 1]
            ):
                gruppo_corrente.append(squadra_id)
            else:
                gruppi.append(gruppo_corrente)
                gruppo_corrente = [squadra_id]
        if gruppo_corrente:
            gruppi.append(gruppo_corrente)

        criteri_per_squadra = {
            squadra_id: criteri_applicati[indice]
            for indice, (squadra_id, _) in enumerate(classifica)
        }
        nuova_classifica: list[tuple[int, ContributiSquadraGara]] = []
        nuovi_valori: list[tuple[object, ...]] = []
        for gruppo in gruppi:
            if criterio == "sorteggio":
                identificativi = ",".join(
                    str(dati_spareggio_per_squadra[squadra_id].chiave_sorteggio)
                    for squadra_id in sorted(
                        gruppo,
                        key=lambda id_squadra: (
                            dati_spareggio_per_squadra[
                                id_squadra
                            ].chiave_sorteggio
                        ),
                    )
                )
                seed = hashlib.sha256(
                    f"{chiave_sorteggio_gara}:{identificativi}".encode("ascii")
                ).hexdigest()
                gruppo = sorted(
                    gruppo,
                    key=lambda squadra_id: hashlib.sha256(
                        f"{seed}:{dati_spareggio_per_squadra[squadra_id].chiave_sorteggio}".encode(
                            "ascii"
                        )
                    ).digest(),
                )
                valori_per_squadra = dict.fromkeys(gruppo, (seed,))
            else:
                gruppo = sorted(
                    gruppo,
                    key=lambda squadra_id: valore_criterio(
                        squadra_id, criterio
                    ),
                )
                valori_per_squadra = {
                    squadra_id: (valore_criterio(squadra_id, criterio),)
                    for squadra_id in gruppo
                }
            for squadra_id in gruppo:
                nuova_classifica.append(
                    (squadra_id, contributi_per_squadra[squadra_id])
                )
                nuovi_valori.append(
                    criteri_per_squadra[squadra_id]
                    + valori_per_squadra[squadra_id]
                )
        classifica = nuova_classifica
        criteri_applicati = nuovi_valori
    return classifica


def calcola_classifica_squadre_gara(
    punti_iniziali_per_squadra: dict[int, int],
    contributi_per_problema: typing.Iterable[
        dict[int, ContributiSquadraProblema]
    ],
    bonus_punti_per_soluzione_completa_per_squadra: typing.Mapping[int, int],
    bonus_manuali_per_squadra: typing.Mapping[int, int],
) -> list[tuple[int, ContributiSquadraGara]]:
    """Calcola i contributi aggregati e l'ordine della classifica."""
    contributi = calcola_contributi_squadre_gara(
        punti_iniziali_per_squadra,
        contributi_per_problema,
        bonus_punti_per_soluzione_completa_per_squadra,
        bonus_manuali_per_squadra,
    )
    return ordina_classifica(contributi)


def calcola_punti_iniziali_squadra(
    numero_problemi: int, punti_configurati: int | None
) -> int:
    """Calcola il punteggio iniziale esplicito o quello derivato."""
    if numero_problemi < 0:
        raise ValueError("Il numero di problemi non può essere negativo")
    return (
        numero_problemi * 10 if punti_configurati is None else punti_configurati
    )


def calcola_valore_statico_problema(
    configurazione: mersenne_backend.dominio.gara.Gara,
    contatori: ContatoriProblema,
    valore_iniziale: int,
) -> int:
    """Calcola il valore senza tempo, crescita o blocchi."""
    if contatori.risposte_errate_che_aumentano_valore is None:
        raise ValueError(
            "Mancano i contatori cronologici degli incrementi per errore"
        )
    risposte_che_aumentano_valore = (
        contatori.risposte_errate_che_aumentano_valore
    )
    return (
        valore_iniziale
        + configurazione.incremento_punti_problema_per_risposta_errata
        * risposte_che_aumentano_valore
    )


def calcola_incremento_punti_per_risposte_errate(
    configurazione: mersenne_backend.dominio.gara.Gara,
    contatori: ContatoriProblema,
) -> int:
    """Calcola soltanto l'incremento dovuto alle risposte errate."""
    if contatori.risposte_errate_che_aumentano_valore is None:
        raise ValueError(
            "Mancano i contatori cronologici degli incrementi per errore"
        )
    risposte_che_aumentano_valore = (
        contatori.risposte_errate_che_aumentano_valore
    )
    return (
        configurazione.incremento_punti_problema_per_risposta_errata
        * risposte_che_aumentano_valore
    )


def calcola_penalita_punti_squadra_per_risposte_errate(
    configurazione: mersenne_backend.dominio.gara.Gara,
    contatori: ContatoriProblema,
) -> int:
    """Calcola la penalità della squadra per tutte le risposte errate."""
    return -(
        configurazione.penalita_punti_squadra_per_risposta_errata
        * contatori.risposte_errate
    )


def _calcola_bonus_per_risposta_corretta_ordinate(
    configurazione: mersenne_backend.dominio.gara.Gara,
    consegne_ordinate: typing.Sequence[
        mersenne_backend.dominio.consegna.Consegna
    ],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    squadra_richiesta_id: int | None,
) -> dict[int, int]:
    """Calcola i bonus da consegne già validate e ordinate."""
    squadre_per_id = {squadra.id: squadra for squadra in squadre}
    risultati = {squadra.id: 0 for squadra in squadre}
    squadre_ufficiali: set[int] = set()
    squadre_ospiti: set[int] = set()
    for consegna in consegne_ordinate:
        if not consegna.corretta:
            continue
        squadra = squadre_per_id[consegna.squadra_id]
        if consegna.squadra_id in squadre_ufficiali or (
            consegna.squadra_id in squadre_ospiti
        ):
            continue
        posizione = len(squadre_ufficiali)
        bonus = (
            configurazione.bonus_punti_per_ordine_risposte_corrette[posizione]
            if posizione
            < len(configurazione.bonus_punti_per_ordine_risposte_corrette)
            else 0
        )
        risultati[consegna.squadra_id] = bonus
        if squadra.ospite:
            squadre_ospiti.add(consegna.squadra_id)
        else:
            squadre_ufficiali.add(consegna.squadra_id)
        if consegna.squadra_id == squadra_richiesta_id and not squadra.ospite:
            return {consegna.squadra_id: bonus}
    return risultati


def calcola_bonus_per_risposta_corretta_squadre(
    configurazione: mersenne_backend.dominio.gara.Gara,
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
) -> dict[int, int]:
    """Calcola insieme i bonus per ordine delle squadre."""
    consegne_materializzate = verifica_esiti_consegne(consegne)
    consegne_ordinate = sorted(
        consegne_materializzate,
        key=lambda consegna: (consegna.tempo_gara, consegna.sequenza),
    )
    return _calcola_bonus_per_risposta_corretta_ordinate(
        configurazione, consegne_ordinate, squadre, None
    )


def calcola_bonus_per_risposta_corretta(
    configurazione: mersenne_backend.dominio.gara.Gara,
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    squadra_id: int,
) -> int:
    """Calcola il bonus assegnato a una squadra in base all'ordine."""
    consegne_materializzate = verifica_esiti_consegne(consegne)
    consegne_ordinate = sorted(
        consegne_materializzate,
        key=lambda consegna: (consegna.tempo_gara, consegna.sequenza),
    )
    risultati = _calcola_bonus_per_risposta_corretta_ordinate(
        configurazione, consegne_ordinate, squadre, squadra_id
    )
    return risultati[squadra_id] if squadra_id in risultati else 0


def calcola_punteggi_risposte_corrette(
    configurazione: mersenne_backend.dominio.gara.Gara,
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    valore_iniziale: int,
    jolly_per_squadra: typing.Mapping[
        int, mersenne_backend.dominio.jolly.Jolly
    ],
) -> dict[int, tuple[int, ...]]:
    """Calcola i punteggi delle prime risposte corrette delle squadre."""
    consegne_materializzate = verifica_esiti_consegne(consegne)
    if not any(consegna.corretta for consegna in consegne_materializzate):
        return {}
    consegne_ordinate = sorted(
        consegne_materializzate,
        key=lambda consegna: (consegna.tempo_gara, consegna.sequenza),
    )
    prima_risposta_per_squadra: dict[int, tuple[dt.timedelta, int]] = {}
    prime_risposte_per_punto: dict[tuple[dt.timedelta, int], list[int]] = {}
    for consegna in consegne_ordinate:
        if (
            consegna.corretta
            and consegna.squadra_id not in prima_risposta_per_squadra
        ):
            punto = (consegna.tempo_gara, consegna.sequenza)
            prima_risposta_per_squadra[consegna.squadra_id] = punto
            prime_risposte_per_punto.setdefault(punto, []).append(
                consegna.squadra_id
            )
    bonus_per_squadra = _calcola_bonus_per_risposta_corretta_ordinate(
        configurazione, consegne_ordinate, squadre, None
    )
    squadre_per_id = {squadra.id: squadra for squadra in squadre}
    stato = _StatoContatoriProblema()
    tempo_blocco: dt.timedelta | None = None
    risultati: dict[int, list[int]] = {}
    ultima_chiave = max(prime_risposte_per_punto)
    indice = 0
    while True:
        chiave = (
            consegne_ordinate[indice].tempo_gara,
            consegne_ordinate[indice].sequenza,
        )
        fine_gruppo = indice + 1
        while fine_gruppo < len(consegne_ordinate):
            chiave_successiva = (
                consegne_ordinate[fine_gruppo].tempo_gara,
                consegne_ordinate[fine_gruppo].sequenza,
            )
            if chiave_successiva != chiave:
                break
            fine_gruppo += 1
        for consegna in consegne_ordinate[indice:fine_gruppo]:
            squadra = squadre_per_id[consegna.squadra_id]
            nuova_risposta_corretta = _aggiorna_stato_contatori_problema(
                stato,
                consegna,
                squadra,
                configurazione.durata_crescita_secondi,
                configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette,
                configurazione.max_risposte_errate_per_squadra_per_incremento_punti_problema,
            )
            if (
                nuova_risposta_corretta
                and tempo_blocco is None
                and (
                    configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette
                    is not None
                )
                and len(stato.squadre_che_hanno_risolto)
                >= (
                    configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette
                )
            ):
                tempo_blocco = consegna.tempo_gara
        if chiave in prime_risposte_per_punto:
            contributi_valore = calcola_contributi_valore_problema(
                configurazione,
                _contatori_da_stato(stato),
                valore_iniziale,
                chiave[0],
                tempo_blocco,
            )
            valore = (
                contributi_valore.valore_iniziale
                + contributi_valore.incremento_punti_per_risposte_errate
                + contributi_valore.crescita_punti_per_tempo
            )
            for squadra_id in prime_risposte_per_punto[chiave]:
                prima_risposta = prima_risposta_per_squadra[squadra_id]
                jolly = jolly_per_squadra.get(squadra_id)
                moltiplicatore = (
                    configurazione.moltiplicatore_jolly
                    if jolly is not None
                    and (jolly.tempo_gara, jolly.sequenza) <= prima_risposta
                    else 1
                )
                risultati.setdefault(squadra_id, []).append(
                    (
                        valore
                        + (
                            bonus_per_squadra[squadra_id]
                            if squadra_id in bonus_per_squadra
                            else 0
                        )
                    )
                    * moltiplicatore
                )
        indice = fine_gruppo
        if chiave >= ultima_chiave:
            break
    return {
        squadra_id: tuple(punteggi)
        for squadra_id, punteggi in risultati.items()
    }


def calcola_bonus_per_soluzione_completa_squadre(
    configurazione: mersenne_backend.dominio.gara.Gara,
    consegne_per_problema: typing.Mapping[
        int, typing.Iterable[mersenne_backend.dominio.consegna.Consegna]
    ],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
) -> dict[int, int]:
    """Calcola insieme i superbonus di tutte le squadre."""
    consegne_materializzate = {
        problema_id: verifica_esiti_consegne(consegne)
        for problema_id, consegne in consegne_per_problema.items()
    }
    risultati = {squadra.id: 0 for squadra in squadre}
    if not consegne_materializzate:
        return risultati
    squadre_per_id = {squadra.id: squadra for squadra in squadre}
    prime_risposte: dict[int, dict[int, tuple[dt.timedelta, int]]] = {
        squadra.id: {} for squadra in squadre
    }
    for problema_id, consegne in consegne_materializzate.items():
        for consegna in consegne:
            if (
                not consegna.corretta
                or consegna.squadra_id not in prime_risposte
            ):
                continue
            punto_risposta = (consegna.tempo_gara, consegna.sequenza)
            risposte_squadra = prime_risposte[consegna.squadra_id]
            if (
                problema_id not in risposte_squadra
                or punto_risposta < risposte_squadra[problema_id]
            ):
                risposte_squadra[problema_id] = punto_risposta
    tempi_completamento = {
        squadra_id: max(risposte.values())
        for squadra_id, risposte in prime_risposte.items()
        if len(risposte) == len(consegne_materializzate)
    }
    numero_posizioni_ufficiali = 0
    for id_squadra, _ in sorted(
        tempi_completamento.items(), key=lambda elemento: elemento[1]
    ):
        if numero_posizioni_ufficiali < len(
            configurazione.bonus_punti_per_soluzione_completa
        ):
            bonus = configurazione.bonus_punti_per_soluzione_completa[
                numero_posizioni_ufficiali
            ]
        else:
            bonus = 0
        risultati[id_squadra] = bonus
        if not squadre_per_id[id_squadra].ospite:
            numero_posizioni_ufficiali += 1
    return risultati


def calcola_bonus_per_soluzione_completa(
    configurazione: mersenne_backend.dominio.gara.Gara,
    consegne_per_problema: typing.Mapping[
        int, typing.Iterable[mersenne_backend.dominio.consegna.Consegna]
    ],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    squadra_id: int,
) -> int:
    """Calcola il superbonus per una squadra usando il calcolo collettivo."""
    risultati = calcola_bonus_per_soluzione_completa_squadre(
        configurazione, consegne_per_problema, squadre
    )
    if squadra_id in risultati:
        return risultati[squadra_id]
    return 0


def _costruisci_contributo_squadra_problema(
    configurazione: mersenne_backend.dominio.gara.Gara,
    consegne_squadra: typing.Sequence[
        mersenne_backend.dominio.consegna.Consegna
    ],
    valore_problema: int,
    jolly: mersenne_backend.dominio.jolly.Jolly | None,
    contatori: ContatoriProblema,
    prima_risposta_corretta: (
        mersenne_backend.dominio.consegna.Consegna | None
    ),
    bonus_per_ordine: int,
    jolly_selezionato: mersenne_backend.dominio.jolly.Jolly | None = None,
) -> ContributiSquadraProblema:
    """Costruisce un contributo usando dati già calcolati."""
    if jolly_selezionato is None:
        jolly_selezionato = jolly
    moltiplicatore_soluzione = 1
    soluzione_dopo_jolly = (
        jolly is not None
        and prima_risposta_corretta is not None
        and (jolly.tempo_gara, jolly.sequenza)
        <= (
            prima_risposta_corretta.tempo_gara,
            prima_risposta_corretta.sequenza,
        )
    )
    jolly_utilizzato = jolly_selezionato is not None and any(
        (consegna.tempo_gara, consegna.sequenza)
        > (jolly_selezionato.tempo_gara, jolly_selezionato.sequenza)
        for consegna in consegne_squadra
    )
    if soluzione_dopo_jolly:
        moltiplicatore_soluzione = configurazione.moltiplicatore_jolly
        jolly_utilizzato = True
    penalita = 0
    punteggio_jolly = 0
    punti_problema = (
        calcola_punti_problema_squadra(valore_problema, contatori)
        * moltiplicatore_soluzione
    )
    bonus_moltiplicato = bonus_per_ordine * moltiplicatore_soluzione
    if soluzione_dopo_jolly:
        punteggio_jolly += punti_problema + bonus_moltiplicato
    for consegna in consegne_squadra:
        if not consegna.corretta:
            consegna_dopo_jolly = jolly is not None and (
                consegna.tempo_gara,
                consegna.sequenza,
            ) > (jolly.tempo_gara, jolly.sequenza)
            moltiplicatore_penalita = (
                configurazione.moltiplicatore_jolly
                if consegna_dopo_jolly
                else 1
            )
            penalita_consegna = -(
                configurazione.penalita_punti_squadra_per_risposta_errata
                * moltiplicatore_penalita
            )
            penalita += penalita_consegna
            if consegna_dopo_jolly:
                punteggio_jolly += penalita_consegna
    return ContributiSquadraProblema(
        contatori=contatori,
        punti_problema=punti_problema,
        bonus_punti_per_ordine_risposte_corrette=bonus_moltiplicato,
        penalita_punti_per_risposte_errate=penalita,
        jolly_utilizzato=jolly_utilizzato,
        punteggio_jolly=punteggio_jolly,
    )


def calcola_contributi_squadra_problema(
    configurazione: mersenne_backend.dominio.gara.Gara,
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    squadra_id: int,
    valore_problema: int,
    jolly: mersenne_backend.dominio.jolly.Jolly | None = None,
    *,
    jolly_selezionato: mersenne_backend.dominio.jolly.Jolly | None = None,
) -> ContributiSquadraProblema:
    """Valuta i contributi tenendo conto del momento di scelta del jolly."""
    # La cronologia è un Iterable, quindi la materializziamo per poterla
    # attraversare più volte senza perdere le consegne di un generatore.
    consegne_materializzate = verifica_esiti_consegne(consegne)
    consegne_ordinate = sorted(
        consegne_materializzate,
        key=lambda consegna: (consegna.tempo_gara, consegna.sequenza),
    )
    consegne_squadra = [
        consegna
        for consegna in consegne_ordinate
        if consegna.squadra_id == squadra_id
    ]
    contatori = calcola_contatori_per_squadra(consegne_squadra, squadre).get(
        squadra_id, ContatoriProblema()
    )
    prima_risposta_corretta = min(
        (consegna for consegna in consegne_squadra if consegna.corretta),
        key=lambda consegna: (consegna.tempo_gara, consegna.sequenza),
        default=None,
    )
    bonus = _calcola_bonus_per_risposta_corretta_ordinate(
        configurazione, consegne_ordinate, squadre, squadra_id
    )
    bonus = bonus[squadra_id] if squadra_id in bonus else 0
    return _costruisci_contributo_squadra_problema(
        configurazione,
        consegne_squadra,
        valore_problema,
        jolly,
        contatori,
        prima_risposta_corretta,
        bonus,
        jolly_selezionato,
    )


def calcola_contributi_squadre(
    configurazione: mersenne_backend.dominio.gara.Gara,
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    valore_problema: int,
    jolly_per_squadra: dict[int, mersenne_backend.dominio.jolly.Jolly]
    | None = None,
    *,
    jolly_selezionati_per_squadra: (
        dict[int, mersenne_backend.dominio.jolly.Jolly] | None
    ) = None,
) -> dict[int, ContributiSquadraProblema]:
    """Valuta un problema per tutte le squadre presenti."""
    consegne_materializzate = verifica_esiti_consegne(consegne)
    consegne_ordinate = sorted(
        consegne_materializzate,
        key=lambda consegna: (consegna.tempo_gara, consegna.sequenza),
    )
    contatori_per_squadra = _calcola_contatori_per_squadra_ordinate(
        consegne_ordinate, squadre
    )
    bonus_per_squadra = _calcola_bonus_per_risposta_corretta_ordinate(
        configurazione, consegne_ordinate, squadre, None
    )
    consegne_per_squadra: dict[
        int, list[mersenne_backend.dominio.consegna.Consegna]
    ] = {}
    for consegna in consegne_ordinate:
        consegne_per_squadra.setdefault(consegna.squadra_id, []).append(
            consegna
        )
    contributi: dict[int, ContributiSquadraProblema] = {}
    for squadra_id, contatori in contatori_per_squadra.items():
        consegne_squadra = consegne_per_squadra[squadra_id]
        prima_risposta_corretta = next(
            (consegna for consegna in consegne_squadra if consegna.corretta),
            None,
        )
        contributi[squadra_id] = _costruisci_contributo_squadra_problema(
            configurazione,
            consegne_squadra,
            valore_problema,
            None
            if jolly_per_squadra is None
            else jolly_per_squadra.get(squadra_id),
            contatori,
            prima_risposta_corretta,
            (
                bonus_per_squadra[squadra_id]
                if squadra_id in bonus_per_squadra
                else 0
            ),
            (
                None
                if jolly_selezionati_per_squadra is None
                else jolly_selezionati_per_squadra.get(squadra_id)
            ),
        )
    return contributi


def calcola_incremento_temporale_problema(
    configurazione: mersenne_backend.dominio.gara.Gara,
    tempo_gara: dt.timedelta,
    tempo_blocco: dt.timedelta | None = None,
) -> int:
    """Calcola la crescita del valore in funzione del tempo di gara.

    La crescita è di un punto a ogni intervallo configurato trascorso
    dall'inizio. Si arresta alla soglia temporale della gara o, se presente,
    al momento in cui è stata raggiunta la soglia di soluzioni corrette
    configurata per arrestare la crescita temporale.
    """
    if tempo_gara < dt.timedelta():
        raise ValueError("Il tempo di gara non può essere negativo")
    limite = dt.timedelta(seconds=configurazione.durata_crescita_secondi)
    if tempo_blocco is not None:
        if tempo_blocco < dt.timedelta():
            raise ValueError("Il tempo di blocco non può essere negativo")
        limite = min(limite, tempo_blocco)
    tempo_crescita = min(tempo_gara, limite)
    numero_incrementi = (
        mersenne_backend.dominio.tempo.calcola_numero_incrementi_temporali
    )(
        dt.timedelta(),
        tempo_crescita,
        dt.timedelta(
            seconds=configurazione.intervallo_incremento_punti_problema_secondi
        ),
    )
    return numero_incrementi * (
        configurazione.incremento_punti_problema_per_intervallo
    )


def calcola_contributi_valore_problema(
    configurazione: mersenne_backend.dominio.gara.Gara,
    contatori: ContatoriProblema,
    valore_iniziale: int,
    tempo_gara: dt.timedelta,
    tempo_blocco: dt.timedelta | None = None,
) -> ContributiValoreProblema:
    """Calcola separatamente i contributi correnti al valore del problema."""
    crescita_punti_per_tempo = calcola_incremento_temporale_problema(
        configurazione, tempo_gara, tempo_blocco
    )
    return ContributiValoreProblema(
        valore_iniziale=valore_iniziale,
        incremento_punti_per_risposte_errate=(
            calcola_incremento_punti_per_risposte_errate(
                configurazione, contatori
            )
        ),
        crescita_punti_per_tempo=crescita_punti_per_tempo,
    )


def calcola_valore_problema_al_tempo(
    configurazione: mersenne_backend.dominio.gara.Gara,
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    valore_iniziale: int,
    tempo_gara: dt.timedelta,
    sequenza: int,
) -> int:
    """Calcola il valore del problema al tempo indicato nella cronologia."""
    consegne_fino_al_tempo = [
        consegna
        for consegna in consegne
        if (consegna.tempo_gara, consegna.sequenza) <= (tempo_gara, sequenza)
    ]
    contatori = calcola_contatori_problema(
        consegne_fino_al_tempo,
        squadre,
        configurazione.durata_crescita_secondi,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=(
            configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
        ),
        max_risposte_errate_per_squadra_per_incremento_punti_problema=(
            configurazione.max_risposte_errate_per_squadra_per_incremento_punti_problema
        ),
    )
    contributi = calcola_contributi_valore_problema(
        configurazione,
        contatori,
        valore_iniziale,
        tempo_gara,
        calcola_tempo_blocco_crescita_problema(
            consegne_fino_al_tempo,
            squadre,
            configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette,
        ),
    )
    return (
        contributi.valore_iniziale
        + contributi.incremento_punti_per_risposte_errate
        + contributi.crescita_punti_per_tempo
    )


def calcola_tempo_blocco_crescita_problema(
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    blocco_incremento_punti_problema_dopo_soluzioni_corrette: int | None,
) -> dt.timedelta | None:
    """Restituisce quando viene raggiunta la soglia temporale configurata."""
    consegne = verifica_esiti_consegne(consegne)
    if blocco_incremento_punti_problema_dopo_soluzioni_corrette is None:
        return None
    squadre_per_id = {squadra.id: squadra for squadra in squadre}
    squadre_corrette: set[int] = set()
    for consegna in sorted(
        consegne, key=lambda consegna: (consegna.tempo_gara, consegna.sequenza)
    ):
        if squadre_per_id[consegna.squadra_id].ospite or not consegna.corretta:
            continue
        squadre_corrette.add(consegna.squadra_id)
        if (
            len(squadre_corrette)
            >= blocco_incremento_punti_problema_dopo_soluzioni_corrette
        ):
            return consegna.tempo_gara
    return None


def calcola_contatori_problema(
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    durata_crescita_secondi: int,
    blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette: int  # noqa: E501
    | None,
    max_risposte_errate_per_squadra_per_incremento_punti_problema: int | None,
) -> ContatoriProblema:
    """Calcola i contatori riproducendo le consegne nel loro ordine effettivo.

    Una squadra contribuisce con tutti i propri errori, mentre soltanto la
    prima risposta corretta incrementa il contatore delle corrette. Le
    risposte ospiti non modificano i contatori della gara.
    """
    consegne_ordinate = sorted(
        consegne, key=lambda consegna: (consegna.tempo_gara, consegna.sequenza)
    )
    squadre_per_id = {squadra.id: squadra for squadra in squadre}
    stato = _StatoContatoriProblema()
    for consegna in consegne_ordinate:
        squadra = squadre_per_id[consegna.squadra_id]
        _aggiorna_stato_contatori_problema(
            stato,
            consegna,
            squadra,
            durata_crescita_secondi,
            blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette,
            max_risposte_errate_per_squadra_per_incremento_punti_problema,
        )
    return _contatori_da_stato(stato)


def _calcola_contatori_per_squadra_ordinate(
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    includi_ospiti: bool = True,
) -> dict[int, ContatoriProblema]:
    """Calcola contatori da una sequenza già ordinata e validata."""
    squadre_per_id = {squadra.id: squadra for squadra in squadre}
    risultati: dict[int, ContatoriProblema] = {}
    for consegna in consegne:
        if squadre_per_id[consegna.squadra_id].ospite and not includi_ospiti:
            continue
        contatori = risultati.setdefault(
            consegna.squadra_id, ContatoriProblema()
        )
        if consegna.corretta:
            if contatori.risposte_corrette:
                continue
            risultati[consegna.squadra_id] = dataclasses.replace(
                contatori,
                risposte_corrette=1,
                sequenza_prima_risposta_corretta=consegna.sequenza,
                tempo_prima_risposta_corretta=consegna.tempo_gara,
            )
        else:
            risultati[consegna.squadra_id] = dataclasses.replace(
                contatori,
                risposte_errate=contatori.risposte_errate + 1,
                risposte_errate_prima_della_prima_risposta_corretta=(
                    contatori.risposte_errate_prima_della_prima_risposta_corretta
                    + (0 if contatori.risposte_corrette else 1)
                ),
            )
    return risultati


def calcola_contatori_per_squadra(
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    includi_ospiti: bool = True,
) -> dict[int, ContatoriProblema]:
    """Calcola i contatori indipendenti delle squadre richieste."""
    consegne_materializzate = verifica_esiti_consegne(consegne)
    consegne_ordinate = sorted(
        consegne_materializzate,
        key=lambda consegna: (consegna.tempo_gara, consegna.sequenza),
    )
    return _calcola_contatori_per_squadra_ordinate(
        consegne_ordinate, squadre, includi_ospiti
    )


def calcola_contatori_da_consegne(
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    problema_id: int,
    durata_crescita_secondi: int,
) -> ContatoriProblema:
    """Calcola i contatori filtrando le consegne di un problema."""
    consegne_problema = [
        consegna for consegna in consegne if consegna.problema_id == problema_id
    ]
    return calcola_contatori_problema(
        consegne_problema,
        squadre,
        durata_crescita_secondi,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=None,
        max_risposte_errate_per_squadra_per_incremento_punti_problema=None,
    )
