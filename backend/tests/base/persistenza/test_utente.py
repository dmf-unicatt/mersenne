# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica la creazione dell'amministratore iniziale."""

import asyncio
import time
import typing

import pytest

import mersenne_backend.persistenza.utente
import mersenne_backend.sicurezza.crittografia
import mersenne_backend.sicurezza.password


@pytest.fixture
def crittografia_bootstrap_sintetica(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sostituisce PBKDF2 nei test delle sole regole di bootstrap."""

    async def crea_hash(password_configurata: str) -> str:
        return f"hash-bootstrap-sintetico:{password_configurata}"

    async def verifica_hash(
        hash_password: str,
        password_configurata: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        if prima_elaborazione is not None:
            await prima_elaborazione()
        return (
            hash_password == f"hash-bootstrap-sintetico:{password_configurata}"
        )

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "crea_hash_password_non_bloccante",
        crea_hash,
    )
    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica_hash,
    )


@pytest.mark.anyio
async def test_bootstrap_amministratore_aggiorna_solo_se_cambia_password(
    database: None, crittografia_bootstrap_sintetica: None
) -> None:
    """Il bootstrap segue la configurazione senza risaltare valori invariati."""
    del database
    del crittografia_bootstrap_sintetica
    amministratore = await (
        mersenne_backend.persistenza.utente.sincronizza_account_amministratore(
            "prima-password"
        )
    )
    hash_iniziale = amministratore.hash_password

    stesso_amministratore = await (
        mersenne_backend.persistenza.utente.sincronizza_account_amministratore(
            "prima-password"
        )
    )

    assert stesso_amministratore.id == amministratore.id
    assert stesso_amministratore.hash_password == hash_iniziale
    assert (
        stesso_amministratore.ruolo
        == mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
    )
    assert hash_iniziale == "hash-bootstrap-sintetico:prima-password"
    sessione_amministratore = (
        await mersenne_backend.persistenza.utente.SessioneUtente.create(
            utente=stesso_amministratore,
            creata_il=2_000_000_000,
            scade_il=2_000_003_600,
        )
    )
    account_ordinario = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="utente-ordinario-stabile",
        hash_password="hash-ordinario-sintetico",
    )
    sessione_ordinaria = (
        await mersenne_backend.persistenza.utente.SessioneUtente.create(
            utente=account_ordinario,
            creata_il=2_000_000_000,
            scade_il=2_000_003_600,
        )
    )

    amministratore_ruotato = await (
        mersenne_backend.persistenza.utente.sincronizza_account_amministratore(
            "seconda-password"
        )
    )

    assert amministratore_ruotato.id == amministratore.id
    assert amministratore_ruotato.hash_password != hash_iniziale
    assert amministratore_ruotato.hash_password == (
        "hash-bootstrap-sintetico:seconda-password"
    )
    await sessione_amministratore.refresh_from_db()
    await sessione_ordinaria.refresh_from_db()
    assert sessione_amministratore.revocata_il is not None
    assert sessione_ordinaria.revocata_il is None


@pytest.mark.anyio
async def test_bootstrap_giuria_con_zero_account_non_ne_crea(
    database: None,
) -> None:
    """La configurazione zero non crea utenti della giuria."""
    del database
    utenti = await (
        mersenne_backend.persistenza.utente.sincronizza_account_giuria
    )(0, "password-giuria-sintetica")

    assert utenti == []
    assert not await mersenne_backend.persistenza.utente.Utente.filter(
        nome_utente__startswith="giuria"
    ).exists()


@pytest.mark.anyio
async def test_bootstrap_giuria_disattiva_riduzioni_e_riattiva_identita(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La riduzione disattiva account stabili e l'aumento li riattiva."""
    del database
    account = (
        await mersenne_backend.persistenza.utente.sincronizza_account_giuria(
            2, "password-giuria-sintetica"
        )
    )
    hash_primo = account[0].hash_password
    hash_secondo = account[1].hash_password
    istante = int(time.time())
    sessioni = [
        await mersenne_backend.persistenza.utente.SessioneUtente.create(
            utente=utente, creata_il=istante, scade_il=istante + 3600
        )
        for utente in account
    ]

    numero_hash_generati = 0

    async def verifica_giuria_sintetica(
        hash_password: str,
        password_configurata: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        if prima_elaborazione is not None:
            await prima_elaborazione()
        del hash_password
        return password_configurata == "password-giuria-sintetica"

    async def crea_hash_giuria_sintetico(password_configurata: str) -> str:
        nonlocal numero_hash_generati
        numero_hash_generati += 1
        return (
            f"hash-giuria-ruotato-{numero_hash_generati}:{password_configurata}"
        )

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica_giuria_sintetica,
    )
    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "crea_hash_password_non_bloccante",
        crea_hash_giuria_sintetico,
    )
    stessi_account = await (
        mersenne_backend.persistenza.utente.sincronizza_account_giuria
    )(2, "password-giuria-sintetica")
    ridotti = await (
        mersenne_backend.persistenza.utente.sincronizza_account_giuria
    )(0, "password-giuria-ruotata")

    assert len({hash_primo, hash_secondo}) == 2
    assert [utente.id for utente in stessi_account] == [
        utente.id for utente in account
    ]
    assert stessi_account[0].hash_password == hash_primo
    assert [utente.id for utente in ridotti] == [
        utente.id for utente in account
    ]
    assert all(
        utente.hash_password != hash_iniziale
        for utente, hash_iniziale in zip(
            ridotti, (hash_primo, hash_secondo), strict=True
        )
    )
    assert (
        await mersenne_backend.persistenza.utente.Utente.filter(
            nome_utente__startswith="giuria"
        ).count()
        == 2
    )
    assert all(not utente.attivo for utente in ridotti)
    for sessione in sessioni:
        await sessione.refresh_from_db()
        assert sessione.revocata_il is not None

    riattivati = await (
        mersenne_backend.persistenza.utente.sincronizza_account_giuria
    )(2, "password-giuria-sintetica")
    assert [utente.id for utente in riattivati] == [
        utente.id for utente in account
    ]
    assert all(utente.attivo for utente in riattivati)
    for sessione in sessioni:
        await sessione.refresh_from_db()
        assert sessione.revocata_il is not None


