# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica il tempo di gara derivato dalla persistenza."""

import datetime as dt

import pytest
import tortoise
import tortoise.backends.base.client
import tortoise.transactions

import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.tempo
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punteggio
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente


@pytest.mark.anyio
async def test_proiezione_rifiuta_sequenza_con_contatore_assente(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una coordinata sequenziale non è valida senza il contatore gara."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")

    class QueryContatoreAssente:
        def using_db(
            self, connessione: tortoise.backends.base.client.BaseDBAsyncClient
        ) -> QueryContatoreAssente:
            del connessione
            return self

        async def first(self) -> None:
            return None

    monkeypatch.setattr(
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara,
        "filter",
        lambda **_: QueryContatoreAssente(),
    )
    connessione = mersenne_backend.persistenza.gara.Gara._choose_db(True)
    with pytest.raises(RuntimeError, match=r"contatore.*assente"):
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=0),
            connessione=connessione,
        )


@pytest.mark.anyio
async def test_tempo_di_gara_derivato_dagli_stati_e_dalle_sospensioni(
    database: None,
) -> None:
    """Il tempo esclude la sospensione memorizzata nella cronologia."""
    del database
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara temporale"
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara_id=gara.id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara_id=gara.id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.SOSPENSIONE,
        avvenuto_il=inizio + dt.timedelta(minutes=10),
        sequenza=2,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara_id=gara.id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.RIPRESA,
        avvenuto_il=inizio + dt.timedelta(minutes=20),
        sequenza=3,
    )
    cronologia = await mersenne_backend.persistenza.tempo.cronologia_dominio(
        gara.id
    )

    assert mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        cronologia, inizio + dt.timedelta(minutes=30)
    ) == (dt.timedelta(minutes=20))


@pytest.mark.anyio
async def test_cronologia_rifiuta_ripresa_senza_sospensione(
    database: None,
) -> None:
    """Una ripresa senza sospensione precedente non è valida."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.RIPRESA,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
        sequenza=1,
    )

    with pytest.raises(ValueError, match="non corrisponde"):
        await mersenne_backend.persistenza.tempo.cronologia_dominio(gara.id)


@pytest.mark.anyio
async def test_cronologia_e_istante_rispettano_il_limite_di_sequenza(
    database: None,
) -> None:
    """La proiezione temporale considera gli stati precedenti al limite."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.SOSPENSIONE,
        avvenuto_il=inizio + dt.timedelta(minutes=5),
        sequenza=2,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
        avvenuto_il=inizio + dt.timedelta(minutes=10),
        sequenza=3,
    )

    cronologia = await mersenne_backend.persistenza.tempo.cronologia_dominio(
        gara.id, limite_sequenza=1
    )
    istante = await mersenne_backend.persistenza.tempo.istante_a_sequenza(
        gara.id, limite_sequenza=1
    )

    assert cronologia.inizio == inizio
    assert cronologia.sospensioni == ()
    assert cronologia.terminata is False
    assert istante == inizio
    assert (
        await mersenne_backend.persistenza.tempo.gara_terminata(
            gara.id, limite_sequenza=2
        )
        is False
    )
    assert (
        await mersenne_backend.persistenza.tempo.gara_terminata(
            gara.id, limite_sequenza=3
        )
        is True
    )


@pytest.mark.anyio
async def test_punto_gara_accetta_tempo_successivo_alla_sequenza(
    database: None,
) -> None:
    """Un punto può avanzare nel tempo senza consumare una sequenza."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )

    punto = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara.id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=1, tempo=dt.timedelta(seconds=1)
        ),
    )
    assert punto.sequenza == 1
    assert punto.tempo == dt.timedelta(seconds=1)


@pytest.mark.anyio
async def test_punto_gara_non_raggiunto_e_tempi_di_scambio_normalizzati(
    database: None,
) -> None:
    """I punti rispettano il contatore e la precisione temporale di scambio."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    punto_iniziale = await mersenne_backend.persistenza.tempo.punto_creazione(
        gara.id, mersenne_backend.persistenza.gara.Gara._choose_db(True)
    )
    assert punto_iniziale == (0, None)
    assert not await mersenne_backend.persistenza.tempo.gara_iniziata(gara.id)
    assert not await mersenne_backend.persistenza.tempo.gara_sospesa(gara.id)
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.SOSPENSIONE,
        avvenuto_il=inizio + dt.timedelta(seconds=10, microseconds=500),
        sequenza=2,
    )
    with pytest.raises(ValueError, match="non è stata raggiunta"):
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=3, tempo=None
            ),
        )
    punto_scambio = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_scambio(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=10)
            ),
        )
    )
    assert punto_scambio.tempo == dt.timedelta(seconds=10)
    assert await mersenne_backend.persistenza.tempo.gara_iniziata(gara.id)
    assert await mersenne_backend.persistenza.tempo.gara_sospesa(gara.id)
    assert await mersenne_backend.persistenza.tempo.punto_creazione(
        gara.id, mersenne_backend.persistenza.gara.Gara._choose_db(True)
    ) == (2, dt.timedelta(seconds=10))


