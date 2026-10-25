# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica il calcolo persistente dei punteggi."""

import datetime as dt

import pytest

import mersenne_backend.dominio.gara
import mersenne_backend.dominio.punteggio
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.tempo
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punteggio
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente


@pytest.mark.anyio
async def test_contatori_possono_essere_calcolati_a_una_sequenza_storica(
    database: None,
) -> None:
    """I contatori storici usano la configurazione e gli eventi del limite."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara",
        intervallo_incremento_punti_problema_secondi=11,
        incremento_punti_problema_per_intervallo=3,
    )
    await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara,
        num=1,
        nome="Squadra",
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara,
        num=1,
        nome="Problema",
        risposta_corretta=42,
    )
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
        avvenuto_il=inizio + dt.timedelta(seconds=33),
        sequenza=2,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=2),
        )
    )

    dati = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi
    )(
        gara.id,
        [
            await mersenne_backend.persistenza.problema.proietta_problema(
                problema,
                punto_proiezione=punto_proiezione,
            )
        ],
        punto_proiezione=punto_proiezione,
    )

    assert dati[problema.id].contatori.risposte_corrette == 0
    assert dati[problema.id].contributi_valore.crescita_punti_per_tempo == 9


@pytest.mark.anyio
async def test_classifica_include_lo_scatto_al_tempo_della_soluzione(
    database: None,
) -> None:
    """La classifica include lo scatto simultaneo e blocca quelli successivi."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-scatti-simultanei",
        hash_password="hash",
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara scatto simultaneo",
        intervallo_incremento_punti_problema_secondi=60,
        incremento_punti_problema_per_intervallo=1,
        blocco_incremento_punti_problema_dopo_soluzioni_corrette=1,
    )
    squadre = [
        await mersenne_backend.persistenza.squadra.Squadra.create(
            gara=gara, num=num, nome=f"Squadra {num}"
        )
        for num in (1, 2)
    ]
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=42
    )
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    for sequenza, squadra, secondi in zip(
        (2, 3), squadre, (60, 61), strict=True
    ):
        await mersenne_backend.persistenza.consegna.Consegna.create(
            gara=gara,
            squadra=squadra,
            problema=problema,
            inseritore=utente,
            risposta_consegnata=42,
            sequenza=sequenza,
            tempo_gara_millisecondi=secondi * 1000,
        )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
        avvenuto_il=inizio + dt.timedelta(seconds=61),
        sequenza=4,
    )
    punto = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=4)
    )

    classifica = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id, punto
        )
    )

    assert [contributi.punti_problemi for _, contributi in classifica] == [
        21,
        21,
    ]


