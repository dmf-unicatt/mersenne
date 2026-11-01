# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Autenticazione, utenti e dipendenze FastAPI correlate."""

import typing

import fastapi
import fastapi.security
import pydantic

import mersenne_backend.config.impostazioni
import mersenne_backend.persistenza.utente

router = fastapi.APIRouter()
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
        mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD,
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


@router.post("/api/autenticazione/login", response_model=TokenRisposta)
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
        mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD,
        durata_secondi=3600,
    )
    return TokenRisposta(access_token=token)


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
