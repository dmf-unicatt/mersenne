# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Endpoint e modelli API delle gare."""

import dataclasses
import datetime as dt
import typing

import fastapi
import pydantic
import tortoise.transactions

import mersenne_backend.api.punto_gara
import mersenne_backend.api.utente
import mersenne_backend.config.impostazioni
import mersenne_backend.dominio.gara
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.tempo
import mersenne_backend.persistenza.assegnazione_inseritori
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente

router = fastapi.APIRouter()


async def _verifica_oscuramento_pubblico(
    gara_id: int,
    utente: mersenne_backend.persistenza.utente.Utente | None,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> None:
    """Rifiuta al pubblico ogni vista durante l'oscuramento della gara."""
    if utente is not None and utente.ruolo in {
        mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
        mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
    }:
        return
    gara = await mersenne_backend.persistenza.gara.Gara.get_or_none(id=gara_id)
    if gara is None:
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    configurazione = await mersenne_backend.persistenza.gara.proietta_gara(
        gara, punto_proiezione
    )
    if configurazione.durata_oscuramento_secondi <= 0:
        return
    terminata = await mersenne_backend.persistenza.tempo.gara_terminata(
        gara_id, punto_proiezione.sequenza
    )
    if (
        punto_proiezione.tempo is not None
        and not terminata
        and punto_proiezione.tempo.total_seconds()
        >= configurazione.durata_secondi
        - configurazione.durata_oscuramento_secondi
    ):
        raise fastapi.HTTPException(
            status_code=409,
            detail="La gara è temporaneamente oscurata al pubblico",
        )


class GaraRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica minima di una gara."""

    id: int
    nome: str
    durata_secondi: int
    durata_crescita_secondi: int
    durata_oscuramento_secondi: int
    intervallo_incremento_punti_problema_secondi: int
    incremento_punti_problema_per_intervallo: int
    blocco_incremento_punti_problema_dopo_soluzioni_corrette: int | None
    incremento_punti_problema_per_risposta_errata: int
    blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette: (  # noqa: E501
        int | None
    )
    max_risposte_errate_per_squadra_per_incremento_punti_problema: int | None
    penalita_punti_squadra_per_risposta_errata: int
    bonus_punti_per_ordine_risposte_corrette: tuple[int, ...]
    bonus_punti_per_soluzione_completa: tuple[int, ...]
    criteri_spareggio: tuple[str, ...]
    punti_iniziali_squadra: int | None
    moltiplicatore_jolly: int
    criterio_assegnazione_premi: str | None

    model_config = pydantic.ConfigDict(from_attributes=True)


class GaraConPuntoRisposta(pydantic.BaseModel):
    """Configurazione della gara e punto autorevole della proiezione."""

    punto_corrente: mersenne_backend.api.punto_gara.PuntoCorrenteRisposta
    dati: GaraRisposta


class GaraIncrementaleRisposta(GaraConPuntoRisposta):
    """Configurazione completa e modifiche nella proiezione."""

    elementi_modificati: dict[
        str, list[mersenne_backend.api.punto_gara.ElementoModificatoRisposta]
    ]


class GaraCreazione(pydantic.BaseModel):
    """Dati necessari per creare una gara."""

    nome: str = pydantic.Field(min_length=1, max_length=200)
    durata_secondi: int = pydantic.Field(default=120 * 60, ge=0)
    durata_crescita_secondi: int = pydantic.Field(default=100 * 60, ge=0)
    durata_oscuramento_secondi: int = pydantic.Field(default=0, ge=0)
    intervallo_incremento_punti_problema_secondi: int = pydantic.Field(
        default=60, gt=0
    )
    incremento_punti_problema_per_intervallo: int = pydantic.Field(
        default=1, ge=0
    )
    blocco_incremento_punti_problema_dopo_soluzioni_corrette: int | None = (
        pydantic.Field(default=2, ge=1)
    )
    incremento_punti_problema_per_risposta_errata: int = pydantic.Field(
        default=2, ge=0
    )
    blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette: (  # noqa: E501
        int | None
    ) = pydantic.Field(default=1, ge=0)
    max_risposte_errate_per_squadra_per_incremento_punti_problema: (
        int | None
    ) = pydantic.Field(default=1, ge=0)
    penalita_punti_squadra_per_risposta_errata: int = pydantic.Field(
        default=10, ge=0
    )
    bonus_punti_per_ordine_risposte_corrette: tuple[int, ...] = (
        20,
        15,
        10,
        5,
        3,
    )
    bonus_punti_per_soluzione_completa: tuple[int, ...] = (50, 40, 30, 20, 10)
    criteri_spareggio: tuple[str, ...] = (
        "punteggio_jolly",
        "punteggi_problemi",
    )
    punti_iniziali_squadra: int | None = pydantic.Field(default=None, ge=0)
    moltiplicatore_jolly: int = pydantic.Field(default=2, ge=1)
    criterio_assegnazione_premi: str | None = None

    @pydantic.model_validator(mode="after")
    def verifica_durata_crescita(self) -> typing.Self:
        """Verifica che la crescita rientri nella durata della gara."""
        if self.durata_crescita_secondi > self.durata_secondi:
            raise ValueError(
                "La durata della crescita non può superare la durata della gara"
            )
        return self


class RevisioneGaraCreazione(pydantic.BaseModel):
    """Parametri da modificare in una gara."""

    durata_secondi: int | None = pydantic.Field(default=None, ge=0)
    durata_crescita_secondi: int | None = pydantic.Field(default=None, ge=0)
    durata_oscuramento_secondi: int | None = pydantic.Field(default=None, ge=0)
    intervallo_incremento_punti_problema_secondi: int | None = pydantic.Field(
        default=None, gt=0
    )
    incremento_punti_problema_per_intervallo: int | None = pydantic.Field(
        default=None, ge=0
    )
    blocco_incremento_punti_problema_dopo_soluzioni_corrette: int | None = (
        pydantic.Field(default=None, ge=1)
    )
    incremento_punti_problema_per_risposta_errata: int | None = pydantic.Field(
        default=None, ge=0
    )
    blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette: (  # noqa: E501
        int | None
    ) = pydantic.Field(default=None, ge=0)
    max_risposte_errate_per_squadra_per_incremento_punti_problema: (
        int | None
    ) = pydantic.Field(default=None, ge=0)
    penalita_punti_squadra_per_risposta_errata: int | None = pydantic.Field(
        default=None, ge=0
    )
    bonus_punti_per_ordine_risposte_corrette: tuple[int, ...] | None = None
    bonus_punti_per_soluzione_completa: tuple[int, ...] | None = None
    criteri_spareggio: tuple[str, ...] | None = None
    punti_iniziali_squadra: int | None = pydantic.Field(default=None, ge=0)
    moltiplicatore_jolly: int | None = pydantic.Field(default=None, ge=1)
    criterio_assegnazione_premi: str | None = None
    revisione_precedente_id: int | None = pydantic.Field(default=None, ge=1)

    @pydantic.model_validator(mode="after")
    def verifica_campi_modificati(self) -> typing.Self:
        """Richiede almeno un parametro esplicitamente presente."""
        if not self.model_fields_set - {"revisione_precedente_id"}:
            raise ValueError("La revisione deve modificare almeno un parametro")
        return self


class RevisioneGaraRisposta(pydantic.BaseModel):
    """Rappresentazione di una revisione dei parametri della gara."""

    id: int
    gara_id: int
    inseritore_id: int
    durata_secondi: int | None
    durata_crescita_secondi: int | None
    durata_oscuramento_secondi: int | None
    intervallo_incremento_punti_problema_secondi: int | None
    incremento_punti_problema_per_intervallo: int | None
    blocco_incremento_punti_problema_dopo_soluzioni_corrette: int | None
    incremento_punti_problema_per_risposta_errata: int | None
    blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette: (  # noqa: E501
        int | None
    )
    max_risposte_errate_per_squadra_per_incremento_punti_problema: int | None
    penalita_punti_squadra_per_risposta_errata: int | None
    bonus_punti_per_ordine_risposte_corrette: tuple[int, ...] | None
    bonus_punti_per_soluzione_completa: tuple[int, ...] | None
    criteri_spareggio: tuple[str, ...] | None
    punti_iniziali_squadra: int | None
    moltiplicatore_jolly: int | None
    criterio_assegnazione_premi: str | None
    campi_modificati: list[str]
    sequenza: int
    revisione_precedente_id: int | None
    avvenuto_il: pydantic.AwareDatetime

    model_config = pydantic.ConfigDict(from_attributes=True)


class StatoGaraRisposta(pydantic.BaseModel):
    """Stato temporale attualmente proiettato di una gara."""

    iniziata: bool
    iniziata_il: dt.datetime | None
    sospesa: bool
    terminata: bool
    terminata_il: dt.datetime | None


@router.get("/api/gare", response_model=list[GaraRisposta])
async def elenca_gare() -> list[GaraRisposta]:
    """Elenca le gare ordinate dalla più recente."""
    gare = await mersenne_backend.persistenza.gara.Gara.all().order_by("-id")
    risultati = []
    for gara in gare:
        punto_proiezione = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara.id, None
            )
        )
        configurazione = await mersenne_backend.persistenza.gara.proietta_gara(
            gara, punto_proiezione=punto_proiezione
        )
        risultati.append(
            GaraRisposta.model_validate(gara).model_copy(
                update={
                    "durata_secondi": configurazione.durata_secondi,
                    "durata_crescita_secondi": (
                        configurazione.durata_crescita_secondi
                    ),
                    "durata_oscuramento_secondi": (
                        configurazione.durata_oscuramento_secondi
                    ),
                    "intervallo_incremento_punti_problema_secondi": (
                        configurazione.intervallo_incremento_punti_problema_secondi
                    ),
                    "incremento_punti_problema_per_intervallo": (
                        configurazione.incremento_punti_problema_per_intervallo
                    ),
                    (
                        "blocco_incremento_punti_problema_dopo_"
                        "soluzioni_corrette"
                    ): (
                        configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette
                    ),
                    "incremento_punti_problema_per_risposta_errata": (
                        configurazione.incremento_punti_problema_per_risposta_errata
                    ),
                    (
                        "blocco_incremento_punti_problema_per_risposta_errata_"
                        "dopo_soluzioni_corrette"
                    ): (
                        configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
                    ),
                    "max_risposte_errate_per_squadra_per_"
                    "incremento_punti_problema": (
                        configurazione.max_risposte_errate_per_squadra_per_incremento_punti_problema
                    ),
                    "penalita_punti_squadra_per_risposta_errata": (
                        configurazione.penalita_punti_squadra_per_risposta_errata
                    ),
                    "bonus_punti_per_ordine_risposte_corrette": (
                        configurazione.bonus_punti_per_ordine_risposte_corrette
                    ),
                    "bonus_punti_per_soluzione_completa": (
                        configurazione.bonus_punti_per_soluzione_completa
                    ),
                    "criteri_spareggio": configurazione.criteri_spareggio,
                    "punti_iniziali_squadra": (
                        configurazione.punti_iniziali_squadra
                    ),
                    "moltiplicatore_jolly": configurazione.moltiplicatore_jolly,
                    "criterio_assegnazione_premi": (
                        configurazione.criterio_assegnazione_premi
                    ),
                }
            )
        )
    return risultati


@router.get("/api/gare/assegnate", response_model=list[GaraRisposta])
async def elenca_gare_assegnate(
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.utente_autenticato),
    ],
) -> list[GaraRisposta]:
    """Elenca le gare assegnate all'utente autenticato."""
    if (
        utente.ruolo
        == mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
    ):
        gare = await mersenne_backend.persistenza.gara.Gara.all().order_by(
            "-id"
        )
    else:
        gare = await mersenne_backend.persistenza.gara.Gara.filter(
            inseritori=utente
        ).order_by("-id")
    risultati = []
    for gara in gare:
        punto_proiezione = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara.id, None
            )
        )
        configurazione = await mersenne_backend.persistenza.gara.proietta_gara(
            gara, punto_proiezione=punto_proiezione
        )
        risultati.append(
            GaraRisposta.model_validate(gara).model_copy(
                update={
                    "durata_secondi": configurazione.durata_secondi,
                    "durata_crescita_secondi": (
                        configurazione.durata_crescita_secondi
                    ),
                    "durata_oscuramento_secondi": (
                        configurazione.durata_oscuramento_secondi
                    ),
                    "intervallo_incremento_punti_problema_secondi": (
                        configurazione.intervallo_incremento_punti_problema_secondi
                    ),
                    "incremento_punti_problema_per_intervallo": (
                        configurazione.incremento_punti_problema_per_intervallo
                    ),
                    (
                        "blocco_incremento_punti_problema_dopo_"
                        "soluzioni_corrette"
                    ): (
                        configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette
                    ),
                    "incremento_punti_problema_per_risposta_errata": (
                        configurazione.incremento_punti_problema_per_risposta_errata
                    ),
                    (
                        "blocco_incremento_punti_problema_per_risposta_errata_"
                        "dopo_soluzioni_corrette"
                    ): (
                        configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
                    ),
                    "max_risposte_errate_per_squadra_per_"
                    "incremento_punti_problema": (
                        configurazione.max_risposte_errate_per_squadra_per_incremento_punti_problema
                    ),
                    "penalita_punti_squadra_per_risposta_errata": (
                        configurazione.penalita_punti_squadra_per_risposta_errata
                    ),
                    "bonus_punti_per_ordine_risposte_corrette": (
                        configurazione.bonus_punti_per_ordine_risposte_corrette
                    ),
                    "bonus_punti_per_soluzione_completa": (
                        configurazione.bonus_punti_per_soluzione_completa
                    ),
                    "criteri_spareggio": configurazione.criteri_spareggio,
                    "punti_iniziali_squadra": (
                        configurazione.punti_iniziali_squadra
                    ),
                    "moltiplicatore_jolly": configurazione.moltiplicatore_jolly,
                    "criterio_assegnazione_premi": (
                        configurazione.criterio_assegnazione_premi
                    ),
                }
            )
        )
    return risultati


