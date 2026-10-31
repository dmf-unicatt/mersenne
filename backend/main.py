# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Punto di ingresso dell'applicazione FastAPI per il backend di mersenne."""

import contextlib
import dataclasses
import datetime as dt
import importlib.metadata
import typing

import fastapi
import fastapi.security
import pydantic
import tortoise.transactions

import mersenne_backend.config.impostazioni
import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.gara
import mersenne_backend.dominio.jolly
import mersenne_backend.dominio.problema
import mersenne_backend.dominio.punteggio
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.squadra
import mersenne_backend.dominio.tempo
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.database
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punteggio
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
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


class PuntoGaraRichiesta(pydantic.BaseModel):
    """Punto di gara strutturato richiesto dall'API."""

    sequenza: int | None = None
    tempo: dt.timedelta | None = None

    model_config = pydantic.ConfigDict(extra="forbid")

    @pydantic.field_validator("tempo", mode="before")
    @classmethod
    def verifica_tempo(
        cls, valore: dt.timedelta | str | None
    ) -> dt.timedelta | None:
        """Converte il tempo JSON nel formato durata del dominio."""
        if valore is None or isinstance(valore, dt.timedelta):
            return valore
        try:
            ore, minuti, secondi = valore.split(":")
            return dt.timedelta(
                hours=int(ore), minutes=int(minuti), seconds=float(secondi)
            )
        except (TypeError, ValueError) as errore:
            raise ValueError(
                "Il tempo deve avere formato ora:minuti:secondi"
            ) from errore

    @pydantic.model_validator(mode="after")
    def verifica_punto(self) -> typing.Self:
        """Verifica il punto eventualmente parziale."""
        if self.sequenza is not None and self.sequenza < 0:
            raise ValueError(
                "La sequenza dell'aggiornamento non può essere negativa"
            )
        return self


class RichiestaProiezioneIncrementale(pydantic.BaseModel):
    """Punti iniziale e finale richiesti per una proiezione incrementale."""

    punto_iniziale: PuntoGaraRichiesta | None = None

    punto_finale: PuntoGaraRichiesta = pydantic.Field(
        default_factory=PuntoGaraRichiesta
    )

    model_config = pydantic.ConfigDict(extra="forbid")


class PuntoCorrenteRisposta(pydantic.BaseModel):
    """Punto autorevole a cui sono riferiti i dati restituiti."""

    sequenza: int | None
    tempo: dt.timedelta | None

    @pydantic.field_serializer("tempo")
    def serializza_tempo(self, valore: dt.timedelta | None) -> str | None:
        """Serializza il tempo di gara con precisione al millisecondo."""
        if valore is None:
            return None
        millisecondi = valore // dt.timedelta(milliseconds=1)
        ore, resto = divmod(millisecondi, 3_600_000)
        minuti, resto = divmod(resto, 60_000)
        secondi, millisecondi = divmod(resto, 1_000)
        return f"{ore:02d}:{minuti:02d}:{secondi:02d}.{millisecondi:03d}"


class ElementoModificatoRisposta(pydantic.BaseModel):
    """Elemento e valori cambiati rispetto al punto iniziale."""

    identificatore: dict[str, int]
    valori_precedenti: dict[str, object]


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


# Modelli e API autenticazione.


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


# Modelli e API gare.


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

    punto_corrente: PuntoCorrenteRisposta
    dati: GaraRisposta


class GaraIncrementaleRisposta(GaraConPuntoRisposta):
    """Configurazione completa e modifiche nella proiezione."""

    elementi_modificati: dict[str, list[ElementoModificatoRisposta]]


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
    def verifica_campi_modificati(
        self,
    ) -> typing.Self:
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
    creata_il: typing.Any

    model_config = pydantic.ConfigDict(from_attributes=True)


class StatoGaraRisposta(pydantic.BaseModel):
    """Stato temporale attualmente proiettato di una gara."""

    iniziata: bool
    iniziata_il: dt.datetime | None
    sospesa: bool
    terminata: bool
    terminata_il: dt.datetime | None


@app.get("/api/gare", response_model=list[GaraRisposta])
async def elenca_gare() -> list[GaraRisposta]:
    """Elenca le gare ordinate dalla più recente."""
    gare = await mersenne_backend.persistenza.gara.Gara.all().order_by("-id")
    risultati = []
    for gara in gare:
        punto_proiezione = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara.id,
                None,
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
                    "blocco_incremento_punti_problema_dopo_soluzioni_corrette": configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette,  # noqa: E501
                    "incremento_punti_problema_per_risposta_errata": (
                        configurazione.incremento_punti_problema_per_risposta_errata
                    ),
                    "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette": configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette,  # noqa: E501
                    "max_risposte_errate_per_squadra_per_incremento_punti_problema": (  # noqa: E501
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
        punto_proiezione = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara.id,
                None,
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
                    "blocco_incremento_punti_problema_dopo_soluzioni_corrette": configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette,  # noqa: E501
                    "incremento_punti_problema_per_risposta_errata": (
                        configurazione.incremento_punti_problema_per_risposta_errata
                    ),
                    "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette": configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette,  # noqa: E501
                    "max_risposte_errate_per_squadra_per_incremento_punti_problema": (  # noqa: E501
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
            "blocco_incremento_punti_problema_dopo_soluzioni_corrette": configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette,  # noqa: E501
            "incremento_punti_problema_per_risposta_errata": (
                configurazione.incremento_punti_problema_per_risposta_errata
            ),
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette": configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette,  # noqa: E501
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


@app.get("/api/gare/{gara_id}", response_model=GaraConPuntoRisposta)
async def leggi_gara(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
) -> GaraConPuntoRisposta:
    """Legge una gara con la configurazione effettiva corrente."""
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    return GaraConPuntoRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza,
            tempo=punto_proiezione.tempo,
        ),
        dati=await _leggi_gara(gara_id, utente, punto_proiezione),
    )


