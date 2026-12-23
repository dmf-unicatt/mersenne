# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica gli endpoint e le dipendenze HTTP degli utenti."""

import asyncio
import threading
import typing

import fastapi
import pydantic
import pytest
import starlette.requests

if typing.TYPE_CHECKING:
    import httpx

import mersenne_backend.api.eccezioni
import mersenne_backend.api.utente
import mersenne_backend.config.impostazioni
import mersenne_backend.persistenza.limite_tentativi
import mersenne_backend.persistenza.utente
import mersenne_backend.sicurezza.crittografia
import mersenne_backend.sicurezza.limite_tentativi
import mersenne_backend.sicurezza.password
import mersenne_backend.sicurezza.token


@pytest.mark.anyio
async def test_token_valido_di_utente_inesistente_restituisce_401(
    client_pubblico: httpx.AsyncClient,
) -> None:
    """Un token firmato per un utente assente non autentica la richiesta."""
    token = mersenne_backend.sicurezza.token.crea_token(
        "utente-inesistente",
        mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET.get_secret_value(),
        3600,
    )
    risposta = await client_pubblico.post(
        "/api/utenti",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "nome_utente": "mai-creato",
            "password": "password-sintetica-lunga",
        },
    )

    assert risposta.status_code == 401
    assert risposta.json()["detail"] == "Utente non trovato"
    assert risposta.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.anyio
async def test_inseritore_non_crea_utenti(
    crea_inseritore: typing.Callable[..., typing.Awaitable[object]],
    crea_client_inseritore: typing.Callable[
        ..., typing.Awaitable[httpx.AsyncClient]
    ],
) -> None:
    """Un inseritore non può usare l'endpoint amministrativo degli utenti."""
    inseritore = await crea_inseritore("inseritore-utenti")
    client_inseritore = await crea_client_inseritore(inseritore)
    risposta = await client_inseritore.post(
        "/api/utenti",
        json={
            "nome_utente": "utente-non-creato",
            "password": "password-sintetica-lunga",
        },
    )

    assert risposta.status_code == 403
    assert not await mersenne_backend.persistenza.utente.Utente.exists(
        nome_utente="utente-non-creato"
    )


@pytest.mark.anyio
async def test_login_rifiuta_nome_utente_inesistente(
    client_pubblico: httpx.AsyncClient,
) -> None:
    """Il login rifiuta un nome utente che non esiste."""
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={"nome_utente": "utente-inesistente", "password": "password"},
    )

    assert risposta.status_code == 401
    assert risposta.json()["detail"] == "Credenziali non valide"
    assert risposta.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.anyio
async def test_login_rifiuta_password_errata_via_http(
    client_amministratore: httpx.AsyncClient, client_pubblico: httpx.AsyncClient
) -> None:
    """Il login HTTP rifiuta una password errata per un utente esistente."""
    del client_amministratore
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={"nome_utente": "admin", "password": "password-errata"},
    )

    assert risposta.status_code == 401
    assert risposta.json()["detail"] == "Credenziali non valide"
    assert risposta.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.anyio
