# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test dell'esportazione JSON nativa completa."""

import copy
import datetime as dt
import hashlib
import json
import pathlib
import types
import typing
import unittest.mock

import pytest
import tortoise
import tortoise.timezone
import tortoise.transactions

if typing.TYPE_CHECKING:
    import httpx

import mersenne_backend.api.bonus_manuale
import mersenne_backend.api.consegna
import mersenne_backend.api.gara
import mersenne_backend.api.jolly
import mersenne_backend.api.problema
import mersenne_backend.api.squadra
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.tempo
import mersenne_backend.io.esportazione_json
import mersenne_backend.io.importazione_json
import mersenne_backend.io.json
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.contesto_proiezione
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente


def _senza_identita_condivisibili(
    documento: dict[str, object],
) -> dict[str, object]:
    """Confronta il contenuto sportivo senza identità indipendenti."""
    risultato = copy.deepcopy(documento)
    gara = typing.cast("dict[str, object]", risultato["gara"])
    gara.pop("identita", None)
    gara.pop("esecuzione_id", None)
    gara.pop("linea_autorita_id", None)
    for nome in ("squadre", "problemi"):
        for riga in typing.cast("list[dict[str, object]]", risultato[nome]):
            riga.pop("identita", None)
    for elemento in typing.cast(
        "list[dict[str, object]]", risultato["cronologia"]
    ):
        evento = typing.cast("dict[str, object]", elemento["evento"])
        evento.pop("esecuzione_id", None)
        evento.pop("linea_autorita_id", None)
    return risultato


def _senza_coordinate_evento(evento: dict[str, object]) -> dict[str, object]:
    """Rimuove soltanto la coppia canonica dal confronto del payload."""
    risultato = copy.deepcopy(evento)
    risultato.pop("esecuzione_id", None)
    risultato.pop("linea_autorita_id", None)
    return risultato


def cronologia_con_viste(
    documento: mersenne_backend.io.json.DocumentoJsonNativo,
) -> list[
    tuple[mersenne_backend.io.json.Cronologia, mersenne_backend.io.json.Viste]
]:
    """Materializza le viste soltanto per le aspettative dei test."""
    return list(
        zip(
            documento.cronologia,
            mersenne_backend.io.json.ricostruisci_viste(documento.cronologia),
            strict=True,
        )
    )


def vista_di_elemento(
    documento: mersenne_backend.io.json.DocumentoJsonNativo,
    elemento: mersenne_backend.io.json.Cronologia,
) -> mersenne_backend.io.json.Viste:
    """Restituisce una vista materializzata per una sola aspettativa."""
    return next(
        viste
        for candidato, viste in cronologia_con_viste(documento)
        if candidato is elemento
    )


def test_rappresentabilita_creazioni_distinguere_base_e_ambiguita() -> None:
    """La regola locale distingue creazioni provate, successive e ambigue."""
    squadra = types.SimpleNamespace(
        id=1, sequenza_creazione=0, tempo_creazione_millisecondi=None
    )
    problema = types.SimpleNamespace(
        id=2, sequenza_creazione=0, tempo_creazione_millisecondi=5000
    )

    def verifica(
        squadre: list[object],
        problemi: list[object],
        punto: mersenne_backend.persistenza.punto_gara.PuntoGara,
        punto_iniziale_omesso: bool = False,
    ) -> None:
        """Invoca il controllo con risorse sintetiche tipizzate localmente."""
        mersenne_backend.io.esportazione_json._verifica_rappresentabilita_creazioni(
            typing.cast(
                "list[mersenne_backend.persistenza.squadra.Squadra]", squadre
            ),
            typing.cast(
                "list[mersenne_backend.persistenza.problema.Problema]", problemi
            ),
            punto,
            {1: "squadra:origine:1"},
            {2: "problema:origine:2"},
            punto_iniziale_omesso,
        )

    verifica(
        [squadra],
        [problema],
        mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=1, tempo=dt.timedelta(seconds=10)
        ),
    )
    with pytest.raises(ValueError, match="dopo il punto X"):
        verifica(
            [
                types.SimpleNamespace(
                    id=1,
                    sequenza_creazione=2,
                    tempo_creazione_millisecondi=None,
                )
            ],
            [],
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta(seconds=10)
            ),
        )
    with pytest.raises(ValueError, match="ambigua"):
        verifica(
            [
                types.SimpleNamespace(
                    id=1,
                    sequenza_creazione=1,
                    tempo_creazione_millisecondi=10000,
                )
            ],
            [],
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta(seconds=10)
            ),
        )
    with pytest.raises(ValueError, match="ambigua"):
        verifica(
            [
                types.SimpleNamespace(
                    id=1,
                    sequenza_creazione=1,
                    tempo_creazione_millisecondi=None,
                )
            ],
            [],
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta(seconds=10)
            ),
        )
    with pytest.raises(ValueError, match="ambigua"):
        verifica(
            [squadra],
            [],
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=0, tempo=None
            ),
        )
    verifica(
        [
            types.SimpleNamespace(
                id=1, sequenza_creazione=1, tempo_creazione_millisecondi=5000
            )
        ],
        [],
        mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=1, tempo=dt.timedelta(seconds=10)
        ),
        punto_iniziale_omesso=True,
    )


def test_export_completo_verifica_il_punto_di_creazione() -> None:
    """Il completo ammette C=Y e rifiuta una creazione successiva a Y."""
    squadra = types.SimpleNamespace(
        sequenza_creazione=1, tempo_creazione_millisecondi=10_000
    )
    problema = types.SimpleNamespace(
        sequenza_creazione=0, tempo_creazione_millisecondi=None
    )
    punto = mersenne_backend.persistenza.punto_gara.PuntoGara(
        sequenza=1, tempo=dt.timedelta(seconds=10)
    )
    mersenne_backend.io.esportazione_json._verifica_definizioni_al_punto_finale(
        typing.cast(
            "list[mersenne_backend.persistenza.squadra.Squadra]", [squadra]
        ),
        typing.cast(
            "list[mersenne_backend.persistenza.problema.Problema]", [problema]
        ),
        punto,
    )
    squadra.sequenza_creazione = 2
    with pytest.raises(ValueError, match="punto finale"):
        mersenne_backend.io.esportazione_json._verifica_definizioni_al_punto_finale(
            typing.cast(
                "list[mersenne_backend.persistenza.squadra.Squadra]", [squadra]
            ),
            typing.cast(
                "list[mersenne_backend.persistenza.problema.Problema]",
                [problema],
            ),
            punto,
        )
    squadra.sequenza_creazione = 1
    squadra.tempo_creazione_millisecondi = 10_001
    with pytest.raises(ValueError, match="punto finale"):
        mersenne_backend.io.esportazione_json._verifica_definizioni_al_punto_finale(
            typing.cast(
                "list[mersenne_backend.persistenza.squadra.Squadra]", [squadra]
            ),
            typing.cast(
                "list[mersenne_backend.persistenza.problema.Problema]",
                [problema],
            ),
            punto,
        )


def _ordine_sorteggio_atteso(
    chiave_gara: int, chiavi_squadre: list[int]
) -> list[int]:
    """Calcola indipendentemente l'ordine del sorteggio di un gruppo."""
    identificativi = ",".join(str(chiave) for chiave in sorted(chiavi_squadre))
    seme = hashlib.sha256(
        f"{chiave_gara}:{identificativi}".encode("ascii")
    ).hexdigest()
    return sorted(
        chiavi_squadre,
        key=lambda chiave: hashlib.sha256(
            f"{seme}:{chiave}".encode("ascii")
        ).digest(),
    )


def _documento_canonico() -> dict[str, typing.Any]:
    """Estrae il JSON completo approvato dall'inventario funzionale."""
    percorso = (
        pathlib.Path(__file__).parents[4]
        / "docs"
        / "inventario-funzionalita-migrazione.md"
    )
    testo = percorso.read_text(encoding="utf-8")
    marcatore = "Esempio canonico completo:"
    inizio = testo.index("```json", testo.index(marcatore)) + len("```json")
    fine = testo.index("```", inizio)
    return typing.cast("dict[str, typing.Any]", json.loads(testo[inizio:fine]))


def _documento_incrementale_canonico() -> dict[str, typing.Any]:
    """Estrae l'incrementale canonico dall'inventario approvato."""
    percorso = (
        pathlib.Path(__file__).parents[4]
        / "docs"
        / "inventario-funzionalita-migrazione.md"
    )
    testo = percorso.read_text(encoding="utf-8")
    marcatore = "Esempio concreto di export incrementale"
    inizio = testo.index("```json", testo.index(marcatore)) + len("```json")
    fine = testo.index("```", inizio)
    return typing.cast("dict[str, typing.Any]", json.loads(testo[inizio:fine]))


def test_utilita_temporali_normalizzano_valori_mancanti_e_naive() -> None:
    """Le utilità dell'esportazione normalizzano i tempi senza fuso."""
    naive = dt.datetime(2030, 1, 1)
    assert (
        mersenne_backend.io.esportazione_json._timestamp(naive).tzinfo == dt.UTC
    )
    assert (
        mersenne_backend.io.esportazione_json._tempo_normalizzato(None) is None
    )
    assert (
        mersenne_backend.io.esportazione_json._confronta_punti_export(
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=1, tempo=None
            ),
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=1, tempo=None
            ),
        )
        == 0
    )


@pytest.mark.anyio
async def test_esporta_json_completo_rifiuta_gara_inesistente(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Un'esportazione richiede una gara persistente."""
    assert client_amministratore is not None
    with pytest.raises(ValueError, match="Gara non trovata"):
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            999999
        )


@pytest.mark.anyio
async def test_esporta_json_rifiuta_coordinate_correnti_assenti(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'export completo richiede esecuzione e linea persistenti."""
    risposta = await client_amministratore.post(
        "/api/gare", json={"nome": "Export"}
    )
    gara_id = typing.cast("int", risposta.json()["id"])
    connessione = tortoise.Tortoise.get_connection("default")
    tabella = mersenne_backend.persistenza.identita.Esecuzione._meta.db_table
    await connessione.execute_query(
        f'DELETE FROM "{tabella}" WHERE "gara_id" = {gara_id}'
    )
    with pytest.raises(
        RuntimeError, match="non ha coordinate correnti persistite"
    ):
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara_id
        )


@pytest.mark.anyio
async def test_incrementale_verifica_creazioni_reali_rispetto_a_x(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le creazioni reali sono accettate prima di X e rifiutate dopo X."""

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
        mersenne_backend.api.gara,
        mersenne_backend.api.problema,
        mersenne_backend.api.squadra,
        mersenne_backend.persistenza.tempo,
        mersenne_backend.io.esportazione_json,
    ):
        monkeypatch.setattr(modulo, "dt", OrologioModulo())
    monkeypatch.setattr(
        mersenne_backend.persistenza.identita,
        "ora_corrente_utc",
        lambda: Orologio.corrente,
    )

    def imposta_tempo(secondi: int) -> None:
        Orologio.corrente = dt.datetime(
            2030, 1, 1, tzinfo=dt.UTC
        ) + dt.timedelta(seconds=secondi)

    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Creazioni rappresentabili"}
        )
    ).json()
    await client_amministratore.post(
        f"/api/gare/{gara['id']}/problemi",
        json={"nome": "Problema iniziale", "risposta_corretta": 1},
    )
    await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre",
        json={"num": 1, "nome": "Squadra iniziale"},
    )
    imposta_tempo(0)
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    imposta_tempo(10)
    problema_precedente = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema precedente", "risposta_corretta": 2},
        )
    ).json()
    squadra_precedente = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 2, "nome": "Squadra precedente"},
        )
    ).json()
    imposta_tempo(20)
    punto_x = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=1, tempo=dt.timedelta(seconds=20)
    )
    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"], punto_x, punto_x
        )
    )
    assert documento.cronologia == []
    completo = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"], punto_x
        )
    )
    serializzato = completo.model_dump_json()
    validato = mersenne_backend.io.json.valida_documento_json(serializzato)
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    importata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            validato, amministratore.id, verifica_viste=False
        )
    )
    assert importata.id != gara["id"]
    riesportata = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            importata.id, punto_x
        )
    )
    assert _senza_identita_condivisibili(
        completo.model_dump(mode="json")
    ) == _senza_identita_condivisibili(riesportata.model_dump(mode="json"))
    incrementale_importata = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            importata.id, punto_x, punto_x
        )
    )
    assert incrementale_importata.cronologia == []
    squadra_persistente = await (
        mersenne_backend.persistenza.squadra.Squadra.get(
            id=squadra_precedente["id"]
        )
    )
    problema_persistente = await (
        mersenne_backend.persistenza.problema.Problema.get(
            id=problema_precedente["id"]
        )
    )
    assert squadra_persistente.sequenza_creazione == 1
    assert problema_persistente.sequenza_creazione == 1
    assert squadra_persistente.tempo_creazione_millisecondi == 10_000
    assert problema_persistente.tempo_creazione_millisecondi == 10_000
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima == 1
    imposta_tempo(30)
    await client_amministratore.post(
        f"/api/gare/{gara['id']}/problemi",
        json={"nome": "Problema successivo", "risposta_corretta": 3},
    )
    await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre",
        json={"num": 3, "nome": "Squadra successiva"},
    )
    with pytest.raises(ValueError, match="punto finale"):
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"], punto_x
        )
    punto_y = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=1, tempo=dt.timedelta(seconds=30)
    )
    with pytest.raises(ValueError, match="successiva"):
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"], punto_x, punto_y
        )


@pytest.mark.anyio
async def test_esporta_json_completo_usa_persistenza_e_proiezioni(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'export completo conserva eventi sorgente e viste del dominio."""
    gara = (
        await client_amministratore.post("/api/gare", json={"nome": "Export"})
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201
    revisione_gara = await client_amministratore.post(
        f"/api/gare/{gara['id']}/revisioni-parametri",
        json={"durata_crescita_secondi": 200},
    )
    assert revisione_gara.status_code == 201

    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"]
        )
    )

    assert documento.punto_finale.sequenza == 3
    assert [elemento.evento.tipo for elemento in documento.cronologia] == [
        "avvio",
        "consegna",
        "revisione_gara",
    ]
    consegna_evento = typing.cast(
        "mersenne_backend.io.json.EventoConsegna",
        documento.cronologia[1].evento,
    )
    assert consegna_evento.risposta_consegnata == 42
    assert (
        vista_di_elemento(documento, documento.cronologia[1])
        .classifica_squadre[0]
        .punteggio_totale
        >= 0
    )
    revisione_evento = typing.cast(
        "mersenne_backend.io.json.EventoRevisioneGara",
        documento.cronologia[2].evento,
    )
    assert revisione_evento.snapshot.durata_crescita_secondi == 200
    serializzato = documento.model_dump(mode="json")
    assert '"id":' not in json.dumps(serializzato)
    assert "autore" not in str(serializzato)
    serializzato_json = documento.model_dump_json()
    validato = mersenne_backend.io.json.valida_documento_json(serializzato_json)
    assert validato.model_dump(mode="json") == serializzato

    punto_corrente = documento.punto_finale
    punto_evento = documento.cronologia[1].evento.punto
    punto = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=punto_evento.sequenza, tempo=punto_evento.tempo
    )
    assert punto.sequenza is not None
    assert punto.tempo is not None
    vuoto = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"], mersenne_backend.dominio.punto_gara.PuntoGara()
        )
    ).punto_finale
    assert vuoto.sequenza == punto_corrente.sequenza
    assert vuoto.tempo is not None
    assert punto_corrente.tempo is not None
    assert vuoto.tempo >= punto_corrente.tempo
    for punto_richiesto, sequenza_attesa, tempo_atteso in (
        (
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=punto.sequenza, tempo=None
            ),
            punto.sequenza,
            None,
        ),
        (
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=None, tempo=punto.tempo
            ),
            None,
            punto.tempo,
        ),
        (
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=punto.sequenza, tempo=punto.tempo
            ),
            punto.sequenza,
            punto.tempo,
        ),
    ):
        risolto = (
            await mersenne_backend.io.esportazione_json.esporta_json_completo(
                gara["id"], punto_richiesto
            )
        ).punto_finale
        if sequenza_attesa is not None:
            assert risolto.sequenza == sequenza_attesa
        if tempo_atteso is not None:
            assert risolto.tempo == tempo_atteso
    avanzato = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=punto.sequenza,
                tempo=punto.tempo + dt.timedelta(milliseconds=1),
            ),
        )
    ).punto_finale
    assert avanzato.sequenza == punto.sequenza
    assert avanzato.tempo == punto.tempo + dt.timedelta(milliseconds=1)
    with pytest.raises(ValueError):
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=999, tempo=None
            ),
        )

    storico = await mersenne_backend.io.esportazione_json.esporta_json_completo(
        gara["id"],
        mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=2, tempo=None),
    )
    assert storico.punto_finale.sequenza == 2
    assert [elemento.evento.tipo for elemento in storico.cronologia] == [
        "avvio",
        "consegna",
    ]


