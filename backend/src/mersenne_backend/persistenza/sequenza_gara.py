# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Contatore tecnico della cronologia di una gara."""

import tortoise.backends.base.client
import tortoise.fields
import tortoise.models


class SequenzaGara(tortoise.models.Model):
    """Ultima sequenza assegnata agli eventi di una gara."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.OneToOneField(
        "modelli.Gara",
        related_name="sequenza_cronologia",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    ultima = tortoise.fields.IntField(default=0)


async def assegna_prossima(
    gara_id: int,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient,
) -> int:
    """Assegna la prossima sequenza tecnica nella transazione corrente."""
    sequenza = await (
        SequenzaGara.select_for_update()
        .using_db(connessione)
        .get_or_none(gara_id=gara_id)
    )
    if sequenza is None:
        sequenza = await SequenzaGara.create(
            using_db=connessione,
            gara_id=gara_id,
        )
    sequenza.ultima += 1
    await sequenza.save(using_db=connessione, update_fields=["ultima"])
    return sequenza.ultima
