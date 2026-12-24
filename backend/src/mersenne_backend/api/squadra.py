# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Endpoint e modelli API delle squadre."""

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
import mersenne_backend.dominio.squadra
import mersenne_backend.persistenza.assegnazione_inseritori
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente

router = fastapi.APIRouter()


class SquadraRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica di una squadra."""

    id: int
    num: int
    nome: str
    ospite: bool

    model_config = pydantic.ConfigDict(from_attributes=True)


class SquadreRisposta(pydantic.BaseModel):
    """Squadre e punto autorevole della proiezione."""

    punto_corrente: mersenne_backend.api.punto_gara.PuntoCorrenteRisposta
    dati: list[SquadraRisposta]


class SquadreIncrementaleRisposta(SquadreRisposta):
    """Squadre complete e modifiche nella proiezione."""

    elementi_modificati: dict[
        str, list[mersenne_backend.api.punto_gara.ElementoModificatoRisposta]
    ]


class SquadraCreazione(pydantic.BaseModel):
    """Dati necessari per creare una squadra."""

    num: int = pydantic.Field(ge=1)
    nome: str = pydantic.Field(min_length=1, max_length=200)
    ospite: bool = False


class RevisioneSquadraCreazione(pydantic.BaseModel):
    """Parametri amministrativi da modificare in una squadra."""

    num: int | None = pydantic.Field(default=None, ge=1)
    nome: str | None = pydantic.Field(
        default=None, min_length=1, max_length=200
    )
    ospite: bool | None = None
    revisione_precedente_tipo: (
        mersenne_backend.dominio.squadra.TipoRevisioneSquadra | None
    ) = None
    revisione_precedente_id: int | None = pydantic.Field(default=None, ge=1)

    @pydantic.model_validator(mode="after")
    def verifica_campo_modificato(self) -> typing.Self:
        """Richiede almeno un campo non nullo da modificare."""
        if not self.model_fields_set:
            raise ValueError("La modifica deve indicare almeno un campo")
        if "num" in self.model_fields_set and self.num is None:
            raise ValueError("Il numero non può essere nullo")
        if "nome" in self.model_fields_set and self.nome is None:
            raise ValueError("Il nome non può essere nullo")
        if "ospite" in self.model_fields_set and self.ospite is None:
            raise ValueError("Lo stato ospite non può essere nullo")
        return self


class RevisioneUnariaSquadraRisposta(pydantic.BaseModel):
    """Rappresentazione di una revisione unaria della squadra."""

    id: int
    gara_id: int
    squadra_id: int
    amministratore_id: int
    num: int | None
    nome: str | None
    ospite: bool | None
    sequenza: int
    revisione_precedente_tipo: str | None
    revisione_precedente_id: int | None
    tipo: str
    avvenuto_il: pydantic.AwareDatetime

    model_config = pydantic.ConfigDict(from_attributes=True)


class RevisioneMultiariaSquadraRisposta(pydantic.BaseModel):
    """Rappresentazione di una revisione multiaria delle squadre."""

    id: int
    gara_id: int
    amministratore_id: int
    squadre_id: list[int]
    num: list[int | None]
    nomi: list[str | None]
    ospiti: list[bool | None]
    sequenza: int
    revisioni_precedenti_tipo: list[str | None]
    revisioni_precedenti_id: list[int | None]
    avvenuto_il: pydantic.AwareDatetime

    model_config = pydantic.ConfigDict(from_attributes=True)


RevisioneSquadraRisposta = (
    RevisioneUnariaSquadraRisposta | RevisioneMultiariaSquadraRisposta
)


async def _elenca_squadre(
    gara_id: int,
    utente: mersenne_backend.persistenza.utente.Utente | None,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> list[SquadraRisposta]:
    """Elenca le squadre di una gara."""
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    await mersenne_backend.api.gara._verifica_oscuramento_pubblico(
        gara_id, utente, punto_proiezione
    )
    squadre = await mersenne_backend.persistenza.squadra.proietta_squadre(
        gara_id, punto_proiezione=punto_proiezione
    )
    return [SquadraRisposta.model_validate(squadra) for squadra in squadre]


@router.get("/api/gare/{gara_id}/squadre", response_model=SquadreRisposta)
async def elenca_squadre(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> SquadreRisposta:
    """Elenca le squadre correnti di una gara."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    return SquadreRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza, tempo=punto_proiezione.tempo
        ),
        dati=await _elenca_squadre(gara_id, utente, punto_proiezione),
    )


