# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Punto di ingresso dell'applicazione FastAPI per il backend di mersenne."""

import contextlib
import datetime as dt
import importlib.metadata
import typing

import fastapi
import fastapi.security
import pydantic
import tortoise.transactions

import mersenne_backend.config.impostazioni
import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.problema
import mersenne_backend.dominio.punteggio
import mersenne_backend.dominio.tempo
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.database
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punteggio
import mersenne_backend.persistenza.revisione_bonus_manuale
import mersenne_backend.persistenza.revisione_consegna
import mersenne_backend.persistenza.revisione_gara
import mersenne_backend.persistenza.revisione_jolly
import mersenne_backend.persistenza.revisione_problema
import mersenne_backend.persistenza.revisione_squadra
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.stato_gara
import mersenne_backend.persistenza.utente

metadata = importlib.metadata.metadata("mersenne-backend")
impostazioni = mersenne_backend.config.impostazioni.Impostazioni()


@contextlib.asynccontextmanager
async def ciclo_di_vita(
    app: fastapi.FastAPI,
) -> typing.AsyncIterator[None]:
    """Gestisce l'apertura e la chiusura del database."""
    del app
    await mersenne_backend.persistenza.database.inizializza_database(
        impostazioni.url_database
    )
    await mersenne_backend.persistenza.utente.crea_amministratore_se_mancante(
        impostazioni.ADMIN_PASSWORD
    )
    try:
        yield
    finally:
        await mersenne_backend.persistenza.database.chiudi_database()


app = fastapi.FastAPI(
    title=metadata["Name"],
    description=metadata["Summary"],
    version=metadata["Version"],
    lifespan=ciclo_di_vita,
)

sicurezza_bearer = fastapi.security.HTTPBearer(auto_error=False)


async def utente_autenticato(
    credenziali: typing.Annotated[
        fastapi.security.HTTPAuthorizationCredentials | None,
        fastapi.Depends(sicurezza_bearer),
    ],
) -> mersenne_backend.persistenza.utente.Utente:
    """Restituisce l'utente autenticato dal token bearer."""
    if credenziali is None or credenziali.scheme.lower() != "bearer":
        raise fastapi.HTTPException(
            status_code=401,
            detail="Autenticazione richiesta",
            headers={"WWW-Authenticate": "Bearer"},
        )
    nome_utente = mersenne_backend.persistenza.utente.verifica_token(
        credenziali.credentials,
        impostazioni.ADMIN_PASSWORD,
    )
    if nome_utente is None:
        raise fastapi.HTTPException(
            status_code=401,
            detail="Token non valido o scaduto",
            headers={"WWW-Authenticate": "Bearer"},
        )
    utente = await mersenne_backend.persistenza.utente.Utente.get_or_none(
        nome_utente=nome_utente
    )
    if utente is None:
        raise fastapi.HTTPException(
            status_code=401,
            detail="Utente non trovato",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return utente


async def utente_autenticato_se_presente(
    credenziali: typing.Annotated[
        fastapi.security.HTTPAuthorizationCredentials | None,
        fastapi.Depends(sicurezza_bearer),
    ],
) -> mersenne_backend.persistenza.utente.Utente | None:
    """Restituisce l'utente autenticato, se il token è presente."""
    if credenziali is None:
        return None
    return await utente_autenticato(credenziali)


async def amministratore_autenticato(
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(utente_autenticato),
    ],
) -> mersenne_backend.persistenza.utente.Utente:
    """Richiede che l'utente autenticato sia amministratore."""
    if (
        utente.ruolo
        != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
    ):
        raise fastapi.HTTPException(
            status_code=403,
            detail="Sono necessari i privilegi di amministratore",
        )
    return utente


class GaraCreazione(pydantic.BaseModel):
    """Dati necessari per creare una gara."""

    nome: str = pydantic.Field(min_length=1, max_length=200)
    durata_secondi: int = pydantic.Field(default=120 * 60, ge=0)
    durata_crescita_secondi: int = pydantic.Field(default=100 * 60, ge=0)
    durata_oscuramento_secondi: int = pydantic.Field(default=0, ge=0)
    incremento_punti_problema_per_minuto: int = pydantic.Field(default=1, ge=0)
    deriva: int | None = pydantic.Field(default=2, ge=1)
    deriva_errate: int | None = pydantic.Field(default=0, ge=0)
    incremento_punti_problema_per_risposta_errata: int = pydantic.Field(
        default=2, ge=0
    )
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
    bonus_punti_per_soluzione_completa: tuple[int, ...] = (
        50,
        40,
        30,
        20,
        10,
    )
    criteri_spareggio: tuple[str, ...] = (
        "punteggio_jolly",
        "punteggi_problemi",
        "numero_squadra",
    )
    punti_iniziali_squadra: int | None = pydantic.Field(default=None, ge=0)
    moltiplicatore_jolly: int = pydantic.Field(default=2, ge=1)
    criterio_assegnazione_premi: str | None = None

    @pydantic.model_validator(mode="after")
    def verifica_durata_crescita(self) -> "GaraCreazione":
        """Verifica che la crescita rientri nella durata della gara."""
        if self.durata_crescita_secondi > self.durata_secondi:
            raise ValueError(
                "La durata della crescita non può superare la durata della gara"
            )
        return self


class GaraRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica minima di una gara."""

    id: int
    nome: str
    durata_secondi: int
    durata_crescita_secondi: int
    durata_oscuramento_secondi: int
    incremento_punti_problema_per_minuto: int
    deriva: int | None
    deriva_errate: int | None
    incremento_punti_problema_per_risposta_errata: int
    penalita_punti_squadra_per_risposta_errata: int
    bonus_punti_per_ordine_risposte_corrette: tuple[int, ...]
    bonus_punti_per_soluzione_completa: tuple[int, ...]
    criteri_spareggio: tuple[str, ...]
    punti_iniziali_squadra: int | None
    moltiplicatore_jolly: int
    criterio_assegnazione_premi: str | None

    model_config = pydantic.ConfigDict(from_attributes=True)


class StatoGaraRisposta(pydantic.BaseModel):
    """Stato temporale attualmente proiettato di una gara."""

    iniziata: bool
    iniziata_il: dt.datetime | None
    sospesa: bool
    terminata: bool
    terminata_il: dt.datetime | None


class RevisioneParametriGaraCreazione(pydantic.BaseModel):
    """Parametri da modificare in una gara."""

    durata_secondi: int | None = pydantic.Field(default=None, ge=0)
    durata_crescita_secondi: int | None = pydantic.Field(default=None, ge=0)
    durata_oscuramento_secondi: int | None = pydantic.Field(default=None, ge=0)
    incremento_punti_problema_per_minuto: int | None = pydantic.Field(
        default=None, ge=0
    )
    deriva: int | None = pydantic.Field(default=None, ge=1)
    deriva_errate: int | None = pydantic.Field(default=None, ge=0)
    incremento_punti_problema_per_risposta_errata: int | None = pydantic.Field(
        default=None, ge=0
    )
    penalita_punti_squadra_per_risposta_errata: int | None = pydantic.Field(
        default=None, ge=0
    )
    bonus_punti_per_ordine_risposte_corrette: tuple[int, ...] | None = None
    bonus_punti_per_soluzione_completa: tuple[int, ...] | None = None
    criteri_spareggio: tuple[str, ...] | None = None
    punti_iniziali_squadra: int | None = pydantic.Field(default=None, ge=0)
    moltiplicatore_jolly: int | None = pydantic.Field(default=None, ge=1)
    criterio_assegnazione_premi: str | None = None
    sostituisce_id: int | None = pydantic.Field(default=None, ge=1)

    @pydantic.model_validator(mode="after")
    def verifica_campi_modificati(
        self,
    ) -> "RevisioneParametriGaraCreazione":
        """Richiede almeno un parametro esplicitamente presente."""
        if not self.model_fields_set - {"sostituisce_id"}:
            raise ValueError("La revisione deve modificare almeno un parametro")
        return self


class RevisioneParametriGaraRisposta(pydantic.BaseModel):
    """Rappresentazione di una revisione dei parametri della gara."""

    id: int
    gara_id: int
    inseritore_id: int
    durata_secondi: int | None
    durata_crescita_secondi: int | None
    durata_oscuramento_secondi: int | None
    incremento_punti_problema_per_minuto: int | None
    deriva: int | None
    deriva_errate: int | None
    incremento_punti_problema_per_risposta_errata: int | None
    penalita_punti_squadra_per_risposta_errata: int | None
    bonus_punti_per_ordine_risposte_corrette: tuple[int, ...] | None
    bonus_punti_per_soluzione_completa: tuple[int, ...] | None
    criteri_spareggio: tuple[str, ...] | None
    punti_iniziali_squadra: int | None
    moltiplicatore_jolly: int | None
    criterio_assegnazione_premi: str | None
    campi_modificati: list[str]
    sequenza: int
    sostituisce_id: int | None
    creata_il: typing.Any

    model_config = pydantic.ConfigDict(from_attributes=True)


class ProblemaCreazione(pydantic.BaseModel):
    """Dati necessari per creare un problema."""

    nome: str = pydantic.Field(min_length=1, max_length=200)
    risposta_corretta: int = pydantic.Field(ge=0, le=9999)
    valore_iniziale: int = pydantic.Field(default=20, ge=0)


class ProblemaRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica di un problema."""

    id: int
    gara_id: int
    num: int
    nome: str
    valore_iniziale: int

    model_config = pydantic.ConfigDict(from_attributes=True)


class RevisioneParametriProblemaCreazione(pydantic.BaseModel):
    """Parametri da modificare in un problema."""

    num: int | None = pydantic.Field(default=None, ge=1)
    nome: str | None = pydantic.Field(
        default=None,
        min_length=1,
        max_length=200,
    )
    risposta_corretta: int | None = pydantic.Field(default=None, ge=0, le=9999)
    valore_iniziale: int | None = pydantic.Field(default=None, ge=0)
    sostituisce_id: int | None = pydantic.Field(default=None, ge=1)