@pytest.mark.anyio
async def test_contatori_arrestano_la_crescita_al_limite_configurato(
    database: None,
) -> None:
    """Il calcolo persistente non conta periodi oltre la soglia configurata."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-blocco_incremento_punti_problema_dopo_soluzioni_corrette-temporale",
        hash_password="hash",
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara",
        intervallo_incremento_punti_problema_secondi=11,
        incremento_punti_problema_per_intervallo=3,
        blocco_incremento_punti_problema_dopo_soluzioni_corrette=2,
    )
    squadra_uno = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara,
        num=1,
        nome="Squadra uno",
    )
    squadra_due = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara,
        num=2,
        nome="Squadra due",
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara,
        num=1,
        nome="Problema",
        risposta_corretta=42,
    )
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await mersenne_backend.persistenza.consegna.Consegna.create(
        gara=gara,
        squadra=squadra_uno,
        problema=problema,
        inseritore=utente,
        risposta_consegnata=42,
        sequenza=2,
        tempo_gara_millisecondi=11_000,
    )
    await mersenne_backend.persistenza.consegna.Consegna.create(
        gara=gara,
        squadra=squadra_due,
        problema=problema,
        inseritore=utente,
        risposta_consegnata=42,
        sequenza=3,
        tempo_gara_millisecondi=15_000,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
        avvenuto_il=inizio + dt.timedelta(seconds=40),
        sequenza=4,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=4),
        )
    )

    dati = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi
    )(
        gara.id,
        [
            await mersenne_backend.persistenza.problema.proietta_problema(
                problema,
                punto_proiezione=punto_proiezione,
            )
        ],
        punto_proiezione=punto_proiezione,
    )

    assert dati[problema.id].contributi_valore.crescita_punti_per_tempo == 3


@pytest.mark.anyio
async def test_contatori_usano_la_revisione_temporale_retroattiva(
    database: None,
) -> None:
    """La revisione temporale ricalcola gli scatti dall'inizio."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-revisione-tempo",
        hash_password="hash",
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    await mersenne_backend.persistenza.gara.RevisioneGara.create(
        gara=gara,
        inseritore=utente,
        intervallo_incremento_punti_problema_secondi=11,
        incremento_punti_problema_per_intervallo=3,
        campi_modificati=[
            "intervallo_incremento_punti_problema_secondi",
            "incremento_punti_problema_per_intervallo",
        ],
        sequenza=2,
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara,
        num=1,
        nome="Problema",
        risposta_corretta=42,
    )
    inizio = dt.datetime.now(dt.UTC) - dt.timedelta(seconds=33)
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
        avvenuto_il=inizio + dt.timedelta(seconds=33),
        sequenza=3,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=3),
        )
    )

    dati = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi
    )(
        gara.id,
        [
            await mersenne_backend.persistenza.problema.proietta_problema(
                problema,
                punto_proiezione=punto_proiezione,
            )
        ],
        punto_proiezione=punto_proiezione,
    )

    assert dati[problema.id].contributi_valore.crescita_punti_per_tempo == 9


@pytest.mark.anyio
async def test_classifica_usa_numero_squadra_se_i_criteri_mancano(
    database: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La classifica usa il numero di squadra come spareggio predefinito."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")

    async def proietta_gara_senza_criteri(*args: object) -> object:
        del args
        configurazione = mersenne_backend.dominio.gara.Gara()
        configurazione.criteri_spareggio = None
        return configurazione

    monkeypatch.setattr(
        mersenne_backend.persistenza.gara,
        "proietta_gara",
        proietta_gara_senza_criteri,
    )
    await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara,
        num=1,
        nome="Squadra",
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
        sequenza=1,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(),
        )
    )

    classifica = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id, punto_proiezione=punto_proiezione
        )
    )

    assert [squadra_id for squadra_id, _ in classifica] == [1]


