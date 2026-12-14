# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Endpoint e modelli API dei jolly."""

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

# Modelli e API jolly.


class JollyCreazione(pydantic.BaseModel):
    """Dati necessari per registrare un jolly."""

    problema_id: int = pydantic.Field(ge=1)


class JollyRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica di un jolly."""

    id: int
    gara_id: int
    squadra_id: int
    problema_id: int
    inseritore_id: int | None
    tempo_gara: dt.timedelta
    sequenza: int
    creato_il: typing.Any

    model_config = pydantic.ConfigDict(from_attributes=True)


class JollyRispostaConPunto(pydantic.BaseModel):
    """Jolly e punto autorevole della proiezione."""

    punto_corrente: mersenne_backend.api.punto_gara.PuntoCorrenteRisposta
    dati: list[JollyRisposta]


class JollyIncrementaleRisposta(JollyRispostaConPunto):
    """Jolly completi e modifiche nella proiezione."""

    elementi_modificati: dict[
        str, list[mersenne_backend.api.punto_gara.ElementoModificatoRisposta]
    ]


class RevisioneJollyCreazione(pydantic.BaseModel):
    """Dati necessari per modificare un jolly."""

    squadra_id: int | None = pydantic.Field(default=None, ge=1)
    problema_id: int | None = pydantic.Field(default=None, ge=1)
    tempo_gara_millisecondi: int | None = pydantic.Field(default=None, ge=0)


class RevisioneJollyRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica di una revisione del jolly."""

    id: int
    gara_id: int
    jolly_id: int
    inseritore_id: int | None
    tipo: mersenne_backend.persistenza.jolly.TipoRevisioneJolly
    squadra_id: int | None
    problema_id: int | None
    tempo_gara: dt.timedelta | None
    sequenza: int
    creata_il: typing.Any