@pytest.mark.anyio
async def test_esporta_json_rifiuta_collisione_sequenza_fra_famiglie(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il flusso di creazione rifiuta una sequenza canonica già usata."""
    gara = (
        await client_amministratore.post("/api/gare", json={"nome": "Export"})
    ).json()
    stato = await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara_id=gara["id"],
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC),
        sequenza=1,
    )
    with pytest.raises(ValueError, match="non coincide con quella allocata"):
        await mersenne_backend.persistenza.gara.RevisioneGara.crea_importato(
            avvenuto_il=dt.datetime.now(dt.UTC),
            gara_id=gara["id"],
            inseritore_id=(
                await mersenne_backend.persistenza.utente.Utente.get(
                    nome_utente="admin"
                )
            ).id,
            sequenza=stato.sequenza,
            durata_secondi=7210,
        )


@pytest.mark.anyio
async def test_esporta_json_incrementale_include_virtuali_e_intervallo(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """L'incrementale include i virtuali fra due punti persistenti."""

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
        mersenne_backend.api.gara,
        mersenne_backend.api.consegna,
        mersenne_backend.persistenza.tempo,
        mersenne_backend.io.esportazione_json,
    ):
        monkeypatch.setattr(modulo, "dt", OrologioModulo())
    monkeypatch.setattr(
        mersenne_backend.persistenza.identita,
        "ora_corrente_utc",
        lambda: Orologio.corrente,
    )

    def imposta_tempo(secondi: int) -> None:
        Orologio.corrente = dt.datetime(
            2030, 1, 1, tzinfo=dt.UTC
        ) + dt.timedelta(seconds=secondi)

    gara = (
        await client_amministratore.post(
            "/api/gare",
            json={
                "nome": "Incrementale",
                "durata_crescita_secondi": 120,
                "intervallo_incremento_punti_problema_secondi": 30,
            },
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    imposta_tempo(0)
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    imposta_tempo(130)
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201

    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta()
            ),
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=130)
            ),
        )
    )
    eventi = [elemento.evento for elemento in documento.cronologia]
    assert [evento.tipo for evento in eventi] == [
        "avanzamento_tempo",
        "avanzamento_tempo",
        "avanzamento_tempo",
        "avanzamento_tempo",
        "consegna",
    ]
    assert all(not evento.persistente for evento in eventi[:4])
    assert documento.punto_iniziale is not None
    assert documento.punto_iniziale.sequenza == 1
    assert documento.punto_finale.sequenza == 2
    mersenne_backend.io.json.valida_documento_json(documento.model_dump_json())
    corrente = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta()
            ),
        )
    )
    assert corrente.punto_finale.sequenza == 2
    with pytest.raises(ValueError, match="precede"):
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=130)
            ),
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=None
            ),
        )
    completo = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=130)
            ),
        )
    )
    assert (
        sum(not elemento.evento.persistente for elemento in completo.cronologia)
        == 4
    )
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    importata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            completo.model_dump_json(), amministratore.id, verifica_viste=True
        )
    )
    riesportata = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            importata.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=2, tempo=None
            ),
        )
    )
    assert (
        sum(
            not elemento.evento.persistente
            for elemento in riesportata.cronologia
        )
        == 4
    )
    assert (
        await mersenne_backend.persistenza.tempo.StatoGara.filter(
            gara_id=importata.id
        ).count()
        == 1
    )
    senza_x = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"]
        )
    )
    assert senza_x.punto_iniziale is not None
    assert senza_x.punto_iniziale.sequenza == 0
    for elemento in documento.cronologia:
        punto = elemento.evento.punto
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=punto.sequenza, tempo=punto.tempo
            ),
        )

    intero = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta()
            ),
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=130)
            ),
        )
    )
    prima_parte = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta()
            ),
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta(seconds=30)
            ),
        )
    )
    seconda_parte = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta(seconds=30)
            ),
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=130)
            ),
        )
    )
    eventi_interi = [
        elemento.evento.model_dump(mode="json")
        for elemento in intero.cronologia
    ]
    eventi_concatenati = [
        elemento.evento.model_dump(mode="json")
        for elemento in [*prima_parte.cronologia, *seconda_parte.cronologia]
    ]
    assert eventi_concatenati == eventi_interi
    viste_intere = [
        viste.model_dump(mode="json")
        for viste in mersenne_backend.io.json.ricostruisci_viste(
            intero.cronologia
        )
    ]
    viste_concatenate = [
        viste.model_dump(mode="json")
        for cronologia in (prima_parte.cronologia, seconda_parte.cronologia)
        for viste in mersenne_backend.io.json.ricostruisci_viste(cronologia)
    ]
    assert viste_concatenate == viste_intere

    intero_con_estremo_persistente = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta()
            ),
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=130)
            ),
        )
    )
    prima_parte_con_estremo_persistente = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta()
            ),
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=130)
            ),
        )
    )
    seconda_parte_con_estremo_persistente = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=130)
            ),
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=130)
            ),
        )
    )
    assert seconda_parte_con_estremo_persistente.cronologia == []
    assert [
        elemento.model_dump(mode="json")
        for elemento in intero_con_estremo_persistente.cronologia
    ] == [
        elemento.model_dump(mode="json")
        for elemento in prima_parte_con_estremo_persistente.cronologia
    ] + [
        elemento.model_dump(mode="json")
        for elemento in seconda_parte_con_estremo_persistente.cronologia
    ]


@pytest.mark.anyio
async def test_virtuali_usano_la_configurazione_effettiva_dopo_revisione(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """I periodi successivi a una revisione usano il nuovo intervallo."""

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

    def imposta_tempo(secondi: int) -> None:
        Orologio.corrente = dt.datetime(
            2030, 1, 1, tzinfo=dt.UTC
        ) + dt.timedelta(seconds=secondi)

    gara = (
        await client_amministratore.post(
            "/api/gare",
            json={
                "nome": "Revisione intervallo",
                "durata_crescita_secondi": 180,
                "intervallo_incremento_punti_problema_secondi": 30,
            },
        )
    ).json()
    await client_amministratore.post(
        f"/api/gare/{gara['id']}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre", json={"num": 1, "nome": "Squadra"}
    )
    imposta_tempo(0)
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    imposta_tempo(75)
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/revisioni-parametri",
            json={"intervallo_incremento_punti_problema_secondi": 20},
        )
    ).status_code == 201
    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=130)
            ),
        )
    )
    virtuali = [
        elemento.evento
        for elemento in documento.cronologia
        if not elemento.evento.persistente
    ]
    assert [
        (evento.periodo_incremento, evento.punto.sequenza, evento.tempo_gara)
        for evento in virtuali
    ] == [
        (1, 1, dt.timedelta(seconds=30)),
        (2, 1, dt.timedelta(seconds=60)),
        (4, 2, dt.timedelta(seconds=80)),
        (5, 2, dt.timedelta(seconds=100)),
        (6, 2, dt.timedelta(seconds=120)),
    ]


@pytest.mark.anyio
async def test_virtuali_configurazione_temporale_completa_e_proiezioni(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le revisioni temporali mantengono periodi e viste autorevoli."""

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
        mersenne_backend.api.gara,
        mersenne_backend.api.consegna,
        mersenne_backend.persistenza.tempo,
        mersenne_backend.io.esportazione_json,
    ):
        monkeypatch.setattr(modulo, "dt", OrologioModulo())
    monkeypatch.setattr(
        mersenne_backend.persistenza.identita,
        "ora_corrente_utc",
        lambda: Orologio.corrente,
    )

    def imposta_tempo(secondi: int) -> None:
        Orologio.corrente = dt.datetime(
            2030, 1, 1, tzinfo=dt.UTC
        ) + dt.timedelta(seconds=secondi)

    def serializza_tempo(secondi: int) -> str:
        minuti, secondi = divmod(secondi, 60)
        ore, minuti = divmod(minuti, 60)
        return f"{ore:02d}:{minuti:02d}:{secondi:02d}.000"

    gara = (
        await client_amministratore.post(
            "/api/gare",
            json={
                "nome": "Configurazione temporale completa",
                "durata_secondi": 200,
                "durata_crescita_secondi": 180,
                "intervallo_incremento_punti_problema_secondi": 30,
                "incremento_punti_problema_per_intervallo": 2,
                "blocco_incremento_punti_problema_dopo_soluzioni_corrette": 1,
            },
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema bloccato", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    imposta_tempo(0)
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    imposta_tempo(50)
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201

    async def revisiona(secondi: int, valori: dict[str, int]) -> None:
        imposta_tempo(secondi)
        risposta = await client_amministratore.post(
            f"/api/gare/{gara['id']}/revisioni-parametri", json=valori
        )
        assert risposta.status_code == 201

    await revisiona(
        60,
        {
            "intervallo_incremento_punti_problema_secondi": 20,
            "incremento_punti_problema_per_intervallo": 0,
        },
    )
    await revisiona(80, {"durata_crescita_secondi": 40})
    await revisiona(
        90,
        {
            "durata_crescita_secondi": 150,
            "incremento_punti_problema_per_intervallo": 3,
        },
    )
    await revisiona(125, {"durata_crescita_secondi": 0})
    await revisiona(130, {"durata_crescita_secondi": 150})

    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=7, tempo=dt.timedelta(seconds=150)
            ),
        )
    )
    virtuali = [
        elemento
        for elemento in documento.cronologia
        if isinstance(
            elemento.evento, mersenne_backend.io.json.EventoAvanzamentoTempo
        )
    ]
    eventi_virtuali = [
        typing.cast(
            "mersenne_backend.io.json.EventoAvanzamentoTempo", elemento.evento
        )
        for elemento in virtuali
    ]
    assert [
        (evento.periodo_incremento, evento.tempo_gara)
        for evento in eventi_virtuali
    ] == [
        (1, dt.timedelta(seconds=30)),
        (2, dt.timedelta(seconds=60)),
        (4, dt.timedelta(seconds=80)),
        (5, dt.timedelta(seconds=100)),
        (6, dt.timedelta(seconds=120)),
        (7, dt.timedelta(seconds=140)),
    ]

    riferimenti_squadre = {"squadra:origine:1": squadra["id"]}
    riferimenti_problemi = {"problema:origine:1": problema["id"]}
    viste_per_elemento = cronologia_con_viste(documento)

    def viste_con_id(
        elemento: mersenne_backend.io.json.Cronologia,
    ) -> dict[str, object]:
        viste = next(
            viste
            for candidato, viste in viste_per_elemento
            if candidato is elemento
        ).model_dump(mode="json")
        for voce in viste["classifica_squadre"]:
            voce["squadra_id"] = riferimenti_squadre[voce.pop("squadra")]
            premio = voce.pop("premio_problema")
            voce["premio_problema_id"] = (
                None if premio is None else riferimenti_problemi[premio]
            )
        for voce in viste["stato_problemi"]:
            voce["problema_id"] = riferimenti_problemi[voce.pop("problema")]
            voce["squadra_id"] = riferimenti_squadre[voce.pop("squadra")]
        for voce in viste["contatori_problemi"]:
            voce["problema_id"] = riferimenti_problemi[voce.pop("problema")]
            voce["per_squadra"] = {
                str(riferimenti_squadre[riferimento]): dati
                for riferimento, dati in voce["per_squadra"].items()
            }
        for voce in viste["punteggi_problemi"]:
            voce["problema_id"] = riferimenti_problemi[voce.pop("problema")]
        return viste

    for elemento in virtuali:
        evento = typing.cast(
            "mersenne_backend.io.json.EventoAvanzamentoTempo", elemento.evento
        )
        punto = evento.punto
        richiesta = {
            "punto_finale": {
                "sequenza": punto.sequenza,
                "tempo": serializza_tempo(
                    int(evento.tempo_gara.total_seconds())
                ),
            }
        }
        viste_attese = viste_con_id(elemento)
        for nome_vista, campo in (
            ("classifica-squadre", "classifica_squadre"),
            ("stato-problemi", "stato_problemi"),
            ("contatori-problemi", "contatori_problemi"),
            ("punteggi-problemi", "punteggi_problemi"),
        ):
            risposta = await client_amministratore.post(
                f"/api/gare/{gara['id']}/{nome_vista}/incrementale",
                json=richiesta,
            )
            assert risposta.status_code == 200
            assert risposta.json()["dati"] == viste_attese[campo]
    virtuale_a_revisione = next(
        evento
        for evento in eventi_virtuali
        if evento.tempo_gara == dt.timedelta(seconds=80)
    )
    assert virtuale_a_revisione.punto.sequenza == 3


@pytest.mark.anyio
async def test_incrementale_distinguere_punto_iniziale_vuoto_esplicito(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Un punto iniziale vuoto esplicito segue il percorso di scambio."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Incrementale vuoto"}
        )
    ).json()
    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(),
            mersenne_backend.dominio.punto_gara.PuntoGara(),
        )
    )
    assert documento.punto_iniziale is not None
    assert documento.punto_iniziale.sequenza == 0
    assert documento.punto_iniziale.tempo is None
    assert documento.cronologia == []


@pytest.mark.anyio
async def test_esportazione_oltre_fine_crescita_non_inverte_intervalli(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Eventi successivi alla crescita non producono intervalli invertiti."""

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
        mersenne_backend.api.gara,
        mersenne_backend.api.consegna,
        mersenne_backend.persistenza.tempo,
        mersenne_backend.io.esportazione_json,
    ):
        monkeypatch.setattr(modulo, "dt", OrologioModulo())
    monkeypatch.setattr(
        mersenne_backend.persistenza.identita,
        "ora_corrente_utc",
        lambda: Orologio.corrente,
    )

    def imposta_tempo(secondi: int) -> None:
        Orologio.corrente = dt.datetime(
            2030, 1, 1, tzinfo=dt.UTC
        ) + dt.timedelta(seconds=secondi)

    gara = (
        await client_amministratore.post(
            "/api/gare",
            json={
                "nome": "Crescita terminata",
                "durata_crescita_secondi": 120,
                "intervallo_incremento_punti_problema_secondi": 30,
            },
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    imposta_tempo(0)
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    for secondo in (130, 140):
        imposta_tempo(secondo)
        risposta = await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
        assert risposta.status_code == 201
    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=3, tempo=dt.timedelta(seconds=150)
            ),
        )
    )
    assert (
        sum(elemento.evento.persistente for elemento in documento.cronologia)
        == 3
    )
    assert (
        sum(
            not elemento.evento.persistente for elemento in documento.cronologia
        )
        == 4
    )


