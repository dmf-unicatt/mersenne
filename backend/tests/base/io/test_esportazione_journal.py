# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test dell'esportazione dei journal nativo e legacy."""

import copy
import datetime as dt
import importlib.util
import json
import pathlib
import re
import time
import types
import typing
import unittest.mock

import httpx
import pytest
import tortoise.timezone

import mersenne_backend.api.consegna
import mersenne_backend.api.gara
import mersenne_backend.config.impostazioni
import mersenne_backend.dominio.punto_gara
import mersenne_backend.io.esportazione_journal
import mersenne_backend.io.esportazione_json
import mersenne_backend.io.importazione_journal
import mersenne_backend.io.json
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente
import mersenne_backend.sicurezza.token

percorso_main = pathlib.Path(__file__).parents[3] / "main.py"
spec = importlib.util.spec_from_file_location("main_journal", percorso_main)
if spec is None or spec.loader is None:
    raise ImportError("Impossibile caricare il modulo principale")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)

percorso_test_json = pathlib.Path(__file__).with_name("test_json.py")
spec_test_json = importlib.util.spec_from_file_location(
    "test_json_journal", percorso_test_json
)
if spec_test_json is None or spec_test_json.loader is None:
    raise ImportError("Impossibile caricare i costruttori JSON dei test")
test_json = importlib.util.module_from_spec(spec_test_json)
spec_test_json.loader.exec_module(test_json)

percorso_test_esportazione_json = (
    pathlib.Path(__file__).parents[1] / "api" / "test_esportazione_json.py"
)
spec_test_esportazione_json = importlib.util.spec_from_file_location(
    "test_esportazione_json_journal", percorso_test_esportazione_json
)
if (
    spec_test_esportazione_json is None
    or spec_test_esportazione_json.loader is None
):
    raise ImportError("Impossibile caricare lo scenario canonico JSON")
test_esportazione_json = importlib.util.module_from_spec(
    spec_test_esportazione_json
)
spec_test_esportazione_json.loader.exec_module(test_esportazione_json)


@pytest.fixture
async def client_amministratore_journal(
    amministratore_preparato: None,
) -> typing.AsyncGenerator[httpx.AsyncClient]:
    """Client amministratore locale per i test del journal."""
    del amministratore_preparato
    utente = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    istante = int(time.time())
    sessione = await mersenne_backend.persistenza.utente.SessioneUtente.create(
        utente=utente, creata_il=istante, scade_il=istante + 3600
    )
    token = mersenne_backend.sicurezza.token.crea_token(
        utente.id,
        sessione.id,
        mersenne_backend.config.impostazioni.impostazioni.TOKEN_SECRET.get_secret_value(),
        sessione.scade_il,
    )
    transport = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        yield client


@pytest.mark.anyio
async def test_esportazione_journal_esteso_e_legacy_completa(
    client_amministratore_journal: httpx.AsyncClient,
) -> None:
    """I due formati esportano la stessa gara senza dati fisici."""
    risposta_gara = await client_amministratore_journal.post(
        "/api/gare",
        json={
            "nome": "Journal",
            "durata_secondi": 900,
            "durata_crescita_secondi": 600,
        },
    )
    assert risposta_gara.status_code == 201, risposta_gara.text
    gara = risposta_gara.json()
    problema = (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema | \\", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra | \\"},
        )
    ).json()
    await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/squadre",
        json={"num": 2, "nome": "Squadra senza scelta"},
    )
    assert (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/inizia"
        )
    ).status_code == 204
    assert (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201
    assert (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
            json={"problema_id": problema["id"]},
        )
    ).status_code == 201
    bonus = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/bonus-manuali",
        json={"punti": 5},
    )
    assert bonus.status_code == 201, bonus.text
    assert (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/fine-inserimenti-jolly"
        )
    ).status_code == 204

    with unittest.mock.patch.object(
        mersenne_backend.io.esportazione_json,
        "_viste",
        new=unittest.mock.AsyncMock(
            wraps=mersenne_backend.io.esportazione_json._viste
        ),
    ) as cattura_viste:
        esteso = await (
            mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
        )(gara["id"])
        legacy = await (
            mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
        )(gara["id"])
        incrementale = await (
            mersenne_backend.io.esportazione_journal.esporta_journal_esteso_incrementale
        )(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta()
            ),
        )
        legacy_incrementale = await (
            mersenne_backend.io.esportazione_journal.esporta_journal_legacy_incrementale
        )(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta()
            ),
        )
        assert cattura_viste.call_count == 0
    assert "CREAZIONE:0@NULL" in esteso
    assert "chiave_sorteggio" not in esteso
    assert "Problema \\| \\\\" in esteso
    assert "Squadra \\| \\\\" in esteso
    assert "CREAZIONE:" not in legacy
    assert " 0000 " in legacy
    assert " 110 1 1 1" in legacy
    assert " 120 1 1" in legacy
    assert " 130 1 5" in legacy
    assert "id" not in legacy
    assert "autore" not in legacy

    importata_estesa = await (
        mersenne_backend.io.importazione_journal.importa_journal_esteso_completo
    )(esteso, 1, "Round-trip jolly esteso")
    importata_legacy = await (
        mersenne_backend.io.importazione_journal.importa_journal_legacy_completo
    )(legacy, 1, "Round-trip jolly legacy")
    for gara_importata in (importata_estesa, importata_legacy):
        assert isinstance(
            gara_importata, mersenne_backend.persistenza.gara.Gara
        )
        assert (
            await mersenne_backend.persistenza.jolly.Jolly.filter(
                gara_id=gara_importata.id
            ).count()
            == 2
        )

    assert " formato mersenne esteso incrementale " in incrementale
    assert "--- 004" not in incrementale
    assert "--- 005" not in incrementale
    assert "PROT:2" in incrementale
    assert legacy_incrementale
    assert cattura_viste.call_count == 0


@pytest.mark.anyio
async def test_journal_esteso_conserva_revisioni_strutturali_pre_avvio(
    client_amministratore_journal: httpx.AsyncClient,
) -> None:
    """L'esteso conserva NULL negli eventi strutturali pre-avvio."""
    gara = (
        await client_amministratore_journal.post(
            "/api/gare", json={"nome": "Journal pre-avvio"}
        )
    ).json()
    problema = (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/squadre", json={"num": 1, "nome": "Squadra"}
    )
    revisione = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/problemi/{problema['id']}/revisioni-parametri",
        json={"nome": "Problema pre-avvio"},
    )
    assert revisione.status_code == 201
    sequenza = revisione.json()["sequenza"]
    seconda_revisione = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/problemi/{problema['id']}/revisioni-parametri",
        json={"nome": "Problema pre-avvio due"},
    )
    assert seconda_revisione.status_code == 201
    seconda_sequenza = seconda_revisione.json()["sequenza"]

    esteso = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
    )(gara["id"])
    assert f"Y={seconda_sequenza}@NULL" in esteso
    assert "--- 004 1 20 42 CREAZIONE:0@NULL Problema" in esteso
    assert f"NULL 032 PROT:{sequenza}" in esteso
    assert (
        f"NULL 032 PROT:{sequenza} 1 1 20 42 Problema pre-avvio due " in esteso
    )

    punto = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=sequenza, tempo=None
    )
    punto_finale = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=seconda_sequenza, tempo=None
    )
    incrementale = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_incrementale
    )(gara["id"], punto, punto_finale)
    gara_record = await mersenne_backend.persistenza.gara.Gara.get(
        id=gara["id"]
    )
    assert incrementale.splitlines() == [
        (
            "--- 001 inizializzazione simulatore, formato mersenne esteso "
            f"incrementale CHIAVE:{gara_record.chiave_sorteggio} "
            f"X={sequenza}@NULL Y={seconda_sequenza}@NULL"
        ),
        (
            f"NULL 032 PROT:{sequenza} 1 1 20 42 "
            f"Problema pre-avvio due PROT:{seconda_sequenza}"
        ),
        "--- 999 fine simulatore",
    ]


@pytest.mark.anyio
async def test_journal_esteso_importa_stati_amministrativi_pre_avvio(
    client_amministratore_journal: httpx.AsyncClient,
) -> None:
    """Gli stati pre-avvio fanno round-trip nel formato esteso."""
    gara = (
        await client_amministratore_journal.post(
            "/api/gare", json={"nome": "Stati pre-avvio"}
        )
    ).json()
    fine_jolly = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/fine-inserimenti-jolly"
    )
    termine = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/termina"
    )
    assert fine_jolly.status_code == 204
    assert termine.status_code == 204
    esportato = await (
        mersenne_backend.io.esportazione_journal
    ).esporta_journal_esteso_completo(gara["id"])
    assert "NULL 121 fine inserimenti jolly" in esportato
    assert "NULL 210 fine gara" in esportato
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        esportato
    )
    assert isinstance(analisi, mersenne_backend.io.json.DocumentoJsonSorgente)
    importata = await (
        mersenne_backend.io.importazione_journal
    ).importa_journal_esteso_completo(esportato, 1, "Stati pre-avvio importati")
    importata_gara = typing.cast(
        "mersenne_backend.persistenza.gara.Gara", importata
    )
    riesportato = await (
        mersenne_backend.io.esportazione_journal
    ).esporta_journal_esteso_completo(importata_gara.id)
    assert [
        riga for riga in riesportato.splitlines() if riga.startswith("NULL ")
    ] == ["NULL 121 fine inserimenti jolly PROT:1", "NULL 210 fine gara PROT:2"]


