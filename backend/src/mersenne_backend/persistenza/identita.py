# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Identità persistenti e chiave canonica degli eventi locali."""

import contextvars
import dataclasses
import datetime as dt
import enum
import typing
import uuid

import tortoise
import tortoise.backends.base.client
import tortoise.expressions
import tortoise.fields
import tortoise.models
import tortoise.queryset
import tortoise.transactions

import mersenne_backend.persistenza.scritture_protette
import mersenne_backend.persistenza.sequenza_gara


def _normalizza_avvenuto_il_importato(valore: object) -> dt.datetime:
    """Valida un timestamp sorgente consapevole e lo converte in UTC."""
    if not isinstance(valore, dt.datetime):
        raise TypeError("avvenuto_il deve essere un datetime")
    if valore.tzinfo is None or valore.utcoffset() is None:
        raise ValueError("avvenuto_il deve includere un fuso orario")
    return valore.astimezone(dt.UTC)


@dataclasses.dataclass(frozen=True)
class _AutorizzazioneReset:
    """Perimetro transazionale dell'unica operazione di reset."""

    gara_id: int
    esecuzione_precedente: uuid.UUID
    esecuzione_nuova: uuid.UUID
    sequenza: int | None
    connessione: tortoise.backends.base.client.BaseDBAsyncClient


class _QuerySetEvento(
    mersenne_backend.persistenza.scritture_protette.QuerySetScrittureProtette
):
    """Blocca scritture collettive che aggirano i percorsi evento."""

    errore_aggiornamento = (
        "Gli eventi si modificano solo con percorsi autorizzati"
    )
    errore_creazione_collettiva = (
        "Gli eventi si persistono esclusivamente con registra"
    )
    errore_aggiornamento_collettivo = (
        "Gli eventi si modificano solo con percorsi autorizzati"
    )

    def delete(self) -> tortoise.queryset.DeleteQuery:
        """Consente eliminazioni collettive soltanto nel reset."""
        autorizzazione = _autorizzazione_reset.get()
        if (
            autorizzazione is None
            or typing.cast("type[Evento]", self.model).conserva_al_reset
        ):
            raise RuntimeError(
                "Gli eventi si eliminano esclusivamente mediante reset"
            )
        return tortoise.queryset.QuerySet.delete(self)


class _QuerySetPartecipazione(
    mersenne_backend.persistenza.scritture_protette.QuerySetScrittureProtette
):
    """Protegge ruolo e coordinate da modifiche ORM generiche."""

    errore_aggiornamento = "La partecipazione non si aggiorna via QuerySet"
    errore_creazione_collettiva = "La partecipazione si crea con la gara"
    errore_aggiornamento_collettivo = (
        "La partecipazione non si aggiorna via QuerySet"
    )
    errore_eliminazione = "La partecipazione si elimina insieme alla gara"


class _QuerySetCoordinatePersistenti(
    mersenne_backend.persistenza.scritture_protette.QuerySetScrittureProtette
):
    """Blocca mutazioni dirette delle coordinate autoritative persistenti."""

    errore_aggiornamento = (
        "Le coordinate autoritative non si aggiornano via QuerySet"
    )
    errore_creazione_collettiva = (
        "Le coordinate autoritative si creano nei percorsi autorizzati"
    )
    errore_aggiornamento_collettivo = (
        "Le coordinate autoritative non si aggiornano via QuerySet"
    )
    errore_eliminazione = (
        "Le coordinate autoritative non si eliminano via QuerySet"
    )


def gestore_eventi() -> (
    mersenne_backend.persistenza.scritture_protette.GestoreScrittureProtette
):
    """Crea il gestore ORM comune per ogni famiglia di eventi."""
    return mersenne_backend.persistenza.scritture_protette.gestore(
        _QuerySetEvento
    )


class Installazione(tortoise.models.Model):
    """Identità opaca e stabile della singola installazione logica."""

    id = tortoise.fields.IntField(primary_key=True, default=1)
    identita = tortoise.fields.UUIDField(unique=True, default=uuid.uuid4)
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)


class RuoloPartecipazione(enum.StrEnum):
    """Ruolo dell'installazione nella singola gara."""

    AUTORITA = "autorita"
    DISCENDENTE = "discendente"


class ScritturaLocaleNegata(PermissionError):  # noqa: N818 - nome italiano
    """L'installazione locale non può originare mutazioni per la gara."""


@dataclasses.dataclass(frozen=True)
class ContestoScritturaLocale:
    """Coordinate verificate nella transazione che autorizza la scrittura."""

    gara: tortoise.models.Model
    partecipazione: PartecipazioneLocale
    esecuzione: Esecuzione
    linea_autorita: LineaAutorita
    connessione: tortoise.backends.base.client.BaseDBAsyncClient


