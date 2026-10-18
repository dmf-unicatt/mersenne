# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Calcolo persistente dei contributi di un problema."""

import datetime as dt  # noqa: TC003
import typing

import mersenne_backend.dominio.punteggio
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.revisione_bonus_manuale
import mersenne_backend.persistenza.revisione_gara
import mersenne_backend.persistenza.revisione_squadra
import mersenne_backend.persistenza.squadra


async def contributi_squadre_problema(
    gara_id: int,
    problema_id: int,
) -> dict[int, mersenne_backend.dominio.punteggio.ContributiSquadraProblema]:
    """Calcola i contributi correnti delle squadre per un problema."""
    gara = await mersenne_backend.persistenza.gara.Gara.get(id=gara_id)
    configurazione = (
        await mersenne_backend.persistenza.revisione_gara.parametri_effettivi(
            gara
        )
    )
    problema = await mersenne_backend.persistenza.problema.Problema.get(
        id=problema_id,
        gara_id=gara_id,
    )
    problema_proiettato = (
        await mersenne_backend.persistenza.problema.proietta_problema(
            problema, None
        )
    )
    consegne = await mersenne_backend.persistenza.consegna.proietta_consegne(
        gara_id
    )
    squadre = await mersenne_backend.persistenza.squadra.Squadra.filter(
        gara_id=gara_id
    )
    numeri = {}
    ospiti = {}
    for squadra in squadre:
        (
            num,
            _,
            ospite,
        ) = await (
            mersenne_backend.persistenza.revisione_squadra.parametri_effettivi(
                squadra
            )
        )
        numeri[squadra.id] = num
        ospiti[squadra.id] = ospite
    for consegna in consegne:
        assert consegna.corretta is not None
    eventi = []
    for consegna in consegne:
        if consegna.problema_id != problema_id:
            continue
        assert consegna.corretta is not None
        eventi.append(
            mersenne_backend.dominio.punteggio.EventoRispostaProblema(
                squadra_id=consegna.squadra_id,
                corretta=consegna.corretta,
                ospite=ospiti[consegna.squadra_id],
                tempo_gara=consegna.tempo_gara,
                sequenza=consegna.sequenza,
            )
        )
    eventi_jolly = {}
    if await mersenne_backend.persistenza.jolly.FineInserimentoJolly.exists(
        gara_id=gara_id
    ):
        for scelta in await (mersenne_backend.persistenza.jolly.proietta_jolly)(
            gara_id
        ):
            if scelta.problema_id != problema_id:
                continue
            eventi_jolly[scelta.squadra_id] = (
                mersenne_backend.dominio.punteggio.EventoJollyProblema(
                    squadra_id=scelta.squadra_id,
                    tempo_gara=scelta.tempo_gara,
                    sequenza=scelta.sequenza,
                )
            )
    return mersenne_backend.dominio.punteggio.calcola_contributi_squadre(
        configurazione,
        eventi,
        problema_proiettato.valore_iniziale,
        eventi_jolly,
    )