@pytest.mark.anyio
async def test_export_completo_e_incrementale_rifiutano_tempo_in_sospensione(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Gli exporter rispettano una sospensione aperta."""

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

    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Sospensione aperta"}
        )
    ).json()
    Orologio.corrente = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    Orologio.corrente += dt.timedelta(seconds=30)
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/sospendi")
    ).status_code == 204
    punto = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=2, tempo=dt.timedelta(seconds=60)
    )
    with pytest.raises(ValueError, match="non è rappresentabile"):
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"], punto
        )
    with pytest.raises(ValueError, match="non è rappresentabile"):
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=dt.timedelta()
            ),
            punto,
        )


@pytest.mark.anyio
@pytest.mark.parametrize("verifica_viste", [True, False])
async def test_round_trip_completo_con_virtuali_dopo_ultimo_persistente(
    client_amministratore: httpx.AsyncClient,
    verifica_viste: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il round-trip conserva anche i virtuali successivi all'ultimo evento."""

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
        mersenne_backend.api.gara,
        mersenne_backend.api.consegna,
        mersenne_backend.persistenza.tempo,
        mersenne_backend.io.esportazione_json,
    ):
        monkeypatch.setattr(modulo, "dt", OrologioModulo())
    monkeypatch.setattr(
        mersenne_backend.persistenza.identita,
        "ora_corrente_utc",
        lambda: Orologio.corrente,
    )

    def imposta_tempo(secondi: int) -> None:
        Orologio.corrente = dt.datetime(
            2030, 1, 1, tzinfo=dt.UTC
        ) + dt.timedelta(seconds=secondi)

    gara = (
        await client_amministratore.post(
            "/api/gare",
            json={
                "nome": "Round-trip virtuali maturati",
                "durata_crescita_secondi": 180,
                "intervallo_incremento_punti_problema_secondi": 30,
            },
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    imposta_tempo(0)
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    imposta_tempo(70)
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201

    punto = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=2, tempo=dt.timedelta(seconds=125)
    )
    imposta_tempo(125)
    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"], punto
        )
    )
    virtuali = [
        elemento.evento
        for elemento in documento.cronologia
        if not elemento.evento.persistente
    ]
    assert [evento.tempo_gara for evento in virtuali] == [
        dt.timedelta(seconds=30),
        dt.timedelta(seconds=60),
        dt.timedelta(seconds=90),
        dt.timedelta(seconds=120),
    ]
    assert [
        evento.tempo_gara for evento in virtuali if evento.punto.sequenza == 2
    ] == [dt.timedelta(seconds=90), dt.timedelta(seconds=120)]
    assert (
        sum(elemento.evento.persistente for elemento in documento.cronologia)
        == 2
    )
    assert len(virtuali) == 4
    serializzato = documento.model_dump_json()
    validato = mersenne_backend.io.json.valida_documento_json(serializzato)
    assert validato.model_dump(mode="json") == documento.model_dump(mode="json")
    assert documento.gara.identita is not None
    assert all(squadra.identita is not None for squadra in documento.squadre)
    assert all(problema.identita is not None for problema in documento.problemi)
    assert all(
        elemento.evento.esecuzione_id is not None
        and elemento.evento.linea_autorita_id is not None
        for elemento in documento.cronologia
        if elemento.evento.persistente
    )
    documento_omesso = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"]
        )
    ).model_dump(mode="json")
    documento_esplicito = documento.model_dump(mode="json")
    documento_omesso["esportato_il"] = documento_esplicito["esportato_il"]
    assert (
        documento_omesso["punto_finale"] == documento_esplicito["punto_finale"]
    )
    assert documento_omesso["cronologia"] == documento_esplicito["cronologia"]

    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    importata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            serializzato, amministratore.id, verifica_viste=verifica_viste
        )
    )
    assert importata.id != gara["id"]
    gara_origine = await mersenne_backend.persistenza.gara.Gara.get(
        id=gara["id"]
    )
    assert importata.identita != gara_origine.identita
    squadre_origine = await mersenne_backend.persistenza.squadra.Squadra.filter(
        gara_id=gara_origine.id
    ).order_by("id")
    squadre_importate = (
        await mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=importata.id
        ).order_by("id")
    )
    assert [elemento.identita for elemento in squadre_importate] == [
        elemento.identita for elemento in squadre_origine
    ]
    assert len({elemento.identita for elemento in squadre_importate}) == len(
        squadre_importate
    )
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=importata.id
        )
    ).ultima == 2
    assert (
        await mersenne_backend.persistenza.tempo.StatoGara.filter(
            gara_id=importata.id
        ).count()
    ) == 1
    assert (
        await mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=importata.id
        ).values_list("id", flat=True)
    ) != [squadra["id"]]

    riesportata = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            importata.id, punto
        )
    )
    documento_originale = documento.model_dump(mode="json")
    documento_nuovo = riesportata.model_dump(mode="json")
    documento_nuovo["esportato_il"] = documento_originale["esportato_il"]
    esecuzione_origine = next(
        elemento.evento.esecuzione_id
        for elemento in documento.cronologia
        if elemento.evento.persistente
    )
    esecuzione_importata = next(
        elemento.evento.esecuzione_id
        for elemento in riesportata.cronologia
        if elemento.evento.persistente
    )
    assert esecuzione_importata != esecuzione_origine
    assert (
        documento_nuovo["gara"]["identita"]
        != documento_originale["gara"]["identita"]
    )
    documento_nuovo["gara"].pop("identita")
    documento_originale["gara"].pop("identita")
    documento_nuovo["gara"].pop("esecuzione_id")
    documento_originale["gara"].pop("esecuzione_id")
    documento_nuovo["gara"].pop("linea_autorita_id")
    documento_originale["gara"].pop("linea_autorita_id")
    for riga_nuova, riga_originale in zip(
        documento_nuovo["squadre"], documento_originale["squadre"], strict=True
    ):
        riga_nuova.pop("identita")
        riga_originale.pop("identita")
    for riga_nuova, riga_originale in zip(
        documento_nuovo["problemi"],
        documento_originale["problemi"],
        strict=True,
    ):
        riga_nuova.pop("identita")
        riga_originale.pop("identita")
    for riga_nuova, riga_originale in zip(
        documento_nuovo["cronologia"],
        documento_originale["cronologia"],
        strict=True,
    ):
        if riga_nuova["evento"]["persistente"]:
            riga_nuova["evento"].pop("esecuzione_id")
            riga_nuova["evento"].pop("linea_autorita_id")
            riga_originale["evento"].pop("esecuzione_id")
            riga_originale["evento"].pop("linea_autorita_id")
    assert documento_nuovo == documento_originale


