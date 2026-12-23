# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Contatori persistenti per il limite dei tentativi di autenticazione."""

import time

import tortoise.backends.base.client
import tortoise.fields
import tortoise.models
import tortoise.transactions

import mersenne_backend.sicurezza.limite_tentativi


class FinestraTentativiAccesso(tortoise.models.Model):
    """Conteggio pseudonimizzato di una finestra di autenticazione."""

    chiave = tortoise.fields.CharField(max_length=64, primary_key=True)
    conteggio = tortoise.fields.IntField()
    scade_il = tortoise.fields.IntField()

    class Meta(tortoise.models.Model.Meta):
        """Schema e indice per la pulizia delle finestre scadute."""

        table = "finestra_tentativi_accesso"
        indexes = (("scade_il",),)


class _SogliaAccountSuperataError(Exception):
    """Forza il rollback dell'incremento origine se l'account è saturo."""


def _segnaposto(dialetto: str, indice: int) -> str:
    """Restituisce il segnaposto della connessione SQLite o PostgreSQL."""
    if dialetto == "postgres":
        return f"${indice}"
    return "?"


async def _incrementa_finestra(
    connessione: tortoise.backends.base.client.BaseDBAsyncClient,
    chiave: str,
    scade_il: int,
    limite: int,
) -> bool:
    """Incrementa atomicamente il contatore se resta sotto la soglia."""
    tabella = '"finestra_tentativi_accesso"'
    posizione_chiave = _segnaposto(connessione.capabilities.dialect, 1)
    posizione_scadenza = _segnaposto(connessione.capabilities.dialect, 2)
    posizione_massimo = _segnaposto(connessione.capabilities.dialect, 3)
    query = (
        f'INSERT INTO {tabella} ("chiave", "conteggio", "scade_il") '
        f"VALUES ({posizione_chiave}, 1, {posizione_scadenza}) "
        'ON CONFLICT ("chiave") DO UPDATE SET '
        f'"conteggio" = {tabella}."conteggio" + 1 '
        f'WHERE {tabella}."conteggio" < {posizione_massimo} '
        'RETURNING "conteggio"'
    )
    righe = await connessione.execute_query_dict(
        query, [chiave, scade_il, limite]
    )
    return len(righe) == 1


async def registra_tentativo_accesso(
    nome_utente: str,
    origine: str | None,
    segreto: str,
    adesso: int | None = None,
) -> mersenne_backend.sicurezza.limite_tentativi.EsitoTentativoAccesso:
    """Conta atomicamente un tentativo ammesso, prima di PBKDF2."""
    istante = int(time.time()) if adesso is None else adesso
    inizio_finestra, scadenza = (
        mersenne_backend.sicurezza.limite_tentativi.intervallo_finestra(istante)
    )
    chiave_origine = (
        mersenne_backend.sicurezza.limite_tentativi.chiave_finestra
    )(
        segreto,
        "origine",
        origine
        or (
            mersenne_backend.sicurezza.limite_tentativi.ORIGINE_NON_DISPONIBILE
        ),
        inizio_finestra,
    )
    chiave_utente = mersenne_backend.sicurezza.limite_tentativi.chiave_finestra(
        segreto, "utente", nome_utente, inizio_finestra
    )

    try:
        async with tortoise.transactions.in_transaction() as connessione:
            posizione_scadenza = _segnaposto(
                connessione.capabilities.dialect, 1
            )
            await connessione.execute_query(
                'DELETE FROM "finestra_tentativi_accesso" '
                f'WHERE "scade_il" <= {posizione_scadenza}',
                [istante],
            )
            origine_ammessa = await _incrementa_finestra(
                connessione,
                chiave_origine,
                scadenza,
                mersenne_backend.sicurezza.limite_tentativi.LIMITE_TENTATIVI_ORIGINE,
            )
            if not origine_ammessa:
                return (
                    mersenne_backend.sicurezza.limite_tentativi.EsitoTentativoAccesso
                )(attesa_secondi=scadenza - istante, origine_limitata=True)
            utente_ammesso = await _incrementa_finestra(
                connessione,
                chiave_utente,
                scadenza,
                mersenne_backend.sicurezza.limite_tentativi.LIMITE_TENTATIVI_UTENTE,
            )
            if not utente_ammesso:
                raise _SogliaAccountSuperataError
    except _SogliaAccountSuperataError:
        return (
            mersenne_backend.sicurezza.limite_tentativi.EsitoTentativoAccesso(
                attesa_secondi=scadenza - istante, utente_limitato=True
            )
        )

    return mersenne_backend.sicurezza.limite_tentativi.EsitoTentativoAccesso(
        attesa_secondi=None
    )