async def classifica_squadre_gara(
    gara_id: int,
) -> list[tuple[int, mersenne_backend.dominio.punteggio.ContributiSquadraGara]]:
    """Calcola la classifica persistita usando il replay del dominio."""
    gara = await mersenne_backend.persistenza.gara.Gara.get(id=gara_id)
    configurazione = (
        await mersenne_backend.persistenza.revisione_gara.parametri_effettivi(
            gara
        )
    )
    problemi = await mersenne_backend.persistenza.problema.Problema.filter(
        gara_id=gara_id
    )
    numeri_problemi = {
        problema.id: (
            await mersenne_backend.persistenza.problema.proietta_problema(
                problema,
                None,
            )
        ).num
        for problema in problemi
    }
    problemi.sort(key=lambda problema: numeri_problemi[problema.id])
    squadre = await mersenne_backend.persistenza.squadra.Squadra.filter(
        gara_id=gara_id
    )
    punti_iniziali = {
        squadra.id: mersenne_backend.dominio.punteggio.calcola_punti_iniziali_squadra(  # noqa: E501
            len(problemi), configurazione.punti_iniziali_squadra
        )
        for squadra in squadre
    }
    contributi = [
        await contributi_squadre_problema(gara_id, problema.id)
        for problema in problemi
    ]
    consegne = await (mersenne_backend.persistenza.consegna.proietta_consegne)(
        gara_id
    )
    numeri = {}
    ospiti = {}
    for squadra in squadre:
        (
            num,
            _,
            ospite,
        ) = await (
            mersenne_backend.persistenza.revisione_squadra.parametri_effettivi(
                squadra
            )
        )
        numeri[squadra.id] = num
        ospiti[squadra.id] = ospite
    eventi_per_problema: dict[
        int, list[mersenne_backend.dominio.punteggio.EventoRispostaProblema]
    ] = {problema.id: [] for problema in problemi}
    for consegna in consegne:
        assert consegna.corretta is not None
        eventi_per_problema[consegna.problema_id].append(
            mersenne_backend.dominio.punteggio.EventoRispostaProblema(
                squadra_id=consegna.squadra_id,
                corretta=consegna.corretta,
                ospite=ospiti[consegna.squadra_id],
                tempo_gara=consegna.tempo_gara,
                sequenza=consegna.sequenza,
            )
        )
    superbonus = {
        squadra.id: (
            mersenne_backend.dominio.punteggio.calcola_bonus_per_soluzione_completa(
                configurazione,
                eventi_per_problema,
                squadra.id,
            )
        )
        for squadra in squadre
    }
    bonus_manuali = {squadra.id: 0 for squadra in squadre}
    bonus_eventi = await (
        mersenne_backend.persistenza.bonus_manuale.BonusManuale.filter(
            gara_id=gara_id
        )
    )
    for bonus in bonus_eventi:
        revisione = (
            await mersenne_backend.persistenza.revisione_bonus_manuale.RevisioneBonusManuale.filter(  # noqa: E501
                bonus_id=bonus.id
            )
            .order_by("-sequenza")
            .first()
        )
        if (
            revisione is not None
            and revisione.tipo
            == mersenne_backend.persistenza.revisione_bonus_manuale.TipoRevisioneBonusManuale.ELIMINAZIONE  # noqa: E501
        ):
            continue
        punti = bonus.punti if revisione is None else revisione.punti
        bonus_manuali[typing.cast("int", bonus.__dict__["squadra_id"])] += punti
    contributi_squadre = (
        mersenne_backend.dominio.punteggio.calcola_contributi_squadre_gara(
            punti_iniziali,
            contributi,
            superbonus,
            bonus_manuali,
        )
    )
    problema_jolly_per_squadra: dict[int, int] = {}
    evento_jolly_per_squadra: dict[
        int, mersenne_backend.dominio.punteggio.EventoJollyProblema
    ] = {}
    if await mersenne_backend.persistenza.jolly.FineInserimentoJolly.exists(
        gara_id=gara_id
    ):
        for scelta in await (mersenne_backend.persistenza.jolly.proietta_jolly)(
            gara_id
        ):
            problema_jolly_per_squadra[scelta.squadra_id] = scelta.problema_id
            evento_jolly_per_squadra[scelta.squadra_id] = (
                mersenne_backend.dominio.punteggio.EventoJollyProblema(
                    squadra_id=scelta.squadra_id,
                    tempo_gara=scelta.tempo_gara,
                    sequenza=scelta.sequenza,
                )
            )
    valori_iniziali_problemi: dict[int, int] = {}
    for problema in problemi:
        problema_proiettato = await (
            mersenne_backend.persistenza.problema.proietta_problema(
                problema, None
            )
        )
        valori_iniziali_problemi[problema.id] = (
            problema_proiettato.valore_iniziale
        )
    punteggi_risposte_corrette: dict[int, list[int]] = {
        squadra.id: [] for squadra in squadre
    }
    for problema in problemi:
        eventi_jolly_problema = {
            squadra_id: evento
            for squadra_id, evento in evento_jolly_per_squadra.items()
            if problema_jolly_per_squadra.get(squadra_id) == problema.id
        }
        punteggi_problema = mersenne_backend.dominio.punteggio.calcola_punteggi_risposte_corrette(  # noqa: E501
            configurazione,
            eventi_per_problema[problema.id],
            valori_iniziali_problemi[problema.id],
            eventi_jolly_problema,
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
    configurazione = (
        await mersenne_backend.persistenza.revisione_gara.parametri_effettivi(
            gara
        )
    )
    criterio_assegnazione_premi = configurazione.criterio_assegnazione_premi
    if criterio_assegnazione_premi is None:
        return {}
    problemi = await mersenne_backend.persistenza.problema.Problema.filter(
        gara_id=gara_id
    )
    candidati: dict[int, tuple[int, int, dt.timedelta, int]] = {}
    for problema in problemi:
        contributi = await contributi_squadre_problema(gara_id, problema.id)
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