@router.post(
    "/api/gare/{gara_id}/squadre/incrementale",
    response_model=SquadreIncrementaleRisposta,
)
async def elenca_squadre_incrementale(
    gara_id: int,
    richiesta: mersenne_backend.api.punto_gara.RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> SquadreIncrementaleRisposta:
    """Elenca le squadre a un punto richiesto."""
    punto_finale = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara_id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=richiesta.punto_finale.sequenza,
            tempo=richiesta.punto_finale.tempo,
        ),
    )
    dati = await _elenca_squadre(gara_id, utente, punto_finale)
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
        dati_iniziali = await _elenca_squadre(gara_id, utente, punto_iniziale)
        elementi_modificati["dati"] = (
            mersenne_backend.api.punto_gara.costruisci_elementi_modificati(
                dati,
                dati_iniziali,
                lambda elemento: {"squadra_id": elemento.id},
            )
        )
    return SquadreIncrementaleRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza, tempo=punto_finale.tempo
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


@router.post(
    "/api/gare/{gara_id}/squadre",
    response_model=SquadraRisposta,
    status_code=201,
)
async def crea_squadra(
    gara_id: int,
    dati: SquadraCreazione,
    _amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> SquadraRisposta:
    """Crea una squadra in una gara, solo per amministratori."""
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
        id_inseritori = typing.cast(
            "list[int]",
            await gara.inseritori.all()
            .using_db(connessione)
            .order_by("id")
            .values_list("id", flat=True),
        )
        await (
            mersenne_backend.api.utente.verifica_amministratore_in_transazione
        )(sessione, connessione, id_utenti_aggiuntivi_da_bloccare=id_inseritori)
        numero_successivo = (
            await mersenne_backend.persistenza.squadra.Squadra.filter(
                gara_id=gara_id
            )
            .using_db(connessione)
            .count()
            + 1
        )
        if dati.num != numero_successivo:
            raise fastapi.HTTPException(
                status_code=422,
                detail=(
                    "Una nuova squadra deve avere il numero "
                    f"successivo, cioè {numero_successivo}"
                ),
            )
        chiave_sorteggio = (
            await mersenne_backend.persistenza.squadra.assegna_chiave_sorteggio(
                gara_id, connessione
            )
        )
        (
            sequenza_creazione,
            tempo_creazione,
        ) = await mersenne_backend.persistenza.tempo.punto_creazione(
            gara_id, connessione
        )
        squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
            using_db=connessione,
            gara_id=gara_id,
            num=dati.num,
            nome=dati.nome,
            ospite=dati.ospite,
            chiave_sorteggio=chiave_sorteggio,
            sequenza_creazione=sequenza_creazione,
            tempo_creazione_millisecondi=(
                None
                if tempo_creazione is None
                else tempo_creazione // dt.timedelta(milliseconds=1)
            ),
        )
        await (
            mersenne_backend.persistenza.assegnazione_inseritori.inizializza_assegnazioni_inseritori
        )(gara, squadra, connessione)
    return SquadraRisposta.model_validate(squadra)


