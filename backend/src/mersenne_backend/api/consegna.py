# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Endpoint e modelli API delle consegne."""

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

# Modelli e API consegne.


class ConsegnaCreazione(pydantic.BaseModel):
    """Dati necessari per registrare una risposta."""

    problema_id: int = pydantic.Field(ge=1)
    risposta_consegnata: int = pydantic.Field(ge=0, le=9999)


class ConsegnaRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica di una consegna."""

    id: int
    gara_id: int
    squadra_id: int
    problema_id: int
    inseritore_id: int | None
    risposta_consegnata: int | None
    corretta: bool
    tempo_gara: dt.timedelta
    sequenza: int
    consegnata_il: typing.Any

    model_config = pydantic.ConfigDict(from_attributes=True)


class ConsegneRisposta(pydantic.BaseModel):
    """Consegne e punto autorevole della proiezione."""

    punto_corrente: mersenne_backend.api.punto_gara.PuntoCorrenteRisposta
    dati: list[ConsegnaRisposta]


class ConsegneIncrementaleRisposta(ConsegneRisposta):
    """Consegne complete e modifiche nella proiezione."""

    elementi_modificati: dict[
        str, list[mersenne_backend.api.punto_gara.ElementoModificatoRisposta]
    ]


class RevisioneConsegnaCreazione(pydantic.BaseModel):
    """Dati necessari per registrare una revisione di una consegna."""

    tipo: mersenne_backend.persistenza.consegna.TipoRevisioneConsegna
    squadra_id: int | None = pydantic.Field(default=None, ge=1)
    problema_id: int | None = pydantic.Field(default=None, ge=1)
    risposta_consegnata: int | None = pydantic.Field(
        default=None, ge=0, le=9999
    )
    tempo_gara_millisecondi: int | None = pydantic.Field(default=None, ge=0)


class RevisioneConsegnaRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica di una revisione."""

    id: int
    gara_id: int
    consegna_id: int
    inseritore_id: int
    tipo: mersenne_backend.persistenza.consegna.TipoRevisioneConsegna
    squadra_id: int | None
    problema_id: int | None
    risposta_consegnata: int | None
    sequenza: int
    tempo_gara_millisecondi: int | None
    creata_il: typing.Any

    model_config = pydantic.ConfigDict(from_attributes=True)


@router.post(
    "/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
    response_model=ConsegnaRisposta,
    status_code=201,
)
async def crea_consegna(
    gara_id: int,
    squadra_id: int,
    dati: ConsegnaCreazione,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.inseritore_operativo),
    ],
) -> ConsegnaRisposta:
    """Registra una risposta per una squadra autorizzata."""
    squadra = await mersenne_backend.persistenza.squadra.Squadra.get_or_none(
        id=squadra_id, gara_id=gara_id
    )
    if squadra is None:
        raise fastapi.HTTPException(
            status_code=404, detail="Squadra non trovata"
        )
    problema = await mersenne_backend.persistenza.problema.Problema.get_or_none(
        id=dati.problema_id, gara_id=gara_id
    )
    if problema is None:
        raise fastapi.HTTPException(
            status_code=404, detail="Problema non trovato"
        )
    if (
        utente.ruolo
        != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
        and not await mersenne_backend.persistenza.squadra.Squadra.filter(
            id=squadra_id, inseritori=utente
        ).exists()
    ):
        raise fastapi.HTTPException(
            status_code=403,
            detail="Inseritore non autorizzato a modificare questa consegna",
        )
    async with tortoise.transactions.in_transaction() as connessione:
        await (
            mersenne_backend.persistenza.gara.Gara.select_for_update()
            .using_db(connessione)
            .get(id=gara_id)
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
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        consegnata_il = dt.datetime.now(dt.UTC)
        tempo_gara = mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
            await mersenne_backend.persistenza.tempo.cronologia_dominio(
                gara_id, connessione=connessione
            ),
            consegnata_il,
        )
        if tempo_gara is None:
            raise fastapi.HTTPException(
                status_code=409, detail="La gara non è ancora iniziata"
            )
        consegna = await mersenne_backend.persistenza.consegna.Consegna.create(
            using_db=connessione,
            gara_id=gara_id,
            squadra_id=squadra_id,
            problema_id=problema.id,
            inseritore_id=utente.id,
            risposta_consegnata=dati.risposta_consegnata,
            sequenza=sequenza,
            tempo_gara_millisecondi=tempo_gara // dt.timedelta(milliseconds=1),
            consegnata_il=consegnata_il,
        )
    consegna_effettiva = next(
        consegna_proiettata
        for consegna_proiettata in await mersenne_backend.persistenza.consegna.proietta_consegne(  # noqa: E501
            gara_id,
            await mersenne_backend.persistenza.problema.proietta_problemi(
                gara_id,
                punto_proiezione=await mersenne_backend.persistenza.tempo.risolvi_punto_gara(  # noqa: E501
                    gara_id, mersenne_backend.dominio.punto_gara.PuntoGara()
                ),
            ),
            punto_proiezione=await mersenne_backend.persistenza.tempo.risolvi_punto_gara(  # noqa: E501
                gara_id, mersenne_backend.dominio.punto_gara.PuntoGara()
            ),
        )
        if consegna_proiettata.id == consegna.id
    )
    if consegna_effettiva.corretta is None:  # pragma: no cover
        raise RuntimeError("La proiezione ha prodotto una consegna senza esito")
    return ConsegnaRisposta(
        id=consegna.id,
        gara_id=gara_id,
        squadra_id=squadra_id,
        problema_id=problema.id,
        inseritore_id=utente.id,
        risposta_consegnata=consegna.risposta_consegnata,
        corretta=consegna_effettiva.corretta,
        tempo_gara=dt.timedelta(milliseconds=consegna.tempo_gara_millisecondi),
        sequenza=consegna.sequenza,
        consegnata_il=consegna.consegnata_il,
    )


