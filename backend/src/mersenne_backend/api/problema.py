# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Endpoint e modelli API dei problemi."""

import datetime as dt
import typing

import fastapi
import pydantic
import tortoise.transactions

import mersenne_backend.api.gara
import mersenne_backend.api.punto_gara
import mersenne_backend.api.utente
import mersenne_backend.dominio.problema
import mersenne_backend.dominio.punto_gara
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente

router = fastapi.APIRouter()


class ProblemaRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica di un problema."""

    id: int
    gara_id: int
    num: int
    nome: str
    valore_iniziale: int

    model_config = pydantic.ConfigDict(from_attributes=True)


class ProblemiRisposta(pydantic.BaseModel):
    """Problemi e punto autorevole della proiezione."""

    punto_corrente: mersenne_backend.api.punto_gara.PuntoCorrenteRisposta
    dati: list[ProblemaRisposta]


class ProblemiIncrementaleRisposta(ProblemiRisposta):
    """Problemi completi e modifiche nella proiezione."""

    elementi_modificati: dict[
        str, list[mersenne_backend.api.punto_gara.ElementoModificatoRisposta]
    ]


class ProblemaCreazione(pydantic.BaseModel):
    """Dati necessari per creare un problema."""

    nome: str = pydantic.Field(min_length=1, max_length=200)
    risposta_corretta: int = pydantic.Field(ge=0, le=9999)
    valore_iniziale: int = pydantic.Field(default=20, ge=0)


class RevisioneParametriProblemaCreazione(pydantic.BaseModel):
    """Parametri da modificare in un problema."""

    num: int | None = pydantic.Field(default=None, ge=1)
    nome: str | None = pydantic.Field(
        default=None, min_length=1, max_length=200
    )
    risposta_corretta: int | None = pydantic.Field(default=None, ge=0, le=9999)
    valore_iniziale: int | None = pydantic.Field(default=None, ge=0)
    revisione_precedente_tipo: (
        mersenne_backend.dominio.problema.TipoRevisioneProblema | None
    ) = None
    revisione_precedente_id: int | None = pydantic.Field(default=None, ge=1)


class RevisioneUnariaProblemaRisposta(pydantic.BaseModel):
    """Rappresentazione di una revisione unaria del problema."""

    id: int
    gara_id: int
    problema_id: int
    inseritore_id: int
    num: int | None
    nome: str | None
    risposta_corretta: int | None
    valore_iniziale: int | None
    sequenza: int
    revisione_precedente_tipo: str | None
    revisione_precedente_id: int | None
    tipo: str
    avvenuto_il: pydantic.AwareDatetime

    model_config = pydantic.ConfigDict(from_attributes=True)


class RevisioneMultiariaProblemaRisposta(pydantic.BaseModel):
    """Rappresentazione di una revisione multiaria dei problemi."""

    id: int
    gara_id: int
    inseritore_id: int
    problemi_id: list[int]
    num: list[int | None]
    nomi: list[str | None]
    risposte_corrette: list[int | None]
    valori_iniziali: list[int | None]
    sequenza: int
    revisioni_precedenti_tipo: list[str | None]
    revisioni_precedenti_id: list[int | None]
    avvenuto_il: pydantic.AwareDatetime

    model_config = pydantic.ConfigDict(from_attributes=True)


RevisioneProblemaRisposta = (
    RevisioneUnariaProblemaRisposta | RevisioneMultiariaProblemaRisposta
)


async def _elenca_problemi(
    gara_id: int,
    utente: mersenne_backend.persistenza.utente.Utente | None,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> list[ProblemaRisposta]:
    """Elenca i problemi pubblici di una gara senza la risposta corretta."""
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id, utente, punto_proiezione
    )
    problemi = await mersenne_backend.persistenza.problema.proietta_problemi(
        gara_id, punto_proiezione=punto_proiezione
    )
    return [
        ProblemaRisposta(
            id=problema.id,
            gara_id=gara_id,
            num=problema.num,
            nome=problema.nome,
            valore_iniziale=problema.valore_iniziale,
        )
        for problema in problemi
    ]


@router.get("/api/gare/{gara_id}/problemi", response_model=ProblemiRisposta)
async def elenca_problemi(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> ProblemiRisposta:
    """Elenca i problemi correnti di una gara."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    return ProblemiRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza, tempo=punto_proiezione.tempo
        ),
        dati=await _elenca_problemi(gara_id, utente, punto_proiezione),
    )