@pytest.mark.anyio
async def test_legacy_incrementale_reale_ordina_virtuali_e_persistenti(
    client_amministratore_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il legacy reale gestisce virtuali senza sequenza persistente."""

    class Orologio(dt.datetime):
        corrente = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)

        @classmethod
        def now(cls, tz: dt.tzinfo | None = None) -> typing.Self:
            if tz is None:
                return typing.cast(
                    "typing.Self", cls.corrente.replace(tzinfo=None)
                )
            return typing.cast("typing.Self", cls.corrente.astimezone(tz))

    class OrologioModulo:
        datetime = Orologio

        def __getattr__(self, nome: str) -> object:
            return getattr(dt, nome)

    for modulo in (
        mersenne_backend.api.consegna,
        mersenne_backend.api.gara,
        mersenne_backend.persistenza.tempo,
        mersenne_backend.io.esportazione_json,
    ):
        monkeypatch.setattr(modulo, "dt", OrologioModulo())
    monkeypatch.setattr(
        mersenne_backend.persistenza.identita,
        "ora_corrente_utc",
        lambda: Orologio.corrente,
    )

    def localtime_deterministico(
        valore: dt.datetime | None = None,
        timezone: dt.tzinfo | str | None = None,
    ) -> dt.datetime:
        del timezone
        return valore if valore is not None else Orologio.corrente

    monkeypatch.setattr(
        tortoise.timezone, "localtime", localtime_deterministico
    )

    def imposta_tempo(secondi: int) -> None:
        Orologio.corrente = dt.datetime(
            2030, 1, 1, tzinfo=dt.UTC
        ) + dt.timedelta(seconds=secondi)

    gara = (
        await client_amministratore_journal.post(
            "/api/gare",
            json={
                "nome": "Legacy virtuale",
                "durata_secondi": 600,
                "durata_crescita_secondi": 480,
                "intervallo_incremento_punti_problema_secondi": 60,
                "incremento_punti_problema_per_intervallo": 1,
                "incremento_punti_problema_per_risposta_errata": 2,
                "penalita_punti_squadra_per_risposta_errata": 10,
                "moltiplicatore_jolly": 2,
                "criteri_spareggio": ["punteggio_jolly", "punteggi_problemi"],
            },
        )
    ).json()
    problema = (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema legacy", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra legacy"},
        )
    ).json()
    revisione_pre_avvio = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/revisioni-parametri",
        json={"nome": "Squadra legacy pre-avvio"},
    )
    assert revisione_pre_avvio.status_code == 201, revisione_pre_avvio.text
    imposta_tempo(0)
    avvio = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/inizia"
    )
    assert avvio.status_code == 204, avvio.text
    imposta_tempo(70)
    consegna = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201, consegna.text

    legacy = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_incrementale
    )(
        gara["id"],
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=2, tempo=dt.timedelta(seconds=0)
        ),
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=3, tempo=dt.timedelta(seconds=125)
        ),
    )
    assert legacy.splitlines() == [
        "--- 001 inizializzazione simulatore",
        "00:01:00.000 101 aggiorna punteggio esercizi",
        "00:01:10.000 110 1 1 1 PROT:3 squadra 1, Problema 1: corretta",
        "00:02:00.000 101 aggiorna punteggio esercizi",
        "--- 999 fine simulatore",
    ]
    assert all(f" {codice} " not in legacy for codice in ("031", "041", "042"))
    imposta_tempo(125)
    punto_x = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=2, tempo=dt.timedelta()
    )
    punto_y = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=3, tempo=dt.timedelta(seconds=125)
    )
    legacy_y_omesso = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_incrementale
    )(gara["id"], punto_x)
    legacy_y_vuoto = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_incrementale
    )(gara["id"], punto_x, mersenne_backend.dominio.punto_gara.PuntoGara())
    legacy_y_esplicito = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_incrementale
    )(gara["id"], punto_x, punto_y)
    assert legacy_y_omesso == legacy_y_vuoto == legacy_y_esplicito
    esteso_attraverso_avvio = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_incrementale
    )(
        gara["id"],
        mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=1, tempo=None),
        punto_y,
    )
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        esteso_attraverso_avvio
    )
    assert isinstance(
        analisi,
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    assert [evento.codice for evento in analisi.eventi] == [
        "200",
        "101",
        "110",
        "101",
    ]


@pytest.mark.anyio
async def test_legacy_calendario_reale_rigenera_intervallo_revisionato(
    client_amministratore_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il calendario legacy completo usa l'intervallo effettivo finale."""

    class Orologio(dt.datetime):
        corrente = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)

        @classmethod
        def now(cls, tz: dt.tzinfo | None = None) -> typing.Self:
            if tz is None:
                return typing.cast(
                    "typing.Self", cls.corrente.replace(tzinfo=None)
                )
            return typing.cast("typing.Self", cls.corrente.astimezone(tz))

    class OrologioModulo:
        datetime = Orologio

        def __getattr__(self, nome: str) -> object:
            return getattr(dt, nome)

    for modulo in (
        mersenne_backend.api.consegna,
        mersenne_backend.api.gara,
        mersenne_backend.persistenza.tempo,
        mersenne_backend.io.esportazione_json,
    ):
        monkeypatch.setattr(modulo, "dt", OrologioModulo())
    monkeypatch.setattr(
        mersenne_backend.persistenza.identita,
        "ora_corrente_utc",
        lambda: Orologio.corrente,
    )

    def localtime_deterministico(
        valore: dt.datetime | None = None,
        timezone: dt.tzinfo | str | None = None,
    ) -> dt.datetime:
        del timezone
        return valore if valore is not None else Orologio.corrente

    monkeypatch.setattr(
        tortoise.timezone, "localtime", localtime_deterministico
    )

    def imposta_tempo(secondi: int) -> None:
        Orologio.corrente = dt.datetime(
            2030, 1, 1, tzinfo=dt.UTC
        ) + dt.timedelta(seconds=secondi)

    gara = (
        await client_amministratore_journal.post(
            "/api/gare",
            json={
                "nome": "Calendario legacy revisionato",
                "durata_secondi": 600,
                "durata_crescita_secondi": 180,
                "intervallo_incremento_punti_problema_secondi": 90,
            },
        )
    ).json()
    (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema calendario", "risposta_corretta": 42},
        )
    ).json()
    await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/squadre",
        json={"num": 1, "nome": "Squadra calendario"},
    )
    imposta_tempo(0)
    assert (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/inizia"
        )
    ).status_code == 204
    imposta_tempo(100)
    revisione = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/revisioni-parametri",
        json={"intervallo_incremento_punti_problema_secondi": 60},
    )
    assert revisione.status_code == 201, revisione.text
    imposta_tempo(130)

    legacy = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
    )(gara["id"])
    righe_101 = [riga for riga in legacy.splitlines() if " 101 " in riga]
    assert [riga.split()[0] for riga in righe_101] == [
        "00:01:00.000",
        "00:02:00.000",
    ]
    assert "00:01:30.000 101" not in legacy