class Esecuzione(tortoise.models.Model):
    """Esecuzione sportiva di una gara, ordinata entro quella gara."""

    identita = tortoise.fields.UUIDField(primary_key=True, default=uuid.uuid4)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="esecuzioni",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    generazione = tortoise.fields.IntField()
    precedente = tortoise.fields.ForeignKeyField(
        "modelli.Esecuzione",
        related_name="successive",
        null=True,
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    async def save(
        self,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        update_fields: typing.Iterable[str] | None = None,
        force_create: bool = False,
        force_update: bool = False,
    ) -> None:
        """Vincola generazione e predecessore alla stessa gara."""
        connessione = using_db or self._choose_db(True)
        gara_id = typing.cast("int", object.__getattribute__(self, "gara_id"))
        precedente_id = typing.cast(
            "uuid.UUID | None", object.__getattribute__(self, "precedente_id")
        )
        if self.generazione == 1:
            if precedente_id is not None:
                raise ValueError("La prima esecuzione non ha predecessore")
        else:
            if precedente_id is None:
                raise ValueError("L'esecuzione deve avere un predecessore")
            precedente = await Esecuzione.get(
                identita=precedente_id, using_db=connessione
            )
            if (
                typing.cast(
                    "int", object.__getattribute__(precedente, "gara_id")
                )
                != gara_id
                or precedente.generazione != self.generazione - 1
            ):
                raise ValueError("Il predecessore appartiene a un'altra gara")
        if _scrittura_esecuzione_autorizzata.get() is None:
            raise RuntimeError(
                "L'esecuzione si crea soltanto durante inizializzazione o reset"
            )
        await super().save(
            using_db=connessione,
            update_fields=update_fields,
            force_create=force_create,
            force_update=force_update,
        )

    class Meta(tortoise.models.Model.Meta):
        """Una sola esecuzione per generazione della gara."""

        unique_together = (("gara", "generazione"),)
        manager = mersenne_backend.persistenza.scritture_protette.gestore(
            _QuerySetCoordinatePersistenti
        )

    async def delete(
        self,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
    ) -> None:
        """Conserva la storia delle esecuzioni fino alla cascata della gara."""
        del self, using_db
        raise RuntimeError("L'esecuzione si elimina insieme alla gara")


class LineaAutorita(tortoise.models.Model):
    """Linea opaca dell'autorità, distinta dall'esecuzione sportiva."""

    identita = tortoise.fields.UUIDField(primary_key=True, default=uuid.uuid4)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="linee_autorita",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    generazione = tortoise.fields.IntField()
    precedente = tortoise.fields.ForeignKeyField(
        "modelli.LineaAutorita",
        related_name="successive",
        null=True,
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    creata_il = tortoise.fields.DatetimeField(auto_now_add=True)

    async def save(
        self,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        update_fields: typing.Iterable[str] | None = None,
        force_create: bool = False,
        force_update: bool = False,
    ) -> None:
        """Vincola generazione e predecessore alla stessa gara."""
        connessione = using_db or self._choose_db(True)
        gara_id = typing.cast("int", object.__getattribute__(self, "gara_id"))
        precedente_id = typing.cast(
            "uuid.UUID | None", object.__getattribute__(self, "precedente_id")
        )
        if self.generazione == 1:
            if precedente_id is not None:
                raise ValueError("La prima linea non ha predecessore")
        else:
            if precedente_id is None:
                raise ValueError("La linea deve avere un predecessore")
            precedente = await LineaAutorita.get(
                identita=precedente_id, using_db=connessione
            )
            if (
                typing.cast(
                    "int", object.__getattribute__(precedente, "gara_id")
                )
                != gara_id
                or precedente.generazione != self.generazione - 1
            ):
                raise ValueError("Il predecessore appartiene a un'altra gara")
        if not _scrittura_linea_autorizzata.get():
            raise RuntimeError(
                "La linea si crea soltanto durante "
                "l'inizializzazione della gara"
            )
        await super().save(
            using_db=connessione,
            update_fields=update_fields,
            force_create=force_create,
            force_update=force_update,
        )

    class Meta(tortoise.models.Model.Meta):
        """Una sola linea per generazione della gara."""

        unique_together = (("gara", "generazione"),)
        manager = mersenne_backend.persistenza.scritture_protette.gestore(
            _QuerySetCoordinatePersistenti
        )

    async def delete(
        self,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
    ) -> None:
        """Conserva la storia delle linee fino alla cascata della gara."""
        del self, using_db
        raise RuntimeError("La linea si elimina insieme alla gara")


class Evento(tortoise.models.Model):
    """Base astratta delle famiglie di eventi persistenti."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name=False,
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    esecuzione = tortoise.fields.ForeignKeyField(
        "modelli.Esecuzione",
        related_name=False,
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    linea_autorita = tortoise.fields.ForeignKeyField(
        "modelli.LineaAutorita",
        related_name=False,
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    sequenza = tortoise.fields.IntField()
    avvenuto_il = tortoise.fields.DatetimeField()
    registrato_il = tortoise.fields.DatetimeField(auto_now_add=True)
    famiglia_evento: typing.ClassVar[str]
    conserva_al_reset: typing.ClassVar[bool]

    class Meta(tortoise.models.Model.Meta):
        """Vincolo canonico ereditato da ogni tabella concreta."""

        abstract = True
        unique_together = (("esecuzione", "linea_autorita", "sequenza"),)

    @property
    def famiglia(self) -> str:
        """Restituisce il discriminante stabile dichiarato dal modello."""
        return type(self).famiglia_evento

    async def save(
        self,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        update_fields: typing.Iterable[str] | None = None,
        force_create: bool = False,
        force_update: bool = False,
    ) -> None:
        """Valida coordinate e famiglia prima della persistenza."""
        if update_fields is not None:
            update_fields = tuple(update_fields)
        nome_famiglia = type(self).__dict__.get("famiglia_evento")
        politica_reset = type(self).__dict__.get("conserva_al_reset")
        if not isinstance(nome_famiglia, str) or not nome_famiglia:
            raise RuntimeError("La famiglia dell'evento non è dichiarata")
        if not isinstance(politica_reset, bool):
            raise RuntimeError(
                "La politica di reset dell'evento non è dichiarata"
            )
        if not self._saved_in_db and not _creazione_evento_autorizzata.get():
            raise RuntimeError("Gli eventi si creano con registra")
        if self._saved_in_db and force_create:
            raise RuntimeError(
                "Un evento persistito non si ricrea con force_create"
            )
        if self.sequenza < 1:
            raise ValueError("La sequenza dell'evento deve essere positiva")
        connessione = using_db or self._choose_db(True)
        gara_id = typing.cast("int", object.__getattribute__(self, "gara_id"))
        esecuzione_id = typing.cast(
            "uuid.UUID", object.__getattribute__(self, "esecuzione_id")
        )
        linea_autorita_id = typing.cast(
            "uuid.UUID", object.__getattribute__(self, "linea_autorita_id")
        )
        async with tortoise.transactions.in_transaction(
            connessione.connection_name
        ) as transazione:
            esecuzione_corretta = (
                await Esecuzione.filter(identita=esecuzione_id, gara_id=gara_id)
                .using_db(transazione)
                .exists()
            )
            linea_corretta = (
                await LineaAutorita.filter(
                    identita=linea_autorita_id, gara_id=gara_id
                )
                .using_db(transazione)
                .exists()
            )
            if not esecuzione_corretta or not linea_corretta:
                raise ValueError(
                    "L'evento deve riferirsi alla stessa gara delle coordinate"
                )
            if self._saved_in_db:
                precedente = await type(self).get(
                    id=typing.cast("int", object.__getattribute__(self, "id")),
                    using_db=transazione,
                )
                autorizzazione = _autorizzazione_reset.get()
                campi_reset = {"esecuzione_id", "sequenza"}
                reset_valido = (
                    update_fields is not None
                    and set(update_fields) == campi_reset
                    and autorizzazione is not None
                    and autorizzazione.connessione is connessione
                    and autorizzazione.gara_id == gara_id
                    and autorizzazione.esecuzione_precedente
                    == object.__getattribute__(precedente, "esecuzione_id")
                    and autorizzazione.esecuzione_nuova == esecuzione_id
                    and autorizzazione.sequenza == self.sequenza
                    and type(self).conserva_al_reset
                    and object.__getattribute__(precedente, "linea_autorita_id")
                    == linea_autorita_id
                )
                if not reset_valido:
                    raise ValueError(
                        "Gli eventi persistiti sono immutabili fuori dal reset"
                    )
            await super().save(
                using_db=transazione,
                update_fields=update_fields,
                force_create=force_create,
                force_update=force_update,
            )

    @classmethod
    async def create(
        cls: type[typing.Self],
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        **campi: typing.Any,  # noqa: ANN401 - campi ORM dinamici
    ) -> typing.Self:
        """Rifiuta la creazione ORM non mediata dalla registrazione."""
        del using_db, campi
        raise RuntimeError("Gli eventi si creano esclusivamente con registra")

    @classmethod
    async def get_or_create(
        cls: type[typing.Self],
        defaults: dict[str, object] | None = None,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        **campi: typing.Any,  # noqa: ANN401 - campi ORM dinamici
    ) -> typing.NoReturn:
        """Rifiuta la creazione o l'aggiornamento ORM impliciti."""
        del cls, defaults, using_db, campi
        raise RuntimeError(
            "Gli eventi si persistono esclusivamente con registra"
        )

    @classmethod
    async def update_or_create(
        cls: type[typing.Self],
        defaults: dict[str, object] | None = None,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        **campi: typing.Any,  # noqa: ANN401 - campi ORM dinamici
    ) -> typing.NoReturn:
        """Rifiuta gli aggiornamenti ORM impliciti degli eventi."""
        del cls, defaults, using_db, campi
        raise RuntimeError(
            "Gli eventi si persistono esclusivamente con registra"
        )

    @classmethod
    def bulk_create(
        cls: type[typing.Self],
        objects: typing.Iterable[typing.Self],
        batch_size: int | None = None,
        ignore_conflicts: bool = False,
        update_fields: typing.Iterable[str] | None = None,
        on_conflict: typing.Iterable[str] | None = None,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
    ) -> typing.NoReturn:
        """Rifiuta la creazione collettiva che aggira l'allocatore."""
        del (
            cls,
            objects,
            batch_size,
            ignore_conflicts,
            update_fields,
            on_conflict,
            using_db,
        )
        raise RuntimeError(
            "Gli eventi si persistono esclusivamente con registra"
        )

    @classmethod
    def bulk_update(
        cls: type[typing.Self],
        objects: typing.Iterable[typing.Self],
        fields: typing.Iterable[str],
        batch_size: int | None = None,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
    ) -> typing.NoReturn:
        """Rifiuta l'aggiornamento collettivo delle identità canoniche."""
        del cls, objects, fields, batch_size, using_db
        raise RuntimeError(
            "Gli eventi si modificano solo con percorsi autorizzati"
        )

    async def delete(
        self,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
    ) -> None:
        """Rifiuta la cancellazione individuale fuori dal reset."""
        del self, using_db
        raise RuntimeError(
            "Gli eventi si eliminano esclusivamente mediante reset"
        )

    @classmethod
    async def registra(
        cls: type[typing.Self],
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        **campi: typing.Any,  # noqa: ANN401 - campi ORM dinamici
    ) -> typing.Self:
        """Registra un evento usando l'orologio autorevole della persistenza."""
        if any(
            nome in campi
            for nome in (
                "avvenuto_il",
                "registrato_il",
                "sequenza",
                "esecuzione",
                "esecuzione_id",
                "linea_autorita",
                "linea_autorita_id",
                "tempo_gara_millisecondi",
            )
        ):
            raise ValueError(
                "L'ingresso ordinario non accetta tempi o coordinate autorevoli"
            )
        return await _crea_evento(cls, using_db, None, campi, "ordinaria")

    @classmethod
    async def crea_importato(
        cls: type[typing.Self],
        sequenza: int,
        avvenuto_il: dt.datetime,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        **campi: typing.Any,  # noqa: ANN401 - campi ORM dinamici
    ) -> typing.Self:
        """Crea un evento da importazione verificando la sequenza sorgente."""
        campi["avvenuto_il"] = _normalizza_avvenuto_il_importato(avvenuto_il)
        return await _crea_evento(
            cls, using_db, sequenza, campi, "importazione"
        )


class EventoConTempoCorrettivo:
    """Ingresso comune per revisioni con tempo sportivo corretto."""

    @classmethod
    async def registra(
        cls: type[typing.Self],
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        **campi: typing.Any,  # noqa: ANN401 - campi ORM dinamici
    ) -> typing.Self:
        """Registra una revisione con le sole coordinate correttive."""
        if any(
            nome in campi
            for nome in (
                "avvenuto_il",
                "registrato_il",
                "sequenza",
                "esecuzione",
                "esecuzione_id",
                "linea_autorita",
                "linea_autorita_id",
            )
        ):
            raise ValueError("La revisione non accetta coordinate autorevoli")
        evento = await _crea_evento(
            typing.cast("type[Evento]", cls), using_db, None, campi, "revisione"
        )
        return typing.cast("typing.Self", evento)


def ora_corrente_utc() -> dt.datetime:
    """Restituisce l'istante corrente con fuso UTC per gli eventi locali."""
    return dt.datetime.now(dt.UTC)


async def _crea_evento[TipoEvento: Evento](
    cls: type[TipoEvento],
    using_db: tortoise.backends.base.client.BaseDBAsyncClient | None,
    sequenza_attesa: int | None,
    campi: dict[str, typing.Any],
    modalita: typing.Literal["ordinaria", "revisione", "importazione"],
) -> TipoEvento:
    """Assegna coordinate canoniche e salva l'evento atomicamente."""
    import mersenne_backend.persistenza.gara

    if sequenza_attesa is not None and sequenza_attesa < 1:
        raise ValueError("La sequenza dell'evento non è valida")
    if modalita == "importazione" and "avvenuto_il" not in campi:
        raise ValueError("L'importazione deve conservare avvenuto_il")
    if modalita != "importazione" and "avvenuto_il" in campi:
        raise ValueError("avvenuto_il è assegnato dall'orologio autorevole")
    if any(
        nome in campi
        for nome in (
            "sequenza",
            "esecuzione",
            "esecuzione_id",
            "linea_autorita",
            "linea_autorita_id",
            "famiglia",
            "registrato_il",
        )
    ):
        raise ValueError("Le coordinate canoniche sono assegnate dal sistema")
    connessione = using_db or cls._choose_db(True)
    async with tortoise.transactions.in_transaction(
        connessione.connection_name
    ) as transazione:
        gara_id = campi.get("gara_id")
        gara = campi.get("gara")
        if gara_id is None and isinstance(gara, tortoise.models.Model):
            gara_id = getattr(gara, "id", None)
        if not isinstance(gara_id, int):
            raise ValueError("L'evento deve riferirsi a una gara")
        contesto = await verifica_scrivibilita_locale(gara_id, transazione)
        if modalita == "importazione":
            avvenuto_il = _normalizza_avvenuto_il_importato(
                campi["avvenuto_il"]
            )
            campi["avvenuto_il"] = avvenuto_il
        else:
            avvenuto_il = ora_corrente_utc()
            campi["avvenuto_il"] = avvenuto_il
        if (
            modalita == "ordinaria"
            and "tempo_gara_millisecondi" in cls._meta.fields
        ):
            import mersenne_backend.dominio.tempo
            import mersenne_backend.persistenza.tempo

            tempo_gara = mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
                await mersenne_backend.persistenza.tempo.cronologia_dominio(
                    gara_id, connessione=transazione
                ),
                avvenuto_il,
            )
            if tempo_gara is None:
                raise ValueError(
                    "Un evento temporizzato richiede una gara iniziata"
                )
            campi["tempo_gara_millisecondi"] = tempo_gara // dt.timedelta(
                milliseconds=1
            )
        sequenza_allocata = int(
            await mersenne_backend.persistenza.sequenza_gara._assegna_prossima(
                gara_id, transazione
            )
        )
        if sequenza_attesa is not None and sequenza_attesa != sequenza_allocata:
            raise ValueError(
                "La sequenza richiesta non coincide con quella allocata"
            )
        campi["gara_id"] = gara_id
        campi["esecuzione_id"] = contesto.esecuzione.identita
        campi["linea_autorita_id"] = contesto.linea_autorita.identita
        campi["sequenza"] = sequenza_allocata
        istanza = cls(**campi)
        token = _creazione_evento_autorizzata.set(True)
        try:
            await istanza.save(using_db=contesto.connessione, force_create=True)
        finally:
            _creazione_evento_autorizzata.reset(token)
        return istanza


