# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Calcolo persistente dei contributi di un problema."""

import dataclasses
import datetime as dt

import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.gara
import mersenne_backend.dominio.jolly
import mersenne_backend.dominio.problema
import mersenne_backend.dominio.punteggio
import mersenne_backend.dominio.squadra
import mersenne_backend.dominio.tempo
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.contesto_proiezione
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo


@dataclasses.dataclass(frozen=True)
class DatiContributiProiettati:
    """Dati già proiettati necessari ai contributi efficaci del punteggio.

    ``jolly`` contiene soltanto le scelte divenute efficaci dopo la chiusura
    storica degli inserimenti, non tutte le scelte registrate.
    """

    configurazione: mersenne_backend.dominio.gara.Gara
    problemi: tuple[mersenne_backend.dominio.problema.Problema, ...]
    squadre: tuple[mersenne_backend.dominio.squadra.Squadra, ...]
    consegne: tuple[mersenne_backend.dominio.consegna.Consegna, ...]
    jolly_registrati: tuple[mersenne_backend.dominio.jolly.Jolly, ...]
    jolly: tuple[mersenne_backend.dominio.jolly.Jolly, ...]
    tempo_gara: dt.timedelta
    chiave_sorteggio_gara: int
    chiavi_sorteggio_squadre: dict[int, int]


@dataclasses.dataclass(frozen=True)
class DatiPunteggioProiettati:
    """Proiezione condivisa per tutti i calcoli riferiti allo stesso punto."""

    gara_id: int
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara
    dati: DatiContributiProiettati
    contatori: dict[
        int, mersenne_backend.dominio.punteggio.DatiContatoriProblema
    ]


@dataclasses.dataclass(frozen=True)
class RisultatoClassificaSquadre:
    """Classifica e dati dettagliati prodotti allo stesso punto storico."""

    classifica: list[
        tuple[int, mersenne_backend.dominio.punteggio.ContributiSquadraGara]
    ]
    contributi_per_problema: dict[
        int,
        dict[int, mersenne_backend.dominio.punteggio.ContributiSquadraProblema],
    ]
    criterio_assegnazione_premi: str | None


