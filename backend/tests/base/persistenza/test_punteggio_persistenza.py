# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica il calcolo persistente dei punteggi."""

import datetime as dt
import typing

import pytest

import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.gara
import mersenne_backend.dominio.jolly
import mersenne_backend.dominio.problema
import mersenne_backend.dominio.punteggio
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.squadra
import mersenne_backend.dominio.tempo
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.contesto_proiezione
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punteggio
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("criteri_spareggio", "classifica_attesa", "chiamate_attese"),
    (
        (None, (2, 1), 0),
        ((), (1, 2), 0),
        (("punteggio_jolly", "numero_squadra"), (1, 2), 0),
        (
            ("punteggio_jolly", "punteggi_risposte_corrette", "numero_squadra"),
            (2, 1),
            2,
        ),
    ),
)
async def test_classifica_calcola_solo_i_punteggi_storici_richiesti(
    monkeypatch: pytest.MonkeyPatch,
    criteri_spareggio: tuple[str, ...] | None,
    classifica_attesa: tuple[int, ...],
    chiamate_attese: int,
) -> None:
    """I punteggi storici sono calcolati solo per lo spareggio configurato."""
    configurazione = mersenne_backend.dominio.gara.Gara(
        durata_crescita_secondi=0,
        incremento_punti_problema_per_intervallo=0,
        incremento_punti_problema_per_risposta_errata=0,
        bonus_punti_per_soluzione_completa=(),
        criteri_spareggio=criteri_spareggio,
    )
    squadre = (
        mersenne_backend.dominio.squadra.Squadra(1, 1, "Uno", False),
        mersenne_backend.dominio.squadra.Squadra(2, 2, "Due", False),
    )
    problemi = (
        mersenne_backend.dominio.problema.Problema(1, 1, "Uno", 1, 21),
        mersenne_backend.dominio.problema.Problema(2, 2, "Due", 2, 22),
    )
    consegne = (
        mersenne_backend.dominio.consegna.Consegna(
            1, 1, 1, True, 2, dt.timedelta(seconds=10), 1
        ),
        mersenne_backend.dominio.consegna.Consegna(
            2, 1, 1, True, 3, dt.timedelta(seconds=10), 2
        ),
        mersenne_backend.dominio.consegna.Consegna(
            3, 2, 2, True, 4, dt.timedelta(seconds=10), 2
        ),
        mersenne_backend.dominio.consegna.Consegna(
            4, 2, 2, True, 5, dt.timedelta(seconds=10), 1
        ),
    )
    contributi_per_problema = {
        1: {
            1: mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
                mersenne_backend.dominio.punteggio.ContatoriProblema(
                    risposte_corrette=1
                ),
                21,
                0,
                20,
            ),
            2: mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
                mersenne_backend.dominio.punteggio.ContatoriProblema(
                    risposte_corrette=1
                ),
                21,
                0,
                15,
            ),
        },
        2: {
            1: mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
                mersenne_backend.dominio.punteggio.ContatoriProblema(
                    risposte_corrette=1
                ),
                22,
                0,
                15,
            ),
            2: mersenne_backend.dominio.punteggio.ContributiSquadraProblema(
                mersenne_backend.dominio.punteggio.ContatoriProblema(
                    risposte_corrette=1
                ),
                22,
                0,
                20,
            ),
        },
    }
    dati = mersenne_backend.persistenza.punteggio.DatiContributiProiettati(
        configurazione=configurazione,
        problemi=problemi,
        squadre=squadre,
        consegne=consegne,
        jolly_registrati=(),
        jolly=(),
        tempo_gara=dt.timedelta(seconds=10),
        chiave_sorteggio_gara=101,
        chiavi_sorteggio_squadre={1: 17, 2: 34},
    )
    chiamate = 0
    punteggi_catturati: list[dict[int, tuple[int, ...]]] = []
    # alias-riferimento-qualificato-consentito
    funzione_originale = (
        mersenne_backend.dominio.punteggio.calcola_punteggi_risposte_corrette
    )

    def cattura_punteggi(
        configurazione_arg: mersenne_backend.dominio.gara.Gara,
        consegne_arg: typing.Iterable[
            mersenne_backend.dominio.consegna.Consegna
        ],
        squadre_arg: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
        valore_iniziale_arg: int,
        jolly_arg: typing.Mapping[int, mersenne_backend.dominio.jolly.Jolly],
    ) -> dict[int, tuple[int, ...]]:
        nonlocal chiamate
        chiamate += 1
        risultato = funzione_originale(
            configurazione_arg,
            consegne_arg,
            squadre_arg,
            valore_iniziale_arg,
            jolly_arg,
        )
        punteggi_catturati.append(risultato)
        return risultato

    async def nessun_bonus(
        *args: object, **kwargs: object
    ) -> tuple[object, ...]:
        del args, kwargs
        return ()

    monkeypatch.setattr(
        mersenne_backend.dominio.punteggio,
        "calcola_punteggi_risposte_corrette",
        cattura_punteggi,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.bonus_manuale,
        "proietta_bonus_manuali",
        nessun_bonus,
    )
    risultato = await (
        mersenne_backend.persistenza.punteggio._calcola_risultato_classifica(
            1,
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=5, tempo=dt.timedelta(seconds=10)
            ),
            dati,
            contributi_per_problema,
        )
    )

    assert tuple(squadra_id for squadra_id, _ in risultato.classifica) == (
        classifica_attesa
    )
    assert {
        contributo.punteggio_totale for _, contributo in risultato.classifica
    } == {98}
    assert chiamate == chiamate_attese
    if (
        criteri_spareggio is not None
        and "punteggi_risposte_corrette" in criteri_spareggio
    ):
        assert punteggi_catturati == [
            {1: (41,), 2: (36,)},
            {1: (37,), 2: (42,)},
        ]


