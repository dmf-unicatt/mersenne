# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Percorso transazionale comune per le relazioni degli inseritori."""

import typing

import tortoise.backends.base.client

import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.utente


async def id_inseritori_attivi(
    connessione: tortoise.backends.base.client.TransactionalDBClient,
) -> list[int]:
    """Elenca gli account umani attivi inizialmente assegnabili."""
    id_utenti = await (
        mersenne_backend.persistenza.utente.Utente.filter(
            attivo=True,
            ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
            gestione__in=(
                mersenne_backend.persistenza.utente.GestioneAccount.ORDINARIA,
                mersenne_backend.persistenza.utente.GestioneAccount.CONFIGURAZIONE,
            ),
        )
        .using_db(connessione)
        .order_by("id")
        .values_list("id", flat=True)
    )
    return typing.cast("list[int]", id_utenti)


async def modifica_assegnazione_inseritore(
    risorsa: mersenne_backend.persistenza.gara.Gara
    | mersenne_backend.persistenza.squadra.Squadra,
    inseritore: mersenne_backend.persistenza.utente.Utente | None,
    operazione: typing.Literal["aggiungi", "rimuovi", "svuota"],
    connessione: tortoise.backends.base.client.BaseDBAsyncClient,
) -> None:
    """Verifica l'autorità prima di modificare assegnazioni degli inseritori."""
    if not isinstance(
        connessione, tortoise.backends.base.client.TransactionalDBClient
    ):
        raise TypeError("L'assegnazione richiede una transazione attiva")
    if isinstance(risorsa, mersenne_backend.persistenza.gara.Gara):
        gara_id = risorsa.id
    elif isinstance(risorsa, mersenne_backend.persistenza.squadra.Squadra):
        gara_id = typing.cast(
            "int", object.__getattribute__(risorsa, "gara_id")
        )
    else:
        raise TypeError("La risorsa non supporta inseritori")

    await mersenne_backend.persistenza.identita.verifica_scrivibilita_locale(
        gara_id, connessione
    )
    if isinstance(risorsa, mersenne_backend.persistenza.squadra.Squadra):
        persistita = await (
            mersenne_backend.persistenza.squadra.Squadra.select_for_update()
            .using_db(connessione)
            .get_or_none(id=risorsa.id)
        )
        if (
            persistita is None
            or typing.cast(
                "int", object.__getattribute__(persistita, "gara_id")
            )
            != gara_id
            or persistita.identita != risorsa.identita
        ):
            raise ValueError(
                "L'assegnazione deve riferirsi alla squadra persistita"
            )
    if operazione == "aggiungi":
        if inseritore is None:
            raise ValueError("L'assegnazione richiede un inseritore")
        inseritore_persistito = await (
            mersenne_backend.persistenza.utente.Utente.select_for_update()
            .using_db(connessione)
            .get_or_none(id=inseritore.id)
        )
        if (
            inseritore_persistito is None
            or inseritore_persistito.ruolo
            != mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE
            or not inseritore_persistito.utilizzabile
        ):
            raise ValueError("L'account non è un inseritore ordinario")
        await risorsa.inseritori.add(
            inseritore_persistito, using_db=connessione
        )
    elif operazione == "rimuovi":
        if inseritore is None:
            raise ValueError("La rimozione richiede un inseritore")
        await risorsa.inseritori.remove(inseritore, using_db=connessione)
    elif operazione == "svuota":
        await risorsa.inseritori.clear(using_db=connessione)
    else:
        raise ValueError("Operazione di assegnazione non riconosciuta")


async def inizializza_assegnazioni_inseritori(
    gara: mersenne_backend.persistenza.gara.Gara,
    risorsa: mersenne_backend.persistenza.gara.Gara
    | mersenne_backend.persistenza.squadra.Squadra,
    connessione: tortoise.backends.base.client.TransactionalDBClient,
    id_inseritori_candidati: list[int] | None = None,
) -> None:
    """Assegna gli inseritori attivi alla gara o alla nuova squadra."""
    if isinstance(risorsa, mersenne_backend.persistenza.gara.Gara):
        if id_inseritori_candidati is None:
            id_inseritori_candidati = await id_inseritori_attivi(connessione)
        inseritori = await (
            mersenne_backend.persistenza.utente.Utente.filter(
                id__in=id_inseritori_candidati,
                attivo=True,
                ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
                gestione__in=(
                    mersenne_backend.persistenza.utente.GestioneAccount.ORDINARIA,
                    mersenne_backend.persistenza.utente.GestioneAccount.CONFIGURAZIONE,
                ),
            )
            .using_db(connessione)
            .select_for_update()
            .order_by("id")
        )
        for inseritore in inseritori:
            await modifica_assegnazione_inseritore(
                risorsa, inseritore, "aggiungi", connessione
            )
        return
    squadra = typing.cast(
        "mersenne_backend.persistenza.squadra.Squadra", risorsa
    )
    inseritori = await (
        gara.inseritori.filter(
            attivo=True,
            ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
        )
        .using_db(connessione)
        .order_by("id")
    )
    for inseritore in inseritori:
        await modifica_assegnazione_inseritore(
            squadra, inseritore, "aggiungi", connessione
        )
