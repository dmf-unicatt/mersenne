# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente e operazioni di bootstrap degli utenti."""

import enum
import re
import time
import typing
import uuid

import tortoise.backends.base.client
import tortoise.exceptions
import tortoise.fields
import tortoise.models
import tortoise.transactions

import mersenne_backend.sicurezza.crittografia


class RuoloUtente(enum.StrEnum):
    """Ruoli disponibili per un utente autenticato."""

    INSERITORE = "inseritore"
    AMMINISTRATORE = "amministratore"


class GestioneAccount(enum.StrEnum):
    """Origine autorevole della gestione delle credenziali dell'account."""

    ORDINARIA = "ordinaria"
    CONFIGURAZIONE = "configurazione"
    TECNICA = "tecnica"


class ModificaAccountNonAutorizzata(Exception):  # noqa: N818 - nome italiano
    """L'autorizzazione dell'account è cambiata prima della scrittura."""


class Utente(tortoise.models.Model):
    """Utente autenticabile dell'applicazione."""

    id = tortoise.fields.IntField(primary_key=True)
    nome_utente = tortoise.fields.CharField(max_length=150, unique=True)
    hash_password = tortoise.fields.CharField(max_length=256, null=True)
    ruolo = tortoise.fields.CharEnumField(
        RuoloUtente, default=RuoloUtente.INSERITORE, null=True
    )
    gestione = tortoise.fields.CharEnumField(
        GestioneAccount, default=GestioneAccount.ORDINARIA
    )
    attivo = tortoise.fields.BooleanField(default=True)

    @property
    def autenticabile(self) -> bool:
        """Indica se l'account umano possiede credenziali e ruolo coerenti."""
        return (
            self.gestione != GestioneAccount.TECNICA
            and self.hash_password is not None
            and self.ruolo is not None
        )

    @property
    def account_tecnico_coerente(self) -> bool:
        """Indica se l'identità tecnica è priva di credenziali umane."""
        return (
            self.gestione == GestioneAccount.TECNICA
            and self.hash_password is None
            and self.ruolo is None
        )

    @property
    def utilizzabile(self) -> bool:
        """Indica se un account umano coerente è attivo."""
        return self.autenticabile and self.attivo

    def verifica_invarianti(self) -> None:
        """Rifiuta stati persistenti incompatibili con il tipo di account."""
        coerente = (
            self.account_tecnico_coerente
            if self.gestione == GestioneAccount.TECNICA
            else self.autenticabile
        )
        if not coerente:
            raise ValueError(
                "Credenziali o ruolo incoerenti per il tipo di account"
            )

    async def save(
        self,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        update_fields: typing.Iterable[str] | None = None,
        force_create: bool = False,
        force_update: bool = False,
    ) -> None:
        """Verifica le invarianti prima di ogni salvataggio ORM ordinario."""
        self.verifica_invarianti()
        await super().save(
            using_db=using_db,
            update_fields=update_fields,
            force_create=force_create,
            force_update=force_update,
        )


class SessioneUtente(tortoise.models.Model):
    """Sessione bearer senza memorizzare il token completo."""

    id = tortoise.fields.UUIDField(primary_key=True, default=uuid.uuid4)
    utente = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="sessioni",
        on_delete=tortoise.fields.CASCADE,
    )
    creata_il = tortoise.fields.BigIntField()
    scade_il = tortoise.fields.BigIntField()
    revocata_il = tortoise.fields.BigIntField(null=True)

    class Meta(tortoise.models.Model.Meta):
        """Tabella delle sessioni e indici per pulizia e revoca."""

        table = "sessione_utente"
        indexes = (("utente", "scade_il"),)


DURATA_SESSIONE_SECONDI = 3600


async def crea_sessione_dopo_login(
    id_utente: int, hash_password_verificato: str
) -> SessioneUtente | None:
    """Crea una sessione se la password verificata è ancora corrente."""
    istante = int(time.time())
    scadenza = istante + DURATA_SESSIONE_SECONDI
    async with tortoise.transactions.in_transaction() as connessione:
        utente = (
            await Utente.select_for_update()
            .using_db(connessione)
            .get_or_none(id=id_utente)
        )
        if (
            utente is None
            or utente.hash_password != hash_password_verificato
            or not utente.utilizzabile
        ):
            return None
        await (
            SessioneUtente.filter(scade_il__lte=istante)
            .using_db(connessione)
            .delete()
        )
        return await SessioneUtente.create(
            utente=utente,
            creata_il=istante,
            scade_il=scadenza,
            using_db=connessione,
        )