@pytest.mark.anyio
async def test_revisione_storica_dei_criteri_con_contesti_condivisi(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una revisione dei criteri cambia soltanto le proiezioni successive."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="utente-revisione-criteri", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara spareggio storico",
        punti_iniziali_squadra=20,
        bonus_punti_per_ordine_risposte_corrette=[20, 15],
        bonus_punti_per_soluzione_completa=[],
        incremento_punti_problema_per_intervallo=0,
        incremento_punti_problema_per_risposta_errata=0,
        criteri_spareggio=["punteggio_jolly", "numero_squadra"],
    )
    squadre = [
        await mersenne_backend.persistenza.squadra.Squadra.create(
            gara=gara, num=numero, nome=f"Squadra {numero}"
        )
        for numero in (1, 2)
    ]
    problemi = [
        await mersenne_backend.persistenza.problema.Problema.create(
            gara=gara,
            num=numero,
            nome=f"Problema {numero}",
            risposta_corretta=40 + numero,
            valore_iniziale=20 + numero,
        )
        for numero in (1, 2)
    ]
    consegne = (
        (squadre[0], problemi[0]),
        (squadre[1], problemi[0]),
        (squadre[1], problemi[1]),
        (squadre[0], problemi[1]),
    )
    for sequenza, (squadra, problema) in enumerate(consegne, start=1):
        await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
            avvenuto_il=dt.datetime.now(dt.UTC),
            gara=gara,
            squadra=squadra,
            problema=problema,
            inseritore=utente,
            risposta_consegnata=problema.risposta_corretta,
            sequenza=sequenza,
            tempo_gara_millisecondi=10_000,
        )
    punto_prima = mersenne_backend.persistenza.punto_gara.PuntoGara(
        4, dt.timedelta(seconds=10)
    )
    contesto_prima = await (
        mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_strutturali
    )(gara.id, punto_prima)
    operativo_prima = await (
        mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_operativi
    )(contesto_prima, punto_prima)
    classifica_prima = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_classifica_squadre_gara
    )(gara.id, punto_prima, contesto_operativo=operativo_prima)
    assert [squadra_id for squadra_id, _ in classifica_prima.classifica] == [
        1,
        2,
    ]
    assert {
        contributo.punteggio_totale
        for _, contributo in classifica_prima.classifica
    } == {98}

    revisione = (
        await mersenne_backend.persistenza.gara.RevisioneGara.crea_importato(
            avvenuto_il=dt.datetime.now(dt.UTC),
            gara=gara,
            inseritore=utente,
            criteri_spareggio=[
                "punteggio_jolly",
                "punteggi_risposte_corrette",
                "numero_squadra",
            ],
            campi_modificati=["criteri_spareggio"],
            sequenza=5,
        )
    )
    punto_dopo = mersenne_backend.persistenza.punto_gara.PuntoGara(
        5, dt.timedelta(seconds=10)
    )
    contesto_dopo = await (
        mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_strutturali
    )(gara.id, punto_dopo)
    operativo_dopo = await (
        mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_operativi
    )(contesto_dopo, punto_dopo)
    chiamate = 0
    punteggi_catturati: list[dict[int, tuple[int, ...]]] = []
    # alias-riferimento-qualificato-consentito
    funzione_originale = (
        mersenne_backend.dominio.punteggio.calcola_punteggi_risposte_corrette
    )

    def cattura_punteggi(
        configurazione: mersenne_backend.dominio.gara.Gara,
        consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
        squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
        valore_iniziale: int,
        jolly_per_squadra: typing.Mapping[
            int, mersenne_backend.dominio.jolly.Jolly
        ],
    ) -> dict[int, tuple[int, ...]]:
        nonlocal chiamate
        chiamate += 1
        risultato = funzione_originale(
            configurazione,
            consegne,
            squadre,
            valore_iniziale,
            jolly_per_squadra,
        )
        punteggi_catturati.append(risultato)
        return risultato

    monkeypatch.setattr(
        mersenne_backend.dominio.punteggio,
        "calcola_punteggi_risposte_corrette",
        cattura_punteggi,
    )
    classifica_dopo = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_classifica_squadre_gara
    )(gara.id, punto_dopo, contesto_operativo=operativo_dopo)
    classifica_precedente = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_classifica_squadre_gara
    )(gara.id, punto_prima, contesto_operativo=operativo_dopo)
    assert revisione.sequenza == 5
    assert [squadra_id for squadra_id, _ in classifica_dopo.classifica] == [
        2,
        1,
    ]
    assert [
        squadra_id for squadra_id, _ in classifica_precedente.classifica
    ] == [1, 2]
    assert {
        contributo.punteggio_totale
        for _, contributo in classifica_dopo.classifica
    } == {98}
    assert chiamate == 2
    assert punteggi_catturati == [{1: (41,), 2: (36,)}, {1: (37,), 2: (42,)}]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "gara_id,punto_proiezione",
    [
        (
            1,
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=1)
            ),
        ),
        (
            2,
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=2)
            ),
        ),
    ],
)
async def test_classifica_rifiuta_contesto_di_gara_o_punto_differente(
    gara_id: int,
    punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> None:
    """Una proiezione condivisa non può appartenere a un altro punto."""
    punto = mersenne_backend.persistenza.punto_gara.PuntoGara(
        sequenza=2, tempo=dt.timedelta(seconds=1)
    )
    dati = mersenne_backend.persistenza.punteggio.DatiPunteggioProiettati(
        gara_id=2,
        punto_proiezione=punto,
        dati=typing.cast(
            "mersenne_backend.persistenza.punteggio.DatiContributiProiettati",
            object(),
        ),
        contatori={},
    )
    with pytest.raises(ValueError, match="non corrisponde"):
        await (
            mersenne_backend.persistenza.punteggio.calcola_dati_classifica_squadre_gara
        )(gara_id, punto_proiezione, dati)


@pytest.mark.anyio
async def test_eliminazione_problema_esclude_i_contributi_successivi(
    database: None,
) -> None:
    """L'eliminazione esclude i contributi, conservando il punto storico."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="admin-eliminazione-calcoli", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    problema_eliminato = (
        await mersenne_backend.persistenza.problema.Problema.create(
            gara=gara, num=1, nome="Eliminato", risposta_corretta=42
        )
    )
    problema_attivo = (
        await mersenne_backend.persistenza.problema.Problema.create(
            gara=gara, num=2, nome="Attivo", risposta_corretta=43
        )
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
        sequenza=1,
    )
    await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        squadra=squadra,
        problema=problema_eliminato,
        inseritore=utente,
        risposta_consegnata=42,
        sequenza=2,
        tempo_gara_millisecondi=1_000,
    )
    await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        squadra=squadra,
        problema=problema_attivo,
        inseritore=utente,
        risposta_consegnata=43,
        sequenza=3,
        tempo_gara_millisecondi=2_000,
    )
    await (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        id=10,
        gara=gara,
        problema=problema_eliminato,
        inseritore=utente,
        tipo=(
            mersenne_backend.dominio.problema.TipoOperazioneRevisioneProblema.ELIMINAZIONE
        ),
        sequenza=4,
        revisione_precedente_tipo=None,
        revisione_precedente_id=None,
    )
    punto_historico = mersenne_backend.persistenza.punto_gara.PuntoGara(
        sequenza=3, tempo=dt.timedelta(seconds=2)
    )
    punto_corrente = mersenne_backend.persistenza.punto_gara.PuntoGara(
        sequenza=4, tempo=dt.timedelta(seconds=2)
    )
    problemi_storici = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara.id, punto_proiezione=punto_historico
        )
    )
    problemi_correnti = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara.id, punto_proiezione=punto_corrente
        )
    )
    dati_storici = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi
    )(gara.id, problemi_storici, punto_historico)
    dati_correnti = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi
    )(gara.id, problemi_correnti, punto_corrente)
    assert set(dati_storici) == {problema_eliminato.id, problema_attivo.id}
    assert set(dati_correnti) == {problema_attivo.id}
    assert dati_storici[problema_eliminato.id].contatori.risposte_corrette == 1
    assert dati_correnti[problema_attivo.id].contatori.risposte_corrette == 1


@pytest.mark.anyio
async def test_eliminazione_squadra_ricalcola_contatori_e_classifica(
    database: None,
) -> None:
    """Una squadra eliminata non altera più contatori e classifica correnti."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="admin-eliminazione-squadra", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara eliminazione squadra",
        intervallo_incremento_punti_problema_secondi=1,
        incremento_punti_problema_per_intervallo=1,
    )
    squadre = [
        await mersenne_backend.persistenza.squadra.Squadra.create(
            gara=gara, num=num, nome=f"Squadra {num}"
        )
        for num in (1, 2, 3)
    ]
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=42
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
        sequenza=1,
    )
    consegne = (
        (squadre[0], 41, 2, 1_000),
        (squadre[0], 42, 3, 2_000),
        (squadre[1], 42, 4, 3_000),
        (squadre[2], 42, 5, 4_000),
    )
    for squadra, risposta, sequenza, millisecondi in consegne:
        await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
            avvenuto_il=dt.datetime.now(dt.UTC),
            gara=gara,
            squadra=squadra,
            problema=problema,
            inseritore=utente,
            risposta_consegnata=risposta,
            sequenza=sequenza,
            tempo_gara_millisecondi=millisecondi,
        )
    await (
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        id=20,
        gara=gara,
        squadra=squadre[0],
        amministratore=utente,
        tipo=(
            mersenne_backend.dominio.squadra.TipoOperazioneRevisioneSquadra.ELIMINAZIONE
        ),
        sequenza=6,
        revisione_precedente_tipo=None,
        revisione_precedente_id=None,
    )
    punto_storico = mersenne_backend.persistenza.punto_gara.PuntoGara(
        sequenza=5, tempo=dt.timedelta(seconds=4)
    )
    punto_corrente = mersenne_backend.persistenza.punto_gara.PuntoGara(
        sequenza=6, tempo=dt.timedelta(seconds=4)
    )
    problemi = [
        await mersenne_backend.persistenza.problema.proietta_problema(
            problema, punto_proiezione=punto_storico
        )
    ]
    dati_storici = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi
    )(gara.id, problemi, punto_storico)
    problemi_correnti = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara.id, punto_proiezione=punto_corrente
        )
    )
    dati_correnti = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi
    )(gara.id, problemi_correnti, punto_corrente)
    storico = dati_storici[problema.id]
    corrente = dati_correnti[problema.id]
    assert storico.contatori.risposte_errate_che_aumentano_valore == 1
    assert corrente.contatori.risposte_errate_che_aumentano_valore == 0
    assert storico.contributi_valore.crescita_punti_per_tempo == 3
    assert storico.contributi_valore.incremento_punti_per_risposte_errate == 2
    assert storico.valore_problema == 25
    assert corrente.contributi_valore.crescita_punti_per_tempo == 4
    assert corrente.contributi_valore.incremento_punti_per_risposte_errate == 0
    assert corrente.valore_problema == 24
    classifica_storica = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id, punto_storico
        )
    )
    assert [squadra_id for squadra_id, _ in classifica_storica] == [
        squadre[0].id,
        squadre[1].id,
        squadre[2].id,
    ]
    assert [
        contributi.bonus_punti_per_ordine_risposte_corrette
        for _, contributi in classifica_storica
    ] == [20, 15, 10]
    assert [
        contributi.punteggio_totale for _, contributi in classifica_storica
    ] == [95, 90, 75]
    classifica = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id, punto_corrente
        )
    )
    assert [squadra_id for squadra_id, _ in classifica] == [
        squadre[1].id,
        squadre[2].id,
    ]
    assert [
        contributi.bonus_punti_per_ordine_risposte_corrette
        for _, contributi in classifica
    ] == [20, 15]
    assert [contributi.punteggio_totale for _, contributi in classifica] == [
        104,
        89,
    ]
    assert all(
        contributi.penalita_punti_per_risposte_errate == 0
        for _, contributi in classifica
    )


