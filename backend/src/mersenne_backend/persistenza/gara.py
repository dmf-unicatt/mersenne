# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello persistente di una gara."""

import secrets
import typing
import uuid

import tortoise.backends.base.client
import tortoise.fields
import tortoise.models
import tortoise.transactions

import mersenne_backend.dominio.gara
import mersenne_backend.persistenza
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.scritture_protette

if typing.TYPE_CHECKING:
    import mersenne_backend.persistenza.contesto_proiezione  # noqa: TC004


class _QuerySetGara(
    mersenne_backend.persistenza.scritture_protette.QuerySetScrittureProtette
):
    """Blocca scritture collettive che aggirano l'autorità della gara."""

    errore_aggiornamento = "La gara non si aggiorna via QuerySet"
    errore_creazione_collettiva = (
        "La gara si crea nel percorso di inizializzazione"
    )
    errore_aggiornamento_collettivo = "La gara non si aggiorna via QuerySet"
    errore_eliminazione = "La gara si elimina tramite il modello autorizzato"


class Gara(tortoise.models.Model):
    """Configurazione di una gara."""

    id = tortoise.fields.IntField(primary_key=True)
    identita = tortoise.fields.UUIDField(unique=True, default=uuid.uuid4)
    chiave_sorteggio = tortoise.fields.IntField(
        default=lambda: secrets.randbelow(2_147_483_647) + 1
    )
    nome = tortoise.fields.CharField(max_length=200)
    durata_secondi = tortoise.fields.IntField(default=120 * 60)
    durata_crescita_secondi = tortoise.fields.IntField(default=100 * 60)
    durata_oscuramento_secondi = tortoise.fields.IntField(default=0)
    intervallo_incremento_punti_problema_secondi = tortoise.fields.IntField(
        default=60
    )
    incremento_punti_problema_per_intervallo = tortoise.fields.IntField(
        default=1
    )
    blocco_incremento_punti_problema_dopo_soluzioni_corrette = (
        tortoise.fields.IntField(default=2, null=True)
    )
    incremento_punti_problema_per_risposta_errata = tortoise.fields.IntField(
        default=2
    )
    blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette = tortoise.fields.IntField(  # noqa: E501
        source_field="blocco_incremento_punti_errata_dopo_soluzioni_corrette",
        default=1,
        null=True,
    )
    max_risposte_errate_per_squadra_per_incremento_punti_problema = (
        tortoise.fields.IntField(default=1, null=True)
    )
    penalita_punti_squadra_per_risposta_errata = tortoise.fields.IntField(
        default=10
    )
    bonus_punti_per_ordine_risposte_corrette = tortoise.fields.JSONField(
        default=lambda: [20, 15, 10, 5, 3]
    )
    bonus_punti_per_soluzione_completa = tortoise.fields.JSONField(
        default=lambda: [50, 40, 30, 20, 10]
    )
    criteri_spareggio = tortoise.fields.JSONField(
        default=lambda: ["punteggio_jolly", "punteggi_problemi"]
    )
    punti_iniziali_squadra = tortoise.fields.IntField(null=True)
    moltiplicatore_jolly = tortoise.fields.IntField(default=2)
    criterio_assegnazione_premi = tortoise.fields.CharField(
        max_length=64, null=True
    )
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)
    inseritori = tortoise.fields.ManyToManyField(
        "modelli.Utente", related_name="gare_inserite"
    )

    class Meta(tortoise.models.Model.Meta):
        """Protegge i percorsi di scrittura della configurazione."""

        manager = mersenne_backend.persistenza.scritture_protette.gestore(
            _QuerySetGara
        )

    async def save(
        self,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        update_fields: typing.Iterable[str] | None = None,
        force_create: bool = False,
        force_update: bool = False,
    ) -> None:
        """Crea gara e identità iniziali nella stessa transazione."""
        if self._saved_in_db:
            connessione = using_db or self._choose_db(True)
            async with tortoise.transactions.in_transaction(
                connessione.connection_name
            ) as transazione:
                await (
                    mersenne_backend.persistenza.identita.verifica_scrivibilita_locale
                )(self.id, transazione)
                await super().save(
                    using_db=transazione,
                    update_fields=update_fields,
                    force_create=force_create,
                    force_update=force_update,
                )
            return
        connessione = using_db or self._choose_db(True)
        async with tortoise.transactions.in_transaction(
            connessione.connection_name
        ) as transazione:
            await super().save(
                using_db=transazione,
                update_fields=update_fields,
                force_create=force_create,
                force_update=force_update,
            )
            await mersenne_backend.persistenza.identita.inizializza_gara(
                self, transazione
            )

    async def delete(
        self,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
    ) -> None:
        """Consente la cancellazione solo all'autorità locale della gara."""
        connessione = using_db or self._choose_db(True)
        async with tortoise.transactions.in_transaction(
            connessione.connection_name
        ) as transazione:
            await (
                mersenne_backend.persistenza.identita.verifica_scrivibilita_locale
            )(self.id, transazione)
            await super().delete(using_db=transazione)