async def proietta_dati_contributi(
    gara_id: int,
    problemi: list[mersenne_backend.dominio.problema.Problema],
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
    *,
    includi_jolly_registrati: bool = True,
    includi_chiavi_sorteggio_squadre: bool = True,
    contesto_strutturale: mersenne_backend.persistenza.contesto_proiezione.ContestoDatiStrutturali  # noqa: E501
    | None = None,
    contesto_operativo: mersenne_backend.persistenza.contesto_proiezione.ContestoDatiOperativi  # noqa: E501
    | None = None,
) -> DatiContributiProiettati:
    """Carica una volta i dati proiettati necessari ai contributi."""
    if contesto_operativo is not None:
        if (
            contesto_strutturale is not None
            and contesto_strutturale is not contesto_operativo.strutturale
        ):
            raise ValueError(
                "I contesti strutturale e operativo non coincidono"
            )
        contesto_strutturale = contesto_operativo.strutturale
    if contesto_strutturale is None:
        gara = await mersenne_backend.persistenza.gara.Gara.get(id=gara_id)
    else:
        contesto_strutturale.verifica_punto(gara_id, punto_proiezione)
        gara = contesto_strutturale.gara
    if contesto_strutturale is None:
        configurazione = await mersenne_backend.persistenza.gara.proietta_gara(
            gara, punto_proiezione
        )
        squadre = tuple(
            await mersenne_backend.persistenza.squadra.proietta_squadre(
                gara_id, punto_proiezione
            )
        )
    else:
        configurazione = await mersenne_backend.persistenza.gara.proietta_gara(
            gara, punto_proiezione, contesto_strutturale=contesto_strutturale
        )
        squadre = tuple(
            await mersenne_backend.persistenza.squadra.proietta_squadre(
                gara_id,
                punto_proiezione,
                contesto_strutturale=contesto_strutturale,
            )
        )
    if includi_chiavi_sorteggio_squadre:
        if contesto_strutturale is None:
            query_squadre = mersenne_backend.persistenza.squadra.Squadra.filter(
                gara_id=gara_id
            )
            squadre_persistenti = await query_squadre
            chiavi_sorteggio_squadre = {
                squadra.id: squadra.chiave_sorteggio
                for squadra in squadre_persistenti
            }
        else:
            chiavi_sorteggio_squadre = dict(
                contesto_strutturale.chiavi_sorteggio_squadre
            )
    else:
        chiavi_sorteggio_squadre = {}
    squadre_id = {squadra.id for squadra in squadre}
    if contesto_operativo is None:
        consegne_proiettate = (
            await mersenne_backend.persistenza.consegna.proietta_consegne(
                gara_id, problemi, punto_proiezione
            )
        )
    else:
        consegne_proiettate = (
            await mersenne_backend.persistenza.consegna.proietta_consegne(
                gara_id,
                problemi,
                punto_proiezione,
                contesto_operativo=contesto_operativo,
            )
        )
    consegne = tuple(
        consegna
        for consegna in consegne_proiettate
        if consegna.squadra_id in squadre_id
    )
    if contesto_operativo is None:
        query_stato = mersenne_backend.persistenza.tempo.StatoGara.filter(
            gara_id=gara_id,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
        )
        if punto_proiezione.sequenza is not None:
            query_stato = query_stato.filter(
                sequenza__lte=punto_proiezione.sequenza
            )
        chiusura_jolly_presente = await query_stato.exists()
    else:
        contesto_operativo.verifica_punto(gara_id, punto_proiezione)
        chiusura_jolly_presente = any(
            stato.tipo
            is (
                mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY
            )
            and (
                punto_proiezione.sequenza is None
                or stato.sequenza <= punto_proiezione.sequenza
            )
            for stato in contesto_operativo.stati
        )
    if chiusura_jolly_presente or includi_jolly_registrati:
        if contesto_operativo is None:
            jolly_proiettati = tuple(
                await mersenne_backend.persistenza.jolly.proietta_jolly(
                    gara_id, punto_proiezione
                )
            )
        else:
            jolly_proiettati = tuple(
                await mersenne_backend.persistenza.jolly.proietta_jolly(
                    gara_id,
                    punto_proiezione,
                    contesto_operativo=contesto_operativo,
                )
            )
    else:
        jolly_proiettati = ()
    problemi_id = {problema.id for problema in problemi}
    jolly_proiettati = tuple(
        scelta
        for scelta in jolly_proiettati
        if scelta.problema_id in problemi_id and scelta.squadra_id in squadre_id
    )
    jolly = jolly_proiettati if chiusura_jolly_presente else ()
    jolly_registrati = jolly_proiettati if includi_jolly_registrati else ()
    return DatiContributiProiettati(
        configurazione=configurazione,
        problemi=tuple(problemi),
        squadre=squadre,
        consegne=consegne,
        jolly_registrati=jolly_registrati,
        jolly=jolly,
        tempo_gara=punto_proiezione.tempo or dt.timedelta(),
        chiave_sorteggio_gara=gara.chiave_sorteggio,
        chiavi_sorteggio_squadre=chiavi_sorteggio_squadre,
    )