@pytest.mark.anyio
async def test_punto_gara_rifiuta_sequenza_negativa() -> None:
    """Una sequenza negativa viene rifiutata prima di interrogare il DB."""
    with pytest.raises(ValueError, match="negativa"):
        mersenne_backend.persistenza.tempo._verifica_sequenza_non_negativa(-1)
    with pytest.raises(ValueError, match="negativa"):
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            1,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=-1, tempo=None
            ),
        )


@pytest.mark.anyio
async def test_punto_gara_rifiuta_tempo_pre_avvio_o_sequenza_successiva(
    database: None,
) -> None:
    """Rifiuta tempi non rappresentabili o già oltre un record successivo."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.SOSPENSIONE,
        avvenuto_il=inizio + dt.timedelta(seconds=5),
        sequenza=2,
    )
    with pytest.raises(ValueError, match="negativa"):
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=-1, tempo=None
            ),
        )
    with pytest.raises(ValueError, match="successiva"):
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta(seconds=6)
            ),
        )
    with pytest.raises(ValueError, match="rappresentabile"):
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=6)
            ),
        )

    gara_pre_avvio = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Pre-avvio"
    )
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="admin-temporale",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    await mersenne_backend.persistenza.gara.RevisioneGara.crea_importato(
        gara=gara_pre_avvio,
        inseritore=amministratore,
        campi_modificati=[],
        avvenuto_il=inizio + dt.timedelta(seconds=10),
        sequenza=1,
    )
    with pytest.raises(ValueError, match="non iniziata"):
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara_pre_avvio.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta(seconds=1)
            ),
        )
    with pytest.raises(ValueError, match="non iniziata"):
        await mersenne_backend.persistenza.tempo.risolvi_punto_scambio(
            gara_pre_avvio.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta()
            ),
        )


@pytest.mark.anyio
async def test_punto_gara_con_tempo_usa_connessione_transazionale(
    database: None,
) -> None:
    """La verifica di un record successivo usa la transazione corrente."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    async with tortoise.transactions.in_transaction() as connessione:
        await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
            using_db=connessione,
            gara=gara,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
            avvenuto_il=inizio,
            sequenza=1,
        )
        await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
            using_db=connessione,
            gara=gara,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.SOSPENSIONE,
            avvenuto_il=inizio + dt.timedelta(seconds=5),
            sequenza=2,
        )
        with pytest.raises(ValueError, match="successiva"):
            await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
                gara.id,
                mersenne_backend.dominio.punto_gara.PuntoGara(
                    sequenza=1, tempo=dt.timedelta(seconds=6)
                ),
                connessione=connessione,
            )


@pytest.mark.anyio
async def test_punto_corrente_conserva_sequenza_e_tempo(database: None) -> None:
    """Il punto corrente conserva l'ultimo evento e il tempo maturato."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(seconds=10),
        sequenza=1,
    )
    punto = await mersenne_backend.persistenza.tempo.risolvi_punto_corrente(
        gara.id
    )

    assert punto.sequenza == 1
    assert punto.tempo is not None
    assert punto.tempo >= dt.timedelta(seconds=9)


@pytest.mark.anyio
async def test_punto_corrente_conserva_sequenza_dopo_evento_amministrativo(
    database: None,
) -> None:
    """Il punto corrente combina il tempo effettivo e l'ultimo evento."""
    del database
    ora = dt.datetime.now(dt.UTC)
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=ora - dt.timedelta(seconds=90),
        sequenza=1,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.SOSPENSIONE,
        avvenuto_il=ora - dt.timedelta(seconds=30),
        sequenza=2,
    )

    durante_sospensione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara.id)
    )

    assert durante_sospensione.sequenza == 2
    assert durante_sospensione.tempo == dt.timedelta(seconds=60)

    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.RIPRESA,
        avvenuto_il=ora - dt.timedelta(seconds=20),
        sequenza=3,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
        avvenuto_il=ora - dt.timedelta(seconds=10),
        sequenza=4,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=(
            mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY
        ),
        avvenuto_il=ora - dt.timedelta(seconds=5),
        sequenza=5,
    )

    dopo_termine = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_corrente(gara.id)
    )

    assert dopo_termine.sequenza == 5
    assert dopo_termine.tempo is not None
    assert dopo_termine.tempo > dt.timedelta(seconds=70)
    cronologia = await mersenne_backend.persistenza.tempo.cronologia_dominio(
        gara.id
    )
    assert mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        cronologia, ora - dt.timedelta(seconds=10)
    ) == dt.timedelta(seconds=70)


