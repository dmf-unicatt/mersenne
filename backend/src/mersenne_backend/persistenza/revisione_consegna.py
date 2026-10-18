# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Eventi con cui gli inseritori revisionano una consegna."""

import datetime as dt
import typing

import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.problema
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.revisione_problema

TipoRevisioneConsegna = (
    mersenne_backend.persistenza.consegna.TipoRevisioneConsegna
)
RevisioneConsegna = mersenne_backend.persistenza.consegna.RevisioneConsegna


async def proietta_consegne_effettive_gara(
    gara_id: int,
    sequenza_massima: int | None = None,
) -> list[mersenne_backend.dominio.consegna.ConsegnaEvento]:
    """Carica le consegne attive dopo aver applicato le revisioni."""
    consegne = await mersenne_backend.persistenza.consegna.Consegna.filter(
        gara_id=gara_id
    ).prefetch_related("squadra")
    revisioni = await RevisioneConsegna.filter(gara_id=gara_id)
    if sequenza_massima is not None:
        consegne = [
            consegna
            for consegna in consegne
            if consegna.sequenza <= sequenza_massima
        ]
        revisioni = [
            revisione
            for revisione in revisioni
            if revisione.sequenza <= sequenza_massima
        ]
    consegne_effettive = [
        mersenne_backend.dominio.consegna.ConsegnaEvento(
            id=consegna.id,
            problema_id=typing.cast("int", consegna.__dict__["problema_id"]),
            risposta_consegnata=consegna.risposta_consegnata,
            corretta=consegna.corretta,
            sequenza=consegna.sequenza,
            tempo_gara=dt.timedelta(
                milliseconds=consegna.tempo_gara_millisecondi
            ),
            squadra_id=typing.cast("int", consegna.__dict__["squadra_id"]),
            ospite=consegna.squadra.ospite,
        )
        for consegna in consegne
    ]
    revisioni_consegne = [
        mersenne_backend.dominio.consegna.RevisioneConsegna(
            consegna_id=typing.cast("int", revisione.__dict__["consegna_id"]),
            tipo=mersenne_backend.dominio.consegna.TipoRevisioneConsegna(
                revisione.tipo.value
            ),
            risposta_consegnata=revisione.risposta_consegnata,
            corretta=revisione.corretta,
            sequenza=revisione.sequenza,
            tempo_gara=(
                None
                if revisione.tempo_gara_millisecondi is None
                else dt.timedelta(
                    milliseconds=revisione.tempo_gara_millisecondi
                )
            ),
        )
        for revisione in revisioni
    ]
    return mersenne_backend.dominio.consegna.proietta_consegne(
        consegne_effettive, revisioni_consegne
    )


async def proietta_consegne_con_esiti_effettivi_gara(
    gara_id: int,
    sequenza_massima: int | None = None,
) -> list[mersenne_backend.dominio.consegna.ConsegnaEvento]:
    """Ricalcola gli esiti dopo le revisioni dei problemi."""
    consegne = await proietta_consegne_effettive_gara(gara_id, sequenza_massima)
    problemi = await mersenne_backend.persistenza.problema.Problema.filter(
        gara_id=gara_id
    ).order_by("num")
    parametri_iniziali = {
        problema.id: mersenne_backend.dominio.problema.ParametriProblema(
            num=problema.num,
            nome=problema.nome,
            risposta_corretta=problema.risposta_corretta,
            valore_iniziale=problema.valore_iniziale,
        )
        for problema in problemi
    }
    revisioni = await mersenne_backend.persistenza.revisione_problema.RevisioneParametriProblema.filter(  # noqa: E501
        gara_id=gara_id
    ).order_by("sequenza")
    if sequenza_massima is not None:
        revisioni = [
            revisione
            for revisione in revisioni
            if revisione.sequenza <= sequenza_massima
        ]
    revisioni_dominio: dict[
        int, list[mersenne_backend.dominio.problema.RevisioneParametri]
    ] = {}
    for revisione in revisioni:
        await revisione.fetch_related("sostituisce")
        precedente = revisione.sostituisce
        revisione_dominio = (
            mersenne_backend.dominio.problema.RevisioneParametri(
                id=revisione.id,
                num=None,
                nome=revisione.nome,
                risposta_corretta=revisione.risposta_corretta,
                valore_iniziale=revisione.valore_iniziale,
                sequenza=revisione.sequenza,
                sostituisce_id=None if precedente is None else precedente.id,
            )
        )
        problema_id = typing.cast("int", revisione.__dict__["problema_id"])
        revisioni_dominio.setdefault(problema_id, []).append(revisione_dominio)
    return mersenne_backend.dominio.problema.ricalcola_esiti(
        consegne,
        parametri_iniziali,
        revisioni_dominio,
    )