class RevisioneParametriProblemaRisposta(pydantic.BaseModel):
    """Rappresentazione di una revisione dei parametri del problema."""

    id: int
    gara_id: int
    problema_id: int
    inseritore_id: int
    num: int | None
    nome: str | None
    risposta_corretta: int | None
    valore_iniziale: int | None
    sequenza: int
    sostituisce_id: int | None
    creata_il: typing.Any

    model_config = pydantic.ConfigDict(from_attributes=True)


class SquadraCreazione(pydantic.BaseModel):
    """Dati necessari per creare una squadra."""

    num: int = pydantic.Field(ge=1)
    nome: str = pydantic.Field(min_length=1, max_length=200)
    ospite: bool = False


class RevisioneParametriSquadraCreazione(pydantic.BaseModel):
    """Parametri amministrativi da modificare in una squadra."""

    num: int | None = pydantic.Field(default=None, ge=1)
    nome: str | None = pydantic.Field(
        default=None, min_length=1, max_length=200
    )
    ospite: bool | None = None

    @pydantic.model_validator(mode="after")
    def verifica_campo_modificato(
        self,
    ) -> "RevisioneParametriSquadraCreazione":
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


class RevisioneParametriSquadraRisposta(pydantic.BaseModel):
    """Rappresentazione di una revisione dei parametri della squadra."""

    id: int
    gara_id: int
    squadra_id: int
    amministratore_id: int
    num: int | None
    nome: str | None
    ospite: bool | None
    sequenza: int
    sostituisce_id: int | None
    creata_il: typing.Any

    model_config = pydantic.ConfigDict(from_attributes=True)


class SquadraRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica di una squadra."""

    id: int
    num: int
    nome: str
    ospite: bool

    model_config = pydantic.ConfigDict(from_attributes=True)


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
    creato_il: typing.Any

    model_config = pydantic.ConfigDict(from_attributes=True)


class RevisioneBonusManualeCreazione(pydantic.BaseModel):
    """Dati necessari per modificare un bonus manuale."""

    punti: int
    tempo_gara_millisecondi: int | None = pydantic.Field(default=None, ge=0)


class RevisioneBonusManualeRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica di una revisione di bonus manuale."""

    id: int
    gara_id: int
    bonus_id: int
    inseritore_id: int | None
    tipo: mersenne_backend.persistenza.revisione_bonus_manuale.TipoRevisioneBonusManuale  # noqa: E501
    punti: int | None
    tempo_gara: dt.timedelta | None
    sequenza: int
    creata_il: typing.Any


class RevisioneJollyCreazione(pydantic.BaseModel):
    """Dati necessari per modificare un jolly."""

    problema_id: int = pydantic.Field(ge=1)
    tempo_gara_millisecondi: int | None = pydantic.Field(default=None, ge=0)


class RevisioneJollyRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica di una revisione del jolly."""

    id: int
    gara_id: int
    jolly_id: int
    inseritore_id: int | None
    tipo: mersenne_backend.persistenza.revisione_jolly.TipoRevisioneJolly
    problema_id: int
    tempo_gara: dt.timedelta
    sequenza: int
    creata_il: typing.Any


class RevisioneConsegnaCreazione(pydantic.BaseModel):
    """Dati necessari per registrare una revisione di una consegna."""

    tipo: mersenne_backend.persistenza.revisione_consegna.TipoRevisioneConsegna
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
    tipo: mersenne_backend.persistenza.revisione_consegna.TipoRevisioneConsegna
    risposta_consegnata: int | None
    corretta: bool | None
    sequenza: int
    tempo_gara_millisecondi: int | None
    creata_il: typing.Any

    model_config = pydantic.ConfigDict(from_attributes=True)


class ContatoriSquadraRisposta(pydantic.BaseModel):
    """Contatori di una squadra per un problema."""

    risposte_corrette: int
    risposte_errate: int
    punti_problema: int
    penalita_punti_per_risposte_errate: int
    sequenza_prima_risposta_corretta: int | None
    bonus_punti_per_ordine_risposte_corrette: int
    ha_jolly: bool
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
    ha_jolly: bool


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


class LoginDati(pydantic.BaseModel):
    """Credenziali per ottenere un token di accesso."""

    nome_utente: str = pydantic.Field(min_length=1)
    password: str = pydantic.Field(min_length=1)


class TokenRisposta(pydantic.BaseModel):
    """Token restituito dopo un'autenticazione riuscita."""

    access_token: str
    token_type: str = "bearer"


class UtenteCreazione(pydantic.BaseModel):
    """Dati necessari per creare un utente."""

    nome_utente: str = pydantic.Field(min_length=1, max_length=150)
    password: str = pydantic.Field(min_length=1)
    ruolo: mersenne_backend.persistenza.utente.RuoloUtente = (
        mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE
    )


class UtenteRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica di un utente."""

    id: int
    nome_utente: str
    ruolo: mersenne_backend.persistenza.utente.RuoloUtente

    model_config = pydantic.ConfigDict(from_attributes=True)


@app.post("/api/autenticazione/login", response_model=TokenRisposta)
async def login(dati: LoginDati) -> TokenRisposta:
    """Autentica un utente e restituisce un token bearer firmato."""
    utente = await mersenne_backend.persistenza.utente.Utente.get_or_none(
        nome_utente=dati.nome_utente
    )
    if utente is None:
        raise fastapi.HTTPException(
            status_code=401,
            detail="Credenziali non valide",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not mersenne_backend.persistenza.utente.verifica_password(
        utente.hash_password, dati.password
    ):
        raise fastapi.HTTPException(
            status_code=401,
            detail="Credenziali non valide",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = mersenne_backend.persistenza.utente.crea_token(
        utente.nome_utente,
        impostazioni.ADMIN_PASSWORD,
        durata_secondi=3600,
    )
    return TokenRisposta(access_token=token)


@app.post("/api/utenti", response_model=UtenteRisposta, status_code=201)
async def crea_utente(
    dati: UtenteCreazione,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> UtenteRisposta:
    """Crea un utente, con ruolo scelto dall'amministratore."""
    del amministratore
    if await mersenne_backend.persistenza.utente.Utente.exists(
        nome_utente=dati.nome_utente
    ):
        raise fastapi.HTTPException(
            status_code=409,
            detail="Il nome utente è già in uso",
        )
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente=dati.nome_utente,
        hash_password=mersenne_backend.persistenza.utente.crea_hash_password(
            dati.password
        ),
        ruolo=dati.ruolo,
    )
    return UtenteRisposta.model_validate(utente)


@app.get("/api/gare", response_model=list[GaraRisposta])
async def elenca_gare() -> list[GaraRisposta]:
    """Elenca le gare ordinate dalla più recente."""
    gare = await mersenne_backend.persistenza.gara.Gara.all().order_by("-id")
    risultati = []
    for gara in gare:
        parametri = await (
            mersenne_backend.persistenza.revisione_gara.parametri_effettivi(
                gara
            )
        )
        risultati.append(
            GaraRisposta.model_validate(gara).model_copy(
                update={
                    "durata_secondi": parametri.durata_secondi,
                    "durata_crescita_secondi": (
                        parametri.durata_crescita_secondi
                    ),
                    "durata_oscuramento_secondi": (
                        parametri.durata_oscuramento_secondi
                    ),
                    "incremento_punti_problema_per_minuto": (
                        parametri.incremento_punti_problema_per_minuto
                    ),
                    "deriva": parametri.deriva,
                    "deriva_errate": parametri.deriva_errate,
                    "incremento_punti_problema_per_risposta_errata": (
                        parametri.incremento_punti_problema_per_risposta_errata
                    ),
                    "penalita_punti_squadra_per_risposta_errata": (
                        parametri.penalita_punti_squadra_per_risposta_errata
                    ),
                    "bonus_punti_per_ordine_risposte_corrette": (
                        parametri.bonus_punti_per_ordine_risposte_corrette
                    ),
                    "bonus_punti_per_soluzione_completa": (
                        parametri.bonus_punti_per_soluzione_completa
                    ),
                    "criteri_spareggio": parametri.criteri_spareggio,
                    "punti_iniziali_squadra": parametri.punti_iniziali_squadra,
                    "moltiplicatore_jolly": parametri.moltiplicatore_jolly,
                    "criterio_assegnazione_premi": (
                        parametri.criterio_assegnazione_premi
                    ),
                }
            )
        )
    return risultati