async def _leggi_gara(
    gara_id: int,
    utente: mersenne_backend.persistenza.utente.Utente | None,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> GaraRisposta:
    """Legge una gara con la configurazione effettiva corrente."""
    gara = await mersenne_backend.persistenza.gara.Gara.get_or_none(id=gara_id)
    if gara is None:
        raise fastapi.HTTPException(status_code=404, detail="Gara inesistente")
    await _verifica_oscuramento_pubblico(gara_id, utente, punto_proiezione)
    configurazione = await mersenne_backend.persistenza.gara.proietta_gara(
        gara, punto_proiezione=punto_proiezione
    )
    return GaraRisposta.model_validate(gara).model_copy(
        update={
            "durata_secondi": configurazione.durata_secondi,
            "durata_crescita_secondi": configurazione.durata_crescita_secondi,
            "durata_oscuramento_secondi": (
                configurazione.durata_oscuramento_secondi
            ),
            "intervallo_incremento_punti_problema_secondi": (
                configurazione.intervallo_incremento_punti_problema_secondi
            ),
            "incremento_punti_problema_per_intervallo": (
                configurazione.incremento_punti_problema_per_intervallo
            ),
            ("blocco_incremento_punti_problema_dopo_soluzioni_corrette"): (
                configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette
            ),
            "incremento_punti_problema_per_risposta_errata": (
                configurazione.incremento_punti_problema_per_risposta_errata
            ),
            (
                "blocco_incremento_punti_problema_per_risposta_errata_"
                "dopo_soluzioni_corrette"
            ): (
                configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
            ),
            "max_risposte_errate_per_squadra_per_incremento_punti_problema": (
                configurazione.max_risposte_errate_per_squadra_per_incremento_punti_problema
            ),
            "penalita_punti_squadra_per_risposta_errata": (
                configurazione.penalita_punti_squadra_per_risposta_errata
            ),
            "bonus_punti_per_ordine_risposte_corrette": (
                configurazione.bonus_punti_per_ordine_risposte_corrette
            ),
            "bonus_punti_per_soluzione_completa": (
                configurazione.bonus_punti_per_soluzione_completa
            ),
            "criteri_spareggio": configurazione.criteri_spareggio,
            "punti_iniziali_squadra": configurazione.punti_iniziali_squadra,
            "moltiplicatore_jolly": configurazione.moltiplicatore_jolly,
            "criterio_assegnazione_premi": (
                configurazione.criterio_assegnazione_premi
            ),
        }
    )


@router.get("/api/gare/{gara_id}", response_model=GaraConPuntoRisposta)
async def leggi_gara(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> GaraConPuntoRisposta:
    """Legge una gara con la configurazione effettiva corrente."""
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    return GaraConPuntoRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza, tempo=punto_proiezione.tempo
        ),
        dati=await _leggi_gara(gara_id, utente, punto_proiezione),
    )


