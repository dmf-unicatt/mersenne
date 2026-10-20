# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Calcolo persistente dei contributi di un problema."""

import datetime as dt

import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.jolly
import mersenne_backend.dominio.problema
import mersenne_backend.dominio.punteggio
import mersenne_backend.dominio.tempo
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo


async def calcola_dati_contatori_problema(
    gara_id: int,
    problema_id: int,
) -> mersenne_backend.dominio.punteggio.DatiContatoriProblema:
    """Carica i dati e delega i calcoli puri al dominio."""
    problema_persistito = (
        await mersenne_backend.persistenza.problema.Problema.get(
            id=problema_id,
            gara_id=gara_id,
        )
    )
    problema = await mersenne_backend.persistenza.problema.proietta_problema(
        problema_persistito
    )
    gara = await problema_persistito.gara
    problemi = await mersenne_backend.persistenza.problema.proietta_problemi(
        gara_id
    )
    consegne = await mersenne_backend.persistenza.consegna.proietta_consegne(
        gara_id, problemi
    )
    squadre = await mersenne_backend.persistenza.squadra.proietta_squadre(
        gara_id
    )
    consegne_problema = [
        consegna for consegna in consegne if consegna.problema_id == problema_id
    ]
    contatori = mersenne_backend.dominio.punteggio.calcola_contatori_problema(
        consegne_problema, squadre
    )
    tempo_gara = mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        await mersenne_backend.persistenza.tempo.cronologia_dominio(gara_id),
        dt.datetime.now(dt.UTC),
    )
    configurazione = await mersenne_backend.persistenza.gara.proietta_gara(gara)
    contributi_valore = (
        mersenne_backend.dominio.punteggio.calcola_contributi_valore_problema(
            configurazione,
            contatori,
            problema.valore_iniziale,
            dt.timedelta() if tempo_gara is None else tempo_gara,
            mersenne_backend.dominio.punteggio.calcola_tempo_blocco_deriva(
                consegne_problema,
                squadre,
                configurazione.deriva,
            ),
        )
    )
    contributi_squadre = (
        await contributi_squadre_problemi(gara_id, [problema])
    )[problema_id]
    squadre_con_jolly = {
        scelta.squadra_id
        for scelta in await mersenne_backend.persistenza.jolly.proietta_jolly(
            gara_id
        )
        if scelta.problema_id == problema_id
    }
    return mersenne_backend.dominio.punteggio.DatiContatoriProblema(
        configurazione=configurazione,
        problema=problema,
        contatori=contatori,
        contributi_valore=contributi_valore,
        contributi_squadre=contributi_squadre,
        squadre_con_jolly=squadre_con_jolly,
    )


async def calcola_dati_contatori_problemi(
    gara_id: int,
    problemi: list[mersenne_backend.dominio.problema.Problema],
) -> dict[int, mersenne_backend.dominio.punteggio.DatiContatoriProblema]:
    """Calcola i dati dei contatori per tutti i problemi della gara."""
    gara = await mersenne_backend.persistenza.gara.Gara.get(id=gara_id)
    configurazione = await mersenne_backend.persistenza.gara.proietta_gara(gara)
    consegne = await mersenne_backend.persistenza.consegna.proietta_consegne(
        gara_id, problemi
    )
    squadre = await mersenne_backend.persistenza.squadra.proietta_squadre(
        gara_id
    )
    cronologia = await mersenne_backend.persistenza.tempo.cronologia_dominio(
        gara_id
    )
    tempo_gara = mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        cronologia, dt.datetime.now(dt.UTC)
    )
    jolly = await mersenne_backend.persistenza.jolly.proietta_jolly(gara_id)
    jolly_per_problema: dict[
        int, dict[int, mersenne_backend.dominio.jolly.Jolly]
    ] = {problema.id: {} for problema in problemi}
    for scelta in jolly:
        if scelta.problema_id in jolly_per_problema:
            jolly_per_problema[scelta.problema_id][scelta.squadra_id] = scelta
    risultato: dict[
        int, mersenne_backend.dominio.punteggio.DatiContatoriProblema
    ] = {}
    for problema in problemi:
        consegne_problema = [
            consegna
            for consegna in consegne
            if consegna.problema_id == problema.id
        ]
        contatori = (
            mersenne_backend.dominio.punteggio.calcola_contatori_problema(
                consegne_problema, squadre
            )
        )
        contributi_valore = mersenne_backend.dominio.punteggio.calcola_contributi_valore_problema(  # noqa: E501
            configurazione,
            contatori,
            problema.valore_iniziale,
            dt.timedelta() if tempo_gara is None else tempo_gara,
            mersenne_backend.dominio.punteggio.calcola_tempo_blocco_deriva(
                consegne_problema,
                squadre,
                configurazione.deriva,
            ),
        )
        contributi_squadre = (
            mersenne_backend.dominio.punteggio.calcola_contributi_squadre(
                configurazione,
                consegne_problema,
                squadre,
                problema.valore_iniziale,
                jolly_per_problema[problema.id],
            )
        )
        risultato[problema.id] = (
            mersenne_backend.dominio.punteggio.DatiContatoriProblema(
                configurazione=configurazione,
                problema=problema,
                contatori=contatori,
                contributi_valore=contributi_valore,
                contributi_squadre=contributi_squadre,
                squadre_con_jolly={
                    scelta.squadra_id
                    for scelta in jolly
                    if scelta.problema_id == problema.id
                },
            )
        )
    return risultato