@pytest.mark.anyio
async def test_eliminazioni_escludono_jolly_bonus_e_ricalcolano_superbonus(
    database: None,
) -> None:
    """Le risorse eliminate non contribuiscono al punteggio corrente."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="admin-eliminazioni-collegate", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara contributi collegati"
    )
    squadre = [
        await mersenne_backend.persistenza.squadra.Squadra.create(
            gara=gara, num=num, nome=f"Squadra {num}"
        )
        for num in (1, 2)
    ]
    problemi = [
        await mersenne_backend.persistenza.problema.Problema.create(
            gara=gara,
            num=num,
            nome=f"Problema {num}",
            risposta_corretta=42 + num,
        )
        for num in (1, 2)
    ]
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
        sequenza=1,
    )
    await mersenne_backend.persistenza.jolly.Jolly.crea_importato(
        avvenuto_il=dt.datetime.now(dt.UTC),
        id=30,
        gara=gara,
        squadra=squadre[1],
        problema_id=problemi[0].id,
        inseritore=utente,
        tempo_gara_millisecondi=1_000,
        sequenza=2,
    )
    sequenza = 3
    for squadra, problema in (
        (squadre[1], problemi[0]),
        (squadre[1], problemi[1]),
        (squadre[0], problemi[0]),
        (squadre[0], problemi[1]),
    ):
        await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
            avvenuto_il=dt.datetime.now(dt.UTC),
            gara=gara,
            squadra=squadra,
            problema=problema,
            inseritore=utente,
            risposta_consegnata=problema.risposta_corretta,
            sequenza=sequenza,
            tempo_gara_millisecondi=sequenza * 1_000,
        )
        sequenza += 1
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
        sequenza=sequenza,
    )
    sequenza += 1
    await (
        mersenne_backend.persistenza.bonus_manuale.BonusManuale.crea_importato(
            avvenuto_il=dt.datetime.now(dt.UTC),
            id=30,
            gara=gara,
            squadra=squadre[1],
            inseritore=utente,
            punti=25,
            sequenza=sequenza,
            tempo_gara_millisecondi=5_000,
        )
    )
    sequenza += 1
    await (
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        id=31,
        gara=gara,
        squadra=squadre[1],
        amministratore=utente,
        tipo=(
            mersenne_backend.dominio.squadra.TipoOperazioneRevisioneSquadra.ELIMINAZIONE
        ),
        sequenza=sequenza,
        revisione_precedente_tipo=None,
        revisione_precedente_id=None,
    )
    sequenza += 1
    await (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema.crea_importato
    )(
        avvenuto_il=dt.datetime.now(dt.UTC),
        id=32,
        gara=gara,
        problema=problemi[1],
        inseritore=utente,
        tipo=(
            mersenne_backend.dominio.problema.TipoOperazioneRevisioneProblema.ELIMINAZIONE
        ),
        sequenza=sequenza,
        revisione_precedente_tipo=None,
        revisione_precedente_id=None,
    )
    punto_storico = mersenne_backend.persistenza.punto_gara.PuntoGara(
        sequenza=8, tempo=dt.timedelta(seconds=6)
    )
    punto_corrente = mersenne_backend.persistenza.punto_gara.PuntoGara(
        sequenza=sequenza, tempo=dt.timedelta(seconds=6)
    )
    storico = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id, punto_storico
        )
    )
    corrente = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id, punto_corrente
        )
    )
    storico_per_id = dict(storico)
    corrente_per_id = dict(corrente)
    assert storico_per_id[squadre[1].id].bonus_manuali == 25
    problemi_storici = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara.id, punto_proiezione=punto_storico
        )
    )
    contributi_storici = await (
        mersenne_backend.persistenza.punteggio.contributi_squadre_problemi
    )(gara.id, problemi_storici, punto_storico)
    assert contributi_storici[problemi[0].id][squadre[1].id].jolly_utilizzato
    assert (
        contributi_storici[problemi[0].id][squadre[1].id].punti_problema == 40
    )
    assert (
        storico_per_id[squadre[0].id].bonus_punti_per_soluzione_completa == 40
    )
    assert list(corrente_per_id) == [squadre[0].id]
    assert (
        corrente_per_id[squadre[0].id].bonus_punti_per_soluzione_completa == 50
    )
    assert corrente_per_id[squadre[0].id].bonus_manuali == 0
    assert corrente_per_id[squadre[0].id].punteggio_totale == 100


@pytest.mark.anyio
async def test_contatori_possono_essere_calcolati_a_una_sequenza_storica(
    database: None,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
) -> None:
    """I contatori storici usano la configurazione e gli eventi del limite."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara",
        intervallo_incremento_punti_problema_secondi=11,
        incremento_punti_problema_per_intervallo=3,
    )
    await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=42
    )
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
        avvenuto_il=inizio + dt.timedelta(seconds=33),
        sequenza=2,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=2)
        )
    )

    dati = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi
    )(
        gara.id,
        [
            await mersenne_backend.persistenza.problema.proietta_problema(
                problema, punto_proiezione=punto_proiezione
            )
        ],
        punto_proiezione=punto_proiezione,
    )

    assert dati[problema.id].contatori.risposte_corrette == 0
    assert dati[problema.id].contributi_valore.crescita_punti_per_tempo == 9