async def _elenca_consegne(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> list[ConsegnaRisposta]:
    """Restituisce le consegne nell'ordine autorevole della gara."""
    gara = await mersenne_backend.persistenza.gara.Gara.get_or_none(id=gara_id)
    if gara is None:
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    consegne = (
        await mersenne_backend.persistenza.consegna.Consegna.filter(
            gara_id=gara_id
        )
        .order_by("tempo_gara_millisecondi", "sequenza")
        .prefetch_related("squadra", "problema")
    )
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id, utente, punto_proiezione
    )
    problemi = sorted(
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara_id, punto_proiezione=punto_proiezione
        ),
        key=lambda problema: problema.num,
    )
    squadre = await mersenne_backend.persistenza.squadra.proietta_squadre(
        gara_id, punto_proiezione=punto_proiezione
    )
    squadre_attive = {squadra.id for squadra in squadre}
    consegne_proiettate = (
        await mersenne_backend.persistenza.consegna.proietta_consegne(
            gara_id, problemi, punto_proiezione
        )
    )
    consegne_effettive = {
        consegna.id: consegna for consegna in consegne_proiettate
    }
    risultato: list[ConsegnaRisposta] = []
    mostra_dati_riservati = utente is not None
    for consegna in consegne:
        consegna_effettiva = consegne_effettive.get(consegna.id)
        if (
            consegna_effettiva is None
            or consegna_effettiva.squadra_id not in squadre_attive
        ):
            continue
        if consegna_effettiva.corretta is None:  # pragma: no cover
            raise RuntimeError(
                "La proiezione ha prodotto una consegna senza esito"
            )
        risultato.append(
            ConsegnaRisposta(
                id=consegna.id,
                gara_id=gara_id,
                squadra_id=consegna_effettiva.squadra_id,
                problema_id=consegna_effettiva.problema_id,
                inseritore_id=(
                    typing.cast("int", consegna.__dict__["inseritore_id"])
                    if mostra_dati_riservati
                    else None
                ),
                risposta_consegnata=(
                    consegna_effettiva.risposta_consegnata
                    if mostra_dati_riservati
                    else None
                ),
                corretta=consegna_effettiva.corretta,
                tempo_gara=consegna_effettiva.tempo_gara,
                sequenza=consegna_effettiva.sequenza,
                consegnata_il=consegna.consegnata_il,
            )
        )
    return risultato