class RevisioneGara(mersenne_backend.persistenza.identita.Evento):
    """Revisione di uno o più parametri della gara."""

    famiglia_evento: typing.ClassVar[str] = "revisione_gara"
    conserva_al_reset: typing.ClassVar[bool] = True

    inseritore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="revisioni_parametri_gara_effettuate",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    durata_secondi = tortoise.fields.IntField(null=True)
    durata_crescita_secondi = tortoise.fields.IntField(null=True)
    durata_oscuramento_secondi = tortoise.fields.IntField(null=True)
    intervallo_incremento_punti_problema_secondi = tortoise.fields.IntField(
        null=True
    )
    incremento_punti_problema_per_intervallo = tortoise.fields.IntField(
        null=True
    )
    blocco_incremento_punti_problema_dopo_soluzioni_corrette = (
        tortoise.fields.IntField(null=True)
    )
    incremento_punti_problema_per_risposta_errata = tortoise.fields.IntField(
        null=True
    )
    blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette = tortoise.fields.IntField(  # noqa: E501
        source_field="blocco_incremento_punti_errata_dopo_soluzioni_corrette",
        null=True,
    )
    max_risposte_errate_per_squadra_per_incremento_punti_problema = (
        tortoise.fields.IntField(null=True)
    )
    penalita_punti_squadra_per_risposta_errata = tortoise.fields.IntField(
        null=True
    )
    bonus_punti_per_ordine_risposte_corrette = tortoise.fields.JSONField(
        null=True
    )
    bonus_punti_per_soluzione_completa = tortoise.fields.JSONField(null=True)
    criteri_spareggio = tortoise.fields.JSONField(null=True)
    punti_iniziali_squadra = tortoise.fields.IntField(null=True)
    moltiplicatore_jolly = tortoise.fields.IntField(null=True)
    criterio_assegnazione_premi = tortoise.fields.CharField(
        max_length=64, null=True
    )
    campi_modificati = tortoise.fields.JSONField(default=list)
    revisione_precedente = tortoise.fields.ForeignKeyField(
        "modelli.RevisioneGara",
        related_name="sostituita_da",
        null=True,
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )

    class Meta(mersenne_backend.persistenza.identita.Evento.Meta):
        """Vincoli della cronologia persistita."""

        abstract = False
        manager = mersenne_backend.persistenza.identita.gestore_eventi()