@router.post(
    "/api/gare/{gara_id}/problemi/incrementale",
    response_model=ProblemiIncrementaleRisposta,
)
async def elenca_problemi_incrementale(
    gara_id: int,
    richiesta: mersenne_backend.api.punto_gara.RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> ProblemiIncrementaleRisposta:
    """Elenca i problemi a un punto richiesto."""
    punto_finale = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara_id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=richiesta.punto_finale.sequenza,
            tempo=richiesta.punto_finale.tempo,
        ),
    )
    dati = await _elenca_problemi(gara_id, utente, punto_finale)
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
        dati_iniziali = await _elenca_problemi(gara_id, utente, punto_iniziale)
        elementi_modificati["dati"] = (
            mersenne_backend.api.punto_gara.costruisci_elementi_modificati(
                dati,
                dati_iniziali,
                lambda elemento: {"problema_id": elemento.id},
            )
        )
    return ProblemiIncrementaleRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza, tempo=punto_finale.tempo
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


@router.post(
    "/api/gare/{gara_id}/problemi",
    response_model=ProblemaRisposta,
    status_code=201,
)
async def crea_problema(
    gara_id: int,
    dati: ProblemaCreazione,
    _amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> ProblemaRisposta:
    """Crea un problema con risposta corretta, solo per amministratori."""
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
        await (
            mersenne_backend.api.utente.verifica_amministratore_in_transazione
        )(sessione, connessione)
        numero_successivo = (
            await mersenne_backend.persistenza.problema.Problema.filter(
                gara_id=gara_id
            )
            .using_db(connessione)
            .count()
            + 1
        )
        (
            sequenza_creazione,
            tempo_creazione,
        ) = await mersenne_backend.persistenza.tempo.punto_creazione(
            gara_id, connessione
        )
        problema = await mersenne_backend.persistenza.problema.Problema.create(
            using_db=connessione,
            gara_id=gara_id,
            num=numero_successivo,
            nome=dati.nome,
            risposta_corretta=dati.risposta_corretta,
            valore_iniziale=dati.valore_iniziale,
            sequenza_creazione=sequenza_creazione,
            tempo_creazione_millisecondi=(
                None
                if tempo_creazione is None
                else tempo_creazione // dt.timedelta(milliseconds=1)
            ),
        )
    return ProblemaRisposta.model_validate(problema)


@router.post(
    "/api/gare/{gara_id}/problemi/{problema_id}/revisioni-parametri",
    response_model=RevisioneProblemaRisposta,
    status_code=201,
)
async def revisiona_parametri_problema(
    gara_id: int,
    problema_id: int,
    dati: RevisioneParametriProblemaCreazione,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> RevisioneProblemaRisposta:
    """Registra parametri nuovi senza sovrascrivere la storia."""
    async with tortoise.transactions.in_transaction() as connessione:
        gara = await (
            mersenne_backend.persistenza.gara.Gara.select_for_update()
            .using_db(connessione)
            .get_or_none(id=gara_id)
        )
        if gara is None:
            raise fastapi.HTTPException(404, "Gara non trovata")
        amministratore = await (
            mersenne_backend.api.utente.verifica_amministratore_in_transazione
        )(sessione, connessione)
        problemi = await (
            mersenne_backend.persistenza.problema.Problema.filter(
                gara_id=gara_id
            )
            .using_db(connessione)
            .select_for_update()
        )
        problema = next(
            (elemento for elemento in problemi if elemento.id == problema_id),
            None,
        )
        if problema is None:
            raise fastapi.HTTPException(404, "Problema non trovato")
        punto = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara_id,
            mersenne_backend.dominio.punto_gara.PuntoGara(),
            connessione=connessione,
        )
        problemi_effettivi = await (
            mersenne_backend.persistenza.problema.proietta_problemi(
                gara_id, punto, connessione=connessione
            )
        )
        problema_corrente = next(
            (
                elemento
                for elemento in problemi_effettivi
                if elemento.id == problema_id
            ),
            None,
        )
        if problema_corrente is None:
            raise fastapi.HTTPException(404, "Problema non trovato")
        altro_problema = next(
            (
                elemento
                for elemento in problemi_effettivi
                if elemento.id != problema_id and elemento.num == dati.num
            ),
            None,
        )
        if dati.num is not None and dati.num != problema_corrente.num:
            if altro_problema is None and dati.num > len(problemi_effettivi):
                raise fastapi.HTTPException(
                    422, "Il numero deve appartenere alla numerazione corrente"
                )
        ultime_revisioni: dict[int, tuple[str | None, int | None]] = {}
        revisioni_multiarie_gara = await (
            mersenne_backend.persistenza.problema.RevisioneMultiariaProblema.filter(
                gara_id=gara_id
            )
            .using_db(connessione)
            .order_by("-sequenza")
        )
        for problema_effettivo in (
            [problema_corrente]
            if altro_problema is None
            else [problema_corrente, altro_problema]
        ):
            revisioni_unarie = await (
                mersenne_backend.persistenza.problema.RevisioneUnariaProblema.filter(
                    gara_id=gara_id, problema_id=problema_effettivo.id
                )
                .using_db(connessione)
                .order_by("-sequenza")
            )
            revisioni_multiarie = [
                revisione
                for revisione in revisioni_multiarie_gara
                if problema_effettivo.id in revisione.problemi_id
            ]
            candidati = [*revisioni_unarie, *revisioni_multiarie]
            ultima = max(
                candidati,
                key=lambda revisione: revisione.sequenza,
                default=None,
            )
            if ultima is None:
                ultime_revisioni[problema_effettivo.id] = (None, None)
            elif isinstance(
                ultima,
                mersenne_backend.persistenza.problema.RevisioneUnariaProblema,
            ):
                ultime_revisioni[problema_effettivo.id] = ("unaria", ultima.id)
            else:
                ultime_revisioni[problema_effettivo.id] = (
                    "multiaria",
                    ultima.id,
                )
        predecessore_richiesto = ultime_revisioni[problema_id]
        tipo_specificato = "revisione_precedente_tipo" in dati.model_fields_set
        id_specificato = "revisione_precedente_id" in dati.model_fields_set
        if tipo_specificato != id_specificato:
            raise fastapi.HTTPException(
                422,
                (
                    "Tipo e identificativo della revisione precedente devono "
                    "essere forniti insieme"
                ),
            )
        predecessore_fornito = (
            None
            if not tipo_specificato
            else (
                None
                if dati.revisione_precedente_tipo is None
                else dati.revisione_precedente_tipo.value,
                dati.revisione_precedente_id,
            )
        )
        if tipo_specificato and predecessore_fornito != predecessore_richiesto:
            raise fastapi.HTTPException(
                422, "La revisione precedente non è l'ultima del problema"
            )
        if altro_problema is not None:
            revisione = await (
                mersenne_backend.persistenza.problema.RevisioneMultiariaProblema.registra
            )(
                using_db=connessione,
                gara_id=gara_id,
                inseritore_id=amministratore.id,
                problemi_id=[problema_id, altro_problema.id],
                num=[dati.num, problema_corrente.num],
                nomi=[dati.nome, None],
                risposte_corrette=[dati.risposta_corretta, None],
                valori_iniziali=[dati.valore_iniziale, None],
                revisioni_precedenti_tipo=[
                    ultime_revisioni[problema_id][0],
                    ultime_revisioni[altro_problema.id][0],
                ],
                revisioni_precedenti_id=[
                    ultime_revisioni[problema_id][1],
                    ultime_revisioni[altro_problema.id][1],
                ],
            )
        else:
            revisione = await (
                mersenne_backend.persistenza.problema.RevisioneUnariaProblema.registra
            )(
                using_db=connessione,
                gara_id=gara_id,
                problema_id=problema_id,
                inseritore_id=amministratore.id,
                num=dati.num,
                nome=dati.nome,
                risposta_corretta=dati.risposta_corretta,
                valore_iniziale=dati.valore_iniziale,
                revisione_precedente_tipo=predecessore_richiesto[0],
                revisione_precedente_id=predecessore_richiesto[1],
            )
        try:
            punto_candidato = (
                await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                    gara_id,
                    mersenne_backend.dominio.punto_gara.PuntoGara(
                        sequenza=revisione.sequenza
                    ),
                    connessione=connessione,
                )
            )
            await mersenne_backend.persistenza.problema.proietta_problemi(
                gara_id, punto_candidato, connessione=connessione
            )
        except ValueError as errore:
            raise fastapi.HTTPException(422, str(errore)) from errore
    if altro_problema is not None:
        return RevisioneMultiariaProblemaRisposta.model_validate(revisione)
    return RevisioneUnariaProblemaRisposta.model_validate(revisione)