@pytest.mark.anyio
async def test_legacy_incrementale_reale_revisioni_e_composizione(
    client_amministratore_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Le revisioni legacy reali rispettano prefisso, tempo e composizione."""

    class Orologio(dt.datetime):
        corrente = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)

        @classmethod
        def now(cls, tz: dt.tzinfo | None = None) -> typing.Self:
            if tz is None:
                return typing.cast(
                    "typing.Self", cls.corrente.replace(tzinfo=None)
                )
            return typing.cast("typing.Self", cls.corrente.astimezone(tz))

    class OrologioModulo:
        datetime = Orologio

        def __getattr__(self, nome: str) -> object:
            return getattr(dt, nome)

    for modulo in (
        mersenne_backend.api.consegna,
        mersenne_backend.api.gara,
        mersenne_backend.persistenza.tempo,
        mersenne_backend.io.esportazione_json,
    ):
        monkeypatch.setattr(modulo, "dt", OrologioModulo())
    monkeypatch.setattr(
        mersenne_backend.persistenza.identita,
        "ora_corrente_utc",
        lambda: Orologio.corrente,
    )

    def localtime_deterministico(
        valore: dt.datetime | None = None,
        timezone: dt.tzinfo | str | None = None,
    ) -> dt.datetime:
        del timezone
        return valore if valore is not None else Orologio.corrente

    monkeypatch.setattr(
        tortoise.timezone, "localtime", localtime_deterministico
    )

    def imposta_tempo(secondi: int) -> None:
        Orologio.corrente = dt.datetime(
            2030, 1, 1, tzinfo=dt.UTC
        ) + dt.timedelta(seconds=secondi)

    gara = (
        await client_amministratore_journal.post(
            "/api/gare",
            json={
                "nome": "Revisioni legacy reali",
                "durata_secondi": 600,
                "durata_crescita_secondi": 480,
                "intervallo_incremento_punti_problema_secondi": 60,
                "incremento_punti_problema_per_intervallo": 1,
                "incremento_punti_problema_per_risposta_errata": 2,
                "penalita_punti_squadra_per_risposta_errata": 10,
                "moltiplicatore_jolly": 2,
                "criteri_spareggio": ["punteggio_jolly", "punteggi_problemi"],
            },
        )
    ).json()
    problema = (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema revisioni", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra revisioni"},
        )
    ).json()
    imposta_tempo(0)
    assert (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/inizia"
        )
    ).status_code == 204
    punto_x = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=1, tempo=dt.timedelta(seconds=55)
    )

    imposta_tempo(70)
    consegna = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 41},
    )
    assert consegna.status_code == 201, consegna.text
    imposta_tempo(80)
    revisione = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 42,
            "tempo_gara_millisecondi": 80_000,
        },
    )
    assert revisione.status_code == 201, revisione.text
    punto_y = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=revisione.json()["sequenza"], tempo=dt.timedelta(seconds=80)
    )
    sequenza_prima = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima

    async def stato_persistente() -> dict[str, list[dict[str, object]]]:
        return {
            "gara": await mersenne_backend.persistenza.gara.Gara.filter(
                id=gara["id"]
            ).values(),
            "squadre": await (
                mersenne_backend.persistenza.squadra.Squadra.filter(
                    gara_id=gara["id"]
                )
            ).values(),
            "problemi": await (
                mersenne_backend.persistenza.problema.Problema.filter(
                    gara_id=gara["id"]
                )
            ).values(),
            "consegne": await (
                mersenne_backend.persistenza.consegna.Consegna.filter(
                    gara_id=gara["id"]
                )
            ).values(),
            "revisioni": await (
                mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
                    gara_id=gara["id"]
                )
            ).values(),
            "sequenza": await (
                mersenne_backend.persistenza.sequenza_gara.SequenzaGara.filter(
                    gara_id=gara["id"]
                )
            ).values(),
        }

    stato_prima = await stato_persistente()
    completo_x = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
    )(gara["id"], punto_x)
    delta = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_incrementale
    )(gara["id"], punto_x, punto_y)
    completo_y = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
    )(gara["id"], punto_y)
    sequenza_dopo = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima
    stato_dopo = await stato_persistente()
    composto = [
        *completo_x.splitlines()[:-1],
        *delta.splitlines()[1:-1],
        delta.splitlines()[-1],
    ]
    assert composto == completo_y.splitlines()
    assert "00:01:20.000 110" in delta
    assert sequenza_dopo == sequenza_prima
    assert stato_dopo == stato_prima

    imposta_tempo(100)
    retrodatazione = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 42,
            "tempo_gara_millisecondi": 50_000,
        },
    )
    assert retrodatazione.status_code == 201, retrodatazione.text
    punto_retrodatato = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=retrodatazione.json()["sequenza"],
        tempo=dt.timedelta(seconds=100),
    )
    with pytest.raises(ValueError, match="anteriore a X"):
        await (
            mersenne_backend.io.esportazione_journal.esporta_journal_legacy_incrementale
        )(gara["id"], punto_x, punto_retrodatato)

    imposta_tempo(110)
    consegna_base = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 41},
    )
    assert consegna_base.status_code == 201
    punto_x_revisionato = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=consegna_base.json()["sequenza"],
        tempo=dt.timedelta(seconds=120),
    )
    imposta_tempo(130)
    revisione_base = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/consegne/{consegna_base.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 42,
            "tempo_gara_millisecondi": 130_000,
        },
    )
    assert revisione_base.status_code == 201
    imposta_tempo(135)
    retrodatazione_base = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/consegne/{consegna_base.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 42,
            "tempo_gara_millisecondi": 40_000,
        },
    )
    assert retrodatazione_base.status_code == 201
    punto_y_revisionato = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=retrodatazione_base.json()["sequenza"],
        tempo=dt.timedelta(seconds=135),
    )
    with pytest.raises(ValueError, match="prefisso invariato"):
        await (
            mersenne_backend.io.esportazione_journal.esporta_journal_legacy_incrementale
        )(gara["id"], punto_x_revisionato, punto_y_revisionato)

    imposta_tempo(140)
    consegna_eliminata = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 41},
    )
    assert consegna_eliminata.status_code == 201
    punto_x_eliminata = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=consegna_eliminata.json()["sequenza"],
        tempo=dt.timedelta(seconds=150),
    )
    imposta_tempo(160)
    eliminazione = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/consegne/{consegna_eliminata.json()['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )
    assert eliminazione.status_code == 201
    punto_y_eliminata = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=eliminazione.json()["sequenza"],
        tempo=dt.timedelta(seconds=160),
    )
    with pytest.raises(ValueError, match="prefisso invariato"):
        await (
            mersenne_backend.io.esportazione_journal.esporta_journal_legacy_incrementale
        )(gara["id"], punto_x_eliminata, punto_y_eliminata)

    legacy_assorbito = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
    )(gara["id"], punto_y_eliminata)
    analisi_legacy = (
        mersenne_backend.io.importazione_journal
    ).analizza_journal_legacy_completo(
        legacy_assorbito,
        riferimento_temporale=dt.datetime(2040, 1, 1, tzinfo=dt.UTC),
    )
    persistenti = [
        elemento.evento
        for elemento in analisi_legacy.documento.documento.cronologia
        if elemento.evento.persistente
    ]
    assert [evento.sequenza for evento in persistenti] == list(
        range(1, len(persistenti) + 1)
    )
    importata = await (
        mersenne_backend.io.importazione_journal
    ).importa_journal_legacy_completo(
        legacy_assorbito, 1, "Round-trip revisioni legacy"
    )
    gara_importata = typing.cast(
        "mersenne_backend.persistenza.gara.Gara", importata
    )
    punto_importato = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=analisi_legacy.documento.documento.punto_finale.sequenza,
        tempo=analisi_legacy.documento.documento.punto_finale.tempo,
    )
    riesportato = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
    )(gara_importata.id, punto_importato)

    def righe_senza_protocolli(testo: str) -> list[str]:
        return [
            re.sub(r"PROT:\d+", "PROT:*", riga)
            for riga in testo.splitlines()
            if " 101 aggiorna punteggio esercizi" not in riga
        ]

    assert righe_senza_protocolli(legacy_assorbito) == righe_senza_protocolli(
        riesportato
    )
    righe_consegne = [
        riga for riga in legacy_assorbito.splitlines() if " 110 " in riga
    ]

    def protocollo_consegna(riga: str) -> int:
        corrispondenza = re.search(r"PROT:(\d+)", riga)
        assert corrispondenza is not None
        return int(corrispondenza.group(1))

    protocolli_consegne = [protocollo_consegna(riga) for riga in righe_consegne]
    assert [*protocolli_consegne] == sorted(protocolli_consegne, reverse=True)
    json_originale = await (
        mersenne_backend.io.esportazione_json.esporta_json_completo
    )(gara["id"], punto_y_eliminata)
    json_importato = await (
        mersenne_backend.io.esportazione_json.esporta_json_completo
    )(gara_importata.id, punto_importato)

    def vista_senza_sequenze_native(vista: object) -> object:
        dati = json.loads(
            json.dumps(
                vista, default=lambda valore: valore.model_dump(mode="json")
            )
        )

        def rimuovi_sequenze(valore: object) -> object:
            if isinstance(valore, dict):
                return {
                    chiave: rimuovi_sequenze(contenuto)
                    for chiave, contenuto in valore.items()
                    if chiave != "sequenza_prima_risposta_corretta"
                }
            if isinstance(valore, list):
                return [rimuovi_sequenze(elemento) for elemento in valore]
            return valore

        return rimuovi_sequenze(dati)

    viste_originali = list(
        mersenne_backend.io.json.ricostruisci_viste(json_originale.cronologia)
    )[-1].model_dump(mode="json")
    viste_importate = list(
        mersenne_backend.io.json.ricostruisci_viste(json_importato.cronologia)
    )[-1].model_dump(mode="json")
    for nome_vista in (
        "classifica_squadre",
        "stato_problemi",
        "contatori_problemi",
        "punteggi_problemi",
    ):
        assert vista_senza_sequenze_native(
            viste_originali[nome_vista]
        ) == vista_senza_sequenze_native(viste_importate[nome_vista])


@pytest.mark.anyio
async def test_legacy_rifiuta_operazione_effettiva_dopo_termine(
    client_amministratore_journal: httpx.AsyncClient,
) -> None:
    """Il legacy non emette operazioni che il reader troncherebbe a TERMINE."""
    gara = (
        await client_amministratore_journal.post(
            "/api/gare", json={"nome": "Legacy dopo termine"}
        )
    ).json()
    problema = (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    assert (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/inizia"
        )
    ).status_code == 204
    assert (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/termina"
        )
    ).status_code == 204
    assert (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/fine-inserimenti-jolly"
        )
    ).status_code == 204
    with pytest.raises(ValueError, match="dopo TERMINE"):
        await (
            mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
        )(gara["id"])
    assert (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201
    with pytest.raises(ValueError, match="dopo TERMINE"):
        await (
            mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
        )(gara["id"])


def test_escaping_journal_esteso_non_accetta_nomi_multilinea() -> None:
    """Un nome multilinea non viene troncato in una riga fisica."""
    with pytest.raises(ValueError, match="multilinea"):
        mersenne_backend.io.esportazione_journal._escape("nome\nlinea")


def test_grammatica_estesa_copre_tutti_gli_eventi_canonici() -> None:
    """Ogni famiglia canonica ha una riga estesa rappresentabile."""
    completo, _ = test_json.documenti_canonici()
    elementi = [
        typing.cast("dict[str, object]", elemento)
        for elemento in completo["cronologia"]
    ]
    squadre = [
        typing.cast("dict[str, object]", elemento)
        for elemento in completo["squadre"]
    ]
    problemi = [
        typing.cast("dict[str, object]", elemento)
        for elemento in completo["problemi"]
    ]
    righe = [
        mersenne_backend.io.esportazione_journal._linea_evento_esteso(
            elemento, elementi, squadre, problemi
        )
        for elemento in elementi
    ]
    tipi = {
        typing.cast("dict[str, object]", elemento["evento"])["tipo"]
        for elemento in elementi
    }
    assert {"101", "200", "110", "120", "130", "111", "122", "131"} <= {
        riga.split()[1] for riga in righe
    }
    assert {
        "031",
        "032",
        "033",
        "034",
        "035",
        "036",
        "037",
        "041",
        "042",
        "112",
        "121",
        "123",
        "132",
        "201",
        "202",
        "210",
    } <= {riga.split()[1] for riga in righe}
    assert "revisione_multiaria_problemi" in tipi
    assert "revisione_multiaria_squadre" in tipi


@pytest.mark.parametrize(
    ("bonus_ordine", "superbonus"),
    [([7, 9], [30, 40]), ([], [30, 40]), ([7, 9], []), ([], [])],
)
def test_serializzazione_revisione_gara_con_liste_vuote(
    bonus_ordine: list[int], superbonus: list[int]
) -> None:
    """Una revisione generale conserva le liste anche quando una è vuota."""
    completo, _ = test_json.documenti_canonici()
    elementi = typing.cast("list[dict[str, object]]", completo["cronologia"])
    elemento = copy.deepcopy(
        next(
            elemento
            for elemento in elementi
            if typing.cast("dict[str, object]", elemento["evento"])["tipo"]
            == "revisione_gara"
        )
    )
    evento = typing.cast("dict[str, object]", elemento["evento"])
    snapshot = typing.cast("dict[str, object]", evento["snapshot"])
    snapshot["bonus_punti_per_ordine_risposte_corrette"] = bonus_ordine
    snapshot["bonus_punti_per_soluzione_completa"] = superbonus
    squadre = typing.cast("list[dict[str, object]]", completo["squadre"])
    problemi = typing.cast("list[dict[str, object]]", completo["problemi"])

    linea = mersenne_backend.io.esportazione_journal._linea_evento_esteso(
        elemento, elementi, squadre, problemi
    )

    assert linea.endswith(
        " "
        + " ".join(
            [
                str(len(bonus_ordine)),
                *map(str, bonus_ordine),
                str(len(superbonus)),
                *map(str, superbonus),
                f"PROT:{evento['sequenza']}",
            ]
        )
    )
    assert (
        mersenne_backend.io.importazione_journal._valida_riga_incrementale(
            linea
        ).codice
        == "031"
    )

    percorso_inventario = (
        pathlib.Path(__file__).parents[4]
        / "docs"
        / "inventario-funzionalita-migrazione.md"
    )
    testo_inventario = percorso_inventario.read_text(encoding="utf-8")
    inizio = testo_inventario.index(
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "completo CHIAVE:101"
    )
    fine = testo_inventario.index("--- 999 fine simulatore", inizio) + len(
        "--- 999 fine simulatore"
    )
    testo = testo_inventario[inizio:fine]
    linea_originale = next(
        riga for riga in testo.splitlines() if " 031 " in riga
    )
    testo = testo.replace(linea_originale, linea)
    analisi = mersenne_backend.io.importazione_journal.analizza_journal_esteso(
        testo
    )
    assert isinstance(analisi, mersenne_backend.io.json.DocumentoJsonSorgente)
    revisione = next(
        elemento.evento
        for elemento in analisi.documento.cronologia
        if elemento.evento.tipo == "revisione_gara"
        and elemento.evento.sequenza == evento["sequenza"]
    )
    assert (
        revisione.snapshot.bonus_punti_per_ordine_risposte_corrette
        == bonus_ordine
    )
    assert revisione.snapshot.bonus_punti_per_soluzione_completa == superbonus
    assert revisione.snapshot.model_dump(mode="python") == snapshot


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("tipo", "codice"),
    [("consegna", "110"), ("jolly", "120"), ("bonus_manuale", "130")],
)
async def test_journal_esteso_rifiuta_tempi_operativi_non_rappresentabili(
    tipo: str, codice: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """110, 120 e 130 richiedono due tempi definiti e coincidenti."""
    completo, _ = test_json.documenti_canonici()
    elemento = copy.deepcopy(
        next(
            elemento
            for elemento in typing.cast(
                "list[dict[str, object]]", completo["cronologia"]
            )
            if typing.cast("dict[str, object]", elemento["evento"])["tipo"]
            == tipo
        )
    )
    evento = typing.cast("dict[str, object]", elemento["evento"])
    evento["tempo_gara"] = "00:00:01.000"
    evento["tempo_registrazione"] = "00:00:01.001"

    async def documento_finto(
        gara_id: int,
        punto_iniziale: mersenne_backend.dominio.punto_gara.PuntoGara | None,
        punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara | None,
        incrementale: bool,
    ) -> dict[str, object]:
        del gara_id, punto_iniziale, punto_finale
        documento = copy.deepcopy(completo)
        documento["cronologia"] = [copy.deepcopy(elemento)]
        if incrementale:
            documento["modalita"] = "incrementale"
            documento["punto_iniziale"] = {"sequenza": 0, "tempo": None}
        return documento

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal, "_documento", documento_finto
    )
    punto_iniziale = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=0, tempo=None
    )
    with pytest.raises(ValueError, match="tempi effettivi"):
        await (
            mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
        )(1)
    with pytest.raises(ValueError, match="tempi effettivi"):
        await (
            mersenne_backend.io.esportazione_journal.esporta_journal_esteso_incrementale
        )(1, punto_iniziale)

    evento["tempo_registrazione"] = None
    with pytest.raises(ValueError, match="entrambi i tempi"):
        await (
            mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
        )(1)
    with pytest.raises(ValueError, match="entrambi i tempi"):
        await (
            mersenne_backend.io.esportazione_journal.esporta_journal_esteso_incrementale
        )(1, punto_iniziale)

    evento["tempo_registrazione"] = "00:00:01.000"
    assert f" {codice} " in (
        await (
            mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
        )(1)
    )
    assert f" {codice} " in (
        await (
            mersenne_backend.io.esportazione_journal.esporta_journal_esteso_incrementale
        )(1, punto_iniziale)
    )


@pytest.mark.anyio
async def test_journal_esteso_canonico_confronta_la_cronologia_reale(
    client_amministratore_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il journal esteso reale coincide con il riferimento documentale."""
    gara_ids: list[int] = []
    # alias-riferimento-qualificato-consentito
    esporta_originale = (
        mersenne_backend.io.esportazione_json.esporta_json_completo
    )

    async def cattura_esportazione(
        gara_id: int, punto_finale: object = None
    ) -> object:
        gara_ids.append(gara_id)
        return await esporta_originale(
            gara_id,
            typing.cast(
                "mersenne_backend.dominio.punto_gara.PuntoGara | None",
                punto_finale,
            ),
        )

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_json,
        "esporta_json_completo",
        cattura_esportazione,
    )
    await test_esportazione_json.test_esporta_json_conforme_scenario_canonico(
        client_amministratore_journal, monkeypatch
    )
    assert gara_ids
    ottenuto = (
        await (
            mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
        )(gara_ids[-1])
    ).splitlines()
    delta = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_incrementale
    )(
        gara_ids[-1],
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=12, tempo=dt.timedelta(seconds=135)
        ),
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=29, tempo=dt.timedelta(seconds=240)
        ),
    )
    delta_canonico = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_incrementale
    )(
        gara_ids[-1],
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=10, tempo=dt.timedelta(seconds=115)
        ),
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=11, tempo=dt.timedelta(seconds=130)
        ),
    )
    assert delta_canonico.splitlines() == [
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "incrementale CHIAVE:101 X=10@00:01:55.000 Y=11@00:02:10.000",
        "00:02:00.000 101 aggiorna punteggio esercizi",
        "00:02:10.000 110 1 2 2345 PROT:11",
        "--- 999 fine simulatore",
    ]
    assert " 111 " in delta
    assert " 122 " in delta
    assert " 131 " in delta
    assert "00:02:30.000 111 PROT:4 00:01:10.000 1 1 1234 PROT:13" in delta
    assert "00:02:50.000 122 PROT:7 00:01:50.000 1 1 PROT:16" in delta
    assert "00:03:00.000 131 PROT:12 00:02:15.000 1 7 PROT:18" in delta

    righe_intestazione_attese = [
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "completo CHIAVE:101 Y=29@00:04:00.000",
        "--- 002 2+1:NULL 2:20 2.1;1 300-60 0 30 2 3 10 2 "
        "punteggio_jolly|punteggi_problemi|numero_squadra NULL",
        "--- 011 3 20 15 10",
        "--- 012 2 50 40",
        "--- 004 1 20 1234 CREAZIONE:0@NULL Problema 1",
        "--- 004 2 20 2345 CREAZIONE:0@NULL Problema 2",
        "--- 005 1 1 0 CREAZIONE:0@NULL Squadra Alfa (--)",
        "--- 005 2 2 0 CREAZIONE:0@NULL Squadra Beta (--)",
        "--- 005 3 3 1 CREAZIONE:0@NULL Squadra Ospite (--)",
    ]
    righe_evento_attese = [
        "00:00:00.000 200 inizio gara PROT:1",
        "00:00:20.000 201 sospensione gara PROT:2",
        "00:00:20.000 202 ripresa gara PROT:3",
        "00:01:10.000 110 1 1 9999 PROT:4",
        "00:01:20.000 110 2 1 1234 PROT:5",
        "00:01:30.000 110 3 2 2345 PROT:6",
        "00:01:50.000 120 1 2 PROT:7",
        "00:01:55.000 120 2 1 PROT:8",
        "00:01:55.000 120 3 1 PROT:9",
        "00:01:55.000 121 fine inserimenti jolly PROT:10",
        "00:02:10.000 110 1 2 2345 PROT:11",
        "00:02:15.000 130 1 5 PROT:12",
        "00:02:30.000 111 PROT:4 00:01:10.000 1 1 1234 PROT:13",
        "00:02:40.000 111 PROT:13 00:02:30.000 1 1 1234 PROT:14",
        "00:02:45.000 112 PROT:14 PROT:15",
        "00:02:50.000 122 PROT:7 00:01:50.000 1 1 PROT:16",
        "00:02:55.000 123 PROT:16 PROT:17",
        "00:03:00.000 131 PROT:12 00:02:15.000 1 7 PROT:18",
        "00:03:05.000 132 PROT:18 PROT:19",
        "00:03:10.000 032 DEF:1 1 1 20 1234 Problema 1 revisionato PROT:20",
        "00:03:15.000 035 DEF:1 1 1 0 Squadra Alfa revisionata (--) PROT:21",
        "00:03:20.000 031 2+1:NULL 2:20 2.1;1 300-70 0 30 2 3 10 2 "
        "punteggio_jolly|punteggi_problemi|numero_squadra NULL 3 30 20 10 "
        "2 50 40 PROT:22",
        "00:03:25.000 041 3 25 15 5 PROT:23",
        "00:03:30.000 042 2 60 45 PROT:24",
        "00:03:35.000 033 2 | PROT:20 1 2 20 1234 Problema 1 revisionato | "
        "DEF:2 2 1 20 2345 Problema 2 | PROT:25",
        "00:03:40.000 034 PROT:25 1 PROT:26",
        "00:03:45.000 036 2 | PROT:21 1 2 0 Squadra Alfa revisionata (--) | "
        "DEF:2 2 1 0 Squadra Beta (--) | PROT:27",
        "00:03:50.000 037 PROT:27 1 PROT:28",
        "00:04:00.000 210 fine gara PROT:29",
    ]
    aggiornamenti_virtuali = [
        f"00:0{secondi // 60}:{secondi % 60:02d}.000 101 "
        "aggiorna punteggio esercizi"
        for secondi in (30, 60, 90, 120, 150, 180, 210)
    ]
    attese_eventi = sorted(
        [*righe_evento_attese, *aggiornamenti_virtuali],
        key=lambda riga: (
            riga.split()[0],
            0 if " 101 " in riga else 1,
            0 if "PROT:" not in riga else int(riga.rsplit("PROT:", 1)[1]),
        ),
    )
    assert ottenuto == [
        *righe_intestazione_attese,
        *attese_eventi,
        "--- 999 fine simulatore",
    ]