def calcola_dati_contatori_da_proiezione(
    dati: DatiContributiProiettati,
) -> dict[int, mersenne_backend.dominio.punteggio.DatiContatoriProblema]:
    """Calcola i contatori usando una proiezione già condivisa."""
    configurazione = dati.configurazione
    problemi = list(dati.problemi)
    squadre = sorted(dati.squadre, key=lambda squadra: squadra.num)
    consegne = list(dati.consegne)
    tempo_gara = dati.tempo_gara
    jolly_selezionati = list(dati.jolly_registrati)
    jolly = list(dati.jolly)
    jolly_per_problema: dict[
        int, dict[int, mersenne_backend.dominio.jolly.Jolly]
    ] = {problema.id: {} for problema in problemi}
    for scelta in jolly:
        if scelta.problema_id in jolly_per_problema:
            jolly_per_problema[scelta.problema_id][scelta.squadra_id] = scelta
    squadre_con_jolly_per_problema: dict[int, set[int]] = {
        problema.id: set() for problema in problemi
    }
    for scelta in jolly_selezionati:
        if scelta.problema_id in squadre_con_jolly_per_problema:
            squadre_con_jolly_per_problema[scelta.problema_id].add(
                scelta.squadra_id
            )
    consegne_per_problema: dict[
        int, list[mersenne_backend.dominio.consegna.Consegna]
    ] = {problema.id: [] for problema in problemi}
    for consegna in consegne:
        if consegna.problema_id in consegne_per_problema:
            consegne_per_problema[consegna.problema_id].append(consegna)
    risultato: dict[
        int, mersenne_backend.dominio.punteggio.DatiContatoriProblema
    ] = {}
    for problema in problemi:
        consegne_problema = consegne_per_problema[problema.id]
        contatori = mersenne_backend.dominio.punteggio.calcola_contatori_problema(  # noqa: E501
            consegne_problema,
            squadre,
            configurazione.durata_crescita_secondi,
            blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=(
                configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
            ),
            max_risposte_errate_per_squadra_per_incremento_punti_problema=(
                configurazione.max_risposte_errate_per_squadra_per_incremento_punti_problema
            ),
        )
        tempo_blocco = mersenne_backend.dominio.punteggio.calcola_tempo_blocco_crescita_problema(  # noqa: E501
            consegne_problema,
            squadre,
            configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette,
        )
        contributi_valore = mersenne_backend.dominio.punteggio.calcola_contributi_valore_problema(  # noqa: E501
            configurazione,
            contatori,
            problema.valore_iniziale,
            tempo_gara,
            tempo_blocco,
        )
        valore_problema = (
            contributi_valore.valore_iniziale
            + contributi_valore.incremento_punti_per_risposte_errate
            + contributi_valore.crescita_punti_per_tempo
        )
        contributi_squadre = (
            mersenne_backend.dominio.punteggio.calcola_contributi_squadre(
                configurazione,
                consegne_problema,
                squadre,
                valore_problema,
                jolly_per_problema[problema.id],
            )
        )
        bonus_punti_per_ordine_risposte_corrette = (
            configurazione.bonus_punti_per_ordine_risposte_corrette[
                contatori.risposte_corrette - 1
            ]
            if 0
            < contatori.risposte_corrette
            <= len(configurazione.bonus_punti_per_ordine_risposte_corrette)
            else 0
        )
        crescita_massima = mersenne_backend.dominio.punteggio.calcola_incremento_temporale_problema(  # noqa: E501
            configurazione,
            dt.timedelta(seconds=configurazione.durata_crescita_secondi),
        )
        punteggi_per_premio = {
            squadra_id: (
                mersenne_backend.dominio.punteggio.calcola_punteggio_per_premio(
                    configurazione.criterio_assegnazione_premi,
                    contributi_squadra,
                )
            )
            for squadra_id, contributi_squadra in contributi_squadre.items()
        }
        risultato[problema.id] = (
            mersenne_backend.dominio.punteggio.DatiContatoriProblema(
                configurazione=configurazione,
                problema=problema,
                contatori=contatori,
                contributi_valore=contributi_valore,
                contributi_squadre=contributi_squadre,
                squadre_con_jolly=squadre_con_jolly_per_problema[problema.id],
                valore_problema=valore_problema,
                bonus_punti_per_ordine_risposte_corrette=(
                    bonus_punti_per_ordine_risposte_corrette
                ),
                bloccato=(
                    (
                        contatori.risposte_corrette
                        >= configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette  # noqa: E501
                        if configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette  # noqa: E501
                        is not None
                        else False
                    )
                    or contributi_valore.crescita_punti_per_tempo
                    >= crescita_massima
                ),
                punteggi_per_premio=punteggi_per_premio,
                squadre=tuple(squadre),
            )
        )
    return risultato