def modelli_evento() -> tuple[type[Evento], ...]:
    """Individua i payload registrati da Tortoise senza liste parallele."""
    modelli = tortoise.Tortoise.apps["modelli"].values()
    return tuple(
        typing.cast("type[Evento]", modello)
        for modello in modelli
        if isinstance(modello, type)
        and modello is not Evento
        and issubclass(modello, Evento)
    )


def verifica_famiglie_evento() -> None:
    """Verifica dichiarazione e politica di reset di ogni famiglia ORM."""
    nomi_coordinate_evento = {
        "tempo_gara_millisecondi",
        "avvenuto_il",
        "revisione_precedente_id",
        "revisioni_precedenti_id",
    }
    candidati_strutturali = tuple(
        modello
        for modello in tortoise.Tortoise.apps["modelli"].values()
        if isinstance(modello, type)
        and hasattr(modello, "_meta")
        and "gara_id" in modello._meta.fields_map
        and nomi_coordinate_evento.intersection(modello._meta.fields_map)
    )
    candidati_non_integrati = [
        modello.__name__
        for modello in candidati_strutturali
        if not issubclass(modello, Evento)
    ]
    if candidati_non_integrati:
        raise RuntimeError(
            "Modelli con coordinate evento non integrati: "
            + ", ".join(candidati_non_integrati)
        )
    candidati = tuple(
        modello
        for modello in tortoise.Tortoise.apps["modelli"].values()
        if isinstance(modello, type)
        and (
            "famiglia_evento" in modello.__dict__
            or "conserva_al_reset" in modello.__dict__
        )
    )
    mancanti = [
        modello.__name__
        for modello in candidati
        if not issubclass(modello, Evento)
    ]
    if mancanti:
        raise RuntimeError(
            "Famiglie evento non integrate: " + ", ".join(mancanti)
        )
    modelli = modelli_evento()
    if any(
        "famiglia_evento" not in modello.__dict__
        or not isinstance(modello.__dict__["famiglia_evento"], str)
        or not modello.__dict__["famiglia_evento"]
        or "conserva_al_reset" not in modello.__dict__
        or not isinstance(modello.__dict__["conserva_al_reset"], bool)
        for modello in modelli
    ):
        raise RuntimeError(
            "Ogni evento deve dichiarare famiglia e politica di reset"
        )
    famiglie = [modello.famiglia_evento for modello in modelli]
    if len(famiglie) != len(set(famiglie)):
        raise RuntimeError("Le famiglie persistenti devono essere univoche")