@pytest.mark.anyio
@pytest.mark.parametrize("verifica_viste", [True, False])
async def test_round_trip_sorteggio_con_parita_reale(
    client_amministratore: httpx.AsyncClient,
    verifica_viste: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Le chiavi rendono portabile una classifica sorteggiata."""
    monkeypatch.setattr(
        mersenne_backend.persistenza.gara.secrets,
        "randbelow",
        lambda _limite: 100,
    )
    gara = (
        await client_amministratore.post(
            "/api/gare",
            json={
                "nome": "Round-trip sorteggio",
                "bonus_punti_per_ordine_risposte_corrette": [0, 0, 0, 0],
                "bonus_punti_per_soluzione_completa": [0, 0, 0, 0],
            },
        )
    ).json()
    squadre = []
    for numero in range(1, 5):
        squadre.append(
            (
                await client_amministratore.post(
                    f"/api/gare/{gara['id']}/squadre",
                    json={"num": numero, "nome": f"Sorteggio {numero}"},
                )
            ).json()
        )
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema sorteggio", "risposta_corretta": 42},
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    for squadra in squadre[:2]:
        assert (
            await client_amministratore.post(
                f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
                json={"problema_id": problema["id"], "risposta_consegnata": 42},
            )
        ).status_code == 201

    punto_finale = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=3, tempo=None
    )
    originale = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"], punto_finale
        )
    )
    validato = mersenne_backend.io.json.valida_documento_json(
        originale.model_dump_json()
    )
    amministratore = await mersenne_backend.persistenza.utente.Utente.filter(
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE
    ).first()
    assert amministratore is not None
    importata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            validato.model_dump_json(), amministratore.id, verifica_viste
        )
    )
    riesportata = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            importata.id, punto_finale
        )
    )
    atteso = originale.model_dump(mode="json")
    ottenuto = riesportata.model_dump(mode="json")
    atteso.pop("esportato_il", None)
    ottenuto.pop("esportato_il", None)
    assert _senza_identita_condivisibili(ottenuto) == (
        _senza_identita_condivisibili(atteso)
    )
    assert importata.id != gara["id"]
    squadra_ids_originali = {squadra["id"] for squadra in squadre}
    squadre_importate = await (
        mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=importata.id
        )
    )
    assert squadra_ids_originali.isdisjoint(
        {squadra.id for squadra in squadre_importate}
    )
    gara_importata = await mersenne_backend.persistenza.gara.Gara.get(
        id=importata.id
    )
    gara_originaria = await mersenne_backend.persistenza.gara.Gara.get(
        id=gara["id"]
    )
    assert gara_importata.chiave_sorteggio == gara_originaria.chiave_sorteggio
    assert [
        definizione.chiave_sorteggio for definizione in riesportata.squadre
    ] == [definizione.chiave_sorteggio for definizione in originale.squadre]

    chiavi_originali = [
        definizione.chiave_sorteggio for definizione in originale.squadre
    ]
    riferimenti = {}
    for definizione in validato.squadre:
        riferimenti[definizione.riferimento] = (
            f"squadra-opaca-{definizione.num}"
        )
    for definizione in validato.problemi:
        riferimenti[definizione.riferimento] = (
            f"problema-opaco-{definizione.num}"
        )
    for elemento in validato.cronologia:
        riferimento = getattr(elemento.evento, "riferimento", None)
        if riferimento is not None:
            riferimenti[riferimento] = (
                f"evento-opaco-{elemento.evento.sequenza}"
            )

    def rinomina_riferimenti(valore: object) -> object:
        if isinstance(valore, dict):
            return {
                riferimenti.get(str(chiave), str(chiave)): rinomina_riferimenti(
                    contenuto
                )
                for chiave, contenuto in valore.items()
            }
        if isinstance(valore, list):
            return [rinomina_riferimenti(elemento) for elemento in valore]
        if isinstance(valore, str):
            return riferimenti.get(valore, valore)
        return valore

    documento_rinominato = (
        mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
            rinomina_riferimenti(validato.model_dump(mode="python"))
        )
    )
    importata_rinominata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento_rinominato.model_dump_json(),
            amministratore.id,
            verifica_viste=True,
        )
    )
    riesportata_rinominata = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            importata_rinominata.id, punto_finale
        )
    )
    assert [
        definizione.chiave_sorteggio
        for definizione in riesportata_rinominata.squadre
    ] == chiavi_originali
    atteso_rinominata = originale.model_dump(mode="json")
    ottenuto_rinominata = riesportata_rinominata.model_dump(mode="json")
    atteso_rinominata.pop("esportato_il", None)
    ottenuto_rinominata.pop("esportato_il", None)
    assert _senza_identita_condivisibili(ottenuto_rinominata) == (
        _senza_identita_condivisibili(atteso_rinominata)
    )
    nuova_squadra = await client_amministratore.post(
        f"/api/gare/{importata.id}/squadre",
        json={"num": 5, "nome": "Nuova squadra"},
    )
    assert nuova_squadra.status_code == 201
    nuova_squadra_persistita = await (
        mersenne_backend.persistenza.squadra.Squadra.get(
            id=nuova_squadra.json()["id"]
        )
    )
    assert nuova_squadra_persistita.chiave_sorteggio not in chiavi_originali
    classifica_dopo_aggiunta = await client_amministratore.get(
        f"/api/gare/{importata.id}/classifica-squadre"
    )
    assert classifica_dopo_aggiunta.status_code == 200
    righe = classifica_dopo_aggiunta.json()["dati"]
    squadre_per_classifica = await (
        mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=importata.id
        )
    )
    chiavi_per_squadra = {
        squadra.id: squadra.chiave_sorteggio
        for squadra in squadre_per_classifica
    }
    gruppi: dict[tuple[int, int, int, int, int, int], list[int]] = {}
    for riga in righe:
        chiave_gruppo = tuple(
            riga[nome]
            for nome in (
                "punteggio_totale",
                "punti_iniziali",
                "punti_problemi",
                "penalita_punti_per_risposte_errate",
                "bonus_punti_per_ordine_risposte_corrette",
                "bonus_punti_per_soluzione_completa",
            )
        )
        gruppi.setdefault(chiave_gruppo, []).append(riga["squadra_id"])
    for ids in gruppi.values():
        if len(ids) > 1:
            assert [chiavi_per_squadra[squadra_id] for squadra_id in ids] == (
                _ordine_sorteggio_atteso(
                    gara_importata.chiave_sorteggio,
                    [chiavi_per_squadra[squadra_id] for squadra_id in ids],
                )
            )


@pytest.mark.anyio
async def test_esporta_revisione_consegna_con_solo_tempo_persistito(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una revisione persistente senza nuova risposta conserva lo snapshot."""
    gara = (
        await client_amministratore.post("/api/gare", json={"nome": "Tempo"})
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201
    originario = await mersenne_backend.persistenza.consegna.Consegna.get(
        id=consegna.json()["id"]
    )
    async with tortoise.transactions.in_transaction() as connessione:
        contatore = await (
            mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
                gara_id=gara["id"], using_db=connessione
            )
        )
        sequenza = contatore.ultima + 1
        await (
            mersenne_backend.persistenza.consegna.RevisioneConsegna.crea_importato
        )(
            avvenuto_il=dt.datetime.now(dt.UTC),
            using_db=connessione,
            gara_id=gara["id"],
            consegna_id=originario.id,
            inseritore_id=consegna.json()["inseritore_id"],
            tipo=mersenne_backend.persistenza.consegna.TipoRevisioneConsegna.MODIFICA,
            risposta_consegnata=None,
            tempo_gara_millisecondi=originario.tempo_gara_millisecondi + 1,
            sequenza=sequenza,
            revisione_precedente=None,
        )
    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"]
        )
    )
    revisione = next(
        elemento.evento
        for elemento in documento.cronologia
        if elemento.evento.tipo == "revisione_consegna"
    )
    assert "risposta_consegnata" not in revisione.campi_modificati
    assert "tempo_gara" in revisione.campi_modificati
    assert revisione.snapshot.risposta_consegnata == 42


@pytest.mark.anyio
async def test_esporta_json_completo_conserva_tutte_le_famiglie_di_eventi(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'export raccoglie eventi, revisioni ed eliminazioni persistenti."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Export completo"}
        )
    ).json()
    problemi = [
        (
            await client_amministratore.post(
                f"/api/gare/{gara['id']}/problemi",
                json={
                    "nome": f"Problema {numero}",
                    "risposta_corretta": numero,
                },
            )
        ).json()
        for numero in (1, 2)
    ]
    squadre = [
        (
            await client_amministratore.post(
                f"/api/gare/{gara['id']}/squadre",
                json={
                    "num": numero,
                    "nome": f"Squadra {numero}",
                    "ospite": numero == 3,
                },
            )
        ).json()
        for numero in (1, 2, 3)
    ]
    gara_id = gara["id"]
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/sospendi")
    ).status_code == 204
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/riprendi")
    ).status_code == 204

    consegna_ordinaria = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadre[0]['id']}/consegne",
        json={"problema_id": problemi[0]["id"], "risposta_consegnata": 1},
    )
    consegna_eliminata = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadre[1]['id']}/consegne",
        json={"problema_id": problemi[1]["id"], "risposta_consegnata": 99},
    )
    consegna_ospite = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadre[2]['id']}/consegne",
        json={"problema_id": problemi[0]["id"], "risposta_consegnata": 1},
    )
    jolly = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadre[0]['id']}/jolly",
        json={"problema_id": problemi[1]["id"]},
    )
    bonus = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadre[1]['id']}/bonus-manuali",
        json={"punti": 5},
    )
    assert consegna_ordinaria.status_code == 201
    assert consegna_eliminata.status_code == 201
    assert consegna_ospite.status_code == 201
    assert jolly.status_code == 201
    assert bonus.status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/fine-inserimenti-jolly"
        )
    ).status_code == 204
    tempo_consegna = 1

    solo_tempo = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna_ordinaria.json()['id']}"
        "/revisioni",
        json={"tipo": "modifica", "tempo_gara_millisecondi": tempo_consegna},
    )
    assert solo_tempo.status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/consegne/{consegna_ordinaria.json()['id']}"
            "/revisioni",
            json={"tipo": "modifica", "risposta_consegnata": 2},
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/consegne/{consegna_ordinaria.json()['id']}"
            "/revisioni",
            json={
                "tipo": "modifica",
                "risposta_consegnata": 3,
                "tempo_gara_millisecondi": tempo_consegna,
            },
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
            json={"problema_id": problemi[1]["id"]},
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
            json={
                "problema_id": problemi[0]["id"],
                "tempo_gara_millisecondi": tempo_consegna,
            },
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}/revisioni",
            json={"punti": 7},
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}/revisioni",
            json={"punti": 9, "tempo_gara_millisecondi": tempo_consegna},
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/consegne/{consegna_eliminata.json()['id']}"
            "/revisioni",
            json={"tipo": "eliminazione"},
        )
    ).status_code == 201
    assert (
        await client_amministratore.delete(
            f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}"
        )
    ).status_code == 204
    assert (
        await client_amministratore.delete(
            f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}"
        )
    ).status_code == 204
    revisioni_bonus = await (
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.filter(
            bonus_id=bonus.json()["id"]
        ).order_by("sequenza")
    )
    assert (
        revisioni_bonus[1].__dict__["revisione_precedente_id"]
        == revisioni_bonus[0].id
    )

    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/problemi/{problemi[0]['id']}"
            "/revisioni-parametri",
            json={"nome": "Problema revisionato"},
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre/{squadre[0]['id']}"
            "/revisioni-parametri",
            json={"nome": "Squadra revisionata"},
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/problemi/{problemi[0]['id']}"
            "/revisioni-parametri",
            json={"num": 2, "risposta_corretta": 11},
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre/{squadre[0]['id']}"
            "/revisioni-parametri",
            json={"num": 2},
        )
    ).status_code == 201
    assert (
        await client_amministratore.delete(
            f"/api/gare/{gara_id}/problemi/{problemi[0]['id']}"
        )
    ).status_code == 201
    assert (
        await client_amministratore.delete(
            f"/api/gare/{gara_id}/squadre/{squadre[0]['id']}"
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/revisioni-parametri",
            json={
                "durata_crescita_secondi": 200,
                "bonus_punti_per_ordine_risposte_corrette": [30, 20, 10],
            },
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/revisioni-parametri",
            json={"bonus_punti_per_ordine_risposte_corrette": [25, 15, 5]},
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/revisioni-parametri",
            json={"bonus_punti_per_soluzione_completa": [60, 50]},
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/termina")
    ).status_code == 204

    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara_id
        )
    )
    validato = mersenne_backend.io.json.valida_documento_json(
        documento.model_dump_json()
    )
    revisioni_consegna = [
        elemento.evento
        for elemento in validato.cronologia
        if elemento.evento.tipo == "revisione_consegna"
    ]
    assert revisioni_consegna
    assert all(
        isinstance(revisione.campi_modificati, dict)
        for revisione in revisioni_consegna
    )
    assert all(
        "tempo_gara" not in revisione.campi_modificati
        or isinstance(revisione.campi_modificati["tempo_gara"], str)
        for revisione in revisioni_consegna
    )
    revisioni_jolly = [
        elemento.evento
        for elemento in validato.cronologia
        if elemento.evento.tipo == "revisione_jolly"
    ]
    revisioni_bonus = [
        elemento.evento
        for elemento in validato.cronologia
        if elemento.evento.tipo == "revisione_bonus_manuale"
    ]
    assert len(revisioni_jolly) == 2
    assert len(revisioni_bonus) == 2
    assert "tempo_gara" not in revisioni_jolly[0].campi_modificati
    assert revisioni_jolly[1].campi_modificati["tempo_gara"] == ("00:00:00.001")
    assert "tempo_gara" not in revisioni_bonus[0].campi_modificati
    assert revisioni_bonus[1].campi_modificati["tempo_gara"] == ("00:00:00.001")
    assert validato.cronologia[-1].evento.tipo == "termine"
    jolly_originari = [
        elemento
        for elemento in documento.cronologia
        if elemento.evento.tipo == "jolly"
    ]
    chiusura_jolly = next(
        elemento.evento
        for elemento in documento.cronologia
        if elemento.evento.tipo == "fine_inserimento_jolly"
    )
    assert len(jolly_originari) == 3
    assert chiusura_jolly.sequenza is not None
    for elemento in jolly_originari:
        assert elemento.evento.sequenza is not None
        assert elemento.evento.sequenza < chiusura_jolly.sequenza
    tipi = {elemento.evento.tipo for elemento in documento.cronologia}
    assert {
        "avvio",
        "sospensione",
        "ripresa",
        "fine_inserimento_jolly",
        "termine",
        "consegna",
        "revisione_consegna",
        "eliminazione_consegna",
        "jolly",
        "revisione_jolly",
        "eliminazione_jolly",
        "bonus_manuale",
        "revisione_bonus_manuale",
        "eliminazione_bonus_manuale",
        "revisione_problema",
        "revisione_multiaria_problemi",
        "eliminazione_problema",
        "revisione_squadra",
        "revisione_multiaria_squadre",
        "eliminazione_squadra",
    } <= tipi

    viste_per_elemento = cronologia_con_viste(documento)

    riferimenti_squadre = {
        f"squadra:origine:{squadra['num']}": squadra["id"]
        for squadra in squadre
    }
    riferimenti_problemi = {
        f"problema:origine:{problema['num']}": problema["id"]
        for problema in problemi
    }

    def viste_exportate_con_id_orm(
        viste: dict[str, object],
    ) -> dict[str, list[dict[str, typing.Any]]]:
        viste_tipizzate = typing.cast(
            "dict[str, list[dict[str, typing.Any]]]", viste
        )
        classifica = copy.deepcopy(viste_tipizzate["classifica_squadre"])
        for voce in classifica:
            voce["squadra_id"] = riferimenti_squadre[voce.pop("squadra")]
            premio = voce.pop("premio_problema")
            voce["premio_problema_id"] = (
                None if premio is None else riferimenti_problemi[premio]
            )
        stato = copy.deepcopy(viste_tipizzate["stato_problemi"])
        for voce in stato:
            voce["problema_id"] = riferimenti_problemi[voce.pop("problema")]
            voce["squadra_id"] = riferimenti_squadre[voce.pop("squadra")]
        contatori = copy.deepcopy(viste_tipizzate["contatori_problemi"])
        for voce in contatori:
            voce["problema_id"] = riferimenti_problemi[voce.pop("problema")]
            voce["per_squadra"] = {
                str(riferimenti_squadre[chiave]): dati
                for chiave, dati in voce["per_squadra"].items()
            }
        punteggi = copy.deepcopy(viste_tipizzate["punteggi_problemi"])
        for voce in punteggi:
            voce["problema_id"] = riferimenti_problemi[voce.pop("problema")]
        return {
            "classifica_squadre": classifica,
            "stato_problemi": stato,
            "contatori_problemi": contatori,
            "punteggi_problemi": punteggi,
        }

    viste_esportate = viste_per_elemento[-1][1].model_dump(mode="json")
    viste_finali = viste_exportate_con_id_orm(viste_esportate)
    for nome_vista, percorso_vista in (
        ("classifica_squadre", "classifica-squadre"),
        ("stato_problemi", "stato-problemi"),
        ("contatori_problemi", "contatori-problemi"),
        ("punteggi_problemi", "punteggi-problemi"),
    ):
        risposta = await client_amministratore.get(
            f"/api/gare/{gara_id}/{percorso_vista}"
        )
        assert risposta.json()["dati"] == viste_finali[nome_vista]

    eventi_persistenti = [
        elemento
        for elemento in documento.cronologia
        if elemento.evento.persistente
    ]
    assert len(eventi_persistenti) == 31
    assert len(eventi_persistenti) == len(
        {elemento.evento.sequenza for elemento in eventi_persistenti}
    )
    confronti_viste = 0
    for elemento in eventi_persistenti:
        sequenza = elemento.evento.sequenza
        viste_exportate = viste_exportate_con_id_orm(
            next(
                viste
                for candidato, viste in viste_per_elemento
                if candidato is elemento
            ).model_dump(mode="json")
        )
        for nome_vista, nome_vista_json in (
            ("classifica-squadre", "classifica_squadre"),
            ("stato-problemi", "stato_problemi"),
            ("contatori-problemi", "contatori_problemi"),
            ("punteggi-problemi", "punteggi_problemi"),
        ):
            risposta = await client_amministratore.post(
                f"/api/gare/{gara_id}/{nome_vista}/incrementale",
                json={"punto_finale": {"sequenza": sequenza}},
            )
            assert risposta.json()["dati"] == viste_exportate[nome_vista_json]
            confronti_viste += 1
    assert confronti_viste == 124
    importatore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-scenario-esportazione",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    gara_importata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento.model_dump_json(), importatore.id, verifica_viste=True
        )
    )
    assert gara_importata.id != gara_id
    squadre_originarie = (
        await mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=gara_id
        ).values_list("id", flat=True)
    )
    squadre_importate = (
        await mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=gara_importata.id
        ).values_list("id", flat=True)
    )
    assert set(squadre_originarie).isdisjoint(squadre_importate)
    problemi_originari = (
        await mersenne_backend.persistenza.problema.Problema.filter(
            gara_id=gara_id
        ).values_list("id", flat=True)
    )
    problemi_importati = (
        await mersenne_backend.persistenza.problema.Problema.filter(
            gara_id=gara_importata.id
        ).values_list("id", flat=True)
    )
    assert set(problemi_originari).isdisjoint(problemi_importati)
    assert set(
        await mersenne_backend.persistenza.consegna.Consegna.filter(
            gara_id=gara_importata.id
        ).values_list("inseritore_id", flat=True)
    ) == {importatore.id}
    assert set(
        await mersenne_backend.persistenza.tempo.StatoGara.filter(
            gara_id=gara_importata.id
        ).values_list("amministratore_id", flat=True)
    ) == {importatore.id}
    assert set(
        await mersenne_backend.persistenza.jolly.Jolly.filter(
            gara_id=gara_importata.id
        ).values_list("inseritore_id", flat=True)
    ) == {importatore.id}
    assert (
        await mersenne_backend.persistenza.jolly.Jolly.filter(
            gara_id=gara_importata.id
        ).count()
        == 3
    )
    assert set(
        await mersenne_backend.persistenza.jolly.RevisioneJolly.filter(
            gara_id=gara_importata.id
        ).values_list("inseritore_id", flat=True)
    ) == {importatore.id}
    assert set(
        await mersenne_backend.persistenza.bonus_manuale.BonusManuale.filter(
            gara_id=gara_importata.id
        ).values_list("inseritore_id", flat=True)
    ) == {importatore.id}
    assert set(
        await (mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale)
        .filter(gara_id=gara_importata.id)
        .values_list("inseritore_id", flat=True)
    ) == {importatore.id}
    assert set(
        await mersenne_backend.persistenza.gara.RevisioneGara.filter(
            gara_id=gara_importata.id
        ).values_list("inseritore_id", flat=True)
    ) == {importatore.id}
    assert set(
        await (mersenne_backend.persistenza.problema.RevisioneUnariaProblema)
        .filter(gara_id=gara_importata.id)
        .values_list("inseritore_id", flat=True)
    ) == {importatore.id}
    assert set(
        await (mersenne_backend.persistenza.problema.RevisioneMultiariaProblema)
        .filter(gara_id=gara_importata.id)
        .values_list("inseritore_id", flat=True)
    ) == {importatore.id}
    assert set(
        await (mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra)
        .filter(gara_id=gara_importata.id)
        .values_list("amministratore_id", flat=True)
    ) == {importatore.id}
    assert set(
        await (mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra)
        .filter(gara_id=gara_importata.id)
        .values_list("amministratore_id", flat=True)
    ) == {importatore.id}
    riesportato = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara_importata.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=documento.punto_finale.sequenza, tempo=None
            ),
        )
    ).model_dump(mode="json")
    riesportato_modello = (
        mersenne_backend.io.json.DocumentoJsonNativo.model_validate(riesportato)
    )
    originale = documento.model_dump(mode="json")
    originale.pop("esportato_il")
    riesportato.pop("esportato_il")
    # Il punto corrente oltre l'ultimo evento persistente resta in F.4.
    originale["punto_finale"]["tempo"] = None
    riesportato["punto_finale"]["tempo"] = None
    for atteso, ottenuto in zip(
        documento.cronologia, riesportato_modello.cronologia, strict=True
    ):
        assert _senza_coordinate_evento(
            atteso.evento.model_dump(mode="json")
        ) == _senza_coordinate_evento(ottenuto.evento.model_dump(mode="json"))
        assert vista_di_elemento(documento, atteso) == vista_di_elemento(
            riesportato_modello, ottenuto
        )
    assert _senza_identita_condivisibili(originale) == (
        _senza_identita_condivisibili(riesportato)
    )


