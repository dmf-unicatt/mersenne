# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica gli endpoint minimi di gestione delle gare."""

import importlib.util
import pathlib
import typing
import unittest.mock

import pytest

if typing.TYPE_CHECKING:
    import collections.abc

    import httpx

import mersenne_backend.api.consegna
import mersenne_backend.api.punteggio
import mersenne_backend.api.utente
import mersenne_backend.config.impostazioni
import mersenne_backend.dominio.problema
import mersenne_backend.dominio.punteggio
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.squadra
import mersenne_backend.dominio.tempo
import mersenne_backend.io.esportazione_journal
import mersenne_backend.io.esportazione_json
import mersenne_backend.io.importazione_journal
import mersenne_backend.io.importazione_json
import mersenne_backend.io.json
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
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
async def test_revisione_jolly_verifica_squadra_precedente_e_destinazione(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: collections.abc.Callable,
    crea_client_inseritore: collections.abc.Callable,
) -> None:
    """Una revisione di jolly richiede entrambe le assegnazioni."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Autorizzazione jolly"}
        )
    ).json()
    squadre = []
    for numero, nome in ((1, "Precedente"), (2, "Destinazione")):
        squadre.append(
            (
                await client_amministratore.post(
                    f"/api/gare/{gara['id']}/squadre",
                    json={"num": numero, "nome": nome},
                )
            ).json()
        )
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    inseritore = await crea_inseritore("inseritore-revisione-jolly")
    inseritore_client = await crea_client_inseritore(inseritore)
    try:
        assert (
            await client_amministratore.put(
                f"/api/gare/{gara['id']}/inseritori/inseritore-revisione-jolly"
            )
        ).status_code == 204
        assert (
            await client_amministratore.put(
                f"/api/gare/{gara['id']}/squadre/{squadre[0]['id']}/"
                "inseritori/inseritore-revisione-jolly"
            )
        ).status_code == 204
        assert (
            await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
        ).status_code == 204
        jolly = await inseritore_client.post(
            f"/api/gare/{gara['id']}/squadre/{squadre[0]['id']}/jolly",
            json={"problema_id": problema["id"]},
        )
        assert jolly.status_code == 201
        assert (
            await client_amministratore.post(
                f"/api/gare/{gara['id']}/jolly/{jolly.json()['id']}/revisioni",
                json={"squadra_id": squadre[1]["id"]},
            )
        ).status_code == 201
        senza_precedente = await inseritore_client.post(
            f"/api/gare/{gara['id']}/jolly/{jolly.json()['id']}/revisioni",
            json={"squadra_id": squadre[0]["id"]},
        )
        assert senza_precedente.status_code == 403

        assert (
            await client_amministratore.put(
                f"/api/gare/{gara['id']}/squadre/{squadre[1]['id']}/"
                "inseritori/inseritore-revisione-jolly"
            )
        ).status_code == 204
        autorizzata = await inseritore_client.post(
            f"/api/gare/{gara['id']}/jolly/{jolly.json()['id']}/revisioni",
            json={"squadra_id": squadre[0]["id"]},
        )
        assert autorizzata.status_code == 201
    finally:
        await inseritore_client.aclose()


@pytest.mark.anyio
async def test_jolly_trasferito_e_eliminato_libera_la_squadra(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il jolly effettivo, non la sua storia, determina l'unicità."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Unicità storica jolly"}
        )
    ).json()
    squadre = []
    for numero in (1, 2, 3):
        squadre.append(
            (
                await client_amministratore.post(
                    f"/api/gare/{gara['id']}/squadre",
                    json={"num": numero, "nome": f"Squadra {numero}"},
                )
            ).json()
        )
    problemi = []
    for numero in (1, 2):
        problemi.append(
            (
                await client_amministratore.post(
                    f"/api/gare/{gara['id']}/problemi",
                    json={
                        "nome": f"Problema {numero}",
                        "risposta_corretta": 40 + numero,
                    },
                )
            ).json()
        )
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    primo = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[0]['id']}/jolly",
        json={"problema_id": problemi[0]["id"]},
    )
    assert primo.status_code == 201
    trasferimento = await client_amministratore.post(
        f"/api/gare/{gara['id']}/jolly/{primo.json()['id']}/revisioni",
        json={"squadra_id": squadre[1]["id"]},
    )
    assert trasferimento.status_code == 201
    secondo = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[0]['id']}/jolly",
        json={"problema_id": problemi[1]["id"]},
    )
    assert secondo.status_code == 201
    trasferimento_successivo = await client_amministratore.post(
        f"/api/gare/{gara['id']}/jolly/{primo.json()['id']}/revisioni",
        json={"squadra_id": squadre[2]["id"]},
    )
    assert trasferimento_successivo.status_code == 201
    terzo = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[1]['id']}/jolly",
        json={"problema_id": problemi[1]["id"]},
    )
    assert terzo.status_code == 201
    conflitto_trasferimento = await client_amministratore.post(
        f"/api/gare/{gara['id']}/jolly/{primo.json()['id']}/revisioni",
        json={"squadra_id": squadre[1]["id"]},
    )
    assert conflitto_trasferimento.status_code == 409
    assert (
        await client_amministratore.delete(
            f"/api/gare/{gara['id']}/jolly/{primo.json()['id']}"
        )
    ).status_code == 204
    quarto = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[2]['id']}/jolly",
        json={"problema_id": problemi[0]["id"]},
    )
    assert quarto.status_code == 201
    jolly_correnti = (
        await client_amministratore.get(f"/api/gare/{gara['id']}/jolly")
    ).json()["dati"]
    assert {jolly["id"] for jolly in jolly_correnti} == {
        secondo.json()["id"],
        terzo.json()["id"],
        quarto.json()["id"],
    }
    assert {jolly["squadra_id"] for jolly in jolly_correnti} == {
        squadre[0]["id"],
        squadre[1]["id"],
        squadre[2]["id"],
    }


@pytest.mark.anyio
async def test_jolly_trasferito_puo_tornare_alla_squadra_originaria(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una squadra liberata dal trasferimento può ricevere di nuovo il jolly."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Ritorno jolly"}
        )
    ).json()
    squadre = [
        (
            await client_amministratore.post(
                f"/api/gare/{gara['id']}/squadre",
                json={"num": numero, "nome": f"Squadra {numero}"},
            )
        ).json()
        for numero in (1, 2)
    ]
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    jolly = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[0]['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert jolly.status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/jolly/{jolly.json()['id']}/revisioni",
            json={"squadra_id": squadre[1]["id"]},
        )
    ).status_code == 201
    ritorno = await client_amministratore.post(
        f"/api/gare/{gara['id']}/jolly/{jolly.json()['id']}/revisioni",
        json={"squadra_id": squadre[0]["id"]},
    )
    assert ritorno.status_code == 201
    assert ritorno.json()["squadra_id"] == squadre[0]["id"]


@pytest.mark.anyio
async def test_jolly_revisioni_roundtrip_e_proiezioni_storiche(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Verifica trasferimenti, rilascio, round-trip e punti storici."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Jolly round-trip integrato"}
        )
    ).json()
    squadre = [
        (
            await client_amministratore.post(
                f"/api/gare/{gara['id']}/squadre",
                json={"num": numero, "nome": f"Squadra {numero}"},
            )
        ).json()
        for numero in (1, 2, 3)
    ]
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204

    j1 = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[0]['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert j1.status_code == 201
    j1_id = j1.json()["id"]
    trasferimento_b = await client_amministratore.post(
        f"/api/gare/{gara['id']}/jolly/{j1_id}/revisioni",
        json={"squadra_id": squadre[1]["id"]},
    )
    assert trasferimento_b.status_code == 201
    j2 = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[0]['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert j2.status_code == 201
    trasferimento_c = await client_amministratore.post(
        f"/api/gare/{gara['id']}/jolly/{j1_id}/revisioni",
        json={"squadra_id": squadre[2]["id"]},
    )
    assert trasferimento_c.status_code == 201
    conflitto = await client_amministratore.post(
        f"/api/gare/{gara['id']}/jolly/{j1_id}/revisioni",
        json={"squadra_id": squadre[0]["id"]},
    )
    assert conflitto.status_code == 409
    eliminazione = await client_amministratore.delete(
        f"/api/gare/{gara['id']}/jolly/{j1_id}"
    )
    assert eliminazione.status_code == 204
    j3 = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[1]['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert j3.status_code == 201
    j4 = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[2]['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert j4.status_code == 201

    sequenze_attese = {
        2: {j1_id: squadre[0]["id"]},
        3: {j1_id: squadre[1]["id"]},
        4: {j1_id: squadre[1]["id"], j2.json()["id"]: squadre[0]["id"]},
        5: {j1_id: squadre[2]["id"], j2.json()["id"]: squadre[0]["id"]},
        6: {j2.json()["id"]: squadre[0]["id"]},
        7: {
            j2.json()["id"]: squadre[0]["id"],
            j3.json()["id"]: squadre[1]["id"],
        },
        8: {
            j2.json()["id"]: squadre[0]["id"],
            j3.json()["id"]: squadre[1]["id"],
            j4.json()["id"]: squadre[2]["id"],
        },
    }
    for sequenza, attesi in sequenze_attese.items():
        effettivi = await mersenne_backend.persistenza.jolly.proietta_jolly(
            gara["id"],
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=sequenza, tempo=None
            ),
        )
        assert {jolly.id: jolly.squadra_id for jolly in effettivi} == attesi

    assert [
        j1.json()["sequenza"],
        trasferimento_b.json()["sequenza"],
        j2.json()["sequenza"],
        trasferimento_c.json()["sequenza"],
        j3.json()["sequenza"],
        j4.json()["sequenza"],
    ] == [2, 3, 4, 5, 7, 8]
    revisioni = await mersenne_backend.persistenza.jolly.RevisioneJolly.filter(
        gara_id=gara["id"], jolly_id=j1_id
    ).order_by("sequenza")
    assert [revisione.sequenza for revisione in revisioni] == [3, 5, 6]
    revisione_precedente_id = typing.cast(
        "int | None", revisioni[-1].__dict__["revisione_precedente_id"]
    )
    assert revisione_precedente_id == revisioni[-2].id

    for sequenza, squadre_attese in (
        (4, {squadre[0]["id"], squadre[1]["id"]}),
        (6, {squadre[0]["id"]}),
        (8, {squadre[0]["id"], squadre[1]["id"], squadre[2]["id"]}),
    ):
        legacy = await (
            mersenne_backend.io.esportazione_journal.esporta_journal_legacy_completo
        )(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=sequenza, tempo=None
            ),
        )
        analizzato = (
            mersenne_backend.io.importazione_journal.analizza_journal_legacy_completo
        )(legacy)
        jolly_legacy = [
            evento.evento
            for evento in analizzato.documento.documento.cronologia
            if evento.evento.tipo == "jolly"
        ]
        assert {evento.squadra for evento in jolly_legacy} == {
            f"squadra:origine:{indice + 1}"
            for indice, squadra in enumerate(squadre)
            if squadra["id"] in squadre_attese
        }

    admin = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    esteso = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
    )(gara["id"])
    analisi_estesa = (
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(esteso)
    )
    assert isinstance(
        analisi_estesa, mersenne_backend.io.json.DocumentoJsonSorgente
    )
    await (
        mersenne_backend.io.importazione_journal.importa_journal_esteso_completo
    )(esteso, admin.id, "Jolly esteso importato")

    arricchito = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"]
        )
    )
    for verifica_viste in (False, True):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            arricchito.model_dump_json(),
            admin.id,
            verifica_viste=verifica_viste,
        )
    sorgente = await (
        mersenne_backend.io.esportazione_json._esporta_json_sorgente_completo(
            gara["id"]
        )
    )
    sorgente_validato = (
        mersenne_backend.io.json.DocumentoJsonSorgenteModello.model_validate_json
    )(sorgente.model_dump_json())
    assert len(sorgente_validato.cronologia) == len(sorgente.cronologia)
    incrementale = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=3, tempo=None
            ),
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=8, tempo=None
            ),
        )
    )
    assert [elemento.evento.tipo for elemento in incrementale.cronologia] == [
        "jolly",
        "revisione_jolly",
        "eliminazione_jolly",
        "jolly",
        "jolly",
    ]


percorso_main = pathlib.Path(__file__).parents[3] / "main.py"
spec = importlib.util.spec_from_file_location("main", percorso_main)
if spec is None or spec.loader is None:
    raise ImportError("Impossibile caricare il modulo principale")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)


@pytest.mark.anyio
async def test_amministratore_inserisce_e_chiude_i_jolly(
    client_amministratore: httpx.AsyncClient, client_pubblico: httpx.AsyncClient
) -> None:
    """L'amministratore può chiudere e poi correggere gli inserimenti."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara jolly"}
        )
    ).json()
    gara_id = gara["id"]
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    secondo_problema = (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/problemi",
            json={"nome": "Secondo problema", "risposta_corretta": 43},
        )
    ).json()
    squadra_uno = (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Uno"}
        )
    ).json()
    squadra_due = (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre", json={"num": 2, "nome": "Due"}
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204

    jolly = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_uno['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert jolly.status_code == 201
    assert jolly.json()["problema_id"] == problema["id"]
    elenco_jolly = await client_amministratore.get(f"/api/gare/{gara_id}/jolly")
    assert elenco_jolly.status_code == 200
    assert [
        jolly_risposta["id"] for jolly_risposta in elenco_jolly.json()["dati"]
    ] == [jolly.json()["id"]]
    elenco_jolly_pubblico = await client_pubblico.get(
        f"/api/gare/{gara_id}/jolly"
    )
    assert elenco_jolly_pubblico.status_code == 200
    assert elenco_jolly_pubblico.json()["dati"] == []

    chiusura = await client_amministratore.post(
        f"/api/gare/{gara_id}/fine-inserimenti-jolly"
    )
    assert chiusura.status_code == 204
    evento_chiusura = await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id,
        amministratore_id=1,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
    ).get()
    jolly_ufficio = await mersenne_backend.persistenza.jolly.Jolly.get(
        gara_id=gara_id, squadra_id=squadra_due["id"]
    )
    assert jolly_ufficio.problema_id == problema["id"]
    assert jolly_ufficio.__dict__["inseritore_id"] == 1
    assert jolly_ufficio.sequenza < evento_chiusura.sequenza
    jolly_visibili = await client_pubblico.get(f"/api/gare/{gara_id}/jolly")
    assert jolly_visibili.status_code == 200
    assert {
        elemento["squadra_id"] for elemento in jolly_visibili.json()["dati"]
    } == {squadra_uno["id"], squadra_due["id"]}

    jolly_amministratore = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_due['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert jolly_amministratore.status_code == 409

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
        json={
            "problema_id": secondo_problema["id"],
            "tempo_gara_millisecondi": 0,
        },
    )
    assert revisione.status_code == 201
    assert revisione.json()["jolly_id"] == jolly.json()["id"]
    seconda_revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
        json={
            "problema_id": secondo_problema["id"],
            "tempo_gara_millisecondi": 0,
        },
    )
    assert seconda_revisione.status_code == 201
    consegna_secondo_problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_uno['id']}/consegne",
        json={"problema_id": secondo_problema["id"], "risposta_consegnata": 43},
    )
    assert consegna_secondo_problema.status_code == 201
    stato_revisionato = await client_amministratore.get(
        f"/api/gare/{gara_id}/stato-problemi"
    )
    stato_per_problema = {
        elemento["problema_id"]: elemento
        for elemento in stato_revisionato.json()["dati"]
        if elemento["squadra_id"] == squadra_uno["id"]
    }
    assert stato_per_problema[problema["id"]]["ha_jolly"] is False
    assert stato_per_problema[problema["id"]]["jolly_utilizzato"] is False
    assert stato_per_problema[secondo_problema["id"]]["ha_jolly"] is True
    assert (
        stato_per_problema[secondo_problema["id"]]["jolly_utilizzato"] is True
    )
    storico_stato = await client_amministratore.post(
        f"/api/gare/{gara_id}/stato-problemi/incrementale",
        json={"punto_finale": {"sequenza": revisione.json()["sequenza"] - 1}},
    )
    storico_per_problema = {
        elemento["problema_id"]: elemento
        for elemento in storico_stato.json()["dati"]
        if elemento["squadra_id"] == squadra_uno["id"]
    }
    assert storico_per_problema[problema["id"]]["ha_jolly"] is True
    assert storico_per_problema[problema["id"]]["jolly_utilizzato"] is False
    assert storico_per_problema[secondo_problema["id"]]["ha_jolly"] is False
    assert (
        storico_per_problema[secondo_problema["id"]]["jolly_utilizzato"]
        is False
    )
    elenco_revisionato = await client_amministratore.get(
        f"/api/gare/{gara_id}/jolly"
    )
    assert elenco_revisionato.status_code == 200
    jolly_revisionato = next(
        jolly_risposta
        for jolly_risposta in elenco_revisionato.json()["dati"]
        if jolly_risposta["id"] == jolly.json()["id"]
    )
    assert jolly_revisionato["problema_id"] == secondo_problema["id"]
    assert jolly_revisionato["tempo_gara"] == "PT0S"
    cronologia = await client_amministratore.get(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni"
    )
    assert cronologia.status_code == 200
    assert cronologia.json()[0]["inseritore_id"] == 1
    cronologia_pubblica = await client_pubblico.get(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni"
    )
    assert cronologia_pubblica.status_code == 200
    assert cronologia_pubblica.json()[0]["inseritore_id"] is None
    eliminazione = await client_amministratore.delete(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}"
    )
    assert eliminazione.status_code == 204
    assert [
        jolly_risposta["id"]
        for jolly_risposta in (
            await client_amministratore.get(f"/api/gare/{gara_id}/jolly")
        ).json()["dati"]
    ] == [jolly_ufficio.id]
    cronologia_finale = await client_amministratore.get(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni"
    )
    assert [evento["tipo"] for evento in cronologia_finale.json()] == [
        "modifica",
        "modifica",
        "eliminazione",
    ]
    revisione_modello = await (
        mersenne_backend.persistenza.jolly.RevisioneJolly.filter(
            gara_id=gara_id, jolly_id=jolly.json()["id"]
        ).order_by("sequenza")
    )
    assert len(revisione_modello) == 3
    assert revisione_modello[0].__dict__["revisione_precedente_id"] is None
    assert (
        revisione_modello[1].__dict__["revisione_precedente_id"]
        == revisione_modello[0].id
    )
    assert (
        revisione_modello[2].__dict__["revisione_precedente_id"]
        == revisione_modello[1].id
    )
    sequenza_prima_rifiuto = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima
    revisione_dopo_eliminazione = await client_amministratore.post(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
        json={"problema_id": secondo_problema["id"]},
    )
    assert revisione_dopo_eliminazione.status_code == 404
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima == sequenza_prima_rifiuto

    seconda_chiusura = await client_amministratore.post(
        f"/api/gare/{gara_id}/fine-inserimenti-jolly"
    )
    assert seconda_chiusura.status_code == 409

    elenco = await client_amministratore.get("/api/gare")

    assert elenco.status_code == 200
    assert elenco.json()[0]["id"] == gara["id"]