@router.delete(
    "/api/gare/{gara_id}/problemi/{problema_id}",
    response_model=RevisioneUnariaProblemaRisposta,
    status_code=201,
)
async def elimina_problema(
    gara_id: int,
    problema_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> RevisioneUnariaProblemaRisposta:
    """Registra l'eliminazione storica di un problema."""
    async with tortoise.transactions.in_transaction() as connessione:
        gara = await (
            mersenne_backend.persistenza.gara.Gara.select_for_update()
            .using_db(connessione)
            .get_or_none(id=gara_id)
        )
        if gara is None:
            raise fastapi.HTTPException(404, "Gara non trovata")
        amministratore = await (
            mersenne_backend.api.utente.verifica_amministratore_in_transazione
        )(sessione, connessione)
        problema = await (
            mersenne_backend.persistenza.problema.Problema.filter(
                gara_id=gara_id, id=problema_id
            )
            .using_db(connessione)
            .select_for_update()
            .first()
        )
        if problema is None:
            raise fastapi.HTTPException(404, "Problema non trovato")
        punto = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara_id,
            mersenne_backend.dominio.punto_gara.PuntoGara(),
            connessione=connessione,
        )
        problemi_effettivi = await (
            mersenne_backend.persistenza.problema.proietta_problemi(
                gara_id, punto, connessione=connessione
            )
        )
        if all(elemento.id != problema_id for elemento in problemi_effettivi):
            raise fastapi.HTTPException(409, "Problema già eliminato")
        query_revisioni_unarie = (
            mersenne_backend.persistenza.problema.RevisioneUnariaProblema.filter
        )(gara_id=gara_id, problema_id=problema_id)
        revisioni_unarie = await query_revisioni_unarie.using_db(connessione)
        query_revisioni_multiarie = (
            mersenne_backend.persistenza.problema.RevisioneMultiariaProblema.filter
        )(gara_id=gara_id)
        revisioni_multiarie = await query_revisioni_multiarie.using_db(
            connessione
        )
        revisioni = [
            *revisioni_unarie,
            *[
                revisione
                for revisione in revisioni_multiarie
                if problema_id in revisione.problemi_id
            ],
        ]
        ultima = max(
            revisioni, key=lambda revisione: revisione.sequenza, default=None
        )
        revisione = await (
            mersenne_backend.persistenza.problema.RevisioneUnariaProblema.registra
        )(
            using_db=connessione,
            gara_id=gara_id,
            problema_id=problema_id,
            inseritore_id=amministratore.id,
            tipo=mersenne_backend.dominio.problema.TipoOperazioneRevisioneProblema.ELIMINAZIONE,
            revisione_precedente_tipo=(
                None
                if ultima is None
                else (
                    "unaria"
                    if isinstance(
                        ultima,
                        mersenne_backend.persistenza.problema.RevisioneUnariaProblema,
                    )
                    else "multiaria"
                )
            ),
            revisione_precedente_id=None if ultima is None else ultima.id,
        )
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara_id,
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=revisione.sequenza, tempo=punto.tempo
            ),
            connessione=connessione,
        )
    return RevisioneUnariaProblemaRisposta.model_validate(revisione)


