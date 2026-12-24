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
import tortoise.backends.base.client
import tortoise.exceptions
import tortoise.transactions

import mersenne_backend.config.impostazioni
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.limite_tentativi
import mersenne_backend.persistenza.squadra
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
    if sessione is None or not sessione.utente.utilizzabile:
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


async def verifica_amministratore_in_transazione(
    sessione: mersenne_backend.persistenza.utente.SessioneUtente,
    connessione: tortoise.backends.base.client.TransactionalDBClient,
    id_utente_da_bloccare: int | None = None,
    id_utenti_aggiuntivi_da_bloccare: list[int] | None = None,
) -> mersenne_backend.persistenza.utente.Utente:
    """Rilegge sessione e ruolo amministrativo nel confine di scrittura."""
    try:
        amministratore = await (
            mersenne_backend.persistenza.utente.verifica_sessione_in_transazione
        )(
            sessione.utente.id,
            sessione.id,
            connessione,
            id_utente_da_bloccare,
            id_utenti_aggiuntivi_da_bloccare,
        )
    except mersenne_backend.persistenza.utente.ModificaAccountNonAutorizzata:
        raise fastapi.HTTPException(
            status_code=401, detail="Sessione non valida o revocata"
        ) from None
    if (
        amministratore.ruolo
        is not mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
    ):
        raise fastapi.HTTPException(
            status_code=403,
            detail="I privilegi amministrativi non sono più attivi",
        )
    return amministratore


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
    ruolo: mersenne_backend.persistenza.utente.RuoloUtente | None
    gestione: mersenne_backend.persistenza.utente.GestioneAccount
    attivo: bool
    puo_modificare_dati: bool
    puo_cambiare_password: bool
    puo_modificare_ruolo: bool
    puo_modificare_attivazione: bool

    model_config = pydantic.ConfigDict(from_attributes=True)


class CambioPasswordProprio(pydantic.BaseModel):
    """Password corrente e nuova password dell'utente autenticato."""

    password_corrente: PasswordNormalizzata = pydantic.Field(
        min_length=1,
        max_length=mersenne_backend.sicurezza.password.LUNGHEZZA_MASSIMA_PASSWORD_LOGIN,
        repr=False,
    )
    nuova_password: PasswordNormalizzata = pydantic.Field(
        min_length=mersenne_backend.sicurezza.password.LUNGHEZZA_MINIMA_PASSWORD,
        max_length=mersenne_backend.sicurezza.password.LUNGHEZZA_MASSIMA_PASSWORD,
        repr=False,
    )


class CambioPasswordAmministrativo(pydantic.BaseModel):
    """Nuova password assegnata dall'amministratore a un account ordinario."""

    nuova_password: PasswordNormalizzata = pydantic.Field(
        min_length=mersenne_backend.sicurezza.password.LUNGHEZZA_MINIMA_PASSWORD,
        max_length=mersenne_backend.sicurezza.password.LUNGHEZZA_MASSIMA_PASSWORD,
        repr=False,
    )


class UtenteModifica(pydantic.BaseModel):
    """Campi modificabili dall'amministratore su un account ordinario."""

    nome_utente: str | None = pydantic.Field(
        default=None, min_length=1, max_length=150
    )
    ruolo: mersenne_backend.persistenza.utente.RuoloUtente | None = None


class AttivazioneUtente(pydantic.BaseModel):
    """Stato di attivazione desiderato per un account ordinario."""

    attivo: bool


def rappresenta_utente(
    utente: mersenne_backend.persistenza.utente.Utente,
    amministratore: bool,
    proprio_account: bool = False,
) -> UtenteRisposta:
    """Espone dati dell'account e operazioni consentite sul relativo tipo."""
    account_ordinario = (
        utente.gestione
        == mersenne_backend.persistenza.utente.GestioneAccount.ORDINARIA
    )
    puo_amministrare = amministratore and account_ordinario
    return UtenteRisposta(
        id=utente.id,
        nome_utente=utente.nome_utente,
        ruolo=utente.ruolo,
        gestione=utente.gestione,
        attivo=utente.attivo,
        puo_modificare_dati=puo_amministrare,
        puo_cambiare_password=puo_amministrare
        or (proprio_account and account_ordinario),
        puo_modificare_ruolo=puo_amministrare,
        puo_modificare_attivazione=puo_amministrare,
    )