def righe_canoniche_indipendenti() -> list[str]:
    """Restituisce l'oracolo indipendente della cronologia canonica ordinata."""
    intestazione = [
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        "completo CHIAVE:101 Y=29@00:04:00.000",
        "--- 002 2+1:NULL 2:20 2.1;1 300-60 0 30 2 3 10 2 "
        "punteggio_jolly|punteggi_problemi|numero_squadra NULL",
        "--- 011 3 20 15 10",
        "--- 012 2 50 40",
        "--- 004 1 20 1234 CREAZIONE:0@NULL Problema 1",
        "--- 004 2 20 2345 CREAZIONE:0@NULL Problema 2",
        "--- 005 1 1 0 CREAZIONE:0@NULL Squadra Alfa (--)",
        "--- 005 2 2 0 CREAZIONE:0@NULL Squadra Beta (--)",
        "--- 005 3 3 1 CREAZIONE:0@NULL Squadra Ospite (--)",
    ]
    persistenti = [
        "00:00:00.000 200 inizio gara PROT:1",
        "00:00:20.000 201 sospensione gara PROT:2",
        "00:00:20.000 202 ripresa gara PROT:3",
        "00:01:10.000 110 1 1 9999 PROT:4",
        "00:01:20.000 110 2 1 1234 PROT:5",
        "00:01:30.000 110 3 2 2345 PROT:6",
        "00:01:50.000 120 1 2 PROT:7",
        "00:01:55.000 120 2 1 PROT:8",
        "00:01:55.000 120 3 1 PROT:9",
        "00:01:55.000 121 fine inserimenti jolly PROT:10",
        "00:02:10.000 110 1 2 2345 PROT:11",
        "00:02:15.000 130 1 5 PROT:12",
        "00:02:30.000 111 PROT:4 00:01:10.000 1 1 1234 PROT:13",
        "00:02:40.000 111 PROT:13 00:02:30.000 1 1 1234 PROT:14",
        "00:02:45.000 112 PROT:14 PROT:15",
        "00:02:50.000 122 PROT:7 00:01:50.000 1 1 PROT:16",
        "00:02:55.000 123 PROT:16 PROT:17",
        "00:03:00.000 131 PROT:12 00:02:15.000 1 7 PROT:18",
        "00:03:05.000 132 PROT:18 PROT:19",
        "00:03:10.000 032 DEF:1 1 1 20 1234 Problema 1 revisionato PROT:20",
        "00:03:15.000 035 DEF:1 1 1 0 Squadra Alfa revisionata (--) PROT:21",
        "00:03:20.000 031 2+1:NULL 2:20 2.1;1 300-70 0 30 2 3 10 2 "
        "punteggio_jolly|punteggi_problemi|numero_squadra NULL 3 30 20 10 "
        "2 50 40 PROT:22",
        "00:03:25.000 041 3 25 15 5 PROT:23",
        "00:03:30.000 042 2 60 45 PROT:24",
        "00:03:35.000 033 2 | PROT:20 1 2 20 1234 Problema 1 revisionato | "
        "DEF:2 2 1 20 2345 Problema 2 | PROT:25",
        "00:03:40.000 034 PROT:25 1 PROT:26",
        "00:03:45.000 036 2 | PROT:21 1 2 0 Squadra Alfa revisionata (--) | "
        "DEF:2 2 1 0 Squadra Beta (--) | PROT:27",
        "00:03:50.000 037 PROT:27 1 PROT:28",
        "00:04:00.000 210 fine gara PROT:29",
    ]
    virtuali = [
        f"00:0{secondi // 60}:{secondi % 60:02d}.000 101 "
        "aggiorna punteggio esercizi"
        for secondi in (30, 60, 90, 120, 150, 180, 210)
    ]
    eventi = sorted(
        [*persistenti, *virtuali],
        key=lambda riga: (
            riga.split()[0],
            0 if " 101 " in riga else 1,
            0 if "PROT:" not in riga else int(riga.rsplit("PROT:", 1)[1]),
        ),
    )
    return [*intestazione, *eventi, "--- 999 fine simulatore"]