@pytest.mark.anyio
async def test_collisione_con_account_ordinario_non_viene_appropriata(
    database: None,
) -> None:
    """Il bootstrap non trasforma account ordinari in account configurati."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="giuria1", hash_password="hash-ordinario-sintetico"
    )

    with pytest.raises(RuntimeError, match="account ordinario"):
        await mersenne_backend.persistenza.utente.sincronizza_account_giuria(
            1, "password-giuria-sintetica"
        )

    await utente.refresh_from_db()
    assert (
        utente.gestione
        == mersenne_backend.persistenza.utente.GestioneAccount.ORDINARIA
    )


@pytest.mark.anyio
async def test_bootstrap_rifiuta_account_giuria_persistente_con_nome_invalido(
    database: None,
) -> None:
    """Una riga configurata fuori dalla convenzione non viene ignorata."""
    del database
    await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="giuria-staff",
        hash_password="hash-giuria-sintetico",
        gestione=mersenne_backend.persistenza.utente.GestioneAccount.CONFIGURAZIONE,
    )

    with pytest.raises(RuntimeError, match="Nome persistente"):
        await mersenne_backend.persistenza.utente.sincronizza_account_giuria(
            0, "password-giuria-sintetica"
        )


@pytest.mark.anyio
async def test_bootstrap_rifiuta_account_tecnico_con_nome_occupato(
    database: None,
) -> None:
    """Il nome tecnico riservato non viene appropriato da un account umano."""
    del database
    await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="sincronizzatore", hash_password="hash-ordinario-sintetico"
    )

    with pytest.raises(RuntimeError, match="account umano"):
        await mersenne_backend.persistenza.utente.crea_account_tecnico()


@pytest.mark.anyio
@pytest.mark.parametrize("campo_incoerente", ("hash_password", "ruolo"))
async def test_account_configurato_privo_di_hash_viene_rifiutato(
    database: None, campo_incoerente: str
) -> None:
    """Il bootstrap rifiuta account umani configurati incoerenti."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="admin",
        hash_password="hash-amministratore-sintetico",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
        gestione=mersenne_backend.persistenza.utente.GestioneAccount.CONFIGURAZIONE,
    )
    if campo_incoerente == "hash_password":
        await mersenne_backend.persistenza.utente.Utente.filter(
            id=utente.id
        ).update(hash_password=None)
    else:
        await mersenne_backend.persistenza.utente.Utente.filter(
            id=utente.id
        ).update(ruolo=None)

    with pytest.raises(RuntimeError, match="stato incoerente"):
        await (
            mersenne_backend.persistenza.utente.sincronizza_account_amministratore
        )("password-amministrativa-sintetica")


