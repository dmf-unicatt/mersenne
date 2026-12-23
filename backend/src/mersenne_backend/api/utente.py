# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Autenticazione, utenti e dipendenze FastAPI correlate."""

import time
import typing

import fastapi
import fastapi.security
import pydantic

import mersenne_backend.config.impostazioni
import mersenne_backend.persistenza.limite_tentativi
import mersenne_backend.persistenza.utente
import mersenne_backend.sicurezza.crittografia
import mersenne_backend.sicurezza.password
import mersenne_backend.sicurezza.token

router = fastapi.APIRouter()
PasswordNormalizzata = typing.Annotated[
    str,
    pydantic.BeforeValidator(
        mersenne_backend.sicurezza.password.normalizza_password
    ),
]
sicurezza_bearer = fastapi.security.HTTPBearer(auto_error=False)


async def utente_autenticato(
    credenziali: typing.Annotated[
        fastapi.security.HTTPAuthorizationCredentials | None,
        fastapi.Depends(sicurezza_bearer),
    ],
) -> mersenne_backend.persistenza.utente.Utente:
    """Restituisce l'utente della sessione bearer persistente."""
    sessione = await sessione_autenticata(credenziali)
    return sessione.utente


async def sessione_autenticata(
    credenziali: typing.Annotated[
        fastapi.security.HTTPAuthorizationCredentials | None,
        fastapi.Depends(sicurezza_bearer),
    ],
) -> mersenne_backend.persistenza.utente.SessioneUtente:
    """Verifica il token e lo stato server-side della relativa sessione."""
    if credenziali is None or credenziali.scheme.lower() != "bearer":
        raise fastapi.HTTPException(
            status_code=401,
            detail="Autenticazione richiesta",
            headers={"WWW-Authenticate": "Bearer"},
        )
    dati_token = mersenne_backend.sicurezza.token.verifica_token(
        credenziali.credentials,
        mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET.get_secret_value(),
    )
    if dati_token is None:
        raise fastapi.HTTPException(
            status_code=401,
            detail="Token non valido o scaduto",
            headers={"WWW-Authenticate": "Bearer"},
        )
    sessione = await (
        mersenne_backend.persistenza.utente.SessioneUtente.filter(
            id=dati_token.id_sessione,
            utente_id=dati_token.id_utente,
            scade_il=dati_token.scade_il,
            scade_il__gt=int(time.time()),
            revocata_il__isnull=True,
        )
        .select_related("utente")
        .get_or_none()
    )
    if sessione is None or not sessione.utente.autenticabile:
        raise fastapi.HTTPException(
            status_code=401,
            detail="Sessione non valida o revocata",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return sessione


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
    ):  # pragma: no cover
        raise fastapi.HTTPException(
            status_code=403, detail="Utente non autorizzato a inserire risposte"
        )
    return utente


class LoginDati(pydantic.BaseModel):
    """Credenziali per ottenere un token di accesso."""

    nome_utente: str = pydantic.Field(min_length=1, max_length=150)
    password: PasswordNormalizzata = pydantic.Field(
        min_length=1,
        max_length=mersenne_backend.sicurezza.password.LUNGHEZZA_MASSIMA_PASSWORD_LOGIN,
        repr=False,
    )


class TokenRisposta(pydantic.BaseModel):
    """Token restituito dopo un'autenticazione riuscita."""

    access_token: str
    token_type: str = "bearer"


class SessioneRisposta(pydantic.BaseModel):
    """Metadati pubblici di una sessione, senza credenziali bearer."""

    id: pydantic.UUID4
    creata_il: int
    scade_il: int

    model_config = pydantic.ConfigDict(from_attributes=True)


class UtenteCreazione(pydantic.BaseModel):
    """Dati necessari per creare un utente."""

    nome_utente: str = pydantic.Field(min_length=1, max_length=150)
    password: PasswordNormalizzata = pydantic.Field(
        min_length=mersenne_backend.sicurezza.password.LUNGHEZZA_MINIMA_PASSWORD,
        max_length=mersenne_backend.sicurezza.password.LUNGHEZZA_MASSIMA_PASSWORD,
        repr=False,
    )
    ruolo: mersenne_backend.persistenza.utente.RuoloUtente = (
        mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE
    )


class UtenteRisposta(pydantic.BaseModel):
    """Rappresentazione pubblica di un utente."""

    id: int
    nome_utente: str
    ruolo: mersenne_backend.persistenza.utente.RuoloUtente

    model_config = pydantic.ConfigDict(from_attributes=True)