@pytest.mark.anyio
async def test_visibilita_jolly_rispetta_ruoli_e_punti_storici(
    client_amministratore: httpx.AsyncClient,
    client_pubblico: httpx.AsyncClient,
    crea_inseritore: collections.abc.Callable,
    crea_client_inseritore: collections.abc.Callable,
) -> None:
    """Le scelte dei jolly sono filtrate prima della chiusura."""
    inseritore_assegnato = await crea_inseritore("inseritore-jolly-visibile")
    inseritore_non_assegnato = await crea_inseritore(
        "inseritore-jolly-nascosto"
    )
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Jolly riservati"}
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra_assegnata = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Assegnata"},
        )
    ).json()
    squadra_non_assegnata = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 2, "nome": "Non assegnata"},
        )
    ).json()
    assert (
        await client_amministratore.delete(
            f"/api/gare/{gara['id']}/squadre/{squadra_assegnata['id']}/"
            "inseritori/inseritore-jolly-nascosto"
        )
    ).status_code == 204
    assert (
        await client_amministratore.delete(
            f"/api/gare/{gara['id']}/squadre/{squadra_non_assegnata['id']}/"
            "inseritori/inseritore-jolly-nascosto"
        )
    ).status_code == 204
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra_assegnata['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 41},
    )
    assert consegna.status_code == 201
    sequenza_consegna = consegna.json()["sequenza"]
    jolly = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra_assegnata['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert jolly.status_code == 201
    sequenza_jolly = jolly.json()["sequenza"]
    client_assegnato = await crea_client_inseritore(inseritore_assegnato)
    client_non_assegnato = await crea_client_inseritore(
        inseritore_non_assegnato
    )
    try:
        incrementale_assegnato = await client_assegnato.post(
            f"/api/gare/{gara['id']}/jolly/incrementale",
            json={"punto_finale": {}},
        )
        assert incrementale_assegnato.status_code == 200
        assert (
            incrementale_assegnato.json()["punto_corrente"]["sequenza"] is None
        )
        assert (
            incrementale_assegnato.json()["dati"]
            == (
                await client_assegnato.get(f"/api/gare/{gara['id']}/jolly")
            ).json()["dati"]
        )
        risposta_corrente = await client_assegnato.get(
            f"/api/gare/{gara['id']}/jolly"
        )
        incrementale_a_istante = await client_assegnato.post(
            f"/api/gare/{gara['id']}/jolly/incrementale",
            json={
                "punto_finale": {
                    "tempo": risposta_corrente.json()["punto_corrente"]["tempo"]
                }
            },
        )
        assert incrementale_a_istante.status_code == 200
        assert (
            incrementale_a_istante.json()["punto_corrente"]["sequenza"]
            is not None
        )
        assert (
            incrementale_a_istante.json()["dati"]
            == risposta_corrente.json()["dati"]
        )
        contatori_senza_limite = await client_assegnato.post(
            f"/api/gare/{gara['id']}/contatori-problemi/incrementale",
            json={"punto_finale": {}},
        )
        assert contatori_senza_limite.status_code == 200
        assert (
            contatori_senza_limite.json()["punto_corrente"]["sequenza"] is None
        )
        contatore_assegnato = contatori_senza_limite.json()["dati"][0]
        assert contatore_assegnato["problema_id"] == problema["id"]
        assert (
            contatore_assegnato["per_squadra"][str(squadra_assegnata["id"])][
                "ha_jolly"
            ]
            is True
        )
        assert (
            contatore_assegnato["per_squadra"][str(squadra_assegnata["id"])][
                "jolly_utilizzato"
            ]
            is False
        )
        contatori_correnti_assegnato = await client_assegnato.get(
            f"/api/gare/{gara['id']}/contatori-problemi"
        )
        contatore_corrente_assegnato = contatori_correnti_assegnato.json()[
            "dati"
        ][0]
        assert contatore_corrente_assegnato["problema_id"] == problema["id"]
        assert (
            contatore_corrente_assegnato["per_squadra"][
                str(squadra_assegnata["id"])
            ]["ha_jolly"]
            is True
        )
        assert (
            contatore_corrente_assegnato["per_squadra"][
                str(squadra_assegnata["id"])
            ]["jolly_utilizzato"]
            is False
        )
        contatori_non_assegnato = await client_non_assegnato.post(
            f"/api/gare/{gara['id']}/contatori-problemi/incrementale",
            json={"punto_finale": {}},
        )
        assert contatori_non_assegnato.status_code == 200
        contatore_non_assegnato = contatori_non_assegnato.json()["dati"][0]
        assert contatore_non_assegnato["problema_id"] == problema["id"]
        assert (
            contatore_non_assegnato["per_squadra"][
                str(squadra_assegnata["id"])
            ]["ha_jolly"]
            is None
        )
        assert (
            contatore_non_assegnato["per_squadra"][
                str(squadra_assegnata["id"])
            ]["jolly_utilizzato"]
            is False
        )
        contatori_a_istante = await client_assegnato.post(
            f"/api/gare/{gara['id']}/contatori-problemi/incrementale",
            json={
                "punto_finale": {
                    "tempo": risposta_corrente.json()["punto_corrente"]["tempo"]
                }
            },
        )
        assert contatori_a_istante.status_code == 200
        assert (
            contatori_a_istante.json()["punto_corrente"]["sequenza"] is not None
        )
        contatore_a_istante = contatori_a_istante.json()["dati"][0]
        assert contatore_a_istante["problema_id"] == problema["id"]
        assert (
            contatore_a_istante["per_squadra"][str(squadra_assegnata["id"])][
                "ha_jolly"
            ]
            is True
        )
        assert (
            contatore_a_istante["per_squadra"][str(squadra_assegnata["id"])][
                "jolly_utilizzato"
            ]
            is False
        )
        incrementale_non_assegnato = await client_non_assegnato.post(
            f"/api/gare/{gara['id']}/jolly/incrementale",
            json={"punto_finale": {}},
        )
        assert incrementale_non_assegnato.status_code == 200
        assert incrementale_non_assegnato.json()["dati"] == []
        incrementale_pubblico = await client_pubblico.post(
            f"/api/gare/{gara['id']}/jolly/incrementale",
            json={"punto_finale": {}},
        )
        assert incrementale_pubblico.status_code == 200
        assert incrementale_pubblico.json()["dati"] == []
        assert (
            await client_assegnato.get(f"/api/gare/{gara['id']}/jolly")
        ).json()["dati"]
        assert (
            await client_non_assegnato.get(f"/api/gare/{gara['id']}/jolly")
        ).json()["dati"] == []
        assert (
            await client_pubblico.get(f"/api/gare/{gara['id']}/jolly")
        ).json()["dati"] == []
    finally:
        assert (
            await client_assegnato.get(
                f"/api/gare/{gara['id']}/jolly/{jolly.json()['id']}/revisioni"
            )
        ).status_code == 200
        assert (
            await client_non_assegnato.get(
                f"/api/gare/{gara['id']}/jolly/{jolly.json()['id']}/revisioni"
            )
        ).status_code == 404
        assert (
            await client_pubblico.get(
                f"/api/gare/{gara['id']}/jolly/{jolly.json()['id']}/revisioni"
            )
        ).status_code == 404
        stato_pubblico = await client_pubblico.get(
            f"/api/gare/{gara['id']}/stato-problemi"
        )
        assert stato_pubblico.json()["dati"][0]["ha_jolly"] is None
        assert stato_pubblico.json()["dati"][0]["jolly_utilizzato"] is False
        classifica_pubblica = await client_pubblico.get(
            f"/api/gare/{gara['id']}/classifica-unica"
        )
        classifica_punteggi_pre_chiusura = await client_pubblico.get(
            f"/api/gare/{gara['id']}/classifica-squadre"
        )
        assert classifica_punteggi_pre_chiusura.status_code == 200
        punteggi_pre_chiusura = {
            elemento["squadra_id"]: elemento["punteggio_totale"]
            for elemento in classifica_punteggi_pre_chiusura.json()["dati"]
        }
        assert (
            classifica_pubblica.json()["stato_problemi"][0]["ha_jolly"] is None
        )
        assert (
            classifica_pubblica.json()["stato_problemi"][0]["jolly_utilizzato"]
            is False
        )
        classifica_pre_chiusura = await client_pubblico.post(
            f"/api/gare/{gara['id']}/classifica-unica/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_jolly},
            },
        )
        assert (
            classifica_pre_chiusura.json()["stato_problemi"][0]["ha_jolly"]
            is None
        )
        assert (
            classifica_pre_chiusura.json()["stato_problemi"][0][
                "jolly_utilizzato"
            ]
            is False
        )
        assert all(
            not elementi
            for elementi in classifica_pre_chiusura.json()[
                "elementi_modificati"
            ].values()
        )
        assert (
            await client_amministratore.get(
                f"/api/gare/{gara['id']}/stato-problemi"
            )
        ).json()["dati"][0]["ha_jolly"] is True
        contatori_admin = await client_amministratore.get(
            f"/api/gare/{gara['id']}/contatori-problemi"
        )
        assert (
            contatori_admin.json()["dati"][0]["per_squadra"][
                str(squadra_assegnata["id"])
            ]["ha_jolly"]
            is True
        )
        assert (
            await client_assegnato.get(f"/api/gare/{gara['id']}/stato-problemi")
        ).json()["dati"][0]["ha_jolly"] is True
        assert (
            await client_assegnato.get(
                f"/api/gare/{gara['id']}/contatori-problemi"
            )
        ).json()["dati"][0]["per_squadra"][str(squadra_assegnata["id"])][
            "ha_jolly"
        ] is True
        assert (
            await client_non_assegnato.get(
                f"/api/gare/{gara['id']}/stato-problemi"
            )
        ).json()["dati"][0]["ha_jolly"] is None
        assert (
            await client_non_assegnato.get(
                f"/api/gare/{gara['id']}/stato-problemi"
            )
        ).json()["dati"][0]["jolly_utilizzato"] is False
        assert (
            await client_non_assegnato.get(
                f"/api/gare/{gara['id']}/contatori-problemi"
            )
        ).json()["dati"][0]["per_squadra"][str(squadra_assegnata["id"])][
            "ha_jolly"
        ] is None
        assert (
            await client_non_assegnato.get(
                f"/api/gare/{gara['id']}/contatori-problemi"
            )
        ).json()["dati"][0]["per_squadra"][str(squadra_assegnata["id"])][
            "jolly_utilizzato"
        ] is False
        incremento_pubblico = await client_pubblico.post(
            f"/api/gare/{gara['id']}/jolly/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_jolly},
            },
        )
        assert incremento_pubblico.json()["dati"] == []
        assert incremento_pubblico.json()["elementi_modificati"]["dati"] == []
        storico_pubblico = await client_pubblico.post(
            f"/api/gare/{gara['id']}/stato-problemi/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_jolly},
            },
        )
        assert storico_pubblico.json()["dati"][0]["ha_jolly"] is None
        assert storico_pubblico.json()["dati"][0]["jolly_utilizzato"] is False
        assert storico_pubblico.json()["elementi_modificati"]["dati"] == []
        contatori_storici = await client_pubblico.post(
            f"/api/gare/{gara['id']}/contatori-problemi/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_jolly},
            },
        )
        assert (
            contatori_storici.json()["dati"][0]["per_squadra"][
                str(squadra_assegnata["id"])
            ]["ha_jolly"]
            is None
        )
        assert contatori_storici.json()["elementi_modificati"]["dati"] == []
        assert (
            contatori_storici.json()["dati"][0]["per_squadra"][
                str(squadra_assegnata["id"])
            ]["jolly_utilizzato"]
            is False
        )
        incremento_assegnato = await client_assegnato.post(
            f"/api/gare/{gara['id']}/jolly/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_jolly},
            },
        )
        assert len(incremento_assegnato.json()["dati"]) == 1
        assert incremento_assegnato.json()["elementi_modificati"]["dati"]
        stato_assegnato = await client_assegnato.post(
            f"/api/gare/{gara['id']}/stato-problemi/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_jolly},
            },
        )
        assert stato_assegnato.json()["dati"][0]["ha_jolly"] is True
        assert stato_assegnato.json()["elementi_modificati"]["dati"]

        problema_eliminato = (
            await client_amministratore.post(
                f"/api/gare/{gara['id']}/problemi",
                json={"nome": "Problema eliminato", "risposta_corretta": 43},
            )
        ).json()
        jolly_nascosto_eliminato = await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra_non_assegnata['id']}/jolly",
            json={"problema_id": problema_eliminato["id"]},
        )
        assert jolly_nascosto_eliminato.status_code == 201
        sequenza_prima_eliminazione = (
            await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
                gara_id=gara["id"]
            )
        ).ultima
        assert (
            await client_amministratore.delete(
                f"/api/gare/{gara['id']}/problemi/{problema_eliminato['id']}"
            )
        ).status_code == 201
        jolly_nascosto_eliminato_incrementale = await client_pubblico.post(
            f"/api/gare/{gara['id']}/jolly/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_prima_eliminazione},
                "punto_finale": {},
            },
        )
        assert jolly_nascosto_eliminato_incrementale.json()["dati"] == []
        assert (
            jolly_nascosto_eliminato_incrementale.json()["elementi_modificati"][
                "dati"
            ]
            == []
        )
        incremento_non_assegnato = await client_non_assegnato.post(
            f"/api/gare/{gara['id']}/jolly/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_prima_eliminazione},
                "punto_finale": {},
            },
        )
        assert incremento_non_assegnato.json()["dati"] == []
        assert (
            incremento_non_assegnato.json()["elementi_modificati"]["dati"] == []
        )

    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/fine-inserimenti-jolly"
        )
    ).status_code == 204
    sequenza_chiusura = await (
        (mersenne_backend.persistenza.tempo.StatoGara)
        .filter(
            gara_id=gara["id"],
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
        )
        .get()
    )
    jolly_dopo = await client_pubblico.post(
        f"/api/gare/{gara['id']}/jolly/incrementale",
        json={"punto_finale": {"sequenza": sequenza_chiusura.sequenza}},
    )
    assert len(jolly_dopo.json()["dati"]) == 1
    if True:
        assert jolly_dopo.json()["elementi_modificati"] == {}
        assert (
            await client_pubblico.get(f"/api/gare/{gara['id']}/stato-problemi")
        ).json()["dati"][0]["ha_jolly"] is True
        assert (
            await client_pubblico.get(f"/api/gare/{gara['id']}/stato-problemi")
        ).json()["dati"][0]["jolly_utilizzato"] is False
        assert (
            await client_pubblico.get(
                f"/api/gare/{gara['id']}/contatori-problemi"
            )
        ).json()["dati"][0]["per_squadra"][str(squadra_assegnata["id"])][
            "ha_jolly"
        ] is True
        assert (
            await client_pubblico.get(
                f"/api/gare/{gara['id']}/contatori-problemi"
            )
        ).json()["dati"][0]["per_squadra"][str(squadra_assegnata["id"])][
            "jolly_utilizzato"
        ] is False
        storico_dopo_chiusura = await client_pubblico.post(
            f"/api/gare/{gara['id']}/stato-problemi/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_chiusura.sequenza},
            },
        )
        assert storico_dopo_chiusura.json()["dati"][0]["ha_jolly"] is True
        assert (
            storico_dopo_chiusura.json()["dati"][0]["jolly_utilizzato"] is False
        )
        assert storico_dopo_chiusura.json()["elementi_modificati"]["dati"]
        assert (
            storico_dopo_chiusura.json()["elementi_modificati"]["dati"][0][
                "valori_precedenti"
            ]["ha_jolly"]
            is None
        )
        contatori_dopo_chiusura = await client_pubblico.post(
            f"/api/gare/{gara['id']}/contatori-problemi/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_chiusura.sequenza},
            },
        )
        assert contatori_dopo_chiusura.json()["elementi_modificati"]["dati"]
        assert (
            contatori_dopo_chiusura.json()["dati"][0]["per_squadra"][
                str(squadra_assegnata["id"])
            ]["ha_jolly"]
            is True
        )
        assert (
            contatori_dopo_chiusura.json()["dati"][0]["per_squadra"][
                str(squadra_assegnata["id"])
            ]["jolly_utilizzato"]
            is False
        )
        assert (
            contatori_dopo_chiusura.json()["elementi_modificati"]["dati"][0][
                "valori_precedenti"
            ]["per_squadra"][str(squadra_assegnata["id"])]["ha_jolly"]
            is None
        )
        classifica_dopo_chiusura = await client_pubblico.post(
            f"/api/gare/{gara['id']}/classifica-unica/incrementale",
            json={
                "punto_iniziale": {"sequenza": sequenza_consegna},
                "punto_finale": {"sequenza": sequenza_chiusura.sequenza},
            },
        )
        elementi_classifica = classifica_dopo_chiusura.json()[
            "elementi_modificati"
        ]
        assert elementi_classifica["stato_problemi"]
        assert elementi_classifica["contatori_problemi"]
        assert (
            classifica_dopo_chiusura.json()["stato_problemi"][0]["ha_jolly"]
            is True
        )
        assert (
            classifica_dopo_chiusura.json()["stato_problemi"][0][
                "jolly_utilizzato"
            ]
            is False
        )
        classifica_punteggi_dopo_chiusura = await client_pubblico.get(
            f"/api/gare/{gara['id']}/classifica-squadre"
        )
        assert classifica_punteggi_dopo_chiusura.status_code == 200
        punteggi_dopo_chiusura = {
            elemento["squadra_id"]: elemento["punteggio_totale"]
            for elemento in classifica_punteggi_dopo_chiusura.json()["dati"]
        }
        assert punteggi_dopo_chiusura == punteggi_pre_chiusura