async def contributi_squadre_problemi(
    gara_id: int,
    problemi: list[mersenne_backend.dominio.problema.Problema],
) -> dict[
    int,
    dict[int, mersenne_backend.dominio.punteggio.ContributiSquadraProblema],
]:
    """Calcola in un'unica proiezione i contributi di tutti i problemi."""
    gara = await mersenne_backend.persistenza.gara.Gara.get(id=gara_id)
    configurazione = await mersenne_backend.persistenza.gara.proietta_gara(gara)
    consegne = await mersenne_backend.persistenza.consegna.proietta_consegne(
        gara_id, problemi
    )
    squadre = await mersenne_backend.persistenza.squadra.proietta_squadre(
        gara_id
    )
    for consegna in consegne:
        assert consegna.corretta is not None
    jolly_per_problema: dict[
        int, dict[int, mersenne_backend.dominio.jolly.Jolly]
    ] = {problema.id: {} for problema in problemi}
    if await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
    ).exists():
        for jolly in await (mersenne_backend.persistenza.jolly.proietta_jolly)(
            gara_id
        ):
            if jolly.problema_id not in jolly_per_problema:
                continue
            jolly_per_problema[jolly.problema_id][jolly.squadra_id] = jolly
    contributi: dict[
        int,
        dict[int, mersenne_backend.dominio.punteggio.ContributiSquadraProblema],
    ] = {}
    for problema in problemi:
        consegne_problema = [
            consegna
            for consegna in consegne
            if consegna.problema_id == problema.id
        ]
        contributi[problema.id] = (
            mersenne_backend.dominio.punteggio.calcola_contributi_squadre(
                configurazione,
                consegne_problema,
                squadre,
                problema.valore_iniziale,
                jolly_per_problema[problema.id],
            )
        )
    return contributi