async def calcola_dati_contatori_problemi(
    gara_id: int,
    problemi: list[mersenne_backend.dominio.problema.Problema],
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
    *,
    contesto_strutturale: mersenne_backend.persistenza.contesto_proiezione.ContestoDatiStrutturali  # noqa: E501
    | None = None,
    contesto_operativo: mersenne_backend.persistenza.contesto_proiezione.ContestoDatiOperativi  # noqa: E501
    | None = None,
) -> dict[int, mersenne_backend.dominio.punteggio.DatiContatoriProblema]:
    """Calcola i contatori mantenendo il contratto del consumatore esistente."""
    if contesto_operativo is not None:
        if (
            contesto_strutturale is not None
            and contesto_strutturale is not contesto_operativo.strutturale
        ):
            raise ValueError(
                "I contesti strutturale e operativo non coincidono"
            )
        contesto_strutturale = contesto_operativo.strutturale
    if contesto_strutturale is None and contesto_operativo is None:
        dati = await proietta_dati_contributi(
            gara_id,
            problemi,
            punto_proiezione,
            includi_chiavi_sorteggio_squadre=False,
        )
    else:
        dati = await proietta_dati_contributi(
            gara_id,
            problemi,
            punto_proiezione,
            includi_chiavi_sorteggio_squadre=False,
            contesto_strutturale=contesto_strutturale,
            contesto_operativo=contesto_operativo,
        )
    return calcola_dati_contatori_da_proiezione(dati)


async def proietta_dati_punteggio(
    gara_id: int,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
    problemi: list[mersenne_backend.dominio.problema.Problema] | None = None,
    *,
    includi_jolly_registrati: bool = True,
    includi_chiavi_sorteggio_squadre: bool = True,
    contesto_strutturale: mersenne_backend.persistenza.contesto_proiezione.ContestoDatiStrutturali  # noqa: E501
    | None = None,
    contesto_operativo: mersenne_backend.persistenza.contesto_proiezione.ContestoDatiOperativi  # noqa: E501
    | None = None,
) -> DatiPunteggioProiettati:
    """Prepara una sola proiezione per classifica e viste dei problemi."""
    if contesto_operativo is not None:
        if (
            contesto_strutturale is not None
            and contesto_strutturale is not contesto_operativo.strutturale
        ):
            raise ValueError(
                "I contesti strutturale e operativo non coincidono"
            )
        contesto_strutturale = contesto_operativo.strutturale
    if problemi is None:
        if contesto_strutturale is None:
            problemi = (
                await mersenne_backend.persistenza.problema.proietta_problemi(
                    gara_id, punto_proiezione
                )
            )
        else:
            problemi = (
                await mersenne_backend.persistenza.problema.proietta_problemi(
                    gara_id,
                    punto_proiezione,
                    contesto_strutturale=contesto_strutturale,
                )
            )
    problemi = sorted(problemi, key=lambda problema: problema.num)
    if contesto_strutturale is None and contesto_operativo is None:
        dati = await proietta_dati_contributi(
            gara_id,
            problemi,
            punto_proiezione,
            includi_jolly_registrati=includi_jolly_registrati,
            includi_chiavi_sorteggio_squadre=includi_chiavi_sorteggio_squadre,
        )
    else:
        dati = await proietta_dati_contributi(
            gara_id,
            problemi,
            punto_proiezione,
            includi_jolly_registrati=includi_jolly_registrati,
            includi_chiavi_sorteggio_squadre=includi_chiavi_sorteggio_squadre,
            contesto_strutturale=contesto_strutturale,
            contesto_operativo=contesto_operativo,
        )
    return DatiPunteggioProiettati(
        gara_id=gara_id,
        punto_proiezione=punto_proiezione,
        dati=dati,
        contatori=calcola_dati_contatori_da_proiezione(dati),
    )


