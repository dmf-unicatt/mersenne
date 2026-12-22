# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente e proiezione delle squadre."""

import secrets
import typing
import uuid

import tortoise.backends.base.client
import tortoise.fields
import tortoise.models
import tortoise.transactions

import mersenne_backend.dominio.squadra
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.scritture_protette

if typing.TYPE_CHECKING:
    import mersenne_backend.persistenza.contesto_proiezione  # noqa: TC004

CHIAVE_SORTEGGIO_MASSIMA = 2_147_483_647


class _QuerySetSquadra(
    mersenne_backend.persistenza.scritture_protette.QuerySetScrittureProtette
):
    """Blocca aggiornamenti collettivi che aggirano l'autorità locale."""

    errore_aggiornamento = "Le squadre non si aggiornano via QuerySet"
    errore_creazione_collettiva = (
        "Le squadre si creano nel percorso autorizzato"
    )
    errore_aggiornamento_collettivo = (
        "Le squadre non si aggiornano via QuerySet"
    )
    errore_eliminazione = "Le squadre si eliminano insieme alla gara"


class Squadra(tortoise.models.Model):
    """Squadra partecipante a una gara."""

    id = tortoise.fields.IntField(primary_key=True)
    identita = tortoise.fields.UUIDField(default=uuid.uuid4)
    chiave_sorteggio = tortoise.fields.IntField(
        default=lambda: secrets.randbelow(2_147_483_647) + 1
    )
    sequenza_creazione = tortoise.fields.IntField(default=0)
    tempo_creazione_millisecondi = tortoise.fields.BigIntField(null=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="squadre",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    num = tortoise.fields.SmallIntField()
    nome = tortoise.fields.CharField(max_length=200)
    ospite = tortoise.fields.BooleanField(default=False)
    inseritori = tortoise.fields.ManyToManyField(
        "modelli.Utente", related_name="squadre_inserite"
    )

    async def save(
        self,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        update_fields: typing.Iterable[str] | None = None,
        force_create: bool = False,
        force_update: bool = False,
    ) -> None:
        """Protegge creazione e modifica con l'autorità corrente della gara."""
        connessione = using_db or self._choose_db(True)
        async with tortoise.transactions.in_transaction(
            connessione.connection_name
        ) as transazione:
            gara_id = typing.cast(
                "int", object.__getattribute__(self, "gara_id")
            )
            await (
                mersenne_backend.persistenza.identita.verifica_scrivibilita_locale
            )(gara_id, transazione)
            if self._saved_in_db or force_update:
                await (
                    mersenne_backend.persistenza.scritture_protette.verifica_riferimenti_risorsa_immutabili
                )(self, gara_id, self.identita, transazione)
            await super().save(
                using_db=transazione,
                update_fields=update_fields,
                force_create=force_create,
                force_update=force_update,
            )

    async def delete(
        self,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
    ) -> None:
        """Impedisce cancellazioni fisiche fuori dalla cascata della gara."""
        del self, using_db
        raise RuntimeError("Le squadre si eliminano insieme alla gara")

    class Meta(tortoise.models.Model.Meta):
        """Vincoli della squadra nella singola gara."""

        unique_together = (
            ("gara", "identita"),
            ("gara", "num"),
            ("gara", "chiave_sorteggio"),
        )
        manager = mersenne_backend.persistenza.scritture_protette.gestore(
            _QuerySetSquadra
        )


async def assegna_chiave_sorteggio(
    gara_id: int, connessione: tortoise.backends.base.client.BaseDBAsyncClient
) -> int:
    """Assegna una chiave nuova, senza riutilizzare chiavi della gara."""
    await (
        mersenne_backend.persistenza.gara.Gara.select_for_update()
        .using_db(connessione)
        .get(id=gara_id)
    )
    chiavi = typing.cast(
        "list[int]",
        await Squadra.filter(gara_id=gara_id)
        .using_db(connessione)
        .order_by("chiave_sorteggio")
        .values_list("chiave_sorteggio", flat=True),
    )
    candidata = 1
    for chiave in chiavi:
        if chiave < 1 or chiave > CHIAVE_SORTEGGIO_MASSIMA:
            raise ValueError("Chiave di sorteggio persistita fuori intervallo")
        if chiave != candidata:
            break
        candidata += 1
    if candidata > CHIAVE_SORTEGGIO_MASSIMA:
        raise ValueError("Non esistono chiavi di sorteggio disponibili")
    return candidata


class RevisioneUnariaSquadra(mersenne_backend.persistenza.identita.Evento):
    """Modifica storica e parziale di una squadra."""

    famiglia_evento: typing.ClassVar[str] = "revisione_unaria_squadra"
    conserva_al_reset: typing.ClassVar[bool] = True

    squadra = tortoise.fields.ForeignKeyField(
        "modelli.Squadra",
        related_name="revisioni_unarie",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    amministratore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="revisioni_unarie_squadre_effettuate",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    tipo = tortoise.fields.CharEnumField(
        mersenne_backend.dominio.squadra.TipoOperazioneRevisioneSquadra,
        default=mersenne_backend.dominio.squadra.TipoOperazioneRevisioneSquadra.MODIFICA,
    )
    num = tortoise.fields.SmallIntField(null=True)
    nome = tortoise.fields.CharField(max_length=200, null=True)
    ospite = tortoise.fields.BooleanField(null=True)
    revisione_precedente_tipo = tortoise.fields.CharField(
        max_length=20, null=True
    )
    revisione_precedente_id = tortoise.fields.IntField(null=True)

    class Meta(mersenne_backend.persistenza.identita.Evento.Meta):
        """Vincoli della cronologia persistita."""

        abstract = False
        manager = mersenne_backend.persistenza.identita.gestore_eventi()


class RevisioneMultiariaSquadra(mersenne_backend.persistenza.identita.Evento):
    """Modifica storica e atomica di più squadre."""

    famiglia_evento: typing.ClassVar[str] = "revisione_multiaria_squadra"
    conserva_al_reset: typing.ClassVar[bool] = True

    amministratore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="revisioni_multiarie_squadre_effettuate",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    squadre_id = tortoise.fields.JSONField()
    num = tortoise.fields.JSONField()
    nomi = tortoise.fields.JSONField()
    ospiti = tortoise.fields.JSONField()
    revisioni_precedenti_tipo = tortoise.fields.JSONField()
    revisioni_precedenti_id = tortoise.fields.JSONField()

    class Meta(mersenne_backend.persistenza.identita.Evento.Meta):
        """Vincoli della cronologia persistita."""

        abstract = False
        manager = mersenne_backend.persistenza.identita.gestore_eventi()


async def proietta_squadre(
    gara_id: int,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
    *,
    contesto_strutturale: (
        mersenne_backend.persistenza.contesto_proiezione.ContestoDatiStrutturali
        | None
    ) = None,
) -> list[mersenne_backend.dominio.squadra.Squadra]:
    """Proietta le squadre persistite applicando le revisioni miste."""
    if contesto_strutturale is None:
        squadre_query = Squadra.filter(gara_id=gara_id)
        revisioni_unarie_query = RevisioneUnariaSquadra.filter(gara_id=gara_id)
        revisioni_multiarie_query = RevisioneMultiariaSquadra.filter(
            gara_id=gara_id
        )
        if connessione is not None:
            squadre_query = squadre_query.using_db(connessione)
            revisioni_unarie_query = revisioni_unarie_query.using_db(
                connessione
            )
            revisioni_multiarie_query = revisioni_multiarie_query.using_db(
                connessione
            )
        squadre = await squadre_query
        revisioni_unarie = await revisioni_unarie_query.order_by("sequenza")
        revisioni_multiarie = await revisioni_multiarie_query.order_by(
            "sequenza"
        )
        if punto_proiezione.sequenza is not None:
            revisioni_unarie = [
                revisione
                for revisione in revisioni_unarie
                if revisione.sequenza <= punto_proiezione.sequenza
            ]
            revisioni_multiarie = [
                revisione
                for revisione in revisioni_multiarie
                if revisione.sequenza <= punto_proiezione.sequenza
            ]
    else:
        contesto_strutturale.verifica_punto(gara_id, punto_proiezione)
        squadre = contesto_strutturale.squadre
        revisioni_unarie = [
            revisione
            for revisione in contesto_strutturale.revisioni_unarie_squadre
            if punto_proiezione.sequenza is None
            or revisione.sequenza <= punto_proiezione.sequenza
        ]
        revisioni_multiarie = [
            revisione
            for revisione in contesto_strutturale.revisioni_multiarie_squadre
            if punto_proiezione.sequenza is None
            or revisione.sequenza <= punto_proiezione.sequenza
        ]
    risultato = mersenne_backend.dominio.squadra.proietta_squadre(
        [
            mersenne_backend.dominio.squadra.Squadra(
                id=squadra.id,
                num=squadra.num,
                nome=squadra.nome,
                ospite=squadra.ospite,
            )
            for squadra in squadre
        ],
        [
            mersenne_backend.dominio.squadra.RevisioneUnariaSquadra(
                id=revisione.id,
                squadra_id=typing.cast("int", revisione.__dict__["squadra_id"]),
                num=revisione.num,
                nome=revisione.nome,
                ospite=revisione.ospite,
                sequenza=revisione.sequenza,
                revisione_precedente_tipo=(
                    None
                    if revisione.revisione_precedente_tipo is None
                    else mersenne_backend.dominio.squadra.TipoRevisioneSquadra(
                        revisione.revisione_precedente_tipo
                    )
                ),
                revisione_precedente_id=revisione.revisione_precedente_id,
                tipo=mersenne_backend.dominio.squadra.TipoOperazioneRevisioneSquadra(
                    revisione.tipo.value
                ),
            )
            for revisione in revisioni_unarie
        ],
        [
            mersenne_backend.dominio.squadra.RevisioneMultiariaSquadra(
                id=revisione.id,
                squadre_id=tuple(revisione.squadre_id),
                num=tuple(revisione.num),
                nomi=tuple(revisione.nomi),
                ospiti=tuple(revisione.ospiti),
                sequenza=revisione.sequenza,
                revisioni_precedenti_tipo=tuple(
                    None
                    if tipo is None
                    else mersenne_backend.dominio.squadra.TipoRevisioneSquadra(
                        tipo
                    )
                    for tipo in revisione.revisioni_precedenti_tipo
                ),
                revisioni_precedenti_id=tuple(
                    revisione.revisioni_precedenti_id
                ),
            )
            for revisione in revisioni_multiarie
        ],
    )
    return risultato


async def proietta_squadra(
    squadra: Squadra,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> mersenne_backend.dominio.squadra.Squadra:
    """Proietta una squadra usando la cronologia collettiva."""
    squadre = await proietta_squadre(
        typing.cast("int", squadra.__dict__["gara_id"]), punto_proiezione
    )
    return next(elemento for elemento in squadre if elemento.id == squadra.id)