@pytest.mark.anyio
async def test_esporta_json_conforme_scenario_canonico(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Confronta l'export con i 29 eventi canonici e tutte le viste."""
    canonico = _documento_canonico()
    canonico_modello = (
        mersenne_backend.io.json.DocumentoJsonNativo.model_validate(canonico)
    )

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

    moduli_orologio = (
        mersenne_backend.api.bonus_manuale,
        mersenne_backend.api.consegna,
        mersenne_backend.api.gara,
        mersenne_backend.api.jolly,
        mersenne_backend.persistenza.tempo,
        mersenne_backend.io.esportazione_json,
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.gara.secrets, "randbelow", lambda _: 100
    )
    for modulo in moduli_orologio:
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
        if valore is not None:
            return valore
        return Orologio.corrente

    monkeypatch.setattr(
        tortoise.timezone, "localtime", localtime_deterministico
    )

    def imposta_tempo(secondi: float) -> None:
        Orologio.corrente = dt.datetime(
            2030, 1, 1, tzinfo=dt.UTC
        ) + dt.timedelta(seconds=secondi)

    async def richiedi(
        metodo: str, percorso: str, **kwargs: object
    ) -> httpx.Response:
        risposta = await getattr(client_amministratore, metodo)(
            percorso, **kwargs
        )
        assert risposta.status_code in {201, 204}
        return risposta

    configurazione = canonico["gara"]["configurazione_iniziale"]
    imposta_tempo(0)
    gara = (
        await richiedi(
            "post",
            "/api/gare",
            json={"nome": "Gara canonica", **configurazione},
        )
    ).json()
    gara_id = gara["id"]
    problemi: list[dict[str, typing.Any]] = []
    for definizione in canonico["problemi"]:
        problemi.append(
            (
                await richiedi(
                    "post",
                    f"/api/gare/{gara_id}/problemi",
                    json={
                        "num": definizione["num"],
                        "nome": definizione["nome"],
                        "risposta_corretta": definizione["risposta_corretta"],
                        "valore_iniziale": definizione["valore_iniziale"],
                    },
                )
            ).json()
        )
    squadre: list[dict[str, typing.Any]] = []
    for definizione in canonico["squadre"]:
        squadre.append(
            (
                await richiedi(
                    "post",
                    f"/api/gare/{gara_id}/squadre",
                    json={
                        "num": definizione["num"],
                        "nome": definizione["nome"],
                        "ospite": definizione["ospite"],
                    },
                )
            ).json()
        )

    riferimenti_squadre = {
        f"squadra:origine:{squadra['num']}": squadra["id"]
        for squadra in squadre
    }
    riferimenti_problemi = {
        f"problema:origine:{problema['num']}": problema["id"]
        for problema in problemi
    }

    def viste_exportate_con_id_orm(
        viste: dict[str, typing.Any],
    ) -> dict[str, list[dict[str, typing.Any]]]:
        """Traduce le viste canoniche nei riferimenti usati dagli endpoint."""
        risultato = copy.deepcopy(viste)
        for voce in risultato["classifica_squadre"]:
            riferimento_squadra = voce.pop("squadra")
            voce["squadra_id"] = riferimenti_squadre[riferimento_squadra]
            premio = voce.pop("premio_problema")
            voce["premio_problema_id"] = (
                None if premio is None else riferimenti_problemi[premio]
            )
        for voce in risultato["stato_problemi"]:
            voce["problema_id"] = riferimenti_problemi[voce.pop("problema")]
            voce["squadra_id"] = riferimenti_squadre[voce.pop("squadra")]
        for voce in risultato["contatori_problemi"]:
            voce["problema_id"] = riferimenti_problemi[voce.pop("problema")]
            voce["per_squadra"] = {
                str(riferimenti_squadre[chiave]): dati
                for chiave, dati in voce["per_squadra"].items()
            }
        for voce in risultato["punteggi_problemi"]:
            voce["problema_id"] = riferimenti_problemi[voce.pop("problema")]
        return risultato

    imposta_tempo(0)
    await richiedi("post", f"/api/gare/{gara_id}/inizia")
    imposta_tempo(20)
    await richiedi("post", f"/api/gare/{gara_id}/sospendi")
    imposta_tempo(50)
    await richiedi("post", f"/api/gare/{gara_id}/riprendi")

    async def consegna(
        tempo: int, squadra: int, problema: int, risposta: int
    ) -> dict[str, typing.Any]:
        imposta_tempo(tempo)
        return (
            await richiedi(
                "post",
                f"/api/gare/{gara_id}/squadre/{squadre[squadra]['id']}"
                "/consegne",
                json={
                    "problema_id": problemi[problema]["id"],
                    "risposta_consegnata": risposta,
                },
            )
        ).json()

    consegna_originaria = await consegna(100, 0, 0, 9999)
    await consegna(110, 1, 0, 1234)
    await consegna(120, 2, 1, 2345)
    imposta_tempo(140)
    jolly = (
        await richiedi(
            "post",
            f"/api/gare/{gara_id}/squadre/{squadre[0]['id']}/jolly",
            json={"problema_id": problemi[1]["id"]},
        )
    ).json()
    imposta_tempo(145)
    await richiedi("post", f"/api/gare/{gara_id}/fine-inserimenti-jolly")
    await consegna(160, 0, 1, 2345)
    imposta_tempo(165)
    bonus = (
        await richiedi(
            "post",
            f"/api/gare/{gara_id}/squadre/{squadre[0]['id']}/bonus-manuali",
            json={"punti": 5},
        )
    ).json()

    imposta_tempo(180)
    await richiedi(
        "post",
        f"/api/gare/{gara_id}/consegne/{consegna_originaria['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 1234},
    )
    imposta_tempo(190)
    await richiedi(
        "post",
        f"/api/gare/{gara_id}/consegne/{consegna_originaria['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 1234,
            "tempo_gara_millisecondi": 150000,
        },
    )
    imposta_tempo(195)
    await richiedi(
        "post",
        f"/api/gare/{gara_id}/consegne/{consegna_originaria['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )
    imposta_tempo(200)
    await richiedi(
        "post",
        f"/api/gare/{gara_id}/jolly/{jolly['id']}/revisioni",
        json={"problema_id": problemi[0]["id"]},
    )
    imposta_tempo(205)
    await richiedi("delete", f"/api/gare/{gara_id}/jolly/{jolly['id']}")
    imposta_tempo(210)
    await richiedi(
        "post",
        f"/api/gare/{gara_id}/bonus-manuali/{bonus['id']}/revisioni",
        json={"punti": 7},
    )
    imposta_tempo(215)
    await richiedi("delete", f"/api/gare/{gara_id}/bonus-manuali/{bonus['id']}")

    imposta_tempo(220)
    await richiedi(
        "post",
        f"/api/gare/{gara_id}/problemi/{problemi[0]['id']}/revisioni-parametri",
        json={"nome": "Problema 1 revisionato"},
    )
    imposta_tempo(225)
    await richiedi(
        "post",
        f"/api/gare/{gara_id}/squadre/{squadre[0]['id']}/revisioni-parametri",
        json={"nome": "Squadra Alfa revisionata"},
    )
    imposta_tempo(230)
    await richiedi(
        "post",
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            "durata_crescita_secondi": 230,
            "bonus_punti_per_ordine_risposte_corrette": [30, 20, 10],
        },
    )
    imposta_tempo(235)
    await richiedi(
        "post",
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"bonus_punti_per_ordine_risposte_corrette": [25, 15, 5]},
    )
    imposta_tempo(240)
    await richiedi(
        "post",
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"bonus_punti_per_soluzione_completa": [60, 45]},
    )
    imposta_tempo(245)
    await richiedi(
        "post",
        f"/api/gare/{gara_id}/problemi/{problemi[0]['id']}/revisioni-parametri",
        json={"num": 2},
    )
    imposta_tempo(250)
    await richiedi(
        "delete", f"/api/gare/{gara_id}/problemi/{problemi[0]['id']}"
    )
    imposta_tempo(255)
    await richiedi(
        "post",
        f"/api/gare/{gara_id}/squadre/{squadre[0]['id']}/revisioni-parametri",
        json={"num": 2},
    )
    imposta_tempo(260)
    await richiedi("delete", f"/api/gare/{gara_id}/squadre/{squadre[0]['id']}")
    imposta_tempo(270)
    await richiedi("post", f"/api/gare/{gara_id}/termina")

    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara_id
        )
    )
    serializzato = documento.model_dump_json()
    documento_riserializzato = mersenne_backend.io.json.valida_documento_json(
        serializzato
    )
    esportato = documento_riserializzato.model_dump(mode="json")
    assert (
        sum(
            elemento["evento"]["persistente"]
            for elemento in esportato["cronologia"]
        )
        == 29
    )
    assert (
        sum(
            not elemento["evento"]["persistente"]
            for elemento in esportato["cronologia"]
        )
        == 7
    )
    virtuali = [
        elemento
        for elemento in esportato["cronologia"]
        if elemento["evento"]["persistente"] is False
    ]
    assert [
        (
            elemento["evento"]["periodo_incremento"],
            elemento["evento"]["punto"]["sequenza"],
            elemento["evento"]["punto"]["tempo"],
        )
        for elemento in virtuali
    ] == [
        (1, 3, "00:00:30.000"),
        (2, 3, "00:01:00.000"),
        (3, 5, "00:01:30.000"),
        (4, 10, "00:02:00.000"),
        (5, 12, "00:02:30.000"),
        (6, 17, "00:03:00.000"),
        (7, 23, "00:03:30.000"),
    ]
    assert canonico["gara"]["nome"] == esportato["gara"]["nome"]
    assert (
        canonico["gara"]["configurazione_iniziale"]
        == esportato["gara"]["configurazione_iniziale"]
    )
    assert (
        canonico["gara"]["chiave_sorteggio"]
        == esportato["gara"]["chiave_sorteggio"]
    )
    assert (
        _senza_identita_condivisibili(canonico)["squadre"]
        == (_senza_identita_condivisibili(esportato)["squadre"])
    )
    assert (
        _senza_identita_condivisibili(canonico)["problemi"]
        == (_senza_identita_condivisibili(esportato)["problemi"])
    )
    assert esportato["punto_finale"] == canonico["punto_finale"]

    eventi_canonici = {
        elemento["evento"]["sequenza"]: elemento
        for elemento in canonico["cronologia"]
        if elemento["evento"].get("persistente") is True
    }
    eventi_esportati = {
        elemento["evento"]["sequenza"]: elemento
        for elemento in esportato["cronologia"]
        if elemento["evento"].get("persistente") is True
    }
    assert set(eventi_esportati) == set(range(1, 30))
    viste_esportate_per_sequenza = {
        elemento.evento.sequenza: vista_di_elemento(
            documento_riserializzato, elemento
        ).model_dump(mode="json")
        for elemento in documento_riserializzato.cronologia
        if elemento.evento.persistente
    }
    viste_canoniche_per_sequenza = {
        elemento.evento.sequenza: vista_di_elemento(
            canonico_modello, elemento
        ).model_dump(mode="json")
        for elemento in canonico_modello.cronologia
        if elemento.evento.persistente
    }
    confronti_viste = 0
    for sequenza in range(1, 30):
        atteso = eventi_canonici[sequenza]
        effettivo = eventi_esportati[sequenza]
        assert _senza_coordinate_evento(atteso["evento"]) == (
            _senza_coordinate_evento(effettivo["evento"])
        )
        for nome_vista in (
            "classifica_squadre",
            "stato_problemi",
            "contatori_problemi",
            "punteggi_problemi",
        ):
            assert (
                viste_canoniche_per_sequenza[sequenza][nome_vista]
                == viste_esportate_per_sequenza[sequenza][nome_vista]
            ), (sequenza, nome_vista)
            confronti_viste += 1
    assert confronti_viste == 116
    confronti_viste_virtuali = 0
    virtuale_canonica = next(
        elemento
        for elemento in canonico_modello.cronologia
        if not elemento.evento.persistente
    )
    virtuale_esportata = next(
        elemento
        for elemento in virtuali
        if elemento["evento"]["periodo_incremento"] == 4
    )
    virtuale_esportata_modello = next(
        elemento
        for elemento in documento_riserializzato.cronologia
        if not elemento.evento.persistente
        and elemento.evento.periodo_incremento == 4
    )
    assert virtuale_esportata["evento"] == virtuale_canonica.evento.model_dump(
        mode="json"
    )
    for nome_vista in (
        "classifica_squadre",
        "stato_problemi",
        "contatori_problemi",
        "punteggi_problemi",
    ):
        assert (
            vista_di_elemento(canonico_modello, virtuale_canonica).model_dump(
                mode="json"
            )[nome_vista]
            == vista_di_elemento(
                documento_riserializzato, virtuale_esportata_modello
            ).model_dump(mode="json")[nome_vista]
        )
        confronti_viste_virtuali += 1
    for virtuale in virtuali:
        if virtuale["evento"]["periodo_incremento"] == 4:
            continue
        elemento_virtuale = next(
            elemento
            for elemento in documento_riserializzato.cronologia
            if not elemento.evento.persistente
            and elemento.evento.periodo_incremento
            == virtuale["evento"]["periodo_incremento"]
        )
        viste = viste_exportate_con_id_orm(
            vista_di_elemento(
                documento_riserializzato, elemento_virtuale
            ).model_dump(mode="json")
        )
        punto_virtuale = virtuale["evento"]["punto"]
        for nome_vista, nome_vista_json in (
            ("classifica-squadre", "classifica_squadre"),
            ("stato-problemi", "stato_problemi"),
            ("contatori-problemi", "contatori_problemi"),
            ("punteggi-problemi", "punteggi_problemi"),
        ):
            risposta = await client_amministratore.post(
                f"/api/gare/{gara_id}/{nome_vista}/incrementale",
                json={"punto_finale": punto_virtuale},
            )
            assert risposta.json()["dati"] == viste[nome_vista_json]
            confronti_viste_virtuali += 1
    assert confronti_viste_virtuali == 28
    assert len(esportato["cronologia"]) == 36
    assert confronti_viste + confronti_viste_virtuali == 144
    incrementale = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara_id,
            mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=10),
            mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=11),
        )
    ).model_dump(mode="json")
    incrementale_modello = (
        mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
            incrementale
        )
    )
    incrementale_canonico = _documento_incrementale_canonico()
    incrementale_canonico_modello = (
        mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
            incrementale_canonico
        )
    )
    eventi_incrementali = incrementale["cronologia"]
    eventi_incrementali_canonici = incrementale_canonico["cronologia"]
    assert len(eventi_incrementali) == 2
    assert len(eventi_incrementali_canonici) == 2
    assert (
        incrementale["punto_iniziale"]
        == incrementale_canonico["punto_iniziale"]
    )
    assert incrementale["punto_finale"] == incrementale_canonico["punto_finale"]
    confronti_incrementali = 0
    for atteso, effettivo, atteso_modello, effettivo_modello in zip(
        eventi_incrementali_canonici,
        eventi_incrementali,
        incrementale_canonico_modello.cronologia,
        incrementale_modello.cronologia,
        strict=True,
    ):
        assert _senza_coordinate_evento(atteso["evento"]) == (
            _senza_coordinate_evento(effettivo["evento"])
        )
        for nome_vista in (
            "classifica_squadre",
            "stato_problemi",
            "contatori_problemi",
            "punteggi_problemi",
        ):
            assert (
                vista_di_elemento(
                    incrementale_canonico_modello, atteso_modello
                ).model_dump(mode="json")[nome_vista]
                == vista_di_elemento(
                    incrementale_modello, effettivo_modello
                ).model_dump(mode="json")[nome_vista]
            )
            confronti_incrementali += 1
    assert confronti_incrementali == 8

    punto_virtuale_iniziale = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=10
    )
    punto_consegna_finale = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=11
    )
    incrementale_virtuale_consegna = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara_id, punto_virtuale_iniziale, punto_consegna_finale
        )
    )
    assert incrementale_virtuale_consegna.punto_iniziale is not None
    assert incrementale_virtuale_consegna.punto_iniziale.sequenza == 10
    assert incrementale_virtuale_consegna.punto_finale.sequenza == 11
    assert len(incrementale_virtuale_consegna.cronologia) == 2
    virtuale_incrementale, consegna_incrementale = (
        incrementale_virtuale_consegna.cronologia
    )
    evento_virtuale_incrementale = virtuale_incrementale.evento
    assert isinstance(
        evento_virtuale_incrementale,
        mersenne_backend.io.json.EventoAvanzamentoTempo,
    )
    assert evento_virtuale_incrementale.periodo_incremento == 4
    assert evento_virtuale_incrementale.punto.tempo == dt.timedelta(seconds=120)
    assert _senza_coordinate_evento(
        consegna_incrementale.evento.model_dump(mode="json")
    ) == _senza_coordinate_evento(eventi_canonici[11]["evento"])
    assert virtuale_incrementale.viste is not None
    assert consegna_incrementale.variazioni_viste is not None
    assert vista_di_elemento(
        incrementale_virtuale_consegna, virtuale_incrementale
    ) == vista_di_elemento(documento_riserializzato, virtuale_esportata_modello)
    elemento_consegna_canonico = next(
        elemento
        for elemento in documento_riserializzato.cronologia
        if elemento.evento.persistente and elemento.evento.sequenza == 11
    )
    assert vista_di_elemento(
        incrementale_virtuale_consegna, consegna_incrementale
    ) == vista_di_elemento(documento_riserializzato, elemento_consegna_canonico)
    assert (
        consegna_incrementale.variazioni_viste
        == elemento_consegna_canonico.variazioni_viste
    )
    vista_virtuale_incrementale = vista_di_elemento(
        incrementale_virtuale_consegna, virtuale_incrementale
    )
    vista_consegna_incrementale = vista_di_elemento(
        incrementale_virtuale_consegna, consegna_incrementale
    )
    assert (
        next(
            voce
            for voce in vista_virtuale_incrementale.classifica_squadre
            if voce.squadra == "squadra:origine:2"
        ).punteggio_totale
        == 71
    )
    assert (
        next(
            voce
            for voce in vista_consegna_incrementale.classifica_squadre
            if voce.squadra == "squadra:origine:1"
        ).punteggio_totale
        == 106
    )
    stato_jolly_consegna = next(
        stato
        for stato in vista_consegna_incrementale.stato_problemi
        if stato.squadra == "squadra:origine:1"
        and stato.problema == "problema:origine:2"
    )
    assert stato_jolly_consegna.ha_jolly
    assert stato_jolly_consegna.jolly_utilizzato

    incrementale_assegnazioni = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara_id,
            mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=7),
            mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=10),
        )
    )
    incrementale_assegnazioni_modello = (
        mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
            incrementale_assegnazioni.model_dump(mode="json")
        )
    )
    sequenze_incrementali = [
        elemento.evento.sequenza
        for elemento in incrementale_assegnazioni_modello.cronologia
    ]
    assert sequenze_incrementali == [8, 9, 10]
    assert [
        elemento.evento.tipo
        for elemento in incrementale_assegnazioni_modello.cronologia
    ] == ["jolly", "jolly", "fine_inserimento_jolly"]
    evento_jolly_squadra_due = incrementale_assegnazioni_modello.cronologia[
        0
    ].evento
    evento_jolly_squadra_tre = incrementale_assegnazioni_modello.cronologia[
        1
    ].evento
    assert isinstance(
        evento_jolly_squadra_due, mersenne_backend.io.json.EventoJolly
    )
    assert isinstance(
        evento_jolly_squadra_tre, mersenne_backend.io.json.EventoJolly
    )
    assert [
        evento_jolly_squadra_due.squadra,
        evento_jolly_squadra_tre.squadra,
    ] == ["squadra:origine:2", "squadra:origine:3"]
    assert [
        evento_jolly_squadra_due.problema,
        evento_jolly_squadra_tre.problema,
    ] == ["problema:origine:1", "problema:origine:1"]
    assert incrementale_assegnazioni_modello.cronologia[0].viste is not None
    assert (
        incrementale_assegnazioni_modello.cronologia[1].variazioni_viste
        is not None
    )
    variazioni_chiusura = incrementale_assegnazioni_modello.cronologia[
        2
    ].variazioni_viste
    assert variazioni_chiusura is not None
    assert variazioni_chiusura.model_dump(mode="json", exclude_none=True) == {}

    viste_complete_per_sequenza = {}
    for elemento in documento_riserializzato.cronologia:
        if not elemento.evento.persistente:
            continue
        sequenza_evento = elemento.evento.sequenza
        assert sequenza_evento is not None
        viste_complete_per_sequenza[sequenza_evento] = vista_di_elemento(
            documento_riserializzato, elemento
        )
    for elemento_incrementale in incrementale_assegnazioni_modello.cronologia:
        viste_incrementali = vista_di_elemento(
            incrementale_assegnazioni_modello, elemento_incrementale
        )
        sequenza = elemento_incrementale.evento.sequenza
        assert sequenza is not None
        viste_complete = viste_complete_per_sequenza[sequenza]
        assert viste_incrementali == viste_complete
        viste_attese = viste_exportate_con_id_orm(
            viste_incrementali.model_dump(mode="json")
        )
        punto_storico = {"sequenza": sequenza}
        for nome_vista, campo_json in (
            ("classifica-squadre", "classifica_squadre"),
            ("stato-problemi", "stato_problemi"),
            ("contatori-problemi", "contatori_problemi"),
            ("punteggi-problemi", "punteggi_problemi"),
        ):
            risposta = await client_amministratore.post(
                f"/api/gare/{gara_id}/{nome_vista}/incrementale",
                json={"punto_finale": punto_storico},
            )
            assert risposta.status_code == 200
            assert risposta.json()["dati"] == viste_attese[campo_json]
    vista_precedente_assegnazioni = viste_complete_per_sequenza[7]
    stato_precedente_assegnazioni = vista_precedente_assegnazioni.stato_problemi
    assert next(
        stato
        for stato in stato_precedente_assegnazioni
        if stato.squadra == "squadra:origine:1"
        and stato.problema == "problema:origine:2"
    ).ha_jolly
    assert not any(
        stato.ha_jolly
        for stato in stato_precedente_assegnazioni
        if stato.problema == "problema:origine:1"
    )
    viste_precedenti = viste_exportate_con_id_orm(
        vista_precedente_assegnazioni.model_dump(mode="json")
    )
    for nome_vista, campo_json in (
        ("classifica-squadre", "classifica_squadre"),
        ("stato-problemi", "stato_problemi"),
        ("contatori-problemi", "contatori_problemi"),
        ("punteggi-problemi", "punteggi_problemi"),
    ):
        risposta = await client_amministratore.post(
            f"/api/gare/{gara_id}/{nome_vista}/incrementale",
            json={"punto_finale": {"sequenza": 7}},
        )
        assert risposta.status_code == 200
        assert risposta.json()["dati"] == viste_precedenti[campo_json]
    viste_prima_chiusura = viste_complete_per_sequenza[9].model_dump(
        mode="json"
    )
    viste_dopo_chiusura = viste_complete_per_sequenza[10].model_dump(
        mode="json"
    )
    assert viste_prima_chiusura == viste_dopo_chiusura
    classifica_al_pareggio = viste_complete_per_sequenza[19].classifica_squadre
    assert [
        (voce.posizione, voce.squadra, voce.punteggio_totale)
        for voce in classifica_al_pareggio
    ] == [
        (1, "squadra:origine:1", 72),
        (2, "squadra:origine:2", 72),
        (3, "squadra:origine:3", 72),
    ]

    def senza_viste(documento: dict[str, object]) -> dict[str, object]:
        risultato = copy.deepcopy(documento)
        risultato.pop("esportato_il")
        cronologia = risultato["cronologia"]
        if not isinstance(cronologia, list):
            raise AssertionError("Cronologia non rappresentata come lista")
        for elemento in cronologia:
            if not isinstance(elemento, dict):
                raise AssertionError("Elemento della cronologia non valido")
            elemento.pop("viste", None)
            elemento.pop("variazioni_viste", None)
        return risultato

    punto_completo = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=29, tempo=dt.timedelta(seconds=270)
    )
    with unittest.mock.patch.object(
        mersenne_backend.io.esportazione_json,
        "_viste",
        new=unittest.mock.AsyncMock(
            wraps=mersenne_backend.io.esportazione_json._viste
        ),
    ) as viste_sorgente:
        sorgente_completo = (
            await (
                mersenne_backend.io.esportazione_json._esporta_json_sorgente_completo
            )(gara_id, punto_completo)
        ).model_dump(mode="json")
        assert viste_sorgente.call_count == 0

        arricchito_completo = (
            await mersenne_backend.io.esportazione_json.esporta_json_completo(
                gara_id, punto_completo
            )
        ).model_dump(mode="json")
        assert viste_sorgente.call_count == len(
            arricchito_completo["cronologia"]
        )
        sorgente_completo.pop("esportato_il")
    assert sorgente_completo == senza_viste(arricchito_completo)

    punto_iniziale = mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=10)
    punto_finale = mersenne_backend.dominio.punto_gara.PuntoGara(sequenza=23)
    with unittest.mock.patch.object(
        mersenne_backend.io.esportazione_json,
        "_viste",
        new=unittest.mock.AsyncMock(
            wraps=mersenne_backend.io.esportazione_json._viste
        ),
    ) as viste_sorgente:
        sorgente_incrementale = (
            await (
                mersenne_backend.io.esportazione_json._esporta_json_sorgente_incrementale
            )(gara_id, punto_iniziale, punto_finale)
        ).model_dump(mode="json")
        assert viste_sorgente.call_count == 0

        arricchito_incrementale = (
            await (
                mersenne_backend.io.esportazione_json.esporta_json_incrementale
            )(gara_id, punto_iniziale, punto_finale)
        ).model_dump(mode="json")
        assert viste_sorgente.call_count == len(
            arricchito_incrementale["cronologia"]
        )
        sorgente_incrementale.pop("esportato_il")
    assert sorgente_incrementale == senza_viste(arricchito_incrementale)