@pytest.mark.anyio
async def test_aggiornamento_password_non_conferma_un_hash_atteso_obsoleto(
    database: None,
) -> None:
    """L'aggiornamento rifiuta hash attesi obsoleti o invariati."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="utente-password-condizionale",
        hash_password="hash-iniziale-sintetico",
    )

    hash_obsoleto = await (
        mersenne_backend.persistenza.utente.aggiorna_password_e_revoca_sessioni
    )(utente.id, "hash-obsoleto-sintetico", "hash-nuovo-sintetico")
    hash_invariato = await (
        mersenne_backend.persistenza.utente.aggiorna_password_e_revoca_sessioni
    )(utente.id, "hash-iniziale-sintetico", "hash-iniziale-sintetico")
    utente_assente = await (
        mersenne_backend.persistenza.utente.aggiorna_password_e_revoca_sessioni
    )(999999, "hash-iniziale-sintetico", "hash-nuovo-sintetico")

    assert not hash_obsoleto
    assert not hash_invariato
    assert not utente_assente
    await utente.refresh_from_db()
    assert utente.hash_password == "hash-iniziale-sintetico"


@pytest.mark.anyio
async def test_ingressi_persistenti_rifiutano_sessione_o_destinatario_assenti(
    database: None, crittografia_bootstrap_sintetica: None
) -> None:
    """Le scritture account verificano sessione e destinatario correnti."""
    del database
    del crittografia_bootstrap_sintetica
    amministratore = await (
        mersenne_backend.persistenza.utente.sincronizza_account_amministratore
    )("password-amministrativa-sintetica")
    istante = int(time.time())
    sessione = await mersenne_backend.persistenza.utente.SessioneUtente.create(
        utente=amministratore, creata_il=istante, scade_il=istante + 3600
    )
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="utente-senza-aggiornamenti",
        hash_password="hash-utente-sintetico",
    )
    sessione_utente = await (
        mersenne_backend.persistenza.utente.SessioneUtente.create(
            utente=utente, creata_il=istante, scade_il=istante + 3600
        )
    )

    with pytest.raises(
        mersenne_backend.persistenza.utente.ModificaAccountNonAutorizzata
    ):
        await (
            mersenne_backend.persistenza.utente
        ).aggiorna_password_propria_e_revoca_sessioni(
            utente.id,
            sessione.id,
            "hash-utente-sintetico",
            "hash-nuovo-sintetico",
        )

    risultato_proprio = await (
        mersenne_backend.persistenza.utente
    ).aggiorna_password_propria_e_revoca_sessioni(
        utente.id,
        sessione_utente.id,
        "hash-obsoleto-sintetico",
        "hash-nuovo-sintetico",
    )
    destinatario_assente = await (
        mersenne_backend.persistenza.utente
    ).aggiorna_password_ordinaria_da_amministratore(
        amministratore.id,
        sessione.id,
        999999,
        "hash-assente",
        "hash-nuovo-sintetico",
    )
    password_invariata = await (
        mersenne_backend.persistenza.utente
    ).aggiorna_password_ordinaria_da_amministratore(
        amministratore.id,
        sessione.id,
        utente.id,
        "hash-utente-sintetico",
        "hash-utente-sintetico",
    )
    attivazione_assente = await (
        mersenne_backend.persistenza.utente
    ).modifica_attivazione_account_ordinario(
        amministratore.id, sessione.id, 999999, False
    )
    dati_assenti = await (
        mersenne_backend.persistenza.utente
    ).modifica_dati_account_ordinario(
        amministratore.id, sessione.id, 999999, "inesistente", None
    )

    assert not risultato_proprio
    assert not destinatario_assente
    assert not password_invariata
    assert attivazione_assente is None
    assert dati_assenti is None


@pytest.mark.anyio
async def test_bootstrap_corregge_il_ruolo_dell_account_gestito(
    database: None, crittografia_bootstrap_sintetica: None
) -> None:
    """Il ruolo configurato viene sincronizzato senza cambiare l'identità."""
    del database
    del crittografia_bootstrap_sintetica
    account = await (
        mersenne_backend.persistenza.utente.sincronizza_account_configurato
    )(
        "giuria1",
        "password-giuria-sintetica",
        mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    id_account = account.id

    sincronizzato = await (
        mersenne_backend.persistenza.utente.sincronizza_account_configurato
    )(
        "giuria1",
        "password-giuria-sintetica",
        mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
    )

    assert sincronizzato.id == id_account
    assert (
        sincronizzato.ruolo
        == mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE
    )


@pytest.mark.anyio
async def test_bootstrap_rilegge_hash_cambiato_durante_la_verifica(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una rotazione concorrente non sovrascrive una lettura vecchia."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="admin",
        hash_password="hash-amministratore-iniziale-sintetico",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
        gestione=mersenne_backend.persistenza.utente.GestioneAccount.CONFIGURAZIONE,
    )
    hash_iniziale = utente.hash_password
    assert hash_iniziale is not None
    sessione = await mersenne_backend.persistenza.utente.SessioneUtente.create(
        utente=utente, creata_il=2_000_000_000, scade_il=2_000_003_600
    )
    cambio_effettuato = [False]

    async def verifica_sintetica_e_cambia(
        hash_password: str,
        password: str,
        *,
        prima_elaborazione: typing.Callable[[], typing.Awaitable[None]]
        | None = None,
    ) -> bool:
        del hash_password, password
        if prima_elaborazione is not None:
            await prima_elaborazione()
        if not cambio_effettuato[0]:
            cambio_effettuato[0] = True
            assert await (
                mersenne_backend.persistenza.utente.aggiorna_password_e_revoca_sessioni
            )(
                utente.id,
                hash_iniziale,
                "hash-amministratore-intermedio-sintetico",
            )
        return False

    async def crea_hash_sintetico(password_configurata: str) -> str:
        return f"hash-amministratore-configurato:{password_configurata}"

    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "verifica_password_non_bloccante",
        verifica_sintetica_e_cambia,
    )
    monkeypatch.setattr(
        mersenne_backend.sicurezza.crittografia,
        "crea_hash_password_non_bloccante",
        crea_hash_sintetico,
    )
    sincronizzato = await (
        mersenne_backend.persistenza.utente.sincronizza_account_amministratore(
            "password-amministrativa-finale"
        )
    )

    assert sincronizzato.id == utente.id
    assert sincronizzato.hash_password == (
        "hash-amministratore-configurato:password-amministrativa-finale"
    )
    await sessione.refresh_from_db()
    assert sessione.revocata_il is not None