async def revoca_sessione(id_utente: int, id_sessione: uuid.UUID) -> bool:
    """Revoca una sessione appartenente all'utente autenticato."""
    istante = int(time.time())
    righe = await SessioneUtente.filter(
        id=id_sessione,
        utente_id=id_utente,
        revocata_il__isnull=True,
        scade_il__gt=istante,
    ).update(revocata_il=istante)
    return righe == 1


async def aggiorna_password_e_revoca_sessioni(
    id_utente: int, hash_password_atteso: str, nuovo_hash_password: str
) -> bool:
    """Aggiorna la password attesa e revoca le sessioni atomicamente."""
    async with tortoise.transactions.in_transaction() as connessione:
        utente = (
            await Utente.select_for_update()
            .using_db(connessione)
            .get_or_none(id=id_utente)
        )
        if utente is None:
            return False
        if (
            utente.hash_password != hash_password_atteso
            or utente.hash_password == nuovo_hash_password
        ):
            return False
        await _aggiorna_password_con_sessioni(
            utente, nuovo_hash_password, connessione
        )
        return True


async def verifica_sessione_in_transazione(
    id_utente: int,
    id_sessione: uuid.UUID,
    connessione: tortoise.backends.base.client.TransactionalDBClient,
    id_utente_da_bloccare: int | None = None,
    id_utenti_aggiuntivi_da_bloccare: list[int] | None = None,
) -> Utente:
    """Rilegge sessione e account, acquisendo prima i lock utenti in ordine."""
    id_utenti = {id_utente}
    if id_utente_da_bloccare is not None:
        id_utenti.add(id_utente_da_bloccare)
    if id_utenti_aggiuntivi_da_bloccare is not None:
        id_utenti.update(id_utenti_aggiuntivi_da_bloccare)
    utenti = await (
        Utente.filter(id__in=sorted(id_utenti))
        .using_db(connessione)
        .select_for_update()
        .order_by("id")
    )
    utente = next(
        (elemento for elemento in utenti if elemento.id == id_utente), None
    )
    sessione = await (
        SessioneUtente.filter(
            id=id_sessione,
            utente_id=id_utente,
            revocata_il__isnull=True,
            scade_il__gt=int(time.time()),
        )
        .using_db(connessione)
        .select_for_update()
        .get_or_none()
    )
    if utente is None or sessione is None or not utente.utilizzabile:
        raise ModificaAccountNonAutorizzata(
            "La sessione non è più utilizzabile"
        )
    return utente


async def _verifica_amministratore_in_transazione(
    id_utente: int,
    id_sessione: uuid.UUID,
    connessione: tortoise.backends.base.client.TransactionalDBClient,
    id_utente_da_bloccare: int | None = None,
    id_utenti_aggiuntivi_da_bloccare: list[int] | None = None,
) -> Utente:
    """Verifica sessione e ruolo amministrativo correnti sotto lock."""
    amministratore = await verifica_sessione_in_transazione(
        id_utente,
        id_sessione,
        connessione,
        id_utente_da_bloccare,
        id_utenti_aggiuntivi_da_bloccare,
    )
    if amministratore.ruolo is not RuoloUtente.AMMINISTRATORE:
        raise ModificaAccountNonAutorizzata(
            "I privilegi amministrativi non sono più attivi"
        )
    return amministratore


async def aggiorna_password_propria_e_revoca_sessioni(
    id_utente: int,
    id_sessione: uuid.UUID,
    hash_password_atteso: str | None,
    nuovo_hash_password: str,
) -> bool:
    """Aggiorna la password propria solo con sessione e hash ancora correnti."""
    async with tortoise.transactions.in_transaction() as connessione:
        utente = await verifica_sessione_in_transazione(
            id_utente, id_sessione, connessione
        )
        if (
            utente.gestione is not GestioneAccount.ORDINARIA
            or utente.hash_password != hash_password_atteso
            or utente.hash_password == nuovo_hash_password
        ):
            return False
        await _aggiorna_password_con_sessioni(
            utente, nuovo_hash_password, connessione
        )
        return True