@pytest.mark.anyio
async def test_classifica_include_lo_scatto_al_tempo_della_soluzione(
    database: None,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
) -> None:
    """La classifica include lo scatto simultaneo e blocca quelli successivi."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-scatti-simultanei", hash_password="hash"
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
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
    )
    for sequenza, squadra, secondi in zip(
        (2, 3), squadre, (60, 61), strict=True
    ):
        await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
            avvenuto_il=dt.datetime.now(dt.UTC),
            gara=gara,
            squadra=squadra,
            problema=problema,
            inseritore=utente,
            risposta_consegnata=42,
            sequenza=sequenza,
            tempo_gara_millisecondi=secondi * 1000,
        )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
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
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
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
        gara=gara, num=1, nome="Squadra uno"
    )
    squadra_due = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=2, nome="Squadra due"
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=42
    )
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
    )
    await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        squadra=squadra_uno,
        problema=problema,
        inseritore=utente,
        risposta_consegnata=42,
        sequenza=2,
        tempo_gara_millisecondi=11_000,
    )
    await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        squadra=squadra_due,
        problema=problema,
        inseritore=utente,
        risposta_consegnata=42,
        sequenza=3,
        tempo_gara_millisecondi=15_000,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
        avvenuto_il=inizio + dt.timedelta(seconds=40),
        sequenza=4,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=4)
        )
    )

    dati = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi
    )(
        gara.id,
        [
            await mersenne_backend.persistenza.problema.proietta_problema(
                problema, punto_proiezione=punto_proiezione
            )
        ],
        punto_proiezione=punto_proiezione,
    )

    assert dati[problema.id].contributi_valore.crescita_punti_per_tempo == 3


@pytest.mark.anyio
async def test_contatori_usano_la_revisione_temporale_retroattiva(
    database: None,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
) -> None:
    """La revisione temporale ricalcola gli scatti dall'inizio."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-revisione-tempo", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    await mersenne_backend.persistenza.gara.RevisioneGara.registra(
        gara=gara,
        inseritore=utente,
        intervallo_incremento_punti_problema_secondi=11,
        incremento_punti_problema_per_intervallo=3,
        campi_modificati=[
            "intervallo_incremento_punti_problema_secondi",
            "incremento_punti_problema_per_intervallo",
        ],
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=42
    )
    inizio = dt.datetime.now(dt.UTC) - dt.timedelta(seconds=33)
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
    )
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
        avvenuto_il=inizio + dt.timedelta(seconds=33),
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=3)
        )
    )

    dati = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi
    )(
        gara.id,
        [
            await mersenne_backend.persistenza.problema.proietta_problema(
                problema, punto_proiezione=punto_proiezione
            )
        ],
        punto_proiezione=punto_proiezione,
    )

    assert dati[problema.id].contributi_valore.crescita_punti_per_tempo == 9


