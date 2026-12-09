# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Endpoint e modelli API del punteggio."""

import typing

import fastapi
import pydantic

import mersenne_backend.api.gara
import mersenne_backend.api.jolly
import mersenne_backend.api.punto_gara
import mersenne_backend.api.utente
import mersenne_backend.dominio.punteggio
import mersenne_backend.dominio.punto_gara
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punteggio
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente

router = fastapi.APIRouter()


class ContatoriSquadraRisposta(pydantic.BaseModel):
    """Contatori di una squadra per un problema."""

    risposte_corrette: int
    risposte_errate: int
    punti_problema: int
    penalita_punti_per_risposte_errate: int
    sequenza_prima_risposta_corretta: int | None
    bonus_punti_per_ordine_risposte_corrette: int
    ha_jolly: bool | None
    jolly_utilizzato: bool
    punteggio_per_premio: int | None


class ContatoriProblemaRisposta(pydantic.BaseModel):
    """Contatori aggregati e distinti per squadra."""

    problema_id: int
    valore_iniziale: int
    risposte_corrette: int
    risposte_errate: int
    incremento_punti_per_risposte_errate: int
    crescita_punti_per_tempo: int
    per_squadra: dict[int, ContatoriSquadraRisposta]


class StatoProblemaSquadraRisposta(pydantic.BaseModel):
    """Stato pubblico di un problema per una squadra."""

    problema_id: int
    squadra_id: int
    risolto: bool
    risposte_errate: int
    ha_jolly: bool | None
    jolly_utilizzato: bool


class PunteggioProblemaRisposta(pydantic.BaseModel):
    """Punteggio aggregato corrente di un problema."""

    problema_id: int
    num: int
    nome: str
    valore_problema: int
    bonus_punti_per_ordine_risposte_corrette: int
    bloccato: bool


class ClassificaSquadraRisposta(pydantic.BaseModel):
    """Voce pubblica della classifica di una gara."""

    posizione: int
    squadra_id: int
    punti_iniziali: int
    punti_problemi: int
    penalita_punti_per_risposte_errate: int
    bonus_punti_per_ordine_risposte_corrette: int
    bonus_punti_per_soluzione_completa: int
    bonus_manuali: int
    punteggio_totale: int
    premio_assegnato: bool
    premio_problema_id: int | None
    punteggio_premio: int | None


class ClassificaSquadreRisposta(pydantic.BaseModel):
    """Classifica e punto autorevole della proiezione."""

    punto_corrente: mersenne_backend.api.punto_gara.PuntoCorrenteRisposta
    dati: list[ClassificaSquadraRisposta]


class ClassificaSquadreIncrementaleRisposta(ClassificaSquadreRisposta):
    """Classifica completa e squadre modificate nella proiezione."""

    elementi_modificati: dict[
        str, list[mersenne_backend.api.punto_gara.ElementoModificatoRisposta]
    ]


class ClassificaUnicaRisposta(pydantic.BaseModel):
    """Dati coerenti per le modalità unica e a scorrimento."""

    punto_corrente: mersenne_backend.api.punto_gara.PuntoCorrenteRisposta
    classifica_squadre: list[ClassificaSquadraRisposta]
    stato_problemi: list[StatoProblemaSquadraRisposta]
    contatori_problemi: list[ContatoriProblemaRisposta]
    punteggi_problemi: list[PunteggioProblemaRisposta]


class ClassificaUnicaIncrementaleRisposta(ClassificaUnicaRisposta):
    """Dati completi e modifiche delle viste aggregate."""

    elementi_modificati: dict[
        str, list[mersenne_backend.api.punto_gara.ElementoModificatoRisposta]
    ]


class ContatoriProblemiRisposta(pydantic.BaseModel):
    """Contatori dei problemi e punto autorevole della proiezione."""

    punto_corrente: mersenne_backend.api.punto_gara.PuntoCorrenteRisposta
    dati: list[ContatoriProblemaRisposta]


