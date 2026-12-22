# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Contatore tecnico della cronologia di una gara."""

import contextvars
import typing

import tortoise.backends.base.client
import tortoise.fields
import tortoise.manager
import tortoise.models
import tortoise.queryset

_scrittura_contatore_autorizzata: contextvars.ContextVar[str | None] = (
    contextvars.ContextVar("scrittura_contatore_autorizzata", default=None)
)


class _QuerySetSequenza(tortoise.queryset.QuerySet):
    """Blocca scritture collettive del contatore fuori dai percorsi interni."""

    def update(self, **kwargs: typing.Any) -> typing.NoReturn:  # noqa: ANN401
        """Il contatore non si aggiorna attraverso QuerySet."""
        del kwargs
        raise RuntimeError(
            "Il contatore è gestito esclusivamente dai percorsi interni"
        )

    def delete(self) -> tortoise.queryset.DeleteQuery:
        """Il contatore non si elimina direttamente."""
        raise RuntimeError("Il contatore non si elimina direttamente")

    def bulk_create(self, *args: object, **kwargs: object) -> typing.NoReturn:
        """La creazione collettiva non può inizializzare contatori."""
        del args, kwargs
        raise RuntimeError("Il contatore si inizializza insieme alla gara")

    def bulk_update(self, *args: object, **kwargs: object) -> typing.NoReturn:
        """L'aggiornamento collettivo non può alterare i contatori."""
        del args, kwargs
        raise RuntimeError(
            "Il contatore è gestito esclusivamente dai percorsi interni"
        )


class _GestoreSequenza(tortoise.manager.Manager):
    """Fornisce un QuerySet che rifiuta modifiche collettive."""

    def get_queryset(self) -> _QuerySetSequenza:
        return _QuerySetSequenza(
            typing.cast("type[tortoise.models.Model]", self._model)
        )


class SequenzaGara(tortoise.models.Model):
    """Ultima sequenza assegnata agli eventi di una gara."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.OneToOneField(
        "modelli.Gara",
        related_name="sequenza_cronologia",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    ultima = tortoise.fields.IntField(default=0)

    class Meta(tortoise.models.Model.Meta):
        """Registra il gestore che protegge le scritture collettive."""

        manager = _GestoreSequenza()

    @classmethod
    async def create(
        cls: type[typing.Self],
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        **campi: typing.Any,  # noqa: ANN401 - campi ORM dinamici
    ) -> typing.Self:
        """Consente la creazione soltanto durante l'inizializzazione gara."""
        if _scrittura_contatore_autorizzata.get() != "inizializzazione":
            raise RuntimeError("Il contatore si inizializza insieme alla gara")
        return await super().create(using_db=using_db, **campi)

    @classmethod
    async def get_or_create(
        cls: type[typing.Self],
        defaults: dict[str, object] | None = None,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        **campi: typing.Any,  # noqa: ANN401 - campi ORM dinamici
    ) -> typing.NoReturn:
        """Rifiuta la creazione o l'aggiornamento impliciti del contatore."""
        del cls, defaults, using_db, campi
        raise RuntimeError("Il contatore si inizializza insieme alla gara")

    @classmethod
    async def update_or_create(
        cls: type[typing.Self],
        defaults: dict[str, object] | None = None,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        **campi: typing.Any,  # noqa: ANN401 - campi ORM dinamici
    ) -> typing.NoReturn:
        """Rifiuta le modifiche implicite del contatore."""
        del cls, defaults, using_db, campi
        raise RuntimeError(
            "Il contatore è gestito esclusivamente dai percorsi interni"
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
        """Rifiuta la creazione collettiva di contatori."""
        del (
            cls,
            objects,
            batch_size,
            ignore_conflicts,
            update_fields,
            on_conflict,
            using_db,
        )
        raise RuntimeError("Il contatore si inizializza insieme alla gara")

    @classmethod
    def bulk_update(
        cls: type[typing.Self],
        objects: typing.Iterable[typing.Self],
        fields: typing.Iterable[str],
        batch_size: int | None = None,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
    ) -> typing.NoReturn:
        """Rifiuta l'aggiornamento collettivo dei contatori."""
        del cls, objects, fields, batch_size, using_db
        raise RuntimeError(
            "Il contatore è gestito esclusivamente dai percorsi interni"
        )

    async def delete(
        self,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
    ) -> None:
        """Rifiuta l'eliminazione diretta del contatore."""
        del self, using_db
        raise RuntimeError("Il contatore non si elimina direttamente")

    async def save(
        self,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
        update_fields: typing.Iterable[str] | None = None,
        force_create: bool = False,
        force_update: bool = False,
    ) -> None:
        """Consente le modifiche al contatore solo ai percorsi interni."""
        if _scrittura_contatore_autorizzata.get() is None:
            raise RuntimeError(
                "Il contatore è gestito esclusivamente dai percorsi interni"
            )
        await super().save(
            using_db=using_db,
            update_fields=update_fields,
            force_create=force_create,
            force_update=force_update,
        )


async def _assegna_prossima(
    gara_id: int, connessione: tortoise.backends.base.client.BaseDBAsyncClient
) -> int:
    """Assegna la prossima sequenza tecnica nella transazione corrente."""
    sequenza = await (
        SequenzaGara.select_for_update()
        .using_db(connessione)
        .get_or_none(gara_id=gara_id)
    )
    if sequenza is None:
        raise RuntimeError("Il contatore della sequenza della gara è assente")
    sequenza.ultima += 1
    token = _scrittura_contatore_autorizzata.set("allocazione")
    try:
        await sequenza.save(using_db=connessione, update_fields=["ultima"])
    finally:
        _scrittura_contatore_autorizzata.reset(token)
    return sequenza.ultima


async def _azzera_per_reset(
    gara_id: int, connessione: tortoise.backends.base.client.BaseDBAsyncClient
) -> None:
    """Azzera il contatore nel percorso transazionale del reset."""
    sequenza = await (
        SequenzaGara.select_for_update()
        .using_db(connessione)
        .get_or_none(gara_id=gara_id)
    )
    if sequenza is None:
        raise RuntimeError("Il contatore della sequenza della gara è assente")
    sequenza.ultima = 0
    token = _scrittura_contatore_autorizzata.set("reset")
    try:
        await sequenza.save(using_db=connessione, update_fields=["ultima"])
    finally:
        _scrittura_contatore_autorizzata.reset(token)