def famiglie_evento_per_reset(*, conserva: bool) -> tuple[str, ...]:
    """Restituisce famiglie da mantenere o cancellare nel reset locale."""
    verifica_famiglie_evento()
    return tuple(
        modello.famiglia_evento
        for modello in modelli_evento()
        if modello.conserva_al_reset is conserva
    )


_creazione_evento_autorizzata: contextvars.ContextVar[bool] = (
    contextvars.ContextVar("creazione_evento_autorizzata", default=False)
)
_autorizzazione_reset: contextvars.ContextVar[_AutorizzazioneReset | None] = (
    contextvars.ContextVar("autorizzazione_reset", default=None)
)
_inizializzazione_partecipazione: contextvars.ContextVar[bool] = (
    contextvars.ContextVar("inizializzazione_partecipazione", default=False)
)
_scrittura_esecuzione_autorizzata: contextvars.ContextVar[
    typing.Literal["inizializzazione", "reset"] | None
] = contextvars.ContextVar("scrittura_esecuzione_autorizzata", default=None)
_scrittura_linea_autorizzata: contextvars.ContextVar[bool] = (
    contextvars.ContextVar("scrittura_linea_autorizzata", default=False)
)


async def resetta_gara(gara_id: int) -> bool:
    """Esegue atomicamente il reset sportivo e riordina le revisioni."""
    import mersenne_backend.persistenza.problema
    import mersenne_backend.persistenza.squadra

    modelli = tortoise.Tortoise.apps["modelli"]
    modello_gara = typing.cast("type[tortoise.models.Model]", modelli["Gara"])
    async with tortoise.transactions.in_transaction() as connessione:
        gara = await (
            modello_gara.select_for_update()
            .using_db(connessione)
            .get_or_none(id=gara_id)
        )
        if gara is None:
            return False
        contesto = await verifica_scrivibilita_locale(gara_id, connessione)
        esecuzione_precedente = contesto.esecuzione
        token_esecuzione = _scrittura_esecuzione_autorizzata.set("reset")
        try:
            esecuzione_nuova = await Esecuzione.create(
                gara_id=gara_id,
                generazione=esecuzione_precedente.generazione + 1,
                precedente_id=esecuzione_precedente.identita,
                using_db=connessione,
            )
        finally:
            _scrittura_esecuzione_autorizzata.reset(token_esecuzione)
        await _resetta_eventi_gara(
            gara_id, esecuzione_precedente, esecuzione_nuova, connessione
        )
        for elementi in (
            await mersenne_backend.persistenza.squadra.Squadra.filter(
                gara_id=gara_id
            ).using_db(connessione),
            await mersenne_backend.persistenza.problema.Problema.filter(
                gara_id=gara_id
            ).using_db(connessione),
        ):
            for elemento in elementi:
                elemento.sequenza_creazione = 0
                elemento.tempo_creazione_millisecondi = None
                await elemento.save(
                    using_db=connessione,
                    update_fields=[
                        "sequenza_creazione",
                        "tempo_creazione_millisecondi",
                    ],
                )
    return True