@pytest.mark.anyio
async def test_account_tecnico_persistente_non_ha_credenziali_umane(
    database: None,
) -> None:
    """L'identità tecnica è stabile, distinta e priva di ruolo umano."""
    del database
    tecnico = await mersenne_backend.persistenza.utente.crea_account_tecnico()
    tecnico_ripreso = (
        await mersenne_backend.persistenza.utente.crea_account_tecnico()
    )

    assert tecnico.id == tecnico_ripreso.id
    assert tecnico.hash_password is None
    assert tecnico.ruolo is None
    assert (
        tecnico.gestione
        == mersenne_backend.persistenza.utente.GestioneAccount.TECNICA
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("gestione", "hash_password", "ruolo"),
    (
        (
            mersenne_backend.persistenza.utente.GestioneAccount.ORDINARIA,
            None,
            mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
        ),
        (
            mersenne_backend.persistenza.utente.GestioneAccount.ORDINARIA,
            "hash-umano-sintetico",
            None,
        ),
        (
            mersenne_backend.persistenza.utente.GestioneAccount.TECNICA,
            "hash-umano-sintetico",
            None,
        ),
        (
            mersenne_backend.persistenza.utente.GestioneAccount.TECNICA,
            None,
            mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
        ),
    ),
)
async def test_salvataggio_utente_rifiuta_invarianti_incoerenti(
    database: None,
    gestione: mersenne_backend.persistenza.utente.GestioneAccount,
    hash_password: str | None,
    ruolo: mersenne_backend.persistenza.utente.RuoloUtente | None,
) -> None:
    """Gli account umani e tecnici hanno campi persistenti coerenti."""
    del database

    with pytest.raises(ValueError, match="incoerenti"):
        await mersenne_backend.persistenza.utente.Utente.create(
            nome_utente="account-incoerente-sintetico",
            hash_password=hash_password,
            ruolo=ruolo,
            gestione=gestione,
        )