def test_serializzazione_legacy_usa_lo_stato_proiettato() -> None:
    """La serializzazione legacy usa lo stato della proiezione."""
    squadre = typing.cast(
        "list[dict[str, object]]",
        [{"riferimento": "squadra:origine:1", "num": 1}],
    )
    problemi = typing.cast(
        "list[dict[str, object]]",
        [
            {
                "riferimento": "problema:origine:1",
                "num": 1,
                "risposta_corretta": 42,
            }
        ],
    )
    evento = typing.cast(
        "dict[str, object]",
        {
            "tipo": "consegna",
            "persistente": True,
            "sequenza": 5,
            "squadra": "squadra:origine:1",
            "problema": "problema:origine:1",
            "risposta_consegnata": 42,
            "corretta": True,
            "tempo_gara": "00:00:10.000",
        },
    )
    assert " 110 1 1 1 PROT:5" in (
        mersenne_backend.io.esportazione_journal._linea_evento_legacy(
            evento, squadre, problemi
        )
    )
    with pytest.raises(ValueError, match="non rappresentabile"):
        mersenne_backend.io.esportazione_journal._linea_evento_legacy(
            {"tipo": "evento_sconosciuto", "persistente": True},
            squadre,
            problemi,
        )


def test_validazioni_locali_della_grammatica_journal() -> None:
    """I rami di rifiuto impediscono perdite silenziose nel journal."""
    con_configurazione = test_json.configurazione()
    con_configurazione["valore_iniziale_predefinito"] = 20
    with pytest.raises(ValueError, match="Riferimento logico"):
        mersenne_backend.io.esportazione_journal._riferimento_numero(
            "sconosciuto", []
        )
    linea = mersenne_backend.io.esportazione_journal._configurazione_linea(
        con_configurazione,
        [],
        [{"valore_iniziale": 10}, {"valore_iniziale": 20}],
    )
    assert "2:10" in linea
    con_configurazione["criteri_spareggio"] = []
    assert (
        " [] "
        in mersenne_backend.io.esportazione_journal._configurazione_linea(
            con_configurazione, [], []
        )
    )
    con_configurazione.pop("valore_iniziale_predefinito")
    with pytest.raises(ValueError, match="Manca"):
        mersenne_backend.io.esportazione_journal._configurazione_compatta(
            con_configurazione, 1, 0, 1
        )
    with pytest.raises(ValueError, match="Evento non rappresentabile"):
        mersenne_backend.io.esportazione_journal._linea_evento_esteso(
            {
                "evento": {
                    "tipo": "evento_sconosciuto",
                    "persistente": True,
                    "sequenza": 1,
                    "tempo_registrazione": "00:00:01.000",
                }
            },
            [],
            [],
            [],
        )
    with pytest.raises(ValueError, match="Evento operativo legacy"):
        mersenne_backend.io.esportazione_journal._linea_operativa_legacy(
            {
                "tipo": "evento_sconosciuto",
                "sequenza": 1,
                "tempo_gara": "00:00:01.000",
            },
            [],
            [],
        )
    with pytest.raises(ValueError, match="senza tempo"):
        mersenne_backend.io.esportazione_journal._linea_evento_legacy(
            {
                "tipo": "avanzamento_tempo",
                "persistente": False,
                "tempo_gara": None,
            },
            [],
            [],
        )
    with pytest.raises(ValueError, match="senza tempo"):
        mersenne_backend.io.esportazione_journal._tempo_gara_legacy(
            {"tempo_gara": None}
        )
    assert (
        mersenne_backend.io.esportazione_journal._valore_problema(
            [{"valore_iniziale": 1}, {"valore_iniziale": 2}]
        )
        == 1
    )
    with pytest.raises(ValueError, match="Riferimento logico"):
        mersenne_backend.io.esportazione_journal._linea_revisione_operativa(
            {
                "snapshot": {"squadra": "s", "risposta_consegnata": 1},
                "riferimento_evento_originale": "PROT:999",
                "riferimento_revisione_precedente": "DEF:1",
                "sequenza": 1,
                "tempo_registrazione": "00:00:01.000",
            },
            [],
            [],
            [],
            "111",
        )
    with pytest.raises(ValueError, match="durata"):
        mersenne_backend.io.esportazione_journal._legacy_configurazione_rappresentabile(
            {"durata_secondi": 61, "durata_crescita_secondi": 60}
        )
    con_configurazione["valore_iniziale_predefinito"] = 20
    con_configurazione["durata_secondi"] = 600
    con_configurazione["durata_crescita_secondi"] = 480
    con_configurazione["intervallo_incremento_punti_problema_secondi"] = 60
    con_configurazione["incremento_punti_problema_per_intervallo"] = 1
    con_configurazione["incremento_punti_problema_per_risposta_errata"] = 2
    con_configurazione["penalita_punti_squadra_per_risposta_errata"] = 10
    con_configurazione["moltiplicatore_jolly"] = 2
    con_configurazione["criteri_spareggio"] = [
        "punteggio_jolly",
        "punteggi_problemi",
    ]
    con_configurazione["durata_oscuramento_secondi"] = 1
    with pytest.raises(ValueError, match="durata_oscuramento"):
        mersenne_backend.io.esportazione_journal._legacy_configurazione_rappresentabile(
            con_configurazione
        )
    con_configurazione["durata_oscuramento_secondi"] = 0
    con_configurazione[
        "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette"
    ] = 2
    with pytest.raises(ValueError, match="blocco per risposta errata"):
        mersenne_backend.io.esportazione_journal._legacy_configurazione_rappresentabile(
            con_configurazione
        )
    con_configurazione[
        "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette"
    ] = 1
    configurazione_nullable = copy.deepcopy(con_configurazione)
    configurazione_nullable[
        "blocco_incremento_punti_problema_dopo_soluzioni_corrette"
    ] = None
    with pytest.raises(ValueError, match="nullable"):
        mersenne_backend.io.esportazione_journal._linea_configurazione_legacy(
            configurazione_nullable, [], []
        )
    with pytest.raises(ValueError, match="numerazione legacy"):
        mersenne_backend.io.esportazione_journal._verifica_numerazione_legacy(
            [{"num": 1}, {"num": 3}], "squadre"
        )
    with pytest.raises(ValueError, match="multilinea"):
        mersenne_backend.io.esportazione_journal._nome_legacy(
            {"nome": "nome\nlinea"}
        )