async def contributi_squadre_problemi(
    gara_id: int,
    problemi: list[mersenne_backend.dominio.problema.Problema],
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
    *,
    contesto_strutturale: mersenne_backend.persistenza.contesto_proiezione.ContestoDatiStrutturali  # noqa: E501
    | None = None,
    contesto_operativo: mersenne_backend.persistenza.contesto_proiezione.ContestoDatiOperativi  # noqa: E501
    | None = None,
) -> dict[
    int, dict[int, mersenne_backend.dominio.punteggio.ContributiSquadraProblema]
]:
    """Calcola in un'unica proiezione i contributi di tutti i problemi."""
    dati = await proietta_dati_contributi(
        gara_id,
        problemi,
        punto_proiezione,
        includi_jolly_registrati=False,
        includi_chiavi_sorteggio_squadre=False,
        contesto_strutturale=contesto_strutturale,
        contesto_operativo=contesto_operativo,
    )
    return calcola_contributi_squadre_problemi(dati)


def calcola_contributi_squadre_problemi(
    dati: DatiContributiProiettati,
) -> dict[
    int, dict[int, mersenne_backend.dominio.punteggio.ContributiSquadraProblema]
]:
    """Calcola i contributi usando dati già proiettati allo stesso punto."""
    configurazione = dati.configurazione
    problemi = dati.problemi
    consegne = dati.consegne
    squadre = dati.squadre
    tempo_gara = dati.tempo_gara
    jolly_per_problema: dict[
        int, dict[int, mersenne_backend.dominio.jolly.Jolly]
    ] = {problema.id: {} for problema in problemi}
    for jolly in dati.jolly:
        if jolly.problema_id in jolly_per_problema:
            jolly_per_problema[jolly.problema_id][jolly.squadra_id] = jolly
    consegne_per_problema: dict[
        int, list[mersenne_backend.dominio.consegna.Consegna]
    ] = {problema.id: [] for problema in problemi}
    for consegna in consegne:
        if consegna.corretta is None:  # pragma: no cover
            raise RuntimeError(
                "La proiezione ha prodotto una consegna senza esito"
            )
        if consegna.problema_id in consegne_per_problema:
            consegne_per_problema[consegna.problema_id].append(consegna)
    contributi: dict[
        int,
        dict[int, mersenne_backend.dominio.punteggio.ContributiSquadraProblema],
    ] = {}
    for problema in problemi:
        consegne_problema = consegne_per_problema[problema.id]
        contatori = mersenne_backend.dominio.punteggio.calcola_contatori_problema(  # noqa: E501
            consegne_problema,
            squadre,
            configurazione.durata_crescita_secondi,
            blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=(
                configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
            ),
            max_risposte_errate_per_squadra_per_incremento_punti_problema=(
                configurazione.max_risposte_errate_per_squadra_per_incremento_punti_problema
            ),
        )
        tempo_blocco = mersenne_backend.dominio.punteggio.calcola_tempo_blocco_crescita_problema(  # noqa: E501
            consegne_problema,
            squadre,
            configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette,
        )
        contributi_valore = mersenne_backend.dominio.punteggio.calcola_contributi_valore_problema(  # noqa: E501
            configurazione,
            contatori,
            problema.valore_iniziale,
            tempo_gara,
            tempo_blocco,
        )
        valore_problema = (
            contributi_valore.valore_iniziale
            + contributi_valore.incremento_punti_per_risposte_errate
            + contributi_valore.crescita_punti_per_tempo
        )
        contributi[problema.id] = (
            mersenne_backend.dominio.punteggio.calcola_contributi_squadre(
                configurazione,
                consegne_problema,
                squadre,
                valore_problema,
                jolly_per_problema[problema.id],
            )
        )
    return contributi