class ContatoriProblemiIncrementaleRisposta(ContatoriProblemiRisposta):
    """Contatori completi e modifiche nella proiezione."""

    elementi_modificati: dict[
        str, list[mersenne_backend.api.punto_gara.ElementoModificatoRisposta]
    ]


class StatoProblemiRisposta(pydantic.BaseModel):
    """Stato dei problemi e punto autorevole della proiezione."""

    punto_corrente: mersenne_backend.api.punto_gara.PuntoCorrenteRisposta
    dati: list[StatoProblemaSquadraRisposta]


class StatoProblemiIncrementaleRisposta(StatoProblemiRisposta):
    """Stato completo e modifiche dei problemi nella proiezione."""

    elementi_modificati: dict[
        str, list[mersenne_backend.api.punto_gara.ElementoModificatoRisposta]
    ]


class PunteggiProblemiRisposta(pydantic.BaseModel):
    """Punteggi dei problemi e punto autorevole della proiezione."""

    punto_corrente: mersenne_backend.api.punto_gara.PuntoCorrenteRisposta
    dati: list[PunteggioProblemaRisposta]


class PunteggiProblemiIncrementaleRisposta(PunteggiProblemiRisposta):
    """Punteggi completi e modifiche nella proiezione."""

    elementi_modificati: dict[
        str, list[mersenne_backend.api.punto_gara.ElementoModificatoRisposta]
    ]


async def _prepara_dati_contatori_problemi(
    gara_id: int,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> dict[int, mersenne_backend.dominio.punteggio.DatiContatoriProblema]:
    """Proietta e calcola una sola volta i dati dei contatori."""
    gara = await mersenne_backend.persistenza.gara.Gara.get_or_none(id=gara_id)
    if gara is None:
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    problemi = sorted(
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara_id, punto_proiezione
        ),
        key=lambda problema: problema.num,
    )
    return await (
        mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi
    )(gara_id, problemi, punto_proiezione)


def _elenca_contatori_problemi(
    dati_contatori: dict[
        int, mersenne_backend.dominio.punteggio.DatiContatoriProblema
    ],
    squadre_jolly_visibili: set[int] | None,
) -> list[ContatoriProblemaRisposta]:
    """Restituisce i contatori effettivi di tutti i problemi della gara."""
    return [
        ContatoriProblemaRisposta(
            problema_id=dati.problema.id,
            valore_iniziale=dati.contributi_valore.valore_iniziale,
            risposte_corrette=dati.contatori.risposte_corrette,
            risposte_errate=dati.contatori.risposte_errate,
            incremento_punti_per_risposte_errate=(
                dati.contributi_valore.incremento_punti_per_risposte_errate
            ),
            crescita_punti_per_tempo=dati.contributi_valore.crescita_punti_per_tempo,
            per_squadra={
                squadra_id: ContatoriSquadraRisposta.model_validate(
                    {
                        **contributi_squadra.contatori.__dict__,
                        "punti_problema": contributi_squadra.punti_problema,
                        "penalita_punti_per_risposte_errate": (
                            contributi_squadra.penalita_punti_per_risposte_errate
                        ),
                        "bonus_punti_per_ordine_risposte_corrette": (
                            contributi_squadra.bonus_punti_per_ordine_risposte_corrette
                        ),
                        "ha_jolly": (
                            None
                            if squadre_jolly_visibili is not None
                            and squadra_id not in squadre_jolly_visibili
                            else squadra_id in dati.squadre_con_jolly
                        ),
                        "jolly_utilizzato": (
                            False
                            if squadre_jolly_visibili is not None
                            and squadra_id not in squadre_jolly_visibili
                            else contributi_squadra.jolly_utilizzato
                        ),
                        "punteggio_per_premio": dati.punteggi_per_premio[
                            squadra_id
                        ],
                    }
                )
                for squadra_id, contributi_squadra in (
                    dati.contributi_squadre.items()
                )
            },
        )
        for dati in dati_contatori.values()
    ]