@pytest.mark.anyio
async def test_punto_gara_per_tempo_usa_la_connessione_transazionale(
    database: None,
) -> None:
    """Il punto per tempo legge tutti i timestamp sulla transazione corrente."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    async with tortoise.transactions.in_transaction() as connessione:
        await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
            using_db=connessione,
            gara=gara,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
            avvenuto_il=inizio,
            sequenza=1,
        )
        punto = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(tempo=dt.timedelta()),
            connessione=connessione,
        )

    assert punto.sequenza == 1
    assert punto.tempo == dt.timedelta()


@pytest.mark.anyio
async def test_punto_gara_per_tempo_durante_sospensione_aperta(
    database: None,
) -> None:
    """Una richiesta durante la sospensione si ferma al suo inizio."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.SOSPENSIONE,
        avvenuto_il=inizio + dt.timedelta(minutes=10),
        sequenza=2,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=(
            mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY
        ),
        avvenuto_il=inizio + dt.timedelta(minutes=15),
        sequenza=3,
    )

    punto = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara.id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            tempo=dt.timedelta(minutes=10)
        ),
    )

    assert punto.sequenza == 2
    assert punto.tempo == dt.timedelta(minutes=10)

    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.RIPRESA,
        avvenuto_il=inizio + dt.timedelta(minutes=20),
        sequenza=4,
    )
    punto_ripresa = await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
        gara.id,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            tempo=dt.timedelta(minutes=10)
        ),
    )

    assert punto_ripresa.sequenza == 4
    assert punto_ripresa.tempo == dt.timedelta(minutes=10)


@pytest.mark.anyio
async def test_punto_gara_rifiuta_tempo_non_raggiunto_in_sospensione_aperta(
    database: None,
) -> None:
    """Non si materializza crescita temporale durante una sospensione aperta."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    inizio = dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC)
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.SOSPENSIONE,
        avvenuto_il=inizio + dt.timedelta(seconds=30),
        sequenza=2,
    )
    with pytest.raises(ValueError, match="non è rappresentabile"):
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                tempo=dt.timedelta(seconds=60)
            ),
        )


@pytest.mark.anyio
async def test_istante_a_sequenza_considera_i_timestamp_dei_record(
    database: None,
) -> None:
    """La proiezione considera anche il timestamp di un record persistente."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    inseritore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-timestamp", hash_password="hash"
    )
    await mersenne_backend.persistenza.gara.RevisioneGara.crea_importato(
        gara=gara,
        inseritore=inseritore,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
        sequenza=1,
    )

    istante = await mersenne_backend.persistenza.tempo.istante_a_sequenza(
        gara.id, limite_sequenza=1
    )

    assert istante is not None


def test_tempo_gara_della_consegna_conserva_i_millisecondi() -> None:
    """Il tempo persistito mantiene la precisione dei millisecondi."""
    consegna = mersenne_backend.persistenza.consegna.Consegna(
        tempo_gara_millisecondi=1234
    )

    assert consegna.tempo_gara == dt.timedelta(milliseconds=1234)


