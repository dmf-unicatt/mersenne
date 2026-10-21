# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Stati temporali persistenti di una gara."""

import dataclasses
import datetime as dt
import enum
import typing

import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.tempo
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.squadra


class TipoStatoGara(enum.StrEnum):
    """Transizione temporale registrata per una gara."""

    AVVIO = "avvio"
    SOSPENSIONE = "sospensione"
    RIPRESA = "ripresa"
    TERMINE = "termine"
    FINE_INSERIMENTO_JOLLY = "fine_inserimento_jolly"


class StatoGara(tortoise.models.Model):
    """Stato immutabile nella cronologia temporale della gara."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="stati",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    amministratore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="stati_gara_amministrati",
        null=True,
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    tipo = tortoise.fields.CharEnumField(TipoStatoGara, max_length=32)
    avvenuto_il = tortoise.fields.DatetimeField()
    sequenza = tortoise.fields.IntField()
    creato_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta:
        """Vincoli della cronologia degli stati della gara."""

        unique_together = (("gara", "sequenza"),)


@dataclasses.dataclass(frozen=True)
class ContestoReplay:
    """Limite storico e istante autorevole di un replay coerente."""

    limite_sequenza: int | None
    istante: dt.datetime


async def cronologia_dominio(
    gara_id: int,
    sequenza_massima: int | None = None,
) -> mersenne_backend.dominio.tempo.CronologiaGara:
    """Ricostruisce la cronologia temporale immutabile della gara."""
    stati = await StatoGara.filter(gara_id=gara_id).order_by("sequenza")
    if sequenza_massima is not None:
        stati = [stato for stato in stati if stato.sequenza <= sequenza_massima]
    inizio = None
    sospensioni: list[mersenne_backend.dominio.tempo.SospensioneGara] = []
    terminata = False
    for stato in stati:
        if stato.tipo is TipoStatoGara.AVVIO:
            inizio = stato.avvenuto_il
        elif stato.tipo is TipoStatoGara.SOSPENSIONE:
            sospensioni.append(
                mersenne_backend.dominio.tempo.SospensioneGara(
                    inizio=stato.avvenuto_il,
                    fine=None,
                )
            )
        elif stato.tipo is TipoStatoGara.RIPRESA:
            if not sospensioni or sospensioni[-1].fine is not None:
                raise ValueError("La ripresa non corrisponde a una sospensione")
            sospensione = sospensioni[-1]
            sospensioni[-1] = mersenne_backend.dominio.tempo.SospensioneGara(
                inizio=sospensione.inizio,
                fine=stato.avvenuto_il,
            )
        elif stato.tipo is TipoStatoGara.TERMINE:
            terminata = True
    return mersenne_backend.dominio.tempo.CronologiaGara(
        inizio=inizio,
        sospensioni=tuple(sospensioni),
        terminata=terminata,
    )


async def istante_a_sequenza(
    gara_id: int,
    sequenza_massima: int,
) -> dt.datetime | None:
    """Restituisce l'istante dell'ultimo evento entro una sequenza."""
    record_timestamp: list[dt.datetime] = []
    modelli_timestamp = (
        (mersenne_backend.persistenza.bonus_manuale.BonusManuale, "creato_il"),
        (
            mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale,
            "creata_il",
        ),
        (mersenne_backend.persistenza.consegna.Consegna, "consegnata_il"),
        (
            mersenne_backend.persistenza.consegna.RevisioneConsegna,
            "creata_il",
        ),
        (mersenne_backend.persistenza.gara.RevisioneGara, "creata_il"),
        (mersenne_backend.persistenza.jolly.Jolly, "creato_il"),
        (mersenne_backend.persistenza.jolly.RevisioneJolly, "creata_il"),
        (mersenne_backend.persistenza.problema.RevisioneProblema, "creata_il"),
        (mersenne_backend.persistenza.squadra.RevisioneSquadra, "creata_il"),
    )
    for modello, campo_timestamp in modelli_timestamp:
        record = await (
            modello.filter(
                gara_id=gara_id,
                sequenza__lte=sequenza_massima,
            )
            .order_by(f"-{campo_timestamp}")
            .first()
        )
        if record is not None:
            record_timestamp.append(record.__dict__[campo_timestamp])
    stato = await (
        StatoGara.filter(
            gara_id=gara_id,
            sequenza__lte=sequenza_massima,
        )
        .order_by("-avvenuto_il")
        .first()
    )
    if stato is not None:
        record_timestamp.append(stato.avvenuto_il)
    return max(record_timestamp) if record_timestamp else None


async def risolvi_contesto_replay(
    gara_id: int,
    punto_replay: mersenne_backend.dominio.tempo.PuntoReplay,
) -> ContestoReplay:
    """Risolve un punto di replay senza accettare limiti indipendenti."""
    if isinstance(punto_replay, mersenne_backend.dominio.tempo.ReplayCorrente):
        return ContestoReplay(
            limite_sequenza=None,
            istante=dt.datetime.now(dt.UTC),
        )
    if isinstance(punto_replay, mersenne_backend.dominio.tempo.ReplayASequenza):
        istante = await istante_a_sequenza(
            gara_id,
            punto_replay.sequenza_massima,
        )
        return ContestoReplay(
            limite_sequenza=punto_replay.sequenza_massima,
            istante=dt.datetime.now(dt.UTC) if istante is None else istante,
        )
    sequenze: list[int] = []
    modelli_timestamp = (
        (mersenne_backend.persistenza.bonus_manuale.BonusManuale, "creato_il"),
        (
            mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale,
            "creata_il",
        ),
        (mersenne_backend.persistenza.consegna.Consegna, "consegnata_il"),
        (
            mersenne_backend.persistenza.consegna.RevisioneConsegna,
            "creata_il",
        ),
        (mersenne_backend.persistenza.gara.RevisioneGara, "creata_il"),
        (mersenne_backend.persistenza.jolly.Jolly, "creato_il"),
        (mersenne_backend.persistenza.jolly.RevisioneJolly, "creata_il"),
        (mersenne_backend.persistenza.problema.RevisioneProblema, "creata_il"),
        (mersenne_backend.persistenza.squadra.RevisioneSquadra, "creata_il"),
        (StatoGara, "avvenuto_il"),
    )
    for modello, campo_timestamp in modelli_timestamp:
        sequenze_modello = await (
            modello.filter(
                gara_id=gara_id,
                **{f"{campo_timestamp}__lte": punto_replay.istante},
            )
            .order_by("-sequenza")
            .values_list("sequenza", flat=True)
        )
        sequenza = (
            typing.cast("int", sequenze_modello[0])
            if sequenze_modello
            else None
        )
        if sequenza is not None:
            sequenze.append(sequenza)
    return ContestoReplay(
        limite_sequenza=max(sequenze) if sequenze else 0,
        istante=punto_replay.istante,
    )


async def gara_iniziata(
    gara_id: int,
    sequenza_massima: int | None = None,
) -> bool:
    """Indica se la gara è iniziata nella cronologia considerata."""
    cronologia = await cronologia_dominio(gara_id, sequenza_massima)
    return cronologia.inizio is not None


async def gara_sospesa(
    gara_id: int,
    sequenza_massima: int | None = None,
) -> bool:
    """Indica se la gara è sospesa nella cronologia considerata."""
    cronologia = await cronologia_dominio(gara_id, sequenza_massima)
    return (
        bool(cronologia.sospensioni) and cronologia.sospensioni[-1].fine is None
    )


async def gara_terminata(
    gara_id: int,
    sequenza_massima: int | None = None,
) -> bool:
    """Indica se la gara è terminata nella cronologia considerata."""
    cronologia = await cronologia_dominio(gara_id, sequenza_massima)
    return cronologia.terminata
