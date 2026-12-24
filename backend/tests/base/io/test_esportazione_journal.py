# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test dell'esportazione dei journal nativo e journal."""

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
async def test_esportazione_journal_completa_conserva_gli_eventi(
    client_amministratore_journal: httpx.AsyncClient,
) -> None:
    """L'esportazione journal completa conserva gli eventi rappresentabili."""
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
        journal = (
            await mersenne_backend.io.esportazione_journal.esporta_journal(
                gara["id"]
            )
        )
        assert cattura_viste.call_count == 0
    assert " 0000 " in journal
    assert " 110 1 1 1" in journal
    assert " 120 1 1" in journal
    assert " 130 1 5" in journal
    assert "id" not in journal
    assert "autore" not in journal

    importata = await mersenne_backend.io.importazione_journal.importa_journal(
        journal, 1, "Round-trip jolly journal"
    )
    assert isinstance(importata, mersenne_backend.persistenza.gara.Gara)
    assert (
        await mersenne_backend.persistenza.jolly.Jolly.filter(
            gara_id=importata.id
        ).count()
    ) == 2
    assert cattura_viste.call_count == 0


@pytest.mark.anyio
async def test_journal_calendario_reale_rigenera_intervallo_revisionato(
    client_amministratore_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il calendario journal usa l'intervallo effettivo finale."""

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
                "nome": "Calendario journal revisionato",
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

    journal = await mersenne_backend.io.esportazione_journal.esporta_journal(
        gara["id"]
    )
    righe_101 = [riga for riga in journal.splitlines() if " 101 " in riga]
    assert [riga.split()[0] for riga in righe_101] == [
        "00:01:00.000",
        "00:02:00.000",
    ]
    assert "00:01:30.000 101" not in journal


@pytest.mark.anyio
async def test_journal_completo_assorbe_revisioni_e_conserva_viste(
    client_amministratore_journal: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il journal assorbe revisioni senza perdere le viste al round-trip."""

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
                "nome": "Revisioni journal reali",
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
    await mersenne_backend.io.esportazione_journal.esporta_journal(
        gara["id"], punto_y
    )
    sequenza_dopo = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima
    stato_dopo = await stato_persistente()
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
    imposta_tempo(110)
    consegna_base = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 41},
    )
    assert consegna_base.status_code == 201
    imposta_tempo(130)
    revisione_base = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}"
        f"/consegne/{consegna_base.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 42,
            "tempo_gara_millisecondi": 130_000,
        },
    )
    assert revisione_base.status_code == 201
    imposta_tempo(135)
    retrodatazione_base = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}"
        f"/consegne/{consegna_base.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 42,
            "tempo_gara_millisecondi": 40_000,
        },
    )
    assert retrodatazione_base.status_code == 201
    imposta_tempo(140)
    consegna_eliminata = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 41},
    )
    assert consegna_eliminata.status_code == 201
    imposta_tempo(160)
    eliminazione = await client_amministratore_journal.post(
        f"/api/gare/{gara['id']}"
        f"/consegne/{consegna_eliminata.json()['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )
    assert eliminazione.status_code == 201
    punto_y_eliminata = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=eliminazione.json()["sequenza"],
        tempo=dt.timedelta(seconds=160),
    )
    journal_assorbito = (
        await mersenne_backend.io.esportazione_journal.esporta_journal(
            gara["id"], punto_y_eliminata
        )
    )
    analisi_journal = mersenne_backend.io.importazione_journal.analizza_journal(
        journal_assorbito,
        riferimento_temporale=dt.datetime(2040, 1, 1, tzinfo=dt.UTC),
    )
    persistenti = [
        elemento.evento
        for elemento in analisi_journal.documento.documento.cronologia
        if elemento.evento.persistente
    ]
    assert [evento.sequenza for evento in persistenti] == list(
        range(1, len(persistenti) + 1)
    )
    gara_importata = (
        await mersenne_backend.io.importazione_journal.importa_journal(
            journal_assorbito, 1, "Round-trip revisioni journal"
        )
    )
    punto_importato = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=analisi_journal.documento.documento.punto_finale.sequenza,
        tempo=analisi_journal.documento.documento.punto_finale.tempo,
    )
    riesportato = (
        await mersenne_backend.io.esportazione_journal.esporta_journal(
            gara_importata.id, punto_importato
        )
    )

    def righe_senza_protocolli(testo: str) -> list[str]:
        return [
            re.sub(r"PROT:\d+", "PROT:*", riga)
            for riga in testo.splitlines()
            if " 101 aggiorna punteggio esercizi" not in riga
        ]

    assert righe_senza_protocolli(journal_assorbito) == righe_senza_protocolli(
        riesportato
    )
    righe_consegne = [
        riga for riga in journal_assorbito.splitlines() if " 110 " in riga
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
async def test_journal_rifiuta_operazione_effettiva_dopo_termine(
    client_amministratore_journal: httpx.AsyncClient,
) -> None:
    """Il journal non emette operazioni che il reader troncherebbe a TERMINE."""
    gara = (
        await client_amministratore_journal.post(
            "/api/gare", json={"nome": "journal dopo termine"}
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
        await mersenne_backend.io.esportazione_journal.esporta_journal(
            gara["id"]
        )
    assert (
        await client_amministratore_journal.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201
    with pytest.raises(ValueError, match="dopo TERMINE"):
        await mersenne_backend.io.esportazione_journal.esporta_journal(
            gara["id"]
        )


def test_serializzazione_journal_usa_lo_stato_proiettato() -> None:
    """La serializzazione journal usa lo stato della proiezione."""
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
        mersenne_backend.io.esportazione_journal._linea_evento(
            evento, squadre, problemi
        )
    )
    with pytest.raises(ValueError, match="non rappresentabile"):
        mersenne_backend.io.esportazione_journal._linea_evento(
            {"tipo": "evento_sconosciuto", "persistente": True},
            squadre,
            problemi,
        )


def test_validazioni_locali_della_grammatica_journal() -> None:
    """I rami di rifiuto impediscono perdite silenziose nel journal."""
    con_configurazione = test_json.configurazione()
    with pytest.raises(ValueError, match="Riferimento logico"):
        mersenne_backend.io.esportazione_journal._riferimento_numero(
            "sconosciuto", []
        )
    with pytest.raises(ValueError, match="Evento operativo journal"):
        mersenne_backend.io.esportazione_journal._linea_operativa(
            {
                "tipo": "evento_sconosciuto",
                "sequenza": 1,
                "tempo_gara": "00:00:01.000",
            },
            [],
            [],
        )
    with pytest.raises(ValueError, match="senza tempo"):
        mersenne_backend.io.esportazione_journal._linea_evento(
            {
                "tipo": "avanzamento_tempo",
                "persistente": False,
                "tempo_gara": None,
            },
            [],
            [],
        )
    assert (
        mersenne_backend.io.esportazione_journal._valore_problema(
            [{"valore_iniziale": 1}, {"valore_iniziale": 2}]
        )
        == 1
    )
    with pytest.raises(ValueError, match="durata"):
        (
            mersenne_backend.io.esportazione_journal._configurazione_rappresentabile(
                {"durata_secondi": 61, "durata_crescita_secondi": 60}
            )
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
        (
            mersenne_backend.io.esportazione_journal._configurazione_rappresentabile(
                con_configurazione
            )
        )
    con_configurazione["durata_oscuramento_secondi"] = 0
    con_configurazione[
        "blocco_incremento_punti_problema_per_risposta_errata_"
        "dopo_soluzioni_corrette"
    ] = 2
    with pytest.raises(ValueError, match="blocco per risposta errata"):
        (
            mersenne_backend.io.esportazione_journal._configurazione_rappresentabile(
                con_configurazione
            )
        )
    con_configurazione[
        "blocco_incremento_punti_problema_per_risposta_errata_"
        "dopo_soluzioni_corrette"
    ] = 1
    configurazione_nullable = copy.deepcopy(con_configurazione)
    configurazione_nullable[
        "blocco_incremento_punti_problema_dopo_soluzioni_corrette"
    ] = None
    with pytest.raises(ValueError, match="nullable"):
        mersenne_backend.io.esportazione_journal._linea_configurazione(
            configurazione_nullable, [], []
        )
    with pytest.raises(ValueError, match="numerazione journal"):
        mersenne_backend.io.esportazione_journal._verifica_numerazione(
            [{"num": 1}, {"num": 3}], "squadre"
        )
    with pytest.raises(ValueError, match="multilinea"):
        mersenne_backend.io.esportazione_journal._nome({"nome": "nome\nlinea"})


@pytest.mark.anyio
async def test_proiezione_journal_esclude_operazioni_su_risorse_non_attive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Le proiezioni journal escludono operazioni di risorse non attive."""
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

    risultato = await mersenne_backend.io.esportazione_journal._proiezioni(
        1, documento
    )
    assert risultato[-1] == []


@pytest.mark.anyio
async def test_journal_completo_serializza_tutti_gli_eventi(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il journal mantiene le righe storiche rappresentabili."""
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
        punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara | None,
    ) -> dict[str, object]:
        del gara_id
        if punto_finale is not None:
            risultato = copy.deepcopy(documento)
            risultato["cronologia"] = (
                [elementi[0]]
                if punto_finale.sequenza == 0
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
        gara_id: int, documento_locale: dict[str, object]
    ) -> tuple[
        dict[str, object],
        list[dict[str, object]],
        list[dict[str, object]],
        list[dict[str, object]],
    ]:
        del gara_id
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
        "_proiezioni",
        proiezioni_finte,
    )

    completo = await mersenne_backend.io.esportazione_journal.esporta_journal(1)
    assert " 101 aggiorna punteggio esercizi" in (
        mersenne_backend.io.esportazione_journal._linea_evento(
            typing.cast("dict[str, object]", elementi[0]["evento"]),
            [squadra],
            [problema],
        )
    )
    assert " 121 fine inserimenti jolly" in completo
    assert " 110 1 1 1 PROT:5" in completo
    assert " 120 1 1 PROT:6" in completo
    assert " 130 1 5 PROT:7" in completo
    documento["cronologia"] = [
        evento(
            "consegna",
            5,
            squadra="squadra:eliminata",
            problema=problema_riferimento,
            risposta_consegnata=42,
        )
    ]
    filtrato = await mersenne_backend.io.esportazione_journal.esporta_journal(1)
    assert " 110 " not in filtrato


@pytest.mark.anyio
def test_serializzazione_journal_conserva_il_tempo_proiettato() -> None:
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
    linea = mersenne_backend.io.esportazione_journal._linea_operativa(
        evento, [{"riferimento": "squadra:origine:1", "num": 1}], []
    )
    assert linea.startswith("00:02:16.000 130 1 5 PROT:7")


def test_calendario_journal_usa_la_configurazione_rappresentata() -> None:
    """Il journal non conserva virtuali incompatibili col suo intervallo."""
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
    risultato = mersenne_backend.io.esportazione_journal._calendario_virtuale(
        elementi,
        configurazione,
        mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=1, tempo=dt.timedelta(seconds=120)
        ),
    )
    assert [
        typing.cast("dict[str, object]", elemento["evento"])["tempo_gara"]
        for elemento in risultato
    ] == ["00:01:00.000", "00:02:00.000"]


def test_calendario_journal_genera_intervalli_mancanti_dopo_revisione() -> None:
    """Il journal rigenera il calendario dalla configurazione finale."""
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
    risultato = mersenne_backend.io.esportazione_journal._calendario_virtuale(
        elementi,
        configurazione,
        mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=2, tempo=dt.timedelta(seconds=130)
        ),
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


def test_calendario_journal_genera_estensione_e_si_ferma_a_termine() -> None:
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
    risultato = mersenne_backend.io.esportazione_journal._calendario_virtuale(
        elementi,
        configurazione,
        mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=2, tempo=dt.timedelta(seconds=240)
        ),
    )
    assert [
        typing.cast("dict[str, object]", elemento["evento"])["tempo_gara"]
        for elemento in risultato
    ] == ["00:01:00.000"]


def test_validazione_stato_journal_condivide_i_rifiuti() -> None:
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
        mersenne_backend.io.esportazione_journal._verifica_stato(
            configurazione,
            [{"num": 1, "nome": "Problema"}],
            [{"num": 1, "nome": "Squadra"}],
        )
