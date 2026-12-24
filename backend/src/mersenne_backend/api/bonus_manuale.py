# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Endpoint e modelli API dei bonus manuali."""

import datetime as dt
import typing

import fastapi
import pydantic
import tortoise.transactions

import mersenne_backend.api.gara
import mersenne_backend.api.punto_gara
import mersenne_backend.api.utente
import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.gara
import mersenne_backend.dominio.jolly
import mersenne_backend.dominio.punteggio
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.tempo
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punteggio
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente

router = fastapi.APIRouter()

# Modelli e API bonus manuali.


class BonusManualeCreazione(pydantic.BaseModel):
    """Dati necessari per assegnare un bonus manuale."""

    punti: int


class BonusManualeRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica di un bonus manuale."""

    id: int
    gara_id: int
    squadra_id: int
    inseritore_id: int | None
    punti: int
    tempo_gara: dt.timedelta
    sequenza: int
    avvenuto_il: pydantic.AwareDatetime

    model_config = pydantic.ConfigDict(from_attributes=True)


class BonusManualiRisposta(pydantic.BaseModel):
    """Bonus manuali e punto autorevole della proiezione."""

    punto_corrente: mersenne_backend.api.punto_gara.PuntoCorrenteRisposta
    dati: list[BonusManualeRisposta]


class BonusManualiIncrementaleRisposta(BonusManualiRisposta):
    """Bonus manuali completi e modifiche nella proiezione."""

    elementi_modificati: dict[
        str, list[mersenne_backend.api.punto_gara.ElementoModificatoRisposta]
    ]


class RevisioneBonusManualeCreazione(pydantic.BaseModel):
    """Dati necessari per modificare un bonus manuale."""

    squadra_id: int | None = pydantic.Field(default=None, ge=1)
    punti: int | None = None
    tempo_gara_millisecondi: int | None = pydantic.Field(default=None, ge=0)


class RevisioneBonusManualeRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica di una revisione di bonus manuale."""

    id: int
    gara_id: int
    bonus_id: int
    inseritore_id: int | None
    tipo: mersenne_backend.persistenza.bonus_manuale.TipoRevisioneBonusManuale
    squadra_id: int | None
    punti: int | None
    tempo_gara: dt.timedelta | None
    sequenza: int
    avvenuto_il: pydantic.AwareDatetime


@router.post(
    "/api/gare/{gara_id}/squadre/{squadra_id}/bonus-manuali",
    response_model=BonusManualeRisposta,
    status_code=201,
)
async def crea_bonus_manuale(
    gara_id: int,
    squadra_id: int,
    dati: BonusManualeCreazione,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> BonusManualeRisposta:
    """Assegna un bonus manuale alla squadra come amministratore."""
    async with tortoise.transactions.in_transaction() as connessione:
        gara = await (
            mersenne_backend.persistenza.gara.Gara.select_for_update()
            .using_db(connessione)
            .get_or_none(id=gara_id)
        )
        if gara is None:
            raise fastapi.HTTPException(
                status_code=404, detail="Gara non trovata"
            )
        amministratore = await (
            mersenne_backend.api.utente.verifica_amministratore_in_transazione
        )(sessione, connessione)
        if not await (
            mersenne_backend.persistenza.squadra.Squadra.filter(
                id=squadra_id, gara_id=gara_id
            )
            .using_db(connessione)
            .exists()
        ):
            raise fastapi.HTTPException(
                status_code=404, detail="Squadra non trovata"
            )
        punto_proiezione = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara_id,
                mersenne_backend.dominio.punto_gara.PuntoGara(),
                connessione=connessione,
            )
        )
        squadre_effettive = (
            await mersenne_backend.persistenza.squadra.proietta_squadre(
                gara_id, punto_proiezione, connessione=connessione
            )
        )
        if not any(elemento.id == squadra_id for elemento in squadre_effettive):
            raise fastapi.HTTPException(
                status_code=404, detail="Squadra non trovata"
            )
        if not await mersenne_backend.persistenza.tempo.gara_iniziata(
            gara_id, connessione=connessione
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara non è ancora iniziata"
            )
        bonus = await (
            mersenne_backend.persistenza.bonus_manuale.BonusManuale.registra(
                using_db=connessione,
                gara_id=gara_id,
                squadra_id=squadra_id,
                inseritore_id=amministratore.id,
                punti=dati.punti,
            )
        )
    return BonusManualeRisposta(
        id=bonus.id,
        gara_id=gara_id,
        squadra_id=squadra_id,
        inseritore_id=amministratore.id,
        punti=bonus.punti,
        tempo_gara=dt.timedelta(milliseconds=bonus.tempo_gara_millisecondi),
        sequenza=bonus.sequenza,
        avvenuto_il=bonus.avvenuto_il,
    )