async def test_login_falliti_usa_la_stessa_verifica_crittografica(
    client_amministratore: httpx.AsyncClient,
    client_pubblico: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Utente assente e password errata percorrono lo stesso verificatore."""
    del client_amministratore
    hash_verificati: list[str] = []

    async def verifica(
        hash_password: str,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        if prima_elaborazione is not None:
            await prima_elaborazione()
        del password
        hash_verificati.append(hash_password)
        return False

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica,
    )
    risposte = []
    for nome_utente in ("utente-inesistente", "admin"):
        risposte.append(
            await client_pubblico.post(
                "/api/autenticazione/login",
                json={"nome_utente": nome_utente, "password": "errata"},
            )
        )

    assert [risposta.status_code for risposta in risposte] == [401, 401]
    assert risposte[0].json() == risposte[1].json()
    assert len(hash_verificati) == 2
    assert hash_verificati[0] == (
        mersenne_backend.sicurezza.password.HASH_PASSWORD_UTENTE_ASSENTE
    )
    assert hash_verificati[1] != hash_verificati[0]


@pytest.mark.anyio
async def test_login_blocca_dopo_cinque_errori_e_non_divulga_dati(
    client_pubblico: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dopo cinque verifiche la password non raggiunge più PBKDF2."""
    verifiche = 0

    async def verifica(
        hash_password: str,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        if prima_elaborazione is not None:
            await prima_elaborazione()
        nonlocal verifiche
        del hash_password, password
        verifiche += 1
        return False

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica,
    )
    risposte = []
    for _ in range(6):
        risposte.append(
            await client_pubblico.post(
                "/api/autenticazione/login",
                json={
                    "nome_utente": "utente-limite-sintetico",
                    "password": "password-sintetica-errata",
                },
            )
        )

    assert [risposta.status_code for risposta in risposte] == [
        401,
        401,
        401,
        401,
        401,
        429,
    ]
    assert int(risposte[-1].headers["Retry-After"]) > 0
    assert "password-sintetica-errata" not in risposte[-1].text
    assert verifiche == 5


@pytest.mark.anyio
async def test_account_limitato_non_esegue_pbkdf2(
    client_amministratore: httpx.AsyncClient,
    client_pubblico: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il limite rifiuta ogni verifica successiva fino alla scadenza."""
    verifiche = 0

    async def verifica(
        hash_password: str,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        if prima_elaborazione is not None:
            await prima_elaborazione()
        nonlocal verifiche
        del hash_password
        verifiche += 1
        return (
            password
            == (
                mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD
            ).get_secret_value()
        )

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica,
    )
    for _ in range(5):
        risposta = await client_pubblico.post(
            "/api/autenticazione/login",
            json={"nome_utente": "admin", "password": "errata-sintetica"},
        )
        assert risposta.status_code == 401

    risposta_valida = await client_pubblico.post(
        "/api/autenticazione/login",
        json={
            "nome_utente": "admin",
            "password": (
                mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD
            ).get_secret_value(),
        },
    )

    assert risposta_valida.status_code == 429
    assert "access_token" not in risposta_valida.json()
    assert verifiche == 5
    del client_amministratore


@pytest.mark.anyio
async def test_origine_condivisa_limitata_rifiuta_prima_di_pbkdf2(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """L'origine oltre soglia è rifiutata prima della verifica password."""
    segreto = (
        mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET
    ).get_secret_value()
    for indice in range(
        mersenne_backend.sicurezza.limite_tentativi.LIMITE_TENTATIVI_ORIGINE
    ):
        esito = await (
            mersenne_backend.persistenza.limite_tentativi
        ).registra_tentativo_accesso(
            f"utente-proxy-{indice}", "192.0.2.50", segreto
        )
        assert esito.attesa_secondi is None

    verifiche = 0

    async def verifica(
        hash_password: str,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        if prima_elaborazione is not None:
            await prima_elaborazione()
        nonlocal verifiche
        del hash_password
        verifiche += 1
        return (
            password
            == (
                mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD
            ).get_secret_value()
        )

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica,
    )
    richiesta = starlette.requests.Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/autenticazione/login",
            "raw_path": b"/api/autenticazione/login",
            "query_string": b"",
            "headers": [],
            "client": ("192.0.2.50", 1234),
            "server": ("test", 80),
        }
    )

    with pytest.raises(fastapi.HTTPException) as errore:
        await mersenne_backend.api.utente.login(
            mersenne_backend.api.utente.LoginDati(
                nome_utente="admin", password="password-errata-sintetica"
            ),
            richiesta,
        )
    assert errore.value.status_code == 429
    assert errore.value.headers is not None
    assert 1 <= int(errore.value.headers["Retry-After"]) <= 30
    assert verifiche == 0
    righe_dopo = (
        await (mersenne_backend.persistenza.limite_tentativi)
        .FinestraTentativiAccesso.all()
        .count()
    )
    assert righe_dopo == (
        mersenne_backend.sicurezza.limite_tentativi.LIMITE_TENTATIVI_ORIGINE + 1
    )
    del client_amministratore


@pytest.mark.anyio
async def test_validazione_login_non_divulga_password_nei_log(
    client_pubblico: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Gli errori HTTP e i log non contengono la password ricevuta."""
    password_sintetica = "valore-riservato-sintetico-" + "x" * 1025
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={
            "nome_utente": "utente-sintetico",
            "password": password_sintetica,
        },
    )

    assert risposta.status_code == 422
    assert password_sintetica not in risposta.text
    assert password_sintetica not in caplog.text


@pytest.mark.anyio
async def test_coda_satura_rifiuta_prima_di_contare(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La coda satura rifiuta prima di registrare il tentativo."""
    del database

    async def verifica(
        hash_password: str,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        del hash_password, password, prima_elaborazione
        raise mersenne_backend.sicurezza.crittografia.CodaCrittograficaEsaurita(
            "saturazione sintetica"
        )

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica,
    )
    richiesta = starlette.requests.Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/autenticazione/login",
            "raw_path": b"/api/autenticazione/login",
            "query_string": b"",
            "headers": [],
            "client": ("192.0.2.60", 1234),
            "server": ("test", 80),
        }
    )

    with pytest.raises(fastapi.HTTPException) as errore:
        await mersenne_backend.api.utente.login(
            mersenne_backend.api.utente.LoginDati(
                nome_utente="utente-sintetico",
                password="password-sintetica-errata",
            ),
            richiesta,
        )

    assert errore.value.status_code == 503
    assert all(
        finestra.conteggio == 0
        for finestra in await (
            mersenne_backend.persistenza.limite_tentativi
        ).FinestraTentativiAccesso.all()
    )


