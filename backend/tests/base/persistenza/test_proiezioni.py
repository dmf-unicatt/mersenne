# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica le proiezioni persistenti con un limite storico."""

import dataclasses
import datetime as dt
import typing

import pytest
import tortoise.transactions

import mersenne_backend.dominio.gara
import mersenne_backend.dominio.problema
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.squadra
import mersenne_backend.dominio.tempo
import mersenne_backend.io.esportazione_json
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.contesto_proiezione
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punteggio
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente


@pytest.mark.anyio
async def test_proiezione_problema_esclusione_storica_e_numero_congelato(
    database: None,
) -> None:
    """Distingue il punto prima e dopo l'eliminazione."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-eliminazione-problema", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    problema_a = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=5, nome="A", risposta_corretta=1
    )
    problema_b = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=6, nome="B", risposta_corretta=2
    )
    scambio = await (
        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        inseritore=utente,
        problemi_id=[problema_a.id, problema_b.id],
        num=[6, 5],
        nomi=[None, None],
        risposte_corrette=[None, None],
        valori_iniziali=[None, None],
        sequenza=1,
        revisioni_precedenti_tipo=[None, None],
        revisioni_precedenti_id=[None, None],
    )
    await (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        problema=problema_a,
        inseritore=utente,
        tipo=(
            mersenne_backend.dominio.problema.TipoOperazioneRevisioneProblema.ELIMINAZIONE
        ),
        sequenza=2,
        revisione_precedente_tipo="multiaria",
        revisione_precedente_id=scambio.id,
    )
    prima = await mersenne_backend.persistenza.problema.proietta_problemi(
        gara.id, mersenne_backend.persistenza.punto_gara.PuntoGara(1, None)
    )
    dopo = await mersenne_backend.persistenza.problema.proietta_problemi(
        gara.id, mersenne_backend.persistenza.punto_gara.PuntoGara(2, None)
    )
    assert [(problema.id, problema.num) for problema in prima] == [
        (problema_b.id, 5),
        (problema_a.id, 6),
    ]
    assert [(problema.id, problema.num) for problema in dopo] == [
        (problema_b.id, 5)
    ]


@pytest.mark.anyio
async def test_proiezione_squadra_esclusione_storica_e_numero_congelato(
    database: None,
) -> None:
    """La proiezione persistente esclude la squadra eliminata."""
    del database
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-eliminazione-squadra",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra_a = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=5, nome="A"
    )
    squadra_b = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=6, nome="B"
    )
    scambio = await (
        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        amministratore=amministratore,
        squadre_id=[squadra_a.id, squadra_b.id],
        num=[6, 5],
        nomi=[None, None],
        ospiti=[None, None],
        sequenza=1,
        revisioni_precedenti_tipo=[None, None],
        revisioni_precedenti_id=[None, None],
    )
    await (
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        squadra=squadra_a,
        amministratore=amministratore,
        tipo=(
            mersenne_backend.dominio.squadra.TipoOperazioneRevisioneSquadra.ELIMINAZIONE
        ),
        sequenza=2,
        revisione_precedente_tipo="multiaria",
        revisione_precedente_id=scambio.id,
    )
    prima = await mersenne_backend.persistenza.squadra.proietta_squadre(
        gara.id, mersenne_backend.persistenza.punto_gara.PuntoGara(1, None)
    )
    dopo = await mersenne_backend.persistenza.squadra.proietta_squadre(
        gara.id, mersenne_backend.persistenza.punto_gara.PuntoGara(2, None)
    )
    assert [(squadra.id, squadra.num) for squadra in prima] == [
        (squadra_b.id, 5),
        (squadra_a.id, 6),
    ]
    assert [(squadra.id, squadra.num) for squadra in dopo] == [
        (squadra_b.id, 5)
    ]


@pytest.mark.anyio
async def test_proiezione_problemi_rispetta_il_limite_di_sequenza(
    database: None,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
) -> None:
    """La proiezione multipla dei problemi rispetta il limite storico."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-problemi", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC),
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=42
    )
    await (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        problema=problema,
        inseritore=utente,
        risposta_corretta=43,
        sequenza=2,
        revisione_precedente_tipo=None,
        revisione_precedente_id=None,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=1)
        )
    )

    problemi_storici = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara.id, punto_proiezione=punto_proiezione
        )
    )

    assert problemi_storici[0].risposta_corretta == 42