async def aggiorna_password_ordinaria_da_amministratore(
    id_amministratore: int,
    id_sessione_amministratore: uuid.UUID,
    id_utente: int,
    hash_password_atteso: str | None,
    nuovo_hash_password: str,
) -> bool:
    """Aggiorna una password ordinaria dopo aver ricontrollato l'amministratore.

    Il controllo avviene nella stessa transazione dell'aggiornamento.
    """
    async with tortoise.transactions.in_transaction() as connessione:
        await _verifica_amministratore_in_transazione(
            id_amministratore,
            id_sessione_amministratore,
            connessione,
            id_utente_da_bloccare=id_utente,
        )
        utente = await (
            Utente.select_for_update()
            .using_db(connessione)
            .get_or_none(id=id_utente)
        )
        if utente is None:
            return False
        if (
            utente.gestione is not GestioneAccount.ORDINARIA
            or not utente.autenticabile
            or utente.hash_password != hash_password_atteso
            or utente.hash_password == nuovo_hash_password
        ):
            return False
        await _aggiorna_password_con_sessioni(
            utente, nuovo_hash_password, connessione
        )
        return True


async def crea_utente_ordinario_da_amministratore(
    id_amministratore: int,
    id_sessione_amministratore: uuid.UUID,
    nome_utente: str,
    hash_password: str,
    ruolo: RuoloUtente,
) -> Utente:
    """Crea un account ordinario dopo aver ricontrollato l'amministratore.

    Il controllo avviene nella stessa transazione della creazione.
    """
    async with tortoise.transactions.in_transaction() as connessione:
        await _verifica_amministratore_in_transazione(
            id_amministratore, id_sessione_amministratore, connessione
        )
        return await Utente.create(
            nome_utente=nome_utente,
            hash_password=hash_password,
            ruolo=ruolo,
            using_db=connessione,
        )


async def _aggiorna_password_con_sessioni(
    utente: Utente,
    nuovo_hash_password: str,
    connessione: tortoise.backends.base.client.TransactionalDBClient,
) -> None:
    """Aggiorna l'hash e revoca le sessioni nella transazione del chiamante."""
    utente.hash_password = nuovo_hash_password
    await utente.save(using_db=connessione, update_fields=["hash_password"])
    await (
        SessioneUtente.filter(utente_id=utente.id, revocata_il__isnull=True)
        .using_db(connessione)
        .update(revocata_il=int(time.time()))
    )


async def _imposta_attivazione_utente(
    utente: Utente,
    attivo: bool,
    connessione: tortoise.backends.base.client.TransactionalDBClient,
) -> None:
    """Cambia lo stato e revoca le sessioni quando l'account si disattiva."""
    if utente.attivo == attivo:
        return
    if not attivo:
        await (
            SessioneUtente.filter(utente_id=utente.id, revocata_il__isnull=True)
            .using_db(connessione)
            .update(revocata_il=int(time.time()))
        )
    utente.attivo = attivo
    await utente.save(using_db=connessione, update_fields=["attivo"])


async def modifica_attivazione_account_ordinario(
    id_amministratore: int,
    id_sessione_amministratore: uuid.UUID,
    id_utente: int,
    attivo: bool,
) -> Utente | None:
    """Attiva o disattiva un account ordinario senza cancellarne i legami."""
    async with tortoise.transactions.in_transaction() as connessione:
        await _verifica_amministratore_in_transazione(
            id_amministratore,
            id_sessione_amministratore,
            connessione,
            id_utente_da_bloccare=id_utente,
        )
        utente = await (
            Utente.select_for_update()
            .using_db(connessione)
            .get_or_none(id=id_utente)
        )
        if utente is None:
            return None
        if utente.gestione != GestioneAccount.ORDINARIA:
            raise ValueError("L'account gestito non è modificabile via API")
        await _imposta_attivazione_utente(utente, attivo, connessione)
        return utente


async def modifica_dati_account_ordinario(
    id_amministratore: int,
    id_sessione_amministratore: uuid.UUID,
    id_utente: int,
    nome_utente: str | None,
    ruolo: RuoloUtente | None,
) -> Utente | None:
    """Modifica nome o ruolo senza trasformare account gestiti."""
    async with tortoise.transactions.in_transaction() as connessione:
        await _verifica_amministratore_in_transazione(
            id_amministratore,
            id_sessione_amministratore,
            connessione,
            id_utente_da_bloccare=id_utente,
        )
        utente = await (
            Utente.select_for_update()
            .using_db(connessione)
            .get_or_none(id=id_utente)
        )
        if utente is None:
            return None
        if utente.gestione != GestioneAccount.ORDINARIA:
            raise ValueError("L'account gestito non è modificabile via API")
        campi_modificati: list[str] = []
        if nome_utente is not None and nome_utente != utente.nome_utente:
            utente.nome_utente = nome_utente
            campi_modificati.append("nome_utente")
        if ruolo is not None and ruolo != utente.ruolo:
            utente.ruolo = ruolo
            campi_modificati.append("ruolo")
        if campi_modificati:
            await utente.save(
                using_db=connessione, update_fields=campi_modificati
            )
        return utente