@router.post(
    "/api/gare/{gara_id}/squadre/{squadra_id}/jolly",
    response_model=JollyRisposta,
    status_code=201,
)
async def crea_jolly(
    gara_id: int,
    squadra_id: int,
    dati: JollyCreazione,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.inseritore_operativo),
    ],
) -> JollyRisposta:
    """Registra un jolly prima della chiusura degli inserimenti."""
    async with tortoise.transactions.in_transaction() as connessione:
        await (
            mersenne_backend.persistenza.gara.Gara.select_for_update()
            .using_db(connessione)
            .get(id=gara_id)
        )
        squadra = await (
            mersenne_backend.persistenza.squadra.Squadra.filter(
                id=squadra_id, gara_id=gara_id
            )
            .using_db(connessione)
            .get_or_none()
        )
        if squadra is None:
            raise fastapi.HTTPException(
                status_code=404, detail="Squadra non trovata"
            )
        problema = await (
            mersenne_backend.persistenza.problema.Problema.filter(
                id=dati.problema_id, gara_id=gara_id
            )
            .using_db(connessione)
            .get_or_none()
        )
        if problema is None:
            raise fastapi.HTTPException(
                status_code=404, detail="Problema non trovato"
            )
        punto_proiezione = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara_id,
                mersenne_backend.dominio.punto_gara.PuntoGara(),
                connessione=connessione,
            )
        )
        problemi_effettivi = (
            await mersenne_backend.persistenza.problema.proietta_problemi(
                gara_id, punto_proiezione, connessione=connessione
            )
        )
        squadre_effettive = (
            await mersenne_backend.persistenza.squadra.proietta_squadre(
                gara_id, punto_proiezione, connessione=connessione
            )
        )
        if not any(
            elemento.id == problema.id for elemento in problemi_effettivi
        ):
            raise fastapi.HTTPException(
                status_code=404, detail="Problema non trovato"
            )
        if not any(elemento.id == squadra.id for elemento in squadre_effettive):
            raise fastapi.HTTPException(
                status_code=404, detail="Squadra non trovata"
            )
        autorizzato = (
            await squadra.inseritori.filter(id=utente.id)
            .using_db(connessione)
            .exists()
        )
        if (
            utente.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
            and not autorizzato
        ):
            raise fastapi.HTTPException(
                status_code=403,
                detail="Inseritore non autorizzato a inserire un jolly",
            )
        if (
            await mersenne_backend.persistenza.tempo.gara_terminata(
                gara_id, connessione=connessione
            )
            and utente.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara è terminata per gli inseritori"
            )
        if (
            await mersenne_backend.persistenza.tempo.gara_sospesa(
                gara_id, connessione=connessione
            )
            and utente.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara è attualmente sospesa"
            )
        if (
            utente.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
            and await mersenne_backend.persistenza.tempo.StatoGara.filter(
                gara_id=gara_id,
                tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
            )
            .using_db(connessione)
            .exists()
        ):
            raise fastapi.HTTPException(
                status_code=409,
                detail="Gli inserimenti dei jolly sono terminati",
            )
        jolly_effettivi = (
            await mersenne_backend.persistenza.jolly.proietta_jolly(
                gara_id, punto_proiezione, connessione=connessione
            )
        )
        if any(jolly.squadra_id == squadra_id for jolly in jolly_effettivi):
            raise fastapi.HTTPException(
                status_code=409, detail="La squadra ha già un jolly"
            )
        punto_proiezione = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara_id,
                mersenne_backend.dominio.punto_gara.PuntoGara(),
                connessione=connessione,
            )
        )
        problemi_effettivi = (
            await mersenne_backend.persistenza.problema.proietta_problemi(
                gara_id,
                punto_proiezione=punto_proiezione,
                connessione=connessione,
            )
        )
        consegne_effettive = (
            await mersenne_backend.persistenza.consegna.proietta_consegne(
                gara_id,
                problemi_effettivi,
                punto_proiezione=punto_proiezione,
                connessione=connessione,
            )
        )
        if any(
            consegna.squadra_id == squadra_id
            and consegna.problema_id == dati.problema_id
            and consegna.corretta
            for consegna in consegne_effettive
        ) and (
            utente.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
        ):
            raise fastapi.HTTPException(
                status_code=409,
                detail=(
                    "Il jolly deve essere scelto prima della prima "
                    "risposta corretta"
                ),
            )
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        creato_il = dt.datetime.now(dt.UTC)
        tempo_gara = mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
            await mersenne_backend.persistenza.tempo.cronologia_dominio(
                gara_id, connessione=connessione
            ),
            creato_il,
        )
        if tempo_gara is None:
            raise fastapi.HTTPException(
                status_code=409, detail="La gara non è ancora iniziata"
            )
        jolly = await mersenne_backend.persistenza.jolly.Jolly.create(
            using_db=connessione,
            gara_id=gara_id,
            squadra_id=squadra_id,
            problema_id=dati.problema_id,
            inseritore_id=utente.id,
            tempo_gara_millisecondi=tempo_gara // dt.timedelta(milliseconds=1),
            sequenza=sequenza,
            creato_il=creato_il,
        )
    return JollyRisposta(
        id=jolly.id,
        gara_id=gara_id,
        squadra_id=squadra_id,
        problema_id=dati.problema_id,
        inseritore_id=utente.id,
        tempo_gara=dt.timedelta(milliseconds=jolly.tempo_gara_millisecondi),
        sequenza=jolly.sequenza,
        creato_il=jolly.creato_il,
    )