async def verifica_assegnazione_operativa(
    gara_id: int,
    sessione: mersenne_backend.persistenza.utente.SessioneUtente,
    id_squadre: typing.Collection[int],
    connessione: tortoise.backends.base.client.TransactionalDBClient,
) -> mersenne_backend.persistenza.utente.Utente:
    """Verifica sessione, ruolo corrente e assegnazioni nella transazione."""
    try:
        utente = await (
            mersenne_backend.persistenza.utente.verifica_sessione_in_transazione
        )(sessione.utente.id, sessione.id, connessione)
    except mersenne_backend.persistenza.utente.ModificaAccountNonAutorizzata:
        raise fastapi.HTTPException(
            status_code=401, detail="Sessione non valida"
        ) from None
    if (
        utente.ruolo
        == mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
    ):
        return utente
    # La guardia resta fail-closed se verranno aggiunti altri ruoli umani.
    if (
        utente.ruolo
        is not mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE
    ):  # pragma: no cover - ruoli validi: amministratore o inseritore
        raise fastapi.HTTPException(
            status_code=403, detail="Utente non autorizzato a inserire risposte"
        )
    assegnato_alla_gara = await (
        mersenne_backend.persistenza.gara.Gara.filter(
            id=gara_id, inseritori=utente
        )
        .using_db(connessione)
        .exists()
    )
    if not assegnato_alla_gara:
        raise fastapi.HTTPException(
            status_code=403, detail="Inseritore non assegnato alla gara"
        )
    if not id_squadre:
        return utente
    squadre_assegnate = set(
        await mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=gara_id, id__in=set(id_squadre), inseritori=utente
        )
        .using_db(connessione)
        .values_list("id", flat=True)
    )
    if squadre_assegnate != set(id_squadre):
        raise fastapi.HTTPException(
            status_code=403,
            detail="Inseritore non assegnato a tutte le squadre richieste",
        )
    return utente


async def _verifica_password_con_limite(
    nome_utente: str,
    hash_password: str | None,
    password: str,
    richiesta: fastapi.Request,
) -> bool:
    """Conta l'accesso e verifica la credenziale fuori dall'event loop."""
    origine = richiesta.client.host if richiesta.client is not None else None

    async def verifica_soglie() -> None:
        risultato = await (
            mersenne_backend.persistenza.limite_tentativi
        ).registra_tentativo_accesso(
            nome_utente,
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
        return await (
            mersenne_backend.sicurezza.crittografia.verifica_password_non_bloccante
        )(hash_password, password, prima_elaborazione=verifica_soglie)
    except mersenne_backend.sicurezza.crittografia.CodaCrittograficaEsaurita:
        raise fastapi.HTTPException(
            status_code=503,
            detail="Autenticazione temporaneamente sovraccarica",
            headers={"Retry-After": "1"},
        ) from None


@router.post("/api/autenticazione/login", response_model=TokenRisposta)
async def login(dati: LoginDati, richiesta: fastapi.Request) -> TokenRisposta:
    """Autentica un utente e restituisce un token bearer firmato."""
    utente = await mersenne_backend.persistenza.utente.Utente.get_or_none(
        nome_utente=dati.nome_utente
    )
    password_valida = await _verifica_password_con_limite(
        dati.nome_utente,
        utente.hash_password
        if utente is not None and utente.autenticabile and utente.attivo
        else None,
        dati.password,
        richiesta,
    )
    if (
        not password_valida
        or utente is None
        or not utente.utilizzabile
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


@router.get("/api/utenti/me", response_model=UtenteRisposta)
async def leggi_proprio_utente(
    utente: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(utente_autenticato),
    ],
) -> UtenteRisposta:
    """Restituisce profilo e operazioni disponibili sull'account corrente."""
    return rappresenta_utente(
        utente,
        amministratore=(
            utente.ruolo
            == mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
        ),
        proprio_account=True,
    )


@router.get("/api/utenti", response_model=list[UtenteRisposta])
async def elenca_utenti(
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
    cerca: str | None = fastapi.Query(
        default=None, min_length=1, max_length=150
    ),
    ruolo: mersenne_backend.persistenza.utente.RuoloUtente | None = None,
    gestione: mersenne_backend.persistenza.utente.GestioneAccount | None = None,
    attivo: bool | None = None,
) -> list[UtenteRisposta]:
    """Elenca gli account con filtri amministrativi facoltativi."""
    del amministratore
    query = mersenne_backend.persistenza.utente.Utente.all()
    if cerca is not None:
        query = query.filter(nome_utente__icontains=cerca)
    if ruolo is not None:
        query = query.filter(ruolo=ruolo)
    if gestione is not None:
        query = query.filter(gestione=gestione)
    if attivo is not None:
        query = query.filter(attivo=attivo)
    utenti = await query.order_by("nome_utente")
    return [
        rappresenta_utente(utente, amministratore=True) for utente in utenti
    ]


@router.get("/api/utenti/{id_utente}", response_model=UtenteRisposta)
async def leggi_utente(
    id_utente: int,
    amministratore: typing.Annotated[
        mersenne_backend.persistenza.utente.Utente,
        fastapi.Depends(amministratore_autenticato),
    ],
) -> UtenteRisposta:
    """Restituisce a un amministratore i dati non segreti di un account."""
    del amministratore
    utente = await mersenne_backend.persistenza.utente.Utente.get_or_none(
        id=id_utente
    )
    if utente is None:
        raise fastapi.HTTPException(
            status_code=404, detail="Utente non trovato"
        )
    return rappresenta_utente(utente, amministratore=True)


@router.patch("/api/utenti/{id_utente}", response_model=UtenteRisposta)
async def modifica_utente(
    id_utente: int,
    dati: UtenteModifica,
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(sessione_autenticata),
    ],
) -> UtenteRisposta:
    """Modifica nome o ruolo di un account ordinario."""
    if not dati.model_fields_set or not any(
        valore is not None for valore in dati.model_dump().values()
    ):
        raise fastapi.HTTPException(
            status_code=422, detail="Indicare almeno un dato da modificare"
        )
    try:
        utente = await (
            mersenne_backend.persistenza.utente.modifica_dati_account_ordinario
        )(
            sessione.utente.id,
            sessione.id,
            id_utente,
            dati.nome_utente,
            dati.ruolo,
        )
    except mersenne_backend.persistenza.utente.ModificaAccountNonAutorizzata:
        raise fastapi.HTTPException(
            status_code=409,
            detail=(
                "L'autorizzazione amministrativa è cambiata "
                "durante la richiesta"
            ),
        ) from None
    except ValueError:
        raise fastapi.HTTPException(
            status_code=409,
            detail="Gli account gestiti non sono modificabili tramite API",
        ) from None
    except tortoise.exceptions.IntegrityError:
        raise fastapi.HTTPException(
            status_code=409, detail="Il nome utente è già in uso"
        ) from None
    if utente is None:
        raise fastapi.HTTPException(
            status_code=404, detail="Utente non trovato"
        )
    return rappresenta_utente(utente, amministratore=True)


