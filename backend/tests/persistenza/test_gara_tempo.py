# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica il tempo di gara derivato dalla persistenza."""

import datetime as dt
import typing

import pytest
import tortoise
import tortoise.transactions

import mersenne_backend.dominio.tempo
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.database
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punteggio
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente


@pytest.fixture
async def database() -> typing.AsyncGenerator[None]:
    """Prepara un database SQLite isolato per il test."""
    await tortoise.Tortoise.init(
        config=mersenne_backend.persistenza.database.configurazione_database(
            "sqlite://:memory:"
        )
    )
    await tortoise.Tortoise.generate_schemas(safe=True)
    try:
        yield
    finally:
        await tortoise.Tortoise.close_connections()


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
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara_id=gara.id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara_id=gara.id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.SOSPENSIONE,
        avvenuto_il=inizio + dt.timedelta(minutes=10),
        sequenza=2,
    )
    await mersenne_backend.persistenza.tempo.StatoGara.create(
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
    await mersenne_backend.persistenza.tempo.StatoGara.create(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.RIPRESA,
        avvenuto_il=dt.datetime(2026, 1, 1, 10, 0),
        sequenza=1,
    )

    with pytest.raises(ValueError, match="non corrisponde"):
        await mersenne_backend.persistenza.tempo.cronologia_dominio(gara.id)


def test_tempo_gara_della_consegna_conserva_i_millisecondi() -> None:
    """Il tempo persistito mantiene la precisione dei millisecondi."""
    consegna = mersenne_backend.persistenza.consegna.Consegna(
        tempo_gara_millisecondi=1234,
    )

    assert consegna.tempo_gara == dt.timedelta(milliseconds=1234)


@pytest.mark.anyio
async def test_consegne_effettive_applicano_una_revisione(
    database: None,
) -> None:
    """Il caricamento applica la revisione e conserva il tempo modificato."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore",
        hash_password="hash",
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara,
        num=1,
        nome="Squadra",
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara,
        num=1,
        nome="Problema",
        risposta_corretta=41,
    )
    consegna = await mersenne_backend.persistenza.consegna.Consegna.create(
        gara=gara,
        squadra=squadra,
        problema=problema,
        inseritore=utente,
        risposta_consegnata=10,
        sequenza=1,
        tempo_gara_millisecondi=1_000,
    )
    revisione = mersenne_backend.persistenza.consegna.RevisioneConsegna
    await revisione.create(
        gara=gara,
        consegna=consegna,
        inseritore=utente,
        tipo=(
            mersenne_backend.persistenza.consegna.TipoRevisioneConsegna.MODIFICA
        ),
        risposta_consegnata=42,
        sequenza=2,
        tempo_gara_millisecondi=2_000,
    )
    await mersenne_backend.persistenza.problema.RevisioneProblema.create(
        gara=gara,
        problema=problema,
        inseritore=utente,
        risposta_corretta=42,
        sequenza=3,
    )

    consegne = await (mersenne_backend.persistenza.consegna.proietta_consegne)(
        gara.id
    )

    assert len(consegne) == 1
    assert consegne[0].risposta_consegnata == 42
    assert consegne[0].corretta
    assert consegne[0].tempo_gara == dt.timedelta(milliseconds=2_000)

    consegne_storiche = await (
        mersenne_backend.persistenza.consegna.proietta_consegne
    )(gara.id, sequenza_massima=1)
    assert consegne_storiche[0].risposta_consegnata == 10
    assert not consegne_storiche[0].corretta
    assert consegne_storiche[0].tempo_gara == dt.timedelta(milliseconds=1_000)

    contributi = await mersenne_backend.persistenza.punteggio.contributi_squadre_problema(  # noqa: E501
        gara.id, problema.id
    )

    assert contributi[squadra.id].contatori.risposte_corrette == 1
    assert contributi[squadra.id].punti_problema == 20

    classifica = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara.id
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
        nome_utente="inseritore",
        hash_password="hash",
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara,
        num=1,
        nome="Squadra",
    )

    bonus = (
        await mersenne_backend.persistenza.bonus_manuale.BonusManuale.create(
            gara=gara,
            squadra=squadra,
            inseritore=utente,
            punti=-98,
            sequenza=1,
            tempo_gara_millisecondi=123456,
        )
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
        gara=gara,
        num=1,
        nome="Squadra",
    )
    bonus = (
        await mersenne_backend.persistenza.bonus_manuale.BonusManuale.create(
            gara=gara,
            squadra=squadra,
            inseritore=utente,
            punti=-98,
            sequenza=1,
            tempo_gara_millisecondi=123456,
        )
    )

    revisione = await mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.create(  # noqa: E501
        gara=gara,
        bonus=bonus,
        inseritore=utente,
        tipo=mersenne_backend.persistenza.bonus_manuale.TipoRevisioneBonusManuale.MODIFICA,
        punti=-50,
        tempo_gara_millisecondi=234567,
        sequenza=2,
    )

    await revisione.fetch_related("bonus")
    assert revisione.bonus.id == bonus.id
    assert revisione.punti == -50
    assert revisione.tempo_gara_millisecondi == 234567
    assert revisione.sequenza == 2


@pytest.mark.anyio
async def test_proiezione_jolly_rispetta_la_sequenza_massima(
    database: None,
) -> None:
    """La proiezione storica esclude revisioni successive al limite."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-jolly",
        hash_password="hash",
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara,
        num=1,
        nome="Squadra",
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

    jolly_storico = await mersenne_backend.persistenza.jolly.proietta_jolly(
        gara.id,
        sequenza_massima=1,
    )

    assert jolly_storico[0].problema_id == 1
    assert jolly_storico[0].tempo_gara == dt.timedelta(seconds=1)


@pytest.mark.anyio
async def test_proiezione_bonus_manuali_rispetta_la_sequenza_massima(
    database: None,
) -> None:
    """La proiezione storica esclude revisioni successive al limite."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-bonus",
        hash_password="hash",
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara,
        num=1,
        nome="Squadra",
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

    bonus_storico = (
        await mersenne_backend.persistenza.bonus_manuale.proietta_bonus_manuali(
            gara.id,
            sequenza_massima=1,
        )
    )

    assert bonus_storico[0].punti == 10
    assert bonus_storico[0].tempo_gara == dt.timedelta(seconds=1)


@pytest.mark.anyio
async def test_proiezione_problema_rispetta_la_sequenza_massima(
    database: None,
) -> None:
    """La proiezione storica esclude revisioni successive al limite."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-problema",
        hash_password="hash",
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara,
        num=1,
        nome="Problema",
        risposta_corretta=42,
    )
    await mersenne_backend.persistenza.problema.RevisioneProblema.create(
        gara=gara,
        problema=problema,
        inseritore=utente,
        risposta_corretta=43,
        sequenza=2,
    )

    problema_storico = (
        await mersenne_backend.persistenza.problema.proietta_problema(
            problema,
            sequenza_massima=1,
        )
    )

    assert problema_storico.risposta_corretta == 42