@router.post(
    "/api/gare/{gara_id}/squadre/{squadra_id}/revisioni-parametri",
    response_model=RevisioneSquadraRisposta,
    status_code=201,
)
async def revisiona_parametri_squadra(
    gara_id: int,
    squadra_id: int,
    dati: RevisioneSquadraCreazione,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> RevisioneSquadraRisposta:
    """Registra una modifica amministrativa di una squadra."""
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
        squadre = await (
            mersenne_backend.persistenza.squadra.Squadra.filter(gara_id=gara_id)
            .using_db(connessione)
            .select_for_update()
        )
        squadra = next(
            (elemento for elemento in squadre if elemento.id == squadra_id),
            None,
        )
        if squadra is None:
            raise fastapi.HTTPException(404, "Squadra non trovata")
        punto = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara_id,
            mersenne_backend.dominio.punto_gara.PuntoGara(),
            connessione=connessione,
        )
        squadre_effettive = (
            await mersenne_backend.persistenza.squadra.proietta_squadre(
                gara_id, punto, connessione=connessione
            )
        )
        squadra_effettiva = next(
            (
                elemento
                for elemento in squadre_effettive
                if elemento.id == squadra_id
            ),
            None,
        )
        if squadra_effettiva is None:
            raise fastapi.HTTPException(404, "Squadra non trovata")
        altra_squadra = next(
            (
                elemento
                for elemento in squadre_effettive
                if elemento.id != squadra_id and elemento.num == dati.num
            ),
            None,
        )
        if dati.num is not None and altra_squadra is None:
            if dati.num > len(squadre_effettive):
                raise fastapi.HTTPException(
                    422, "Il numero deve appartenere alla numerazione corrente"
                )
        ultime: dict[int, tuple[str | None, int | None]] = {}
        revisioni_unarie = await (
            mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.filter(
                gara_id=gara_id
            )
            .using_db(connessione)
            .order_by("-sequenza")
        )
        revisioni_multiarie = await (
            mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra.filter(
                gara_id=gara_id
            )
            .using_db(connessione)
            .order_by("-sequenza")
        )
        coinvolte = [squadra_id] + (
            [] if altra_squadra is None else [altra_squadra.id]
        )
        for elemento_id in coinvolte:
            ultima_multiaria = next(
                (
                    revisione
                    for revisione in revisioni_multiarie
                    if elemento_id in revisione.squadre_id
                ),
                None,
            )
            ultima_unaria = next(
                (
                    revisione
                    for revisione in revisioni_unarie
                    if typing.cast("int", revisione.__dict__["squadra_id"])
                    == elemento_id
                ),
                None,
            )
            if ultima_multiaria is None and ultima_unaria is None:
                ultime[elemento_id] = (None, None)
            elif ultima_multiaria is None:
                ultime[elemento_id] = (
                    "unaria",
                    typing.cast("int", ultima_unaria.__dict__["id"]),
                )
            elif ultima_unaria is None:
                ultime[elemento_id] = ("multiaria", ultima_multiaria.id)
            elif ultima_multiaria.sequenza > ultima_unaria.sequenza:
                ultime[elemento_id] = ("multiaria", ultima_multiaria.id)
            else:
                ultime[elemento_id] = ("unaria", ultima_unaria.id)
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
        richiesto = ultime[squadra_id]
        fornito = (
            None
            if not tipo_specificato
            else (
                None
                if dati.revisione_precedente_tipo is None
                else dati.revisione_precedente_tipo.value,
                dati.revisione_precedente_id,
            )
        )
        if tipo_specificato and fornito != richiesto:
            raise fastapi.HTTPException(
                422, "La revisione precedente non è l'ultima"
            )
        if altra_squadra is not None:
            revisione = await (
                mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra
            ).registra(
                using_db=connessione,
                gara_id=gara_id,
                amministratore_id=amministratore.id,
                squadre_id=[squadra_id, altra_squadra.id],
                num=[dati.num, squadra_effettiva.num],
                nomi=[dati.nome, None],
                ospiti=[dati.ospite, None],
                revisioni_precedenti_tipo=[
                    ultime[squadra_id][0],
                    ultime[altra_squadra.id][0],
                ],
                revisioni_precedenti_id=[
                    ultime[squadra_id][1],
                    ultime[altra_squadra.id][1],
                ],
            )
        else:
            revisione = await (
                mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra
            ).registra(
                using_db=connessione,
                gara_id=gara_id,
                squadra_id=squadra_id,
                amministratore_id=amministratore.id,
                num=dati.num if "num" in dati.model_fields_set else None,
                nome=dati.nome if "nome" in dati.model_fields_set else None,
                ospite=dati.ospite
                if "ospite" in dati.model_fields_set
                else None,
                revisione_precedente_tipo=richiesto[0],
                revisione_precedente_id=richiesto[1],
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
            await mersenne_backend.persistenza.squadra.proietta_squadre(
                gara_id, punto_candidato, connessione=connessione
            )
        except ValueError as errore:
            raise fastapi.HTTPException(422, str(errore)) from errore
    if altra_squadra is not None:
        return RevisioneMultiariaSquadraRisposta.model_validate(revisione)
    return RevisioneUnariaSquadraRisposta.model_validate(revisione)


@router.delete(
    "/api/gare/{gara_id}/squadre/{squadra_id}",
    response_model=RevisioneUnariaSquadraRisposta,
    status_code=201,
)
async def elimina_squadra(
    gara_id: int,
    squadra_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> RevisioneUnariaSquadraRisposta:
    """Registra l'eliminazione storica di una squadra."""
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
        squadra = await (
            mersenne_backend.persistenza.squadra.Squadra.filter(
                gara_id=gara_id, id=squadra_id
            )
            .using_db(connessione)
            .select_for_update()
            .first()
        )
        if squadra is None:
            raise fastapi.HTTPException(404, "Squadra non trovata")
        punto = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara_id,
            mersenne_backend.dominio.punto_gara.PuntoGara(),
            connessione=connessione,
        )
        squadre_effettive = await (
            mersenne_backend.persistenza.squadra.proietta_squadre(
                gara_id, punto, connessione=connessione
            )
        )
        if all(elemento.id != squadra_id for elemento in squadre_effettive):
            raise fastapi.HTTPException(409, "Squadra già eliminata")
        revisioni_unarie = await (
            mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.filter(
                gara_id=gara_id, squadra_id=squadra_id
            ).using_db(connessione)
        )
        query_revisioni_multiarie = (
            mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra.filter
        )(gara_id=gara_id)
        revisioni_multiarie = await query_revisioni_multiarie.using_db(
            connessione
        )
        revisioni = [
            *revisioni_unarie,
            *[
                revisione
                for revisione in revisioni_multiarie
                if squadra_id in revisione.squadre_id
            ],
        ]
        ultima = max(
            revisioni, key=lambda revisione: revisione.sequenza, default=None
        )
        revisione = await (
            mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.registra
        )(
            using_db=connessione,
            gara_id=gara_id,
            squadra_id=squadra_id,
            amministratore_id=amministratore.id,
            tipo=mersenne_backend.dominio.squadra.TipoOperazioneRevisioneSquadra.ELIMINAZIONE,
            revisione_precedente_tipo=(
                None
                if ultima is None
                else (
                    "unaria"
                    if isinstance(
                        ultima,
                        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra,
                    )
                    else "multiaria"
                )
            ),
            revisione_precedente_id=None if ultima is None else ultima.id,
        )
        await mersenne_backend.persistenza.squadra.proietta_squadre(
            gara_id,
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=revisione.sequenza, tempo=punto.tempo
            ),
            connessione=connessione,
        )
    return RevisioneUnariaSquadraRisposta.model_validate(revisione)