@router.put("/api/utenti/{id_utente}/attivazione", status_code=204)
async def modifica_attivazione_utente(
    id_utente: int,
    dati: AttivazioneUtente,
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(sessione_autenticata),
    ],
) -> None:
    """Attiva o disattiva in modo idempotente un account ordinario."""
    try:
        utente = await (
            mersenne_backend.persistenza.utente.modifica_attivazione_account_ordinario
        )(sessione.utente.id, sessione.id, id_utente, dati.attivo)
    except mersenne_backend.persistenza.utente.ModificaAccountNonAutorizzata:
        raise fastapi.HTTPException(
            status_code=409,
            detail=(
                "L'autorizzazione amministrativa è cambiata "
                "durante la richiesta"
            ),
        ) from None
    except ValueError:
        raise fastapi.HTTPException(
            status_code=409,
            detail="Gli account gestiti non sono modificabili tramite API",
        ) from None
    if utente is None:
        raise fastapi.HTTPException(
            status_code=404, detail="Utente non trovato"
        )


@router.put("/api/utenti/me/password", status_code=204)
async def cambia_propria_password(
    dati: CambioPasswordProprio,
    richiesta: fastapi.Request,
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(sessione_autenticata),
    ],
) -> None:
    """Cambia la password corrente dopo aver verificato quella attuale."""
    utente = sessione.utente
    if (
        utente.gestione
        != mersenne_backend.persistenza.utente.GestioneAccount.ORDINARIA
    ):
        raise fastapi.HTTPException(
            status_code=409,
            detail=(
                "La password di questo account è gestita dalla configurazione"
            ),
        )
    valida = await _verifica_password_con_limite(
        utente.nome_utente,
        utente.hash_password,
        dati.password_corrente,
        richiesta,
    )
    if not valida:
        raise fastapi.HTTPException(
            status_code=401, detail="Credenziali non valide"
        )
    if dati.password_corrente == dati.nuova_password:
        return
    hash_nuovo = await _crea_hash_per_api(dati.nuova_password)
    try:
        aggiornata = await (
            mersenne_backend.persistenza.utente.aggiorna_password_propria_e_revoca_sessioni
        )(utente.id, sessione.id, utente.hash_password, hash_nuovo)
    except mersenne_backend.persistenza.utente.ModificaAccountNonAutorizzata:
        raise fastapi.HTTPException(
            status_code=401, detail="Sessione non valida o revocata"
        ) from None
    if not aggiornata:
        raise fastapi.HTTPException(
            status_code=409,
            detail="Le credenziali sono cambiate durante la richiesta",
        )