@pytest.mark.anyio
async def test_jolly_aperti_rispettano_assegnazioni_alla_gara_e_squadra(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: collections.abc.Callable,
    crea_client_inseritore: collections.abc.Callable,
) -> None:
    """Prima della chiusura i jolly sono visibili solo agli assegnati."""
    assegnato = await crea_inseritore("inseritore-jolly-aperti")
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara jolly aperti"}
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra jolly"},
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema jolly", "risposta_corretta": 42},
        )
    ).json()
    non_assegnato = await crea_inseritore("inseritore-jolly-assente")
    await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    jolly = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert jolly.status_code == 201
    client_assegnato = await crea_client_inseritore(assegnato)
    client_non_assegnato = await crea_client_inseritore(non_assegnato)

    visibili = await client_assegnato.get(f"/api/gare/{gara['id']}/jolly")
    nascosti = await client_non_assegnato.get(f"/api/gare/{gara['id']}/jolly")

    assert len(visibili.json()["dati"]) == 1
    assert nascosti.json()["dati"] == []


@pytest.mark.anyio
async def test_inseritore_assegnato_non_revisiona_jolly_altrui(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: collections.abc.Callable,
    crea_client_inseritore: collections.abc.Callable,
) -> None:
    """Anche l'inseritore assegnato deve essere autore del jolly revisionato."""
    primo = await crea_inseritore("inseritore-autore-jolly")
    secondo = await crea_inseritore("inseritore-secondo-jolly")
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara autori jolly"}
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra autori jolly"},
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema autori jolly", "risposta_corretta": 42},
        )
    ).json()
    await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    client_primo = await crea_client_inseritore(primo)
    client_secondo = await crea_client_inseritore(secondo)
    jolly = await client_primo.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert jolly.status_code == 201

    revisione = await client_secondo.post(
        f"/api/gare/{gara['id']}/jolly/{jolly.json()['id']}/revisioni",
        json={"problema_id": problema["id"]},
    )

    assert revisione.status_code == 403