async def proietta_gara(
    gara: Gara,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
    *,
    contesto_strutturale: (
        mersenne_backend.persistenza.contesto_proiezione.ContestoDatiStrutturali
        | None
    ) = None,
) -> mersenne_backend.dominio.gara.Gara:
    """Applica le revisioni alla configurazione di gara."""
    if contesto_strutturale is not None:
        contesto_strutturale.verifica_punto(gara.id, punto_proiezione)
        gara = contesto_strutturale.gara
    limite_sequenza = punto_proiezione.sequenza
    configurazione = mersenne_backend.dominio.gara.Gara(
        durata_secondi=gara.durata_secondi,
        durata_crescita_secondi=gara.durata_crescita_secondi,
        durata_oscuramento_secondi=gara.durata_oscuramento_secondi,
        intervallo_incremento_punti_problema_secondi=(
            gara.intervallo_incremento_punti_problema_secondi
        ),
        incremento_punti_problema_per_intervallo=(
            gara.incremento_punti_problema_per_intervallo
        ),
        blocco_incremento_punti_problema_dopo_soluzioni_corrette=(
            gara.blocco_incremento_punti_problema_dopo_soluzioni_corrette
        ),
        incremento_punti_problema_per_risposta_errata=(
            gara.incremento_punti_problema_per_risposta_errata
        ),
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=(
            gara.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
        ),
        max_risposte_errate_per_squadra_per_incremento_punti_problema=(
            gara.max_risposte_errate_per_squadra_per_incremento_punti_problema
        ),
        penalita_punti_squadra_per_risposta_errata=(
            gara.penalita_punti_squadra_per_risposta_errata
        ),
        bonus_punti_per_ordine_risposte_corrette=tuple(
            gara.bonus_punti_per_ordine_risposte_corrette
        ),
        bonus_punti_per_soluzione_completa=tuple(
            gara.bonus_punti_per_soluzione_completa
        ),
        criteri_spareggio=tuple(gara.criteri_spareggio),
        punti_iniziali_squadra=gara.punti_iniziali_squadra,
        moltiplicatore_jolly=gara.moltiplicatore_jolly,
        criterio_assegnazione_premi=gara.criterio_assegnazione_premi,
    )
    if contesto_strutturale is None:
        query_revisioni = RevisioneGara.filter(gara_id=gara.id)
        if limite_sequenza is not None:
            query_revisioni = query_revisioni.filter(
                sequenza__lte=limite_sequenza
            )
        revisioni = await query_revisioni.order_by("sequenza")
    else:
        revisioni = [
            revisione
            for revisione in contesto_strutturale.revisioni_gara
            if limite_sequenza is None or revisione.sequenza <= limite_sequenza
        ]
    revisioni_dominio = []
    for revisione in revisioni:
        revisioni_dominio.append(
            mersenne_backend.dominio.gara.RevisioneGara(
                id=revisione.id,
                sequenza=revisione.sequenza,
                revisione_precedente_id=(
                    revisione.__dict__["revisione_precedente_id"]
                ),
                campi_modificati=tuple(revisione.campi_modificati),
                durata_secondi=revisione.durata_secondi,
                durata_crescita_secondi=revisione.durata_crescita_secondi,
                durata_oscuramento_secondi=revisione.durata_oscuramento_secondi,
                intervallo_incremento_punti_problema_secondi=(
                    revisione.intervallo_incremento_punti_problema_secondi
                ),
                incremento_punti_problema_per_intervallo=(
                    revisione.incremento_punti_problema_per_intervallo
                ),
                blocco_incremento_punti_problema_dopo_soluzioni_corrette=(
                    revisione.blocco_incremento_punti_problema_dopo_soluzioni_corrette
                ),
                incremento_punti_problema_per_risposta_errata=(
                    revisione.incremento_punti_problema_per_risposta_errata
                ),
                blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=(
                    revisione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
                ),
                max_risposte_errate_per_squadra_per_incremento_punti_problema=(
                    revisione.max_risposte_errate_per_squadra_per_incremento_punti_problema
                ),
                penalita_punti_squadra_per_risposta_errata=(
                    revisione.penalita_punti_squadra_per_risposta_errata
                ),
                bonus_punti_per_ordine_risposte_corrette=(
                    None
                    if revisione.bonus_punti_per_ordine_risposte_corrette
                    is None
                    else tuple(
                        revisione.bonus_punti_per_ordine_risposte_corrette
                    )
                ),
                bonus_punti_per_soluzione_completa=(
                    None
                    if revisione.bonus_punti_per_soluzione_completa is None
                    else tuple(revisione.bonus_punti_per_soluzione_completa)
                ),
                criteri_spareggio=(
                    None
                    if revisione.criteri_spareggio is None
                    else tuple(revisione.criteri_spareggio)
                ),
                punti_iniziali_squadra=revisione.punti_iniziali_squadra,
                moltiplicatore_jolly=revisione.moltiplicatore_jolly,
                criterio_assegnazione_premi=revisione.criterio_assegnazione_premi,
            )
        )
    risultato = mersenne_backend.dominio.gara.proietta_gara(
        configurazione, revisioni_dominio
    )
    return risultato