@router.get("/api/gare/{gara_id}/consegne", response_model=ConsegneRisposta)
async def elenca_consegne(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> ConsegneRisposta:
    """Restituisce le consegne correnti nell'ordine autorevole della gara."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    return ConsegneRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza, tempo=punto_proiezione.tempo
        ),
        dati=await _elenca_consegne(gara_id, utente, punto_proiezione),
    )


@router.post(
    "/api/gare/{gara_id}/consegne/incrementale",
    response_model=ConsegneIncrementaleRisposta,
)
async def elenca_consegne_incrementale(
    gara_id: int,
    richiesta: mersenne_backend.api.punto_gara.RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> ConsegneIncrementaleRisposta:
    """Restituisce le consegne a un punto richiesto."""
    punto_finale = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara_id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=richiesta.punto_finale.sequenza,
            tempo=richiesta.punto_finale.tempo,
        ),
    )
    dati = await _elenca_consegne(gara_id, utente, punto_finale)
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
        dati_iniziali = await _elenca_consegne(gara_id, utente, punto_iniziale)
        elementi_modificati["dati"] = (
            mersenne_backend.api.punto_gara.costruisci_elementi_modificati(
                dati,
                dati_iniziali,
                lambda elemento: {"consegna_id": elemento.id},
            )
        )
    return ConsegneIncrementaleRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza, tempo=punto_finale.tempo
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


@router.post(
    "/api/gare/{gara_id}/consegne/{consegna_id}/revisioni",
    response_model=RevisioneConsegnaRisposta,
    status_code=201,
)
async def revisiona_consegna(
    gara_id: int,
    consegna_id: int,
    dati: RevisioneConsegnaCreazione,
    inseritore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.inseritore_operativo),
    ],
) -> RevisioneConsegnaRisposta:
    """Registra una revisione senza modificare il dato originario."""
    if (
        dati.tipo
        is (
            mersenne_backend.persistenza.consegna.TipoRevisioneConsegna.ELIMINAZIONE
        )
        and inseritore.ruolo
        != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
    ):
        raise fastapi.HTTPException(
            status_code=403,
            detail="Solo un amministratore può eliminare una consegna",
        )
    if dati.tipo is (
        mersenne_backend.persistenza.consegna.TipoRevisioneConsegna.MODIFICA
    ):
        if all(
            valore is None
            for valore in (
                dati.squadra_id,
                dati.problema_id,
                dati.risposta_consegnata,
                dati.tempo_gara_millisecondi,
            )
        ):
            raise fastapi.HTTPException(
                status_code=422,
                detail="Una modifica deve contenere almeno un campo",
            )
    else:
        if (
            dati.risposta_consegnata is not None
            or dati.squadra_id is not None
            or dati.problema_id is not None
            or dati.tempo_gara_millisecondi is not None
        ):
            raise fastapi.HTTPException(
                status_code=422,
                detail="Un'eliminazione non può contenere dati della consegna",
            )
    async with tortoise.transactions.in_transaction() as connessione:
        await (
            mersenne_backend.persistenza.gara.Gara.select_for_update()
            .using_db(connessione)
            .get(id=gara_id)
        )
        consegna = await (
            mersenne_backend.persistenza.consegna.Consegna.filter(
                id=consegna_id, gara_id=gara_id
            )
            .using_db(connessione)
            .select_for_update()
            .get_or_none()
        )
        if consegna is None:
            raise fastapi.HTTPException(
                status_code=404, detail="Consegna non trovata"
            )
        ultima_revisione = await (
            mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
                gara_id=gara_id, consegna_id=consegna_id
            )
            .using_db(connessione)
            .order_by("-sequenza")
            .first()
        )
        if ultima_revisione is not None and ultima_revisione.tipo is (
            mersenne_backend.persistenza.consegna.TipoRevisioneConsegna.ELIMINAZIONE
        ):
            raise fastapi.HTTPException(
                status_code=404, detail="Consegna già eliminata"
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
        consegne_effettive = (
            await mersenne_backend.persistenza.consegna.proietta_consegne(
                gara_id,
                problemi_effettivi,
                punto_proiezione,
                connessione=connessione,
            )
        )
        consegna_effettiva = next(
            (
                elemento
                for elemento in consegne_effettive
                if elemento.id == consegna_id
            ),
            None,
        )
        if consegna_effettiva is None:
            raise fastapi.HTTPException(
                status_code=404, detail="Risorsa della consegna non trovata"
            )
        squadra_effettiva_id = (
            consegna_effettiva.squadra_id
            if dati.squadra_id is None
            else dati.squadra_id
        )
        problema_effettivo_id = (
            consegna_effettiva.problema_id
            if dati.problema_id is None
            else dati.problema_id
        )
        if not any(
            elemento.id == problema_effettivo_id
            for elemento in problemi_effettivi
        ) or not any(
            elemento.id == squadra_effettiva_id
            for elemento in squadre_effettive
        ):
            raise fastapi.HTTPException(
                status_code=404, detail="Risorsa della revisione non trovata"
            )
        if (
            inseritore.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
            and consegna.__dict__["inseritore_id"] != inseritore.id
        ):
            raise fastapi.HTTPException(
                status_code=403,
                detail=(
                    "Inseritore non autorizzato a modificare questa consegna"
                ),
            )
        if (
            inseritore.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
        ):
            squadre_da_verificare = [consegna_effettiva.squadra_id]
            if squadra_effettiva_id != consegna_effettiva.squadra_id:
                squadre_da_verificare.append(squadra_effettiva_id)
            squadre_assegnate = await (
                mersenne_backend.persistenza.squadra.Squadra.filter(
                    id__in=squadre_da_verificare, inseritori=inseritore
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
                        "alla squadra risultante della consegna"
                    ),
                )
        if (
            inseritore.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
            and await mersenne_backend.persistenza.tempo.gara_terminata(
                gara_id, connessione=connessione
            )
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara è terminata per gli inseritori"
            )
        if (
            inseritore.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
            and await mersenne_backend.persistenza.tempo.gara_sospesa(
                gara_id, connessione=connessione
            )
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara è attualmente sospesa"
            )
        if dati.tipo is (
            mersenne_backend.persistenza.consegna.TipoRevisioneConsegna.MODIFICA
        ):
            tempo_gara_millisecondi = (
                consegna_effettiva.tempo_gara // dt.timedelta(milliseconds=1)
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
        else:
            tempo_gara_millisecondi = None
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        revisione = await mersenne_backend.persistenza.consegna.RevisioneConsegna.create(  # noqa: E501
            using_db=connessione,
            gara_id=gara_id,
            consegna_id=consegna_id,
            inseritore_id=inseritore.id,
            tipo=dati.tipo,
            squadra_id=dati.squadra_id,
            problema_id=dati.problema_id,
            risposta_consegnata=dati.risposta_consegnata,
            sequenza=sequenza,
            tempo_gara_millisecondi=tempo_gara_millisecondi,
            revisione_precedente=ultima_revisione,
        )
    return RevisioneConsegnaRisposta.model_validate(revisione)


@router.get(
    "/api/gare/{gara_id}/consegne/{consegna_id}/revisioni",
    response_model=list[RevisioneConsegnaRisposta],
)
async def elenca_revisioni_consegna(
    gara_id: int,
    consegna_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> list[RevisioneConsegnaRisposta]:
    """Elenca le revisioni della consegna nell'ordine della cronologia."""
    consegna = await mersenne_backend.persistenza.consegna.Consegna.get_or_none(
        id=consegna_id, gara_id=gara_id
    )
    if consegna is None:
        raise fastapi.HTTPException(
            status_code=404, detail="Consegna non trovata"
        )
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id,
        utente,
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara_id, None
        ),
    )
    revisioni = await (
        mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
            gara_id=gara_id, consegna_id=consegna_id
        )
        .order_by("sequenza")
        .all()
    )
    mostra_dati_riservati = utente is not None
    return [
        RevisioneConsegnaRisposta.model_validate(revisione).model_copy(
            update={
                "inseritore_id": (
                    typing.cast("int", revisione.__dict__["inseritore_id"])
                    if mostra_dati_riservati
                    else None
                ),
                "risposta_consegnata": (
                    revisione.risposta_consegnata
                    if mostra_dati_riservati
                    else None
                ),
            }
        )
        for revisione in revisioni
    ]