async def _elenca_jolly(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> list[JollyRisposta]:
    """Elenca i jolly registrati nell'ordine della cronologia."""
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    jolly = await mersenne_backend.persistenza.jolly.Jolly.filter(
        gara_id=gara_id
    )
    jolly_per_id = {
        jolly_persistito.id: jolly_persistito for jolly_persistito in jolly
    }
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id, utente, punto_proiezione
    )
    jolly_effettivi = await mersenne_backend.persistenza.jolly.proietta_jolly(
        gara_id, punto_proiezione=punto_proiezione
    )
    problemi_proiettati = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara_id, punto_proiezione=punto_proiezione
        )
    )
    problemi_attivi = {problema.id for problema in problemi_proiettati}
    squadre_proiettate = (
        await mersenne_backend.persistenza.squadra.proietta_squadre(
            gara_id, punto_proiezione=punto_proiezione
        )
    )
    squadre_attive = {squadra.id for squadra in squadre_proiettate}
    jolly_effettivi = [
        jolly
        for jolly in jolly_effettivi
        if jolly.problema_id in problemi_attivi
        and jolly.squadra_id in squadre_attive
    ]
    jolly_effettivi = await _filtra_jolly_visibili(
        gara_id, utente, punto_proiezione, jolly_effettivi
    )
    mostra_dati_riservati = utente is not None
    risultato = []
    for jolly_effettivo in jolly_effettivi:
        jolly_persistito = jolly_per_id[jolly_effettivo.id]
        risultato.append(
            JollyRisposta(
                id=jolly_persistito.id,
                gara_id=gara_id,
                squadra_id=jolly_effettivo.squadra_id,
                problema_id=jolly_effettivo.problema_id,
                inseritore_id=(
                    typing.cast(
                        "int", jolly_persistito.__dict__["inseritore_id"]
                    )
                    if mostra_dati_riservati
                    else None
                ),
                tempo_gara=jolly_effettivo.tempo_gara,
                sequenza=jolly_persistito.sequenza,
                creato_il=jolly_persistito.creato_il,
            )
        )
    return risultato


async def _filtra_jolly_visibili(
    gara_id: int,
    utente: mersenne_backend.persistenza.utente.Utente | None,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
    jolly: list[mersenne_backend.dominio.jolly.Jolly],
) -> list[mersenne_backend.dominio.jolly.Jolly]:
    """Filtra i jolly secondo ruolo, assegnazione e chiusura storica."""
    if utente is not None and utente.ruolo == (
        mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
    ):
        return jolly
    query_chiusura = mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
    )
    if punto_proiezione.sequenza is not None:
        query_chiusura = query_chiusura.filter(
            sequenza__lte=punto_proiezione.sequenza
        )
    if not await query_chiusura.exists():
        if utente is None:
            return []
        squadre_visibili = set(
            await mersenne_backend.persistenza.squadra.Squadra.filter(
                gara_id=gara_id, inseritori=utente
            ).values_list("id", flat=True)
        )
        return [
            elemento
            for elemento in jolly
            if elemento.squadra_id in squadre_visibili
        ]
    return jolly


async def _squadre_jolly_visibili(
    gara_id: int,
    utente: mersenne_backend.persistenza.utente.Utente | None,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> set[int] | None:
    """Restituisce le squadre per cui il jolly è visibile nell'API."""
    if utente is not None and utente.ruolo == (
        mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
    ):
        return None
    query_chiusura = mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
    )
    if punto_proiezione.sequenza is not None:
        query_chiusura = query_chiusura.filter(
            sequenza__lte=punto_proiezione.sequenza
        )
    if await query_chiusura.exists():
        return None
    if utente is None:
        return set()
    squadre = await mersenne_backend.persistenza.squadra.Squadra.filter(
        gara_id=gara_id, inseritori=utente
    ).values_list("id", flat=True)
    return set(typing.cast("list[int]", squadre))