@pytest.mark.anyio
async def test_proiezione_squadre_rispetta_il_limite_di_sequenza(
    database: None,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
) -> None:
    """La proiezione multipla delle squadre rispetta il limite storico."""
    del database
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-squadre",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC),
    )
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Nome originario"
    )
    await (
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        squadra=squadra,
        amministratore=amministratore,
        nome="Nome revisionato",
        sequenza=2,
        revisione_precedente_tipo=None,
        revisione_precedente_id=None,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=1)
        )
    )

    squadre_storiche = (
        await mersenne_backend.persistenza.squadra.proietta_squadre(
            gara.id, punto_proiezione=punto_proiezione
        )
    )

    assert squadre_storiche[0].nome == "Nome originario"


@pytest.mark.anyio
async def test_proiezione_jolly_rispetta_il_limite_di_sequenza(
    database: None,
) -> None:
    """La proiezione storica del jolly rispetta il limite."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-jolly", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    jolly = await mersenne_backend.persistenza.jolly.Jolly.crea_importato(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        squadra=squadra,
        problema_id=1,
        inseritore=utente,
        tempo_gara_millisecondi=1_000,
        sequenza=1,
    )
    await mersenne_backend.persistenza.jolly.RevisioneJolly.crea_importato(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        jolly=jolly,
        inseritore=utente,
        tipo=mersenne_backend.persistenza.jolly.TipoRevisioneJolly.MODIFICA,
        problema_id=2,
        tempo_gara_millisecondi=2_000,
        sequenza=2,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=1)
        )
    )
    risultato = await mersenne_backend.persistenza.jolly.proietta_jolly(
        gara.id, punto_proiezione=punto_proiezione
    )

    assert risultato[0].problema_id == 1
    assert risultato[0].tempo_gara == dt.timedelta(seconds=1)


@pytest.mark.anyio
async def test_proiezione_bonus_manuali_rispetta_il_limite_di_sequenza(
    database: None,
) -> None:
    """La proiezione storica dei bonus manuali rispetta il limite."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-bonus", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    bonus = await (
        mersenne_backend.persistenza.bonus_manuale.BonusManuale.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        squadra=squadra,
        inseritore=utente,
        punti=10,
        tempo_gara_millisecondi=1_000,
        sequenza=1,
    )
    await (
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        bonus=bonus,
        inseritore=utente,
        tipo=(
            mersenne_backend.persistenza.bonus_manuale.TipoRevisioneBonusManuale.MODIFICA
        ),
        punti=20,
        tempo_gara_millisecondi=2_000,
        sequenza=2,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=1)
        )
    )
    risultato = (
        await mersenne_backend.persistenza.bonus_manuale.proietta_bonus_manuali(
            gara.id, punto_proiezione=punto_proiezione
        )
    )

    assert risultato[0].punti == 10
    assert risultato[0].tempo_gara == dt.timedelta(seconds=1)


