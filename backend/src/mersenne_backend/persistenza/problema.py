# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente e proiezione dei parametri di un problema."""

import typing
import uuid

import tortoise.backends.base.client
import tortoise.fields
import tortoise.models
import tortoise.transactions

import mersenne_backend.dominio.problema
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.scritture_protette

if typing.TYPE_CHECKING:
    import mersenne_backend.persistenza.contesto_proiezione  # noqa: TC004


class _QuerySetProblema(
    mersenne_backend.persistenza.scritture_protette.QuerySetScrittureProtette
):
    """Blocca aggiornamenti collettivi che aggirano l'autorità locale."""

    errore_aggiornamento = "I problemi non si aggiornano via QuerySet"
    errore_creazione_collettiva = (
        "I problemi si creano nel percorso autorizzato"
    )
    errore_aggiornamento_collettivo = (
        "I problemi non si aggiornano via QuerySet"
    )
    errore_eliminazione = "I problemi si eliminano insieme alla gara"


class Problema(tortoise.models.Model):
    """Problema persistito con i parametri originari della gara."""

    id = tortoise.fields.IntField(primary_key=True)
    identita = tortoise.fields.UUIDField(default=uuid.uuid4)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="problemi",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    num = tortoise.fields.SmallIntField()
    nome = tortoise.fields.CharField(max_length=200)
    risposta_corretta = tortoise.fields.IntField()
    valore_iniziale = tortoise.fields.IntField(default=20)
    sequenza_creazione = tortoise.fields.IntField(default=0)
    tempo_creazione_millisecondi = tortoise.fields.BigIntField(null=True)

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
        raise RuntimeError("I problemi si eliminano insieme alla gara")

    class Meta(tortoise.models.Model.Meta):
        """Vincoli del problema nella singola gara."""

        unique_together = (("gara", "identita"), ("gara", "num"))
        manager = mersenne_backend.persistenza.scritture_protette.gestore(
            _QuerySetProblema
        )