@router.get(
    "/api/gare/{gara_id}/squadre/{squadra_id}/revisioni-parametri",
    response_model=list[RevisioneSquadraRisposta],
)
async def elenca_revisioni_parametri_squadra(
    gara_id: int,
    squadra_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
) -> list[RevisioneSquadraRisposta]:
    """Elenca la cronologia dei parametri della squadra per amministratori."""
    del amministratore
    if not await mersenne_backend.persistenza.squadra.Squadra.exists(
        id=squadra_id, gara_id=gara_id
    ):
        raise fastapi.HTTPException(
            status_code=404, detail="Squadra non trovata"
        )
    revisioni_unarie = await (
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.filter(
            gara_id=gara_id, squadra_id=squadra_id
        ).order_by("sequenza")
    )
    revisioni_multiarie = await (
        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra.filter(
            gara_id=gara_id
        ).order_by("sequenza")
    )
    eventi = [
        *revisioni_unarie,
        *[
            revisione
            for revisione in revisioni_multiarie
            if squadra_id in revisione.squadre_id
        ],
    ]
    return [
        (
            RevisioneUnariaSquadraRisposta.model_validate(revisione)
            if isinstance(
                revisione,
                mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra,
            )
            else RevisioneMultiariaSquadraRisposta.model_validate(revisione)
        )
        for revisione in sorted(eventi, key=lambda elemento: elemento.sequenza)
    ]