async def _calcola_risultato_classifica(
    gara_id: int,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
    dati: DatiContributiProiettati,
    contributi_per_problema: dict[
        int,
        dict[int, mersenne_backend.dominio.punteggio.ContributiSquadraProblema],
    ],
    contesto_operativo: mersenne_backend.persistenza.contesto_proiezione.ContestoDatiOperativi  # noqa: E501
    | None = None,
) -> RisultatoClassificaSquadre:
    """Completa la classifica da dati e contributi già calcolati."""
    problemi = list(dati.problemi)
    configurazione = dati.configurazione
    squadre = list(dati.squadre)
    punti_iniziali = {
        squadra.id: mersenne_backend.dominio.punteggio.calcola_punti_iniziali_squadra(  # noqa: E501
            len(problemi), configurazione.punti_iniziali_squadra
        )
        for squadra in squadre
    }
    contributi = [contributi_per_problema[problema.id] for problema in problemi]
    consegne = list(dati.consegne)
    numeri = {squadra.id: squadra.num for squadra in squadre}
    consegne_per_problema: dict[
        int, list[mersenne_backend.dominio.consegna.Consegna]
    ] = {problema.id: [] for problema in problemi}
    for consegna in consegne:
        if consegna.corretta is None:  # pragma: no cover
            raise RuntimeError(
                "La proiezione ha prodotto una consegna senza esito"
            )
        consegne_per_problema[consegna.problema_id].append(consegna)
    superbonus = mersenne_backend.dominio.punteggio.calcola_bonus_per_soluzione_completa_squadre(  # noqa: E501
        configurazione, consegne_per_problema, squadre
    )
    bonus_manuali = {squadra.id: 0 for squadra in squadre}
    if contesto_operativo is None:
        bonus_proiettati = await mersenne_backend.persistenza.bonus_manuale.proietta_bonus_manuali(  # noqa: E501
            gara_id, punto_proiezione
        )
    else:
        bonus_proiettati = await mersenne_backend.persistenza.bonus_manuale.proietta_bonus_manuali(  # noqa: E501
            gara_id, punto_proiezione, contesto_operativo=contesto_operativo
        )
    for bonus in bonus_proiettati:
        if bonus.squadra_id in bonus_manuali:
            bonus_manuali[bonus.squadra_id] += bonus.punti
    contributi_squadre = (
        mersenne_backend.dominio.punteggio.calcola_contributi_squadre_gara(
            punti_iniziali, contributi, superbonus, bonus_manuali
        )
    )
    problema_jolly_per_squadra: dict[int, int] = {}
    jolly_per_problema: dict[
        int, dict[int, mersenne_backend.dominio.jolly.Jolly]
    ] = {problema.id: {} for problema in problemi}
    for jolly in dati.jolly:
        problema_jolly_per_squadra[jolly.squadra_id] = jolly.problema_id
        if jolly.problema_id in jolly_per_problema:
            jolly_per_problema[jolly.problema_id][jolly.squadra_id] = jolly
    criteri_spareggio = configurazione.criteri_spareggio
    if criteri_spareggio is None:
        criteri_spareggio = ("punteggio_jolly", "punteggi_problemi")
    calcola_punteggi_risposte = (
        "punteggi_risposte_corrette" in criteri_spareggio
    )
    valori_iniziali_problemi = {
        problema.id: problema.valore_iniziale for problema in problemi
    }
    punteggi_risposte_corrette: dict[int, list[int]] = {}
    if calcola_punteggi_risposte:
        punteggi_risposte_corrette = {squadra.id: [] for squadra in squadre}
        for problema in problemi:
            jolly_problema_per_squadra = jolly_per_problema[problema.id]
            punteggi_problema = mersenne_backend.dominio.punteggio.calcola_punteggi_risposte_corrette(  # noqa: E501
                configurazione,
                consegne_per_problema[problema.id],
                squadre,
                valori_iniziali_problemi[problema.id],
                jolly_problema_per_squadra,
            )
            for squadra_id, punteggi in punteggi_problema.items():
                punteggi_risposte_corrette[squadra_id].extend(punteggi)
    dati_spareggio: dict[
        int, mersenne_backend.dominio.punteggio.DatiSpareggioSquadra
    ] = {}
    for squadra in squadre:
        contributi_problemi_squadra = [
            contributi_per_problema[problema.id].get(squadra.id)
            for problema in problemi
        ]
        contributi_presenti_squadra = [
            contributo
            for contributo in contributi_problemi_squadra
            if contributo is not None
        ]
        punteggi_problemi = tuple(
            sorted(
                (
                    0
                    if contributo is None
                    else (
                        contributo.punti_problema
                        + contributo.penalita_punti_per_risposte_errate
                        + contributo.bonus_punti_per_ordine_risposte_corrette
                    )
                    for contributo in contributi_problemi_squadra
                ),
                reverse=True,
            )
        )
        problema_jolly = problema_jolly_per_squadra.get(squadra.id)
        punteggio_jolly = 0
        if problema_jolly is not None:
            contributo_jolly = contributi_per_problema[problema_jolly].get(
                squadra.id
            )
            if contributo_jolly is not None:
                punteggio_jolly = (
                    contributo_jolly.punti_problema
                    + contributo_jolly.penalita_punti_per_risposte_errate
                    + contributo_jolly.bonus_punti_per_ordine_risposte_corrette
                )
        dati_spareggio[squadra.id] = (
            mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
                punteggio_jolly=punteggio_jolly,
                punteggi_risposte_corrette=tuple(
                    sorted(punteggi_risposte_corrette[squadra.id], reverse=True)
                )
                if calcola_punteggi_risposte
                else (),
                punteggi_problemi=punteggi_problemi,
                numero_squadra=numeri[squadra.id],
                chiave_sorteggio=dati.chiavi_sorteggio_squadre[squadra.id],
                numero_problemi_risolti=sum(
                    contributo.contatori.risposte_corrette > 0
                    for contributo in contributi_presenti_squadra
                ),
                numero_risposte_errate=sum(
                    contributo.contatori.risposte_errate
                    for contributo in contributi_presenti_squadra
                ),
            )
        )
    classifica = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi(
            dati.chiave_sorteggio_gara,
            contributi_squadre,
            dati_spareggio,
            criteri_spareggio,
        )
    )
    return RisultatoClassificaSquadre(
        classifica=classifica,
        contributi_per_problema=contributi_per_problema,
        criterio_assegnazione_premi=configurazione.criterio_assegnazione_premi,
    )