@pytest.mark.anyio
async def test_annullamento_in_coda_non_registra_tentativo(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un annullamento in coda precede il conteggio del tentativo."""
    del database
    attivi = 0
    blocco = threading.Lock()
    quattro_attivi = threading.Event()
    rilascio = threading.Event()

    def operazione_occupata() -> int:
        nonlocal attivi
        with blocco:
            attivi += 1
            if attivi == 4:
                quattro_attivi.set()
        rilascio.wait(timeout=5)
        with blocco:
            attivi -= 1
        return 1

    async def verifica(
        hash_password: str,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        del hash_password, password
        return (
            await (
                mersenne_backend.sicurezza.crittografia._esegui_operazione_crittografica
            )(operazione_occupata, prima_elaborazione=prima_elaborazione)
            == 1
        )

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica,
    )
    occupazioni = [
        asyncio.create_task(
            mersenne_backend.sicurezza.crittografia._esegui_operazione_crittografica(
                operazione_occupata
            )
        )
        for _ in range(4)
    ]
    assert await asyncio.to_thread(quattro_attivi.wait, 5)
    richiesta = starlette.requests.Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/autenticazione/login",
            "raw_path": b"/api/autenticazione/login",
            "query_string": b"",
            "headers": [],
            "client": ("192.0.2.72", 1234),
            "server": ("test", 80),
        }
    )
    attivita = asyncio.create_task(
        mersenne_backend.api.utente.login(
            mersenne_backend.api.utente.LoginDati(
                nome_utente="utente-in-coda", password="password-sintetica"
            ),
            richiesta,
        )
    )
    for _ in range(1000):
        if (
            mersenne_backend.sicurezza.crittografia._limitatore_crittografico().richieste_in_attesa
            == 1
        ):
            break
        await asyncio.sleep(0.001)
    assert (
        mersenne_backend.sicurezza.crittografia._limitatore_crittografico().richieste_in_attesa
        == 1
    )
    attivita.cancel()
    with pytest.raises(asyncio.CancelledError):
        await attivita
    assert all(
        finestra.conteggio == 0
        for finestra in await (
            mersenne_backend.persistenza.limite_tentativi
        ).FinestraTentativiAccesso.all()
    )
    rilascio.set()
    assert await asyncio.gather(*occupazioni) == [1, 1, 1, 1]


@pytest.mark.anyio
async def test_annullamento_dopo_avvio_conserva_il_conteggio(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un tentativo ammesso resta conteggiato dopo l'annullamento."""
    del database
    iniziata = threading.Event()
    rilascio = threading.Event()

    def operazione_occupata() -> bool:
        iniziata.set()
        rilascio.wait(timeout=5)
        return False

    async def verifica(
        hash_password: str,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        del hash_password, password
        return await (
            mersenne_backend.sicurezza.crittografia._esegui_operazione_crittografica
        )(operazione_occupata, prima_elaborazione=prima_elaborazione)

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica,
    )
    richiesta = starlette.requests.Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/autenticazione/login",
            "raw_path": b"/api/autenticazione/login",
            "query_string": b"",
            "headers": [],
            "client": ("192.0.2.73", 1234),
            "server": ("test", 80),
        }
    )
    attivita = asyncio.create_task(
        mersenne_backend.api.utente.login(
            mersenne_backend.api.utente.LoginDati(
                nome_utente="utente-attivo", password="password-sintetica"
            ),
            richiesta,
        )
    )
    assert await asyncio.to_thread(iniziata.wait, 5)
    attivita.cancel()
    await asyncio.sleep(0)
    rilascio.set()
    with pytest.raises(asyncio.CancelledError):
        await attivita
    finestre = await (
        mersenne_backend.persistenza.limite_tentativi
    ).FinestraTentativiAccesso.all()
    assert len(finestre) == 2
    assert all(finestra.conteggio == 1 for finestra in finestre)