@pytest.mark.anyio
async def test_stato_problemi_applica_il_jolly_dopo_la_chiusura(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il jolly moltiplica i punti soltanto dopo la chiusura prevista."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Jolly stato"}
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
    assert await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
            json={"problema_id": problema["id"]},
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201

    prima_chiusura = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert prima_chiusura.json()["dati"][0]["ha_jolly"] is True
    assert prima_chiusura.json()["dati"][0]["jolly_utilizzato"] is True
    prima_chiusura_contatori = await client_amministratore.post(
        f"/api/gare/{gara['id']}/contatori-problemi/incrementale",
        json={"punto_finale": {"sequenza": 3}},
    )
    assert (
        prima_chiusura_contatori.json()["dati"][0]["per_squadra"][
            str(squadra["id"])
        ]["punti_problema"]
        == 20
    )
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/fine-inserimenti-jolly"
        )
    ).status_code == 204

    dopo_chiusura = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert dopo_chiusura.json()["dati"][0]["ha_jolly"] is True
    assert dopo_chiusura.json()["dati"][0]["jolly_utilizzato"] is True
    dopo_chiusura_contatori = await client_amministratore.get(
        f"/api/gare/{gara['id']}/contatori-problemi"
    )
    assert (
        dopo_chiusura_contatori.json()["dati"][0]["per_squadra"][
            str(squadra["id"])
        ]["punti_problema"]
        == 40
    )
    assert (
        dopo_chiusura_contatori.json()["dati"][0]["per_squadra"][
            str(squadra["id"])
        ]["jolly_utilizzato"]
        is True
    )