@pytest.mark.anyio
async def test_proiezione_squadra_rispetta_la_sequenza_massima(
    database: None,
) -> None:
    """La proiezione storica esclude revisioni successive al limite."""
    del database
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-squadra",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara,
        num=1,
        nome="Nome originario",
    )
    await mersenne_backend.persistenza.squadra.RevisioneSquadra.create(
        gara=gara,
        squadra=squadra,
        amministratore=amministratore,
        nome="Nome revisionato",
        sequenza=2,
    )

    squadra_storica = (
        await mersenne_backend.persistenza.squadra.proietta_squadra(
            squadra,
            sequenza_massima=1,
        )
    )

    assert squadra_storica.nome == "Nome originario"


@pytest.mark.anyio
async def test_proiezione_gara_rispetta_la_sequenza_massima(
    database: None,
) -> None:
    """La proiezione storica esclude revisioni successive al limite."""
    del database
    utente = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="amministratore-gara",
        hash_password="hash",
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara",
        durata_secondi=7_200,
    )
    await mersenne_backend.persistenza.gara.RevisioneGara.create(
        gara=gara,
        inseritore=utente,
        durata_secondi=3_600,
        campi_modificati=["durata_secondi"],
        sequenza=2,
    )

    gara_storica = await mersenne_backend.persistenza.gara.proietta_gara(
        gara,
        sequenza_massima=1,
    )

    assert gara_storica.durata_secondi == 7_200


@pytest.mark.anyio
async def test_sequenza_gara_inizia_da_zero(database: None) -> None:
    """La sequenza tecnica è separata dalla gara e parte da zero."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    sequenza = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.create(
            gara=gara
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
async def test_assegna_prossima_crea_il_contatore_mancante(
    database: None,
) -> None:
    """La prima sequenza crea il contatore tecnico della gara."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")

    async with tortoise.transactions.in_transaction() as connessione:
        sequenza = (
            await mersenne_backend.persistenza.sequenza_gara.assegna_prossima(
                gara.id,
                connessione,
            )
        )

    assert sequenza == 1