@pytest.mark.anyio
async def test_proiezione_problema_rispetta_il_limite_di_sequenza(
    database: None,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
) -> None:
    """La proiezione storica del problema rispetta il limite."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-problema", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC),
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=42
    )
    await (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        problema=problema,
        inseritore=utente,
        risposta_corretta=43,
        sequenza=2,
        revisione_precedente_tipo=None,
        revisione_precedente_id=None,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=1)
        )
    )
    risultato = await mersenne_backend.persistenza.problema.proietta_problema(
        problema, punto_proiezione=punto_proiezione
    )

    assert risultato.risposta_corretta == 42


@pytest.mark.anyio
async def test_proiezione_squadra_rispetta_il_limite_di_sequenza(
    database: None,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
) -> None:
    """La proiezione storica della squadra rispetta il limite."""
    del database
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-squadra",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC),
    )
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Nome originario"
    )
    await (
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        squadra=squadra,
        amministratore=amministratore,
        nome="Nome revisionato",
        sequenza=2,
        revisione_precedente_tipo=None,
        revisione_precedente_id=None,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=1)
        )
    )
    risultato = await mersenne_backend.persistenza.squadra.proietta_squadra(
        squadra, punto_proiezione=punto_proiezione
    )

    assert risultato.nome == "Nome originario"


@pytest.mark.anyio
async def test_proiezione_gara_rispetta_il_limite_di_sequenza(
    database: None,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
) -> None:
    """La proiezione storica della gara rispetta il limite."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-gara", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara", durata_secondi=7_200
    )
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC),
    )
    gara_salvata = await mersenne_backend.persistenza.gara.Gara.get(id=gara.id)
    assert (
        gara_salvata.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
        == 1
    )
    prima_revisione = await (
        mersenne_backend.persistenza.gara.RevisioneGara.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        inseritore=utente,
        durata_crescita_secondi=3_600,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=(
            7
        ),
        campi_modificati=[
            "durata_crescita_secondi",
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette",
        ],
        sequenza=2,
    )
    revisione_salvata = (
        await mersenne_backend.persistenza.gara.RevisioneGara.get(
            id=prima_revisione.id
        )
    )
    assert (
        revisione_salvata.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
        == 7
    )
    await mersenne_backend.persistenza.gara.RevisioneGara.crea_importato(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        inseritore=utente,
        durata_secondi=3_600,
        campi_modificati=["durata_secondi"],
        sequenza=3,
        revisione_precedente=prima_revisione,
    )
    punto_iniziale = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=1)
        )
    )
    risultato_iniziale = await mersenne_backend.persistenza.gara.proietta_gara(
        gara, punto_proiezione=punto_iniziale
    )
    punto_intermedio = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=2)
        )
    )
    risultato_intermedio = (
        await mersenne_backend.persistenza.gara.proietta_gara(
            gara, punto_proiezione=punto_intermedio
        )
    )
    punto_finale = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=3)
    )
    risultato_finale = await mersenne_backend.persistenza.gara.proietta_gara(
        gara, punto_proiezione=punto_finale
    )

    assert risultato_iniziale.durata_secondi == 7_200
    assert risultato_iniziale.durata_crescita_secondi == 6_000
    assert (
        risultato_iniziale.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
        == 1
    )
    assert risultato_intermedio.durata_secondi == 7_200
    assert risultato_intermedio.durata_crescita_secondi == 3_600
    assert (
        risultato_intermedio.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
        == 7
    )
    assert risultato_finale.durata_secondi == 3_600
    assert risultato_finale.durata_crescita_secondi == 3_600