async def _elenca_bonus_manuali(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> list[BonusManualeRisposta]:
    """Elenca i bonus manuali nell'ordine della cronologia."""
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    bonus = (
        await mersenne_backend.persistenza.bonus_manuale.BonusManuale.filter(
            gara_id=gara_id
        )
    )
    bonus_per_id = {bonus_manuale.id: bonus_manuale for bonus_manuale in bonus}
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id, utente, punto_proiezione
    )
    bonus_effettivi = (
        await mersenne_backend.persistenza.bonus_manuale.proietta_bonus_manuali(
            gara_id, punto_proiezione=punto_proiezione
        )
    )
    squadre_proiettate = (
        await mersenne_backend.persistenza.squadra.proietta_squadre(
            gara_id, punto_proiezione=punto_proiezione
        )
    )
    squadre_attive = {squadra.id for squadra in squadre_proiettate}
    bonus_effettivi = [
        bonus for bonus in bonus_effettivi if bonus.squadra_id in squadre_attive
    ]
    mostra_dati_riservati = utente is not None
    risultato = []
    for bonus_effettivo in bonus_effettivi:
        bonus_manuale = bonus_per_id[bonus_effettivo.id]
        risultato.append(
            BonusManualeRisposta(
                id=bonus_manuale.id,
                gara_id=gara_id,
                squadra_id=bonus_effettivo.squadra_id,
                inseritore_id=(
                    typing.cast("int", bonus_manuale.__dict__["inseritore_id"])
                    if mostra_dati_riservati
                    else None
                ),
                punti=bonus_effettivo.punti,
                tempo_gara=bonus_effettivo.tempo_gara,
                sequenza=bonus_manuale.sequenza,
                avvenuto_il=bonus_manuale.avvenuto_il,
            )
        )
    return risultato


