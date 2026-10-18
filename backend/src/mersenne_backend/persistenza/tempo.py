# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Stati temporali persistenti di una gara."""

import enum

import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.tempo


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


async def cronologia_dominio(
    gara_id: int,
) -> mersenne_backend.dominio.tempo.CronologiaGara:
    """Ricostruisce la cronologia temporale immutabile della gara."""
    stati = await StatoGara.filter(gara_id=gara_id).order_by("sequenza")
    inizio = None
    sospensioni: list[mersenne_backend.dominio.tempo.SospensioneGara] = []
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
    return mersenne_backend.dominio.tempo.CronologiaGara(
        inizio=inizio,
        sospensioni=tuple(sospensioni),
    )


async def attualmente_terminata(gara_id: int) -> bool:
    """Indica se nella cronologia è stata registrata la fine della gara."""
    return await StatoGara.filter(
        gara_id=gara_id,
        tipo=TipoStatoGara.TERMINE,
    ).exists()


async def attualmente_sospesa(gara_id: int) -> bool:
    """Indica se l'ultimo stato di sospensione non è ancora stato ripreso."""
    cronologia = await cronologia_dominio(gara_id)
    return (
        bool(cronologia.sospensioni) and cronologia.sospensioni[-1].fine is None
    )


async def attualmente_iniziata(gara_id: int) -> bool:
    """Indica se nella cronologia è stato registrato l'avvio della gara."""
    cronologia = await cronologia_dominio(gara_id)
    return cronologia.inizio is not None