@pytest.mark.anyio
async def test_proiezione_problema_rispetta_una_proiezione_a_istante(
    database: None,
) -> None:
    """La proiezione a istante include soltanto le revisioni già avvenute."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-proiezione-istante", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=42
    )
    primo_istante = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    secondo_istante = primo_istante + dt.timedelta(minutes=1)
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=primo_istante,
        sequenza=1,
    )
    await (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema.crea_importato
    )(
        gara=gara,
        problema=problema,
        inseritore=utente,
        risposta_corretta=43,
        sequenza=2,
        revisione_precedente_tipo=None,
        revisione_precedente_id=None,
        avvenuto_il=primo_istante,
    )
    await (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema.crea_importato
    )(
        gara=gara,
        problema=problema,
        inseritore=utente,
        risposta_corretta=44,
        sequenza=3,
        revisione_precedente_tipo="unaria",
        revisione_precedente_id=1,
        avvenuto_il=secondo_istante,
    )

    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                tempo=dt.timedelta(seconds=30)
            ),
        )
    )
    risultato = await mersenne_backend.persistenza.problema.proietta_problema(
        problema, punto_proiezione=punto_proiezione
    )

    assert punto_proiezione.sequenza == 2
    assert risultato.risposta_corretta == 43


@pytest.mark.anyio
async def test_contesto_strutturale_conserva_le_proiezioni_e_il_limite(
    database: None,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
) -> None:
    """Il contesto condivide le sorgenti senza alterare i punti storici."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="utente-contesto-strutturale", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC),
    )
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=42
    )
    revisione_iniziale = await (
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        squadra=squadra,
        amministratore=utente,
        nome="Squadra revisionata",
        sequenza=2,
        revisione_precedente_tipo=None,
        revisione_precedente_id=None,
    )
    await (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        problema=problema,
        inseritore=utente,
        risposta_corretta=43,
        sequenza=3,
        revisione_precedente_tipo=None,
        revisione_precedente_id=None,
    )
    punto_finale = mersenne_backend.persistenza.punto_gara.PuntoGara(3, None)
    contesto_strutturale = await (
        mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_strutturali
    )(gara.id, punto_finale)
    assert contesto_strutturale.gara.id == gara.id
    assert tuple(elemento.id for elemento in contesto_strutturale.squadre) == (
        squadra.id,
    )
    assert tuple(elemento.id for elemento in contesto_strutturale.problemi) == (
        problema.id,
    )
    assert contesto_strutturale.gara.nome == "Gara"
    assert contesto_strutturale.squadre[0].nome == "Squadra"
    assert contesto_strutturale.problemi[0].risposta_corretta == 42
    assert len(contesto_strutturale.revisioni_unarie_squadre) == 1
    assert len(contesto_strutturale.revisioni_unarie_problemi) == 1
    assert contesto_strutturale.revisioni_unarie_squadre[0].sequenza == 2
    assert contesto_strutturale.revisioni_unarie_problemi[0].sequenza == 3
    with pytest.raises(ValueError, match="limite"):
        contesto_strutturale.verifica_punto(
            gara.id,
            mersenne_backend.persistenza.punto_gara.PuntoGara(None, None),
        )
    contesto_strutturale.verifica_punto(
        gara.id,
        mersenne_backend.persistenza.punto_gara.PuntoGara(
            3, dt.timedelta(seconds=10)
        ),
    )

    punto_iniziale = mersenne_backend.persistenza.punto_gara.PuntoGara(1, None)
    gara_normale = await mersenne_backend.persistenza.gara.proietta_gara(
        gara, punto_iniziale
    )
    gara_condivisa = await mersenne_backend.persistenza.gara.proietta_gara(
        gara, punto_iniziale, contesto_strutturale=contesto_strutturale
    )
    squadre_normali = (
        await mersenne_backend.persistenza.squadra.proietta_squadre(
            gara.id, punto_iniziale
        )
    )
    squadre_condivise = (
        await mersenne_backend.persistenza.squadra.proietta_squadre(
            gara.id, punto_iniziale, contesto_strutturale=contesto_strutturale
        )
    )
    problemi_normali = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara.id, punto_iniziale
        )
    )
    problemi_condivisi = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara.id, punto_iniziale, contesto_strutturale=contesto_strutturale
        )
    )
    assert dataclasses.asdict(gara_condivisa) == dataclasses.asdict(
        gara_normale
    )
    assert [dataclasses.asdict(elemento) for elemento in squadre_condivise] == [
        dataclasses.asdict(elemento) for elemento in squadre_normali
    ]
    assert [
        dataclasses.asdict(elemento) for elemento in problemi_condivisi
    ] == [dataclasses.asdict(elemento) for elemento in problemi_normali]
    assert squadre_condivise[0].nome == "Squadra"
    assert problemi_condivisi[0].risposta_corretta == 42
    squadre_successive = (
        await mersenne_backend.persistenza.squadra.proietta_squadre(
            gara.id, punto_finale, contesto_strutturale=contesto_strutturale
        )
    )
    problemi_successivi = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara.id, punto_finale, contesto_strutturale=contesto_strutturale
        )
    )
    assert squadre_successive[0].nome == "Squadra revisionata"
    assert problemi_successivi[0].risposta_corretta == 43
    squadre_precedenti_dopo = (
        await mersenne_backend.persistenza.squadra.proietta_squadre(
            gara.id, punto_iniziale, contesto_strutturale=contesto_strutturale
        )
    )
    problemi_precedenti_dopo = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara.id, punto_iniziale, contesto_strutturale=contesto_strutturale
        )
    )
    assert squadre_precedenti_dopo[0].nome == "Squadra"
    assert problemi_precedenti_dopo[0].risposta_corretta == 42
    nome_squadra_originario = squadra.nome
    risposta_problema_originaria = problema.risposta_corretta

    contesto_strutturale_senza_limite = await (
        mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_strutturali
    )(gara.id, mersenne_backend.persistenza.punto_gara.PuntoGara(None, None))
    assert contesto_strutturale_senza_limite.limite_sequenza is None
    assert len(contesto_strutturale_senza_limite.revisioni_unarie_squadre) == 1
    assert len(contesto_strutturale_senza_limite.revisioni_unarie_problemi) == 1
    squadre_senza_limite = (
        await mersenne_backend.persistenza.squadra.proietta_squadre(
            gara.id,
            punto_finale,
            contesto_strutturale=contesto_strutturale_senza_limite,
        )
    )
    problemi_senza_limite = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara.id,
            punto_finale,
            contesto_strutturale=contesto_strutturale_senza_limite,
        )
    )
    assert squadre_senza_limite[0].nome == "Squadra revisionata"
    assert problemi_senza_limite[0].risposta_corretta == 43

    contesto_operativo = await (
        mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_operativi
    )(contesto_strutturale, punto_finale)
    contesto_strutturale_ampio = await (
        mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_strutturali
    )(gara.id, mersenne_backend.persistenza.punto_gara.PuntoGara(10, None))
    contesto_operativo_limitato = await (
        mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_operativi
    )(
        contesto_strutturale_ampio,
        mersenne_backend.persistenza.punto_gara.PuntoGara(3, None),
    )
    contesto_operativo_limitato.verifica_punto(
        gara.id, mersenne_backend.persistenza.punto_gara.PuntoGara(3, None)
    )
    with pytest.raises(ValueError, match="limite del contesto operativo"):
        contesto_operativo_limitato.verifica_punto(
            gara.id, mersenne_backend.persistenza.punto_gara.PuntoGara(4, None)
        )
    with pytest.raises(ValueError, match="limite del contesto operativo"):
        contesto_operativo_limitato.verifica_punto(
            gara.id,
            mersenne_backend.persistenza.punto_gara.PuntoGara(None, None),
        )
    with pytest.raises(ValueError, match="altra gara"):
        contesto_operativo_limitato.verifica_punto(
            gara.id + 1,
            mersenne_backend.persistenza.punto_gara.PuntoGara(3, None),
        )
    dati_normali = (
        await mersenne_backend.persistenza.punteggio.proietta_dati_contributi(
            gara.id, problemi_normali, punto_iniziale
        )
    )
    dati_condivisi = (
        await mersenne_backend.persistenza.punteggio.proietta_dati_contributi(
            gara.id,
            problemi_normali,
            punto_iniziale,
            contesto_strutturale=contesto_strutturale,
            contesto_operativo=contesto_operativo,
        )
    )
    assert dataclasses.asdict(dati_condivisi) == dataclasses.asdict(
        dati_normali
    )
    contesto_strutturale_diverso = dataclasses.replace(contesto_strutturale)
    with pytest.raises(ValueError, match="non coincidono"):
        await mersenne_backend.persistenza.punteggio.proietta_dati_contributi(
            gara.id,
            problemi_normali,
            punto_iniziale,
            contesto_strutturale=contesto_strutturale_diverso,
            contesto_operativo=contesto_operativo,
        )
    with pytest.raises(ValueError, match="non coincidono"):
        await mersenne_backend.persistenza.punteggio.proietta_dati_punteggio(
            gara.id,
            punto_iniziale,
            contesto_strutturale=contesto_strutturale_diverso,
            contesto_operativo=contesto_operativo,
        )
    with pytest.raises(ValueError, match="non coincidono"):
        await (
            mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi
        )(
            gara.id,
            problemi_normali,
            punto_iniziale,
            contesto_strutturale=contesto_strutturale_diverso,
            contesto_operativo=contesto_operativo,
        )
    with pytest.raises(ValueError, match="non coincidono"):
        await mersenne_backend.io.esportazione_json._eventi(
            gara,
            punto_iniziale,
            [squadra],
            [problema],
            {},
            {},
            mersenne_backend.dominio.tempo.CronologiaGara(),
            contesto_strutturale_diverso,
            contesto_operativo,
        )
    with pytest.raises(ValueError, match="non coincidono"):
        await mersenne_backend.io.esportazione_json._eventi_virtuali(
            gara,
            [],
            punto_iniziale,
            contesto_strutturale_diverso,
            contesto_operativo,
        )
    with pytest.raises(ValueError, match="limite del contesto operativo"):
        await mersenne_backend.io.esportazione_json._eventi(
            gara,
            mersenne_backend.persistenza.punto_gara.PuntoGara(4, None),
            [squadra],
            [problema],
            {},
            {},
            mersenne_backend.dominio.tempo.CronologiaGara(),
            contesto_strutturale_ampio,
            contesto_operativo_limitato,
        )
    eventi_con_solo_strutturale = (
        await mersenne_backend.io.esportazione_json._eventi(
            gara,
            punto_iniziale,
            [squadra],
            [problema],
            {},
            {},
            mersenne_backend.dominio.tempo.CronologiaGara(),
            contesto_strutturale,
        )
    )
    assert isinstance(eventi_con_solo_strutturale, list)
    eventi_virtuali_con_solo_strutturale = (
        await mersenne_backend.io.esportazione_json._eventi_virtuali(
            gara, [], punto_iniziale, contesto_strutturale
        )
    )
    assert isinstance(eventi_virtuali_con_solo_strutturale, list)

    with pytest.raises(RuntimeError, match="rollback di prova"):
        async with tortoise.transactions.in_transaction() as connessione:
            revisione_transazionale = await (
                mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.crea_importato
            )(
                avvenuto_il=dt.datetime.now(dt.UTC),
                gara=gara,
                squadra=squadra,
                amministratore=utente,
                nome="Squadra transazionale",
                sequenza=4,
                revisione_precedente_tipo="unaria",
                revisione_precedente_id=revisione_iniziale.id,
                using_db=connessione,
            )
            contesto_transazionale = await (
                mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_strutturali
            )(
                gara.id,
                mersenne_backend.persistenza.punto_gara.PuntoGara(4, None),
                connessione=connessione,
            )
            squadre_transazionali = (
                await mersenne_backend.persistenza.squadra.proietta_squadre(
                    gara.id,
                    mersenne_backend.persistenza.punto_gara.PuntoGara(4, None),
                    contesto_strutturale=contesto_transazionale,
                )
            )
            assert revisione_transazionale.id is not None
            assert squadre_transazionali[0].nome == "Squadra transazionale"
            await (
                mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi
            )(
                gara.id,
                problemi_condivisi,
                punto_iniziale,
                contesto_operativo=(
                    await (
                        mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_operativi
                    )(
                        contesto_transazionale,
                        mersenne_backend.persistenza.punto_gara.PuntoGara(
                            3, None
                        ),
                        connessione=connessione,
                    )
                ),
            )
            raise RuntimeError("rollback di prova")
    assert not await (
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.filter(
            gara_id=gara.id, sequenza=4
        ).exists()
    )
    assert squadra.nome == nome_squadra_originario
    assert problema.risposta_corretta == risposta_problema_originaria
    cronologia = mersenne_backend.dominio.tempo.CronologiaGara()
    assert (
        await mersenne_backend.io.esportazione_json._eventi(
            gara,
            mersenne_backend.persistenza.punto_gara.PuntoGara(0, None),
            [squadra],
            [problema],
            {},
            {},
            cronologia,
        )
        == []
    )
    assert (
        await mersenne_backend.io.esportazione_json._eventi_virtuali(
            gara, [], mersenne_backend.persistenza.punto_gara.PuntoGara(0, None)
        )
        == []
    )

    with pytest.raises(ValueError, match="altra gara"):
        contesto_strutturale.verifica_punto(gara.id + 1, punto_iniziale)
    with pytest.raises(ValueError, match="limite"):
        contesto_strutturale.verifica_punto(
            gara.id, mersenne_backend.persistenza.punto_gara.PuntoGara(4, None)
        )