@pytest.mark.anyio
async def test_classifica_usa_numero_squadra_se_i_criteri_mancano(
    database: None, monkeypatch: pytest.MonkeyPatch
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
        gara=gara, num=1, nome="Squadra"
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
        sequenza=1,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara()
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
        nome_utente="amministratore-valore-classifica", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara valore corrente",
        intervallo_incremento_punti_problema_secondi=10,
        incremento_punti_problema_per_intervallo=2,
    )
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=42
    )
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
        gara=gara,
        squadra=squadra,
        problema=problema,
        inseritore=utente,
        risposta_consegnata=42,
        avvenuto_il=inizio + dt.timedelta(seconds=10),
        sequenza=2,
        tempo_gara_millisecondi=10_000,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
        avvenuto_il=inizio + dt.timedelta(seconds=30),
        sequenza=3,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=3)
        )
    )

    punto_prima_della_fine = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=2)
        )
    )
    classifica_prima_della_fine = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id, punto_proiezione=punto_prima_della_fine
        )
    )

    assert classifica_prima_della_fine[0][1].punti_problemi == 22

    classifica = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id, punto_proiezione=punto_proiezione
        )
    )

    assert classifica[0][1].punti_problemi == 26

    problemi_effettivi = [
        await mersenne_backend.persistenza.problema.proietta_problema(
            problema, punto_proiezione=punto_proiezione
        )
    ]
    dati_contatori = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi
    )(gara.id, problemi_effettivi, punto_proiezione)
    assert (
        dati_contatori[problema.id]
        .contributi_squadre[squadra.id]
        .punti_problema
        == 26
    )

    punto_proiezione_per_tempo = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                tempo=dt.timedelta(seconds=30)
            ),
        )
    )
    classifica_per_tempo = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id, punto_proiezione=punto_proiezione_per_tempo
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
        nome_utente="amministratore-errori-classifica", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara errori classifica",
        incremento_punti_problema_per_risposta_errata=3,
        intervallo_incremento_punti_problema_secondi=10,
        incremento_punti_problema_per_intervallo=2,
    )
    squadra_uno = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra uno"
    )
    squadra_due = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=2, nome="Squadra due"
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=42
    )
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
        gara=gara,
        squadra=squadra_due,
        problema=problema,
        inseritore=utente,
        risposta_consegnata=0,
        avvenuto_il=inizio + dt.timedelta(seconds=5),
        sequenza=2,
        tempo_gara_millisecondi=5_000,
    )
    await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
        gara=gara,
        squadra=squadra_uno,
        problema=problema,
        inseritore=utente,
        risposta_consegnata=42,
        avvenuto_il=inizio + dt.timedelta(seconds=6),
        sequenza=3,
        tempo_gara_millisecondi=6_000,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
        avvenuto_il=inizio + dt.timedelta(seconds=30),
        sequenza=4,
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=4)
        )
    )

    classifica = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id, punto_proiezione=punto_proiezione
        )
    )

    contributi_per_squadra = dict(classifica)
    assert contributi_per_squadra[squadra_uno.id].punti_problemi == 29

    problema_effettivo = (
        await mersenne_backend.persistenza.problema.proietta_problema(
            problema, punto_proiezione=punto_proiezione
        )
    )
    dati_contatori = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi
    )(gara.id, [problema_effettivo], punto_proiezione)
    assert (
        dati_contatori[problema.id]
        .contributi_squadre[squadra_uno.id]
        .punti_problema
        == 29
    )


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
        gara=gara, num=1, nome="Squadra"
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=42
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara()
        )
    )
    problema_proiettato = (
        await mersenne_backend.persistenza.problema.proietta_problema(
            problema, punto_proiezione=punto_proiezione
        )
    )
    dati = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_contatori_problemi(
            gara.id, [problema_proiettato], punto_proiezione
        )
    )
    classifica = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id, punto_proiezione
        )
    )

    assert dati[problema.id].valore_problema == problema.valore_iniziale
    assert classifica[0][1].punti_iniziali == 10
    assert classifica[0][1].punti_problemi == 0


@pytest.mark.anyio
async def test_contributi_ignorano_jolly_di_un_altro_problema(
    database: None,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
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
    altro_problema = (
        await mersenne_backend.persistenza.problema.Problema.create(
            gara=gara, num=2, nome="Altro problema", risposta_corretta=43
        )
    )
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
    )
    await crea_evento_sintetico(
        mersenne_backend.persistenza.jolly.Jolly,
        gara=gara,
        squadra=squadra,
        problema_id=altro_problema.id,
        inseritore=utente,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, 1, tzinfo=dt.UTC),
        tempo_gara_millisecondi=1_000,
    )
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
    )
    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara()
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