@router.post("/api/autenticazione/login", response_model=TokenRisposta)
async def login(dati: LoginDati, richiesta: fastapi.Request) -> TokenRisposta:
    """Autentica un utente e restituisce un token bearer firmato."""
    utente = await mersenne_backend.persistenza.utente.Utente.get_or_none(
        nome_utente=dati.nome_utente
    )
    origine = richiesta.client.host if richiesta.client is not None else None

    async def verifica_soglie() -> None:
        risultato = await (
            mersenne_backend.persistenza.limite_tentativi
        ).registra_tentativo_accesso(
            dati.nome_utente,
            origine,
            mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET.get_secret_value(),
        )
        if risultato.utente_limitato or risultato.origine_limitata:
            raise fastapi.HTTPException(
                status_code=429,
                detail="Troppi tentativi di autenticazione; riprova tra poco",
                headers={"Retry-After": str(risultato.attesa_secondi)},
            )

    try:
        password_valida = await (
            mersenne_backend.sicurezza.crittografia.verifica_password_non_bloccante
        )(
            utente.hash_password
            if utente is not None and utente.autenticabile
            else None,
            dati.password,
            prima_elaborazione=verifica_soglie,
        )
    except mersenne_backend.sicurezza.crittografia.CodaCrittograficaEsaurita:
        raise fastapi.HTTPException(
            status_code=503,
            detail="Autenticazione temporaneamente sovraccarica",
            headers={"Retry-After": "1"},
        ) from None
    if (
        not password_valida
        or utente is None
        or not utente.autenticabile
        or utente.hash_password is None
    ):
        raise fastapi.HTTPException(
            status_code=401,
            detail="Credenziali non valide",
            headers={"WWW-Authenticate": "Bearer"},
        )
    sessione = await (
        mersenne_backend.persistenza.utente.crea_sessione_dopo_login
    )(utente.id, utente.hash_password)
    if sessione is None:
        raise fastapi.HTTPException(
            status_code=401,
            detail="Credenziali non valide",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = mersenne_backend.sicurezza.token.crea_token(
        utente.id,
        sessione.id,
        mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET.get_secret_value(),
        sessione.scade_il,
    )
    return TokenRisposta(access_token=token)


@router.post("/api/autenticazione/logout", status_code=204)
async def logout(
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(sessione_autenticata),
    ],
) -> None:
    """Revoca la sessione bearer corrente sul server."""
    await mersenne_backend.persistenza.utente.revoca_sessione(
        sessione.utente.id, sessione.id
    )


@router.get(
    "/api/autenticazione/sessioni", response_model=list[SessioneRisposta]
)
async def sessioni_attive(
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(utente_autenticato),
    ],
) -> list[SessioneRisposta]:
    """Elenca i metadati delle sessioni attive dell'utente corrente."""
    sessioni = await mersenne_backend.persistenza.utente.SessioneUtente.filter(
        utente_id=utente.id,
        revocata_il__isnull=True,
        scade_il__gt=int(time.time()),
    ).order_by("creata_il")
    return [SessioneRisposta.model_validate(sessione) for sessione in sessioni]


@router.delete("/api/autenticazione/sessioni/{id_sessione}", status_code=204)
async def revoca_sessione(
    id_sessione: pydantic.UUID4,
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(utente_autenticato),
    ],
) -> None:
    """Revoca selettivamente una sessione dell'utente corrente."""
    revocata = await mersenne_backend.persistenza.utente.revoca_sessione(
        utente.id, id_sessione
    )
    if not revocata:
        raise fastapi.HTTPException(
            status_code=404, detail="Sessione non trovata"
        )


@router.post("/api/utenti", response_model=UtenteRisposta, status_code=201)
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
            status_code=409, detail="Il nome utente è già in uso"
        )
    try:
        hash_password = await (
            mersenne_backend.sicurezza.crittografia
        ).crea_hash_password_non_bloccante(dati.password)
    except mersenne_backend.sicurezza.crittografia.CodaCrittograficaEsaurita:
        raise fastapi.HTTPException(
            status_code=503,
            detail="Creazione utente temporaneamente sovraccarica",
            headers={"Retry-After": "1"},
        ) from None
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente=dati.nome_utente,
        hash_password=hash_password,
        ruolo=dati.ruolo,
    )
    return UtenteRisposta.model_validate(utente)
