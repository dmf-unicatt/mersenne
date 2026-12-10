# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Dati strutturali acquisiti una sola volta per una proiezione complessa."""

import dataclasses
import typing

if typing.TYPE_CHECKING:
    import tortoise.backends.base.client

import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo


@dataclasses.dataclass(frozen=True)
class ContestoDatiStrutturali:
    """Sorgenti strutturali in sola lettura per una singola operazione.

    ``frozen`` impedisce la riassegnazione dei campi del contesto, ma non rende
    immutabili in profondità i record ORM contenuti nelle tuple. I consumatori
    devono quindi trattare i record come sorgenti in sola lettura.
    """

    gara: mersenne_backend.persistenza.gara.Gara
    revisioni_gara: tuple[mersenne_backend.persistenza.gara.RevisioneGara, ...]
    squadre: tuple[mersenne_backend.persistenza.squadra.Squadra, ...]
    revisioni_unarie_squadre: tuple[
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra, ...
    ]
    revisioni_multiarie_squadre: tuple[
        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra, ...
    ]
    problemi: tuple[mersenne_backend.persistenza.problema.Problema, ...]
    revisioni_unarie_problemi: tuple[
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema, ...
    ]
    revisioni_multiarie_problemi: tuple[
        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema, ...
    ]
    chiavi_sorteggio_squadre: tuple[tuple[int, int], ...]
    limite_sequenza: int | None

    def verifica_punto(
        self,
        gara_id: int,
        punto: mersenne_backend.persistenza.punto_gara.PuntoGara,
    ) -> None:
        """Rifiuta l'uso del contesto su una gara o un punto incompatibile."""
        if self.gara.id != gara_id:
            raise ValueError(
                "Il contesto strutturale appartiene a un'altra gara"
            )
        if self.limite_sequenza is not None and (
            punto.sequenza is None or punto.sequenza > self.limite_sequenza
        ):
            raise ValueError(
                "Il punto supera il limite del contesto strutturale"
            )


@dataclasses.dataclass(frozen=True)
class ContestoDatiOperativi:
    """Sorgenti operative in sola lettura per una singola operazione."""

    strutturale: ContestoDatiStrutturali
    consegne: tuple[mersenne_backend.persistenza.consegna.Consegna, ...]
    revisioni_consegne: tuple[
        mersenne_backend.persistenza.consegna.RevisioneConsegna, ...
    ]
    jolly: tuple[mersenne_backend.persistenza.jolly.Jolly, ...]
    revisioni_jolly: tuple[
        mersenne_backend.persistenza.jolly.RevisioneJolly, ...
    ]
    bonus_manuali: tuple[
        mersenne_backend.persistenza.bonus_manuale.BonusManuale, ...
    ]
    revisioni_bonus_manuali: tuple[
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale, ...
    ]
    stati: tuple[mersenne_backend.persistenza.tempo.StatoGara, ...]
    limite_sequenza: int | None

    def verifica_punto(
        self,
        gara_id: int,
        punto: mersenne_backend.persistenza.punto_gara.PuntoGara,
    ) -> None:
        """Verifica gara e limite prima di usare le sorgenti operative."""
        if self.strutturale.gara.id != gara_id:
            self.strutturale.verifica_punto(gara_id, punto)
        if self.limite_sequenza is not None and (
            punto.sequenza is None or punto.sequenza > self.limite_sequenza
        ):
            raise ValueError("Il punto supera il limite del contesto operativo")
        self.strutturale.verifica_punto(gara_id, punto)