async def _resetta_eventi_gara(
    gara_id: int,
    esecuzione_precedente: Esecuzione,
    esecuzione_nuova: Esecuzione,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient,
) -> None:
    """Elimina solo eventi operativi e ricolloca le revisioni superstiti."""
    gara_precedente = typing.cast(
        "int", object.__getattribute__(esecuzione_precedente, "gara_id")
    )
    gara_nuova = typing.cast(
        "int", object.__getattribute__(esecuzione_nuova, "gara_id")
    )
    if gara_precedente != gara_id or gara_nuova != gara_id:
        raise ValueError("Le esecuzioni del reset devono appartenere alla gara")
    if (
        object.__getattribute__(esecuzione_nuova, "precedente_id")
        != esecuzione_precedente.identita
        or esecuzione_nuova.generazione != esecuzione_precedente.generazione + 1
    ):
        raise ValueError("La nuova esecuzione non segue quella precedente")
    linea_corrente = await (
        LineaAutorita.filter(gara_id=gara_id)
        .using_db(connessione)
        .order_by("-generazione")
        .first()
    )
    if linea_corrente is None:
        raise RuntimeError("La gara non ha una linea di autorità persistita")
    eventi_conservati: list[Evento] = []
    esecuzione_id = esecuzione_precedente.identita
    for modello in modelli_evento():
        eventi = modello.filter(
            gara_id=gara_id, esecuzione_id=esecuzione_id
        ).using_db(connessione)
        if modello.conserva_al_reset:
            eventi_conservati.extend(await eventi)
        else:
            autorizzazione = _AutorizzazioneReset(
                gara_id,
                esecuzione_id,
                esecuzione_nuova.identita,
                None,
                connessione,
            )
            token = _autorizzazione_reset.set(autorizzazione)
            try:
                await eventi.delete()
            finally:
                _autorizzazione_reset.reset(token)
    eventi_conservati.sort(key=lambda evento: evento.sequenza)
    await mersenne_backend.persistenza.sequenza_gara._azzera_per_reset(
        gara_id, connessione
    )
    for sequenza, evento in enumerate(eventi_conservati, start=1):
        sequenza_allocata = (
            await mersenne_backend.persistenza.sequenza_gara._assegna_prossima(
                gara_id, connessione
            )
        )
        if sequenza_allocata != sequenza:
            raise RuntimeError("La sequenza del reset non è consecutiva")
        evento.esecuzione_id = esecuzione_nuova.identita
        evento.sequenza = sequenza
        autorizzazione = _AutorizzazioneReset(
            gara_id,
            esecuzione_id,
            esecuzione_nuova.identita,
            sequenza,
            connessione,
        )
        token = _autorizzazione_reset.set(autorizzazione)
        try:
            await evento.save(
                using_db=connessione,
                update_fields=["esecuzione_id", "sequenza"],
            )
        finally:
            _autorizzazione_reset.reset(token)