@pytest.mark.anyio
async def test_revisione_jolly_trasferisce_l_effetto_tra_problemi(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una revisione del jolly sposta il moltiplicatore nel replay."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-jolly-revisione", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara jolly revisionato",
        criteri_spareggio=["punteggio_jolly"],
        durata_crescita_secondi=0,
        incremento_punti_problema_per_intervallo=0,
        incremento_punti_problema_per_risposta_errata=0,
    )
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    problema_a = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara,
        num=1,
        nome="Problema A",
        risposta_corretta=41,
        valore_iniziale=10,
    )
    problema_b = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara,
        num=2,
        nome="Problema B",
        risposta_corretta=42,
        valore_iniziale=30,
    )
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    jolly = await mersenne_backend.persistenza.jolly.Jolly.crea_importato(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        squadra=squadra,
        problema_id=problema_a.id,
        inseritore=utente,
        tempo_gara_millisecondi=1_000,
        sequenza=2,
    )
    consegna_a = (
        await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
            avvenuto_il=dt.datetime.now(dt.UTC),
            gara=gara,
            squadra=squadra,
            problema=problema_a,
            inseritore=utente,
            risposta_consegnata=41,
            sequenza=3,
            tempo_gara_millisecondi=2_000,
        )
    )
    consegna_b = (
        await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
            avvenuto_il=dt.datetime.now(dt.UTC),
            gara=gara,
            squadra=squadra,
            problema=problema_b,
            inseritore=utente,
            risposta_consegnata=42,
            sequenza=4,
            tempo_gara_millisecondi=3_000,
        )
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
        amministratore_id=utente.id,
        avvenuto_il=inizio + dt.timedelta(seconds=4),
        sequenza=5,
    )
    revisione = (
        await mersenne_backend.persistenza.jolly.RevisioneJolly.crea_importato(
            avvenuto_il=dt.datetime.now(dt.UTC),
            gara=gara,
            jolly=jolly,
            inseritore=utente,
            tipo=mersenne_backend.persistenza.jolly.TipoRevisioneJolly.MODIFICA,
            problema_id=problema_b.id,
            tempo_gara_millisecondi=1_000,
            sequenza=6,
        )
    )

    punto_precedente = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=5)
        )
    )
    punto_successivo = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=revisione.sequenza
            ),
        )
    )
    problemi_precedenti = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara.id, punto_precedente
        )
    )
    problemi_successivi = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara.id, punto_successivo
        )
    )
    contributi_precedenti = await (
        mersenne_backend.persistenza.punteggio.contributi_squadre_problemi(
            gara.id, problemi_precedenti, punto_precedente
        )
    )
    contributi_successivi = await (
        mersenne_backend.persistenza.punteggio.contributi_squadre_problemi(
            gara.id, problemi_successivi, punto_successivo
        )
    )
    problema_precedente_a = [
        problema
        for problema in problemi_precedenti
        if problema.id == problema_a.id
    ]
    problema_successivo_a = [
        problema
        for problema in problemi_successivi
        if problema.id == problema_a.id
    ]
    dati_precedenti_solo_a = (
        await mersenne_backend.persistenza.punteggio.proietta_dati_contributi(
            gara.id, problema_precedente_a, punto_precedente
        )
    )
    dati_successivi_solo_a = (
        await mersenne_backend.persistenza.punteggio.proietta_dati_contributi(
            gara.id, problema_successivo_a, punto_successivo
        )
    )
    assert tuple(
        problema.id for problema in dati_precedenti_solo_a.problemi
    ) == (problema_a.id,)
    assert tuple(
        consegna.id for consegna in dati_precedenti_solo_a.consegne
    ) == (consegna_a.id,)
    assert tuple(
        scelta.id for scelta in dati_precedenti_solo_a.jolly_registrati
    ) == (jolly.id,)
    assert tuple(scelta.id for scelta in dati_precedenti_solo_a.jolly) == (
        jolly.id,
    )
    assert tuple(
        problema.id for problema in dati_successivi_solo_a.problemi
    ) == (problema_a.id,)
    assert tuple(
        consegna.id for consegna in dati_successivi_solo_a.consegne
    ) == (consegna_a.id,)
    assert dati_successivi_solo_a.jolly_registrati == ()
    assert dati_successivi_solo_a.jolly == ()
    contributi_precedenti_solo_a = (
        mersenne_backend.persistenza.punteggio.calcola_contributi_squadre_problemi
    )(dati_precedenti_solo_a)
    contributi_successivi_solo_a = (
        mersenne_backend.persistenza.punteggio.calcola_contributi_squadre_problemi
    )(dati_successivi_solo_a)
    assert tuple(contributi_precedenti_solo_a) == (problema_a.id,)
    assert tuple(contributi_successivi_solo_a) == (problema_a.id,)
    assert (
        contributi_precedenti_solo_a[problema_a.id][squadra.id].punti_problema
        == 20
    )
    assert (
        contributi_successivi_solo_a[problema_a.id][squadra.id].punti_problema
        == 10
    )
    contatori_precedenti_solo_a = (
        mersenne_backend.persistenza.punteggio.calcola_dati_contatori_da_proiezione
    )(dati_precedenti_solo_a)
    contatori_successivi_solo_a = (
        mersenne_backend.persistenza.punteggio.calcola_dati_contatori_da_proiezione
    )(dati_successivi_solo_a)
    assert tuple(contatori_precedenti_solo_a) == (problema_a.id,)
    assert tuple(contatori_successivi_solo_a) == (problema_a.id,)
    assert (
        contatori_precedenti_solo_a[problema_a.id].contatori.risposte_corrette
        == 1
    )
    assert (
        contatori_successivi_solo_a[problema_a.id].contatori.risposte_corrette
        == 1
    )
    assert (
        squadra.id
        in contatori_precedenti_solo_a[problema_a.id].squadre_con_jolly
    )
    assert (
        squadra.id
        not in contatori_successivi_solo_a[problema_a.id].squadre_con_jolly
    )
    assert dati_precedenti_solo_a.consegne[0].corretta is True
    assert dati_precedenti_solo_a.jolly[0].problema_id == problema_a.id
    assert contributi_precedenti[problema_a.id][squadra.id].punti_problema == 20
    assert contributi_successivi[problema_a.id][squadra.id].punti_problema == 10
    punteggi_jolly_per_proiezione: list[dict[int, int]] = []
    chiamate_superbonus = 0
    # alias-riferimento-qualificato-consentito
    calcola_superbonus = mersenne_backend.dominio.punteggio.calcola_bonus_per_soluzione_completa_squadre  # noqa: E501

    def cattura_superbonus(
        configurazione: mersenne_backend.dominio.gara.Gara,
        consegne_per_problema: typing.Mapping[
            int, typing.Iterable[mersenne_backend.dominio.consegna.Consegna]
        ],
        squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
    ) -> dict[int, int]:
        nonlocal chiamate_superbonus
        chiamate_superbonus += 1
        return calcola_superbonus(
            configurazione, consegne_per_problema, squadre
        )

    monkeypatch.setattr(
        mersenne_backend.dominio.punteggio,
        "calcola_bonus_per_soluzione_completa_squadre",
        cattura_superbonus,
    )
    # alias-riferimento-qualificato-consentito
    ordina_classifica = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi
    )

    def cattura_punteggio_jolly(
        gara_id: int,
        contributi_per_squadra: dict[
            int, mersenne_backend.dominio.punteggio.ContributiSquadraGara
        ],
        dati_spareggio_per_squadra: typing.Mapping[
            int, mersenne_backend.dominio.punteggio.DatiSpareggioSquadra
        ],
        criteri_spareggio: tuple[str, ...],
    ) -> list[
        tuple[int, mersenne_backend.dominio.punteggio.ContributiSquadraGara]
    ]:
        punteggi_jolly_per_proiezione.append(
            {
                squadra_id: dato.punteggio_jolly
                for squadra_id, dato in dati_spareggio_per_squadra.items()
            }
        )
        return ordina_classifica(
            gara_id,
            contributi_per_squadra,
            dati_spareggio_per_squadra,
            criteri_spareggio,
        )

    monkeypatch.setattr(
        mersenne_backend.dominio.punteggio,
        "ordina_classifica_con_spareggi",
        cattura_punteggio_jolly,
    )
    classifica_precedente = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id, punto_precedente
        )
    )
    classifica_successiva = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id, punto_successivo
        )
    )

    contributo_precedente_a = contributi_precedenti[problema_a.id][squadra.id]
    contributo_precedente_b = contributi_precedenti[problema_b.id][squadra.id]
    contributo_successivo_a = contributi_successivi[problema_a.id][squadra.id]
    contributo_successivo_b = contributi_successivi[problema_b.id][squadra.id]
    assert contributo_precedente_a.punti_problema == 20
    assert contributo_precedente_b.punti_problema == 30
    assert contributo_successivo_a.punti_problema == 10
    assert contributo_successivo_b.punti_problema == 60
    assert punteggi_jolly_per_proiezione[0][squadra.id] == 60
    assert punteggi_jolly_per_proiezione[1][squadra.id] == 100
    assert classifica_precedente[0][1].punteggio_totale == 180
    assert classifica_successiva[0][1].punteggio_totale == 200
    assert classifica_precedente[0][0] == squadra.id
    assert classifica_successiva[0][0] == squadra.id
    assert chiamate_superbonus == 2
    jolly_originario = await mersenne_backend.persistenza.jolly.Jolly.get(
        id=jolly.id
    )
    consegna_a = await mersenne_backend.persistenza.consegna.Consegna.get(
        id=consegna_a.id
    )
    consegna_b = await mersenne_backend.persistenza.consegna.Consegna.get(
        id=consegna_b.id
    )
    assert jolly_originario.problema_id == problema_a.id
    assert consegna_a.risposta_consegnata == 41
    assert consegna_b.risposta_consegnata == 42