@app.post(
    "/api/gare/{gara_id}/incrementale",
    response_model=GaraIncrementaleRisposta,
)
async def leggi_gara_incrementale(
    gara_id: int,
    richiesta: RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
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
    elementi_modificati: dict[str, list[ElementoModificatoRisposta]] = {}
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
        elementi_modificati["dati"] = costruisci_elementi_modificati(
            [dati],
            [dati_iniziali],
            lambda elemento: {"gara_id": elemento.id},
        )
    return GaraIncrementaleRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza,
            tempo=punto_finale.tempo,
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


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
        intervallo_incremento_punti_problema_secondi=(
            dati.intervallo_incremento_punti_problema_secondi
        ),
        incremento_punti_problema_per_intervallo=dati.incremento_punti_problema_per_intervallo,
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
    await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.create(
        gara=gara,
    )
    return GaraRisposta.model_validate(gara)


@app.post(
    "/api/gare/{gara_id}/revisioni-parametri",
    response_model=RevisioneGaraRisposta,
    status_code=201,
)
async def revisiona_parametri_gara(
    gara_id: int,
    dati: RevisioneGaraCreazione,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> RevisioneGaraRisposta:
    """Registra parametri nuovi senza sovrascrivere la storia della gara."""
    campi_modificati = tuple(
        sorted(dati.model_fields_set - {"revisione_precedente_id"})
    )
    valori = dati.model_dump(
        exclude={"revisione_precedente_id"},
        exclude_unset=True,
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
                precedente = await (
                    mersenne_backend.persistenza.gara.RevisioneGara.filter(
                        id=dati.revisione_precedente_id,
                        gara_id=gara_id,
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
                        "La prima revisione non può avere una revisione "
                        "precedente"
                    ),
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
                        id=dati.revisione_precedente_id,
                        gara_id=gara_id,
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
                    sequenza=None,
                    tempo=None,
                ),
            )
        )
        valori_configurazione = dataclasses.asdict(configurazione_effettiva)
        valori_configurazione.update(valori)
        try:
            mersenne_backend.dominio.gara.Gara(**valori_configurazione)
        except (TypeError, ValueError) as errore:
            raise fastapi.HTTPException(
                status_code=422,
                detail=str(errore),
            ) from errore
        sequenza = await (
            mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        revisione = await (
            mersenne_backend.persistenza.gara.RevisioneGara
        ).create(
            using_db=connessione,
            gara_id=gara_id,
            inseritore_id=amministratore.id,
            sequenza=sequenza,
            revisione_precedente_id=revisione_precedente_id,
            campi_modificati=campi_modificati,
            **valori,
        )
    return RevisioneGaraRisposta.model_validate(revisione)


@app.get(
    "/api/gare/{gara_id}/revisioni-parametri",
    response_model=list[RevisioneGaraRisposta],
)
async def elenca_revisioni_parametri_gara(
    gara_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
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


@app.delete("/api/gare/{gara_id}", status_code=204)
async def elimina_gara(
    gara_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> None:
    """Cancella definitivamente una gara e tutti i dati associati."""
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
        await gara.delete(using_db=connessione)


@app.get("/api/gare/{gara_id}/stato", response_model=StatoGaraRisposta)
async def leggi_stato_gara(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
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
        if await mersenne_backend.persistenza.tempo.gara_iniziata(gara_id):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara è già iniziata"
            )
        iniziata_il = dt.datetime.now(dt.UTC)
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        await mersenne_backend.persistenza.tempo.StatoGara.create(
            using_db=connessione,
            gara_id=gara_id,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
            avvenuto_il=iniziata_il,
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
            await mersenne_backend.persistenza.tempo.gara_iniziata(gara_id)
        ):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara non è iniziata"
            )
        if await mersenne_backend.persistenza.tempo.gara_sospesa(gara_id):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara è già sospesa"
            )
        sospesa_il = dt.datetime.now(dt.UTC)
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        await mersenne_backend.persistenza.tempo.StatoGara.create(
            using_db=connessione,
            gara_id=gara_id,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.SOSPENSIONE,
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
        if not (await mersenne_backend.persistenza.tempo.gara_sospesa(gara_id)):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara non è sospesa"
            )
        ripresa_il = dt.datetime.now(dt.UTC)
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        await mersenne_backend.persistenza.tempo.StatoGara.create(
            using_db=connessione,
            gara_id=gara_id,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.RIPRESA,
            avvenuto_il=ripresa_il,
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
        if await mersenne_backend.persistenza.tempo.StatoGara.filter(
            gara_id=gara_id,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
        ).exists():
            raise fastapi.HTTPException(
                status_code=409,
                detail="Gli inserimenti dei jolly sono già terminati",
            )
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        await mersenne_backend.persistenza.tempo.StatoGara.create(
            using_db=connessione,
            gara_id=gara_id,
            amministratore_id=amministratore.id,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
            avvenuto_il=dt.datetime.now(dt.UTC),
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
        if await mersenne_backend.persistenza.tempo.gara_terminata(gara_id):
            raise fastapi.HTTPException(
                status_code=409, detail="La gara è già terminata"
            )
        terminata_il = dt.datetime.now(dt.UTC)
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        await mersenne_backend.persistenza.tempo.StatoGara.create(
            using_db=connessione,
            gara_id=gara_id,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
            avvenuto_il=terminata_il,
            sequenza=sequenza,
        )


@app.post("/api/gare/{gara_id}/reset", status_code=204)
async def reset_gara(
    gara_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> None:
    """Cancella gli eventi e lo stato temporale di una gara."""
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
        await (
            mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.filter(
                gara_id=gara_id
            )
            .using_db(connessione)
            .delete()
        )
        await (
            mersenne_backend.persistenza.bonus_manuale.BonusManuale.filter(
                gara_id=gara_id
            )
            .using_db(connessione)
            .delete()
        )
        await (
            mersenne_backend.persistenza.jolly.RevisioneJolly.filter(
                gara_id=gara_id
            )
            .using_db(connessione)
            .delete()
        )
        await (
            mersenne_backend.persistenza.jolly.Jolly.filter(gara_id=gara_id)
            .using_db(connessione)
            .delete()
        )
        await (
            mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
                gara_id=gara_id
            )
            .using_db(connessione)
            .delete()
        )
        await (
            mersenne_backend.persistenza.consegna.Consegna.filter(
                gara_id=gara_id
            )
            .using_db(connessione)
            .delete()
        )
        await (
            mersenne_backend.persistenza.tempo.StatoGara.filter(gara_id=gara_id)
            .using_db(connessione)
            .delete()
        )
        ultime_revisioni = []
        for modello_revisione in (
            mersenne_backend.persistenza.gara.RevisioneGara,
            mersenne_backend.persistenza.problema.RevisioneUnariaProblema,
            mersenne_backend.persistenza.problema.RevisioneMultiariaProblema,
            mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra,
            mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra,
        ):
            revisione = await (
                modello_revisione.filter(gara_id=gara_id)
                .using_db(connessione)
                .order_by("-sequenza")
                .first()
            )
            if revisione is not None:
                ultime_revisioni.append(revisione.sequenza)
        await (
            mersenne_backend.persistenza.sequenza_gara.SequenzaGara.filter(
                gara_id=gara_id
            )
            .using_db(connessione)
            .update(ultima=max(ultime_revisioni, default=0))
        )


# Modelli e API problemi.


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

    punto_corrente: PuntoCorrenteRisposta
    dati: list[ProblemaRisposta]


class ProblemiIncrementaleRisposta(ProblemiRisposta):
    """Problemi completi e modifiche nella proiezione."""

    elementi_modificati: dict[str, list[ElementoModificatoRisposta]]


class ProblemaCreazione(pydantic.BaseModel):
    """Dati necessari per creare un problema."""

    nome: str = pydantic.Field(min_length=1, max_length=200)
    risposta_corretta: int = pydantic.Field(ge=0, le=9999)
    valore_iniziale: int = pydantic.Field(default=20, ge=0)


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
    creata_il: typing.Any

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
    creata_il: typing.Any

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
    await _verifica_oscuramento_pubblico(gara_id, utente, punto_proiezione)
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


@app.get(
    "/api/gare/{gara_id}/problemi",
    response_model=ProblemiRisposta,
)
async def elenca_problemi(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
) -> ProblemiRisposta:
    """Elenca i problemi correnti di una gara."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    return ProblemiRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza,
            tempo=punto_proiezione.tempo,
        ),
        dati=await _elenca_problemi(gara_id, utente, punto_proiezione),
    )


@app.post(
    "/api/gare/{gara_id}/problemi/incrementale",
    response_model=ProblemiIncrementaleRisposta,
)
async def elenca_problemi_incrementale(
    gara_id: int,
    richiesta: RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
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
    elementi_modificati: dict[str, list[ElementoModificatoRisposta]] = {}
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
        elementi_modificati["dati"] = costruisci_elementi_modificati(
            dati,
            dati_iniziali,
            lambda elemento: {"problema_id": elemento.id},
        )
    return ProblemiIncrementaleRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza,
            tempo=punto_finale.tempo,
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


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
        numero_successivo = (
            await mersenne_backend.persistenza.problema.Problema.filter(
                gara_id=gara_id
            )
            .using_db(connessione)
            .count()
            + 1
        )
        problema = await mersenne_backend.persistenza.problema.Problema.create(
            using_db=connessione,
            gara_id=gara_id,
            num=numero_successivo,
            nome=dati.nome,
            risposta_corretta=dati.risposta_corretta,
            valore_iniziale=dati.valore_iniziale,
        )
    return ProblemaRisposta.model_validate(problema)


@app.post(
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
        fastapi.Depends(amministratore_autenticato),
    ],
) -> RevisioneProblemaRisposta:
    """Registra parametri nuovi senza sovrascrivere la storia."""
    async with tortoise.transactions.in_transaction() as connessione:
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
            elemento
            for elemento in problemi_effettivi
            if elemento.id == problema_id
        )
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
                    422,
                    "Il numero deve appartenere alla numerazione corrente",
                )
        ultime_revisioni: dict[int, tuple[str | None, int | None]] = {}
        revisioni_multiarie_gara = await (
            mersenne_backend.persistenza.problema.RevisioneMultiariaProblema.filter(
                gara_id=gara_id,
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
                    gara_id=gara_id,
                    problema_id=problema_effettivo.id,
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
                ultime_revisioni[problema_effettivo.id] = (
                    "unaria",
                    ultima.id,
                )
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
                422,
                "La revisione precedente non è l'ultima del problema",
            )
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        if altro_problema is not None:
            revisione = await mersenne_backend.persistenza.problema.RevisioneMultiariaProblema.create(  # noqa: E501
                using_db=connessione,
                gara_id=gara_id,
                inseritore_id=amministratore.id,
                problemi_id=[problema_id, altro_problema.id],
                num=[dati.num, problema_corrente.num],
                nomi=[dati.nome, None],
                risposte_corrette=[dati.risposta_corretta, None],
                valori_iniziali=[dati.valore_iniziale, None],
                sequenza=sequenza,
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
            revisione = await mersenne_backend.persistenza.problema.RevisioneUnariaProblema.create(  # noqa: E501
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
                sequenza=sequenza,
            )
        try:
            punto_candidato = (
                await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                    gara_id,
                    mersenne_backend.dominio.punto_gara.PuntoGara(
                        sequenza=sequenza,
                    ),
                    connessione=connessione,
                )
            )
            await mersenne_backend.persistenza.problema.proietta_problemi(
                gara_id,
                punto_candidato,
                connessione=connessione,
            )
        except ValueError as errore:
            raise fastapi.HTTPException(422, str(errore)) from errore
    if altro_problema is not None:
        return RevisioneMultiariaProblemaRisposta.model_validate(revisione)
    return RevisioneUnariaProblemaRisposta.model_validate(revisione)


@app.get(
    "/api/gare/{gara_id}/problemi/{problema_id}/revisioni-parametri",
    response_model=list[RevisioneProblemaRisposta],
)
async def elenca_revisioni_parametri_problema(
    gara_id: int,
    problema_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> list[RevisioneProblemaRisposta]:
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
    revisioni_unarie = await (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema.filter(
            gara_id=gara_id,
            problema_id=problema_id,
        ).order_by("sequenza")
    )
    revisioni_multiarie = await (
        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema.filter(
            gara_id=gara_id,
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


class SquadraRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica di una squadra."""

    id: int
    num: int
    nome: str
    ospite: bool

    model_config = pydantic.ConfigDict(from_attributes=True)


class SquadreRisposta(pydantic.BaseModel):
    """Squadre e punto autorevole della proiezione."""

    punto_corrente: PuntoCorrenteRisposta
    dati: list[SquadraRisposta]


class SquadreIncrementaleRisposta(SquadreRisposta):
    """Squadre complete e modifiche nella proiezione."""

    elementi_modificati: dict[str, list[ElementoModificatoRisposta]]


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
    def verifica_campo_modificato(
        self,
    ) -> typing.Self:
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
    creata_il: typing.Any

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
    creata_il: typing.Any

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
    await _verifica_oscuramento_pubblico(gara_id, utente, punto_proiezione)
    squadre = await mersenne_backend.persistenza.squadra.proietta_squadre(
        gara_id, punto_proiezione=punto_proiezione
    )
    return [SquadraRisposta.model_validate(squadra) for squadra in squadre]


@app.get(
    "/api/gare/{gara_id}/squadre",
    response_model=SquadreRisposta,
)
async def elenca_squadre(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
) -> SquadreRisposta:
    """Elenca le squadre correnti di una gara."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    return SquadreRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza,
            tempo=punto_proiezione.tempo,
        ),
        dati=await _elenca_squadre(gara_id, utente, punto_proiezione),
    )


@app.post(
    "/api/gare/{gara_id}/squadre/incrementale",
    response_model=SquadreIncrementaleRisposta,
)
async def elenca_squadre_incrementale(
    gara_id: int,
    richiesta: RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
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
    elementi_modificati: dict[str, list[ElementoModificatoRisposta]] = {}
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
        elementi_modificati["dati"] = costruisci_elementi_modificati(
            dati,
            dati_iniziali,
            lambda elemento: {"squadra_id": elemento.id},
        )
    return SquadreIncrementaleRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza,
            tempo=punto_finale.tempo,
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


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
    response_model=RevisioneSquadraRisposta,
    status_code=201,
)
async def revisiona_parametri_squadra(
    gara_id: int,
    squadra_id: int,
    dati: RevisioneSquadraCreazione,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> RevisioneSquadraRisposta:
    """Registra una modifica amministrativa di una squadra."""
    async with tortoise.transactions.in_transaction() as connessione:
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
            elemento
            for elemento in squadre_effettive
            if elemento.id == squadra_id
        )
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
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        if altra_squadra is not None:
            revisione = await (
                mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra
            ).create(
                using_db=connessione,
                gara_id=gara_id,
                amministratore_id=amministratore.id,
                squadre_id=[squadra_id, altra_squadra.id],
                num=[dati.num, squadra_effettiva.num],
                nomi=[dati.nome, None],
                ospiti=[dati.ospite, None],
                sequenza=sequenza,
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
            ).create(
                using_db=connessione,
                gara_id=gara_id,
                squadra_id=squadra_id,
                amministratore_id=amministratore.id,
                num=dati.num if "num" in dati.model_fields_set else None,
                nome=dati.nome if "nome" in dati.model_fields_set else None,
                ospite=dati.ospite
                if "ospite" in dati.model_fields_set
                else None,
                sequenza=sequenza,
                revisione_precedente_tipo=richiesto[0],
                revisione_precedente_id=richiesto[1],
            )
        try:
            punto_candidato = (
                await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                    gara_id,
                    mersenne_backend.dominio.punto_gara.PuntoGara(
                        sequenza=sequenza,
                    ),
                    connessione=connessione,
                )
            )
            await mersenne_backend.persistenza.squadra.proietta_squadre(
                gara_id,
                punto_candidato,
                connessione=connessione,
            )
        except ValueError as errore:
            raise fastapi.HTTPException(422, str(errore)) from errore
    if altra_squadra is not None:
        return RevisioneMultiariaSquadraRisposta.model_validate(revisione)
    return RevisioneUnariaSquadraRisposta.model_validate(revisione)


@app.get(
    "/api/gare/{gara_id}/squadre/{squadra_id}/revisioni-parametri",
    response_model=list[RevisioneSquadraRisposta],
)
async def elenca_revisioni_parametri_squadra(
    gara_id: int,
    squadra_id: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> list[RevisioneSquadraRisposta]:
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
    revisioni_unarie = await (
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.filter(
            gara_id=gara_id,
            squadra_id=squadra_id,
        ).order_by("sequenza")
    )
    revisioni_multiarie = await (
        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra.filter(
            gara_id=gara_id,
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

    punto_corrente: PuntoCorrenteRisposta
    dati: list[ConsegnaRisposta]


class ConsegneIncrementaleRisposta(ConsegneRisposta):
    """Consegne complete e modifiche nella proiezione."""

    elementi_modificati: dict[str, list[ElementoModificatoRisposta]]


class RevisioneConsegnaCreazione(pydantic.BaseModel):
    """Dati necessari per registrare una revisione di una consegna."""

    tipo: mersenne_backend.persistenza.consegna.TipoRevisioneConsegna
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
    risposta_consegnata: int | None
    sequenza: int
    tempo_gara_millisecondi: int | None
    creata_il: typing.Any

    model_config = pydantic.ConfigDict(from_attributes=True)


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
            await mersenne_backend.persistenza.tempo.gara_terminata(
                gara_id, connessione=connessione
            )
            and utente.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
        ):
            raise fastapi.HTTPException(
                status_code=409,
                detail="La gara è terminata per gli inseritori",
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
            sequenza=sequenza,
            tempo_gara_millisecondi=int(tempo_gara.total_seconds() * 1000),
            consegnata_il=consegnata_il,
        )
    consegna_effettiva = next(
        consegna_proiettata
        for consegna_proiettata in await mersenne_backend.persistenza.consegna.proietta_consegne(  # noqa: E501
            gara_id,
            await mersenne_backend.persistenza.problema.proietta_problemi(
                gara_id,
                punto_proiezione=await mersenne_backend.persistenza.tempo.risolvi_punto_gara(  # noqa: E501
                    gara_id,
                    mersenne_backend.dominio.punto_gara.PuntoGara(),
                ),
            ),
            punto_proiezione=await mersenne_backend.persistenza.tempo.risolvi_punto_gara(  # noqa: E501
                gara_id,
                mersenne_backend.dominio.punto_gara.PuntoGara(),
            ),
        )
        if consegna_proiettata.id == consegna.id
    )
    if consegna_effettiva.corretta is None:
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
        fastapi.Depends(utente_autenticato_se_presente),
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
    await _verifica_oscuramento_pubblico(gara_id, utente, punto_proiezione)
    problemi = sorted(
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara_id, punto_proiezione=punto_proiezione
        ),
        key=lambda problema: problema.num,
    )
    consegne_proiettate = (
        await mersenne_backend.persistenza.consegna.proietta_consegne(
            gara_id,
            problemi,
            punto_proiezione,
        )
    )
    consegne_effettive = {
        consegna.id: consegna for consegna in consegne_proiettate
    }
    risultato: list[ConsegnaRisposta] = []
    mostra_dati_riservati = utente is not None
    for consegna in consegne:
        consegna_effettiva = consegne_effettive.get(consegna.id)
        if consegna_effettiva is None:
            continue
        if consegna_effettiva.corretta is None:
            raise RuntimeError(
                "La proiezione ha prodotto una consegna senza esito"
            )
        risultato.append(
            ConsegnaRisposta(
                id=consegna.id,
                gara_id=gara_id,
                squadra_id=consegna.squadra.id,
                problema_id=consegna.problema.id,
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


@app.get(
    "/api/gare/{gara_id}/consegne",
    response_model=ConsegneRisposta,
)
async def elenca_consegne(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
) -> ConsegneRisposta:
    """Restituisce le consegne correnti nell'ordine autorevole della gara."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    return ConsegneRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza,
            tempo=punto_proiezione.tempo,
        ),
        dati=await _elenca_consegne(gara_id, utente, punto_proiezione),
    )


@app.post(
    "/api/gare/{gara_id}/consegne/incrementale",
    response_model=ConsegneIncrementaleRisposta,
)
async def elenca_consegne_incrementale(
    gara_id: int,
    richiesta: RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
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
    elementi_modificati: dict[str, list[ElementoModificatoRisposta]] = {}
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
        elementi_modificati["dati"] = costruisci_elementi_modificati(
            dati,
            dati_iniziali,
            lambda elemento: {"consegna_id": elemento.id},
        )
    return ConsegneIncrementaleRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza,
            tempo=punto_finale.tempo,
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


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
        if dati.risposta_consegnata is None:
            raise fastapi.HTTPException(
                status_code=422,
                detail="Una modifica deve contenere una risposta",
            )
    else:
        if (
            dati.risposta_consegnata is not None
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
                id=consegna_id,
                gara_id=gara_id,
            )
            .using_db(connessione)
            .select_for_update()
            .get_or_none()
        )
        if consegna is None:
            raise fastapi.HTTPException(
                status_code=404,
                detail="Consegna non trovata",
            )
        squadra_consegna = (
            mersenne_backend.persistenza.squadra.Squadra.filter(
                id=consegna.__dict__["squadra_id"],
                inseritori=inseritore,
            )
            .using_db(connessione)
            .exists()
        )
        if (
            inseritore.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
            and (
                consegna.__dict__["inseritore_id"] != inseritore.id
                or not await squadra_consegna
            )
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
            and await mersenne_backend.persistenza.tempo.gara_terminata(
                gara_id, connessione=connessione
            )
        ):
            raise fastapi.HTTPException(
                status_code=409,
                detail="La gara è terminata per gli inseritori",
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
                consegna.tempo_gara_millisecondi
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
            if tempo_gara_attuale is None or tempo_gara_millisecondi > int(
                tempo_gara_attuale.total_seconds() * 1000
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
            risposta_consegnata=dati.risposta_consegnata,
            sequenza=sequenza,
            tempo_gara_millisecondi=tempo_gara_millisecondi,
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
    await _verifica_oscuramento_pubblico(
        gara_id,
        utente,
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara_id, None
        ),
    )
    revisioni = await (
        mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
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

    punto_corrente: PuntoCorrenteRisposta
    dati: list[JollyRisposta]


class JollyIncrementaleRisposta(JollyRispostaConPunto):
    """Jolly completi e modifiche nella proiezione."""

    elementi_modificati: dict[str, list[ElementoModificatoRisposta]]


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
    tipo: mersenne_backend.persistenza.jolly.TipoRevisioneJolly
    problema_id: int
    tempo_gara: dt.timedelta
    sequenza: int
    creata_il: typing.Any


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
                status_code=409,
                detail="La gara è terminata per gli inseritori",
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
        if await (
            mersenne_backend.persistenza.jolly.Jolly.filter(
                gara_id=gara_id, squadra_id=squadra_id
            )
            .using_db(connessione)
            .exists()
        ):
            raise fastapi.HTTPException(
                status_code=409,
                detail="La squadra ha già un jolly",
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


async def _elenca_jolly(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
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
    await _verifica_oscuramento_pubblico(gara_id, utente, punto_proiezione)
    jolly_effettivi = await mersenne_backend.persistenza.jolly.proietta_jolly(
        gara_id, punto_proiezione=punto_proiezione
    )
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
                squadra_id=typing.cast(
                    "int", jolly_persistito.__dict__["squadra_id"]
                ),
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


@app.get(
    "/api/gare/{gara_id}/jolly",
    response_model=JollyRispostaConPunto,
)
async def elenca_jolly(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
) -> JollyRispostaConPunto:
    """Elenca i jolly correnti nell'ordine della cronologia."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    return JollyRispostaConPunto(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza,
            tempo=punto_proiezione.tempo,
        ),
        dati=await _elenca_jolly(gara_id, utente, punto_proiezione),
    )


@app.post(
    "/api/gare/{gara_id}/jolly/incrementale",
    response_model=JollyIncrementaleRisposta,
)
async def elenca_jolly_incrementale(
    gara_id: int,
    richiesta: RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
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
    elementi_modificati: dict[str, list[ElementoModificatoRisposta]] = {}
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
        elementi_modificati["dati"] = costruisci_elementi_modificati(
            dati,
            dati_iniziali,
            lambda elemento: {"jolly_id": elemento.id},
        )
    return JollyIncrementaleRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza,
            tempo=punto_finale.tempo,
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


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
    """Registra una modifica del jolly senza cancellare il dato originale."""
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
        squadra_jolly_id = typing.cast("int", jolly.__dict__["squadra_id"])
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
            if not await (
                mersenne_backend.persistenza.squadra.Squadra.filter(
                    id=typing.cast("int", jolly.__dict__["squadra_id"]),
                    inseritori=utente,
                )
                .using_db(connessione)
                .exists()
            ):
                raise fastapi.HTTPException(
                    status_code=403,
                    detail="Inseritore non assegnato alla squadra del jolly",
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
                and consegna.problema_id == dati.problema_id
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
            jolly.tempo_gara_millisecondi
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
        if tempo_gara_attuale is None or tempo_gara_millisecondi > int(
            tempo_gara_attuale.total_seconds() * 1000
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
        revisione = await mersenne_backend.persistenza.jolly.RevisioneJolly.create(  # noqa: E501
            using_db=connessione,
            gara_id=gara_id,
            jolly_id=jolly_id,
            inseritore_id=utente.id,
            tipo=mersenne_backend.persistenza.jolly.TipoRevisioneJolly.MODIFICA,
            problema_id=dati.problema_id,
            tempo_gara_millisecondi=tempo_gara_millisecondi,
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
    await _verifica_oscuramento_pubblico(
        gara_id,
        utente,
        punto_proiezione,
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
            problema_id=revisione.problema_id,
            tempo_gara=dt.timedelta(
                milliseconds=revisione.tempo_gara_millisecondi
            ),
            sequenza=revisione.sequenza,
            creata_il=revisione.creata_il,
        )
        for revisione in revisioni
    ]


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
                gara_id=gara_id,
                jolly_id=jolly_id,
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
        )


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
    creato_il: typing.Any

    model_config = pydantic.ConfigDict(from_attributes=True)


class BonusManualiRisposta(pydantic.BaseModel):
    """Bonus manuali e punto autorevole della proiezione."""

    punto_corrente: PuntoCorrenteRisposta
    dati: list[BonusManualeRisposta]


class BonusManualiIncrementaleRisposta(BonusManualiRisposta):
    """Bonus manuali completi e modifiche nella proiezione."""

    elementi_modificati: dict[str, list[ElementoModificatoRisposta]]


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
    tipo: mersenne_backend.persistenza.bonus_manuale.TipoRevisioneBonusManuale
    punti: int | None
    tempo_gara: dt.timedelta | None
    sequenza: int
    creata_il: typing.Any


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


async def _elenca_bonus_manuali(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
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
    await _verifica_oscuramento_pubblico(gara_id, utente, punto_proiezione)
    bonus_effettivi = (
        await mersenne_backend.persistenza.bonus_manuale.proietta_bonus_manuali(
            gara_id, punto_proiezione=punto_proiezione
        )
    )
    mostra_dati_riservati = utente is not None
    risultato = []
    for bonus_effettivo in bonus_effettivi:
        bonus_manuale = bonus_per_id[bonus_effettivo.id]
        risultato.append(
            BonusManualeRisposta(
                id=bonus_manuale.id,
                gara_id=gara_id,
                squadra_id=typing.cast(
                    "int", bonus_manuale.__dict__["squadra_id"]
                ),
                inseritore_id=(
                    typing.cast("int", bonus_manuale.__dict__["inseritore_id"])
                    if mostra_dati_riservati
                    else None
                ),
                punti=bonus_effettivo.punti,
                tempo_gara=bonus_effettivo.tempo_gara,
                sequenza=bonus_manuale.sequenza,
                creato_il=bonus_manuale.creato_il,
            )
        )
    return risultato


@app.get(
    "/api/gare/{gara_id}/bonus-manuali",
    response_model=BonusManualiRisposta,
)
async def elenca_bonus_manuali(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
) -> BonusManualiRisposta:
    """Elenca i bonus manuali correnti nell'ordine della cronologia."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    return BonusManualiRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza,
            tempo=punto_proiezione.tempo,
        ),
        dati=await _elenca_bonus_manuali(gara_id, utente, punto_proiezione),
    )


@app.post(
    "/api/gare/{gara_id}/bonus-manuali/incrementale",
    response_model=BonusManualiIncrementaleRisposta,
)
async def elenca_bonus_manuali_incrementale(
    gara_id: int,
    richiesta: RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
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
    elementi_modificati: dict[str, list[ElementoModificatoRisposta]] = {}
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
        elementi_modificati["dati"] = costruisci_elementi_modificati(
            dati,
            dati_iniziali,
            lambda elemento: {"bonus_manuale_id": elemento.id},
        )
    return BonusManualiIncrementaleRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza,
            tempo=punto_finale.tempo,
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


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
        tempo_gara_millisecondi = (
            dati.tempo_gara_millisecondi
            if dati.tempo_gara_millisecondi is not None
            else (
                bonus.tempo_gara_millisecondi
                if precedente is None
                else precedente.tempo_gara_millisecondi
            )
        )
        tempo_gara_attuale = (
            mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
                await mersenne_backend.persistenza.tempo.cronologia_dominio(
                    gara_id, connessione=connessione
                ),
                dt.datetime.now(dt.UTC),
            )
        )
        if tempo_gara_attuale is None or tempo_gara_millisecondi > int(
            tempo_gara_attuale.total_seconds() * 1000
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
        revisione = await mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.create(  # noqa: E501
            using_db=connessione,
            gara_id=gara_id,
            bonus_id=bonus_id,
            inseritore_id=amministratore.id,
            tipo=mersenne_backend.persistenza.bonus_manuale.TipoRevisioneBonusManuale.MODIFICA,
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
    await _verifica_oscuramento_pubblico(
        gara_id,
        utente,
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara_id, None
        ),
    )
    revisioni = await mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.filter(  # noqa: E501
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
                gara_id=gara_id,
                bonus_id=bonus_id,
            )
            .using_db(connessione)
            .order_by("-sequenza")
            .first()
        )
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara_id, connessione
            )
        )
        await mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.create(  # noqa: E501
            using_db=connessione,
            gara_id=gara_id,
            bonus_id=bonus.id,
            inseritore_id=amministratore.id,
            tipo=mersenne_backend.persistenza.bonus_manuale.TipoRevisioneBonusManuale.ELIMINAZIONE,
            punti=None,
            tempo_gara_millisecondi=None,
            sequenza=sequenza,
            revisione_precedente=precedente,
        )


# Modelli e API classifiche.


class ContatoriSquadraRisposta(pydantic.BaseModel):
    """Contatori di una squadra per un problema."""

    risposte_corrette: int
    risposte_errate: int
    punti_problema: int
    penalita_punti_per_risposte_errate: int
    sequenza_prima_risposta_corretta: int | None
    bonus_punti_per_ordine_risposte_corrette: int
    ha_jolly: bool | None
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

    punto_corrente: PuntoCorrenteRisposta
    dati: list[ClassificaSquadraRisposta]


def costruisci_elementi_modificati(
    elementi: typing.Sequence[typing.Any],
    elementi_precedenti: typing.Sequence[typing.Any],
    identifica: typing.Callable[[typing.Any], dict[str, int]],
) -> list[ElementoModificatoRisposta]:
    """Confronta gli elementi ai due punti della proiezione."""
    elementi_per_identificatore = {
        tuple(identifica(elemento).items()): elemento.model_dump()
        for elemento in elementi
    }
    elementi_precedenti_per_identificatore = {
        tuple(identifica(elemento).items()): elemento.model_dump()
        for elemento in elementi_precedenti
    }
    risultato: list[ElementoModificatoRisposta] = []
    for identificatore in sorted(
        set(elementi_per_identificatore)
        | set(elementi_precedenti_per_identificatore)
    ):
        valori = elementi_per_identificatore.get(identificatore, {})
        valori_precedenti = elementi_precedenti_per_identificatore.get(
            identificatore, {}
        )
        if valori != valori_precedenti:
            risultato.append(
                ElementoModificatoRisposta(
                    identificatore=dict(identificatore),
                    valori_precedenti={
                        campo: valori_precedenti.get(campo)
                        for campo in set(valori) | set(valori_precedenti)
                        if valori_precedenti.get(campo) != valori.get(campo)
                    },
                )
            )
    return risultato


class ClassificaSquadreIncrementaleRisposta(ClassificaSquadreRisposta):
    """Classifica completa e squadre modificate nella proiezione."""

    elementi_modificati: dict[str, list[ElementoModificatoRisposta]]


class ClassificaUnicaRisposta(pydantic.BaseModel):
    """Dati coerenti per le modalità unica e a scorrimento."""

    punto_corrente: PuntoCorrenteRisposta
    classifica_squadre: list[ClassificaSquadraRisposta]
    stato_problemi: list[StatoProblemaSquadraRisposta]
    contatori_problemi: list[ContatoriProblemaRisposta]
    punteggi_problemi: list[PunteggioProblemaRisposta]


class ClassificaUnicaIncrementaleRisposta(ClassificaUnicaRisposta):
    """Dati completi e modifiche delle viste aggregate."""

    elementi_modificati: dict[str, list[ElementoModificatoRisposta]]


class ContatoriProblemiRisposta(pydantic.BaseModel):
    """Contatori dei problemi e punto autorevole della proiezione."""

    punto_corrente: PuntoCorrenteRisposta
    dati: list[ContatoriProblemaRisposta]


class ContatoriProblemiIncrementaleRisposta(ContatoriProblemiRisposta):
    """Contatori completi e modifiche nella proiezione."""

    elementi_modificati: dict[str, list[ElementoModificatoRisposta]]


class StatoProblemiRisposta(pydantic.BaseModel):
    """Stato dei problemi e punto autorevole della proiezione."""

    punto_corrente: PuntoCorrenteRisposta
    dati: list[StatoProblemaSquadraRisposta]


class StatoProblemiIncrementaleRisposta(StatoProblemiRisposta):
    """Stato completo e modifiche dei problemi nella proiezione."""

    elementi_modificati: dict[str, list[ElementoModificatoRisposta]]


class PunteggiProblemiRisposta(pydantic.BaseModel):
    """Punteggi dei problemi e punto autorevole della proiezione."""

    punto_corrente: PuntoCorrenteRisposta
    dati: list[PunteggioProblemaRisposta]


class PunteggiProblemiIncrementaleRisposta(PunteggiProblemiRisposta):
    """Punteggi completi e modifiche nella proiezione."""

    elementi_modificati: dict[str, list[ElementoModificatoRisposta]]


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


@app.get(
    "/api/gare/{gara_id}/contatori-problemi",
    response_model=ContatoriProblemiRisposta,
)
async def elenca_contatori_problemi(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
) -> ContatoriProblemiRisposta:
    """Restituisce i contatori correnti di tutti i problemi della gara."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    await _verifica_oscuramento_pubblico(gara_id, utente, punto_proiezione)
    dati_contatori = await _prepara_dati_contatori_problemi(
        gara_id, punto_proiezione
    )
    squadre_jolly_visibili = await _squadre_jolly_visibili(
        gara_id, utente, punto_proiezione
    )
    dati = _elenca_contatori_problemi(
        dati_contatori,
        squadre_jolly_visibili,
    )
    return ContatoriProblemiRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza,
            tempo=punto_proiezione.tempo,
        ),
        dati=dati,
    )


@app.post(
    "/api/gare/{gara_id}/contatori-problemi/incrementale",
    response_model=ContatoriProblemiIncrementaleRisposta,
)
async def elenca_contatori_problemi_incrementale(
    gara_id: int,
    richiesta: RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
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
    await _verifica_oscuramento_pubblico(gara_id, utente, punto_finale)
    squadre_jolly_visibili_finali = await _squadre_jolly_visibili(
        gara_id, utente, punto_finale
    )
    dati_contatori_finali = await _prepara_dati_contatori_problemi(
        gara_id, punto_finale
    )
    dati = _elenca_contatori_problemi(
        dati_contatori_finali, squadre_jolly_visibili_finali
    )
    elementi_modificati: dict[str, list[ElementoModificatoRisposta]] = {}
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
        await _verifica_oscuramento_pubblico(gara_id, utente, punto_iniziale)
        squadre_jolly_visibili_iniziali = await _squadre_jolly_visibili(
            gara_id, utente, punto_iniziale
        )
        dati_iniziali = _elenca_contatori_problemi(
            await _prepara_dati_contatori_problemi(gara_id, punto_iniziale),
            squadre_jolly_visibili_iniziali,
        )
        elementi_modificati["dati"] = costruisci_elementi_modificati(
            dati,
            dati_iniziali,
            lambda elemento: {"problema_id": elemento.problema_id},
        )
    return ContatoriProblemiIncrementaleRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza,
            tempo=punto_finale.tempo,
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
                )
            )
    return risultato


@app.get(
    "/api/gare/{gara_id}/stato-problemi",
    response_model=StatoProblemiRisposta,
)
async def elenca_stato_problemi(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
) -> StatoProblemiRisposta:
    """Restituisce lo stato corrente di ogni problema per ogni squadra."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    await _verifica_oscuramento_pubblico(gara_id, utente, punto_proiezione)
    dati_contatori = await _prepara_dati_contatori_problemi(
        gara_id, punto_proiezione
    )
    dati = _elenca_stato_problemi(
        dati_contatori,
        await _squadre_jolly_visibili(gara_id, utente, punto_proiezione),
    )
    return StatoProblemiRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza,
            tempo=punto_proiezione.tempo,
        ),
        dati=dati,
    )