async def acquisisci_contesto_dati_strutturali(
    gara_id: int,
    punto_massimo: mersenne_backend.persistenza.punto_gara.PuntoGara,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
) -> ContestoDatiStrutturali:
    """Acquisisce le sorgenti strutturali di una singola operazione."""
    query_gara = mersenne_backend.persistenza.gara.Gara.filter(id=gara_id)
    query_squadre = mersenne_backend.persistenza.squadra.Squadra.filter(
        gara_id=gara_id
    ).order_by("num", "id")
    query_problemi = mersenne_backend.persistenza.problema.Problema.filter(
        gara_id=gara_id
    ).order_by("num", "id")
    if connessione is not None:
        query_gara = query_gara.using_db(connessione)
        query_squadre = query_squadre.using_db(connessione)
        query_problemi = query_problemi.using_db(connessione)
    gara = await query_gara.get_or_none()
    if gara is None:
        raise ValueError("Gara non trovata")
    squadre = await query_squadre
    problemi = await query_problemi
    limite = punto_massimo.sequenza

    query_revisioni_gara = (
        mersenne_backend.persistenza.gara.RevisioneGara.filter(gara_id=gara_id)
    )

    query_revisioni_unarie_squadre = (
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.filter(
            gara_id=gara_id
        )
    )

    query_revisioni_multiarie_squadre = (
        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra.filter(
            gara_id=gara_id
        )
    )
    query_revisioni_unarie_problemi = (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema.filter(
            gara_id=gara_id
        )
    )
    query_revisioni_multiarie_problemi = (
        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema.filter(
            gara_id=gara_id
        )
    )
    if limite is not None:
        query_revisioni_gara = query_revisioni_gara.filter(sequenza__lte=limite)
        query_revisioni_unarie_squadre = query_revisioni_unarie_squadre.filter(
            sequenza__lte=limite
        )
        query_revisioni_multiarie_squadre = (
            query_revisioni_multiarie_squadre.filter(sequenza__lte=limite)
        )
        query_revisioni_unarie_problemi = (
            query_revisioni_unarie_problemi.filter(sequenza__lte=limite)
        )
        query_revisioni_multiarie_problemi = (
            query_revisioni_multiarie_problemi.filter(sequenza__lte=limite)
        )
    if connessione is not None:
        query_revisioni_gara = query_revisioni_gara.using_db(connessione)
        query_revisioni_unarie_squadre = (
            query_revisioni_unarie_squadre.using_db(connessione)
        )
        query_revisioni_multiarie_squadre = (
            query_revisioni_multiarie_squadre.using_db(connessione)
        )
        query_revisioni_unarie_problemi = (
            query_revisioni_unarie_problemi.using_db(connessione)
        )
        query_revisioni_multiarie_problemi = (
            query_revisioni_multiarie_problemi.using_db(connessione)
        )
    revisioni_gara = [
        elemento async for elemento in query_revisioni_gara.order_by("sequenza")
    ]
    revisioni_unarie_squadre = [
        elemento
        async for elemento in query_revisioni_unarie_squadre.order_by(
            "sequenza"
        )
    ]
    revisioni_multiarie_squadre = [
        elemento
        async for elemento in query_revisioni_multiarie_squadre.order_by(
            "sequenza"
        )
    ]
    revisioni_unarie_problemi = [
        elemento
        async for elemento in query_revisioni_unarie_problemi.order_by(
            "sequenza"
        )
    ]
    revisioni_multiarie_problemi = [
        elemento
        async for elemento in query_revisioni_multiarie_problemi.order_by(
            "sequenza"
        )
    ]
    return ContestoDatiStrutturali(
        gara=gara,
        revisioni_gara=tuple(revisioni_gara),
        squadre=tuple(squadre),
        revisioni_unarie_squadre=tuple(revisioni_unarie_squadre),
        revisioni_multiarie_squadre=tuple(revisioni_multiarie_squadre),
        problemi=tuple(problemi),
        revisioni_unarie_problemi=tuple(revisioni_unarie_problemi),
        revisioni_multiarie_problemi=tuple(revisioni_multiarie_problemi),
        chiavi_sorteggio_squadre=tuple(
            (squadra.id, squadra.chiave_sorteggio) for squadra in squadre
        ),
        limite_sequenza=limite,
    )