@pytest.mark.anyio
async def test_jolly_dinamico_eredita_il_moltiplicatore_della_soluzione(
    database: None,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
) -> None:
    """La crescita segue la prima soluzione effettiva di ciascuna squadra."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="admin-jolly-dinamico", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Jolly dinamico persistente",
        durata_crescita_secondi=120,
        intervallo_incremento_punti_problema_secondi=60,
        incremento_punti_problema_per_intervallo=5,
        blocco_incremento_punti_problema_dopo_soluzioni_corrette=None,
        incremento_punti_problema_per_risposta_errata=0,
    )
    squadra_a, squadra_b = [
        await mersenne_backend.persistenza.squadra.Squadra.create(
            gara=gara, num=num, nome=f"Squadra {num}"
        )
        for num in (1, 2)
    ]
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara,
        num=1,
        nome="Problema",
        risposta_corretta=42,
        valore_iniziale=20,
    )
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await crea_evento_sintetico(
        mersenne_backend.persistenza.jolly.Jolly,
        gara=gara,
        squadra=squadra_a,
        problema_id=problema.id,
        inseritore=utente,
        avvenuto_il=inizio,
        tempo_gara_millisecondi=0,
    )
    await crea_evento_sintetico(
        mersenne_backend.persistenza.consegna.Consegna,
        gara=gara,
        squadra=squadra_b,
        problema=problema,
        inseritore=utente,
        risposta_consegnata=42,
        avvenuto_il=inizio,
        tempo_gara_millisecondi=0,
    )
    await crea_evento_sintetico(
        mersenne_backend.persistenza.consegna.Consegna,
        gara=gara,
        squadra=squadra_a,
        problema=problema,
        inseritore=utente,
        risposta_consegnata=42,
        avvenuto_il=inizio + dt.timedelta(seconds=1),
        tempo_gara_millisecondi=1_000,
    )
    await crea_evento_sintetico(
        mersenne_backend.persistenza.jolly.Jolly,
        gara=gara,
        squadra=squadra_b,
        problema_id=problema.id,
        inseritore=utente,
        avvenuto_il=inizio + dt.timedelta(seconds=1),
        tempo_gara_millisecondi=1_000,
    )
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
        avvenuto_il=inizio + dt.timedelta(seconds=1),
    )

    contributi_per_tempo = []
    for secondi in (1, 60, 120):
        punto = mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=6, tempo=dt.timedelta(seconds=secondi)
        )
        problema_proiettato = await (
            mersenne_backend.persistenza.problema.proietta_problema(
                problema, punto_proiezione=punto
            )
        )
        contributi = await (
            mersenne_backend.persistenza.punteggio.contributi_squadre_problemi
        )(gara.id, [problema_proiettato], punto)
        contributi_per_tempo.append(contributi[problema.id])

    assert [
        contributi[squadra_a.id].punti_problema
        for contributi in contributi_per_tempo
    ] == [40, 50, 60]
    assert [
        contributi[squadra_b.id].punti_problema
        for contributi in contributi_per_tempo
    ] == [20, 25, 30]
    assert all(
        contributi[squadra_a.id].jolly_utilizzato
        for contributi in contributi_per_tempo
    )
    assert all(
        not contributi[squadra_b.id].jolly_utilizzato
        for contributi in contributi_per_tempo
    )
    assert [
        contributi[squadra_a.id].punteggio_jolly
        for contributi in contributi_per_tempo
    ] == [
        contributi[squadra_a.id].punti_problema
        + contributi[squadra_a.id].bonus_punti_per_ordine_risposte_corrette
        for contributi in contributi_per_tempo
    ]
    assert [
        contributi[squadra_b.id].punteggio_jolly
        for contributi in contributi_per_tempo
    ] == [0, 0, 0]


@pytest.mark.parametrize(
    (
        "problema_jolly_num",
        "numeri_problemi_con_consegna",
        "punteggio_jolly_atteso",
    ),
    ((2, (2, 3), 80), (3, (3,), 100), (2, (3,), 0)),
)
@pytest.mark.anyio
async def test_classifica_associa_il_punteggio_jolly_al_problema_corretto(
    database: None,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
    monkeypatch: pytest.MonkeyPatch,
    problema_jolly_num: int,
    numeri_problemi_con_consegna: tuple[int, ...],
    punteggio_jolly_atteso: int,
) -> None:
    """Il punteggio jolly usa l'identificativo del problema scelto."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-jolly-problema", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara jolly problema",
        criteri_spareggio=["punteggio_jolly"],
        durata_crescita_secondi=0,
        incremento_punti_problema_per_intervallo=0,
        incremento_punti_problema_per_risposta_errata=0,
    )
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    problemi = [
        await mersenne_backend.persistenza.problema.Problema.create(
            gara=gara,
            num=num,
            nome=f"Problema {num}",
            risposta_corretta=40 + num,
            valore_iniziale=10 * num,
        )
        for num in (1, 2, 3)
    ]
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    jolly = typing.cast(
        "mersenne_backend.persistenza.jolly.Jolly",
        await crea_evento_sintetico(
            mersenne_backend.persistenza.jolly.Jolly,
            gara=gara,
            squadra=squadra,
            problema_id=problemi[problema_jolly_num - 1].id,
            inseritore=utente,
            avvenuto_il=inizio + dt.timedelta(seconds=1),
            tempo_gara_millisecondi=1_000,
        ),
    )
    for sequenza, numero_problema in enumerate(
        numeri_problemi_con_consegna, start=3
    ):
        problema = problemi[numero_problema - 1]
        await crea_evento_sintetico(
            mersenne_backend.persistenza.consegna.Consegna,
            gara=gara,
            squadra=squadra,
            problema=problema,
            inseritore=utente,
            risposta_consegnata=problema.risposta_corretta,
            avvenuto_il=inizio + dt.timedelta(seconds=sequenza),
            tempo_gara_millisecondi=sequenza * 1_000,
        )
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
        amministratore_id=utente.id,
        avvenuto_il=inizio + dt.timedelta(seconds=5),
    )
    punto_pre_chiusura = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=3)
        )
    )
    sequenza_finale = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara.id
        )
    ).ultima
    punto = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara.id,
        mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=sequenza_finale),
    )
    punteggi_jolly_per_proiezione: list[dict[int, int]] = []
    # alias-riferimento-qualificato-consentito
    ordina_classifica = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi
    )

    def cattura_punteggio_jolly(
        gara_id: int,
        contributi_per_squadra: dict[
            int, mersenne_backend.dominio.punteggio.ContributiSquadraGara
        ],
        dati_spareggio_per_squadra: typing.Mapping[
            int, mersenne_backend.dominio.punteggio.DatiSpareggioSquadra
        ],
        criteri_spareggio: tuple[str, ...],
    ) -> list[
        tuple[int, mersenne_backend.dominio.punteggio.ContributiSquadraGara]
    ]:
        punteggi_jolly_per_proiezione.append(
            {
                squadra_id: dato.punteggio_jolly
                for squadra_id, dato in dati_spareggio_per_squadra.items()
            }
        )
        return ordina_classifica(
            gara_id,
            contributi_per_squadra,
            dati_spareggio_per_squadra,
            criteri_spareggio,
        )

    monkeypatch.setattr(
        mersenne_backend.dominio.punteggio,
        "ordina_classifica_con_spareggi",
        cattura_punteggio_jolly,
    )
    await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
        gara.id, punto_pre_chiusura
    )
    await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
        gara.id, punto
    )

    assert jolly.problema_id == problemi[problema_jolly_num - 1].id
    assert punteggi_jolly_per_proiezione[0][squadra.id] == 0
    assert punteggi_jolly_per_proiezione[1][squadra.id] == (
        punteggio_jolly_atteso
    )


