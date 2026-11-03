# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica le proiezioni persistenti con un limite storico."""

import datetime as dt

import pytest

import mersenne_backend.dominio.problema
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.squadra
import mersenne_backend.dominio.tempo
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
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
        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema.create(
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
    )
    await mersenne_backend.persistenza.problema.RevisioneUnariaProblema.create(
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
        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra.create(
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
    )
    await mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.create(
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
) -> None:
    """La proiezione multipla dei problemi rispetta il limite storico."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-problemi", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=42
    )
    await mersenne_backend.persistenza.problema.RevisioneUnariaProblema.create(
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
) -> None:
    """La proiezione multipla delle squadre rispetta il limite storico."""
    del database
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-squadre",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Nome originario"
    )
    await mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.create(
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
    jolly = await mersenne_backend.persistenza.jolly.Jolly.create(
        gara=gara,
        squadra=squadra,
        problema_id=1,
        inseritore=utente,
        tempo_gara_millisecondi=1_000,
        sequenza=1,
    )
    await mersenne_backend.persistenza.jolly.RevisioneJolly.create(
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
    bonus = (
        await mersenne_backend.persistenza.bonus_manuale.BonusManuale.create(
            gara=gara,
            squadra=squadra,
            inseritore=utente,
            punti=10,
            tempo_gara_millisecondi=1_000,
            sequenza=1,
        )
    )
    await mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.create(  # noqa: E501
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
) -> None:
    """La proiezione storica del problema rispetta il limite."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-problema", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=42
    )
    await mersenne_backend.persistenza.problema.RevisioneUnariaProblema.create(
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
) -> None:
    """La proiezione storica della squadra rispetta il limite."""
    del database
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-squadra",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Nome originario"
    )
    await mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.create(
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
) -> None:
    """La proiezione storica della gara rispetta il limite."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-gara", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara", durata_secondi=7_200
    )
    prima_revisione = (
        await mersenne_backend.persistenza.gara.RevisioneGara.create(
            gara=gara,
            inseritore=utente,
            durata_crescita_secondi=3_600,
            campi_modificati=["durata_crescita_secondi"],
            sequenza=2,
        )
    )
    await mersenne_backend.persistenza.gara.RevisioneGara.create(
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
    assert risultato_intermedio.durata_secondi == 7_200
    assert risultato_intermedio.durata_crescita_secondi == 3_600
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
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=primo_istante,
        sequenza=1,
    )
    await mersenne_backend.persistenza.problema.RevisioneUnariaProblema.create(
        gara=gara,
        problema=problema,
        inseritore=utente,
        risposta_corretta=43,
        sequenza=2,
        revisione_precedente_tipo=None,
        revisione_precedente_id=None,
        creata_il=primo_istante,
    )
    await mersenne_backend.persistenza.problema.RevisioneUnariaProblema.create(
        gara=gara,
        problema=problema,
        inseritore=utente,
        risposta_corretta=44,
        sequenza=3,
        revisione_precedente_tipo="unaria",
        revisione_precedente_id=1,
        creata_il=secondo_istante,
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