@router.put("/api/utenti/{id_utente}/password", status_code=204)
async def cambia_password_amministrativo(
    id_utente: int,
    dati: CambioPasswordAmministrativo,
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(sessione_autenticata),
    ],
) -> None:
    """Cambia la password di un account ordinario come amministratore."""
    amministratore = sessione.utente
    if (
        amministratore.ruolo
        is not mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
    ):
        raise fastapi.HTTPException(
            status_code=403,
            detail="Sono necessari i privilegi di amministratore",
        )
    utente = await mersenne_backend.persistenza.utente.Utente.get_or_none(
        id=id_utente
    )
    if utente is None:
        raise fastapi.HTTPException(
            status_code=404, detail="Utente non trovato"
        )
    if (
        utente.gestione
        != mersenne_backend.persistenza.utente.GestioneAccount.ORDINARIA
        or not utente.autenticabile
        or utente.hash_password is None
    ):
        raise fastapi.HTTPException(
            status_code=409,
            detail=(
                "La password di questo account non è modificabile tramite API"
            ),
        )
    try:
        invariata = await (
            mersenne_backend.sicurezza.crittografia.verifica_password_non_bloccante
        )(utente.hash_password, dati.nuova_password)
    except mersenne_backend.sicurezza.crittografia.CodaCrittograficaEsaurita:
        raise fastapi.HTTPException(
            status_code=503,
            detail="Modifica password temporaneamente sovraccarica",
            headers={"Retry-After": "1"},
        ) from None
    if invariata:
        return
    hash_nuovo = await _crea_hash_per_api(dati.nuova_password)
    try:
        aggiornata = await (
            mersenne_backend.persistenza.utente.aggiorna_password_ordinaria_da_amministratore
        )(
            amministratore.id,
            sessione.id,
            utente.id,
            utente.hash_password,
            hash_nuovo,
        )
    except mersenne_backend.persistenza.utente.ModificaAccountNonAutorizzata:
        raise fastapi.HTTPException(
            status_code=409,
            detail=(
                "L'autorizzazione amministrativa è cambiata "
                "durante la richiesta"
            ),
        ) from None
    if not aggiornata:
        raise fastapi.HTTPException(
            status_code=409,
            detail="Le credenziali sono cambiate durante la richiesta",
        )


async def _crea_hash_per_api(password: str) -> str:
    """Deriva un hash rispettando la capacità crittografica condivisa."""
    try:
        return await (
            mersenne_backend.sicurezza.crittografia.crea_hash_password_non_bloccante
        )(password)
    except mersenne_backend.sicurezza.crittografia.CodaCrittograficaEsaurita:
        raise fastapi.HTTPException(
            status_code=503,
            detail="Modifica password temporaneamente sovraccarica",
            headers={"Retry-After": "1"},
        ) from None


@router.post("/api/utenti", response_model=UtenteRisposta, status_code=201)
async def crea_utente(
    dati: UtenteCreazione,
    sessione: typing.Annotated[
        mersenne_backend.persistenza.utente.SessioneUtente,
        fastapi.Depends(sessione_autenticata),
    ],
) -> UtenteRisposta:
    """Crea un utente, con ruolo scelto dall'amministratore."""
    if (
        sessione.utente.ruolo
        is not mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
    ):
        raise fastapi.HTTPException(
            status_code=403,
            detail="Sono necessari i privilegi di amministratore",
        )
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
    try:
        utente = await (
            mersenne_backend.persistenza.utente.crea_utente_ordinario_da_amministratore
        )(
            sessione.utente.id,
            sessione.id,
            dati.nome_utente,
            hash_password,
            dati.ruolo,
        )
    except mersenne_backend.persistenza.utente.ModificaAccountNonAutorizzata:
        raise fastapi.HTTPException(
            status_code=409,
            detail=(
                "L'autorizzazione amministrativa è cambiata "
                "durante la richiesta"
            ),
        ) from None
    except tortoise.exceptions.IntegrityError:
        raise fastapi.HTTPException(
            status_code=409, detail="Il nome utente è già in uso"
        ) from None
    return rappresenta_utente(utente, amministratore=True)