async def inizializza_installazione(
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
) -> Installazione:
    """Crea una sola identità installazione, preservandola ai riavvii."""
    installazione, _ = await Installazione.get_or_create(
        id=1, defaults={"identita": uuid.uuid4()}, using_db=connessione
    )
    return installazione


async def inizializza_gara(
    gara: tortoise.models.Model,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient,
) -> None:
    """Crea la prima esecuzione, linea e partecipazione nella transazione."""
    await inizializza_installazione(connessione)
    gara_id = typing.cast("int", object.__getattribute__(gara, "id"))
    token_esecuzione = _scrittura_esecuzione_autorizzata.set("inizializzazione")
    try:
        await Esecuzione.create(gara=gara, generazione=1, using_db=connessione)
    finally:
        _scrittura_esecuzione_autorizzata.reset(token_esecuzione)
    token_linea = _scrittura_linea_autorizzata.set(True)
    try:
        await LineaAutorita.create(
            gara=gara, generazione=1, using_db=connessione
        )
    finally:
        _scrittura_linea_autorizzata.reset(token_linea)
    token = (
        mersenne_backend.persistenza.sequenza_gara._scrittura_contatore_autorizzata
    ).set("inizializzazione")
    try:
        await (mersenne_backend.persistenza.sequenza_gara.SequenzaGara.create)(
            gara=gara, using_db=connessione
        )
    finally:
        mersenne_backend.persistenza.sequenza_gara._scrittura_contatore_autorizzata.reset(
            token
        )
    linea = await LineaAutorita.get(
        gara_id=gara_id, generazione=1, using_db=connessione
    )
    token_partecipazione = _inizializzazione_partecipazione.set(True)
    try:
        await PartecipazioneLocale.create(
            installazione_id=1,
            gara=gara,
            linea_autorita=linea,
            ruolo=RuoloPartecipazione.AUTORITA,
            using_db=connessione,
        )
    finally:
        _inizializzazione_partecipazione.reset(token_partecipazione)