@pytest.mark.anyio
async def test_creazione_utente_satura_restituisce_503(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La creazione non persiste un utente se la coda crittografica è piena."""

    async def crea_hash(password: str) -> str:
        del password
        raise mersenne_backend.sicurezza.crittografia.CodaCrittograficaEsaurita(
            "saturazione sintetica"
        )

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "crea_hash_password_non_bloccante",
        crea_hash,
    )
    risposta = await client_amministratore.post(
        "/api/utenti",
        json={
            "nome_utente": "utente-coda-satura",
            "password": "password-sintetica-lunga",
        },
    )

    assert risposta.status_code == 503
    assert not await mersenne_backend.persistenza.utente.Utente.exists(
        nome_utente="utente-coda-satura"
    )


@pytest.mark.anyio
async def test_gestore_validazione_rifiuta_eccezioni_non_http() -> None:
    """Il gestore HTTP non accetta eccezioni di tipo estraneo."""
    richiesta = starlette.requests.Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/autenticazione/login",
            "raw_path": b"/api/autenticazione/login",
            "query_string": b"",
            "headers": [],
            "client": ("192.0.2.70", 1234),
            "server": ("test", 80),
        }
    )

    with pytest.raises(TypeError, match="errore di validazione"):
        await mersenne_backend.api.eccezioni.richiesta_non_valida(
            richiesta, RuntimeError("errore sintetico")
        )


@pytest.mark.anyio
async def test_gestore_validazione_rimuove_dati_riservati() -> None:
    """Errori personalizzati non riflettono credenziali ricevute."""
    segreto_sintetico = "segreto-di-prova-non-da-riflettere"
    richiesta = starlette.requests.Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/autenticazione/login",
            "raw_path": b"/api/autenticazione/login",
            "query_string": b"",
            "headers": [],
            "client": ("192.0.2.71", 1234),
            "server": ("test", 80),
        }
    )
    errore = fastapi.exceptions.RequestValidationError(
        [
            {
                "type": "value_error",
                "loc": ("body", segreto_sintetico, "password"),
                "input": segreto_sintetico,
                "ctx": {"error": ValueError(segreto_sintetico)},
                "msg": f"Valore rifiutato: {segreto_sintetico}",
            },
            {
                "type": "value_error",
                "loc": ("body", "elementi", 3, "password"),
                "input": segreto_sintetico,
                "ctx": {"error": ValueError(segreto_sintetico)},
                "msg": f"Valore rifiutato: {segreto_sintetico}",
            },
        ],
        body={"password": segreto_sintetico},
    )

    risposta = await mersenne_backend.api.eccezioni.richiesta_non_valida(
        richiesta, errore
    )

    assert risposta.status_code == 422
    assert segreto_sintetico.encode() not in bytes(risposta.body)
    assert b"Valore non valido" in risposta.body
    assert b"campo" in risposta.body


@pytest.mark.anyio
async def test_nome_utente_login_ha_lo_stesso_limite_della_creazione(
    client_pubblico: httpx.AsyncClient,
) -> None:
    """Il login rifiuta nomi oltre la lunghezza persistente massima."""
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={"nome_utente": "n" * 151, "password": "password-sintetica"},
    )

    assert risposta.status_code == 422


@pytest.mark.anyio
async def test_validazione_creazione_utente_non_divulga_password(
    client_amministratore: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    """La validazione di creazione non riporta la password in risposta o log."""
    password_sintetica = "valore-riservato-sintetico-" + "x" * 257
    risposta = await client_amministratore.post(
        "/api/utenti",
        json={
            "nome_utente": "utente-sintetico",
            "password": password_sintetica,
        },
    )

    assert risposta.status_code == 422
    assert password_sintetica not in risposta.text
    assert password_sintetica not in caplog.text


def test_modelli_http_normalizzano_unicode_prima_della_lunghezza() -> None:
    """Le forme canoniche equivalenti passano la stessa validazione."""
    password_composta = "a" * 14 + "é"
    password_decomposta = "a" * 14 + "e\u0301"

    dati_composti = mersenne_backend.api.utente.UtenteCreazione(
        nome_utente="utente-nfc", password=password_composta
    )
    dati_decomposti = mersenne_backend.api.utente.UtenteCreazione(
        nome_utente="utente-nfc", password=password_decomposta
    )

    assert dati_composti.password == dati_decomposti.password
    assert "password" not in repr(dati_composti)
    assert "password" not in repr(
        mersenne_backend.api.utente.LoginDati(
            nome_utente="utente-nfc", password=password_decomposta
        )
    )


@pytest.mark.parametrize(
    "modello",
    [
        mersenne_backend.api.utente.LoginDati,
        mersenne_backend.api.utente.UtenteCreazione,
    ],
)
def test_modelli_http_rifiutano_password_non_testuali(
    modello: type[pydantic.BaseModel],
) -> None:
    """Le password non testuali non sono convertite implicitamente."""
    with pytest.raises(pydantic.ValidationError):
        modello.model_validate(
            {"nome_utente": "utente-sintetico", "password": 7}
        )


@pytest.mark.anyio
async def test_login_riuscito_viene_conteggiato(
    client_amministratore: httpx.AsyncClient, client_pubblico: httpx.AsyncClient
) -> None:
    """Un login riuscito consuma un tentativo ammesso."""
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={
            "nome_utente": "admin",
            "password": (
                mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD
            ).get_secret_value(),
        },
    )
    finestre = await (
        mersenne_backend.persistenza.limite_tentativi
    ).FinestraTentativiAccesso.all()

    assert risposta.status_code == 200
    assert finestre
    assert all(finestra.conteggio == 1 for finestra in finestre)
    del client_amministratore


@pytest.mark.anyio
async def test_errore_durante_verifica_non_restituisce_quota(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un errore dopo l'ammissione non restituisce il conteggio."""
    del database

    async def verifica(
        hash_password: str,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        if prima_elaborazione is not None:
            await prima_elaborazione()
        del hash_password, password
        raise RuntimeError("errore sintetico di verifica")

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica,
    )
    richiesta = starlette.requests.Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/autenticazione/login",
            "raw_path": b"/api/autenticazione/login",
            "query_string": b"",
            "headers": [],
            "client": ("192.0.2.40", 1234),
            "server": ("test", 80),
        }
    )

    with pytest.raises(RuntimeError, match="errore sintetico"):
        await mersenne_backend.api.utente.login(
            mersenne_backend.api.utente.LoginDati(
                nome_utente="utente-errore-sintetico",
                password="password-sintetica-errata",
            ),
            richiesta,
        )

    finestre = await (
        mersenne_backend.persistenza.limite_tentativi
    ).FinestraTentativiAccesso.all()
    assert finestre
    assert all(finestra.conteggio == 1 for finestra in finestre)