@router.get("/api/gare/{gara_id}/jolly", response_model=JollyRispostaConPunto)
async def elenca_jolly(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> JollyRispostaConPunto:
    """Elenca i jolly correnti nell'ordine della cronologia."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    return JollyRispostaConPunto(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza, tempo=punto_proiezione.tempo
        ),
        dati=await _elenca_jolly(gara_id, utente, punto_proiezione),
    )


@router.post(
    "/api/gare/{gara_id}/jolly/incrementale",
    response_model=JollyIncrementaleRisposta,
)
async def elenca_jolly_incrementale(
    gara_id: int,
    richiesta: mersenne_backend.api.punto_gara.RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> JollyIncrementaleRisposta:
    """Elenca i jolly a un punto richiesto."""
    punto_finale = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara_id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=richiesta.punto_finale.sequenza,
            tempo=richiesta.punto_finale.tempo,
        ),
    )
    dati = await _elenca_jolly(gara_id, utente, punto_finale)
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
        dati_iniziali = await _elenca_jolly(gara_id, utente, punto_iniziale)
        elementi_modificati["dati"] = (
            mersenne_backend.api.punto_gara.costruisci_elementi_modificati(
                dati, dati_iniziali, lambda elemento: {"jolly_id": elemento.id}
            )
        )
    return JollyIncrementaleRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza, tempo=punto_finale.tempo
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


@router.post(
    "/api/gare/{gara_id}/jolly/{jolly_id}/revisioni",
    response_model=RevisioneJollyRisposta,
    status_code=201,
)
async def revisiona_jolly(
    gara_id: int,
    jolly_id: int,
    dati: RevisioneJollyCreazione,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.inseritore_operativo),
    ],
) -> RevisioneJollyRisposta:
    """Registra una modifica del jolly senza cancellare il dato originale."""
    if (
        dati.squadra_id is None
        and dati.problema_id is None
        and dati.tempo_gara_millisecondi is None
    ):
        raise fastapi.HTTPException(
            status_code=422,
            detail="Una modifica deve contenere almeno un campo",
        )
    async with tortoise.transactions.in_transaction() as connessione:
        await (
            mersenne_backend.persistenza.gara.Gara.select_for_update()
            .using_db(connessione)
            .get(id=gara_id)
        )
        jolly = await (
            mersenne_backend.persistenza.jolly.Jolly.filter(
                id=jolly_id, gara_id=gara_id
            )
            .using_db(connessione)
            .select_for_update()
            .get_or_none()
        )
        if jolly is None:
            raise fastapi.HTTPException(
                status_code=404, detail="Jolly non trovato"
            )
        precedente = await (
            mersenne_backend.persistenza.jolly.RevisioneJolly.filter(
                gara_id=gara_id, jolly_id=jolly_id
            )
            .using_db(connessione)
            .order_by("-sequenza")
            .first()
        )
        if precedente is not None and precedente.tipo == (
            mersenne_backend.persistenza.jolly.TipoRevisioneJolly.ELIMINAZIONE
        ):
            raise fastapi.HTTPException(
                status_code=404, detail="Jolly già eliminato"
            )
        punto_stato = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara_id,
                mersenne_backend.dominio.punto_gara.PuntoGara(),
                connessione=connessione,
            )
        )
        problemi_effettivi = (
            await mersenne_backend.persistenza.problema.proietta_problemi(
                gara_id, punto_stato, connessione=connessione
            )
        )
        squadre_effettive = (
            await mersenne_backend.persistenza.squadra.proietta_squadre(
                gara_id, punto_stato, connessione=connessione
            )
        )
        jolly_effettivi = (
            await mersenne_backend.persistenza.jolly.proietta_jolly(
                gara_id, punto_stato, connessione=connessione
            )
        )
        jolly_effettivo = next(
            (
                elemento
                for elemento in jolly_effettivi
                if elemento.id == jolly_id
            ),
            None,
        )
        if jolly_effettivo is None:
            raise fastapi.HTTPException(
                status_code=404, detail="Risorsa del jolly non trovata"
            )
        squadra_jolly_id = (
            jolly_effettivo.squadra_id
            if dati.squadra_id is None
            else dati.squadra_id
        )
        problema_jolly_id = (
            jolly_effettivo.problema_id
            if dati.problema_id is None
            else dati.problema_id
        )
        if not any(
            elemento.id == problema_jolly_id for elemento in problemi_effettivi
        ) or not any(
            elemento.id == squadra_jolly_id for elemento in squadre_effettive
        ):
            raise fastapi.HTTPException(
                status_code=404, detail="Risorsa della revisione non trovata"
            )
        amministratore = (
            utente.ruolo
            == mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
        )
        if not amministratore:
            if await mersenne_backend.persistenza.tempo.gara_terminata(
                gara_id, connessione=connessione
            ):
                raise fastapi.HTTPException(
                    status_code=409,
                    detail="La gara è terminata per gli inseritori",
                )
            if await mersenne_backend.persistenza.tempo.gara_sospesa(
                gara_id, connessione=connessione
            ):
                raise fastapi.HTTPException(
                    status_code=409, detail="La gara è attualmente sospesa"
                )
            if typing.cast("int", jolly.__dict__["inseritore_id"]) != utente.id:
                raise fastapi.HTTPException(
                    status_code=403,
                    detail=(
                        "Inseritore non autorizzato a modificare questo jolly"
                    ),
                )
            squadre_da_verificare = [jolly_effettivo.squadra_id]
            if squadra_jolly_id != jolly_effettivo.squadra_id:
                squadre_da_verificare.append(squadra_jolly_id)
            squadre_assegnate = await (
                mersenne_backend.persistenza.squadra.Squadra.filter(
                    id__in=squadre_da_verificare, inseritori=utente
                )
                .using_db(connessione)
                .values_list("id", flat=True)
            )
            if any(
                squadra_id not in squadre_assegnate
                for squadra_id in squadre_da_verificare
            ):
                raise fastapi.HTTPException(
                    status_code=403,
                    detail=(
                        "Inseritore non assegnato alla squadra precedente e "
                        "alla squadra risultante del jolly"
                    ),
                )
            if await (
                mersenne_backend.persistenza.tempo.StatoGara.filter(
                    gara_id=gara_id,
                    tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
                )
                .using_db(connessione)
                .exists()
            ):
                raise fastapi.HTTPException(
                    status_code=409,
                    detail="Gli inserimenti dei jolly sono terminati",
                )
        if any(
            elemento.id != jolly_id and elemento.squadra_id == squadra_jolly_id
            for elemento in jolly_effettivi
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="La squadra ha già un jolly"
            )
        punto_proiezione = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara_id,
                mersenne_backend.dominio.punto_gara.PuntoGara(),
                connessione=connessione,
            )
        )
        problemi_effettivi = (
            await mersenne_backend.persistenza.problema.proietta_problemi(
                gara_id,
                punto_proiezione=punto_proiezione,
                connessione=connessione,
            )
        )
        consegne_effettive = (
            await mersenne_backend.persistenza.consegna.proietta_consegne(
                gara_id,
                problemi_effettivi,
                punto_proiezione=punto_proiezione,
                connessione=connessione,
            )
        )
        if (
            any(
                consegna.squadra_id == squadra_jolly_id
                and consegna.problema_id == problema_jolly_id
                and consegna.corretta
                for consegna in consegne_effettive
            )
            and not amministratore
        ):
            raise fastapi.HTTPException(
                status_code=409,
                detail=(
                    "Il jolly deve essere scelto prima della prima "
                    "risposta corretta"
                ),
            )
        tempo_gara_millisecondi = (
            jolly_effettivo.tempo_gara // dt.timedelta(milliseconds=1)
            if dati.tempo_gara_millisecondi is None
            else dati.tempo_gara_millisecondi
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
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        revisione = await (
            mersenne_backend.persistenza.jolly.RevisioneJolly.create
        )(
            using_db=connessione,
            gara_id=gara_id,
            jolly_id=jolly_id,
            inseritore_id=utente.id,
            tipo=mersenne_backend.persistenza.jolly.TipoRevisioneJolly.MODIFICA,
            squadra_id=dati.squadra_id,
            problema_id=dati.problema_id,
            tempo_gara_millisecondi=tempo_gara_millisecondi,
            sequenza=sequenza,
            revisione_precedente=precedente,
        )
    return RevisioneJollyRisposta(
        id=revisione.id,
        gara_id=gara_id,
        jolly_id=jolly_id,
        inseritore_id=utente.id,
        tipo=revisione.tipo,
        squadra_id=typing.cast("int | None", revisione.__dict__["squadra_id"]),
        problema_id=revisione.problema_id,
        tempo_gara=(
            None
            if revisione.tempo_gara_millisecondi is None
            else dt.timedelta(milliseconds=revisione.tempo_gara_millisecondi)
        ),
        sequenza=revisione.sequenza,
        creata_il=revisione.creata_il,
    )


@router.get(
    "/api/gare/{gara_id}/jolly/{jolly_id}/revisioni",
    response_model=list[RevisioneJollyRisposta],
)
async def elenca_revisioni_jolly(
    gara_id: int,
    jolly_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> list[RevisioneJollyRisposta]:
    """Elenca le revisioni del jolly nell'ordine della cronologia."""
    if not await mersenne_backend.persistenza.jolly.Jolly.exists(
        id=jolly_id, gara_id=gara_id
    ):
        raise fastapi.HTTPException(status_code=404, detail="Jolly non trovato")
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    if utente is None or utente.ruolo != (
        mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
    ):
        jolly_visibili = await _filtra_jolly_visibili(
            gara_id,
            utente,
            punto_proiezione,
            await mersenne_backend.persistenza.jolly.proietta_jolly(
                gara_id, punto_proiezione=punto_proiezione
            ),
        )
        if not any(jolly.id == jolly_id for jolly in jolly_visibili):
            raise fastapi.HTTPException(
                status_code=404, detail="Jolly non trovato"
            )
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id, utente, punto_proiezione
    )
    revisioni = await (
        mersenne_backend.persistenza.jolly.RevisioneJolly.filter(
            gara_id=gara_id, jolly_id=jolly_id
        )
        .order_by("sequenza")
        .all()
    )
    mostra_dati_riservati = utente is not None
    return [
        RevisioneJollyRisposta(
            id=revisione.id,
            gara_id=gara_id,
            jolly_id=jolly_id,
            inseritore_id=(
                typing.cast("int", revisione.__dict__["inseritore_id"])
                if mostra_dati_riservati
                else None
            ),
            tipo=revisione.tipo,
            squadra_id=typing.cast(
                "int | None", revisione.__dict__["squadra_id"]
            ),
            problema_id=revisione.problema_id,
            tempo_gara=(
                None
                if revisione.tempo_gara_millisecondi is None
                else dt.timedelta(
                    milliseconds=revisione.tempo_gara_millisecondi
                )
            ),
            sequenza=revisione.sequenza,
            creata_il=revisione.creata_il,
        )
        for revisione in revisioni
    ]