@pytest.mark.anyio
async def test_jolly_dopo_corretta_non_raddoppia_il_punteggio_precedente(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il jolly non modifica il punteggio maturato prima della scelta."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara jolly dopo"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
    )
    squadra_id = squadra.json()["id"]
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    problema_id = problema.json()["id"]
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    risposta_corretta = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
        json={"problema_id": problema_id, "risposta_consegnata": 42},
    )
    assert risposta_corretta.status_code == 201
    jolly = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/jolly",
        json={"problema_id": problema_id},
    )
    assert jolly.status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/fine-inserimenti-jolly"
        )
    ).status_code == 204

    classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )

    assert classifica.status_code == 200
    assert classifica.json()["dati"][0]["punti_problemi"] == 20
    assert (
        classifica.json()["dati"][0]["bonus_punti_per_ordine_risposte_corrette"]
        == 20
    )
    contatori = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )
    assert (
        contatori.json()["dati"][0]["per_squadra"][str(squadra_id)][
            "jolly_utilizzato"
        ]
        is False
    )


@pytest.mark.anyio
async def test_classifica_applica_il_jolly_solo_alle_consegne_successive(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il jolly moltiplica i contributi maturati dopo la scelta."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara jolly consegne"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
    )
    squadra_id = squadra.json()["id"]
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    problema_id = problema.json()["id"]
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204

    prima_risposta = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
        json={"problema_id": problema_id, "risposta_consegnata": 41},
    )
    assert prima_risposta.status_code == 201
    jolly = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/jolly",
        json={"problema_id": problema_id},
    )
    assert jolly.status_code == 201
    seconda_risposta = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
        json={"problema_id": problema_id, "risposta_consegnata": 40},
    )
    assert seconda_risposta.status_code == 201
    risposta_corretta = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
        json={"problema_id": problema_id, "risposta_consegnata": 42},
    )
    assert risposta_corretta.status_code == 201
    revisione_amministrativa = await client_amministratore.post(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
        json={"problema_id": problema_id},
    )
    assert revisione_amministrativa.status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/fine-inserimenti-jolly"
        )
    ).status_code == 204

    classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )

    assert classifica.status_code == 200
    assert classifica.json()["dati"][0]["punti_problemi"] == 44
    assert (
        classifica.json()["dati"][0]["bonus_punti_per_ordine_risposte_corrette"]
        == 40
    )
    assert (
        classifica.json()["dati"][0]["penalita_punti_per_risposte_errate"]
        == -30
    )