class RevisioneUnariaProblema(mersenne_backend.persistenza.identita.Evento):
    """Modifica storica e parziale di un problema."""

    famiglia_evento: typing.ClassVar[str] = "revisione_unaria_problema"
    conserva_al_reset: typing.ClassVar[bool] = True

    problema = tortoise.fields.ForeignKeyField(
        "modelli.Problema",
        related_name="revisioni_unarie",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    inseritore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="revisioni_unarie_problemi_effettuate",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    tipo = tortoise.fields.CharEnumField(
        mersenne_backend.dominio.problema.TipoOperazioneRevisioneProblema,
        default=mersenne_backend.dominio.problema.TipoOperazioneRevisioneProblema.MODIFICA,
    )
    num = tortoise.fields.SmallIntField(null=True)
    nome = tortoise.fields.CharField(max_length=200, null=True)
    risposta_corretta = tortoise.fields.IntField(null=True)
    valore_iniziale = tortoise.fields.IntField(null=True)
    revisione_precedente_tipo = tortoise.fields.CharField(
        max_length=20, null=True
    )
    revisione_precedente_id = tortoise.fields.IntField(null=True)

    class Meta(mersenne_backend.persistenza.identita.Evento.Meta):
        """Vincoli della cronologia persistita."""

        abstract = False
        manager = mersenne_backend.persistenza.identita.gestore_eventi()


class RevisioneMultiariaProblema(mersenne_backend.persistenza.identita.Evento):
    """Modifica storica e atomica di più problemi."""

    famiglia_evento: typing.ClassVar[str] = "revisione_multiaria_problema"
    conserva_al_reset: typing.ClassVar[bool] = True

    inseritore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="revisioni_multiarie_problemi_effettuate",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    problemi_id = tortoise.fields.JSONField()
    num = tortoise.fields.JSONField()
    nomi = tortoise.fields.JSONField()
    risposte_corrette = tortoise.fields.JSONField()
    valori_iniziali = tortoise.fields.JSONField()
    revisioni_precedenti_tipo = tortoise.fields.JSONField()
    revisioni_precedenti_id = tortoise.fields.JSONField()

    class Meta(mersenne_backend.persistenza.identita.Evento.Meta):
        """Vincoli della cronologia persistita."""

        abstract = False
        manager = mersenne_backend.persistenza.identita.gestore_eventi()


async def _proietta_problemi(
    gara_id: int,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
    *,
    contesto_strutturale: (
        mersenne_backend.persistenza.contesto_proiezione.ContestoDatiStrutturali
        | None
    ) = None,
) -> list[mersenne_backend.dominio.problema.Problema]:
    """Carica tutti i dati e applica la cronologia dei problemi."""
    if contesto_strutturale is None:
        query_problemi = Problema.filter(gara_id=gara_id)
        query_unarie = RevisioneUnariaProblema.filter(gara_id=gara_id).order_by(
            "sequenza"
        )
        query_multiarie = RevisioneMultiariaProblema.filter(
            gara_id=gara_id
        ).order_by("sequenza")
        if connessione is not None:
            query_problemi = query_problemi.using_db(connessione)
            query_unarie = query_unarie.using_db(connessione)
            query_multiarie = query_multiarie.using_db(connessione)
        problemi = await query_problemi
        revisioni_unarie = await query_unarie
        revisioni_multiarie = await query_multiarie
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
        problemi = contesto_strutturale.problemi
        revisioni_unarie = [
            revisione
            for revisione in contesto_strutturale.revisioni_unarie_problemi
            if punto_proiezione.sequenza is None
            or revisione.sequenza <= punto_proiezione.sequenza
        ]
        revisioni_multiarie = [
            revisione
            for revisione in contesto_strutturale.revisioni_multiarie_problemi
            if punto_proiezione.sequenza is None
            or revisione.sequenza <= punto_proiezione.sequenza
        ]
    problemi_dominio = [
        mersenne_backend.dominio.problema.Problema(
            id=problema.id,
            num=problema.num,
            nome=problema.nome,
            risposta_corretta=problema.risposta_corretta,
            valore_iniziale=problema.valore_iniziale,
        )
        for problema in problemi
    ]
    risultato = mersenne_backend.dominio.problema.proietta_problemi(
        problemi_dominio,
        [
            mersenne_backend.dominio.problema.RevisioneUnariaProblema(
                id=revisione.id,
                problema_id=typing.cast(
                    "int", revisione.__dict__["problema_id"]
                ),
                num=revisione.num,
                nome=revisione.nome,
                risposta_corretta=revisione.risposta_corretta,
                valore_iniziale=revisione.valore_iniziale,
                sequenza=revisione.sequenza,
                revisione_precedente_tipo=(
                    None
                    if revisione.revisione_precedente_tipo is None
                    else (
                        mersenne_backend.dominio.problema.TipoRevisioneProblema(
                            revisione.revisione_precedente_tipo
                        )
                    )
                ),
                revisione_precedente_id=revisione.revisione_precedente_id,
                tipo=mersenne_backend.dominio.problema.TipoOperazioneRevisioneProblema(
                    revisione.tipo.value
                ),
            )
            for revisione in revisioni_unarie
        ],
        [
            mersenne_backend.dominio.problema.RevisioneMultiariaProblema(
                id=revisione.id,
                problemi_id=tuple(revisione.problemi_id),
                num=tuple(revisione.num),
                nomi=tuple(revisione.nomi),
                risposte_corrette=tuple(revisione.risposte_corrette),
                valori_iniziali=tuple(revisione.valori_iniziali),
                sequenza=revisione.sequenza,
                revisioni_precedenti_tipo=tuple(
                    None
                    if tipo is None
                    else (
                        mersenne_backend.dominio.problema.TipoRevisioneProblema(
                            tipo
                        )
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


async def proietta_problemi(
    gara_id: int,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
    *,
    contesto_strutturale: (
        mersenne_backend.persistenza.contesto_proiezione.ContestoDatiStrutturali
        | None
    ) = None,
) -> list[mersenne_backend.dominio.problema.Problema]:
    """Proietta tutti i problemi di una gara."""
    return await _proietta_problemi(
        gara_id,
        punto_proiezione,
        connessione,
        contesto_strutturale=contesto_strutturale,
    )


async def proietta_problema(
    problema: Problema,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> mersenne_backend.dominio.problema.Problema:
    """Proietta un problema usando la cronologia collettiva."""
    problemi = await _proietta_problemi(
        typing.cast("int", problema.__dict__["gara_id"]), punto_proiezione
    )
    return next(elemento for elemento in problemi if elemento.id == problema.id)