@pytest.mark.anyio
async def test_consegne_effettive_applicano_una_revisione(
    database: None,
) -> None:
    """Il caricamento applica la revisione e conserva il tempo modificato."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema", risposta_corretta=41
    )
    consegna = (
        await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
            gara=gara,
            squadra=squadra,
            problema=problema,
            inseritore=utente,
            risposta_consegnata=10,
            avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
            sequenza=1,
            tempo_gara_millisecondi=1_000,
        )
    )
    await (
        mersenne_backend.persistenza.consegna.RevisioneConsegna.crea_importato
    )(
        gara=gara,
        consegna=consegna,
        inseritore=utente,
        tipo=(
            mersenne_backend.persistenza.consegna.TipoRevisioneConsegna.MODIFICA
        ),
        risposta_consegnata=42,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, 1, tzinfo=dt.UTC),
        sequenza=2,
        tempo_gara_millisecondi=2_000,
    )
    await (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema.crea_importato
    )(
        gara=gara,
        problema=problema,
        inseritore=utente,
        risposta_corretta=42,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, 2, tzinfo=dt.UTC),
        sequenza=3,
        revisione_precedente_tipo=None,
        revisione_precedente_id=None,
    )
    punto_gara_corrente = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara()
        )
    )
    punto_gara_storico = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara.id, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=1)
        )
    )

    consegne = await mersenne_backend.persistenza.consegna.proietta_consegne(
        gara.id,
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara.id, punto_proiezione=punto_gara_corrente
        ),
        punto_proiezione=punto_gara_corrente,
    )

    assert len(consegne) == 1
    assert consegne[0].risposta_consegnata == 42
    assert consegne[0].corretta
    assert consegne[0].tempo_gara == dt.timedelta(milliseconds=2_000)

    consegne_storiche = await (
        mersenne_backend.persistenza.consegna.proietta_consegne
    )(
        gara.id,
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara.id, punto_proiezione=punto_gara_storico
        ),
        punto_proiezione=punto_gara_storico,
    )
    assert consegne_storiche[0].risposta_consegnata == 10
    assert not consegne_storiche[0].corretta
    assert consegne_storiche[0].tempo_gara == dt.timedelta(milliseconds=1_000)

    contributi = await (
        mersenne_backend.persistenza.punteggio.contributi_squadre_problemi(
            gara.id,
            [
                await mersenne_backend.persistenza.problema.proietta_problema(
                    problema, punto_proiezione=punto_gara_corrente
                )
            ],
            punto_proiezione=punto_gara_corrente,
        )
    )

    contributi_problema = contributi[problema.id]
    assert contributi_problema[squadra.id].contatori.risposte_corrette == 1
    assert contributi_problema[squadra.id].punti_problema == 20

    classifica = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id, punto_proiezione=punto_gara_corrente
        )
    )

    assert [squadra_id for squadra_id, _ in classifica] == [squadra.id]
    assert classifica[0][1].punteggio_totale == 100


@pytest.mark.anyio
async def test_bonus_manuale_persistito_con_sequenza_gara(
    database: None,
) -> None:
    """Il bonus manuale conserva i riferimenti della gara."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore", hash_password="hash"
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )

    bonus = await (
        mersenne_backend.persistenza.bonus_manuale.BonusManuale.crea_importato
    )(
        gara=gara,
        squadra=squadra,
        inseritore=utente,
        punti=-98,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
        sequenza=1,
        tempo_gara_millisecondi=123456,
    )

    await bonus.fetch_related("gara", "squadra", "inseritore")
    assert bonus.gara.id == gara.id
    assert bonus.squadra.id == squadra.id
    assert bonus.inseritore.id == utente.id
    assert bonus.punti == -98
    assert bonus.sequenza == 1
    assert bonus.tempo_gara_millisecondi == 123456


@pytest.mark.anyio
async def test_revisione_bonus_manuale_persistita_separatamente(
    database: None,
) -> None:
    """Una modifica del bonus conserva una revisione storica separata."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra"
    )
    bonus = await (
        mersenne_backend.persistenza.bonus_manuale.BonusManuale.crea_importato
    )(
        gara=gara,
        squadra=squadra,
        inseritore=utente,
        punti=-98,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, tzinfo=dt.UTC),
        sequenza=1,
        tempo_gara_millisecondi=123456,
    )

    revisione = await (
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.crea_importato
    )(
        gara=gara,
        bonus=bonus,
        inseritore=utente,
        tipo=mersenne_backend.persistenza.bonus_manuale.TipoRevisioneBonusManuale.MODIFICA,
        punti=-50,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0, 1, tzinfo=dt.UTC),
        tempo_gara_millisecondi=234567,
        sequenza=2,
    )

    await revisione.fetch_related("bonus")
    assert revisione.bonus.id == bonus.id
    assert revisione.punti == -50
    assert revisione.tempo_gara_millisecondi == 234567
    assert revisione.sequenza == 2


@pytest.mark.anyio
@pytest.mark.anyio
async def test_sequenza_gara_inizia_da_zero(database: None) -> None:
    """La sequenza tecnica è separata dalla gara e parte da zero."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    sequenza = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara.id
        )
    )

    assert sequenza.ultima == 0
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.filter(
            gara_id=gara.id
        ).count()
        == 1
    )


@pytest.mark.anyio
async def test_registra_evento_incrementa_il_contatore_inizializzato(
    database: None,
) -> None:
    """La prima sequenza crea il contatore tecnico della gara."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")

    evento = await mersenne_backend.persistenza.tempo.StatoGara.registra(
        gara_id=gara.id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
    )

    assert evento.sequenza == 1
