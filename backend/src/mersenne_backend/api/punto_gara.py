# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Contratti HTTP condivisi per i punti storici della gara."""

import datetime as dt
import typing

import pydantic


class PuntoGaraRichiesta(pydantic.BaseModel):
    """Punto di gara strutturato richiesto dall'API."""

    sequenza: int | None = None
    tempo: dt.timedelta | None = None

    model_config = pydantic.ConfigDict(extra="forbid")

    @pydantic.field_validator("tempo", mode="before")
    @classmethod
    def verifica_tempo(
        cls, valore: dt.timedelta | str | None
    ) -> dt.timedelta | None:
        """Converte il tempo JSON nel formato durata del dominio."""
        if valore is None or isinstance(valore, dt.timedelta):
            return valore
        try:
            ore, minuti, secondi = valore.split(":")
            return dt.timedelta(
                hours=int(ore), minutes=int(minuti), seconds=float(secondi)
            )
        except (TypeError, ValueError) as errore:
            raise ValueError(
                "Il tempo deve avere formato ora:minuti:secondi"
            ) from errore

    @pydantic.model_validator(mode="after")
    def verifica_punto(self) -> typing.Self:
        """Verifica il punto eventualmente parziale."""
        if self.sequenza is not None and self.sequenza < 0:
            raise ValueError(
                "La sequenza dell'aggiornamento non può essere negativa"
            )
        return self


class RichiestaProiezioneIncrementale(pydantic.BaseModel):
    """Punti iniziale e finale richiesti per una proiezione incrementale."""

    punto_iniziale: PuntoGaraRichiesta | None = None
    punto_finale: PuntoGaraRichiesta = pydantic.Field(
        default_factory=PuntoGaraRichiesta
    )

    model_config = pydantic.ConfigDict(extra="forbid")


class PuntoCorrenteRisposta(pydantic.BaseModel):
    """Punto autorevole a cui sono riferiti i dati restituiti."""

    sequenza: int | None
    tempo: dt.timedelta | None

    @pydantic.field_serializer("tempo")
    def serializza_tempo(self, valore: dt.timedelta | None) -> str | None:
        """Serializza il tempo di gara con precisione al millisecondo."""
        if valore is None:
            return None
        millisecondi = valore // dt.timedelta(milliseconds=1)
        ore, resto = divmod(millisecondi, 3_600_000)
        minuti, resto = divmod(resto, 60_000)
        secondi, millisecondi = divmod(resto, 1_000)
        return f"{ore:02d}:{minuti:02d}:{secondi:02d}.{millisecondi:03d}"


class ElementoModificatoRisposta(pydantic.BaseModel):
    """Elemento e valori cambiati rispetto al punto iniziale."""

    identificatore: dict[str, int]
    valori_precedenti: dict[str, object]


def costruisci_elementi_modificati(
    elementi: typing.Sequence[typing.Any],
    elementi_precedenti: typing.Sequence[typing.Any],
    identifica: typing.Callable[[typing.Any], dict[str, int]],
) -> list[ElementoModificatoRisposta]:
    """Confronta gli elementi ai due punti della proiezione."""
    elementi_per_identificatore = {
        tuple(identifica(elemento).items()): elemento.model_dump()
        for elemento in elementi
    }
    elementi_precedenti_per_identificatore = {
        tuple(identifica(elemento).items()): elemento.model_dump()
        for elemento in elementi_precedenti
    }
    risultato: list[ElementoModificatoRisposta] = []
    for identificatore in sorted(
        set(elementi_per_identificatore)
        | set(elementi_precedenti_per_identificatore)
    ):
        valori = elementi_per_identificatore.get(identificatore, {})
        valori_precedenti = elementi_precedenti_per_identificatore.get(
            identificatore, {}
        )
        if valori != valori_precedenti:
            risultato.append(
                ElementoModificatoRisposta(
                    identificatore=dict(identificatore),
                    valori_precedenti={
                        campo: valori_precedenti.get(campo)
                        for campo in set(valori) | set(valori_precedenti)
                        if valori_precedenti.get(campo) != valori.get(campo)
                    },
                )
            )
    return risultato
