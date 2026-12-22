# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Componenti ORM comuni per le scritture persistenti protette."""

import typing

import tortoise.backends.base.client
import tortoise.manager
import tortoise.models
import tortoise.queryset

if typing.TYPE_CHECKING:
    import uuid


class QuerySetScrittureProtette(tortoise.queryset.QuerySet):
    """Rifiuta le mutazioni collettive non mediate dal modello."""

    errore_aggiornamento: typing.ClassVar[str] = (
        "Questo modello non si aggiorna via QuerySet"
    )
    errore_creazione_collettiva: typing.ClassVar[str] = (
        "Questo modello non consente la creazione collettiva"
    )
    errore_aggiornamento_collettivo: typing.ClassVar[str] = (
        "Questo modello non consente l'aggiornamento collettivo"
    )
    errore_eliminazione: typing.ClassVar[str] = (
        "Questo modello non si elimina via QuerySet"
    )

    def update(self, **kwargs: typing.Any) -> typing.NoReturn:  # noqa: ANN401
        """Rifiuta gli aggiornamenti collettivi."""
        del kwargs
        raise RuntimeError(self.errore_aggiornamento)

    def bulk_create(self, *args: object, **kwargs: object) -> typing.NoReturn:
        """Rifiuta le creazioni collettive."""
        del args, kwargs
        raise RuntimeError(self.errore_creazione_collettiva)

    def bulk_update(self, *args: object, **kwargs: object) -> typing.NoReturn:
        """Rifiuta gli aggiornamenti collettivi."""
        del args, kwargs
        raise RuntimeError(self.errore_aggiornamento_collettivo)

    def delete(self) -> tortoise.queryset.DeleteQuery:
        """Rifiuta le eliminazioni collettive non esplicitamente autorizzate."""
        raise RuntimeError(self.errore_eliminazione)


class GestoreScrittureProtette(tortoise.manager.Manager):
    """Crea il QuerySet protetto scelto dal modello persistente."""

    def __init__(
        self, classe_queryset: type[QuerySetScrittureProtette]
    ) -> None:
        """Registra il QuerySet usato dal gestore."""
        super().__init__()
        self.classe_queryset = classe_queryset

    def get_queryset(self) -> QuerySetScrittureProtette:
        """Restituisce il QuerySet protetto associato al modello."""
        return self.classe_queryset(
            typing.cast("type[tortoise.models.Model]", self._model)
        )


def gestore(
    classe_queryset: type[QuerySetScrittureProtette],
) -> GestoreScrittureProtette:
    """Crea il gestore ORM per il QuerySet protetto indicato."""
    return GestoreScrittureProtette(classe_queryset)


async def verifica_riferimenti_risorsa_immutabili(
    risorsa: tortoise.models.Model,
    gara_id: int,
    identita: uuid.UUID,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient,
) -> None:
    """Impedisce di spostare o sostituire una risorsa già persistita."""
    esistente = await (
        type(risorsa)
        .select_for_update()
        .using_db(connessione)
        .get_or_none(pk=risorsa.pk)
    )
    if esistente is None:
        raise ValueError("La risorsa da modificare non esiste più")
    gara_persistita_id = typing.cast(
        "int", object.__getattribute__(esistente, "gara_id")
    )
    identita_persistita = typing.cast(
        "uuid.UUID", object.__getattribute__(esistente, "identita")
    )
    if gara_persistita_id != gara_id or identita_persistita != identita:
        raise ValueError(
            "L'identità e la gara di appartenenza della risorsa sono immutabili"
        )