@pytest.mark.anyio
async def test_proiezione_legacy_esclude_operazioni_su_risorse_non_attive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Le proiezioni legacy escludono operazioni di risorse non attive."""
    documento = test_json.documento([])
    squadra = types.SimpleNamespace(id=1, num=1)
    problema = types.SimpleNamespace(id=2, num=1)
    consegna = types.SimpleNamespace(
        id=3, squadra_id=99, problema_id=2, tempo_gara=None, sequenza=3
    )
    jolly = types.SimpleNamespace(
        id=4, squadra_id=99, problema_id=2, tempo_gara=None, sequenza=4
    )
    bonus = types.SimpleNamespace(
        id=5, squadra_id=99, tempo_gara=None, sequenza=5, punti=1
    )

    async def get_gara(**kwargs: object) -> object:
        del kwargs
        return object()

    async def filtra_squadre(**kwargs: object) -> list[object]:
        del kwargs
        return [squadra]

    async def filtra_problemi(**kwargs: object) -> list[object]:
        del kwargs
        return [problema]

    async def filtra_consegne(**kwargs: object) -> list[object]:
        del kwargs
        return [consegna]

    async def filtra_jolly(**kwargs: object) -> list[object]:
        del kwargs
        return [jolly]

    async def filtra_bonus(**kwargs: object) -> list[object]:
        del kwargs
        return [bonus]

    async def proietta_gara(*args: object) -> object:
        del args
        return object()

    async def proietta_squadre(*args: object) -> list[object]:
        del args
        return []

    async def proietta_problemi(*args: object) -> list[object]:
        del args
        return []

    async def proietta_consegne(*args: object) -> list[object]:
        del args
        return [consegna]

    async def proietta_jolly(*args: object) -> list[object]:
        del args
        return [jolly]

    async def proietta_bonus(*args: object) -> list[object]:
        del args
        return [bonus]

    monkeypatch.setattr(
        mersenne_backend.persistenza.gara.Gara, "get", staticmethod(get_gara)
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.squadra.Squadra,
        "filter",
        staticmethod(filtra_squadre),
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.problema.Problema,
        "filter",
        staticmethod(filtra_problemi),
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.consegna.Consegna,
        "filter",
        staticmethod(filtra_consegne),
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.jolly.Jolly,
        "filter",
        staticmethod(filtra_jolly),
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.bonus_manuale.BonusManuale,
        "filter",
        staticmethod(filtra_bonus),
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.gara, "proietta_gara", proietta_gara
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.squadra,
        "proietta_squadre",
        proietta_squadre,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.problema,
        "proietta_problemi",
        proietta_problemi,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.consegna,
        "proietta_consegne",
        proietta_consegne,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.jolly, "proietta_jolly", proietta_jolly
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.bonus_manuale,
        "proietta_bonus_manuali",
        proietta_bonus,
    )
    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_configurazione_dominio_dict",
        lambda _: {
            "intervallo_incremento_punti_problema_secondi": 60,
            "durata_crescita_secondi": 600,
        },
    )

    risultato = (
        await mersenne_backend.io.esportazione_journal._proiezioni_legacy(
            1, documento, "punto_finale"
        )
    )
    assert risultato[-1] == []


@pytest.mark.anyio
async def test_legacy_completo_e_incrementale_serializzano_tutti_gli_eventi(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Le due modalità legacy mantengono le righe storiche rappresentabili."""
    documento = test_json.documento([])
    configurazione = typing.cast("dict[str, object]", documento["gara"])[
        "configurazione_iniziale"
    ]
    configurazione = typing.cast("dict[str, object]", configurazione)
    configurazione.update(
        {
            "durata_secondi": 600,
            "durata_crescita_secondi": 480,
            "intervallo_incremento_punti_problema_secondi": 60,
            "incremento_punti_problema_per_intervallo": 1,
            "incremento_punti_problema_per_risposta_errata": 2,
            "penalita_punti_squadra_per_risposta_errata": 10,
            "criteri_spareggio": ["punteggio_jolly", "punteggi_problemi"],
            "moltiplicatore_jolly": 2,
        }
    )
    squadra = typing.cast("list[dict[str, object]]", documento["squadre"])[0]
    squadra["ospite"] = True
    squadra_riferimento = squadra["riferimento"]
    problema = typing.cast("list[dict[str, object]]", documento["problemi"])[0]
    problema_riferimento = problema["riferimento"]

    def evento(tipo: str, sequenza: int, **campi: object) -> dict[str, object]:
        return {
            "evento": {
                "tipo": tipo,
                "persistente": tipo != "avanzamento_tempo",
                "sequenza": sequenza,
                "tempo_gara": "00:00:10.000",
                "tempo_registrazione": "00:00:10.000",
                "riferimento": f"PROT:{sequenza}",
                **campi,
            }
        }

    elementi = [
        evento("avanzamento_tempo", 0),
        evento("avvio", 1),
        evento("sospensione", 2),
        evento("ripresa", 3),
        evento("fine_inserimento_jolly", 4),
        evento(
            "consegna",
            5,
            squadra=squadra_riferimento,
            problema=problema_riferimento,
            risposta_consegnata=42,
            corretta=True,
        ),
        evento(
            "jolly",
            6,
            squadra=squadra_riferimento,
            problema=problema_riferimento,
        ),
        evento("bonus_manuale", 7, squadra=squadra_riferimento, punti=5),
        evento("termine", 8),
    ]
    documento["cronologia"] = elementi

    async def documento_finto(
        gara_id: int,
        punto_iniziale: object,
        punto_finale: object,
        incrementale: bool,
    ) -> dict[str, object]:
        del gara_id, punto_iniziale, incrementale
        if punto_finale is not None:
            risultato = copy.deepcopy(documento)
            punto = typing.cast(
                "mersenne_backend.dominio.punto_gara.PuntoGara", punto_finale
            )
            risultato["cronologia"] = (
                [elementi[0]]
                if punto.sequenza == 0
                else copy.deepcopy(documento["cronologia"])
            )
            return risultato
        return copy.deepcopy(documento)

    def _evento_risorsa_attiva(
        elemento: dict[str, object],
        definizione_squadra: dict[str, object],
        definizione_problema: dict[str, object],
    ) -> bool:
        evento = typing.cast("dict[str, object]", elemento["evento"])
        if evento["tipo"] not in {"consegna", "jolly", "bonus_manuale"}:
            return True
        if evento.get("squadra") != definizione_squadra["riferimento"]:
            return False
        return evento["tipo"] == "bonus_manuale" or (
            evento.get("problema") == definizione_problema["riferimento"]
        )

    async def proiezioni_finte(
        gara_id: int, documento_locale: dict[str, object], nome_punto: str
    ) -> tuple[
        dict[str, object],
        list[dict[str, object]],
        list[dict[str, object]],
        list[dict[str, object]],
    ]:
        del gara_id, nome_punto
        cronologia = [
            elemento
            for elemento in typing.cast(
                "list[dict[str, object]]", documento_locale["cronologia"]
            )
            if _evento_risorsa_attiva(elemento, squadra, problema)
        ]
        return (configurazione, [problema], [squadra], cronologia)

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal, "_documento", documento_finto
    )
    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_proiezioni_legacy",
        proiezioni_finte,
    )

    async def risolvi_punto_finto(
        gara_id: int, punto: object, punto_iniziale: bool = False
    ) -> mersenne_backend.persistenza.punto_gara.PuntoGara:
        del gara_id, punto_iniziale
        if punto is None:
            return mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta(seconds=10)
            )
        punto_locale = typing.cast(
            "mersenne_backend.dominio.punto_gara.PuntoGara", punto
        )
        return mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=punto_locale.sequenza, tempo=punto_locale.tempo
        )

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_risolvi_punto_legacy",
        risolvi_punto_finto,
    )

    async def verifica_creazioni(*args: object) -> None:
        del args

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_verifica_creazioni_legacy_incrementale",
        verifica_creazioni,
    )
    completo = await (
        mersenne_backend.io.esportazione_journal
    ).esporta_journal_legacy_completo(1)
    dall_inizio = await (
        mersenne_backend.io.esportazione_journal
    ).esporta_journal_legacy_incrementale(1)
    incrementale = await (
        mersenne_backend.io.esportazione_journal
    ).esporta_journal_legacy_incrementale(
        1, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=0)
    )
    assert dall_inizio == completo
    assert " 101 aggiorna punteggio esercizi" in (
        mersenne_backend.io.esportazione_journal._linea_evento_legacy(
            typing.cast("dict[str, object]", elementi[0]["evento"]),
            [squadra],
            [problema],
        )
    )
    for testo in (completo, incrementale):
        assert " 121 fine inserimenti jolly" in testo
        assert " 110 1 1 1 PROT:5" in testo
        assert " 120 1 1 PROT:6" in testo
        assert " 130 1 5 PROT:7" in testo
    documento["cronologia"] = [
        evento(
            "consegna",
            5,
            squadra="squadra:eliminata",
            problema=problema_riferimento,
            risposta_consegnata=42,
        )
    ]
    filtrato = await (
        mersenne_backend.io.esportazione_journal
    ).esporta_journal_legacy_completo(1)
    assert " 110 " not in filtrato
    documento["cronologia"] = [{"evento": {"tipo": "revisione_consegna"}}]
    with pytest.raises(ValueError, match="prefisso invariato"):
        await (
            mersenne_backend.io.esportazione_journal
        ).esporta_journal_legacy_incrementale(
            1, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=0)
        )