async def sincronizza_account_amministratore(
    password_amministratore: str,
) -> Utente:
    """Sincronizza l'amministratore dalla configurazione locale."""
    return await sincronizza_account_configurato(
        "admin", password_amministratore, RuoloUtente.AMMINISTRATORE
    )


async def sincronizza_account_configurato(
    nome_utente: str,
    password_configurata: str,
    ruolo: RuoloUtente,
    attivo: bool = True,
) -> Utente:
    """Crea o aggiorna un account gestito senza risaltare password invariate."""
    while True:
        utente = await Utente.get_or_none(nome_utente=nome_utente)
        if utente is None:
            hash_nuovo = await (
                mersenne_backend.sicurezza.crittografia
            ).crea_hash_password_non_bloccante(password_configurata)
            try:
                return await Utente.create(
                    nome_utente=nome_utente,
                    hash_password=hash_nuovo,
                    ruolo=ruolo,
                    gestione=GestioneAccount.CONFIGURAZIONE,
                    attivo=attivo,
                )
            except tortoise.exceptions.IntegrityError:
                continue
        if utente.gestione != GestioneAccount.CONFIGURAZIONE:
            raise RuntimeError(
                "Il nome richiesto dalla configurazione "
                "appartiene a un account ordinario"
            )
        if utente.hash_password is None or utente.ruolo is None:
            raise RuntimeError(
                "L'account gestito presenta uno stato incoerente"
            )
        hash_atteso = utente.hash_password
        password_invariata = await (
            mersenne_backend.sicurezza.crittografia
        ).verifica_password_non_bloccante(hash_atteso, password_configurata)
        hash_nuovo = (
            hash_atteso
            if password_invariata
            else await (
                mersenne_backend.sicurezza.crittografia
            ).crea_hash_password_non_bloccante(password_configurata)
        )
        async with tortoise.transactions.in_transaction() as connessione:
            corrente = await (
                Utente.select_for_update()
                .using_db(connessione)
                .get_or_none(id=utente.id)
            )
            if corrente is None or corrente.hash_password != hash_atteso:
                continue
            password_modificata = corrente.hash_password != hash_nuovo
            if password_modificata:
                await _aggiorna_password_con_sessioni(
                    corrente, hash_nuovo, connessione
                )
            if corrente.ruolo != ruolo:
                corrente.ruolo = ruolo
                await corrente.save(
                    using_db=connessione, update_fields=["ruolo"]
                )
            await _imposta_attivazione_utente(corrente, attivo, connessione)
            return corrente


async def crea_account_tecnico() -> Utente:
    """Crea l'identità tecnica locale senza credenziali umane."""
    while True:
        tecnico = await Utente.get_or_none(nome_utente="sincronizzatore")
        if tecnico is not None:
            if tecnico.gestione != GestioneAccount.TECNICA:
                raise RuntimeError(
                    "Il nome riservato al sincronizzatore "
                    "appartiene a un account umano"
                )
            if not tecnico.account_tecnico_coerente:
                raise RuntimeError(
                    "L'account tecnico presenta uno stato incoerente"
                )
            return tecnico
        try:
            return await Utente.create(
                nome_utente="sincronizzatore",
                hash_password=None,
                ruolo=None,
                gestione=GestioneAccount.TECNICA,
            )
        except tortoise.exceptions.IntegrityError:
            continue


async def sincronizza_account_giuria(
    numero_utenti: int, password_giuria: str
) -> list[Utente]:
    """Sincronizza gli account richiesti e conserva quelli non più richiesti."""
    utenti_giuria = typing.cast(
        "list[str]",
        await Utente.filter(
            gestione=GestioneAccount.CONFIGURAZIONE,
            nome_utente__startswith="giuria",
        ).values_list("nome_utente", flat=True),
    )
    numeri = set(range(1, numero_utenti + 1))
    for nome_utente in utenti_giuria:
        corrispondenza = re.fullmatch(r"giuria([1-9][0-9]*)", nome_utente)
        if corrispondenza is None:
            raise RuntimeError(
                "Nome persistente di un account giuria non valido"
            )
        numeri.add(int(corrispondenza.group(1)))
    return [
        await sincronizza_account_configurato(
            f"giuria{numero}",
            password_giuria,
            RuoloUtente.INSERITORE,
            attivo=numero <= numero_utenti,
        )
        for numero in sorted(numeri)
    ]