@app.post(
    "/api/gare/{gara_id}/stato-problemi/incrementale",
    response_model=StatoProblemiIncrementaleRisposta,
)
async def elenca_stato_problemi_incrementale(
    gara_id: int,
    richiesta: RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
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
    await _verifica_oscuramento_pubblico(
        gara_id,
        utente,
        punto_finale,
    )
    squadre_jolly_visibili_finali = await _squadre_jolly_visibili(
        gara_id, utente, punto_finale
    )
    dati_contatori_finali = await _prepara_dati_contatori_problemi(
        gara_id, punto_finale
    )
    dati = _elenca_stato_problemi(
        dati_contatori_finali, squadre_jolly_visibili_finali
    )
    elementi_modificati: dict[str, list[ElementoModificatoRisposta]] = {}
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
        await _verifica_oscuramento_pubblico(gara_id, utente, punto_iniziale)
        squadre_jolly_visibili_iniziali = await _squadre_jolly_visibili(
            gara_id, utente, punto_iniziale
        )
        dati_iniziali = _elenca_stato_problemi(
            await _prepara_dati_contatori_problemi(gara_id, punto_iniziale),
            squadre_jolly_visibili_iniziali,
        )
        elementi_modificati["dati"] = costruisci_elementi_modificati(
            dati,
            dati_iniziali,
            lambda elemento: {
                "squadra_id": elemento.squadra_id,
                "problema_id": elemento.problema_id,
            },
        )
    return StatoProblemiIncrementaleRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza,
            tempo=punto_finale.tempo,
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


@app.get(
    "/api/gare/{gara_id}/punteggi-problemi",
    response_model=PunteggiProblemiRisposta,
)
async def elenca_punteggi_problemi(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
) -> PunteggiProblemiRisposta:
    """Restituisce i punteggi correnti di tutti i problemi della gara."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    await _verifica_oscuramento_pubblico(gara_id, utente, punto_proiezione)
    dati_contatori = await _prepara_dati_contatori_problemi(
        gara_id, punto_proiezione
    )
    dati = _elenca_punteggi_problemi(dati_contatori)
    return PunteggiProblemiRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza,
            tempo=punto_proiezione.tempo,
        ),
        dati=dati,
    )


@app.post(
    "/api/gare/{gara_id}/punteggi-problemi/incrementale",
    response_model=PunteggiProblemiIncrementaleRisposta,
)
async def elenca_punteggi_problemi_incrementale(
    gara_id: int,
    richiesta: RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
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
    await _verifica_oscuramento_pubblico(
        gara_id,
        utente,
        punto_finale,
    )
    dati_contatori_finali = await _prepara_dati_contatori_problemi(
        gara_id, punto_finale
    )
    dati = _elenca_punteggi_problemi(dati_contatori_finali)
    elementi_modificati: dict[str, list[ElementoModificatoRisposta]] = {}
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
        elementi_modificati["dati"] = costruisci_elementi_modificati(
            dati,
            dati_iniziali,
            lambda elemento: {"problema_id": elemento.problema_id},
        )
    return PunteggiProblemiIncrementaleRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza,
            tempo=punto_finale.tempo,
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


async def _elenca_classifica_squadre_gara(
    gara_id: int,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> list[ClassificaSquadraRisposta]:
    """Restituisce la classifica pubblica calcolata dal dominio."""
    gara = await mersenne_backend.persistenza.gara.Gara.get_or_none(id=gara_id)
    if gara is None:
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    risultato = await mersenne_backend.persistenza.punteggio.calcola_dati_classifica_squadre_gara(  # noqa: E501
        gara_id, punto_proiezione
    )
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


@app.get(
    "/api/gare/{gara_id}/classifica-squadre",
    response_model=ClassificaSquadreRisposta,
)
async def elenca_classifica_squadre_gara(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
) -> ClassificaSquadreRisposta:
    """Restituisce la classifica corrente delle squadre."""
    if not await mersenne_backend.persistenza.gara.Gara.exists(id=gara_id):
        raise fastapi.HTTPException(status_code=404, detail="Gara non trovata")
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    await _verifica_oscuramento_pubblico(gara_id, utente, punto_proiezione)
    dati = await _elenca_classifica_squadre_gara(
        gara_id,
        punto_proiezione,
    )
    return ClassificaSquadreRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza,
            tempo=punto_proiezione.tempo,
        ),
        dati=dati,
    )


@app.post(
    "/api/gare/{gara_id}/classifica-squadre/incrementale",
    response_model=ClassificaSquadreIncrementaleRisposta,
)
async def elenca_classifica_squadre_gara_incrementale(
    gara_id: int,
    richiesta: RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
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
    await _verifica_oscuramento_pubblico(gara_id, utente, punto_finale)
    dati = await _elenca_classifica_squadre_gara(gara_id, punto_finale)
    elementi_modificati: dict[str, list[ElementoModificatoRisposta]] = {}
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
        await _verifica_oscuramento_pubblico(gara_id, utente, punto_iniziale)
        dati_iniziali = await _elenca_classifica_squadre_gara(
            gara_id, punto_iniziale
        )
        elementi_modificati["dati"] = costruisci_elementi_modificati(
            dati,
            dati_iniziali,
            lambda elemento: {"squadra_id": elemento.squadra_id},
        )
    return ClassificaSquadreIncrementaleRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_finale.sequenza,
            tempo=punto_finale.tempo,
        ),
        dati=dati,
        elementi_modificati=elementi_modificati,
    )


async def _elenca_dati_classifica_unica(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> ClassificaUnicaRisposta:
    """Restituisce i dati coerenti per unica e scorrimento."""
    dati_contatori = await _prepara_dati_contatori_problemi(
        gara_id, punto_proiezione
    )
    squadre_jolly_visibili = await _squadre_jolly_visibili(
        gara_id, utente, punto_proiezione
    )
    classifica_squadre = await _elenca_classifica_squadre_gara(
        gara_id, punto_proiezione
    )
    stato_problemi = _elenca_stato_problemi(
        dati_contatori, squadre_jolly_visibili
    )
    contatori_problemi = _elenca_contatori_problemi(
        dati_contatori, squadre_jolly_visibili
    )
    punteggi_problemi = _elenca_punteggi_problemi(dati_contatori)
    return ClassificaUnicaRisposta(
        punto_corrente=PuntoCorrenteRisposta(
            sequenza=punto_proiezione.sequenza,
            tempo=punto_proiezione.tempo,
        ),
        classifica_squadre=classifica_squadre,
        stato_problemi=stato_problemi,
        contatori_problemi=contatori_problemi,
        punteggi_problemi=punteggi_problemi,
    )


@app.get(
    "/api/gare/{gara_id}/classifica-unica",
    response_model=ClassificaUnicaRisposta,
)
async def elenca_dati_classifica_unica(
    gara_id: int,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
    ],
) -> ClassificaUnicaRisposta:
    """Restituisce i dati correnti coerenti per unica e scorrimento."""
    punto_proiezione = await (
        mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara_id)
    )
    await _verifica_oscuramento_pubblico(gara_id, utente, punto_proiezione)
    return await _elenca_dati_classifica_unica(
        gara_id, utente, punto_proiezione
    )


@app.post(
    "/api/gare/{gara_id}/classifica-unica/incrementale",
    response_model=ClassificaUnicaIncrementaleRisposta,
)
async def elenca_dati_classifica_unica_incrementale(
    gara_id: int,
    richiesta: RichiestaProiezioneIncrementale,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente | None,
        fastapi.Depends(utente_autenticato_se_presente),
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
    await _verifica_oscuramento_pubblico(
        gara_id, utente, punto_finale_persistente
    )
    dati = await _elenca_dati_classifica_unica(
        gara_id,
        utente,
        punto_finale_persistente,
    )
    elementi_modificati: dict[str, list[ElementoModificatoRisposta]] = {}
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
        await _verifica_oscuramento_pubblico(
            gara_id, utente, punto_iniziale_persistente
        )
        dati_iniziali = await _elenca_dati_classifica_unica(
            gara_id,
            utente,
            punto_iniziale_persistente,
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
            elementi_modificati[nome_sezione] = costruisci_elementi_modificati(
                elementi,
                elementi_iniziali,
                identifica,
            )
    return ClassificaUnicaIncrementaleRisposta(
        punto_corrente=PuntoCorrenteRisposta(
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


@app.get("/api/health")
async def health() -> dict[str, str]:
    """Restituisce lo stato minimo del backend."""
    return {"stato": "ok"}