@pytest.mark.anyio
async def test_legacy_incrementale_rifiuta_transizioni_non_rappresentabili(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il legacy confronta le rappresentazioni effettive a X e Y."""
    base = test_json.documento([])
    configurazione = typing.cast(
        "dict[str, object]",
        typing.cast("dict[str, object]", base["gara"])[
            "configurazione_iniziale"
        ],
    )
    configurazione.update(
        {
            "durata_secondi": 600,
            "durata_crescita_secondi": 480,
            "intervallo_incremento_punti_problema_secondi": 60,
            "incremento_punti_problema_per_intervallo": 1,
            "incremento_punti_problema_per_risposta_errata": 2,
            "penalita_punti_squadra_per_risposta_errata": 10,
            "moltiplicatore_jolly": 2,
            "criteri_spareggio": ["punteggio_jolly", "punteggi_problemi"],
        }
    )

    evento_base = {
        "evento": {
            "tipo": "avvio",
            "persistente": True,
            "sequenza": 1,
            "tempo_gara": "00:00:00.000",
        }
    }
    documento_finale = copy.deepcopy(base)
    documento_finale["cronologia"] = [evento_base]
    configurazione_finale = copy.deepcopy(configurazione)
    configurazione_finale["durata_secondi"] = 660
    documento_finale["gara"]["configurazione_iniziale"] = configurazione_finale

    async def documento_finto(
        gara_id: int,
        punto_iniziale: object,
        punto_finale: object,
        incrementale: bool,
    ) -> dict[str, object]:
        del gara_id, punto_iniziale, incrementale
        punto = typing.cast(
            "mersenne_backend.dominio.punto_gara.PuntoGara", punto_finale
        )
        return base if punto.sequenza == 0 else documento_finale

    async def proiezioni_finte(
        gara_id: int, documento_locale: dict[str, object], nome_punto: str
    ) -> tuple[
        dict[str, object],
        list[dict[str, object]],
        list[dict[str, object]],
        list[dict[str, object]],
    ]:
        del gara_id, nome_punto
        gara_locale = typing.cast("dict[str, object]", documento_locale["gara"])
        return (
            typing.cast(
                "dict[str, object]", gara_locale["configurazione_iniziale"]
            ),
            typing.cast(
                "list[dict[str, object]]", documento_locale["problemi"]
            ),
            typing.cast("list[dict[str, object]]", documento_locale["squadre"]),
            typing.cast(
                "list[dict[str, object]]", documento_locale["cronologia"]
            ),
        )

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal, "_documento", documento_finto
    )
    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_proiezioni_legacy",
        proiezioni_finte,
    )

    async def risolvi_punto_finto(
        gara_id: int, punto: object, punto_iniziale: bool = False
    ) -> mersenne_backend.persistenza.punto_gara.PuntoGara:
        del gara_id, punto_iniziale
        if punto is None:
            return mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta(seconds=0)
            )
        punto_locale = typing.cast(
            "mersenne_backend.dominio.punto_gara.PuntoGara", punto
        )
        return mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=punto_locale.sequenza, tempo=punto_locale.tempo
        )

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_risolvi_punto_legacy",
        risolvi_punto_finto,
    )

    async def verifica_creazioni(*args: object) -> None:
        del args

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_verifica_creazioni_legacy_incrementale",
        verifica_creazioni,
    )
    with pytest.raises(ValueError, match="configurazione"):
        await (
            mersenne_backend.io.esportazione_journal
        ).esporta_journal_legacy_incrementale(
            1, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=0)
        )
    documento_finale["gara"]["configurazione_iniziale"] = copy.deepcopy(
        configurazione
    )
    documento_finale["squadre"][0]["nome"] = "Squadra diversa"
    with pytest.raises(ValueError, match="definizioni"):
        await (
            mersenne_backend.io.esportazione_journal
        ).esporta_journal_legacy_incrementale(
            1, mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=0)
        )


@pytest.mark.anyio
async def test_legacy_incrementale_verifica_tempo_e_ordine_dei_punti(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il delta rifiuta suffissi retrodatati e intervalli invertiti."""
    base = test_json.documento([])
    configurazione = typing.cast(
        "dict[str, object]",
        typing.cast("dict[str, object]", base["gara"])[
            "configurazione_iniziale"
        ],
    )
    configurazione.update(
        {
            "durata_secondi": 600,
            "durata_crescita_secondi": 480,
            "intervallo_incremento_punti_problema_secondi": 60,
            "incremento_punti_problema_per_intervallo": 1,
            "incremento_punti_problema_per_risposta_errata": 2,
            "penalita_punti_squadra_per_risposta_errata": 10,
            "moltiplicatore_jolly": 2,
            "criteri_spareggio": ["punteggio_jolly", "punteggi_problemi"],
        }
    )
    squadra = typing.cast("list[dict[str, object]]", base["squadre"])[0]
    problema = typing.cast("list[dict[str, object]]", base["problemi"])[0]

    avvio = {
        "evento": {
            "tipo": "avvio",
            "persistente": True,
            "sequenza": 1,
            "tempo_gara": "00:00:00.000",
        }
    }
    consegna_retrodatata = {
        "evento": {
            "tipo": "consegna",
            "persistente": True,
            "sequenza": 2,
            "tempo_gara": "00:00:50.000",
            "squadra": squadra["riferimento"],
            "problema": problema["riferimento"],
            "risposta_consegnata": 0,
            "corretta": False,
        }
    }
    virtuale = {
        "evento": {
            "tipo": "avanzamento_tempo",
            "persistente": False,
            "sequenza": None,
            "punto": {"sequenza": 1, "tempo": "00:01:00.000"},
            "tempo_gara": "00:01:00.000",
        }
    }
    modalita_invertita = False

    async def documento_finto(
        gara_id: int,
        punto_iniziale: object,
        punto_finale: object,
        incrementale: bool,
    ) -> dict[str, object]:
        del gara_id, punto_iniziale, incrementale

        punto = typing.cast(
            "mersenne_backend.dominio.punto_gara.PuntoGara", punto_finale
        )

        risultato = copy.deepcopy(base)
        risultato["punto_finale"] = {
            "sequenza": punto.sequenza,
            "tempo": (
                None
                if punto.tempo is None
                else mersenne_backend.io.json._serializza_tempo(punto.tempo)
            ),
        }
        if modalita_invertita or punto.tempo == dt.timedelta(seconds=55):
            risultato["cronologia"] = [avvio]
        else:
            risultato["cronologia"] = [avvio, consegna_retrodatata, virtuale]
        return risultato

    async def proiezioni_finte(
        gara_id: int, documento_locale: dict[str, object], nome_punto: str
    ) -> tuple[
        dict[str, object],
        list[dict[str, object]],
        list[dict[str, object]],
        list[dict[str, object]],
    ]:
        del gara_id, nome_punto
        return (
            configurazione,
            [problema],
            [squadra],
            typing.cast(
                "list[dict[str, object]]", documento_locale["cronologia"]
            ),
        )

    async def verifica_creazioni(*args: object) -> None:
        del args

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal, "_documento", documento_finto
    )
    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_proiezioni_legacy",
        proiezioni_finte,
    )

    async def risolvi_punto_finto(
        gara_id: int, punto: object, punto_iniziale: bool = False
    ) -> mersenne_backend.persistenza.punto_gara.PuntoGara:
        del gara_id, punto_iniziale
        punto_locale = typing.cast(
            "mersenne_backend.dominio.punto_gara.PuntoGara", punto
        )
        return mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=punto_locale.sequenza, tempo=punto_locale.tempo
        )

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_risolvi_punto_legacy",
        risolvi_punto_finto,
    )
    monkeypatch.setattr(
        mersenne_backend.io.esportazione_journal,
        "_verifica_creazioni_legacy_incrementale",
        verifica_creazioni,
    )
    with pytest.raises(ValueError, match="anteriore a X"):
        await (
            mersenne_backend.io.esportazione_journal
        ).esporta_journal_legacy_incrementale(
            1,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta(seconds=55)
            ),
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=3, tempo=dt.timedelta(seconds=75)
            ),
        )

    modalita_invertita = True
    with pytest.raises(ValueError, match="precede"):
        await (
            mersenne_backend.io.esportazione_journal
        ).esporta_journal_legacy_incrementale(
            1,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta(seconds=55)
            ),
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta(seconds=40)
            ),
        )