@pytest.mark.anyio
async def test_bootstrap_rifiuta_account_tecnico_persistente_incoerente(
    database: None,
) -> None:
    """Il bootstrap non ripara silenziosamente un'identità tecnica corrotta."""
    del database
    tecnico = await mersenne_backend.persistenza.utente.crea_account_tecnico()
    await mersenne_backend.persistenza.utente.Utente.filter(
        id=tecnico.id
    ).update(hash_password="hash-umano-sintetico")

    with pytest.raises(RuntimeError, match="stato incoerente"):
        await mersenne_backend.persistenza.utente.crea_account_tecnico()


@pytest.mark.anyio
async def test_emissione_sessione_pulisce_sessioni_scadute(
    database: None,
) -> None:
    """Una nuova emissione rimuove le sessioni già scadute."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="utente-sessione-scaduta",
        hash_password="hash-sintetico-sessione",
    )
    sessione_scaduta = (
        await mersenne_backend.persistenza.utente.SessioneUtente.create(
            utente=utente, creata_il=1, scade_il=1
        )
    )

    sessione_corrente = (
        await mersenne_backend.persistenza.utente.crea_sessione_dopo_login(
            utente.id, "hash-sintetico-sessione"
        )
    )

    assert sessione_corrente is not None
    assert sessione_corrente.scade_il > int(time.time())
    assert not await mersenne_backend.persistenza.utente.SessioneUtente.filter(
        id=sessione_scaduta.id
    ).exists()


@pytest.mark.anyio
async def test_bootstrap_concorrente_conserva_un_account_per_identita(
    database: None, crittografia_bootstrap_sintetica: None
) -> None:
    """Inizializzazioni concorrenti non duplicano account gestiti."""
    del database
    del crittografia_bootstrap_sintetica
    amministratori = await asyncio.gather(
        *(
            mersenne_backend.persistenza.utente.sincronizza_account_amministratore(
                "password-amministrativa-sintetica"
            )
            for _ in range(2)
        )
    )
    giurie = await asyncio.gather(
        *(
            mersenne_backend.persistenza.utente.sincronizza_account_giuria(
                2, "password-giuria-sintetica"
            )
            for _ in range(2)
        )
    )
    tecnici = await asyncio.gather(
        *(
            mersenne_backend.persistenza.utente.crea_account_tecnico()
            for _ in range(2)
        )
    )

    assert amministratori[0].id == amministratori[1].id
    assert [[utente.id for utente in risultato] for risultato in giurie] == [
        [utente.id for utente in giurie[0]],
        [utente.id for utente in giurie[0]],
    ]
    assert tecnici[0].id == tecnici[1].id
    assert (
        await mersenne_backend.persistenza.utente.Utente.filter(
            gestione=mersenne_backend.persistenza.utente.GestioneAccount.CONFIGURAZIONE
        ).count()
        == 3
    )


@pytest.mark.anyio
async def test_rotazione_password_giuria_revoca_soltanto_sessioni_giuria(
    database: None, crittografia_bootstrap_sintetica: None
) -> None:
    """Cambiare la password comune non revoca sessioni di altri account."""
    del database
    del crittografia_bootstrap_sintetica
    amministratore = await (
        mersenne_backend.persistenza.utente.sincronizza_account_amministratore(
            "password-admin-sintetica"
        )
    )
    giuria = (
        await mersenne_backend.persistenza.utente.sincronizza_account_giuria(
            1, "password-giuria-iniziale"
        )
    )[0]
    istante = 2_000_000_000
    sessione_amministratore = (
        await mersenne_backend.persistenza.utente.SessioneUtente.create(
            utente=amministratore, creata_il=istante, scade_il=istante + 3600
        )
    )
    sessione_giuria = (
        await mersenne_backend.persistenza.utente.SessioneUtente.create(
            utente=giuria, creata_il=istante, scade_il=istante + 3600
        )
    )

    await mersenne_backend.persistenza.utente.sincronizza_account_giuria(
        1, "password-giuria-ruotata"
    )
    await sessione_amministratore.refresh_from_db()
    await sessione_giuria.refresh_from_db()

    assert sessione_amministratore.revocata_il is None
    assert sessione_giuria.revocata_il is not None