@pytest.mark.anyio
async def test_gara_importata_prosegue_con_le_api_e_le_catene(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una gara importata assegna sequenze e predecessori alle API.

    Le operazioni successive devono proseguire le catene senza collisioni.
    """
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Prosecuzione importata"}
        )
    ).json()
    (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    documento_vuoto = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"]
        )
    )
    gara_origine = await mersenne_backend.persistenza.gara.Gara.get(
        id=gara["id"]
    )
    squadra_origine = await mersenne_backend.persistenza.squadra.Squadra.get(
        gara_id=gara["id"]
    )
    importatore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-prosecuzione",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    gara_importata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento_vuoto.model_dump_json(), importatore.id
        )
    )
    gara_importata_persistita = await (
        mersenne_backend.persistenza.gara.Gara.get(id=gara_importata.id)
    )
    squadra_importata_originaria = await (
        mersenne_backend.persistenza.squadra.Squadra.get(
            gara_id=gara_importata.id, num=1
        )
    )
    assert (
        gara_importata_persistita.chiave_sorteggio
        == gara_origine.chiave_sorteggio
    )
    assert (
        squadra_importata_originaria.chiave_sorteggio
        == squadra_origine.chiave_sorteggio
    )
    nuova_squadra = await client_amministratore.post(
        f"/api/gare/{gara_importata.id}/squadre",
        json={"num": 2, "nome": "Squadra nuova"},
    )
    assert nuova_squadra.status_code == 201
    assert nuova_squadra.json()["id"] != squadra_importata_originaria.id
    assert nuova_squadra.json()["id"] > squadra_importata_originaria.id
    nuova_squadra_persistita = await (
        mersenne_backend.persistenza.squadra.Squadra.get(
            id=nuova_squadra.json()["id"]
        )
    )
    assert (
        nuova_squadra_persistita.chiave_sorteggio
        > squadra_importata_originaria.chiave_sorteggio
    )
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_importata.id}/inizia"
        )
    ).status_code == 204
    squadra_importata = await (
        mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=gara_importata.id, num=1
        ).get()
    )
    problema_importato = await (
        mersenne_backend.persistenza.problema.Problema.filter(
            gara_id=gara_importata.id
        ).get()
    )
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_importata.id}/squadre/{squadra_importata.id}"
        "/consegne",
        json={"problema_id": problema_importato.id, "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201
    assert consegna.json()["sequenza"] == 2

    gara_con_evento = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Catena importata"}
        )
    ).json()
    problema_con_evento = (
        await client_amministratore.post(
            f"/api/gare/{gara_con_evento['id']}/problemi",
            json={"nome": "Problema catena", "risposta_corretta": 42},
        )
    ).json()
    squadra_con_evento = (
        await client_amministratore.post(
            f"/api/gare/{gara_con_evento['id']}/squadre",
            json={"num": 1, "nome": "Squadra catena"},
        )
    ).json()
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_con_evento['id']}/inizia"
        )
    ).status_code == 204
    consegna_originaria = await client_amministratore.post(
        f"/api/gare/{gara_con_evento['id']}/squadre/{squadra_con_evento['id']}"
        "/consegne",
        json={
            "problema_id": problema_con_evento["id"],
            "risposta_consegnata": 1,
        },
    )
    assert consegna_originaria.status_code == 201
    prima_revisione = await client_amministratore.post(
        f"/api/gare/{gara_con_evento['id']}/consegne/"
        f"{consegna_originaria.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 2},
    )
    assert prima_revisione.status_code == 201
    assert prima_revisione.json()["sequenza"] == 3
    documento_con_evento = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara_con_evento["id"]
        )
    )
    gara_catena_importata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento_con_evento.model_dump_json(), importatore.id
        )
    )
    consegna_importata = await (
        mersenne_backend.persistenza.consegna.Consegna.filter(
            gara_id=gara_catena_importata.id
        ).get()
    )
    revisione = await client_amministratore.post(
        f"/api/gare/{gara_catena_importata.id}/consegne/"
        f"{consegna_importata.id}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )
    assert revisione.status_code == 201
    assert revisione.json()["sequenza"] == 4
    revisioni_persistite = await (
        mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
            gara_id=gara_catena_importata.id
        ).order_by("sequenza")
    )
    assert len(revisioni_persistite) == 2
    assert revisioni_persistite[0].__dict__["revisione_precedente_id"] is None
    assert (
        revisioni_persistite[1].__dict__["revisione_precedente_id"]
        == revisioni_persistite[0].id
    )
    documento_proseguito = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara_catena_importata.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=4, tempo=None
            ),
        )
    )
    revisione_esportata = next(
        elemento.evento
        for elemento in documento_proseguito.cronologia
        if elemento.evento.sequenza == 4
    )
    assert (
        typing.cast(
            "mersenne_backend.io.json.EventoRevisioneConsegna",
            revisione_esportata,
        ).snapshot.risposta_consegnata
        == 42
    )
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_catena_importata.id
        ).values_list("ultima", flat=True)
        == 4
    )


@pytest.mark.anyio
async def test_allocatore_chiave_gestisce_il_massimo_importato(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una chiave massima non impedisce di assegnare una chiave libera."""

    class Orologio(dt.datetime):
        @classmethod
        def now(cls, tz: dt.tzinfo | None = None) -> typing.Self:
            valore = dt.datetime(2030, 1, 1, 0, 5, tzinfo=dt.UTC)
            return typing.cast(
                "typing.Self", valore if tz is None else valore.astimezone(tz)
            )

    class OrologioModulo:
        datetime = Orologio

        def __getattr__(self, nome: str) -> object:
            return getattr(dt, nome)

    monkeypatch.setattr(
        mersenne_backend.persistenza.identita,
        "ora_corrente_utc",
        lambda: Orologio.now(dt.UTC),
    )
    monkeypatch.setattr(
        mersenne_backend.persistenza.tempo, "dt", OrologioModulo()
    )
    documento = _documento_canonico()
    squadre = typing.cast("list[dict[str, typing.Any]]", documento["squadre"])
    squadre[-1]["chiave_sorteggio"] = 2_147_483_647
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    gara = await mersenne_backend.io.importazione_json.importa_json_completo(
        documento, amministratore.id, verifica_viste=False
    )
    creazione = await client_amministratore.post(
        f"/api/gare/{gara.id}/squadre", json={"num": 4, "nome": "Squadra nuova"}
    )
    assert creazione.status_code == 201
    nuova_chiave = (
        await mersenne_backend.persistenza.squadra.Squadra.get(
            id=creazione.json()["id"]
        )
    ).chiave_sorteggio
    assert 1 <= nuova_chiave <= 2_147_483_647
    tutte = await mersenne_backend.persistenza.squadra.Squadra.filter(
        gara_id=gara.id
    ).values_list("chiave_sorteggio", flat=True)
    assert len(tutte) == len(set(tutte)) == 4
    assert nuova_chiave != 2_147_483_647

    fallita = await client_amministratore.post(
        f"/api/gare/{gara.id}/squadre", json={"num": 6, "nome": "Non creata"}
    )
    assert fallita.status_code == 422
    assert (
        await mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=gara.id
        ).count()
        == 4
    )
    esportato = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara.id
        )
    )
    validato = mersenne_backend.io.json.valida_documento_json(
        esportato.model_dump_json()
    )
    chiavi_esportate = [
        definizione.chiave_sorteggio for definizione in validato.squadre
    ]
    assert sorted(chiavi_esportate) == sorted(tutte)

    gara_piena = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara con chiavi piene"
    )
    for numero in (1, 2, 3):
        await mersenne_backend.persistenza.squadra.Squadra.create(
            gara_id=gara_piena.id,
            num=numero,
            nome=f"Squadra {numero}",
            chiave_sorteggio=numero,
        )
    monkeypatch.setattr(
        mersenne_backend.persistenza.squadra, "CHIAVE_SORTEGGIO_MASSIMA", 3
    )
    with pytest.raises(ValueError, match="chiavi di sorteggio disponibili"):
        async with tortoise.transactions.in_transaction() as connessione:
            await mersenne_backend.persistenza.squadra.assegna_chiave_sorteggio(
                gara_piena.id, connessione
            )

    gara_invalida = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara con chiave invalida"
    )
    await mersenne_backend.persistenza.squadra.Squadra.create(
        gara_id=gara_invalida.id,
        num=1,
        nome="Squadra invalida",
        chiave_sorteggio=0,
    )
    with pytest.raises(ValueError, match="fuori intervallo"):
        async with tortoise.transactions.in_transaction() as connessione:
            await mersenne_backend.persistenza.squadra.assegna_chiave_sorteggio(
                gara_invalida.id, connessione
            )