@pytest.mark.anyio
async def test_jolly_dopo_risposta_corretta_non_rivaluta_la_soluzione(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: collections.abc.Callable[
        ..., collections.abc.Awaitable[object]
    ],
    crea_client_inseritore: collections.abc.Callable[
        ..., collections.abc.Awaitable[httpx.AsyncClient]
    ],
) -> None:
    """La scelta tardiva resta valida ma non rivaluta la soluzione."""
    inseritore = await crea_inseritore("inseritore-jolly-dopo-corretta")
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara jolly limite"}
    )
    gara_id = gara.json()["id"]
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    client_inseritore = await crea_client_inseritore(inseritore)
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201
    jolly = await client_inseritore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/jolly",
        json={"problema_id": problema.json()["id"]},
    )
    assert jolly.status_code == 201
    sequenza_jolly = jolly.json()["sequenza"]

    risposta_corretta_successiva = await client_inseritore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    assert risposta_corretta_successiva.status_code == 201
    stato_prima_chiusura = await client_amministratore.get(
        f"/api/gare/{gara_id}/stato-problemi"
    )
    assert stato_prima_chiusura.json()["dati"][0]["jolly_utilizzato"] is True

    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/fine-inserimenti-jolly"
        )
    ).status_code == 204
    risposta_errata = await client_inseritore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 0},
    )
    assert risposta_errata.status_code == 201

    classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    contributi = classifica.json()["dati"][0]
    assert contributi["punti_problemi"] == 20
    assert contributi["bonus_punti_per_ordine_risposte_corrette"] == 20
    assert contributi["penalita_punti_per_risposte_errate"] == -20
    assert classifica.status_code == 200
    contatori = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )
    assert (
        contatori.json()["dati"][0]["per_squadra"][str(squadra.json()["id"])][
            "jolly_utilizzato"
        ]
        is True
    )
    assert sequenza_jolly < risposta_corretta_successiva.json()["sequenza"]


@pytest.mark.anyio
async def test_eliminazione_consegna_riporta_jolly_non_utilizzato(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Eliminare l'unica consegna successiva rimuove l'utilizzo derivato."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Jolly consegna eliminata"}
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
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    jolly = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert jolly.status_code == 201
    consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 0},
    )
    assert consegna.status_code == 201
    stato_utilizzato = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert stato_utilizzato.json()["dati"][0]["jolly_utilizzato"] is True

    eliminazione = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )

    assert eliminazione.status_code == 201
    stato_eliminato = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert stato_eliminato.json()["dati"][0]["ha_jolly"] is True
    assert stato_eliminato.json()["dati"][0]["jolly_utilizzato"] is False