async def calcola_dati_classifica_squadre_gara(
    gara_id: int,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
    dati_punteggio: DatiPunteggioProiettati | None = None,
    *,
    contesto_operativo: mersenne_backend.persistenza.contesto_proiezione.ContestoDatiOperativi  # noqa: E501
    | None = None,
) -> RisultatoClassificaSquadre:
    """Calcola la classifica usando il percorso leggero o quello condiviso."""
    if dati_punteggio is None:
        contesto_strutturale = (
            None
            if contesto_operativo is None
            else contesto_operativo.strutturale
        )
        problemi = list(
            await mersenne_backend.persistenza.problema.proietta_problemi(
                gara_id,
                punto_proiezione,
                contesto_strutturale=contesto_strutturale,
            )
        )
        dati = await proietta_dati_contributi(
            gara_id,
            problemi,
            punto_proiezione,
            includi_jolly_registrati=False,
            includi_chiavi_sorteggio_squadre=True,
            contesto_operativo=contesto_operativo,
        )
        contributi_per_problema = calcola_contributi_squadre_problemi(dati)
    else:
        if (
            dati_punteggio.gara_id != gara_id
            or dati_punteggio.punto_proiezione != punto_proiezione
        ):
            raise ValueError(
                "La proiezione del punteggio non corrisponde "
                "alla gara o al punto"
            )
        gara_id = dati_punteggio.gara_id
        punto_proiezione = dati_punteggio.punto_proiezione
        dati = dati_punteggio.dati
        contributi_per_problema = {
            problema_id: dati_problema.contributi_squadre
            for problema_id, dati_problema in dati_punteggio.contatori.items()
        }
    return await _calcola_risultato_classifica(
        gara_id,
        punto_proiezione,
        dati,
        contributi_per_problema,
        contesto_operativo,
    )


async def classifica_squadre_gara(
    gara_id: int,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> list[tuple[int, mersenne_backend.dominio.punteggio.ContributiSquadraGara]]:
    """Calcola la sola classifica, mantenendo il contratto pubblico storico."""
    risultato = await calcola_dati_classifica_squadre_gara(
        gara_id, punto_proiezione
    )
    return risultato.classifica