@pytest.mark.anyio
async def test_esporta_json_gara_senza_eventi_usa_la_sequenza_zero(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una gara senza eventi persistenti è esportabile al punto zero."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara vuota"}
        )
    ).json()
    problema = await client_amministratore.post(
        f"/api/gare/{gara['id']}/problemi",
        json={"num": 1, "nome": "Problema vuoto", "risposta_corretta": 42},
    )
    squadra = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre",
        json={"num": 1, "nome": "Squadra vuota"},
    )
    assert problema.status_code == 201
    assert squadra.status_code == 201
    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"]
        )
    )

    assert documento.punto_finale.sequenza == 0
    assert documento.punto_finale.tempo is None
    validato = mersenne_backend.io.json.valida_documento_json(
        documento.model_dump_json()
    )
    assert validato.punto_finale.sequenza == 0
    assert validato.punto_finale.tempo is None
    assert validato.cronologia == []
    assert validato.problemi[0].nome == "Problema vuoto"
    assert validato.squadre[0].nome == "Squadra vuota"
    with pytest.raises(ValueError):
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=None, tempo=dt.timedelta(seconds=1)
            ),
        )


@pytest.mark.anyio
async def test_esporta_json_con_revisione_strutturale_pre_avvio(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Le revisioni strutturali pre-avvio conservano il tempo nullo."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Pre-avvio"}
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    revisione = await client_amministratore.post(
        f"/api/gare/{gara['id']}/problemi/{problema['id']}/revisioni-parametri",
        json={"nome": "Problema pre-avvio"},
    )
    assert revisione.status_code == 201

    storico = await mersenne_backend.io.esportazione_json.esporta_json_completo(
        gara["id"],
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=revisione.json()["sequenza"], tempo=None
        ),
    )
    assert storico.punto_finale.tempo is None
    evento_storico = typing.cast(
        "mersenne_backend.io.json.EventoRevisioneProblema",
        storico.cronologia[0].evento,
    )
    assert evento_storico.tempo_registrazione is None
    mersenne_backend.io.json.valida_documento_json(storico.model_dump_json())

    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201
    corrente = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"]
        )
    )
    assert corrente.punto_finale.tempo is not None
    mersenne_backend.io.json.valida_documento_json(corrente.model_dump_json())
    storico_dopo = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=revisione.json()["sequenza"], tempo=None
            ),
        )
    )
    revisione_successiva = await client_amministratore.post(
        f"/api/gare/{gara['id']}/problemi/{problema['id']}/revisioni-parametri",
        json={"nome": "Problema dopo il punto storico"},
    )
    assert revisione_successiva.status_code == 201
    storico_dopo_revisione = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=revisione.json()["sequenza"], tempo=None
            ),
        )
    )
    storico_serializzato = storico.model_dump(mode="json")
    storico_dopo_serializzato = storico_dopo.model_dump(mode="json")
    storico_dopo_revisione_serializzato = storico_dopo_revisione.model_dump(
        mode="json"
    )
    storico_serializzato.pop("esportato_il")
    storico_dopo_serializzato.pop("esportato_il")
    storico_dopo_revisione_serializzato.pop("esportato_il")
    assert storico_dopo_serializzato == storico_serializzato
    assert storico_dopo_revisione_serializzato == storico_serializzato