@pytest.mark.anyio
async def test_revisione_correttezza_non_rende_utilizzato_jolly(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una revisione non sposta temporalmente la consegna originaria."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Revisione consegna e jolly"}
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
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 41},
    )
    assert consegna.status_code == 201
    jolly = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert jolly.status_code == 201
    stato_prima_revisione = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert stato_prima_revisione.json()["dati"][0]["ha_jolly"] is True
    assert stato_prima_revisione.json()["dati"][0]["jolly_utilizzato"] is False

    revisione = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )

    assert revisione.status_code == 201
    consegne = await client_amministratore.get(
        f"/api/gare/{gara['id']}/consegne"
    )
    assert consegne.json()["dati"][0]["corretta"] is True
    stato_revisionato = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert stato_revisionato.json()["dati"][0]["ha_jolly"] is True
    assert stato_revisionato.json()["dati"][0]["jolly_utilizzato"] is False


@pytest.mark.anyio
async def test_chiusura_assegna_primo_problema_per_numero_e_non_sostituisce(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La chiusura assegna il primo problema ufficiale solo ai mancanti."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Ordine jolly d'ufficio"}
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
                json={"num": numero, "nome": f"Squadra {numero}"},
            )
        ).json()
        for numero in (1, 2, 3)
    ]
    scambio = await client_amministratore.post(
        f"/api/gare/{gara['id']}/problemi/{problemi[0]['id']}/revisioni-parametri",
        json={"num": 2},
    )
    assert scambio.status_code == 201
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    jolly_esistente = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[0]['id']}/jolly",
        json={"problema_id": problemi[0]["id"]},
    )
    assert jolly_esistente.status_code == 201
    risposta_precedente = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[1]['id']}/consegne",
        json={"problema_id": problemi[1]["id"], "risposta_consegnata": 2},
    )
    assert risposta_precedente.status_code == 201
    risposta_errata_precedente = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[2]['id']}/consegne",
        json={"problema_id": problemi[1]["id"], "risposta_consegnata": 0},
    )
    assert risposta_errata_precedente.status_code == 201
    classifica_prima_chiusura = await client_amministratore.get(
        f"/api/gare/{gara['id']}/classifica-squadre"
    )
    penalita_precedente = next(
        elemento["penalita_punti_per_risposte_errate"]
        for elemento in classifica_prima_chiusura.json()["dati"]
        if elemento["squadra_id"] == squadre[2]["id"]
    )

    chiusura = await client_amministratore.post(
        f"/api/gare/{gara['id']}/fine-inserimenti-jolly"
    )

    assert chiusura.status_code == 204
    jolly_squadre = await mersenne_backend.persistenza.jolly.Jolly.filter(
        gara_id=gara["id"]
    ).order_by("sequenza")
    assert [elemento.__dict__["squadra_id"] for elemento in jolly_squadre] == [
        squadre[0]["id"],
        squadre[1]["id"],
        squadre[2]["id"],
    ]
    assert [elemento.problema_id for elemento in jolly_squadre] == [
        problemi[0]["id"],
        problemi[1]["id"],
        problemi[1]["id"],
    ]
    assert jolly_squadre[0].id == jolly_esistente.json()["id"]
    evento_chiusura = await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara["id"],
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
    ).get()
    assert all(
        elemento.sequenza < evento_chiusura.sequenza
        for elemento in jolly_squadre
    )
    stato_ufficio = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    stato_squadra_errata = next(
        elemento
        for elemento in stato_ufficio.json()["dati"]
        if elemento["squadra_id"] == squadre[2]["id"]
    )
    assert stato_squadra_errata["jolly_utilizzato"] is False
    classifica_dopo_chiusura = await client_amministratore.get(
        f"/api/gare/{gara['id']}/classifica-squadre"
    )
    penalita_dopo = next(
        elemento["penalita_punti_per_risposte_errate"]
        for elemento in classifica_dopo_chiusura.json()["dati"]
        if elemento["squadra_id"] == squadre[2]["id"]
    )
    assert penalita_dopo == penalita_precedente


@pytest.mark.anyio
async def test_chiusura_senza_problemi_non_registra_eventi_parziali(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La chiusura rifiuta i default se manca un problema assegnabile."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Nessun problema per jolly"}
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
    sequenza_precedente = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima

    chiusura = await client_amministratore.post(
        f"/api/gare/{gara['id']}/fine-inserimenti-jolly"
    )

    assert chiusura.status_code == 409
    assert (
        await mersenne_backend.persistenza.jolly.Jolly.filter(
            gara_id=gara["id"], squadra_id=squadra["id"]
        ).count()
        == 0
    )
    assert not await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara["id"],
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
    ).exists()
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima == sequenza_precedente


@pytest.mark.anyio
async def test_chiusura_prima_avvio_non_assegna_jolly_d_ufficio(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La chiusura con squadre mancanti richiede una gara avviata."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Jolly prima dell'avvio"}
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    sequenza_precedente = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima

    chiusura = await client_amministratore.post(
        f"/api/gare/{gara['id']}/fine-inserimenti-jolly"
    )

    assert chiusura.status_code == 409
    assert not await mersenne_backend.persistenza.jolly.Jolly.filter(
        gara_id=gara["id"], squadra_id=squadra["id"], problema_id=problema["id"]
    ).exists()
    assert not await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara["id"],
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
    ).exists()
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima == sequenza_precedente


@pytest.mark.anyio
async def test_chiusura_jolly_rollback_tutte_le_assegnazioni(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Un errore intermedio annulla jolly, sequenze e chiusura."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Rollback chiusura jolly"}
        )
    ).json()
    await client_amministratore.post(
        f"/api/gare/{gara['id']}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    squadre = [
        (
            await client_amministratore.post(
                f"/api/gare/{gara['id']}/squadre",
                json={"num": numero, "nome": f"Squadra {numero}"},
            )
        ).json()
        for numero in (1, 2)
    ]
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    sequenza_precedente = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima
    with unittest.mock.patch.object(
        mersenne_backend.persistenza.jolly.Jolly,
        "registra",
        wraps=mersenne_backend.persistenza.jolly.Jolly.registra,
        side_effect=[
            unittest.mock.DEFAULT,
            RuntimeError("Errore simulato durante l'assegnazione"),
        ],
    ) as crea_jolly_mock:
        with pytest.raises(RuntimeError, match="Errore simulato"):
            await client_amministratore.post(
                f"/api/gare/{gara['id']}/fine-inserimenti-jolly"
            )

    assert crea_jolly_mock.await_count == 2
    assert (
        await mersenne_backend.persistenza.jolly.Jolly.filter(
            gara_id=gara["id"],
            squadra_id__in=[squadra["id"] for squadra in squadre],
        ).count()
        == 0
    )
    assert not await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara["id"],
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
    ).exists()
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima == sequenza_precedente