@router.get(
    "/api/gare/{gara_id}/contatori-problemi",
    response_model=ContatoriProblemiRisposta,
)
async def elenca_contatori_problemi(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> ContatoriProblemiRisposta:
    """Restituisce i contatori correnti di tutti i problemi della gara."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id, utente, punto_proiezione
    )
    dati_contatori = await _prepara_dati_contatori_problemi(
        gara_id, punto_proiezione
    )
    squadre_jolly_visibili = (
        await mersenne_backend.api.jolly._squadre_jolly_visibili(
            gara_id, utente, punto_proiezione
        )
    )
    dati = _elenca_contatori_problemi(dati_contatori, squadre_jolly_visibili)
    return ContatoriProblemiRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza, tempo=punto_proiezione.tempo
        ),
        dati=dati,
    )


@router.post(
    "/api/gare/{gara_id}/contatori-problemi/incrementale",
    response_model=ContatoriProblemiIncrementaleRisposta,
)
async def elenca_contatori_problemi_incrementale(
    gara_id: int,
    richiesta: mersenne_backend.api.punto_gara.RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> ContatoriProblemiIncrementaleRisposta:
    """Restituisce i contatori dei problemi a un punto richiesto."""
    punto_finale = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara_id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=richiesta.punto_finale.sequenza,
            tempo=richiesta.punto_finale.tempo,
        ),
    )
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id, utente, punto_finale
    )
    squadre_jolly_visibili_finali = (
        await mersenne_backend.api.jolly._squadre_jolly_visibili(
            gara_id, utente, punto_finale
        )
    )
    dati_contatori_finali = await _prepara_dati_contatori_problemi(
        gara_id, punto_finale
    )
    dati = _elenca_contatori_problemi(
        dati_contatori_finali, squadre_jolly_visibili_finali
    )
    elementi_modificati: dict[
        str, list[mersenne_backend.api.punto_gara.ElementoModificatoRisposta]
    ] = {}
    if richiesta.punto_iniziale is not None:
        punto_iniziale = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara_id,
                mersenne_backend.dominio.punto_gara.PuntoGara(
                    sequenza=richiesta.punto_iniziale.sequenza,
                    tempo=richiesta.punto_iniziale.tempo,
                ),
            )
        )
        await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
            gara_id, utente, punto_iniziale
        )
        squadre_jolly_visibili_iniziali = (
            await mersenne_backend.api.jolly._squadre_jolly_visibili(
                gara_id, utente, punto_iniziale
            )
        )
        dati_iniziali = _elenca_contatori_problemi(
            await _prepara_dati_contatori_problemi(gara_id, punto_iniziale),
            squadre_jolly_visibili_iniziali,
        )
        elementi_modificati["dati"] = (
            mersenne_backend.api.punto_gara.costruisci_elementi_modificati(
                dati,
                dati_iniziali,
                lambda elemento: {"problema_id": elemento.problema_id},
            )
        )
    return ContatoriProblemiIncrementaleRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza, tempo=punto_finale.tempo
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


def _elenca_stato_problemi(
    dati_contatori: dict[
        int, mersenne_backend.dominio.punteggio.DatiContatoriProblema
    ],
    squadre_jolly_visibili: set[int] | None,
) -> list[StatoProblemaSquadraRisposta]:
    """Restituisce lo stato di ogni problema per ogni squadra."""
    risultato: list[StatoProblemaSquadraRisposta] = []
    problemi = sorted(
        (dati.problema for dati in dati_contatori.values()),
        key=lambda problema: problema.num,
    )
    squadre = (
        [] if not problemi else list(dati_contatori[problemi[0].id].squadre)
    )
    for problema in problemi:
        dati = dati_contatori[problema.id]
        for squadra in squadre:
            contributi_squadra = dati.contributi_squadre.get(squadra.id)
            risposte_corrette = (
                0
                if contributi_squadra is None
                else contributi_squadra.contatori.risposte_corrette
            )
            risposte_errate = (
                0
                if contributi_squadra is None
                else contributi_squadra.contatori.risposte_errate
            )
            risultato.append(
                StatoProblemaSquadraRisposta(
                    problema_id=problema.id,
                    squadra_id=squadra.id,
                    risolto=risposte_corrette > 0,
                    risposte_errate=risposte_errate,
                    ha_jolly=(
                        None
                        if squadre_jolly_visibili is not None
                        and squadra.id not in squadre_jolly_visibili
                        else squadra.id in dati.squadre_con_jolly
                    ),
                    jolly_utilizzato=(
                        False
                        if squadre_jolly_visibili is not None
                        and squadra.id not in squadre_jolly_visibili
                        else (
                            contributi_squadra is not None
                            and contributi_squadra.jolly_utilizzato
                        )
                    ),
                )
            )
    return risultato


@router.get(
    "/api/gare/{gara_id}/stato-problemi", response_model=StatoProblemiRisposta
)
async def elenca_stato_problemi(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> StatoProblemiRisposta:
    """Restituisce lo stato corrente di ogni problema per ogni squadra."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id, utente, punto_proiezione
    )
    dati_contatori = await _prepara_dati_contatori_problemi(
        gara_id, punto_proiezione
    )
    dati = _elenca_stato_problemi(
        dati_contatori,
        await mersenne_backend.api.jolly._squadre_jolly_visibili(
            gara_id, utente, punto_proiezione
        ),
    )
    return StatoProblemiRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza, tempo=punto_proiezione.tempo
        ),
        dati=dati,
    )