@pytest.mark.anyio
async def test_esporta_json_normalizza_punto_con_precisione_submillisecondo(
    client_amministratore: httpx.AsyncClient,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
) -> None:
    """Un punto persistente submillisecondo si riusa dopo la normalizzazione."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Precisione"}
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"num": 1, "nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    base = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara_id=gara["id"],
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=base,
    )
    await crea_evento_sintetico(
        mersenne_backend.persistenza.consegna.Consegna,
        gara_id=gara["id"],
        squadra_id=squadra["id"],
        problema_id=problema["id"],
        inseritore_id=1,
        risposta_consegnata=42,
        tempo_gara_millisecondi=70123,
        avvenuto_il=base + dt.timedelta(seconds=70, microseconds=123456),
    )
    punto = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=2, tempo=dt.timedelta(seconds=70, microseconds=123456)
    )
    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"], punto
        )
    )
    assert documento.punto_finale.tempo == dt.timedelta(
        seconds=70, milliseconds=123
    )
    riutilizzato = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=70, milliseconds=123)
            ),
        )
    )
    assert riutilizzato.punto_finale == documento.punto_finale
    viste_documento = vista_di_elemento(
        documento, documento.cronologia[0]
    ).model_dump(mode="json")
    viste_riutilizzate = vista_di_elemento(
        riutilizzato, riutilizzato.cronologia[0]
    ).model_dump(mode="json")
    for nome_vista in (
        "classifica_squadre",
        "stato_problemi",
        "contatori_problemi",
        "punteggi_problemi",
    ):
        assert viste_riutilizzate[nome_vista] == viste_documento[nome_vista]
    with pytest.raises(ValueError):
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=2, tempo=dt.timedelta(seconds=70, milliseconds=122)
            ),
        )
    serializzato = documento.model_dump_json()
    validato = mersenne_backend.io.json.valida_documento_json(serializzato)
    assert validato.punto_finale.tempo == documento.punto_finale.tempo


@pytest.mark.anyio
async def test_exporter_json_rifiuta_modelli_incompatibili(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """I quattro confini degli exporter verificano il modello prodotto."""

    async def restituisci_oggetto(*args: object, **kwargs: object) -> object:
        del args, kwargs
        return object()

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_json,
        "_esporta_json_completo",
        restituisci_oggetto,
    )
    with pytest.raises(TypeError, match="documento arricchito"):
        await mersenne_backend.io.esportazione_json.esporta_json_completo(1)
    with pytest.raises(TypeError, match="modello sorgente"):
        await (
            mersenne_backend.io.esportazione_json._esporta_json_sorgente_completo
        )(1)

    monkeypatch.setattr(
        mersenne_backend.io.esportazione_json,
        "_esporta_json_incrementale",
        restituisci_oggetto,
    )
    with pytest.raises(TypeError, match="documento arricchito"):
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(1)
    with pytest.raises(TypeError, match="modello sorgente"):
        await (
            mersenne_backend.io.esportazione_json._esporta_json_sorgente_incrementale
        )(1)


@pytest.mark.anyio
async def test_incrementale_json_rappresenta_jolly_d_ufficio_ai_confini(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'export incrementale associa il jolly d'ufficio al suo evento."""
    gara = (
        await client_amministratore.post(
            "/api/gare",
            json={"nome": "Jolly incrementale", "durata_crescita_secondi": 0},
        )
    ).json()
    problema_uno = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema uno", "risposta_corretta": 41},
        )
    ).json()
    problema_due = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema due", "risposta_corretta": 42},
        )
    ).json()
    squadra_volontaria = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Volontaria"},
        )
    ).json()
    squadra_mancante = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 2, "nome": "Senza scelta"},
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    jolly_volontario = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra_volontaria['id']}/jolly",
        json={"problema_id": problema_due["id"]},
    )
    assert jolly_volontario.status_code == 201
    risposta_volontaria = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra_volontaria['id']}/consegne",
        json={"problema_id": problema_due["id"], "risposta_consegnata": 42},
    )
    assert risposta_volontaria.status_code == 201
    risposta_precedente = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra_mancante['id']}/consegne",
        json={"problema_id": problema_uno["id"], "risposta_consegnata": 41},
    )
    assert risposta_precedente.status_code == 201
    sequenza_precedente = risposta_precedente.json()["sequenza"]

    def punto(sequenza: int) -> mersenne_backend.dominio.punto_gara.PuntoGara:
        return mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=sequenza, tempo=None
        )

    async def vista_completa(sequenza: int) -> mersenne_backend.io.json.Viste:
        documento = await (
            mersenne_backend.io.esportazione_json.esporta_json_completo
        )(gara["id"], punto(sequenza))
        viste = list(
            mersenne_backend.io.json.ricostruisci_viste(documento.cronologia)
        )
        if not viste:
            raise AssertionError("L'export completo non contiene viste")
        return viste[-1]

    async def vista_incrementale(
        documento: mersenne_backend.io.json.DocumentoJsonNativo,
    ) -> mersenne_backend.io.json.Viste:
        viste = list(
            mersenne_backend.io.json.ricostruisci_viste(documento.cronologia)
        )
        if not viste:
            raise AssertionError("L'export incrementale non contiene viste")
        return viste[-1]

    prima_assegnazione = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"], punto_finale=punto(sequenza_precedente)
        )
    )
    assert prima_assegnazione.punto_iniziale is not None
    assert prima_assegnazione.punto_iniziale.sequenza == 0
    assert prima_assegnazione.punto_iniziale.tempo is None
    assert prima_assegnazione.cronologia
    assert prima_assegnazione.cronologia[0].viste is not None
    assert all(
        elemento.evento.tipo != "fine_inserimento_jolly"
        for elemento in prima_assegnazione.cronologia
    )
    viste_pre_assegnazione = await vista_incrementale(prima_assegnazione)
    assert viste_pre_assegnazione == await vista_completa(sequenza_precedente)
    riferimento_squadra_mancante = f"squadra:origine:{squadra_mancante['id']}"
    riferimento_problema_uno = f"problema:origine:{problema_uno['id']}"
    stato_pre_assegnazione = next(
        elemento
        for elemento in viste_pre_assegnazione.stato_problemi
        if elemento.squadra == riferimento_squadra_mancante
        and elemento.problema == riferimento_problema_uno
    )
    classifica_pre_assegnazione = next(
        elemento
        for elemento in viste_pre_assegnazione.classifica_squadre
        if elemento.squadra == riferimento_squadra_mancante
    )
    assert stato_pre_assegnazione.ha_jolly is False
    assert stato_pre_assegnazione.jolly_utilizzato is False
    assert classifica_pre_assegnazione.punti_problemi == 20

    chiusura_risposta = await client_amministratore.post(
        f"/api/gare/{gara['id']}/fine-inserimenti-jolly"
    )
    assert chiusura_risposta.status_code == 204
    jolly_persistiti = await mersenne_backend.persistenza.jolly.Jolly.filter(
        gara_id=gara["id"]
    ).order_by("sequenza")
    jolly_ufficio = next(
        elemento
        for elemento in jolly_persistiti
        if elemento.__dict__["squadra_id"] == squadra_mancante["id"]
    )
    evento_chiusura = await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara["id"],
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
    ).get()
    assert len(jolly_persistiti) == 2
    assert jolly_persistiti[0].id == jolly_volontario.json()["id"]
    assert jolly_ufficio.problema_id == problema_uno["id"]
    assert sequenza_precedente < jolly_ufficio.sequenza
    assert jolly_ufficio.sequenza < evento_chiusura.sequenza

    dopo_assegnazione = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"],
            punto(sequenza_precedente),
            punto(jolly_ufficio.sequenza),
        )
    )
    eventi_assegnazione = [
        elemento
        for elemento in dopo_assegnazione.cronologia
        if elemento.evento.sequenza == jolly_ufficio.sequenza
    ]
    assert len(eventi_assegnazione) == 1
    assert eventi_assegnazione[0].evento.tipo == "jolly"
    evento_assegnazione = eventi_assegnazione[0].evento
    assert evento_assegnazione.squadra == riferimento_squadra_mancante
    assert evento_assegnazione.problema == riferimento_problema_uno
    assert riferimento_squadra_mancante != next(
        elemento.evento.squadra
        for elemento in prima_assegnazione.cronologia
        if elemento.evento.tipo == "jolly"
    )
    assert riferimento_problema_uno != next(
        elemento.evento.problema
        for elemento in prima_assegnazione.cronologia
        if elemento.evento.tipo == "jolly"
    )
    assert eventi_assegnazione[0].viste is not None
    assert all(
        elemento.evento.tipo != "fine_inserimento_jolly"
        for elemento in dopo_assegnazione.cronologia
    )
    viste_assegnazione = await vista_incrementale(dopo_assegnazione)
    stato_assegnazione = next(
        elemento
        for elemento in viste_assegnazione.stato_problemi
        if elemento.squadra == riferimento_squadra_mancante
        and elemento.problema == riferimento_problema_uno
    )
    classifica_assegnazione = next(
        elemento
        for elemento in viste_assegnazione.classifica_squadre
        if elemento.squadra == riferimento_squadra_mancante
    )
    assert stato_assegnazione.ha_jolly is True
    assert stato_assegnazione.jolly_utilizzato is False
    assert classifica_assegnazione.punti_problemi == 20
    assert viste_assegnazione == await vista_completa(jolly_ufficio.sequenza)

    cronologia_fino_assegnazione = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"], punto_finale=punto(jolly_ufficio.sequenza)
        )
    )
    indice_assegnazione = next(
        indice
        for indice, elemento in enumerate(
            cronologia_fino_assegnazione.cronologia
        )
        if elemento.evento.sequenza == jolly_ufficio.sequenza
    )
    delta_assegnazione = cronologia_fino_assegnazione.cronologia[
        indice_assegnazione
    ].variazioni_viste
    assert delta_assegnazione is not None
    assert delta_assegnazione.stato_problemi is not None
    assert any(
        elemento.squadra == riferimento_squadra_mancante
        and elemento.problema == riferimento_problema_uno
        and elemento.ha_jolly is True
        for elemento in delta_assegnazione.stato_problemi.modifica
    )
    assert delta_assegnazione.classifica_squadre is None

    dopo_chiusura = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"],
            punto(jolly_ufficio.sequenza),
            punto(evento_chiusura.sequenza),
        )
    )
    eventi_chiusura = [
        elemento
        for elemento in dopo_chiusura.cronologia
        if elemento.evento.sequenza == evento_chiusura.sequenza
    ]
    assert len(eventi_chiusura) == 1
    assert eventi_chiusura[0].evento.tipo == "fine_inserimento_jolly"
    assert eventi_chiusura[0].viste is not None
    viste_chiusura = await vista_incrementale(dopo_chiusura)
    stato_chiusura = next(
        elemento
        for elemento in viste_chiusura.stato_problemi
        if elemento.squadra == riferimento_squadra_mancante
        and elemento.problema == riferimento_problema_uno
    )
    classifica_chiusura = next(
        elemento
        for elemento in viste_chiusura.classifica_squadre
        if elemento.squadra == riferimento_squadra_mancante
    )
    assert stato_chiusura.ha_jolly is True
    assert stato_chiusura.jolly_utilizzato is False
    assert classifica_chiusura.punti_problemi == 20
    assert viste_chiusura == await vista_completa(evento_chiusura.sequenza)


@pytest.mark.anyio
async def test_export_rifiuta_sequenze_duplicate_nel_contesto(
    database: None,
) -> None:
    """Una vista incoerente non può diventare una cronologia JSON."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Export")
    istante = dt.datetime.now(dt.UTC)
    stato = await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=istante,
        sequenza=1,
    )
    contesto_strutturale = (
        mersenne_backend.persistenza.contesto_proiezione.ContestoDatiStrutturali
    )(
        gara=gara,
        revisioni_gara=(),
        squadre=(),
        revisioni_unarie_squadre=(),
        revisioni_multiarie_squadre=(),
        problemi=(),
        revisioni_unarie_problemi=(),
        revisioni_multiarie_problemi=(),
        chiavi_sorteggio_squadre=(),
        limite_sequenza=1,
    )
    contesto_operativo = (
        mersenne_backend.persistenza.contesto_proiezione.ContestoDatiOperativi(
            strutturale=contesto_strutturale,
            consegne=(),
            revisioni_consegne=(),
            jolly=(),
            revisioni_jolly=(),
            bonus_manuali=(),
            revisioni_bonus_manuali=(),
            stati=(stato, stato),
            limite_sequenza=1,
        )
    )
    with pytest.raises(ValueError, match="sequenze globali uniche"):
        await mersenne_backend.io.esportazione_json._eventi(
            gara,
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=1, tempo=None
            ),
            [],
            [],
            {},
            {},
            mersenne_backend.dominio.tempo.CronologiaGara(inizio=istante),
            contesto_strutturale=contesto_strutturale,
            contesto_operativo=contesto_operativo,
        )