@router.post(
    "/api/gare/{gara_id}/incrementale", response_model=GaraIncrementaleRisposta
)
async def leggi_gara_incrementale(
    gara_id: int,
    richiesta: mersenne_backend.api.punto_gara.RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> GaraIncrementaleRisposta:
    """Legge una gara a un punto richiesto."""
    punto_finale = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara_id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=richiesta.punto_finale.sequenza,
            tempo=richiesta.punto_finale.tempo,
        ),
    )
    dati = await _leggi_gara(gara_id, utente, punto_finale)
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
        dati_iniziali = await _leggi_gara(gara_id, utente, punto_iniziale)
        elementi_modificati["dati"] = (
            mersenne_backend.api.punto_gara.costruisci_elementi_modificati(
                [dati],
                [dati_iniziali],
                lambda elemento: {"gara_id": elemento.id},
            )
        )
    return GaraIncrementaleRisposta(
        punto_corrente=mersenne_backend.api.punto_gara.PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza, tempo=punto_finale.tempo
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


@router.post("/api/gare", response_model=GaraRisposta, status_code=201)
async def crea_gara(
    dati: GaraCreazione,
    _amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> GaraRisposta:
    """Crea una gara con i parametri iniziali indicati."""
    async with tortoise.transactions.in_transaction() as connessione:
        id_inseritori = await (
            mersenne_backend.persistenza.assegnazione_inseritori.id_inseritori_attivi
        )(connessione)
        await (
            mersenne_backend.api.utente.verifica_amministratore_in_transazione
        )(sessione, connessione, id_utenti_aggiuntivi_da_bloccare=id_inseritori)
        gara = await mersenne_backend.persistenza.gara.Gara.create(
            using_db=connessione,
            nome=dati.nome,
            durata_secondi=dati.durata_secondi,
            durata_crescita_secondi=dati.durata_crescita_secondi,
            durata_oscuramento_secondi=dati.durata_oscuramento_secondi,
            intervallo_incremento_punti_problema_secondi=(
                dati.intervallo_incremento_punti_problema_secondi
            ),
            incremento_punti_problema_per_intervallo=(
                dati.incremento_punti_problema_per_intervallo
            ),
            blocco_incremento_punti_problema_dopo_soluzioni_corrette=(
                dati.blocco_incremento_punti_problema_dopo_soluzioni_corrette
            ),
            blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=(
                dati.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
            ),
            max_risposte_errate_per_squadra_per_incremento_punti_problema=(
                dati.max_risposte_errate_per_squadra_per_incremento_punti_problema
            ),
            incremento_punti_problema_per_risposta_errata=(
                dati.incremento_punti_problema_per_risposta_errata
            ),
            penalita_punti_squadra_per_risposta_errata=(
                dati.penalita_punti_squadra_per_risposta_errata
            ),
            bonus_punti_per_ordine_risposte_corrette=(
                list(dati.bonus_punti_per_ordine_risposte_corrette)
            ),
            bonus_punti_per_soluzione_completa=(
                list(dati.bonus_punti_per_soluzione_completa)
            ),
            criteri_spareggio=list(dati.criteri_spareggio),
            punti_iniziali_squadra=dati.punti_iniziali_squadra,
            moltiplicatore_jolly=dati.moltiplicatore_jolly,
            criterio_assegnazione_premi=dati.criterio_assegnazione_premi,
        )
        await (
            mersenne_backend.persistenza.assegnazione_inseritori.inizializza_assegnazioni_inseritori
        )(gara, gara, connessione, id_inseritori)
    return GaraRisposta.model_validate(gara)


@router.post(
    "/api/gare/{gara_id}/revisioni-parametri",
    response_model=RevisioneGaraRisposta,
    status_code=201,
)
async def revisiona_parametri_gara(
    gara_id: int,
    dati: RevisioneGaraCreazione,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> RevisioneGaraRisposta:
    """Registra parametri nuovi senza sovrascrivere la storia della gara."""
    campi_modificati = tuple(
        sorted(dati.model_fields_set - {"revisione_precedente_id"})
    )
    valori = dati.model_dump(
        exclude={"revisione_precedente_id"}, exclude_unset=True
    )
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
        ultima_revisione = await (
            mersenne_backend.persistenza.gara.RevisioneGara.filter(
                gara_id=gara_id
            )
            .using_db(connessione)
            .order_by("-sequenza")
            .first()
        )
        riferimento_esplicito = (
            "revisione_precedente_id" in dati.model_fields_set
        )
        if ultima_revisione is None:
            if (
                riferimento_esplicito
                and dati.revisione_precedente_id is not None
            ):
                raise fastapi.HTTPException(
                    status_code=404,
                    detail="La revisione precedente non appartiene alla gara",
                )
            revisione_precedente_id = None
        else:
            if riferimento_esplicito and dati.revisione_precedente_id is None:
                raise fastapi.HTTPException(
                    status_code=422,
                    detail=(
                        "Una nuova revisione deve seguire l'ultima revisione"
                    ),
                )
            if (
                riferimento_esplicito
                and dati.revisione_precedente_id != ultima_revisione.id
            ):
                precedente = await (
                    mersenne_backend.persistenza.gara.RevisioneGara.filter(
                        id=dati.revisione_precedente_id, gara_id=gara_id
                    )
                    .using_db(connessione)
                    .get_or_none()
                )
                if precedente is None:
                    raise fastapi.HTTPException(
                        status_code=404,
                        detail=(
                            "La revisione precedente non appartiene alla gara"
                        ),
                    )
                raise fastapi.HTTPException(
                    status_code=422,
                    detail=(
                        "La revisione precedente non è l'ultima della catena"
                    ),
                )
            revisione_precedente_id = ultima_revisione.id
        configurazione_effettiva = (
            await mersenne_backend.persistenza.gara.proietta_gara(
                gara,
                mersenne_backend.persistenza.punto_gara.PuntoGara(
                    sequenza=None, tempo=None
                ),
            )
        )
        valori_configurazione = dataclasses.asdict(configurazione_effettiva)
        valori_configurazione.update(valori)
        try:
            mersenne_backend.dominio.gara.Gara(**valori_configurazione)
        except (TypeError, ValueError) as errore:
            raise fastapi.HTTPException(
                status_code=422, detail=str(errore)
            ) from errore
        revisione = await (
            mersenne_backend.persistenza.gara.RevisioneGara
        ).registra(
            using_db=connessione,
            gara_id=gara_id,
            inseritore_id=amministratore.id,
            revisione_precedente_id=revisione_precedente_id,
            campi_modificati=campi_modificati,
            **valori,
        )
    return RevisioneGaraRisposta.model_validate(revisione)


@router.get(
    "/api/gare/{gara_id}/revisioni-parametri",
    response_model=list[RevisioneGaraRisposta],
)
async def elenca_revisioni_parametri_gara(
    gara_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
) -> list[RevisioneGaraRisposta]:
    """Elenca la cronologia dei parametri della gara per gli amministratori."""
    del amministratore
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    revisioni = await (
        (mersenne_backend.persistenza.gara.RevisioneGara)
        .filter(gara_id=gara_id)
        .order_by("sequenza")
    )
    return [
        RevisioneGaraRisposta.model_validate(revisione)
        for revisione in revisioni
    ]


@router.put("/api/gare/{gara_id}/inseritori/{nome_utente}", status_code=204)
async def assegna_inseritore(
    gara_id: int,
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
    """Assegna un inseritore a una gara in modo idempotente."""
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
        inseritore_individuato = await (
            mersenne_backend.persistenza.utente.Utente.filter(
                nome_utente=nome_utente
            )
            .using_db(connessione)
            .get_or_none()
        )
        if inseritore_individuato is None:
            raise fastapi.HTTPException(
                status_code=404, detail="Inseritore non trovato"
            )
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
            raise fastapi.HTTPException(
                status_code=404, detail="Inseritore non trovato"
            )
        await (
            mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
        )(gara, inseritore, "aggiungi", connessione)


@router.get(
    "/api/gare/{gara_id}/inseritori",
    response_model=list[mersenne_backend.api.utente.UtenteRisposta],
)
async def elenca_inseritori_gara(
    gara_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
) -> list[mersenne_backend.api.utente.UtenteRisposta]:
    """Elenca le assegnazioni alla gara, incluse quelle non attive."""
    del amministratore
    gara = await mersenne_backend.persistenza.gara.Gara.filter(
        id=gara_id
    ).get_or_none()
    if gara is None:
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    inseritori = await gara.inseritori.all().order_by("nome_utente")
    return [
        mersenne_backend.api.utente.rappresenta_utente(
            inseritore, amministratore=True
        )
        for inseritore in inseritori
    ]


@router.delete("/api/gare/{gara_id}/inseritori/{nome_utente}", status_code=204)
async def rimuovi_inseritore(
    gara_id: int,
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
    """Rimuove un inseritore da una gara in modo idempotente."""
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
            )(gara, inseritore, "rimuovi", connessione)


@router.delete("/api/gare/{gara_id}", status_code=204)
async def elimina_gara(
    gara_id: int,
    _amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> None:
    """Cancella definitivamente una gara e tutti i dati associati."""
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
        await gara.delete(using_db=connessione)


@router.get("/api/gare/{gara_id}/stato", response_model=StatoGaraRisposta)
async def leggi_stato_gara(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(
            mersenne_backend.api.utente.utente_autenticato_se_presente
        ),
    ],
) -> StatoGaraRisposta:
    """Legge lo stato temporale corrente della gara."""
    await _verifica_oscuramento_pubblico(
        gara_id,
        utente,
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara_id, None
        ),
    )
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara inesistente")
    cronologia = await mersenne_backend.persistenza.tempo.cronologia_dominio(
        gara_id
    )
    termine = (
        await mersenne_backend.persistenza.tempo.StatoGara.filter(
            gara_id=gara_id,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
        )
        .order_by("-sequenza")
        .first()
    )
    return StatoGaraRisposta(
        iniziata=cronologia.inizio is not None,
        iniziata_il=cronologia.inizio,
        sospesa=(
            bool(cronologia.sospensioni)
            and cronologia.sospensioni[-1].fine is None
        ),
        terminata=termine is not None,
        terminata_il=None if termine is None else termine.avvenuto_il,
    )


@router.post("/api/gare/{gara_id}/inizia", status_code=204)
async def inizia_gara(
    gara_id: int,
    _amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> None:
    """Registra l'istante di inizio di una gara non ancora iniziata."""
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
        if await mersenne_backend.persistenza.tempo.gara_iniziata(gara_id):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara è già iniziata"
            )
        await mersenne_backend.persistenza.tempo.StatoGara.registra(
            using_db=connessione,
            gara_id=gara_id,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        )


@router.post("/api/gare/{gara_id}/sospendi", status_code=204)
async def sospendi_gara(
    gara_id: int,
    _amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> None:
    """Apre una sospensione per una gara in corso."""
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
        if not (
            await mersenne_backend.persistenza.tempo.gara_iniziata(gara_id)
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara non è iniziata"
            )
        if await mersenne_backend.persistenza.tempo.gara_sospesa(gara_id):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara è già sospesa"
            )
        await mersenne_backend.persistenza.tempo.StatoGara.registra(
            using_db=connessione,
            gara_id=gara_id,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.SOSPENSIONE,
        )


@router.post("/api/gare/{gara_id}/riprendi", status_code=204)
async def riprendi_gara(
    gara_id: int,
    _amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> None:
    """Chiude la sospensione aperta dell'ultima gara."""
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
        if not (await mersenne_backend.persistenza.tempo.gara_sospesa(gara_id)):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara non è sospesa"
            )
        await mersenne_backend.persistenza.tempo.StatoGara.registra(
            using_db=connessione,
            gara_id=gara_id,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.RIPRESA,
        )


@router.post("/api/gare/{gara_id}/fine-inserimenti-jolly", status_code=204)
async def termina_inserimenti_jolly(
    gara_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> None:
    """Assegna i jolly mancanti e chiude gli inserimenti atomicamente."""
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
        if await mersenne_backend.persistenza.tempo.StatoGara.filter(
            gara_id=gara_id,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
        ).exists():
            raise fastapi.HTTPException(
                status_code=409,
                detail="Gli inserimenti dei jolly sono già terminati",
            )
        punto_proiezione = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara_id,
                mersenne_backend.dominio.punto_gara.PuntoGara(),
                connessione=connessione,
            )
        )
        problemi = await (
            mersenne_backend.persistenza.problema.proietta_problemi(
                gara_id, punto_proiezione, connessione=connessione
            )
        )
        squadre = await mersenne_backend.persistenza.squadra.proietta_squadre(
            gara_id, punto_proiezione, connessione=connessione
        )
        jolly_effettivi = await (
            mersenne_backend.persistenza.jolly.proietta_jolly(
                gara_id, punto_proiezione, connessione=connessione
            )
        )
        squadre_assegnate = {jolly.squadra_id for jolly in jolly_effettivi}
        squadre_mancanti = sorted(
            (
                squadra
                for squadra in squadre
                if squadra.id not in squadre_assegnate
            ),
            key=lambda squadra: (squadra.num, squadra.id),
        )
        if squadre_mancanti and not problemi:
            raise fastapi.HTTPException(
                status_code=409,
                detail=(
                    "Non è possibile assegnare i jolly d'ufficio: "
                    "la gara non contiene problemi"
                ),
            )
        avvenuto_il_jolly = dt.datetime.now(dt.UTC)
        tempo_gara = None
        if squadre_mancanti:
            tempo_gara = mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
                await mersenne_backend.persistenza.tempo.cronologia_dominio(
                    gara_id, connessione=connessione
                ),
                avvenuto_il_jolly,
            )
            if tempo_gara is None:
                raise fastapi.HTTPException(
                    status_code=409,
                    detail=(
                        "Non è possibile assegnare i jolly d'ufficio "
                        "prima dell'inizio della gara"
                    ),
                )
            primo_problema = problemi[0]
            for squadra in squadre_mancanti:
                await mersenne_backend.persistenza.jolly.Jolly.registra(
                    using_db=connessione,
                    gara_id=gara_id,
                    squadra_id=squadra.id,
                    problema_id=primo_problema.id,
                    inseritore_id=amministratore.id,
                )
        await mersenne_backend.persistenza.tempo.StatoGara.registra(
            using_db=connessione,
            gara_id=gara_id,
            amministratore_id=amministratore.id,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
        )


@router.post("/api/gare/{gara_id}/termina", status_code=204)
async def termina_gara(
    gara_id: int,
    _amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> None:
    """Registra la chiusura definitiva della gara."""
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
        if await mersenne_backend.persistenza.tempo.gara_terminata(gara_id):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara è già terminata"
            )
        await mersenne_backend.persistenza.tempo.StatoGara.registra(
            using_db=connessione,
            gara_id=gara_id,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
        )


@router.post("/api/gare/{gara_id}/reset", status_code=204)
async def reset_gara(
    gara_id: int,
    _amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(mersenne_backend.api.utente.amministratore_autenticato),
    ],
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(mersenne_backend.api.utente.sessione_autenticata),
    ],
) -> None:
    """Cancella gli eventi e lo stato temporale di una gara."""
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
        await mersenne_backend.persistenza.identita.resetta_gara(gara_id)


# Modelli e API problemi.