@router.put(
    "/api/gare/{gara_id}/squadre/{squadra_id}/inseritori/{nome_utente}",
    status_code=204,
)
async def assegna_inseritore_squadra(
    gara_id: int,
    squadra_id: int,
    nome_utente: str,
    _amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> None:
    """Assegna un inseritore a una squadra in modo idempotente."""
    async with tortoise.transactions.in_transaction() as connessione:
        gara = await (
            mersenne_backend.persistenza.gara.Gara.select_for_update()
            .using_db(connessione)
            .get_or_none(id=gara_id)
        )
        if gara is None:
            raise fastapi.HTTPException(404, "Gara non trovata")
        squadra = await (
            mersenne_backend.persistenza.squadra.Squadra.filter(
                id=squadra_id, gara_id=gara_id
            )
            .using_db(connessione)
            .get_or_none()
        )
        if squadra is None:
            raise fastapi.HTTPException(404, "Squadra non trovata")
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
            raise fastapi.HTTPException(404, "Squadra non trovata")
        inseritore_individuato = await (
            mersenne_backend.persistenza.utente.Utente.filter(
                nome_utente=nome_utente
            )
            .using_db(connessione)
            .get_or_none()
        )
        if inseritore_individuato is None:
            raise fastapi.HTTPException(404, "Inseritore non trovato")
        id_inseritore = inseritore_individuato.id
        await (
            mersenne_backend.api.utente.verifica_amministratore_in_transazione
        )(sessione, connessione, id_inseritore)
        inseritore = await (
            mersenne_backend.persistenza.utente.Utente.filter(
                id=id_inseritore,
                nome_utente=nome_utente,
                ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
            )
            .using_db(connessione)
            .get_or_none()
        )
        if inseritore is None:
            raise fastapi.HTTPException(404, "Inseritore non trovato")
        await (
            mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
        )(squadra, inseritore, "aggiungi", connessione)


@router.get(
    "/api/gare/{gara_id}/squadre/{squadra_id}/inseritori",
    response_model=list[mersenne_backend.api.utente.UtenteRisposta],
)
async def elenca_inseritori_squadra(
    gara_id: int,
    squadra_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
) -> list[mersenne_backend.api.utente.UtenteRisposta]:
    """Elenca le assegnazioni alla squadra, incluse quelle non attive."""
    del amministratore
    squadra = await mersenne_backend.persistenza.squadra.Squadra.filter(
        id=squadra_id, gara_id=gara_id
    ).get_or_none()
    if squadra is None:
        raise fastapi.HTTPException(
            status_code=404, detail="Squadra non trovata"
        )
    inseritori = await squadra.inseritori.all().order_by("nome_utente")
    return [
        mersenne_backend.api.utente.rappresenta_utente(
            inseritore, amministratore=True
        )
        for inseritore in inseritori
    ]


@router.delete(
    "/api/gare/{gara_id}/squadre/{squadra_id}/inseritori/{nome_utente}",
    status_code=204,
)
async def rimuovi_inseritore_squadra(
    gara_id: int,
    squadra_id: int,
    nome_utente: str,
    _amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> None:
    """Rimuove un inseritore da una squadra in modo idempotente."""
    async with tortoise.transactions.in_transaction() as connessione:
        gara = await (
            mersenne_backend.persistenza.gara.Gara.select_for_update()
            .using_db(connessione)
            .get_or_none(id=gara_id)
        )
        if gara is None:
            raise fastapi.HTTPException(404, "Gara non trovata")
        squadra = await (
            mersenne_backend.persistenza.squadra.Squadra.filter(
                id=squadra_id, gara_id=gara_id
            )
            .using_db(connessione)
            .get_or_none()
        )
        if squadra is None:
            raise fastapi.HTTPException(404, "Squadra non trovata")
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
            raise fastapi.HTTPException(404, "Squadra non trovata")
        inseritore_individuato = await (
            mersenne_backend.persistenza.utente.Utente.filter(
                nome_utente=nome_utente
            )
            .using_db(connessione)
            .get_or_none()
        )
        id_inseritore = (
            None
            if inseritore_individuato is None
            else inseritore_individuato.id
        )
        if id_inseritore is not None:
            await (
                mersenne_backend.api.utente.verifica_amministratore_in_transazione
            )(sessione, connessione, id_inseritore)
            inseritore = await (
                mersenne_backend.persistenza.utente.Utente.filter(
                    id=id_inseritore,
                    nome_utente=nome_utente,
                    ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
                )
                .using_db(connessione)
                .get_or_none()
            )
        else:
            await (
                mersenne_backend.api.utente.verifica_amministratore_in_transazione
            )(sessione, connessione)
            inseritore = None
        if inseritore is not None:
            await (
                mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
            )(squadra, inseritore, "rimuovi", connessione)