@router.get(
    "/api/gare/{gara_id}/problemi/{problema_id}/revisioni-parametri",
    response_model=list[RevisioneProblemaRisposta],
)
async def elenca_revisioni_parametri_problema(
    gara_id: int,
    problema_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
) -> list[RevisioneProblemaRisposta]:
    """Elenca la cronologia dei parametri del problema per amministratori."""
    del amministratore
    if not await mersenne_backend.persistenza.problema.Problema.exists(
        id=problema_id, gara_id=gara_id
    ):
        raise fastapi.HTTPException(
            status_code=404, detail="Problema non trovato"
        )
    revisioni_unarie = await (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema.filter(
            gara_id=gara_id, problema_id=problema_id
        ).order_by("sequenza")
    )
    revisioni_multiarie = await (
        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema.filter(
            gara_id=gara_id
        ).order_by("sequenza")
    )
    revisioni: list[
        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema
        | mersenne_backend.persistenza.problema.RevisioneUnariaProblema
    ] = [
        revisione
        for revisione in revisioni_multiarie
        if problema_id in revisione.problemi_id
    ]
    revisioni.extend(revisioni_unarie)
    revisioni.sort(key=lambda revisione: revisione.sequenza)
    return [
        (
            RevisioneUnariaProblemaRisposta.model_validate(revisione)
            if isinstance(
                revisione,
                mersenne_backend.persistenza.problema.RevisioneUnariaProblema,
            )
            else RevisioneMultiariaProblemaRisposta.model_validate(revisione)
        )
        for revisione in revisioni
    ]


# Modelli e API squadre.