@router.post(
    "/api/gare/{gara_id}/stato-problemi/incrementale",
    response_model=StatoProblemiIncrementaleRisposta,
)
async def elenca_stato_problemi_incrementale(
    gara_id: int,
    richiesta: mersenne_backend.api.punto_gara.RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> StatoProblemiIncrementaleRisposta:
    """Restituisce lo stato dei problemi a un punto richiesto."""
    punto_finale = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara_id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=richiesta.punto_finale.sequenza,
            tempo=richiesta.punto_finale.tempo,
        ),
    )
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id, utente, punto_finale
    )
    squadre_jolly_visibili_finali = (
        await mersenne_backend.api.jolly._squadre_jolly_visibili(
            gara_id, utente, punto_finale
        )
    )
    dati_contatori_finali = await _prepara_dati_contatori_problemi(
        gara_id, punto_finale
    )
    dati = _elenca_stato_problemi(
        dati_contatori_finali, squadre_jolly_visibili_finali
    )
    elementi_modificati: dict[
        str, list[mersenne_backend.api.punto_gara.ElementoModificatoRisposta]
    ] = {}
    if richiesta.punto_iniziale is not None:
        punto_iniziale = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara_id,
                mersenne_backend.dominio.punto_gara.PuntoGara(
                    sequenza=richiesta.punto_iniziale.sequenza,
                    tempo=richiesta.punto_iniziale.tempo,
                ),
            )
        )
        await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
            gara_id, utente, punto_iniziale
        )
        squadre_jolly_visibili_iniziali = (
            await mersenne_backend.api.jolly._squadre_jolly_visibili(
                gara_id, utente, punto_iniziale
            )
        )
        dati_iniziali = _elenca_stato_problemi(
            await _prepara_dati_contatori_problemi(gara_id, punto_iniziale),
            squadre_jolly_visibili_iniziali,
        )
        elementi_modificati["dati"] = (
            mersenne_backend.api.punto_gara.costruisci_elementi_modificati(
                dati,
                dati_iniziali,
                lambda elemento: {
                    "squadra_id": elemento.squadra_id,
                    "problema_id": elemento.problema_id,
                },
            )
        )
    return StatoProblemiIncrementaleRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza, tempo=punto_finale.tempo
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