@pytest.mark.anyio
async def test_classifica_usa_il_valore_del_problema_al_punto_di_proiezione(
    database: None,
) -> None:
    """La classifica usa il valore corrente, non quello della prima risposta."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-valore-classifica",
        hash_password="hash",
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara valore corrente",
        intervallo_incremento_punti_problema_secondi=10,
        incremento_punti_problema_per_intervallo=2,
    )
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara,
        num=1,
        nome="Squadra",
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara,
        num=1,
        nome="Problema",
        risposta_corretta=42,
    )
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await mersenne_backend.persistenza.consegna.Consegna.create(
        gara=gara,
        squadra=squadra,
        problema=problema,
        inseritore=utente,
        risposta_consegnata=42,
        consegnata_il=inizio + dt.timedelta(seconds=10),
        sequenza=2,
        tempo_gara_millisecondi=10_000,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
        avvenuto_il=inizio + dt.timedelta(seconds=30),
        sequenza=3,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=3,
            ),
        )
    )

    punto_prima_della_fine = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=2),
        )
    )
    classifica_prima_della_fine = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id,
            punto_proiezione=punto_prima_della_fine,
        )
    )

    assert classifica_prima_della_fine[0][1].punti_problemi == 22

    classifica = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id,
            punto_proiezione=punto_proiezione,
        )
    )

    assert classifica[0][1].punti_problemi == 26

    punto_proiezione_per_tempo = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                tempo=dt.timedelta(seconds=30),
            ),
        )
    )
    classifica_per_tempo = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id,
            punto_proiezione=punto_proiezione_per_tempo,
        )
    )

    assert classifica_per_tempo[0][1].punti_problemi == 26


@pytest.mark.anyio
async def test_classifica_include_incrementi_per_errori_di_altre_squadre(
    database: None,
) -> None:
    """Il valore corrente include gli errori delle altre squadre."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-errori-classifica",
        hash_password="hash",
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara errori classifica",
        incremento_punti_problema_per_risposta_errata=3,
        intervallo_incremento_punti_problema_secondi=10,
        incremento_punti_problema_per_intervallo=2,
    )
    squadra_uno = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara,
        num=1,
        nome="Squadra uno",
    )
    squadra_due = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara,
        num=2,
        nome="Squadra due",
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara,
        num=1,
        nome="Problema",
        risposta_corretta=42,
    )
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await mersenne_backend.persistenza.consegna.Consegna.create(
        gara=gara,
        squadra=squadra_due,
        problema=problema,
        inseritore=utente,
        risposta_consegnata=0,
        consegnata_il=inizio + dt.timedelta(seconds=5),
        sequenza=2,
        tempo_gara_millisecondi=5_000,
    )
    await mersenne_backend.persistenza.consegna.Consegna.create(
        gara=gara,
        squadra=squadra_uno,
        problema=problema,
        inseritore=utente,
        risposta_consegnata=42,
        consegnata_il=inizio + dt.timedelta(seconds=6),
        sequenza=3,
        tempo_gara_millisecondi=6_000,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
        avvenuto_il=inizio + dt.timedelta(seconds=30),
        sequenza=4,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=4),
        )
    )

    classifica = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id,
            punto_proiezione=punto_proiezione,
        )
    )

    contributi_per_squadra = dict(classifica)
    assert contributi_per_squadra[squadra_uno.id].punti_problemi == 29


@pytest.mark.anyio
async def test_classifica_gara_non_iniziata_usa_i_valori_iniziali(
    database: None,
) -> None:
    """Una gara non iniziata espone i valori iniziali senza crescita."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara non iniziata",
        intervallo_incremento_punti_problema_secondi=10,
        incremento_punti_problema_per_intervallo=2,
    )
    await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara,
        num=1,
        nome="Squadra",
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara,
        num=1,
        nome="Problema",
        risposta_corretta=42,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(),
        )
    )

    problema_proiettato = (
        await mersenne_backend.persistenza.problema.proietta_problema(
            problema,
            punto_proiezione=punto_proiezione,
        )
    )
    dati = await mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi(  # noqa: E501
        gara.id,
        [problema_proiettato],
        punto_proiezione,
    )
    classifica = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id,
            punto_proiezione,
        )
    )

    assert dati[problema.id].valore_problema == problema.valore_iniziale
    assert classifica[0][1].punti_iniziali == 10
    assert classifica[0][1].punti_problemi == 0


@pytest.mark.anyio
async def test_premio_non_assegnato_se_non_ci_sono_candidati(
    database: None,
) -> None:
    """Senza problemi risolti non viene assegnato alcun premio."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara",
        criterio_assegnazione_premi=(
            "migliore_risposta_esclusa_prima_classificata"
        ),
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
        sequenza=1,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(),
        )
    )
    await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara,
        num=1,
        nome="Squadra",
    )

    contributi = mersenne_backend.dominio.punteggio.ContributiSquadraGara(
        punti_iniziali=0,
        punti_problemi=0,
        penalita_punti_per_risposte_errate=0,
        bonus_punti_per_ordine_risposte_corrette=0,
        bonus_punti_per_soluzione_completa=0,
        bonus_manuali=0,
    )
    premio = await mersenne_backend.persistenza.punteggio.premi_migliore_risposta_esclusa_prima_classificata(  # noqa: E501
        gara.id, [(1, contributi)], punto_proiezione=punto_proiezione
    )

    assert premio == {}