@pytest.mark.anyio
async def test_contesto_operativo_conserva_e_filtra_le_famiglie_operativamente(
    database: None,
) -> None:
    """Il contesto operativo condivide eventi, revisioni e limite storico."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="utente-contesto-operativo", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=42
    )
    consegna = (
        await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
            avvenuto_il=dt.datetime.now(dt.UTC),
            gara=gara,
            squadra=squadra,
            problema=problema,
            inseritore=utente,
            risposta_consegnata=42,
            sequenza=1,
            tempo_gara_millisecondi=3_000,
        )
    )
    revisione_consegna = await (
        mersenne_backend.persistenza.consegna.RevisioneConsegna.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        consegna=consegna,
        inseritore=utente,
        tipo=mersenne_backend.persistenza.consegna.TipoRevisioneConsegna.MODIFICA,
        risposta_consegnata=43,
        sequenza=2,
        tempo_gara_millisecondi=2_000,
    )
    jolly = await mersenne_backend.persistenza.jolly.Jolly.crea_importato(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        squadra=squadra,
        problema_id=problema.id,
        inseritore=utente,
        tempo_gara_millisecondi=4_000,
        sequenza=3,
    )
    revisione_jolly = (
        await mersenne_backend.persistenza.jolly.RevisioneJolly.crea_importato(
            avvenuto_il=dt.datetime.now(dt.UTC),
            gara=gara,
            jolly=jolly,
            inseritore=utente,
            tipo=mersenne_backend.persistenza.jolly.TipoRevisioneJolly.MODIFICA,
            problema_id=problema.id,
            tempo_gara_millisecondi=3_500,
            sequenza=4,
        )
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        amministratore=utente,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
        avvenuto_il=dt.datetime(2026, 1, 1, tzinfo=dt.UTC),
        sequenza=5,
    )
    bonus = await (
        mersenne_backend.persistenza.bonus_manuale.BonusManuale.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        squadra=squadra,
        inseritore=utente,
        punti=10,
        tempo_gara_millisecondi=5_000,
        sequenza=6,
    )
    revisione_bonus = await (
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        bonus=bonus,
        inseritore=utente,
        tipo=(
            mersenne_backend.persistenza.bonus_manuale.TipoRevisioneBonusManuale.MODIFICA
        ),
        punti=20,
        tempo_gara_millisecondi=4_500,
        sequenza=7,
    )
    consegna_successiva = (
        await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
            avvenuto_il=dt.datetime.now(dt.UTC),
            gara=gara,
            squadra=squadra,
            problema=problema,
            inseritore=utente,
            risposta_consegnata=42,
            sequenza=8,
            tempo_gara_millisecondi=8_000,
        )
    )
    revisione_consegna_successiva = await (
        mersenne_backend.persistenza.consegna.RevisioneConsegna.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        consegna=consegna,
        inseritore=utente,
        tipo=mersenne_backend.persistenza.consegna.TipoRevisioneConsegna.MODIFICA,
        risposta_consegnata=44,
        sequenza=9,
        tempo_gara_millisecondi=7_000,
    )
    jolly_successivo = (
        await mersenne_backend.persistenza.jolly.Jolly.crea_importato(
            avvenuto_il=dt.datetime.now(dt.UTC),
            gara=gara,
            squadra=squadra,
            problema_id=problema.id,
            inseritore=utente,
            tempo_gara_millisecondi=8_000,
            sequenza=10,
        )
    )
    revisione_jolly_successiva = (
        await mersenne_backend.persistenza.jolly.RevisioneJolly.crea_importato(
            avvenuto_il=dt.datetime.now(dt.UTC),
            gara=gara,
            jolly=jolly,
            inseritore=utente,
            tipo=mersenne_backend.persistenza.jolly.TipoRevisioneJolly.MODIFICA,
            problema_id=problema.id,
            tempo_gara_millisecondi=8_500,
            sequenza=11,
        )
    )
    bonus_successivo = await (
        mersenne_backend.persistenza.bonus_manuale.BonusManuale.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        squadra=squadra,
        inseritore=utente,
        punti=30,
        tempo_gara_millisecondi=8_000,
        sequenza=12,
    )
    revisione_bonus_successiva = await (
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        bonus=bonus,
        inseritore=utente,
        tipo=(
            mersenne_backend.persistenza.bonus_manuale.TipoRevisioneBonusManuale.MODIFICA
        ),
        punti=40,
        tempo_gara_millisecondi=8_500,
        sequenza=13,
    )
    punto = mersenne_backend.persistenza.punto_gara.PuntoGara(
        7, dt.timedelta(seconds=5)
    )
    contesto_strutturale = await (
        mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_strutturali
    )(gara.id, punto)
    contesto_operativo = await (
        mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_operativi
    )(contesto_strutturale, punto)
    assert tuple(elemento.id for elemento in contesto_operativo.consegne) == (
        consegna.id,
    )
    assert tuple(
        elemento.id for elemento in contesto_operativo.revisioni_consegne
    ) == (revisione_consegna.id,)
    assert tuple(elemento.id for elemento in contesto_operativo.jolly) == (
        jolly.id,
    )
    assert tuple(
        elemento.id for elemento in contesto_operativo.revisioni_jolly
    ) == (revisione_jolly.id,)
    assert tuple(
        elemento.id for elemento in contesto_operativo.bonus_manuali
    ) == (bonus.id,)
    assert tuple(
        elemento.id for elemento in contesto_operativo.revisioni_bonus_manuali
    ) == (revisione_bonus.id,)

    contesto_strutturale_senza_limite = await (
        mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_strutturali
    )(gara.id, mersenne_backend.persistenza.punto_gara.PuntoGara(None, None))
    contesto_operativo_senza_limite = await (
        mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_operativi
    )(
        contesto_strutturale_senza_limite,
        mersenne_backend.persistenza.punto_gara.PuntoGara(None, None),
    )
    assert contesto_operativo_senza_limite.limite_sequenza is None
    assert tuple(
        elemento.id for elemento in contesto_operativo_senza_limite.consegne
    ) == (consegna.id, consegna_successiva.id)
    assert tuple(
        elemento.id
        for elemento in contesto_operativo_senza_limite.revisioni_consegne
    ) == (revisione_consegna.id, revisione_consegna_successiva.id)
    assert tuple(
        elemento.id for elemento in contesto_operativo_senza_limite.jolly
    ) == (jolly.id, jolly_successivo.id)
    assert tuple(
        elemento.id
        for elemento in contesto_operativo_senza_limite.revisioni_jolly
    ) == (revisione_jolly.id, revisione_jolly_successiva.id)
    assert tuple(
        elemento.id
        for elemento in contesto_operativo_senza_limite.bonus_manuali
    ) == (bonus.id, bonus_successivo.id)
    assert tuple(
        elemento.id
        for elemento in contesto_operativo_senza_limite.revisioni_bonus_manuali
    ) == (revisione_bonus.id, revisione_bonus_successiva.id)
    problemi = await mersenne_backend.persistenza.problema.proietta_problemi(
        gara.id, punto, contesto_strutturale=contesto_strutturale
    )
    dati_normali = (
        await mersenne_backend.persistenza.punteggio.proietta_dati_contributi(
            gara.id, problemi, punto
        )
    )
    dati_condivisi = (
        await mersenne_backend.persistenza.punteggio.proietta_dati_contributi(
            gara.id,
            problemi,
            punto,
            contesto_strutturale=contesto_strutturale,
            contesto_operativo=contesto_operativo,
        )
    )
    assert dataclasses.asdict(dati_condivisi) == dataclasses.asdict(
        dati_normali
    )
    assert dati_condivisi.jolly == dati_normali.jolly
    assert dati_condivisi.jolly_registrati == dati_normali.jolly_registrati
    assert dati_condivisi.consegne[0].tempo_gara == dt.timedelta(seconds=2)
    assert dati_condivisi.consegne[0].corretta is False
    assert dati_condivisi.configurazione == dati_normali.configurazione
    dati_condivisi_da_contesto_completo = (
        await mersenne_backend.persistenza.punteggio.proietta_dati_contributi(
            gara.id,
            problemi,
            punto,
            contesto_strutturale=contesto_strutturale_senza_limite,
            contesto_operativo=contesto_operativo_senza_limite,
        )
    )
    assert dataclasses.asdict(dati_condivisi_da_contesto_completo) == (
        dataclasses.asdict(dati_normali)
    )

    with pytest.raises(RuntimeError, match="rollback operativo"):
        async with tortoise.transactions.in_transaction() as connessione:
            nuova = await (
                mersenne_backend.persistenza.consegna.Consegna.crea_importato
            )(
                avvenuto_il=dt.datetime.now(dt.UTC),
                gara=gara,
                squadra=squadra,
                problema=problema,
                inseritore=utente,
                risposta_consegnata=42,
                sequenza=14,
                tempo_gara_millisecondi=10_000,
                using_db=connessione,
            )
            contesto_strutturale_transazionale = await (
                mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_strutturali
            )(
                gara.id,
                mersenne_backend.persistenza.punto_gara.PuntoGara(14, None),
                connessione=connessione,
            )
            contesto_operativo_transazionale = await (
                mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_operativi
            )(
                contesto_strutturale_transazionale,
                mersenne_backend.persistenza.punto_gara.PuntoGara(14, None),
                connessione=connessione,
            )
            assert any(
                elemento.id == nuova.id
                for elemento in contesto_operativo_transazionale.consegne
            )
            raise RuntimeError("rollback operativo")
    assert not await mersenne_backend.persistenza.consegna.Consegna.filter(
        gara_id=gara.id, sequenza=14
    ).exists()