def _elenca_punteggi_problemi(
    dati_contatori: dict[
        int, mersenne_backend.dominio.punteggio.DatiContatoriProblema
    ],
) -> list[PunteggioProblemaRisposta]:
    """Restituisce i punteggi aggregati di tutti i problemi della gara."""
    risultato: list[PunteggioProblemaRisposta] = []
    for dati in sorted(
        dati_contatori.values(), key=lambda dati: dati.problema.num
    ):
        problema = dati.problema
        risultato.append(
            PunteggioProblemaRisposta(
                problema_id=problema.id,
                num=problema.num,
                nome=problema.nome,
                valore_problema=dati.valore_problema,
                bonus_punti_per_ordine_risposte_corrette=(
                    dati.bonus_punti_per_ordine_risposte_corrette
                ),
                bloccato=dati.bloccato,
            )
        )
    return risultato


@router.get(
    "/api/gare/{gara_id}/punteggi-problemi",
    response_model=PunteggiProblemiRisposta,
)
async def elenca_punteggi_problemi(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> PunteggiProblemiRisposta:
    """Restituisce i punteggi correnti di tutti i problemi della gara."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id, utente, punto_proiezione
    )
    dati_contatori = await _prepara_dati_contatori_problemi(
        gara_id, punto_proiezione
    )
    dati = _elenca_punteggi_problemi(dati_contatori)
    return PunteggiProblemiRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza, tempo=punto_proiezione.tempo
        ),
        dati=dati,
    )


@router.post(
    "/api/gare/{gara_id}/punteggi-problemi/incrementale",
    response_model=PunteggiProblemiIncrementaleRisposta,
)
async def elenca_punteggi_problemi_incrementale(
    gara_id: int,
    richiesta: mersenne_backend.api.punto_gara.RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> PunteggiProblemiIncrementaleRisposta:
    """Restituisce i punteggi dei problemi a un punto richiesto."""
    punto_finale = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara_id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=richiesta.punto_finale.sequenza,
            tempo=richiesta.punto_finale.tempo,
        ),
    )
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id, utente, punto_finale
    )
    dati_contatori_finali = await _prepara_dati_contatori_problemi(
        gara_id, punto_finale
    )
    dati = _elenca_punteggi_problemi(dati_contatori_finali)
    elementi_modificati: dict[
        str, list[mersenne_backend.api.punto_gara.ElementoModificatoRisposta]
    ] = {}
    if richiesta.punto_iniziale is not None:
        punto_iniziale = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara_id,
                mersenne_backend.dominio.punto_gara.PuntoGara(
                    sequenza=richiesta.punto_iniziale.sequenza,
                    tempo=richiesta.punto_iniziale.tempo,
                ),
            )
        )
        dati_contatori_iniziali = await _prepara_dati_contatori_problemi(
            gara_id, punto_iniziale
        )
        dati_iniziali = _elenca_punteggi_problemi(dati_contatori_iniziali)
        elementi_modificati["dati"] = (
            mersenne_backend.api.punto_gara.costruisci_elementi_modificati(
                dati,
                dati_iniziali,
                lambda elemento: {"problema_id": elemento.problema_id},
            )
        )
    return PunteggiProblemiIncrementaleRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza, tempo=punto_finale.tempo
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


def _classifica_da_risultato(
    risultato: (
        mersenne_backend.persistenza.punteggio.RisultatoClassificaSquadre
    ),
) -> list[ClassificaSquadraRisposta]:
    """Converte un risultato autorevole nella risposta pubblica."""
    classifica = risultato.classifica
    premi = mersenne_backend.dominio.punteggio.calcola_premi_migliore_risposta_esclusa_prima_classificata(  # noqa: E501
        classifica,
        risultato.contributi_per_problema,
        risultato.criterio_assegnazione_premi,
    )
    return [
        ClassificaSquadraRisposta(
            posizione=posizione,
            squadra_id=squadra_id,
            punti_iniziali=contributi.punti_iniziali,
            punti_problemi=contributi.punti_problemi,
            penalita_punti_per_risposte_errate=(
                contributi.penalita_punti_per_risposte_errate
            ),
            bonus_punti_per_ordine_risposte_corrette=(
                contributi.bonus_punti_per_ordine_risposte_corrette
            ),
            bonus_punti_per_soluzione_completa=(
                contributi.bonus_punti_per_soluzione_completa
            ),
            bonus_manuali=contributi.bonus_manuali,
            punteggio_totale=max(0, contributi.punteggio_totale),
            premio_assegnato=squadra_id in premi,
            premio_problema_id=(
                None if squadra_id not in premi else premi[squadra_id][0]
            ),
            punteggio_premio=(
                None if squadra_id not in premi else premi[squadra_id][1]
            ),
        )
        for posizione, (squadra_id, contributi) in enumerate(classifica, 1)
    ]


async def _elenca_classifica_squadre_gara(
    gara_id: int,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> list[ClassificaSquadraRisposta]:
    """Restituisce la classifica pubblica calcolata dal dominio."""
    gara = await mersenne_backend.persistenza.gara.Gara.get_or_none(id=gara_id)
    if gara is None:  # pragma: no cover
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    risultato = await mersenne_backend.persistenza.punteggio.calcola_dati_classifica_squadre_gara(  # noqa: E501
        gara_id, punto_proiezione
    )
    return _classifica_da_risultato(risultato)


@router.get(
    "/api/gare/{gara_id}/classifica-squadre",
    response_model=ClassificaSquadreRisposta,
)
async def elenca_classifica_squadre_gara(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> ClassificaSquadreRisposta:
    """Restituisce la classifica corrente delle squadre."""
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id, utente, punto_proiezione
    )
    dati = await _elenca_classifica_squadre_gara(gara_id, punto_proiezione)
    return ClassificaSquadreRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza, tempo=punto_proiezione.tempo
        ),
        dati=dati,
    )


@router.post(
    "/api/gare/{gara_id}/classifica-squadre/incrementale",
    response_model=ClassificaSquadreIncrementaleRisposta,
)
async def elenca_classifica_squadre_gara_incrementale(
    gara_id: int,
    richiesta: mersenne_backend.api.punto_gara.RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> ClassificaSquadreIncrementaleRisposta:
    """Restituisce la classifica delle squadre a un punto richiesto."""
    punto_finale = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara_id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=richiesta.punto_finale.sequenza,
            tempo=richiesta.punto_finale.tempo,
        ),
    )
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id, utente, punto_finale
    )
    dati = await _elenca_classifica_squadre_gara(gara_id, punto_finale)
    elementi_modificati: dict[
        str, list[mersenne_backend.api.punto_gara.ElementoModificatoRisposta]
    ] = {}
    if richiesta.punto_iniziale is not None:
        punto_iniziale = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara_id,
                mersenne_backend.dominio.punto_gara.PuntoGara(
                    sequenza=richiesta.punto_iniziale.sequenza,
                    tempo=richiesta.punto_iniziale.tempo,
                ),
            )
        )
        await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
            gara_id, utente, punto_iniziale
        )
        dati_iniziali = await _elenca_classifica_squadre_gara(
            gara_id, punto_iniziale
        )
        elementi_modificati["dati"] = (
            mersenne_backend.api.punto_gara.costruisci_elementi_modificati(
                dati,
                dati_iniziali,
                lambda elemento: {"squadra_id": elemento.squadra_id},
            )
        )
    return ClassificaSquadreIncrementaleRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza, tempo=punto_finale.tempo
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


async def _elenca_dati_classifica_unica(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> ClassificaUnicaRisposta:
    """Restituisce i dati coerenti per unica e scorrimento."""
    dati_punteggio = await (
        mersenne_backend.persistenza.punteggio.proietta_dati_punteggio(
            gara_id, punto_proiezione
        )
    )
    dati_contatori = dati_punteggio.contatori
    squadre_jolly_visibili = (
        await mersenne_backend.api.jolly._squadre_jolly_visibili(
            gara_id, utente, punto_proiezione
        )
    )
    risultato = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_classifica_squadre_gara
    )(gara_id, punto_proiezione, dati_punteggio)
    classifica_squadre = _classifica_da_risultato(risultato)
    stato_problemi = _elenca_stato_problemi(
        dati_contatori, squadre_jolly_visibili
    )
    contatori_problemi = _elenca_contatori_problemi(
        dati_contatori, squadre_jolly_visibili
    )
    punteggi_problemi = _elenca_punteggi_problemi(dati_contatori)
    return ClassificaUnicaRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza, tempo=punto_proiezione.tempo
        ),
        classifica_squadre=classifica_squadre,
        stato_problemi=stato_problemi,
        contatori_problemi=contatori_problemi,
        punteggi_problemi=punteggi_problemi,
    )


@router.get(
    "/api/gare/{gara_id}/classifica-unica",
    response_model=ClassificaUnicaRisposta,
)
async def elenca_dati_classifica_unica(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> ClassificaUnicaRisposta:
    """Restituisce i dati correnti coerenti per unica e scorrimento."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id, utente, punto_proiezione
    )
    return await _elenca_dati_classifica_unica(
        gara_id, utente, punto_proiezione
    )