@router.delete("/api/gare/{gara_id}/jolly/{jolly_id}", status_code=204)
async def elimina_jolly(
    gara_id: int,
    jolly_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
) -> None:
    """Registra l'eliminazione amministrativa di un jolly."""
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
        jolly = await (
            mersenne_backend.persistenza.jolly.Jolly.filter(
                id=jolly_id, gara_id=gara_id
            )
            .using_db(connessione)
            .select_for_update()
            .get_or_none()
        )
        if jolly is None:
            raise fastapi.HTTPException(
                status_code=404, detail="Jolly non trovato"
            )
        precedente = await (
            mersenne_backend.persistenza.jolly.RevisioneJolly.filter(
                gara_id=gara_id, jolly_id=jolly_id
            )
            .using_db(connessione)
            .order_by("-sequenza")
            .first()
        )
        if precedente is not None and precedente.tipo == (
            mersenne_backend.persistenza.jolly.TipoRevisioneJolly.ELIMINAZIONE
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="Il jolly è già eliminato"
            )
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        await mersenne_backend.persistenza.jolly.RevisioneJolly.create(
            using_db=connessione,
            gara_id=gara_id,
            jolly_id=jolly_id,
            inseritore_id=amministratore.id,
            tipo=mersenne_backend.persistenza.jolly.TipoRevisioneJolly.ELIMINAZIONE,
            problema_id=(
                jolly.problema_id
                if precedente is None
                else precedente.problema_id
            ),
            tempo_gara_millisecondi=(
                jolly.tempo_gara_millisecondi
                if precedente is None
                else precedente.tempo_gara_millisecondi
            ),
            sequenza=sequenza,
            revisione_precedente=precedente,
        )