async def verifica_scrivibilita_locale(
    gara_id: int, connessione: tortoise.backends.base.client.BaseDBAsyncClient
) -> ContestoScritturaLocale:
    """Verifica autorità e coordinate nella transazione attiva."""
    import mersenne_backend.persistenza.gara

    gara = await (
        mersenne_backend.persistenza.gara.Gara.select_for_update()
        .using_db(connessione)
        .get_or_none(id=gara_id)
    )
    if gara is None:
        raise ScritturaLocaleNegata(
            "La gara non è disponibile per la scrittura locale"
        )
    partecipazione = await PartecipazioneLocale.get_or_none(
        gara_id=gara_id, installazione_id=1, using_db=connessione
    )
    if (
        partecipazione is None
        or partecipazione.ruolo != RuoloPartecipazione.AUTORITA
    ):
        raise ScritturaLocaleNegata(
            "L'installazione locale non ha autorità di scrittura per la gara"
        )
    linea_autorita_id = typing.cast(
        "uuid.UUID",
        object.__getattribute__(partecipazione, "linea_autorita_id"),
    )
    linea = await LineaAutorita.get_or_none(
        identita=linea_autorita_id, gara_id=gara_id, using_db=connessione
    )
    esecuzione_corrente = await (
        Esecuzione.filter(gara_id=gara_id)
        .using_db(connessione)
        .order_by("-generazione")
        .first()
    )
    linea_corrente = await (
        LineaAutorita.filter(gara_id=gara_id)
        .using_db(connessione)
        .order_by("-generazione")
        .first()
    )
    if (
        linea is None
        or linea_corrente is None
        or esecuzione_corrente is None
        or linea.identita != linea_corrente.identita
    ):
        raise ScritturaLocaleNegata(
            "La partecipazione locale non coincide con l'autorità corrente"
        )
    return ContestoScritturaLocale(
        gara, partecipazione, esecuzione_corrente, linea_corrente, connessione
    )