@pytest.mark.anyio
async def test_classifica_riporta_zero_per_i_problemi_senza_contributi(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La tupla dei punteggi contiene zero per ogni problema non tentato."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-punteggi-problemi", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara punteggi problemi",
        durata_crescita_secondi=0,
        incremento_punti_problema_per_intervallo=0,
        incremento_punti_problema_per_risposta_errata=0,
    )
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    problemi = [
        await mersenne_backend.persistenza.problema.Problema.create(
            gara=gara,
            num=num,
            nome=f"Problema {num}",
            risposta_corretta=40 + num,
            valore_iniziale=0,
        )
        for num in (1, 2, 3)
    ]
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        squadra=squadra,
        problema=problemi[1],
        inseritore=utente,
        risposta_consegnata=problemi[1].risposta_corretta,
        sequenza=2,
        tempo_gara_millisecondi=1_000,
    )
    punto = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=2)
    )
    punteggi_problemi: dict[int, tuple[int, ...]] = {}
    # alias-riferimento-qualificato-consentito
    ordina_classifica = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi
    )

    def cattura_punteggi_problemi(
        gara_id: int,
        contributi_per_squadra: dict[
            int, mersenne_backend.dominio.punteggio.ContributiSquadraGara
        ],
        dati_spareggio_per_squadra: typing.Mapping[
            int, mersenne_backend.dominio.punteggio.DatiSpareggioSquadra
        ],
        criteri_spareggio: tuple[str, ...],
    ) -> list[
        tuple[int, mersenne_backend.dominio.punteggio.ContributiSquadraGara]
    ]:
        punteggi_problemi.update(
            {
                squadra_id: dato.punteggi_problemi
                for squadra_id, dato in dati_spareggio_per_squadra.items()
            }
        )
        return ordina_classifica(
            gara_id,
            contributi_per_squadra,
            dati_spareggio_per_squadra,
            criteri_spareggio,
        )

    monkeypatch.setattr(
        mersenne_backend.dominio.punteggio,
        "ordina_classifica_con_spareggi",
        cattura_punteggi_problemi,
    )
    await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
        gara.id, punto
    )

    punteggi = punteggi_problemi[squadra.id]
    assert punteggi == (20, 0, 0)


@pytest.mark.anyio
async def test_classifica_conserva_i_contributi_negativi_nei_punteggi_problemi(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """I problemi non tentati valgono zero senza perdere contributi negativi."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-punteggi-negativi", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara punteggi negativi",
        durata_crescita_secondi=0,
        incremento_punti_problema_per_intervallo=0,
        incremento_punti_problema_per_risposta_errata=0,
        penalita_punti_squadra_per_risposta_errata=5,
    )
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    problemi = [
        await mersenne_backend.persistenza.problema.Problema.create(
            gara=gara,
            num=num,
            nome=f"Problema {num}",
            risposta_corretta=40 + num,
            valore_iniziale=0,
        )
        for num in (1, 2, 3)
    ]
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        squadra=squadra,
        problema=problemi[0],
        inseritore=utente,
        risposta_consegnata=problemi[0].risposta_corretta,
        sequenza=2,
        tempo_gara_millisecondi=1_000,
    )
    await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
        avvenuto_il=dt.datetime.now(dt.UTC),
        gara=gara,
        squadra=squadra,
        problema=problemi[2],
        inseritore=utente,
        risposta_consegnata=0,
        sequenza=3,
        tempo_gara_millisecondi=2_000,
    )
    punto = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=3)
    )
    punteggi_problemi: dict[int, tuple[int, ...]] = {}
    # alias-riferimento-qualificato-consentito
    ordina_classifica = (
        mersenne_backend.dominio.punteggio.ordina_classifica_con_spareggi
    )

    def cattura_punteggi_problemi(
        gara_id: int,
        contributi_per_squadra: dict[
            int, mersenne_backend.dominio.punteggio.ContributiSquadraGara
        ],
        dati_spareggio_per_squadra: typing.Mapping[
            int, mersenne_backend.dominio.punteggio.DatiSpareggioSquadra
        ],
        criteri_spareggio: tuple[str, ...],
    ) -> list[
        tuple[int, mersenne_backend.dominio.punteggio.ContributiSquadraGara]
    ]:
        punteggi_problemi.update(
            {
                squadra_id: dato.punteggi_problemi
                for squadra_id, dato in dati_spareggio_per_squadra.items()
            }
        )
        return ordina_classifica(
            gara_id,
            contributi_per_squadra,
            dati_spareggio_per_squadra,
            criteri_spareggio,
        )

    monkeypatch.setattr(
        mersenne_backend.dominio.punteggio,
        "ordina_classifica_con_spareggi",
        cattura_punteggi_problemi,
    )
    await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
        gara.id, punto
    )

    assert punteggi_problemi[squadra.id] == (20, 0, -5)