def test_legacy_rifiuta_eventi_simultanei_non_ordinabili() -> None:
    """Un suffisso simultaneo deve avere una sequenza successiva a X."""
    punto = mersenne_backend.persistenza.punto_gara.PuntoGara(
        sequenza=2, tempo=dt.timedelta(seconds=10)
    )

    def evento(
        sequenza: int | None, punto_evento: dict[str, object] | None = None
    ) -> list[dict[str, object]]:
        dati: dict[str, object] = {
            "persistente": True,
            "tempo_gara": "00:00:10.000",
        }
        if sequenza is not None:
            dati["sequenza"] = sequenza
        if punto_evento is not None:
            dati["punto"] = punto_evento
        return [{"evento": dati}]

    with pytest.raises(ValueError, match="non ordinabile"):
        mersenne_backend.io.esportazione_journal._verifica_tempo_suffisso_legacy(
            evento(None), punto
        )
    with pytest.raises(ValueError, match="non ordinabile"):
        mersenne_backend.io.esportazione_journal._verifica_tempo_suffisso_legacy(
            evento(None, {"sequenza": None}), punto
        )
    with pytest.raises(ValueError, match="non successivo"):
        mersenne_backend.io.esportazione_journal._verifica_tempo_suffisso_legacy(
            evento(2), punto
        )
    mersenne_backend.io.esportazione_journal._verifica_tempo_suffisso_legacy(
        evento(None, {"sequenza": 3}), punto
    )


def test_serializzazione_legacy_conserva_il_tempo_proiettato() -> None:
    """Una riga operativa usa il tempo effettivo della proiezione."""
    evento = typing.cast(
        "dict[str, object]",
        {
            "tipo": "bonus_manuale",
            "persistente": True,
            "sequenza": 7,
            "squadra": "squadra:origine:1",
            "punti": 5,
            "tempo_gara": "00:02:16.000",
        },
    )
    linea = mersenne_backend.io.esportazione_journal._linea_operativa_legacy(
        evento, [{"riferimento": "squadra:origine:1", "num": 1}], []
    )
    assert linea.startswith("00:02:16.000 130 1 5 PROT:7")


def test_calendario_legacy_usa_la_configurazione_rappresentata() -> None:
    """Il legacy non conserva virtuali incompatibili col suo intervallo."""
    configurazione = test_json.configurazione()
    configurazione.update(
        {
            "durata_crescita_secondi": 180,
            "intervallo_incremento_punti_problema_secondi": 60,
        }
    )

    persistente: dict[str, object] = {
        "evento": {
            "tipo": "avvio",
            "persistente": True,
            "sequenza": 1,
            "tempo_gara": "00:00:00.000",
        }
    }
    elementi = [persistente]
    risultato = (
        mersenne_backend.io.esportazione_journal._calendario_virtuale_legacy(
            elementi,
            configurazione,
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta(seconds=120)
            ),
        )
    )
    assert [
        typing.cast("dict[str, object]", elemento["evento"])["tempo_gara"]
        for elemento in risultato
    ] == ["00:01:00.000", "00:02:00.000"]


def test_calendario_legacy_genera_intervalli_mancanti_dopo_revisione() -> None:
    """Il legacy rigenera il calendario dalla configurazione finale."""
    configurazione = test_json.configurazione()
    configurazione.update(
        {
            "durata_crescita_secondi": 180,
            "intervallo_incremento_punti_problema_secondi": 60,
        }
    )
    elementi = typing.cast(
        "list[dict[str, object]]",
        [
            {
                "evento": {
                    "tipo": "avanzamento_tempo",
                    "persistente": False,
                    "sequenza": None,
                    "tempo_gara": "00:00:30.000",
                }
            },
            {
                "evento": {
                    "tipo": "revisione_squadra",
                    "persistente": True,
                    "sequenza": None,
                    "tempo_gara": "00:00:00.000",
                }
            },
            {
                "evento": {
                    "tipo": "revisione_squadra",
                    "persistente": True,
                    "sequenza": 0,
                    "tempo_gara": None,
                }
            },
            {
                "evento": {
                    "tipo": "avvio",
                    "persistente": True,
                    "sequenza": 1,
                    "tempo_gara": dt.timedelta(),
                }
            },
            {
                "evento": {
                    "tipo": "revisione_gara",
                    "persistente": True,
                    "sequenza": 2,
                    "tempo_registrazione": "00:01:40.000",
                    "tempo_gara": "00:01:40.000",
                }
            },
        ],
    )
    risultato = (
        mersenne_backend.io.esportazione_journal._calendario_virtuale_legacy(
            elementi,
            configurazione,
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=130)
            ),
        )
    )
    assert [
        typing.cast("dict[str, object]", elemento["evento"])["tempo_gara"]
        for elemento in risultato
    ] == ["00:01:00.000", "00:02:00.000"]
    assert [
        typing.cast(
            "dict[str, object]",
            typing.cast("dict[str, object]", elemento["evento"])["punto"],
        )["sequenza"]
        for elemento in risultato
    ] == [1, 2]


def test_calendario_legacy_genera_estensione_e_si_ferma_a_termine() -> None:
    """L'estensione della crescita è generata e TERMINE chiude il calendario."""
    configurazione = test_json.configurazione()
    configurazione.update(
        {
            "durata_crescita_secondi": 240,
            "intervallo_incremento_punti_problema_secondi": 60,
        }
    )
    elementi = typing.cast(
        "list[dict[str, object]]",
        [
            {
                "evento": {
                    "tipo": "avvio",
                    "persistente": True,
                    "sequenza": 1,
                    "tempo_gara": "00:00:00.000",
                }
            },
            {
                "evento": {
                    "tipo": "termine",
                    "persistente": True,
                    "sequenza": 2,
                    "tempo_gara": "00:01:30.000",
                }
            },
        ],
    )
    risultato = (
        mersenne_backend.io.esportazione_journal._calendario_virtuale_legacy(
            elementi,
            configurazione,
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=240)
            ),
        )
    )
    assert [
        typing.cast("dict[str, object]", elemento["evento"])["tempo_gara"]
        for elemento in risultato
    ] == ["00:01:00.000"]


def test_validazione_stato_legacy_condivide_i_rifiuti() -> None:
    """Completo e incrementale non possono divergere sui nullable."""
    configurazione = test_json.configurazione()
    configurazione.update(
        {
            "durata_secondi": 600,
            "durata_crescita_secondi": 480,
            "intervallo_incremento_punti_problema_secondi": 60,
            "incremento_punti_problema_per_intervallo": 1,
            "incremento_punti_problema_per_risposta_errata": 2,
            "penalita_punti_squadra_per_risposta_errata": 10,
            "moltiplicatore_jolly": 2,
            "criteri_spareggio": ["punteggio_jolly", "punteggi_problemi"],
            "max_risposte_errate_per_squadra_per_incremento_punti_problema": (
                None
            ),
        }
    )
    with pytest.raises(ValueError, match="nullable"):
        mersenne_backend.io.esportazione_journal._verifica_stato_legacy(
            configurazione,
            [{"num": 1, "nome": "Problema"}],
            [{"num": 1, "nome": "Squadra"}],
        )


@pytest.mark.anyio
async def test_export_incrementale_journal_senza_base_e_alias(
    client_amministratore_journal: httpx.AsyncClient,
) -> None:
    """L'export dall'inizio usa la forma completa e gli alias coincidono."""
    gara = (
        await client_amministratore_journal.post(
            "/api/gare",
            json={
                "nome": "Alias journal",
                "durata_secondi": 900,
                "durata_crescita_secondi": 600,
            },
        )
    ).json()
    await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/problemi",
        json={"nome": "Problema alias", "risposta_corretta": 42},
    )
    await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/squadre",
        json={"num": 1, "nome": "Squadra alias"},
    )
    completo = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
    )(gara["id"])
    dall_inizio = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_incrementale
    )(gara["id"])
    alias = (
        await mersenne_backend.io.esportazione_journal.esporta_journal_completo(
            gara["id"]
        )
    )
    assert dall_inizio == completo == alias


@pytest.mark.anyio
async def test_legacy_incrementale_riutilizza_la_rappresentabilita_reale(
    client_amministratore_journal: httpx.AsyncClient,
) -> None:
    """Una base esplicita pre-avvio non presume definizioni preesistenti."""
    gara = (
        await client_amministratore_journal.post(
            "/api/gare",
            json={
                "nome": "Base legacy esplicita",
                "durata_secondi": 600,
                "durata_crescita_secondi": 480,
            },
        )
    ).json()
    await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/problemi",
        json={"nome": "Problema iniziale", "risposta_corretta": 42},
    )
    await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/squadre",
        json={"num": 1, "nome": "Squadra iniziale"},
    )
    punto_corrente = await (
        mersenne_backend.io.esportazione_journal._risolvi_punto_legacy
    )(gara["id"], None)
    assert punto_corrente.sequenza == 0
    punto_preavvio = mersenne_backend.dominio.punto_gara.PuntoGara()
    with pytest.raises(ValueError, match="ambigua"):
        await (
            mersenne_backend.io.esportazione_journal.esporta_journal_legacy_incrementale
        )(gara["id"], punto_preavvio)
    with pytest.raises(ValueError, match="ambigua"):
        await (
            mersenne_backend.io.esportazione_journal.esporta_journal_legacy_incrementale
        )(gara["id"], punto_preavvio, punto_preavvio)
    dall_inizio = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_legacy_incrementale
    )(gara["id"])
    assert "--- 004 1" in dall_inizio
    assert "--- 005 1" in dall_inizio
