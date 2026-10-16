# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Calcolo persistente dei contributi di un problema."""

import mersenne_backend.dominio.punteggio
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.revisione_gara
import mersenne_backend.persistenza.revisione_problema


async def contributi_squadre_problema(
    gara_id: int,
    problema_id: int,
) -> dict[int, mersenne_backend.dominio.punteggio.ContributiSquadraProblema]:
    """Calcola i contributi correnti delle squadre per un problema."""
    gara = await mersenne_backend.persistenza.gara.Gara.get(id=gara_id)
    configurazione = (
        await mersenne_backend.persistenza.revisione_gara.parametri_effettivi(
            gara
        )
    )
    problema = await mersenne_backend.persistenza.problema.Problema.get(
        id=problema_id,
        gara_id=gara_id,
    )
    parametri = await mersenne_backend.persistenza.revisione_problema.parametri_effettivi(  # noqa: E501
        problema
    )
    consegne = await mersenne_backend.persistenza.consegna.eventi_con_esiti_effettivi_gara(  # noqa: E501
        gara_id
    )
    eventi = [
        mersenne_backend.dominio.punteggio.EventoRispostaProblema(
            squadra_id=consegna.squadra_id,
            corretta=consegna.corretta,
            ospite=consegna.ospite,
            tempo_gara=consegna.tempo_gara,
            sequenza=consegna.sequenza,
        )
        for consegna in consegne
        if consegna.problema_id == problema_id
    ]
    return mersenne_backend.dominio.punteggio.calcola_contributi_squadre(
        configurazione,
        eventi,
        parametri.valore_iniziale,
    )