@pytest.mark.anyio
async def test_login_restituisce_token_per_utente_valido(
    client_amministratore: httpx.AsyncClient, client_pubblico: httpx.AsyncClient
) -> None:
    """Il login HTTP restituisce un token per credenziali valide."""
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={
            "nome_utente": "admin",
            "password": (
                mersenne_backend.config.impostazioni.impostazioni.ADMIN_PASSWORD
            ).get_secret_value(),
        },
    )

    assert risposta.status_code == 200
    assert risposta.json()["access_token"]
    assert risposta.json()["token_type"] == "bearer"
    del client_amministratore


@pytest.mark.anyio
async def test_creazione_utente_rifiuta_nome_duplicato(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La creazione HTTP rifiuta un nome utente già presente."""
    dati = {
        "nome_utente": "inseritore-duplicato",
        "password": "password-sintetica-lunga",
    }
    prima = await client_amministratore.post("/api/utenti", json=dati)
    seconda = await client_amministratore.post("/api/utenti", json=dati)

    assert prima.status_code == 201
    assert seconda.status_code == 409
    assert (
        await mersenne_backend.persistenza.utente.Utente.filter(
            nome_utente="inseritore-duplicato"
        ).count()
        == 1
    )


@pytest.mark.anyio
async def test_login_rifiuta_credenziali_errate(
    client_pubblico: httpx.AsyncClient,
) -> None:
    """Il login rifiuta una password non valida."""
    risposta = await client_pubblico.post(
        "/api/autenticazione/login",
        json={"nome_utente": "admin", "password": "password-errata"},
    )
    assert risposta.status_code == 401


@pytest.mark.anyio
async def test_creazione_utente_hasha_la_password(database: None) -> None:
    """Un utente creato conserva il ruolo e non la password in chiaro."""
    del database
    amministratore = await (
        mersenne_backend.persistenza.utente.crea_amministratore_se_mancante(
            "password-amministratore"
        )
    )
    utente = await mersenne_backend.api.utente.crea_utente(
        mersenne_backend.api.utente.UtenteCreazione(
            nome_utente="inseritore", password="password-inseritore-sintetica"
        ),
        amministratore,
    )

    assert utente.nome_utente == "inseritore"
    assert (
        utente.ruolo
        == mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE
    )
    salvato = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="inseritore"
    )
    assert salvato.hash_password != "password-inseritore-sintetica"


def test_creazione_utente_rifiuta_password_fuori_limite() -> None:
    """Le nuove password hanno lunghezza limitata senza troncamento."""
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.api.utente.UtenteCreazione(
            nome_utente="utente-sintetico", password="breve"
        )
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.api.utente.UtenteCreazione(
            nome_utente="utente-sintetico", password="x" * 257
        )