@router.post(
    "/api/gare/{gara_id}/classifica-unica/incrementale",
    response_model=ClassificaUnicaIncrementaleRisposta,
)
async def elenca_dati_classifica_unica_incrementale(
    gara_id: int,
    richiesta: mersenne_backend.api.punto_gara.RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> ClassificaUnicaIncrementaleRisposta:
    """Restituisce i dati coerenti a un punto richiesto."""
    punto_finale_persistente = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara_id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=richiesta.punto_finale.sequenza,
                tempo=richiesta.punto_finale.tempo,
            ),
        )
    )
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id, utente, punto_finale_persistente
    )
    dati = await _elenca_dati_classifica_unica(
        gara_id, utente, punto_finale_persistente
    )
    elementi_modificati: dict[
        str, list[mersenne_backend.api.punto_gara.ElementoModificatoRisposta]
    ] = {}
    if richiesta.punto_iniziale is not None:
        punto_iniziale_persistente = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara_id,
                mersenne_backend.dominio.punto_gara.PuntoGara(
                    sequenza=richiesta.punto_iniziale.sequenza,
                    tempo=richiesta.punto_iniziale.tempo,
                ),
            )
        )
        await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
            gara_id, utente, punto_iniziale_persistente
        )
        dati_iniziali = await _elenca_dati_classifica_unica(
            gara_id, utente, punto_iniziale_persistente
        )
        sezioni = (
            (
                "classifica_squadre",
                dati.classifica_squadre,
                dati_iniziali.classifica_squadre,
                lambda elemento: {"squadra_id": elemento.squadra_id},
            ),
            (
                "stato_problemi",
                dati.stato_problemi,
                dati_iniziali.stato_problemi,
                lambda elemento: {
                    "squadra_id": elemento.squadra_id,
                    "problema_id": elemento.problema_id,
                },
            ),
            (
                "contatori_problemi",
                dati.contatori_problemi,
                dati_iniziali.contatori_problemi,
                lambda elemento: {"problema_id": elemento.problema_id},
            ),
            (
                "punteggi_problemi",
                dati.punteggi_problemi,
                dati_iniziali.punteggi_problemi,
                lambda elemento: {"problema_id": elemento.problema_id},
            ),
        )
        for nome_sezione, elementi, elementi_iniziali, identifica in sezioni:
            elementi_modificati[nome_sezione] = (
                mersenne_backend.api.punto_gara.costruisci_elementi_modificati(
                    elementi, elementi_iniziali, identifica
                )
            )
    return ClassificaUnicaIncrementaleRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_finale_persistente.sequenza,
            tempo=punto_finale_persistente.tempo,
        ),
        classifica_squadre=dati.classifica_squadre,
        stato_problemi=dati.stato_problemi,
        contatori_problemi=dati.contatori_problemi,
        punteggi_problemi=dati.punteggi_problemi,
        elementi_modificati=elementi_modificati,
    )


# API health.