class PartecipazioneLocale(tortoise.models.Model):
    """Relazione locale persistente, con identità propria per generazione."""

    identita = tortoise.fields.UUIDField(primary_key=True, default=uuid.uuid4)
    installazione = tortoise.fields.ForeignKeyField(
        "modelli.Installazione",
        related_name="partecipazioni",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="partecipazioni_locali",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    linea_autorita = tortoise.fields.ForeignKeyField(
        "modelli.LineaAutorita",
        related_name="partecipazioni",
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    ruolo = tortoise.fields.CharEnumField(RuoloPartecipazione)

    async def save(
        self,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        update_fields: typing.Iterable[str] | None = None,
        force_create: bool = False,
        force_update: bool = False,
    ) -> None:
        """Crea il ruolo solo nel bootstrap atomico della gara."""
        if self._saved_in_db or not _inizializzazione_partecipazione.get():
            raise RuntimeError(
                "La partecipazione si crea con l'inizializzazione della gara"
            )
        connessione = using_db or self._choose_db(True)
        gara_id = typing.cast("int", object.__getattribute__(self, "gara_id"))
        linea_autorita_id = typing.cast(
            "uuid.UUID", object.__getattribute__(self, "linea_autorita_id")
        )
        linea = await LineaAutorita.get_or_none(
            identita=linea_autorita_id, gara_id=gara_id, using_db=connessione
        )
        if linea is None:
            raise ValueError(
                "La partecipazione deve riferirsi alla linea della gara"
            )
        await super().save(
            using_db=connessione,
            update_fields=update_fields,
            force_create=force_create,
            force_update=force_update,
        )

    @classmethod
    async def create(
        cls: type[typing.Self],
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        **campi: typing.Any,  # noqa: ANN401 - campi ORM dinamici
    ) -> typing.Self:
        """Rifiuta partecipazioni non inizializzate con la gara."""
        if not _inizializzazione_partecipazione.get():
            raise RuntimeError(
                "La partecipazione si crea con l'inizializzazione della gara"
            )
        return await super().create(using_db=using_db, **campi)

    async def delete(
        self,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
    ) -> None:
        """Conserva la partecipazione fino alla cascata della gara."""
        del self, using_db
        raise RuntimeError("La partecipazione si elimina insieme alla gara")

    class Meta(tortoise.models.Model.Meta):
        """Una relazione locale per installazione e gara."""

        unique_together = (("gara", "installazione"),)
        manager = mersenne_backend.persistenza.scritture_protette.gestore(
            _QuerySetPartecipazione
        )