@router.get(
    "/api/gare/{gara_id}/bonus-manuali", response_model=BonusManualiRisposta
)
async def elenca_bonus_manuali(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> BonusManualiRisposta:
    """Elenca i bonus manuali correnti nell'ordine della cronologia."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    return BonusManualiRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza, tempo=punto_proiezione.tempo
        ),
        dati=await _elenca_bonus_manuali(gara_id, utente, punto_proiezione),
    )


@router.post(
    "/api/gare/{gara_id}/bonus-manuali/incrementale",
    response_model=BonusManualiIncrementaleRisposta,
)
async def elenca_bonus_manuali_incrementale(
    gara_id: int,
    richiesta: mersenne_backend.api.punto_gara.RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> BonusManualiIncrementaleRisposta:
    """Elenca i bonus manuali a un punto richiesto."""
    punto_finale = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara_id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=richiesta.punto_finale.sequenza,
            tempo=richiesta.punto_finale.tempo,
        ),
    )
    dati = await _elenca_bonus_manuali(gara_id, utente, punto_finale)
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
        dati_iniziali = await _elenca_bonus_manuali(
            gara_id, utente, punto_iniziale
        )
        elementi_modificati["dati"] = (
            mersenne_backend.api.punto_gara.costruisci_elementi_modificati(
                dati,
                dati_iniziali,
                lambda elemento: {"bonus_manuale_id": elemento.id},
            )
        )
    return BonusManualiIncrementaleRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza, tempo=punto_finale.tempo
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


@router.post(
    "/api/gare/{gara_id}/bonus-manuali/{bonus_id}/revisioni",
    response_model=RevisioneBonusManualeRisposta,
    status_code=201,
)
async def revisiona_bonus_manuale(
    gara_id: int,
    bonus_id: int,
    dati: RevisioneBonusManualeCreazione,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> RevisioneBonusManualeRisposta:
    """Modifica un bonus manuale con una nuova revisione amministrativa."""
    async with tortoise.transactions.in_transaction() as connessione:
        gara = await (
            mersenne_backend.persistenza.gara.Gara.select_for_update()
            .using_db(connessione)
            .get_or_none(id=gara_id)
        )
        if gara is None:
            raise fastapi.HTTPException(
                status_code=404, detail="Gara non trovata"
            )
        amministratore = await (
            mersenne_backend.api.utente.verifica_amministratore_in_transazione
        )(sessione, connessione)
        bonus = await (
            mersenne_backend.persistenza.bonus_manuale.BonusManuale.filter(
                id=bonus_id, gara_id=gara_id
            )
            .using_db(connessione)
            .select_for_update()
            .get_or_none()
        )
        if bonus is None:
            raise fastapi.HTTPException(
                status_code=404, detail="Bonus manuale non trovato"
            )
        punto_proiezione = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara_id,
                mersenne_backend.dominio.punto_gara.PuntoGara(),
                connessione=connessione,
            )
        )
        squadre_effettive = (
            await mersenne_backend.persistenza.squadra.proietta_squadre(
                gara_id, punto_proiezione, connessione=connessione
            )
        )
        precedente = await (
            mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.filter(
                gara_id=gara_id, bonus_id=bonus_id
            )
            .using_db(connessione)
            .order_by("-sequenza")
            .first()
        )
        if precedente is not None and precedente.tipo == (
            mersenne_backend.persistenza.bonus_manuale.TipoRevisioneBonusManuale.ELIMINAZIONE
        ):
            raise fastapi.HTTPException(
                status_code=404, detail="Bonus manuale già eliminato"
            )
        bonus_effettivi = await (
            mersenne_backend.persistenza.bonus_manuale.proietta_bonus_manuali(
                gara_id, punto_proiezione, connessione=connessione
            )
        )
        bonus_effettivo = next(
            (
                elemento
                for elemento in bonus_effettivi
                if elemento.id == bonus_id
            ),
            None,
        )
        if bonus_effettivo is None:
            raise fastapi.HTTPException(
                status_code=404, detail="Bonus manuale non trovato"
            )
        squadra_effettiva_id = (
            bonus_effettivo.squadra_id
            if dati.squadra_id is None
            else dati.squadra_id
        )
        if not any(
            elemento.id == squadra_effettiva_id
            for elemento in squadre_effettive
        ):
            raise fastapi.HTTPException(
                status_code=404, detail="Squadra non trovata"
            )
        if dati.tempo_gara_millisecondi is not None:
            tempo_gara_millisecondi = dati.tempo_gara_millisecondi
        else:
            tempo_gara_millisecondi = next(
                elemento.tempo_gara // dt.timedelta(milliseconds=1)
                for elemento in bonus_effettivi
                if elemento.id == bonus.id
            )
        tempo_gara_attuale = (
            mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
                await mersenne_backend.persistenza.tempo.cronologia_dominio(
                    gara_id, connessione=connessione
                ),
                dt.datetime.now(dt.UTC),
            )
        )
        if tempo_gara_attuale is None or tempo_gara_millisecondi > (
            tempo_gara_attuale // dt.timedelta(milliseconds=1)
        ):
            raise fastapi.HTTPException(
                status_code=422,
                detail=(
                    "Il tempo di gara della revisione non può essere futuro"
                ),
            )
        revisione = await (
            mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.registra
        )(
            using_db=connessione,
            gara_id=gara_id,
            bonus_id=bonus_id,
            inseritore_id=amministratore.id,
            tipo=mersenne_backend.persistenza.bonus_manuale.TipoRevisioneBonusManuale.MODIFICA,
            squadra_id=dati.squadra_id,
            punti=dati.punti,
            tempo_gara_millisecondi=tempo_gara_millisecondi,
            revisione_precedente=precedente,
        )
    return RevisioneBonusManualeRisposta(
        id=revisione.id,
        gara_id=gara_id,
        bonus_id=bonus_id,
        inseritore_id=amministratore.id,
        tipo=revisione.tipo,
        squadra_id=typing.cast("int | None", revisione.__dict__["squadra_id"]),
        punti=revisione.punti,
        tempo_gara=dt.timedelta(milliseconds=revisione.tempo_gara_millisecondi),
        sequenza=revisione.sequenza,
        avvenuto_il=revisione.avvenuto_il,
    )


@router.get(
    "/api/gare/{gara_id}/bonus-manuali/{bonus_id}/revisioni",
    response_model=list[RevisioneBonusManualeRisposta],
)
async def elenca_revisioni_bonus_manuale(
    gara_id: int,
    bonus_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> list[RevisioneBonusManualeRisposta]:
    """Elenca tutte le revisioni storiche di un bonus manuale."""
    if not await mersenne_backend.persistenza.bonus_manuale.BonusManuale.exists(
        id=bonus_id, gara_id=gara_id
    ):
        raise fastapi.HTTPException(
            status_code=404, detail="Bonus manuale non trovato"
        )
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id,
        utente,
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara_id, None
        ),
    )
    revisioni = await (
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.filter(
            gara_id=gara_id, bonus_id=bonus_id
        ).order_by("sequenza")
    )
    mostra_dati_riservati = utente is not None
    return [
        RevisioneBonusManualeRisposta(
            id=revisione.id,
            gara_id=gara_id,
            bonus_id=bonus_id,
            inseritore_id=(
                typing.cast("int", revisione.__dict__["inseritore_id"])
                if mostra_dati_riservati
                else None
            ),
            tipo=revisione.tipo,
            squadra_id=typing.cast(
                "int | None", revisione.__dict__["squadra_id"]
            ),
            punti=revisione.punti,
            tempo_gara=(
                None
                if revisione.tempo_gara_millisecondi is None
                else dt.timedelta(
                    milliseconds=revisione.tempo_gara_millisecondi
                )
            ),
            sequenza=revisione.sequenza,
            avvenuto_il=revisione.avvenuto_il,
        )
        for revisione in revisioni
    ]


@router.delete("/api/gare/{gara_id}/bonus-manuali/{bonus_id}", status_code=204)
async def elimina_bonus_manuale(
    gara_id: int,
    bonus_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> None:
    """Registra l'eliminazione amministrativa di un bonus manuale."""
    async with tortoise.transactions.in_transaction() as connessione:
        gara = await (
            mersenne_backend.persistenza.gara.Gara.select_for_update()
            .using_db(connessione)
            .get_or_none(id=gara_id)
        )
        if gara is None:
            raise fastapi.HTTPException(
                status_code=404, detail="Gara non trovata"
            )
        amministratore = await (
            mersenne_backend.api.utente.verifica_amministratore_in_transazione
        )(sessione, connessione)
        bonus = await (
            mersenne_backend.persistenza.bonus_manuale.BonusManuale.filter(
                id=bonus_id, gara_id=gara_id
            )
            .using_db(connessione)
            .select_for_update()
            .get_or_none()
        )
        if bonus is None:
            raise fastapi.HTTPException(
                status_code=404, detail="Bonus manuale non trovato"
            )
        precedente = await (
            mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.filter(
                gara_id=gara_id, bonus_id=bonus_id
            )
            .using_db(connessione)
            .order_by("-sequenza")
            .first()
        )
        if precedente is not None and precedente.tipo == (
            mersenne_backend.persistenza.bonus_manuale.TipoRevisioneBonusManuale.ELIMINAZIONE
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="Il bonus manuale è già eliminato"
            )
        await (
            mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.registra
        )(
            using_db=connessione,
            gara_id=gara_id,
            bonus_id=bonus.id,
            inseritore_id=amministratore.id,
            tipo=mersenne_backend.persistenza.bonus_manuale.TipoRevisioneBonusManuale.ELIMINAZIONE,
            punti=None,
            tempo_gara_millisecondi=None,
            revisione_precedente=precedente,
        )