@pytest.mark.anyio
async def test_premio_ignora_squadra_senza_risposta_corretta(
    database: None,
) -> None:
    """Una squadra senza risposta corretta non è candidata al premio."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara",
        criterio_assegnazione_premi=(
            "migliore_risposta_esclusa_prima_classificata"
        ),
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
        sequenza=1,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(),
        )
    )
    await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara,
        num=1,
        nome="Problema",
        risposta_corretta=42,
    )
    contributi = mersenne_backend.dominio.punteggio.ContributiSquadraGara(
        punti_iniziali=0,
        punti_problemi=0,
        penalita_punti_per_risposte_errate=0,
        bonus_punti_per_ordine_risposte_corrette=0,
        bonus_punti_per_soluzione_completa=0,
        bonus_manuali=0,
    )

    premio = await mersenne_backend.persistenza.punteggio.premi_migliore_risposta_esclusa_prima_classificata(  # noqa: E501
        gara.id, [(1, contributi)], punto_proiezione=punto_proiezione
    )

    assert premio == {}


@pytest.mark.anyio
async def test_premio_ignora_contributo_senza_tempo_prima_risposta(
    database: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un contributo senza prima risposta corretta non è candidato."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara,
        num=1,
        nome="Problema",
        risposta_corretta=42,
    )
    contributi = mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
        contatori=mersenne_backend.dominio.punteggio.ContatoriProblema(),
        punti_problema=0,
        penalita_punti_per_risposte_errate=0,
        bonus_punti_per_ordine_risposte_corrette=0,
    )

    async def contributi_senza_risposta(
        *args: object,
    ) -> dict[int, dict[int, object]]:
        del args
        return {1: {1: contributi}}

    monkeypatch.setattr(
        mersenne_backend.persistenza.punteggio,
        "contributi_squadre_problemi",
        contributi_senza_risposta,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
        sequenza=1,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(),
        )
    )
    configurazione = await mersenne_backend.persistenza.gara.proietta_gara(
        gara, punto_proiezione=punto_proiezione
    )
    configurazione.criterio_assegnazione_premi = (
        "migliore_risposta_esclusa_prima_classificata"
    )

    async def proietta_gara_con_premio(*args: object) -> object:
        del args
        return configurazione

    monkeypatch.setattr(
        mersenne_backend.persistenza.gara,
        "proietta_gara",
        proietta_gara_con_premio,
    )

    premio = await mersenne_backend.persistenza.punteggio.premi_migliore_risposta_esclusa_prima_classificata(  # noqa: E501
        gara.id,
        [
            (
                1,
                mersenne_backend.dominio.punteggio.ContributiSquadraGara(
                    punti_iniziali=0,
                    punti_problemi=0,
                    penalita_punti_per_risposte_errate=0,
                    bonus_punti_per_ordine_risposte_corrette=0,
                    bonus_punti_per_soluzione_completa=0,
                    bonus_manuali=0,
                ),
            ),
        ],
        punto_proiezione=punto_proiezione,
    )

    assert premio == {}


@pytest.mark.anyio
async def test_contributi_ignorano_jolly_di_un_altro_problema(
    database: None,
) -> None:
    """Un jolly assegnato a un altro problema non entra nei contributi."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-jolly", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=42
    )
    await mersenne_backend.persistenza.jolly.Jolly.create(
        gara=gara,
        squadra=squadra,
        problema_id=problema.id + 1,
        inseritore=utente,
        tempo_gara_millisecondi=1_000,
        sequenza=2,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
        sequenza=1,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
        sequenza=3,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(),
        )
    )

    risultato = await (
        mersenne_backend.persistenza.punteggio.contributi_squadre_problemi(
            gara.id,
            [
                await mersenne_backend.persistenza.problema.proietta_problema(
                    problema, punto_proiezione=punto_proiezione
                )
            ],
            punto_proiezione=punto_proiezione,
        )
    )

    assert risultato == {problema.id: {}}