@app.get("/api/gare/{gara_id}/stato", response_model=StatoGaraRisposta)
async def leggi_stato_gara(gara_id: int) -> StatoGaraRisposta:
    """Legge lo stato temporale corrente della gara."""
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara inesistente")
    cronologia = (
        await mersenne_backend.persistenza.stato_gara.cronologia_dominio(
            gara_id
        )
    )
    termine = (
        await mersenne_backend.persistenza.stato_gara.StatoGara.filter(
            gara_id=gara_id,
            tipo=mersenne_backend.persistenza.stato_gara.TipoStatoGara.TERMINE,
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


@app.get("/api/gare/assegnate", response_model=list[GaraRisposta])
async def elenca_gare_assegnate(
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(utente_autenticato),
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
        parametri = await (
            mersenne_backend.persistenza.revisione_gara.parametri_effettivi(
                gara
            )
        )
        risultati.append(
            GaraRisposta.model_validate(gara).model_copy(
                update={
                    "durata_secondi": parametri.durata_secondi,
                    "durata_crescita_secondi": (
                        parametri.durata_crescita_secondi
                    ),
                    "durata_oscuramento_secondi": (
                        parametri.durata_oscuramento_secondi
                    ),
                    "incremento_punti_problema_per_minuto": (
                        parametri.incremento_punti_problema_per_minuto
                    ),
                    "deriva": parametri.deriva,
                    "deriva_errate": parametri.deriva_errate,
                    "incremento_punti_problema_per_risposta_errata": (
                        parametri.incremento_punti_problema_per_risposta_errata
                    ),
                    "penalita_punti_squadra_per_risposta_errata": (
                        parametri.penalita_punti_squadra_per_risposta_errata
                    ),
                    "bonus_punti_per_ordine_risposte_corrette": (
                        parametri.bonus_punti_per_ordine_risposte_corrette
                    ),
                    "bonus_punti_per_soluzione_completa": (
                        parametri.bonus_punti_per_soluzione_completa
                    ),
                    "criteri_spareggio": parametri.criteri_spareggio,
                    "punti_iniziali_squadra": parametri.punti_iniziali_squadra,
                    "moltiplicatore_jolly": parametri.moltiplicatore_jolly,
                    "criterio_assegnazione_premi": (
                        parametri.criterio_assegnazione_premi
                    ),
                }
            )
        )
    return risultati


@app.post("/api/gare", response_model=GaraRisposta, status_code=201)
async def crea_gara(
    dati: GaraCreazione,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> GaraRisposta:
    """Crea una gara con i parametri iniziali indicati."""
    del utente
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome=dati.nome,
        durata_secondi=dati.durata_secondi,
        durata_crescita_secondi=dati.durata_crescita_secondi,
        durata_oscuramento_secondi=dati.durata_oscuramento_secondi,
        incremento_punti_problema_per_minuto=dati.incremento_punti_problema_per_minuto,
        deriva=dati.deriva,
        deriva_errate=dati.deriva_errate,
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
    await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.create(
        gara=gara,
    )
    return GaraRisposta.model_validate(gara)


@app.post(
    "/api/gare/{gara_id}/revisioni-parametri",
    response_model=RevisioneParametriGaraRisposta,
    status_code=201,
)
async def revisiona_parametri_gara(
    gara_id: int,
    dati: RevisioneParametriGaraCreazione,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> RevisioneParametriGaraRisposta:
    """Registra parametri nuovi senza sovrascrivere la storia della gara."""
    campi_modificati = tuple(sorted(dati.model_fields_set - {"sostituisce_id"}))
    valori = dati.model_dump(exclude={"sostituisce_id"})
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
        durata_secondi = (
            dati.durata_secondi
            if "durata_secondi" in dati.model_fields_set
            else gara.durata_secondi
        )
        durata_crescita_secondi = (
            dati.durata_crescita_secondi
            if "durata_crescita_secondi" in dati.model_fields_set
            else gara.durata_crescita_secondi
        )
        if durata_secondi is None or durata_crescita_secondi is None:
            raise fastapi.HTTPException(
                status_code=422,
                detail="La durata della gara e della crescita è obbligatoria",
            )
        if durata_crescita_secondi > durata_secondi:
            raise fastapi.HTTPException(
                status_code=422,
                detail=(
                    "La durata della crescita non può superare "
                    "la durata della gara"
                ),
            )
        if dati.sostituisce_id is not None:
            precedente = await (
                mersenne_backend.persistenza.revisione_gara.RevisioneParametriGara.filter(
                    id=dati.sostituisce_id,
                    gara_id=gara_id,
                )
                .using_db(connessione)
                .get_or_none()
            )
            if precedente is None:
                raise fastapi.HTTPException(
                    status_code=404,
                    detail="La revisione sostituita non appartiene alla gara",
                )
        sequenza = await (
            mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        revisione = await (
            mersenne_backend.persistenza.revisione_gara.RevisioneParametriGara
        ).create(
            using_db=connessione,
            gara_id=gara_id,
            inseritore_id=amministratore.id,
            sequenza=sequenza,
            sostituisce_id=dati.sostituisce_id,
            campi_modificati=campi_modificati,
            **valori,
        )
    return RevisioneParametriGaraRisposta.model_validate(revisione)


@app.get(
    "/api/gare/{gara_id}/revisioni-parametri",
    response_model=list[RevisioneParametriGaraRisposta],
)
async def elenca_revisioni_parametri_gara(
    gara_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> list[RevisioneParametriGaraRisposta]:
    """Elenca la cronologia dei parametri della gara per gli amministratori."""
    del amministratore
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    revisioni = await (
        (mersenne_backend.persistenza.revisione_gara.RevisioneParametriGara)
        .filter(gara_id=gara_id)
        .order_by("sequenza")
    )
    return [
        RevisioneParametriGaraRisposta.model_validate(revisione)
        for revisione in revisioni
    ]


@app.post("/api/gare/{gara_id}/inizia", status_code=204)
async def inizia_gara(
    gara_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> None:
    """Registra l'istante di inizio di una gara non ancora iniziata."""
    del amministratore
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
        if await mersenne_backend.persistenza.stato_gara.attualmente_iniziata(
            gara_id
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara è già iniziata"
            )
        iniziata_il = dt.datetime.now(dt.UTC)
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        await mersenne_backend.persistenza.stato_gara.StatoGara.create(
            using_db=connessione,
            gara_id=gara_id,
            tipo=mersenne_backend.persistenza.stato_gara.TipoStatoGara.AVVIO,
            avvenuto_il=iniziata_il,
            sequenza=sequenza,
        )


@app.post("/api/gare/{gara_id}/termina", status_code=204)
async def termina_gara(
    gara_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> None:
    """Registra la chiusura definitiva della gara."""
    del amministratore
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
        if await mersenne_backend.persistenza.stato_gara.attualmente_terminata(
            gara_id
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara è già terminata"
            )
        terminata_il = dt.datetime.now(dt.UTC)
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        await mersenne_backend.persistenza.stato_gara.StatoGara.create(
            using_db=connessione,
            gara_id=gara_id,
            tipo=mersenne_backend.persistenza.stato_gara.TipoStatoGara.TERMINE,
            avvenuto_il=terminata_il,
            sequenza=sequenza,
        )


@app.post("/api/gare/{gara_id}/sospendi", status_code=204)
async def sospendi_gara(
    gara_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> None:
    """Apre una sospensione per una gara in corso."""
    del amministratore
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
        if not (
            await mersenne_backend.persistenza.stato_gara.attualmente_iniziata(
                gara_id
            )
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara non è iniziata"
            )
        if await mersenne_backend.persistenza.stato_gara.attualmente_sospesa(
            gara_id
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara è già sospesa"
            )
        sospesa_il = dt.datetime.now(dt.UTC)
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        await mersenne_backend.persistenza.stato_gara.StatoGara.create(
            using_db=connessione,
            gara_id=gara_id,
            tipo=mersenne_backend.persistenza.stato_gara.TipoStatoGara.SOSPENSIONE,
            avvenuto_il=sospesa_il,
            sequenza=sequenza,
        )


@app.post("/api/gare/{gara_id}/riprendi", status_code=204)
async def riprendi_gara(
    gara_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> None:
    """Chiude la sospensione aperta dell'ultima gara."""
    del amministratore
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
        if not (
            await mersenne_backend.persistenza.stato_gara.attualmente_sospesa(
                gara_id
            )
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara non è sospesa"
            )
        ripresa_il = dt.datetime.now(dt.UTC)
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        await mersenne_backend.persistenza.stato_gara.StatoGara.create(
            using_db=connessione,
            gara_id=gara_id,
            tipo=mersenne_backend.persistenza.stato_gara.TipoStatoGara.RIPRESA,
            avvenuto_il=ripresa_il,
            sequenza=sequenza,
        )


@app.get(
    "/api/gare/{gara_id}/problemi",
    response_model=list[ProblemaRisposta],
)
async def elenca_problemi(gara_id: int) -> list[ProblemaRisposta]:
    """Elenca i problemi pubblici di una gara senza la risposta corretta."""
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    problemi = await mersenne_backend.persistenza.problema.Problema.filter(
        gara_id=gara_id
    ).order_by("num")
    risultato: list[ProblemaRisposta] = []
    for problema in problemi:
        parametri = await (
            mersenne_backend.persistenza.revisione_problema.parametri_effettivi(
                problema
            )
        )
        risultato.append(
            ProblemaRisposta.model_validate(problema).model_copy(
                update={
                    "num": parametri.num,
                    "nome": parametri.nome,
                    "valore_iniziale": parametri.valore_iniziale,
                }
            )
        )
    return risultato


@app.post(
    "/api/gare/{gara_id}/problemi",
    response_model=ProblemaRisposta,
    status_code=201,
)
async def crea_problema(
    gara_id: int,
    dati: ProblemaCreazione,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> ProblemaRisposta:
    """Crea un problema con risposta corretta, solo per amministratori."""
    del amministratore
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    numero_successivo = (
        await mersenne_backend.persistenza.problema.Problema.filter(
            gara_id=gara_id
        ).count()
        + 1
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara_id=gara_id,
        num=numero_successivo,
        nome=dati.nome,
        risposta_corretta=dati.risposta_corretta,
        valore_iniziale=dati.valore_iniziale,
    )
    return ProblemaRisposta.model_validate(problema)


@app.post(
    "/api/gare/{gara_id}/problemi/{problema_id}/revisioni-parametri",
    response_model=RevisioneParametriProblemaRisposta,
    status_code=201,
)
async def revisiona_parametri_problema(
    gara_id: int,
    problema_id: int,
    dati: RevisioneParametriProblemaCreazione,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> RevisioneParametriProblemaRisposta:
    """Registra parametri nuovi senza sovrascrivere la storia."""
    problema = await mersenne_backend.persistenza.problema.Problema.get_or_none(
        id=problema_id,
        gara_id=gara_id,
    )
    if problema is None:
        raise fastapi.HTTPException(
            status_code=404,
            detail="Problema non trovato",
        )
    if dati.sostituisce_id is not None:
        precedente = await mersenne_backend.persistenza.revisione_problema.RevisioneParametriProblema.get_or_none(  # noqa: E501
            id=dati.sostituisce_id,
            problema_id=problema_id,
            gara_id=gara_id,
        )
        if precedente is None:
            raise fastapi.HTTPException(
                status_code=422,
                detail="La revisione sostituita non appartiene al problema",
            )
    async with tortoise.transactions.in_transaction() as connessione:
        parametri_correnti = await (
            mersenne_backend.persistenza.revisione_problema.parametri_effettivi(
                problema
            )
        )
        altro_problema = None
        if dati.num is not None and dati.num != parametri_correnti.num:
            problemi = (
                await mersenne_backend.persistenza.problema.Problema.filter(
                    gara_id=gara_id
                ).using_db(connessione)
            )
            for elemento in problemi:
                if elemento.id == problema_id:
                    continue
                parametri_elemento = await mersenne_backend.persistenza.revisione_problema.parametri_effettivi(  # noqa: E501
                    elemento
                )
                if parametri_elemento.num == dati.num:
                    altro_problema = elemento
                    break
            if altro_problema is None and dati.num > len(problemi):
                raise fastapi.HTTPException(
                    status_code=422,
                    detail=(
                        "Il numero deve appartenere alla numerazione corrente"
                    ),
                )
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        if altro_problema is not None:
            await mersenne_backend.persistenza.revisione_problema.RevisioneParametriProblema.create(  # noqa: E501
                using_db=connessione,
                gara_id=gara_id,
                problema_id=altro_problema.id,
                inseritore_id=amministratore.id,
                num=parametri_correnti.num,
                sequenza=sequenza,
            )
        if altro_problema is not None:
            sequenza = await (
                mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                    gara_id, connessione
                )
            )
        revisione = await mersenne_backend.persistenza.revisione_problema.RevisioneParametriProblema.create(  # noqa: E501
            using_db=connessione,
            gara_id=gara_id,
            problema_id=problema_id,
            inseritore_id=amministratore.id,
            num=dati.num,
            nome=dati.nome,
            risposta_corretta=dati.risposta_corretta,
            valore_iniziale=dati.valore_iniziale,
            sostituisce_id=dati.sostituisce_id,
            sequenza=sequenza,
        )
    return RevisioneParametriProblemaRisposta.model_validate(revisione)


@app.get(
    "/api/gare/{gara_id}/problemi/{problema_id}/revisioni-parametri",
    response_model=list[RevisioneParametriProblemaRisposta],
)
async def elenca_revisioni_parametri_problema(
    gara_id: int,
    problema_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> list[RevisioneParametriProblemaRisposta]:
    """Elenca la cronologia dei parametri del problema per amministratori."""
    del amministratore
    if not await mersenne_backend.persistenza.problema.Problema.exists(
        id=problema_id,
        gara_id=gara_id,
    ):
        raise fastapi.HTTPException(
            status_code=404,
            detail="Problema non trovato",
        )
    revisioni = (
        await (
            mersenne_backend.persistenza.revisione_problema.RevisioneParametriProblema
        )
        .filter(
            gara_id=gara_id,
            problema_id=problema_id,
        )
        .order_by("sequenza")
    )
    return [
        RevisioneParametriProblemaRisposta.model_validate(revisione)
        for revisione in revisioni
    ]


@app.get(
    "/api/gare/{gara_id}/squadre",
    response_model=list[SquadraRisposta],
)
async def elenca_squadre(gara_id: int) -> list[SquadraRisposta]:
    """Elenca le squadre di una gara."""
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    squadre = await mersenne_backend.persistenza.squadra.Squadra.filter(
        gara_id=gara_id
    )
    risultato = []
    for squadra in squadre:
        (
            num,
            nome,
            ospite,
        ) = await (
            mersenne_backend.persistenza.revisione_squadra.parametri_effettivi(
                squadra
            )
        )
        risultato.append(
            SquadraRisposta.model_validate(squadra).model_copy(
                update={"num": num, "nome": nome, "ospite": ospite}
            )
        )
    return sorted(risultato, key=lambda squadra: squadra.num)


@app.post(
    "/api/gare/{gara_id}/squadre",
    response_model=SquadraRisposta,
    status_code=201,
)
async def crea_squadra(
    gara_id: int,
    dati: SquadraCreazione,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> SquadraRisposta:
    """Crea una squadra in una gara, solo per amministratori."""
    del amministratore
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    numero_successivo = (
        await mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=gara_id
        ).count()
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
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara_id=gara_id,
        num=dati.num,
        nome=dati.nome,
        ospite=dati.ospite,
    )
    return SquadraRisposta.model_validate(squadra)


@app.post(
    "/api/gare/{gara_id}/squadre/{squadra_id}/revisioni-parametri",
    response_model=SquadraRisposta,
    status_code=201,
)
async def revisiona_parametri_squadra(
    gara_id: int,
    squadra_id: int,
    dati: RevisioneParametriSquadraCreazione,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> SquadraRisposta:
    """Registra una modifica amministrativa di una squadra."""
    squadra = await mersenne_backend.persistenza.squadra.Squadra.get_or_none(
        id=squadra_id, gara_id=gara_id
    )
    if squadra is None:
        raise fastapi.HTTPException(
            status_code=404, detail="Squadra non trovata"
        )
    (
        num_corrente,
        nome_corrente,
        ospite_corrente,
    ) = await (
        mersenne_backend.persistenza.revisione_squadra.parametri_effettivi(
            squadra
        )
    )
    tutte_le_squadre = (
        await mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=gara_id
        )
    )
    numeri_effettivi = {}
    for elemento in tutte_le_squadre:
        numeri_effettivi[elemento.id] = (
            await mersenne_backend.persistenza.revisione_squadra.parametri_effettivi(  # noqa: E501
                elemento
            )
        )[0]
    async with tortoise.transactions.in_transaction() as connessione:
        altra_squadra = None
        if dati.num is not None and dati.num != num_corrente:
            altra_id = next(
                (
                    elemento_id
                    for elemento_id, numero in numeri_effettivi.items()
                    if numero == dati.num and elemento_id != squadra_id
                ),
                None,
            )
            if altra_id is not None:
                altra_squadra = await (
                    mersenne_backend.persistenza.squadra.Squadra.select_for_update()
                    .using_db(connessione)
                    .get(id=altra_id)
                )
            if (
                altra_squadra is None
                and dati.num
                > await mersenne_backend.persistenza.squadra.Squadra.filter(
                    gara_id=gara_id
                )
                .using_db(connessione)
                .count()
            ):
                raise fastapi.HTTPException(
                    status_code=422,
                    detail=(
                        "Il numero deve appartenere alla numerazione corrente"
                    ),
                )
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        sequenza_altra = sequenza
        if altra_squadra is not None:
            numero_originale = num_corrente
            await (
                mersenne_backend.persistenza.revisione_squadra.RevisioneParametriSquadra.create
            )(
                using_db=connessione,
                gara_id=gara_id,
                squadra_id=altra_squadra.id,
                amministratore_id=amministratore.id,
                num=numero_originale,
                sequenza=sequenza_altra,
            )
        if altra_squadra is not None:
            sequenza = await (
                mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                    gara_id, connessione
                )
            )
        await (
            mersenne_backend.persistenza.revisione_squadra.RevisioneParametriSquadra.create
        )(
            using_db=connessione,
            gara_id=gara_id,
            squadra_id=squadra.id,
            amministratore_id=amministratore.id,
            num=dati.num if "num" in dati.model_fields_set else None,
            nome=dati.nome if "nome" in dati.model_fields_set else None,
            ospite=dati.ospite if "ospite" in dati.model_fields_set else None,
            sequenza=sequenza,
        )
    return SquadraRisposta(
        id=squadra.id,
        num=dati.num if dati.num is not None else num_corrente,
        nome=dati.nome if dati.nome is not None else nome_corrente,
        ospite=dati.ospite if dati.ospite is not None else ospite_corrente,
    )


@app.get(
    "/api/gare/{gara_id}/squadre/{squadra_id}/revisioni-parametri",
    response_model=list[RevisioneParametriSquadraRisposta],
)
async def elenca_revisioni_parametri_squadra(
    gara_id: int,
    squadra_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> list[RevisioneParametriSquadraRisposta]:
    """Elenca la cronologia dei parametri della squadra per amministratori."""
    del amministratore
    if not await mersenne_backend.persistenza.squadra.Squadra.exists(
        id=squadra_id,
        gara_id=gara_id,
    ):
        raise fastapi.HTTPException(
            status_code=404,
            detail="Squadra non trovata",
        )
    revisioni = (
        await (
            mersenne_backend.persistenza.revisione_squadra.RevisioneParametriSquadra
        )
        .filter(
            gara_id=gara_id,
            squadra_id=squadra_id,
        )
        .order_by("sequenza")
    )
    return [
        RevisioneParametriSquadraRisposta.model_validate(revisione)
        for revisione in revisioni
    ]


@app.put(
    "/api/gare/{gara_id}/squadre/{squadra_id}/inseritori/{nome_utente}",
    status_code=204,
)
async def assegna_inseritore_squadra(
    gara_id: int,
    squadra_id: int,
    nome_utente: str,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> None:
    """Assegna un inseritore a una squadra in modo idempotente."""
    del amministratore
    squadra = await mersenne_backend.persistenza.squadra.Squadra.get_or_none(
        id=squadra_id, gara_id=gara_id
    )
    if squadra is None:
        raise fastapi.HTTPException(
            status_code=404,
            detail="Squadra non trovata",
        )
    inseritore = await mersenne_backend.persistenza.utente.Utente.get_or_none(
        nome_utente=nome_utente,
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
    )
    if inseritore is None:
        raise fastapi.HTTPException(
            status_code=404,
            detail="Inseritore non trovato",
        )
    await squadra.inseritori.add(inseritore)


@app.delete(
    "/api/gare/{gara_id}/squadre/{squadra_id}/inseritori/{nome_utente}",
    status_code=204,
)
async def rimuovi_inseritore_squadra(
    gara_id: int,
    squadra_id: int,
    nome_utente: str,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> None:
    """Rimuove un inseritore da una squadra in modo idempotente."""
    del amministratore
    squadra = await mersenne_backend.persistenza.squadra.Squadra.get_or_none(
        id=squadra_id, gara_id=gara_id
    )
    if squadra is None:
        raise fastapi.HTTPException(
            status_code=404,
            detail="Squadra non trovata",
        )
    inseritore = await mersenne_backend.persistenza.utente.Utente.get_or_none(
        nome_utente=nome_utente,
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
    )
    if inseritore is not None:
        await squadra.inseritori.remove(inseritore)


async def inseritore_operativo(
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(utente_autenticato),
    ],
) -> mersenne_backend.persistenza.utente.Utente:
    """Richiede un inseritore o un amministratore."""
    if utente.ruolo not in (
        mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
        mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    ):
        raise fastapi.HTTPException(
            status_code=403,
            detail="Utente non autorizzato a inserire risposte",
        )
    return utente


@app.post(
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
        fastapi.Depends(inseritore_operativo),
    ],
) -> ConsegnaRisposta:
    """Registra una risposta per una squadra autorizzata."""
    squadra = await mersenne_backend.persistenza.squadra.Squadra.get_or_none(
        id=squadra_id, gara_id=gara_id
    )
    if squadra is None:
        raise fastapi.HTTPException(
            status_code=404,
            detail="Squadra non trovata",
        )
    problema = await mersenne_backend.persistenza.problema.Problema.get_or_none(
        id=dati.problema_id,
        gara_id=gara_id,
    )
    if problema is None:
        raise fastapi.HTTPException(
            status_code=404,
            detail="Problema non trovato",
        )
    if (
        utente.ruolo
        != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
        and not await mersenne_backend.persistenza.squadra.Squadra.filter(
            id=squadra_id,
            inseritori=utente,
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
            await mersenne_backend.persistenza.stato_gara.attualmente_terminata(
                gara_id
            )
            and utente.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
        ):
            raise fastapi.HTTPException(
                status_code=409,
                detail="La gara è terminata per gli inseritori",
            )
        if (
            await mersenne_backend.persistenza.stato_gara.attualmente_sospesa(
                gara_id
            )
            and utente.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara è attualmente sospesa"
            )
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        parametri = await (
            mersenne_backend.persistenza.revisione_problema.parametri_effettivi(
                problema
            )
        )
        consegnata_il = dt.datetime.now(dt.UTC)
        tempo_gara = mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
            await mersenne_backend.persistenza.stato_gara.cronologia_dominio(
                gara_id
            ),
            consegnata_il,
        )
        if tempo_gara is None:
            raise fastapi.HTTPException(
                status_code=409,
                detail="La gara non è ancora iniziata",
            )
        consegna = await mersenne_backend.persistenza.consegna.Consegna.create(
            using_db=connessione,
            gara_id=gara_id,
            squadra_id=squadra_id,
            problema_id=problema.id,
            inseritore_id=utente.id,
            risposta_consegnata=dati.risposta_consegnata,
            corretta=dati.risposta_consegnata == parametri.risposta_corretta,
            sequenza=sequenza,
            tempo_gara_millisecondi=int(tempo_gara.total_seconds() * 1000),
            consegnata_il=consegnata_il,
        )
    return ConsegnaRisposta.model_validate(consegna).model_copy(
        update={
            "tempo_gara": dt.timedelta(
                milliseconds=consegna.tempo_gara_millisecondi
            )
        }
    )


@app.post(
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
        fastapi.Depends(inseritore_operativo),
    ],
) -> JollyRisposta:
    """Registra un jolly prima della chiusura degli inserimenti."""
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
        and not await squadra.inseritori.filter(id=utente.id).exists()
    ):
        raise fastapi.HTTPException(
            status_code=403,
            detail="Inseritore non autorizzato a inserire un jolly",
        )
    async with tortoise.transactions.in_transaction() as connessione:
        await (
            mersenne_backend.persistenza.gara.Gara.select_for_update()
            .using_db(connessione)
            .get(id=gara_id)
        )
        if (
            await mersenne_backend.persistenza.stato_gara.attualmente_terminata(
                gara_id
            )
            and utente.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
        ):
            raise fastapi.HTTPException(
                status_code=409,
                detail="La gara è terminata per gli inseritori",
            )
        if (
            await mersenne_backend.persistenza.stato_gara.attualmente_sospesa(
                gara_id
            )
            and utente.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara è attualmente sospesa"
            )
        chiusura = mersenne_backend.persistenza.jolly.FineInserimentoJolly
        if (
            utente.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
            and await chiusura.exists(gara_id=gara_id)
        ):
            raise fastapi.HTTPException(
                status_code=409,
                detail="Gli inserimenti dei jolly sono terminati",
            )
        if await mersenne_backend.persistenza.jolly.Jolly.filter(
            gara_id=gara_id, squadra_id=squadra_id
        ).exists():
            raise fastapi.HTTPException(
                status_code=409,
                detail="La squadra ha già un jolly",
            )
        consegne_effettive = await mersenne_backend.persistenza.consegna.eventi_con_esiti_effettivi_gara(  # noqa: E501
            gara_id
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
            await mersenne_backend.persistenza.stato_gara.cronologia_dominio(
                gara_id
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
            tempo_gara_millisecondi=int(tempo_gara.total_seconds() * 1000),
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


@app.post(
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
        fastapi.Depends(amministratore_autenticato),
    ],
) -> BonusManualeRisposta:
    """Assegna un bonus manuale alla squadra come amministratore."""
    if not await mersenne_backend.persistenza.squadra.Squadra.exists(
        id=squadra_id, gara_id=gara_id
    ):
        raise fastapi.HTTPException(
            status_code=404, detail="Squadra non trovata"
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
        creato_il = dt.datetime.now(dt.UTC)
        tempo_gara = mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
            await mersenne_backend.persistenza.stato_gara.cronologia_dominio(
                gara_id
            ),
            creato_il,
        )
        if tempo_gara is None:
            raise fastapi.HTTPException(
                status_code=409, detail="La gara non è ancora iniziata"
            )
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        bonus = await (
            mersenne_backend.persistenza.bonus_manuale.BonusManuale.create(
                using_db=connessione,
                gara_id=gara_id,
                squadra_id=squadra_id,
                inseritore_id=amministratore.id,
                punti=dati.punti,
                sequenza=sequenza,
                tempo_gara_millisecondi=int(tempo_gara.total_seconds() * 1000),
                creato_il=creato_il,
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
        creato_il=bonus.creato_il,
    )


@app.get(
    "/api/gare/{gara_id}/bonus-manuali",
    response_model=list[BonusManualeRisposta],
)
async def elenca_bonus_manuali(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
) -> list[BonusManualeRisposta]:
    """Elenca i bonus manuali nell'ordine della cronologia."""
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    bonus = (
        await mersenne_backend.persistenza.bonus_manuale.BonusManuale.filter(
            gara_id=gara_id
        ).order_by("sequenza")
    )
    mostra_dati_riservati = utente is not None
    risultato = []
    for evento in bonus:
        revisione = (
            await mersenne_backend.persistenza.revisione_bonus_manuale.RevisioneBonusManuale.filter(  # noqa: E501
                bonus_id=evento.id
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
        punti = evento.punti if revisione is None else revisione.punti
        tempo_gara_millisecondi = (
            evento.tempo_gara_millisecondi
            if revisione is None
            else revisione.tempo_gara_millisecondi
        )
        risultato.append(
            BonusManualeRisposta(
                id=evento.id,
                gara_id=gara_id,
                squadra_id=typing.cast("int", evento.__dict__["squadra_id"]),
                inseritore_id=(
                    typing.cast("int", evento.__dict__["inseritore_id"])
                    if mostra_dati_riservati
                    else None
                ),
                punti=punti,
                tempo_gara=dt.timedelta(milliseconds=tempo_gara_millisecondi),
                sequenza=evento.sequenza,
                creato_il=evento.creato_il,
            )
        )
    return risultato


@app.post(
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
        fastapi.Depends(amministratore_autenticato),
    ],
) -> RevisioneBonusManualeRisposta:
    """Modifica un bonus manuale con un nuovo evento amministrativo."""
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
        bonus = await (
            mersenne_backend.persistenza.bonus_manuale.BonusManuale.get_or_none(
                id=bonus_id, gara_id=gara_id
            )
        )
        if bonus is None:
            raise fastapi.HTTPException(
                status_code=404, detail="Bonus manuale non trovato"
            )
        precedente = await (
            mersenne_backend.persistenza.revisione_bonus_manuale.RevisioneBonusManuale.filter(
                bonus_id=bonus_id
            )
            .order_by("-sequenza")
            .first()
        )
        tempo_gara_millisecondi = (
            dati.tempo_gara_millisecondi
            if dati.tempo_gara_millisecondi is not None
            else (
                bonus.tempo_gara_millisecondi
                if precedente is None
                else precedente.tempo_gara_millisecondi
            )
        )
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        revisione = await mersenne_backend.persistenza.revisione_bonus_manuale.RevisioneBonusManuale.create(  # noqa: E501
            using_db=connessione,
            gara_id=gara_id,
            bonus_id=bonus_id,
            inseritore_id=amministratore.id,
            tipo=mersenne_backend.persistenza.revisione_bonus_manuale.TipoRevisioneBonusManuale.MODIFICA,
            punti=dati.punti,
            tempo_gara_millisecondi=tempo_gara_millisecondi,
            sequenza=sequenza,
        )
    return RevisioneBonusManualeRisposta(
        id=revisione.id,
        gara_id=gara_id,
        bonus_id=bonus_id,
        inseritore_id=amministratore.id,
        tipo=revisione.tipo,
        punti=revisione.punti,
        tempo_gara=dt.timedelta(milliseconds=revisione.tempo_gara_millisecondi),
        sequenza=revisione.sequenza,
        creata_il=revisione.creata_il,
    )


@app.get(
    "/api/gare/{gara_id}/bonus-manuali/{bonus_id}/revisioni",
    response_model=list[RevisioneBonusManualeRisposta],
)
async def elenca_revisioni_bonus_manuale(
    gara_id: int,
    bonus_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
) -> list[RevisioneBonusManualeRisposta]:
    """Elenca tutte le revisioni storiche di un bonus manuale."""
    if not await mersenne_backend.persistenza.bonus_manuale.BonusManuale.exists(
        id=bonus_id, gara_id=gara_id
    ):
        raise fastapi.HTTPException(
            status_code=404, detail="Bonus manuale non trovato"
        )
    revisioni = await mersenne_backend.persistenza.revisione_bonus_manuale.RevisioneBonusManuale.filter(  # noqa: E501
        gara_id=gara_id, bonus_id=bonus_id
    ).order_by("sequenza")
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
            punti=revisione.punti,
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


@app.delete(
    "/api/gare/{gara_id}/bonus-manuali/{bonus_id}",
    status_code=204,
)
async def elimina_bonus_manuale(
    gara_id: int,
    bonus_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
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
        bonus_esistente = await (
            mersenne_backend.persistenza.bonus_manuale.BonusManuale.filter(
                id=bonus_id, gara_id=gara_id
            ).exists()
        )
        if not bonus_esistente:
            raise fastapi.HTTPException(
                status_code=404, detail="Bonus manuale non trovato"
            )
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        await mersenne_backend.persistenza.revisione_bonus_manuale.RevisioneBonusManuale.create(  # noqa: E501
            using_db=connessione,
            gara_id=gara_id,
            bonus_id=bonus_id,
            inseritore_id=amministratore.id,
            tipo=mersenne_backend.persistenza.revisione_bonus_manuale.TipoRevisioneBonusManuale.ELIMINAZIONE,
            punti=None,
            tempo_gara_millisecondi=None,
            sequenza=sequenza,
        )


@app.post("/api/gare/{gara_id}/fine-inserimenti-jolly", status_code=204)
async def termina_inserimenti_jolly(
    gara_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> None:
    """Chiude gli inserimenti dei jolly senza bloccare l'amministratore."""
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
        if await mersenne_backend.persistenza.jolly.FineInserimentoJolly.exists(
            gara_id=gara_id
        ):
            raise fastapi.HTTPException(
                status_code=409,
                detail="Gli inserimenti dei jolly sono già terminati",
            )
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        await mersenne_backend.persistenza.jolly.FineInserimentoJolly.create(
            using_db=connessione,
            gara_id=gara_id,
            amministratore_id=amministratore.id,
            sequenza=sequenza,
        )


@app.get(
    "/api/gare/{gara_id}/jolly",
    response_model=list[JollyRisposta],
)
async def elenca_jolly(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
) -> list[JollyRisposta]:
    """Elenca i jolly registrati nell'ordine della cronologia."""
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    jolly = await mersenne_backend.persistenza.jolly.Jolly.filter(
        gara_id=gara_id
    ).order_by("sequenza")
    mostra_dati_riservati = utente is not None
    risultato = []
    for evento in jolly:
        revisione = (
            await (
                mersenne_backend.persistenza.revisione_jolly.RevisioneJolly.filter(
                    jolly_id=evento.id
                )
            )
            .order_by("-sequenza")
            .first()
        )
        if revisione is not None and revisione.tipo == (
            mersenne_backend.persistenza.revisione_jolly.TipoRevisioneJolly.ELIMINAZIONE
        ):
            continue
        risultato.append(
            JollyRisposta(
                id=evento.id,
                gara_id=gara_id,
                squadra_id=typing.cast("int", evento.__dict__["squadra_id"]),
                problema_id=(
                    evento.problema_id
                    if revisione is None
                    else revisione.problema_id
                ),
                inseritore_id=(
                    typing.cast("int", evento.__dict__["inseritore_id"])
                    if mostra_dati_riservati
                    else None
                ),
                tempo_gara=dt.timedelta(
                    milliseconds=(
                        evento.tempo_gara_millisecondi
                        if revisione is None
                        else revisione.tempo_gara_millisecondi
                    )
                ),
                sequenza=evento.sequenza,
                creato_il=evento.creato_il,
            )
        )
    return risultato


@app.post(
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
        fastapi.Depends(inseritore_operativo),
    ],
) -> RevisioneJollyRisposta:
    """Registra una modifica del jolly senza cancellare l'evento originale."""
    jolly = await mersenne_backend.persistenza.jolly.Jolly.get_or_none(
        id=jolly_id, gara_id=gara_id
    )
    if jolly is None:
        raise fastapi.HTTPException(status_code=404, detail="Jolly non trovato")
    problema = await mersenne_backend.persistenza.problema.Problema.get_or_none(
        id=dati.problema_id, gara_id=gara_id
    )
    if problema is None:
        raise fastapi.HTTPException(
            status_code=404, detail="Problema non trovato"
        )
    consegne_effettive = await (
        mersenne_backend.persistenza.consegna.eventi_con_esiti_effettivi_gara(
            gara_id
        )
    )
    if any(
        consegna.squadra_id == typing.cast("int", jolly.__dict__["squadra_id"])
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
    amministratore = (
        utente.ruolo
        == mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
    )
    if not amministratore:
        await mersenne_backend.persistenza.gara.Gara.get(id=gara_id)
        if await mersenne_backend.persistenza.stato_gara.attualmente_terminata(
            gara_id
        ):
            raise fastapi.HTTPException(
                status_code=409,
                detail="La gara è terminata per gli inseritori",
            )
        if await mersenne_backend.persistenza.stato_gara.attualmente_sospesa(
            gara_id
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara è attualmente sospesa"
            )
        if typing.cast("int", jolly.__dict__["inseritore_id"]) != utente.id:
            raise fastapi.HTTPException(
                status_code=403,
                detail="Inseritore non autorizzato a modificare questo jolly",
            )
        if not await mersenne_backend.persistenza.squadra.Squadra.filter(
            id=typing.cast("int", jolly.__dict__["squadra_id"]),
            inseritori=utente,
        ).exists():
            raise fastapi.HTTPException(
                status_code=403,
                detail="Inseritore non assegnato alla squadra del jolly",
            )
        if await mersenne_backend.persistenza.jolly.FineInserimentoJolly.exists(
            gara_id=gara_id
        ):
            raise fastapi.HTTPException(
                status_code=409,
                detail="Gli inserimenti dei jolly sono terminati",
            )
    async with tortoise.transactions.in_transaction() as connessione:
        await (
            mersenne_backend.persistenza.gara.Gara.select_for_update()
            .using_db(connessione)
            .get(id=gara_id)
        )
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        revisione = await mersenne_backend.persistenza.revisione_jolly.RevisioneJolly.create(  # noqa: E501
            using_db=connessione,
            gara_id=gara_id,
            jolly_id=jolly_id,
            inseritore_id=utente.id,
            tipo=mersenne_backend.persistenza.revisione_jolly.TipoRevisioneJolly.MODIFICA,
            problema_id=dati.problema_id,
            tempo_gara_millisecondi=(
                jolly.tempo_gara_millisecondi
                if dati.tempo_gara_millisecondi is None
                else dati.tempo_gara_millisecondi
            ),
            sequenza=sequenza,
        )
    return RevisioneJollyRisposta(
        id=revisione.id,
        gara_id=gara_id,
        jolly_id=jolly_id,
        inseritore_id=utente.id,
        tipo=revisione.tipo,
        problema_id=revisione.problema_id,
        tempo_gara=dt.timedelta(milliseconds=revisione.tempo_gara_millisecondi),
        sequenza=revisione.sequenza,
        creata_il=revisione.creata_il,
    )


@app.delete(
    "/api/gare/{gara_id}/jolly/{jolly_id}",
    status_code=204,
)
async def elimina_jolly(
    gara_id: int,
    jolly_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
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
        jolly = await mersenne_backend.persistenza.jolly.Jolly.get_or_none(
            id=jolly_id, gara_id=gara_id
        )
        if jolly is None:
            raise fastapi.HTTPException(
                status_code=404, detail="Jolly non trovato"
            )
        precedente = await (
            mersenne_backend.persistenza.revisione_jolly.RevisioneJolly.filter(
                jolly_id=jolly_id
            )
            .order_by("-sequenza")
            .first()
        )
        if precedente is not None and precedente.tipo == (
            mersenne_backend.persistenza.revisione_jolly.TipoRevisioneJolly.ELIMINAZIONE
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="Il jolly è già eliminato"
            )
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        await mersenne_backend.persistenza.revisione_jolly.RevisioneJolly.create(  # noqa: E501
            using_db=connessione,
            gara_id=gara_id,
            jolly_id=jolly_id,
            inseritore_id=amministratore.id,
            tipo=mersenne_backend.persistenza.revisione_jolly.TipoRevisioneJolly.ELIMINAZIONE,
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
        )


@app.get(
    "/api/gare/{gara_id}/jolly/{jolly_id}/revisioni",
    response_model=list[RevisioneJollyRisposta],
)
async def elenca_revisioni_jolly(
    gara_id: int,
    jolly_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
) -> list[RevisioneJollyRisposta]:
    """Elenca le revisioni del jolly nell'ordine della cronologia."""
    if not await mersenne_backend.persistenza.jolly.Jolly.exists(
        id=jolly_id, gara_id=gara_id
    ):
        raise fastapi.HTTPException(status_code=404, detail="Jolly non trovato")
    revisioni = await (
        mersenne_backend.persistenza.revisione_jolly.RevisioneJolly.filter(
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
            problema_id=revisione.problema_id,
            tempo_gara=dt.timedelta(
                milliseconds=revisione.tempo_gara_millisecondi
            ),
            sequenza=revisione.sequenza,
            creata_il=revisione.creata_il,
        )
        for revisione in revisioni
    ]


@app.get(
    "/api/gare/{gara_id}/consegne",
    response_model=list[ConsegnaRisposta],
)
async def elenca_consegne(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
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
    revisioni = await mersenne_backend.persistenza.revisione_consegna.RevisioneConsegna.filter(  # noqa: E501
        gara_id=gara_id
    ).order_by("sequenza")
    ospiti = {}
    for consegna in consegne:
        if consegna.squadra.id not in ospiti:
            (
                _,
                _,
                ospite,
            ) = await mersenne_backend.persistenza.revisione_squadra.parametri_effettivi(  # noqa: E501
                consegna.squadra
            )
            ospiti[consegna.squadra.id] = ospite
    eventi = [
        mersenne_backend.dominio.consegna.ConsegnaEvento(
            id=consegna.id,
            problema_id=consegna.problema.id,
            risposta_consegnata=consegna.risposta_consegnata,
            corretta=consegna.corretta,
            sequenza=consegna.sequenza,
            tempo_gara=dt.timedelta(
                milliseconds=consegna.tempo_gara_millisecondi
            ),
            squadra_id=consegna.squadra.id,
            ospite=ospiti[consegna.squadra.id],
        )
        for consegna in consegne
    ]
    revisioni_eventi = []
    for revisione in revisioni:
        consegna_revisionata = await revisione.consegna
        revisioni_eventi.append(
            mersenne_backend.dominio.consegna.RevisioneEvento(
                consegna_id=consegna_revisionata.id,
                tipo=mersenne_backend.dominio.consegna.TipoRevisioneConsegna(
                    revisione.tipo.value
                ),
                risposta_consegnata=revisione.risposta_consegnata,
                corretta=revisione.corretta,
                sequenza=revisione.sequenza,
                tempo_gara=(
                    dt.timedelta(milliseconds=revisione.tempo_gara_millisecondi)
                    if revisione.tempo_gara_millisecondi is not None
                    else None
                ),
            )
        )

    eventi_effettivi = mersenne_backend.dominio.consegna.proietta_consegne(
        eventi, revisioni_eventi
    )
    problemi = await mersenne_backend.persistenza.problema.Problema.filter(
        gara_id=gara_id
    ).order_by("num")
    revisioni_problemi = await mersenne_backend.persistenza.revisione_problema.RevisioneParametriProblema.filter(  # noqa: E501
        gara_id=gara_id
    ).order_by("sequenza")
    parametri_iniziali = {
        problema.id: mersenne_backend.dominio.problema.ParametriProblema(
            num=problema.num,
            nome=problema.nome,
            risposta_corretta=problema.risposta_corretta,
            valore_iniziale=problema.valore_iniziale,
        )
        for problema in problemi
    }
    revisioni_per_problema: dict[
        int, list[mersenne_backend.dominio.problema.RevisioneParametri]
    ] = {}
    for revisione in revisioni_problemi:
        problema_revisionato = await revisione.problema
        await revisione.fetch_related("sostituisce")
        versione_sostituita = revisione.sostituisce
        revisioni_per_problema.setdefault(problema_revisionato.id, []).append(
            mersenne_backend.dominio.problema.RevisioneParametri(
                id=revisione.id,
                num=revisione.num,
                nome=revisione.nome,
                risposta_corretta=revisione.risposta_corretta,
                valore_iniziale=revisione.valore_iniziale,
                sequenza=revisione.sequenza,
                sostituisce_id=(
                    None
                    if versione_sostituita is None
                    else versione_sostituita.id
                ),
            )
        )
    eventi_effettivi = {
        evento.id: evento
        for evento in mersenne_backend.dominio.problema.ricalcola_esiti(
            eventi_effettivi,
            parametri_iniziali,
            revisioni_per_problema,
        )
    }
    risultato: list[ConsegnaRisposta] = []
    mostra_dati_riservati = utente is not None
    for consegna in consegne:
        evento = eventi_effettivi.get(consegna.id)
        if evento is None:
            continue
        risultato.append(
            ConsegnaRisposta.model_validate(consegna).model_copy(
                update={
                    "risposta_consegnata": (
                        evento.risposta_consegnata
                        if mostra_dati_riservati
                        else None
                    ),
                    "inseritore_id": (
                        typing.cast("int", consegna.__dict__["inseritore_id"])
                        if mostra_dati_riservati
                        else None
                    ),
                    "corretta": evento.corretta,
                    "tempo_gara": evento.tempo_gara,
                }
            )
        )
    return risultato


@app.get(
    "/api/gare/{gara_id}/problemi/{problema_id}/contatori",
    response_model=ContatoriProblemaRisposta,
)
async def elenca_contatori_problema(
    gara_id: int,
    problema_id: int,
) -> ContatoriProblemaRisposta:
    """Restituisce i contatori derivati dalle consegne effettive."""
    problema = await mersenne_backend.persistenza.problema.Problema.get_or_none(
        id=problema_id,
        gara_id=gara_id,
    )
    if problema is None:
        raise fastapi.HTTPException(
            status_code=404,
            detail="Problema non trovato",
        )
    gara = await problema.gara
    revisioni = await mersenne_backend.persistenza.revisione_problema.RevisioneParametriProblema.filter(  # noqa: E501
        problema_id=problema_id
    ).order_by("sequenza")
    for revisione in revisioni:
        await revisione.fetch_related("sostituisce")
    parametri = mersenne_backend.dominio.problema.proietta_parametri(
        mersenne_backend.dominio.problema.ParametriProblema(
            num=problema.num,
            nome=problema.nome,
            risposta_corretta=problema.risposta_corretta,
            valore_iniziale=problema.valore_iniziale,
        ),
        [
            mersenne_backend.dominio.problema.RevisioneParametri(
                id=revisione.id,
                num=revisione.num,
                nome=revisione.nome,
                risposta_corretta=revisione.risposta_corretta,
                valore_iniziale=revisione.valore_iniziale,
                sequenza=revisione.sequenza,
                sostituisce_id=(
                    None
                    if revisione.sostituisce is None
                    else revisione.sostituisce.id
                ),
            )
            for revisione in revisioni
        ],
    )

    consegne = await elenca_consegne(gara_id, None)
    squadre = await mersenne_backend.persistenza.squadra.Squadra.filter(
        gara_id=gara_id,
        id__in={consegna.squadra_id for consegna in consegne},
    )
    ospiti = {}
    for squadra in squadre:
        (
            _,
            _,
            ospite,
        ) = await (
            mersenne_backend.persistenza.revisione_squadra.parametri_effettivi(
                squadra
            )
        )
        ospiti[squadra.id] = ospite
    eventi = [
        mersenne_backend.dominio.punteggio.EventoRispostaProblema(
            squadra_id=consegna.squadra_id,
            corretta=consegna.corretta,
            ospite=ospiti[consegna.squadra_id],
            tempo_gara=consegna.tempo_gara,
            sequenza=consegna.sequenza,
        )
        for consegna in consegne
        if consegna.problema_id == problema_id
    ]
    contatori = mersenne_backend.dominio.punteggio.calcola_contatori_problema(
        eventi
    )
    tempo_gara = mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        await mersenne_backend.persistenza.stato_gara.cronologia_dominio(
            gara_id
        ),
        dt.datetime.now(dt.UTC),
    )
    configurazione = (
        await mersenne_backend.persistenza.revisione_gara.parametri_effettivi(
            gara
        )
    )
    contributi = (
        mersenne_backend.dominio.punteggio.calcola_contributi_valore_problema(
            configurazione,
            contatori,
            parametri.valore_iniziale,
            dt.timedelta() if tempo_gara is None else tempo_gara,
            mersenne_backend.dominio.punteggio.calcola_tempo_blocco_deriva(
                eventi, configurazione.deriva
            ),
        )
    )
    contributi_per_squadra = (
        mersenne_backend.dominio.punteggio.calcola_contributi_squadre(
            configurazione, eventi, parametri.valore_iniziale
        )
    )
    jolly_per_squadra: set[int] = set()
    jolly = await mersenne_backend.persistenza.jolly.Jolly.filter(
        gara_id=gara_id
    )
    for evento_jolly in jolly:
        revisione_jolly = await (
            mersenne_backend.persistenza.revisione_jolly.RevisioneJolly.filter(
                jolly_id=evento_jolly.id
            )
            .order_by("-sequenza")
            .first()
        )
        if revisione_jolly is not None and revisione_jolly.tipo == (
            mersenne_backend.persistenza.revisione_jolly.TipoRevisioneJolly.ELIMINAZIONE
        ):
            continue
        problema_effettivo = (
            evento_jolly.problema_id
            if revisione_jolly is None
            else revisione_jolly.problema_id
        )
        if problema_effettivo == problema_id:
            jolly_per_squadra.add(
                typing.cast("int", evento_jolly.__dict__["squadra_id"])
            )
    return ContatoriProblemaRisposta(
        problema_id=problema_id,
        valore_iniziale=contributi.valore_iniziale,
        risposte_corrette=contatori.risposte_corrette,
        risposte_errate=contatori.risposte_errate,
        incremento_punti_per_risposte_errate=(
            contributi.incremento_punti_per_risposte_errate
        ),
        crescita_punti_per_tempo=contributi.crescita_punti_per_tempo,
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
                    "ha_jolly": squadra_id in jolly_per_squadra,
                    "punteggio_per_premio": (
                        None
                        if configurazione.criterio_assegnazione_premi is None
                        else (
                            contributi_squadra.punti_problema
                            + contributi_squadra.bonus_punti_per_ordine_risposte_corrette  # noqa: E501
                        )
                    ),
                }
            )
            for squadra_id, contributi_squadra in contributi_per_squadra.items()
        },
    )


@app.get(
    "/api/gare/{gara_id}/stato-problemi",
    response_model=list[StatoProblemaSquadraRisposta],
)
async def elenca_stato_problemi(
    gara_id: int,
) -> list[StatoProblemaSquadraRisposta]:
    """Restituisce lo stato di ogni problema per ogni squadra."""
    gara = await mersenne_backend.persistenza.gara.Gara.get_or_none(id=gara_id)
    if gara is None:
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    problemi = await mersenne_backend.persistenza.problema.Problema.filter(
        gara_id=gara_id
    ).order_by("num")
    squadre = await mersenne_backend.persistenza.squadra.Squadra.filter(
        gara_id=gara_id
    ).order_by("num")
    risultato: list[StatoProblemaSquadraRisposta] = []
    jolly_attivi: set[tuple[int, int]] = set()
    jolly = await mersenne_backend.persistenza.jolly.Jolly.filter(
        gara_id=gara_id
    )
    for evento in jolly:
        revisione = (
            await (
                mersenne_backend.persistenza.revisione_jolly.RevisioneJolly.filter(
                    jolly_id=evento.id
                )
            )
            .order_by("-sequenza")
            .first()
        )
        if revisione is not None and revisione.tipo == (
            mersenne_backend.persistenza.revisione_jolly.TipoRevisioneJolly.ELIMINAZIONE
        ):
            continue
        problema_effettivo = (
            evento.problema_id if revisione is None else revisione.problema_id
        )
        jolly_attivi.add(
            (
                evento.__dict__["squadra_id"],
                problema_effettivo,
            )
        )
    for problema in problemi:
        contatori = await elenca_contatori_problema(gara_id, problema.id)
        for squadra in squadre:
            contatore = contatori.per_squadra.get(
                squadra.id,
                ContatoriSquadraRisposta(
                    risposte_corrette=0,
                    risposte_errate=0,
                    punti_problema=0,
                    penalita_punti_per_risposte_errate=0,
                    sequenza_prima_risposta_corretta=None,
                    bonus_punti_per_ordine_risposte_corrette=0,
                    ha_jolly=False,
                    punteggio_per_premio=None,
                ),
            )
            risultato.append(
                StatoProblemaSquadraRisposta(
                    problema_id=problema.id,
                    squadra_id=squadra.id,
                    risolto=contatore.risposte_corrette > 0,
                    risposte_errate=contatore.risposte_errate,
                    ha_jolly=(squadra.id, problema.id) in jolly_attivi,
                )
            )
    return risultato


@app.get(
    "/api/gare/{gara_id}/punteggi-problemi",
    response_model=list[PunteggioProblemaRisposta],
)
async def elenca_punteggi_problemi(
    gara_id: int,
) -> list[PunteggioProblemaRisposta]:
    """Restituisce i punteggi aggregati di tutti i problemi della gara."""
    gara = await mersenne_backend.persistenza.gara.Gara.get_or_none(id=gara_id)
    if gara is None:
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    problemi = await mersenne_backend.persistenza.problema.Problema.filter(
        gara_id=gara_id
    ).order_by("num")
    configurazione = (
        await mersenne_backend.persistenza.revisione_gara.parametri_effettivi(
            gara
        )
    )
    risultato: list[PunteggioProblemaRisposta] = []
    for problema in problemi:
        contatori = await elenca_contatori_problema(gara_id, problema.id)
        parametri = await mersenne_backend.persistenza.revisione_problema.parametri_effettivi(  # noqa: E501
            problema
        )
        valore_problema = (
            contatori.valore_iniziale
            + contatori.incremento_punti_per_risposte_errate
            + contatori.crescita_punti_per_tempo
        )
        bonus = (
            configurazione.bonus_punti_per_ordine_risposte_corrette[
                contatori.risposte_corrette - 1
            ]
            if 0
            < contatori.risposte_corrette
            <= len(configurazione.bonus_punti_per_ordine_risposte_corrette)
            else 0
        )
        crescita_massima = (
            (
                configurazione.durata_secondi
                - configurazione.durata_crescita_secondi
            )
            // 60
            * configurazione.incremento_punti_problema_per_minuto
        )
        risultato.append(
            PunteggioProblemaRisposta(
                problema_id=problema.id,
                num=parametri.num,
                nome=parametri.nome,
                valore_problema=valore_problema,
                bonus_punti_per_ordine_risposte_corrette=bonus,
                bloccato=(
                    contatori.risposte_corrette >= configurazione.deriva
                    if configurazione.deriva is not None
                    else False
                )
                or contatori.crescita_punti_per_tempo >= crescita_massima,
            )
        )
    return risultato


@app.get(
    "/api/gare/{gara_id}/classifica-squadre",
    response_model=list[ClassificaSquadraRisposta],
)
async def elenca_classifica_squadre_gara(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
) -> list[ClassificaSquadraRisposta]:
    """Restituisce la classifica pubblica calcolata dal dominio."""
    gara = await mersenne_backend.persistenza.gara.Gara.get_or_none(id=gara_id)
    if gara is None:
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    amministratore_o_inseritore = utente is not None and utente.ruolo in {
        mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
        mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
    }
    if not amministratore_o_inseritore:
        parametri = await mersenne_backend.persistenza.revisione_gara.parametri_effettivi(  # noqa: E501
            gara
        )
        if parametri.durata_oscuramento_secondi > 0:
            cronologia = await mersenne_backend.persistenza.stato_gara.cronologia_dominio(  # noqa: E501
                gara_id
            )
            terminata = await mersenne_backend.persistenza.stato_gara.attualmente_terminata(  # noqa: E501
                gara_id
            )
            tempo_di_gara = (
                mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
                    cronologia, dt.datetime.now(dt.UTC)
                )
            )
            if (
                tempo_di_gara is not None
                and not terminata
                and tempo_di_gara.total_seconds()
                >= parametri.durata_secondi
                - parametri.durata_oscuramento_secondi
            ):
                raise fastapi.HTTPException(
                    status_code=409,
                    detail=(
                        "La classifica è temporaneamente oscurata al pubblico"
                    ),
                )
    classifica = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara_id
        )
    )
    premi = await mersenne_backend.persistenza.punteggio.premi_migliore_risposta_esclusa_prima_classificata(  # noqa: E501
        gara_id, classifica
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
            punteggio_totale=contributi.punteggio_totale,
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


@app.post(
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
        fastapi.Depends(inseritore_operativo),
    ],
) -> RevisioneConsegnaRisposta:
    """Registra una revisione senza modificare l'evento originario."""
    consegna = await mersenne_backend.persistenza.consegna.Consegna.get_or_none(
        id=consegna_id,
        gara_id=gara_id,
    )
    if consegna is None:
        raise fastapi.HTTPException(
            status_code=404,
            detail="Consegna non trovata",
        )
    squadra_consegna = await consegna.squadra
    inseritore_consegna = await consegna.inseritore
    if (
        inseritore.ruolo
        != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
        and (
            inseritore_consegna.id != inseritore.id
            or not await mersenne_backend.persistenza.squadra.Squadra.filter(
                id=squadra_consegna.id,
                inseritori=inseritore,
            ).exists()
        )
    ):
        raise fastapi.HTTPException(
            status_code=403,
            detail="Inseritore non autorizzato a modificare questa consegna",
        )
    if (
        inseritore.ruolo
        != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
        and await mersenne_backend.persistenza.stato_gara.attualmente_terminata(
            gara_id
        )
    ):
        raise fastapi.HTTPException(
            status_code=409,
            detail="La gara è terminata per gli inseritori",
        )
    if (
        inseritore.ruolo
        != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
    ):
        if await mersenne_backend.persistenza.stato_gara.attualmente_sospesa(
            gara_id
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara è attualmente sospesa"
            )
    if (
        dati.tipo
        is (
            mersenne_backend.persistenza.revisione_consegna.TipoRevisioneConsegna.ELIMINAZIONE
        )
        and inseritore.ruolo
        != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
    ):
        raise fastapi.HTTPException(
            status_code=403,
            detail="Solo un amministratore può eliminare una consegna",
        )
    if dati.tipo is (
        mersenne_backend.persistenza.revisione_consegna.TipoRevisioneConsegna.MODIFICA
    ):
        if dati.risposta_consegnata is None:
            raise fastapi.HTTPException(
                status_code=422,
                detail="Una modifica deve contenere una risposta",
            )
        problema = await consegna.problema
        parametri = await mersenne_backend.persistenza.revisione_problema.parametri_effettivi(  # noqa: E501
            problema
        )
        corretta = dati.risposta_consegnata == parametri.risposta_corretta
    else:
        if (
            dati.risposta_consegnata is not None
            or dati.tempo_gara_millisecondi is not None
        ):
            raise fastapi.HTTPException(
                status_code=422,
                detail="Un'eliminazione non può contenere dati della consegna",
            )
        corretta = None
    async with tortoise.transactions.in_transaction() as connessione:
        await (
            mersenne_backend.persistenza.gara.Gara.select_for_update()
            .using_db(connessione)
            .get(id=gara_id)
        )
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        revisione = await mersenne_backend.persistenza.revisione_consegna.RevisioneConsegna.create(  # noqa: E501
            using_db=connessione,
            gara_id=gara_id,
            consegna_id=consegna_id,
            inseritore_id=inseritore.id,
            tipo=dati.tipo,
            risposta_consegnata=dati.risposta_consegnata,
            corretta=corretta,
            sequenza=sequenza,
            tempo_gara_millisecondi=dati.tempo_gara_millisecondi,
        )
    return RevisioneConsegnaRisposta.model_validate(revisione)


@app.get(
    "/api/gare/{gara_id}/consegne/{consegna_id}/revisioni",
    response_model=list[RevisioneConsegnaRisposta],
)
async def elenca_revisioni_consegna(
    gara_id: int,
    consegna_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
) -> list[RevisioneConsegnaRisposta]:
    """Elenca le revisioni della consegna nell'ordine della cronologia."""
    consegna = await mersenne_backend.persistenza.consegna.Consegna.get_or_none(
        id=consegna_id,
        gara_id=gara_id,
    )
    if consegna is None:
        raise fastapi.HTTPException(
            status_code=404,
            detail="Consegna non trovata",
        )
    revisioni = await (
        mersenne_backend.persistenza.revisione_consegna.RevisioneConsegna.filter(
            gara_id=gara_id,
            consegna_id=consegna_id,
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


@app.put("/api/gare/{gara_id}/inseritori/{nome_utente}", status_code=204)
async def assegna_inseritore(
    gara_id: int,
    nome_utente: str,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> None:
    """Assegna un inseritore a una gara in modo idempotente."""
    del amministratore
    gara = await mersenne_backend.persistenza.gara.Gara.get_or_none(id=gara_id)
    if gara is None:
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    inseritore = await mersenne_backend.persistenza.utente.Utente.get_or_none(
        nome_utente=nome_utente,
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
    )
    if inseritore is None:
        raise fastapi.HTTPException(
            status_code=404,
            detail="Inseritore non trovato",
        )
    await gara.inseritori.add(inseritore)


@app.delete("/api/gare/{gara_id}/inseritori/{nome_utente}", status_code=204)
async def rimuovi_inseritore(
    gara_id: int,
    nome_utente: str,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> None:
    """Rimuove un inseritore da una gara in modo idempotente."""
    del amministratore
    gara = await mersenne_backend.persistenza.gara.Gara.get_or_none(id=gara_id)
    if gara is None:
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    inseritore = await mersenne_backend.persistenza.utente.Utente.get_or_none(
        nome_utente=nome_utente,
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
    )
    if inseritore is not None:
        await gara.inseritori.remove(inseritore)


@app.get("/api/health")
async def health() -> dict[str, str]:
    """Restituisce lo stato minimo del backend."""
    return {"stato": "ok"}
