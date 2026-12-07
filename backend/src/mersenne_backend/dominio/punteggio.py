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
            if punteggio is None:  # pragma: no cover
                raise RuntimeError(
                    "Il criterio di assegnazione premi non ha prodotto "
                    "un punteggio"
                )
            candidato = (problema_id, punteggio, tempo, sequenza)
            precedente = candidati.get(squadra_id)
            if precedente is None or (
                punteggio > precedente[1]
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

    Il jolly deve precedere la prima risposta corretta della squadra. La
    cronologia può contenere al massimo un'attivazione per la squadra. Il
    relativo effetto entra nel punteggio soltanto dopo la chiusura degli
    inserimenti.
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
        raise ValueError(
            "Il jolly deve essere attivato prima della prima risposta corretta"
        )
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


def calcola_bonus_per_risposta_corretta(
    configurazione: mersenne_backend.dominio.gara.Gara,
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    squadra_id: int,
) -> int:
    """Calcola il bonus assegnato alla squadra in base all'ordine.

    Si considera soltanto la prima risposta corretta di ogni squadra non
    ospite. Le risposte delle squadre ospiti assegnano loro il bonus della
    posizione corrente, ma non fanno avanzare l'ordine delle squadre ufficiali.
    """
    consegne = verifica_esiti_consegne(consegne)
    squadre_per_id = {squadra.id: squadra for squadra in squadre}
    squadre_ufficiali: list[int] = []
    bonus_squadre_ospiti: dict[int, int] = {}
    for consegna in sorted(
        consegne, key=lambda consegna: (consegna.tempo_gara, consegna.sequenza)
    ):
        if not consegna.corretta:
            continue
        posizione = len(squadre_ufficiali)
        bonus = (
            configurazione.bonus_punti_per_ordine_risposte_corrette[posizione]
            if posizione
            < len(configurazione.bonus_punti_per_ordine_risposte_corrette)
            else 0
        )
        if squadre_per_id[consegna.squadra_id].ospite:
            bonus_squadre_ospiti.setdefault(consegna.squadra_id, bonus)
            continue
        if consegna.squadra_id in squadre_ufficiali:
            continue
        squadre_ufficiali.append(consegna.squadra_id)
        if consegna.squadra_id == squadra_id:
            return bonus
    if squadra_id not in bonus_squadre_ospiti:
        return 0
    return bonus_squadre_ospiti[squadra_id]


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
    consegne = verifica_esiti_consegne(consegne)
    risultati: dict[int, list[int]] = {}
    risposte_corrette: set[int] = set()
    for consegna in sorted(
        consegne, key=lambda consegna: (consegna.tempo_gara, consegna.sequenza)
    ):
        if not consegna.corretta or consegna.squadra_id in risposte_corrette:
            continue
        risposte_corrette.add(consegna.squadra_id)
        valore = calcola_valore_problema_al_tempo(
            configurazione,
            consegne,
            squadre,
            valore_iniziale,
            consegna.tempo_gara,
            consegna.sequenza,
        )
        bonus = calcola_bonus_per_risposta_corretta(
            configurazione, consegne, squadre, consegna.squadra_id
        )
        jolly = jolly_per_squadra.get(consegna.squadra_id)
        moltiplicatore = (
            configurazione.moltiplicatore_jolly
            if jolly is not None
            and (jolly.tempo_gara, jolly.sequenza)
            <= (consegna.tempo_gara, consegna.sequenza)
            else 1
        )
        risultati.setdefault(consegna.squadra_id, []).append(
            (valore + bonus) * moltiplicatore
        )
    return {
        squadra_id: tuple(punteggi)
        for squadra_id, punteggi in risultati.items()
    }


def calcola_bonus_per_soluzione_completa(
    configurazione: mersenne_backend.dominio.gara.Gara,
    consegne_per_problema: typing.Mapping[
        int, typing.Iterable[mersenne_backend.dominio.consegna.Consegna]
    ],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    squadra_id: int,
) -> int:
    """Calcola il superbonus per una squadra che ha risolto ogni problema."""
    consegne_materializzate = {
        problema_id: verifica_esiti_consegne(consegne)
        for problema_id, consegne in consegne_per_problema.items()
    }
    if not consegne_materializzate:
        return 0
    squadre_per_id = {squadra.id: squadra for squadra in squadre}
    tempi_completamento: dict[int, tuple[dt.timedelta, int]] = {}
    for id_squadra in squadre_per_id:
        tempi_problemi: list[tuple[dt.timedelta, int]] = []
        for consegne in consegne_materializzate.values():
            risposte_corrette = [
                (consegna.tempo_gara, consegna.sequenza)
                for consegna in consegne
                if consegna.squadra_id == id_squadra and consegna.corretta
            ]
            if not risposte_corrette:
                break
            tempi_problemi.append(min(risposte_corrette))
        if len(tempi_problemi) == len(consegne_materializzate):
            tempi_completamento[id_squadra] = max(tempi_problemi)
    bonus_squadre_ufficiali: dict[int, int] = {}
    bonus_squadre_ospiti: dict[int, int] = {}
    for id_squadra, _ in sorted(
        tempi_completamento.items(), key=lambda elemento: elemento[1]
    ):
        posizione = len(bonus_squadre_ufficiali)
        if posizione >= len(configurazione.bonus_punti_per_soluzione_completa):
            bonus = 0
        else:
            bonus = configurazione.bonus_punti_per_soluzione_completa[posizione]
        if squadre_per_id[id_squadra].ospite:
            bonus_squadre_ospiti.setdefault(id_squadra, bonus)
        else:
            bonus_squadre_ufficiali[id_squadra] = bonus
    if squadra_id in bonus_squadre_ufficiali:
        return bonus_squadre_ufficiali[squadra_id]
    if squadra_id in bonus_squadre_ospiti:
        return bonus_squadre_ospiti[squadra_id]
    return 0


def calcola_contributi_squadra_problema(
    configurazione: mersenne_backend.dominio.gara.Gara,
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    squadra_id: int,
    valore_problema: int,
    jolly: mersenne_backend.dominio.jolly.Jolly | None = None,
) -> ContributiSquadraProblema:
    """Valuta i contributi tenendo conto del momento di scelta del jolly."""
    # La cronologia è un Iterable, quindi la materializziamo per poterla
    # attraversare più volte senza perdere le consegne di un generatore.
    consegne = verifica_esiti_consegne(consegne)
    consegne_squadra = [
        consegna for consegna in consegne if consegna.squadra_id == squadra_id
    ]
    contatori = calcola_contatori_per_squadra(consegne_squadra, squadre).get(
        squadra_id, ContatoriProblema()
    )
    moltiplicatore_soluzione = 1
    jolly_utilizzato = False
    prima_risposta_corretta = min(
        (consegna for consegna in consegne_squadra if consegna.corretta),
        key=lambda consegna: (consegna.tempo_gara, consegna.sequenza),
        default=None,
    )
    if (
        jolly is not None
        and prima_risposta_corretta is not None
        and (jolly.tempo_gara, jolly.sequenza)
        <= (
            prima_risposta_corretta.tempo_gara,
            prima_risposta_corretta.sequenza,
        )
    ):
        moltiplicatore_soluzione = configurazione.moltiplicatore_jolly
        jolly_utilizzato = True
    penalita = 0
    for consegna in consegne_squadra:
        if not consegna.corretta:
            moltiplicatore_penalita = (
                configurazione.moltiplicatore_jolly
                if jolly is not None
                and (consegna.tempo_gara, consegna.sequenza)
                >= (jolly.tempo_gara, jolly.sequenza)
                else 1
            )
            penalita -= (
                configurazione.penalita_punti_squadra_per_risposta_errata
                * moltiplicatore_penalita
            )
    bonus = calcola_bonus_per_risposta_corretta(
        configurazione, consegne, squadre, squadra_id
    )
    bonus *= moltiplicatore_soluzione
    return ContributiSquadraProblema(
        contatori=contatori,
        punti_problema=calcola_punti_problema_squadra(
            valore_problema, contatori
        )
        * moltiplicatore_soluzione,
        bonus_punti_per_ordine_risposte_corrette=bonus,
        penalita_punti_per_risposte_errate=penalita,
        jolly_utilizzato=jolly_utilizzato,
    )


def calcola_contributi_squadre(
    configurazione: mersenne_backend.dominio.gara.Gara,
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    valore_problema: int,
    jolly_per_squadra: dict[int, mersenne_backend.dominio.jolly.Jolly]
    | None = None,
) -> dict[int, ContributiSquadraProblema]:
    """Valuta un problema per tutte le squadre presenti."""
    consegne = verifica_esiti_consegne(consegne)
    contatori_per_squadra = calcola_contatori_per_squadra(consegne, squadre)
    contributi: dict[int, ContributiSquadraProblema] = {}
    for squadra_id in contatori_per_squadra:
        contributi[squadra_id] = calcola_contributi_squadra_problema(
            configurazione,
            consegne,
            squadre,
            squadra_id,
            valore_problema,
            None
            if jolly_per_squadra is None
            else jolly_per_squadra.get(squadra_id),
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
    numero_incrementi = mersenne_backend.dominio.tempo.calcola_numero_incrementi_temporali(  # noqa: E501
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
    per_squadra = calcola_contatori_per_squadra(
        consegne_ordinate, squadre, includi_ospiti=False
    )
    squadre_per_id = {squadra.id: squadra for squadra in squadre}
    errori_per_squadra: dict[int, int] = {}
    squadre_che_hanno_risolto: set[int] = set()
    risposte_errate_che_aumentano_valore = 0
    durata_crescita = dt.timedelta(seconds=durata_crescita_secondi)
    for consegna in consegne_ordinate:
        squadra = squadre_per_id[consegna.squadra_id]
        if squadra.ospite:
            continue
        if consegna.corretta:
            squadre_che_hanno_risolto.add(consegna.squadra_id)
            continue
        numero_errori_squadra = errori_per_squadra.setdefault(
            consegna.squadra_id, 0
        )
        soglia_soluzioni_rispettata = (
            blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
            is None
            or len(squadre_che_hanno_risolto)
            < blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette  # noqa: E501
        )
        limite_squadra_rispettato = (
            consegna.squadra_id not in squadre_che_hanno_risolto
            and (
                max_risposte_errate_per_squadra_per_incremento_punti_problema
                is None
                or numero_errori_squadra
                < max_risposte_errate_per_squadra_per_incremento_punti_problema
            )
        )
        if (
            consegna.tempo_gara <= durata_crescita
            and soglia_soluzioni_rispettata
            and limite_squadra_rispettato
        ):
            risposte_errate_che_aumentano_valore += 1
        errori_per_squadra[consegna.squadra_id] = numero_errori_squadra + 1
    return ContatoriProblema(
        risposte_corrette=sum(
            contatori.risposte_corrette for contatori in per_squadra.values()
        ),
        risposte_errate=sum(
            contatori.risposte_errate for contatori in per_squadra.values()
        ),
        risposte_errate_prima_della_prima_risposta_corretta=sum(
            contatori.risposte_errate_prima_della_prima_risposta_corretta
            for contatori in per_squadra.values()
        ),
        risposte_errate_che_aumentano_valore=(
            risposte_errate_che_aumentano_valore
        ),
    )


def calcola_contatori_per_squadra(
    consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
    squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    includi_ospiti: bool = True,
) -> dict[int, ContatoriProblema]:
    """Calcola i contatori indipendenti delle squadre richieste."""
    consegne = verifica_esiti_consegne(consegne)
    squadre_per_id = {squadra.id: squadra for squadra in squadre}
    risultati: dict[int, ContatoriProblema] = {}
    for consegna in sorted(
        consegne, key=lambda consegna: (consegna.tempo_gara, consegna.sequenza)
    ):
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