async def classifica_squadre_gara(
    gara_id: int,
) -> list[tuple[int, mersenne_backend.dominio.punteggio.ContributiSquadraGara]]:
    """Calcola la classifica persistita usando il replay del dominio."""
    gara = await mersenne_backend.persistenza.gara.Gara.get(id=gara_id)
    configurazione = await mersenne_backend.persistenza.gara.proietta_gara(gara)
    problemi = sorted(
        await mersenne_backend.persistenza.problema.proietta_problemi(gara_id),
        key=lambda problema: problema.num,
    )
    squadre = await mersenne_backend.persistenza.squadra.proietta_squadre(
        gara_id
    )
    punti_iniziali = {
        squadra.id: mersenne_backend.dominio.punteggio.calcola_punti_iniziali_squadra(  # noqa: E501
            len(problemi), configurazione.punti_iniziali_squadra
        )
        for squadra in squadre
    }
    contributi_per_problema = await contributi_squadre_problemi(
        gara_id, problemi
    )
    contributi = [contributi_per_problema[problema.id] for problema in problemi]
    consegne = await mersenne_backend.persistenza.consegna.proietta_consegne(
        gara_id, problemi
    )
    numeri = {squadra.id: squadra.num for squadra in squadre}
    consegne_per_problema: dict[
        int, list[mersenne_backend.dominio.consegna.Consegna]
    ] = {problema.id: [] for problema in problemi}
    for consegna in consegne:
        assert consegna.corretta is not None
        consegne_per_problema[consegna.problema_id].append(consegna)
    superbonus = {
        squadra.id: (
            mersenne_backend.dominio.punteggio.calcola_bonus_per_soluzione_completa(
                configurazione,
                consegne_per_problema,
                squadra.id,
            )
        )
        for squadra in squadre
    }
    bonus_manuali = {squadra.id: 0 for squadra in squadre}
    for bonus in await (
        mersenne_backend.persistenza.bonus_manuale.proietta_bonus_manuali(
            gara_id
        )
    ):
        bonus_manuali[bonus.squadra_id] += bonus.punti
    contributi_squadre = (
        mersenne_backend.dominio.punteggio.calcola_contributi_squadre_gara(
            punti_iniziali,
            contributi,
            superbonus,
            bonus_manuali,
        )
    )
    problema_jolly_per_squadra: dict[int, int] = {}
    jolly_per_squadra: dict[int, mersenne_backend.dominio.jolly.Jolly] = {}
    if await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
    ).exists():
        for jolly in await (mersenne_backend.persistenza.jolly.proietta_jolly)(
            gara_id
        ):
            problema_jolly_per_squadra[jolly.squadra_id] = jolly.problema_id
            jolly_per_squadra[jolly.squadra_id] = jolly
    valori_iniziali_problemi = {
        problema.id: problema.valore_iniziale for problema in problemi
    }
    punteggi_risposte_corrette: dict[int, list[int]] = {
        squadra.id: [] for squadra in squadre
    }
    for problema in problemi:
        jolly_problema_per_squadra = {
            squadra_id: jolly
            for squadra_id, jolly in jolly_per_squadra.items()
            if problema_jolly_per_squadra.get(squadra_id) == problema.id
        }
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
            contributi_problema[squadra.id]
            for contributi_problema in contributi
            if squadra.id in contributi_problema
        ]
        punteggi_problemi = tuple(
            sorted(
                (
                    contributo.punti_problema
                    + contributo.penalita_punti_per_risposte_errate
                    + contributo.bonus_punti_per_ordine_risposte_corrette
                    for contributo in contributi_problemi_squadra
                ),
                reverse=True,
            )
        )
        problema_jolly = problema_jolly_per_squadra.get(squadra.id)
        punteggio_jolly = 0
        if problema_jolly is not None:
            posizione_problema = next(
                indice
                for indice, problema in enumerate(problemi)
                if problema.id == problema_jolly
            )
            contributo_jolly = contributi_problemi_squadra[posizione_problema]
            punteggio_jolly = (
                contributo_jolly.punti_problema
                + contributo_jolly.penalita_punti_per_risposte_errate
                + contributo_jolly.bonus_punti_per_ordine_risposte_corrette
            )
        dati_spareggio[squadra.id] = (
            mersenne_backend.dominio.punteggio.DatiSpareggioSquadra(
                punteggio_jolly=punteggio_jolly,
                punteggi_risposte_corrette=tuple(
                    sorted(
                        punteggi_risposte_corrette[squadra.id],
                        reverse=True,
                    )
                ),
                punteggi_problemi=punteggi_problemi,
                numero_squadra=numeri[squadra.id],
            )
        )
    criteri_spareggio = configurazione.criteri_spareggio
    if criteri_spareggio is None:
        criteri_spareggio = ("numero_squadra",)
    return mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi(
        contributi_squadre,
        dati_spareggio,
        criteri_spareggio,
    )


async def premi_migliore_risposta_esclusa_prima_classificata(
    gara_id: int,
    classifica: list[
        tuple[int, mersenne_backend.dominio.punteggio.ContributiSquadraGara]
    ],
) -> dict[int, tuple[int, int]]:
    """Restituisce problema e punteggio del premio eventualmente assegnato."""
    gara = await mersenne_backend.persistenza.gara.Gara.get(id=gara_id)
    configurazione = await mersenne_backend.persistenza.gara.proietta_gara(gara)
    criterio_assegnazione_premi = configurazione.criterio_assegnazione_premi
    if criterio_assegnazione_premi is None:
        return {}
    problemi = await mersenne_backend.persistenza.problema.proietta_problemi(
        gara_id
    )
    candidati: dict[int, tuple[int, int, dt.timedelta, int]] = {}
    contributi_per_problema = await contributi_squadre_problemi(
        gara_id, problemi
    )
    for problema in problemi:
        contributi = contributi_per_problema[problema.id]
        for squadra_id, contributo in contributi.items():
            tempo = contributo.contatori.tempo_prima_risposta_corretta
            sequenza = contributo.contatori.sequenza_prima_risposta_corretta
            if tempo is None or sequenza is None:
                continue
            punteggio = (
                mersenne_backend.dominio.punteggio.calcola_punteggio_per_premio(
                    criterio_assegnazione_premi,
                    contributo,
                )
            )
            assert punteggio is not None
            candidato = (
                problema.id,
                punteggio,
                tempo,
                sequenza,
            )
            precedente = candidati.get(squadra_id)
            if precedente is None or (
                punteggio > precedente[1]
                or (
                    punteggio == precedente[1]
                    and (candidato[2], candidato[3])
                    < (precedente[2], precedente[3])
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