async def acquisisci_contesto_dati_operativi(
    contesto_strutturale: ContestoDatiStrutturali,
    punto_massimo: mersenne_backend.persistenza.punto_gara.PuntoGara,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
) -> ContestoDatiOperativi:
    """Acquisisce una volta le sorgenti operative della singola operazione.

    Le proiezioni successive filtrano queste sorgenti per sequenza. Il
    contesto non contiene risultati proiettati e non viene aggiornato dopo la
    sua acquisizione.
    """
    contesto_strutturale.verifica_punto(
        contesto_strutturale.gara.id, punto_massimo
    )
    query_consegne = mersenne_backend.persistenza.consegna.Consegna.filter(
        gara_id=contesto_strutturale.gara.id
    )
    query_revisioni_consegne = (
        mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
            gara_id=contesto_strutturale.gara.id
        )
    )
    query_jolly = mersenne_backend.persistenza.jolly.Jolly.filter(
        gara_id=contesto_strutturale.gara.id
    )
    query_revisioni_jolly = (
        mersenne_backend.persistenza.jolly.RevisioneJolly.filter(
            gara_id=contesto_strutturale.gara.id
        )
    )
    query_bonus = (
        mersenne_backend.persistenza.bonus_manuale.BonusManuale.filter(
            gara_id=contesto_strutturale.gara.id
        )
    )
    query_revisioni_bonus = (
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.filter(
            gara_id=contesto_strutturale.gara.id
        )
    )
    query_stati = mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=contesto_strutturale.gara.id
    )
    limite = punto_massimo.sequenza
    if limite is not None:
        query_consegne = query_consegne.filter(sequenza__lte=limite)
        query_revisioni_consegne = query_revisioni_consegne.filter(
            sequenza__lte=limite
        )
        query_jolly = query_jolly.filter(sequenza__lte=limite)
        query_revisioni_jolly = query_revisioni_jolly.filter(
            sequenza__lte=limite
        )
        query_bonus = query_bonus.filter(sequenza__lte=limite)
        query_revisioni_bonus = query_revisioni_bonus.filter(
            sequenza__lte=limite
        )
    if connessione is not None:
        query_consegne = query_consegne.using_db(connessione)
        query_revisioni_consegne = query_revisioni_consegne.using_db(
            connessione
        )
        query_jolly = query_jolly.using_db(connessione)
        query_revisioni_jolly = query_revisioni_jolly.using_db(connessione)
        query_bonus = query_bonus.using_db(connessione)
        query_revisioni_bonus = query_revisioni_bonus.using_db(connessione)
        query_stati = query_stati.using_db(connessione)
    consegne = [
        elemento async for elemento in query_consegne.order_by("sequenza")
    ]
    revisioni_consegne = [
        elemento
        async for elemento in query_revisioni_consegne.order_by("sequenza")
    ]
    jolly = [elemento async for elemento in query_jolly.order_by("sequenza")]
    revisioni_jolly = [
        elemento
        async for elemento in query_revisioni_jolly.order_by("sequenza")
    ]
    bonus_manuali = [
        elemento async for elemento in query_bonus.order_by("sequenza")
    ]
    revisioni_bonus_manuali = [
        elemento
        async for elemento in query_revisioni_bonus.order_by("sequenza")
    ]
    stati = [elemento async for elemento in query_stati.order_by("sequenza")]
    return ContestoDatiOperativi(
        strutturale=contesto_strutturale,
        consegne=tuple(consegne),
        revisioni_consegne=tuple(revisioni_consegne),
        jolly=tuple(jolly),
        revisioni_jolly=tuple(revisioni_jolly),
        bonus_manuali=tuple(bonus_manuali),
        revisioni_bonus_manuali=tuple(revisioni_bonus_manuali),
        stati=tuple(stati),
        limite_sequenza=limite,
    )