@pytest.mark.anyio
async def test_creazione_jolly_rifiuta_risorse_autorizzazioni_e_stati(
    client_amministratore: httpx.AsyncClient,
    client_pubblico: httpx.AsyncClient,
    crea_inseritore: collections.abc.Callable[
        ..., collections.abc.Awaitable[object]
    ],
    crea_client_inseritore: collections.abc.Callable[
        ..., collections.abc.Awaitable[httpx.AsyncClient]
    ],
) -> None:
    """La creazione del jolly verifica risorse, ruolo e stato della gara."""
    inseritore = await crea_inseritore("inseritore-jolly-validazioni")
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Jolly validazioni"}
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    client_inseritore = await crea_client_inseritore(inseritore)

    prima_dell_avvio = await client_inseritore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert prima_dell_avvio.status_code == 409
    assert (
        await client_pubblico.get("/api/gare/999999/jolly")
    ).status_code == 404
    inseritore_non_assegnato = await crea_inseritore(
        "inseritore-jolly-non-assegnato-creazione"
    )
    client_non_assegnato = await crea_client_inseritore(
        inseritore_non_assegnato
    )
    assert (
        await client_non_assegnato.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
            json={"problema_id": problema["id"]},
        )
    ).status_code == 403
    squadra_inesistente = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/999999/jolly",
        json={"problema_id": problema["id"]},
    )
    problema_inesistente = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
        json={"problema_id": 999999},
    )
    assert squadra_inesistente.status_code == 404
    assert problema_inesistente.status_code == 404
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204

    jolly = await client_inseritore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert jolly.status_code == 201
    duplicato = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert duplicato.status_code == 409
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/sospendi")
    ).status_code == 204
    sospeso = await client_inseritore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert sospeso.status_code == 409


@pytest.mark.anyio
async def test_revisioni_ed_eliminazioni_jolly_validano_vincoli(
    client_amministratore: httpx.AsyncClient,
    client_pubblico: httpx.AsyncClient,
    crea_inseritore: collections.abc.Callable[
        ..., collections.abc.Awaitable[object]
    ],
    crea_client_inseritore: collections.abc.Callable[
        ..., collections.abc.Awaitable[httpx.AsyncClient]
    ],
) -> None:
    """Revisioni ed eliminazioni del jolly mantengono i vincoli applicativi."""
    inseritore = await crea_inseritore("inseritore-jolly-revisioni")
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Jolly revisioni"}
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra"},
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    client_inseritore = await crea_client_inseritore(inseritore)
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    jolly = await client_inseritore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert jolly.status_code == 201
    jolly_id = jolly.json()["id"]
    eliminazione_inseritore = await client_inseritore.delete(
        f"/api/gare/{gara['id']}/jolly/{jolly_id}"
    )
    assert eliminazione_inseritore.status_code == 403
    assert (
        await client_amministratore.delete(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/inseritori/"
            "inseritore-jolly-revisioni"
        )
    ).status_code == 204
    revisione_non_assegnato = await client_inseritore.post(
        f"/api/gare/{gara['id']}/jolly/{jolly_id}/revisioni",
        json={"problema_id": problema["id"]},
    )
    assert revisione_non_assegnato.status_code == 403
    assert (
        await client_amministratore.put(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/inseritori/"
            "inseritore-jolly-revisioni"
        )
    ).status_code == 204
    consegna_prima_chiusura = await client_inseritore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna_prima_chiusura.status_code == 201
    revisione_dopo_corretta = await client_inseritore.post(
        f"/api/gare/{gara['id']}/jolly/{jolly_id}/revisioni",
        json={"problema_id": problema["id"]},
    )
    assert revisione_dopo_corretta.status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/fine-inserimenti-jolly"
        )
    ).status_code == 204
    revisione_dopo_chiusura = await client_inseritore.post(
        f"/api/gare/{gara['id']}/jolly/{jolly_id}/revisioni",
        json={"problema_id": problema["id"]},
    )
    assert revisione_dopo_chiusura.status_code == 409

    revisione_inesistente = await client_amministratore.post(
        f"/api/gare/{gara['id']}/jolly/999999/revisioni",
        json={"problema_id": problema["id"]},
    )
    problema_inesistente = await client_amministratore.post(
        f"/api/gare/{gara['id']}/jolly/{jolly_id}/revisioni",
        json={"problema_id": 999999},
    )
    assert revisione_inesistente.status_code == 404
    assert problema_inesistente.status_code == 404

    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/sospendi")
    ).status_code == 204
    revisione_sospesa = await client_inseritore.post(
        f"/api/gare/{gara['id']}/jolly/{jolly_id}/revisioni",
        json={"problema_id": problema["id"]},
    )
    assert revisione_sospesa.status_code == 409

    await client_amministratore.post(f"/api/gare/{gara['id']}/riprendi")
    consegna = await client_inseritore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201
    revisione_dopo_corretta = await client_inseritore.post(
        f"/api/gare/{gara['id']}/jolly/{jolly_id}/revisioni",
        json={"problema_id": problema["id"]},
    )
    assert revisione_dopo_corretta.status_code == 409

    cronologia_inesistente = await client_pubblico.get(
        f"/api/gare/{gara['id']}/jolly/999999/revisioni"
    )
    assert cronologia_inesistente.status_code == 404
    gara_inesistente = await client_amministratore.delete(
        "/api/gare/999999/jolly/999999"
    )
    jolly_inesistente = await client_amministratore.delete(
        f"/api/gare/{gara['id']}/jolly/999999"
    )
    assert gara_inesistente.status_code == 404
    assert jolly_inesistente.status_code == 404
    assert (
        await client_amministratore.delete(
            f"/api/gare/{gara['id']}/jolly/{jolly_id}"
        )
    ).status_code == 204
    eliminato_di_nuovo = await client_amministratore.delete(
        f"/api/gare/{gara['id']}/jolly/{jolly_id}"
    )
    assert eliminato_di_nuovo.status_code == 409


@pytest.mark.anyio
async def test_amministratore_inserisce_jolly_e_bonus_dopo_il_termine(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'amministratore può correggere jolly e bonus dopo il termine."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara con premi"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/termina")
    ).status_code == 204

    jolly = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/jolly",
        json={"problema_id": problema.json()["id"]},
    )
    bonus = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/bonus-manuali",
        json={"punti": 5},
    )

    assert jolly.status_code == 201
    assert bonus.status_code == 201


@pytest.mark.anyio
async def test_amministratore_revisiona_jolly_e_bonus_dopo_il_termine(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'amministratore può revisionare jolly e bonus dopo il termine."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara revisionata"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    jolly = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/jolly",
        json={"problema_id": problema.json()["id"]},
    )
    bonus = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/bonus-manuali",
        json={"punti": 5},
    )
    assert jolly.status_code == 201
    assert bonus.status_code == 201
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/termina")
    ).status_code == 204

    revisione_jolly = await client_amministratore.post(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
        json={"problema_id": problema.json()["id"]},
    )
    revisione_bonus = await client_amministratore.post(
        f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}/revisioni",
        json={"punti": 7},
    )

    assert revisione_jolly.status_code == 201
    assert revisione_bonus.status_code == 201


@pytest.mark.anyio
async def test_revisione_jolly_futura_annulla_la_sequenza(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una revisione jolly futura non altera cronologia né proiezione."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara jolly futura"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    jolly = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/jolly",
        json={"problema_id": problema.json()["id"]},
    )
    prima = await client_amministratore.get(f"/api/gare/{gara_id}/jolly")

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
        json={
            "problema_id": problema.json()["id"],
            "tempo_gara_millisecondi": 86_400_000,
        },
    )

    assert revisione.status_code == 422
    assert (
        await mersenne_backend.persistenza.jolly.RevisioneJolly.filter(
            gara_id=gara_id, jolly_id=jolly.json()["id"]
        ).count()
        == 0
    )
    contatore = await (
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    )
    assert contatore.ultima == 2
    dopo = await client_amministratore.get(f"/api/gare/{gara_id}/jolly")
    assert dopo.json()["dati"] == prima.json()["dati"]
