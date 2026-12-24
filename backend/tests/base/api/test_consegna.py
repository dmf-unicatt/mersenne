# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica gli endpoint minimi di gestione delle gare."""

import datetime as dt
import importlib.util
import pathlib
import typing

import pytest

if typing.TYPE_CHECKING:
    import httpx

import mersenne_backend.api.bonus_manuale
import mersenne_backend.api.consegna
import mersenne_backend.api.gara
import mersenne_backend.api.jolly
import mersenne_backend.api.punteggio
import mersenne_backend.api.utente
import mersenne_backend.config.impostazioni
import mersenne_backend.dominio.bonus_manuale
import mersenne_backend.dominio.jolly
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
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punteggio
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente


@pytest.mark.anyio
async def test_revisioni_operative_possono_cambiare_risorse_effettive(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le revisioni cambiano risorse senza alterare l'origine persistente."""
    gara = await client_amministratore.post("/api/gare", json={"nome": "R"})
    gara_id = gara.json()["id"]
    squadra_uno = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Uno"}
    )
    squadra_due = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 2, "nome": "Due"}
    )
    problema_uno = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Uno", "risposta_corretta": 42},
    )
    problema_due = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Due", "risposta_corretta": 42},
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    squadra_uno_id = squadra_uno.json()["id"]
    squadra_due_id = squadra_due.json()["id"]
    problema_uno_id = problema_uno.json()["id"]
    problema_due_id = problema_due.json()["id"]

    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_uno_id}/consegne",
        json={"problema_id": problema_uno_id, "risposta_consegnata": 42},
    )
    revisione_risorsa_inesistente = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "modifica", "squadra_id": 999999},
    )
    assert revisione_risorsa_inesistente.status_code == 404
    revisione_consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "squadra_id": squadra_due_id,
            "problema_id": problema_due_id,
        },
    )
    assert revisione_consegna.status_code == 201
    consegne = await client_amministratore.get(f"/api/gare/{gara_id}/consegne")
    assert consegne.json()["dati"][0]["squadra_id"] == squadra_due_id
    assert consegne.json()["dati"][0]["problema_id"] == problema_due_id
    assert consegne.json()["dati"][0]["sequenza"] == consegna.json()["sequenza"]

    jolly = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_uno_id}/jolly",
        json={"problema_id": problema_uno_id},
    )
    revisione_jolly_vuota = await client_amministratore.post(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni", json={}
    )
    assert revisione_jolly_vuota.status_code == 422
    revisione_jolly = await client_amministratore.post(
        f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
        json={"squadra_id": squadra_due_id, "problema_id": problema_due_id},
    )
    assert revisione_jolly.status_code == 201
    jolly_correnti = await client_amministratore.get(
        f"/api/gare/{gara_id}/jolly"
    )
    assert jolly_correnti.json()["dati"][0]["squadra_id"] == squadra_due_id
    assert jolly_correnti.json()["dati"][0]["problema_id"] == problema_due_id

    bonus = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_uno_id}/bonus-manuali",
        json={"punti": 5},
    )

    async def nessun_bonus(
        *args: object, **kwargs: object
    ) -> list[mersenne_backend.dominio.bonus_manuale.BonusManuale]:
        del args, kwargs
        return []

    with monkeypatch.context() as contesto:
        contesto.setattr(
            mersenne_backend.persistenza.bonus_manuale,
            "proietta_bonus_manuali",
            nessun_bonus,
        )
        bonus_inesistente = await client_amministratore.post(
            f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}/revisioni",
            json={"punti": 9},
        )
    assert bonus_inesistente.status_code == 404

    async def nessun_jolly(
        *args: object, **kwargs: object
    ) -> list[mersenne_backend.dominio.jolly.Jolly]:
        del args, kwargs
        return []

    with monkeypatch.context() as contesto:
        contesto.setattr(
            mersenne_backend.persistenza.jolly, "proietta_jolly", nessun_jolly
        )
        jolly_inesistente = await client_amministratore.post(
            f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
            json={"problema_id": problema_due_id},
        )
    assert jolly_inesistente.status_code == 404
    revisione_bonus = await client_amministratore.post(
        f"/api/gare/{gara_id}/bonus-manuali/{bonus.json()['id']}/revisioni",
        json={"squadra_id": squadra_due_id, "punti": 9},
    )
    assert revisione_bonus.status_code == 201
    bonus_correnti = await client_amministratore.get(
        f"/api/gare/{gara_id}/bonus-manuali"
    )
    assert bonus_correnti.json()["dati"][0]["squadra_id"] == squadra_due_id
    assert bonus_correnti.json()["dati"][0]["punti"] == 9

    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara_id
        )
    )
    revisione_consegna = next(
        elemento.evento
        for elemento in documento.cronologia
        if isinstance(
            elemento.evento, mersenne_backend.io.json.EventoRevisioneConsegna
        )
    )
    revisione_jolly = next(
        elemento.evento
        for elemento in documento.cronologia
        if isinstance(
            elemento.evento, mersenne_backend.io.json.EventoRevisioneJolly
        )
    )
    revisione_bonus = next(
        elemento.evento
        for elemento in documento.cronologia
        if isinstance(
            elemento.evento,
            mersenne_backend.io.json.EventoRevisioneBonusManuale,
        )
    )
    assert revisione_consegna.snapshot.squadra.endswith(":2")
    assert revisione_consegna.snapshot.problema.endswith(":2")
    assert revisione_consegna.campi_modificati["squadra"] == (
        revisione_consegna.snapshot.squadra
    )
    assert revisione_consegna.campi_modificati["problema"] == (
        revisione_consegna.snapshot.problema
    )
    assert revisione_jolly.snapshot.squadra.endswith(":2")
    assert revisione_jolly.snapshot.problema.endswith(":2")
    assert revisione_bonus.snapshot.squadra.endswith(":2")
    journal = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
    )(gara_id)
    analisi_journal = (
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            journal,
            riferimento_temporale=dt.datetime(2030, 1, 1, tzinfo=dt.UTC),
        )
    )
    assert isinstance(
        analisi_journal, mersenne_backend.io.json.DocumentoJsonSorgente
    )
    revisioni_journal = [
        elemento.evento
        for elemento in analisi_journal.documento.cronologia
        if isinstance(
            elemento.evento,
            (
                mersenne_backend.io.json.EventoRevisioneConsegna,
                mersenne_backend.io.json.EventoRevisioneJolly,
                mersenne_backend.io.json.EventoRevisioneBonusManuale,
            ),
        )
    ]
    assert any(
        isinstance(evento, mersenne_backend.io.json.EventoRevisioneConsegna)
        and evento.snapshot.squadra.endswith(":2")
        and evento.snapshot.problema.endswith(":2")
        for evento in revisioni_journal
    )
    assert any(
        isinstance(evento, mersenne_backend.io.json.EventoRevisioneJolly)
        and evento.snapshot.squadra.endswith(":2")
        and evento.snapshot.problema.endswith(":2")
        for evento in revisioni_journal
    )
    assert any(
        isinstance(evento, mersenne_backend.io.json.EventoRevisioneBonusManuale)
        and evento.snapshot.squadra.endswith(":2")
        for evento in revisioni_journal
    )
    await mersenne_backend.io.importazione_json.importa_json_completo(
        documento, utente_id=1, verifica_viste=True
    )


@pytest.mark.anyio
async def test_revisioni_operative_integrate_conservano_catene_e_proiezioni(
    client_amministratore: httpx.AsyncClient,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
) -> None:
    """Consegne, jolly e bonus conservano catene e proiezioni storiche."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Catene operative integrate"}
        )
    ).json()
    squadra_uno = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre", json={"num": 1, "nome": "Uno"}
        )
    ).json()
    squadra_due = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre", json={"num": 2, "nome": "Due"}
        )
    ).json()
    problema_uno = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Uno", "risposta_corretta": 41},
        )
    ).json()
    problema_due = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Due", "risposta_corretta": 42},
        )
    ).json()
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara_id=gara["id"],
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(minutes=5),
    )

    consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra_uno['id']}/consegne",
        json={"problema_id": problema_uno["id"], "risposta_consegnata": 0},
    )
    assert consegna.status_code == 201
    consegna_dati = consegna.json()
    revisione_consegna_risorse = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/{consegna_dati['id']}/revisioni",
        json={
            "tipo": "modifica",
            "squadra_id": squadra_due["id"],
            "problema_id": problema_due["id"],
        },
    )
    assert revisione_consegna_risorse.status_code == 201
    revisione_consegna_risposta = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/{consegna_dati['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )
    assert revisione_consegna_risposta.status_code == 201
    revisione_consegna_tempo = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/{consegna_dati['id']}/revisioni",
        json={"tipo": "modifica", "tempo_gara_millisecondi": 1_000},
    )
    assert revisione_consegna_tempo.status_code == 201

    stato_dopo_consegna = (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/stato-problemi"
        )
    ).json()["dati"]
    contatori_dopo_consegna = (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/contatori-problemi"
        )
    ).json()["dati"]
    punteggi_dopo_consegna = (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/punteggi-problemi"
        )
    ).json()["dati"]
    classifica_dopo_consegna = (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/classifica-squadre"
        )
    ).json()["dati"]
    stato_problema_due = next(
        riga
        for riga in stato_dopo_consegna
        if riga["problema_id"] == problema_due["id"]
        and riga["squadra_id"] == squadra_due["id"]
    )
    contatori_problema_due = next(
        riga
        for riga in contatori_dopo_consegna
        if riga["problema_id"] == problema_due["id"]
    )
    punteggi_problema_due = next(
        riga
        for riga in punteggi_dopo_consegna
        if riga["problema_id"] == problema_due["id"]
    )
    classifica_squadra_due = next(
        riga
        for riga in classifica_dopo_consegna
        if riga["squadra_id"] == squadra_due["id"]
    )
    assert stato_problema_due["risolto"] is True
    assert contatori_problema_due["risposte_corrette"] == 1
    assert (
        contatori_problema_due["per_squadra"][str(squadra_due["id"])][
            "risposte_corrette"
        ]
        == 1
    )
    assert (
        classifica_squadra_due["punti_problemi"]
        == (punteggi_problema_due["valore_problema"])
    )

    jolly = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra_uno['id']}/jolly",
        json={"problema_id": problema_uno["id"]},
    )
    assert jolly.status_code == 201
    revisione_jolly = await client_amministratore.post(
        f"/api/gare/{gara['id']}/jolly/{jolly.json()['id']}/revisioni",
        json={
            "squadra_id": squadra_due["id"],
            "problema_id": problema_due["id"],
        },
    )
    assert revisione_jolly.status_code == 201
    classifica_con_jolly = (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/classifica-squadre"
        )
    ).json()["dati"]
    classifica_squadra_due_con_jolly = next(
        riga
        for riga in classifica_con_jolly
        if riga["squadra_id"] == squadra_due["id"]
    )
    assert (
        classifica_squadra_due_con_jolly["punti_problemi"]
        == (classifica_squadra_due["punti_problemi"])
    )
    contatori_con_jolly = (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/contatori-problemi"
        )
    ).json()["dati"]
    contatori_problema_due_con_jolly = next(
        riga
        for riga in contatori_con_jolly
        if riga["problema_id"] == problema_due["id"]
    )
    assert (
        contatori_problema_due_con_jolly["per_squadra"][str(squadra_due["id"])][
            "ha_jolly"
        ]
        is True
    )
    eliminazione_jolly = await client_amministratore.delete(
        f"/api/gare/{gara['id']}/jolly/{jolly.json()['id']}"
    )
    assert eliminazione_jolly.status_code == 204

    bonus = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra_uno['id']}/bonus-manuali",
        json={"punti": 5},
    )
    assert bonus.status_code == 201
    revisione_bonus_squadra = await client_amministratore.post(
        f"/api/gare/{gara['id']}/bonus-manuali/{bonus.json()['id']}/revisioni",
        json={"squadra_id": squadra_due["id"]},
    )
    assert revisione_bonus_squadra.status_code == 201
    classifica_bonus_trasferito = (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/classifica-squadre"
        )
    ).json()["dati"]
    assert (
        next(
            riga["bonus_manuali"]
            for riga in classifica_bonus_trasferito
            if riga["squadra_id"] == squadra_due["id"]
        )
        == 5
    )
    revisione_bonus_punti = await client_amministratore.post(
        f"/api/gare/{gara['id']}/bonus-manuali/{bonus.json()['id']}/revisioni",
        json={"punti": 7},
    )
    assert revisione_bonus_punti.status_code == 201
    revisione_bonus_tempo = await client_amministratore.post(
        f"/api/gare/{gara['id']}/bonus-manuali/{bonus.json()['id']}/revisioni",
        json={"tempo_gara_millisecondi": 1_000},
    )
    assert revisione_bonus_tempo.status_code == 201
    classifica_bonus_punti = (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/classifica-squadre"
        )
    ).json()["dati"]
    assert (
        next(
            riga["bonus_manuali"]
            for riga in classifica_bonus_punti
            if riga["squadra_id"] == squadra_due["id"]
        )
        == 7
    )

    eliminazione_consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/{consegna_dati['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )
    assert eliminazione_consegna.status_code == 201
    eliminazione_bonus = await client_amministratore.delete(
        f"/api/gare/{gara['id']}/bonus-manuali/{bonus.json()['id']}"
    )
    assert eliminazione_bonus.status_code == 204

    revisioni_consegna = (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/consegne/{consegna_dati['id']}/revisioni"
        )
    ).json()
    assert [riga["tipo"] for riga in revisioni_consegna] == [
        "modifica",
        "modifica",
        "modifica",
        "eliminazione",
    ]
    revisioni_bonus = (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/bonus-manuali/{bonus.json()['id']}/revisioni"
        )
    ).json()
    assert [riga["tipo"] for riga in revisioni_bonus] == [
        "modifica",
        "modifica",
        "modifica",
        "eliminazione",
    ]

    documento = await (
        mersenne_backend.io.esportazione_json.esporta_json_completo
    )(gara["id"])
    eventi_per_famiglia: dict[str, list[typing.Any]] = {
        "consegna": [],
        "jolly": [],
        "bonus_manuale": [],
    }
    for elemento in documento.cronologia:
        evento = elemento.evento
        if isinstance(evento, mersenne_backend.io.json.EventoConsegna):
            eventi_per_famiglia["consegna"].append(evento)
        elif isinstance(
            evento, mersenne_backend.io.json.EventoRevisioneConsegna
        ):
            eventi_per_famiglia["consegna"].append(evento)
        elif isinstance(evento, mersenne_backend.io.json.EventoJolly):
            eventi_per_famiglia["jolly"].append(evento)
        elif isinstance(evento, mersenne_backend.io.json.EventoRevisioneJolly):
            eventi_per_famiglia["jolly"].append(evento)
        elif isinstance(evento, mersenne_backend.io.json.EventoBonusManuale):
            eventi_per_famiglia["bonus_manuale"].append(evento)
        elif isinstance(
            evento, mersenne_backend.io.json.EventoRevisioneBonusManuale
        ):
            eventi_per_famiglia["bonus_manuale"].append(evento)

    for eventi in eventi_per_famiglia.values():
        riferimento_precedente = f"PROT:{eventi[0].sequenza}"
        for evento in eventi[1:]:
            assert evento.riferimento_revisione_precedente == (
                riferimento_precedente
            )
            riferimento_precedente = f"PROT:{evento.sequenza}"

    consegna_eventi = eventi_per_famiglia["consegna"]
    assert consegna_eventi[1].snapshot.squadra.endswith(":2")
    assert consegna_eventi[1].snapshot.problema.endswith(":2")
    assert consegna_eventi[2].snapshot.risposta_consegnata == 42
    assert consegna_eventi[2].snapshot.squadra.endswith(":2")
    assert consegna_eventi[2].snapshot.problema.endswith(":2")
    assert consegna_eventi[3].snapshot.tempo_gara == dt.timedelta(seconds=1)
    assert consegna_eventi[4].snapshot.attiva is False
    bonus_eventi = eventi_per_famiglia["bonus_manuale"]
    assert bonus_eventi[1].snapshot.squadra.endswith(":2")
    assert bonus_eventi[2].snapshot.squadra.endswith(":2")
    assert bonus_eventi[2].snapshot.punti == 7
    assert bonus_eventi[3].snapshot.tempo_gara == dt.timedelta(seconds=1)
    assert bonus_eventi[4].snapshot.attiva is False

    stato_finale = (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/stato-problemi"
        )
    ).json()["dati"]
    contatori_finali = (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/contatori-problemi"
        )
    ).json()["dati"]
    punteggi_finali = (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/punteggi-problemi"
        )
    ).json()["dati"]
    classifica_finale = (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/classifica-squadre"
        )
    ).json()["dati"]
    assert all(not riga["risolto"] for riga in stato_finale)
    assert all(riga["risposte_corrette"] == 0 for riga in contatori_finali)
    assert all(riga["punti_problemi"] == 0 for riga in classifica_finale)
    assert all(riga["bonus_manuali"] == 0 for riga in classifica_finale)
    assert all(
        all(not dati["ha_jolly"] for dati in riga["per_squadra"].values())
        for riga in contatori_finali
    )
    assert all(riga["valore_problema"] >= 0 for riga in punteggi_finali)

    journal = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
    )(gara["id"])
    importata_journal = typing.cast(
        "mersenne_backend.persistenza.gara.Gara",
        await (
            mersenne_backend.io.importazione_journal.importa_journal_esteso_completo
        )(journal, 1, "Catene operative integrate"),
    )
    journal_riesportato = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_completo
    )(importata_journal.id)
    assert journal_riesportato.splitlines()[1:] == journal.splitlines()[1:]

    importate_json = []
    for verifica_viste in (False, True):
        importata_json = await (
            mersenne_backend.io.importazione_json.importa_json_completo
        )(documento.model_dump_json(), 1, verifica_viste=verifica_viste)
        importate_json.append(importata_json)
        riesportato_json = (
            await mersenne_backend.io.esportazione_json.esporta_json_completo(
                importata_json.id
            )
        )
        dati_originali = documento.model_dump(mode="json")
        dati_riesportati = riesportato_json.model_dump(mode="json")
        for dati in (dati_originali, dati_riesportati):
            dati["esportato_il"] = None
            dati["punto_finale"]["tempo"] = None
            dati["gara"].pop("identita", None)
            dati["gara"].pop("esecuzione_id", None)
            dati["gara"].pop("linea_autorita_id", None)
            for elemento in dati["cronologia"]:
                evento = elemento["evento"]
                evento.pop("esecuzione_id", None)
                evento.pop("linea_autorita_id", None)
        assert dati_riesportati == dati_originali
    for importata_json in importate_json:
        risposta = await client_amministratore.get(
            f"/api/gare/{importata_json.id}/classifica-squadre"
        )
        assert risposta.status_code == 200
        assert all(
            riga["punti_problemi"] == 0 for riga in risposta.json()["dati"]
        )

    sequenza_iniziale = revisione_consegna_risorse.json()["sequenza"]
    sequenza_finale = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima
    punto_iniziale = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=sequenza_iniziale, tempo=None
    )
    punto_finale = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=sequenza_finale, tempo=None
    )
    incrementale_json = (
        await mersenne_backend.io.esportazione_json.esporta_json_incrementale(
            gara["id"], punto_iniziale, punto_finale
        )
    )
    riferimenti = {
        f"PROT:{elemento.evento.sequenza}"
        for elemento in documento.cronologia
        if hasattr(elemento.evento, "sequenza")
    }
    revisioni_incrementali = [
        elemento.evento
        for elemento in incrementale_json.cronologia
        if isinstance(
            elemento.evento,
            (
                mersenne_backend.io.json.EventoRevisioneConsegna,
                mersenne_backend.io.json.EventoRevisioneJolly,
                mersenne_backend.io.json.EventoRevisioneBonusManuale,
            ),
        )
    ]
    assert revisioni_incrementali
    assert all(
        evento.riferimento_revisione_precedente in riferimenti
        for evento in revisioni_incrementali
    )
    journal_incrementale = await (
        mersenne_backend.io.esportazione_journal.esporta_journal_esteso_incrementale
    )(gara["id"], punto_iniziale, punto_finale)
    analisi_incrementale = (
        mersenne_backend.io.importazione_journal.analizza_journal_esteso(
            journal_incrementale
        )
    )
    assert isinstance(
        analisi_incrementale,
        mersenne_backend.io.importazione_journal.AnalisiJournalIncrementale,
    )
    assert any(evento.codice == "112" for evento in analisi_incrementale.eventi)
    assert any(evento.codice == "132" for evento in analisi_incrementale.eventi)
    assert any(evento.codice == "122" for evento in analisi_incrementale.eventi)


@pytest.mark.anyio
async def test_revisione_consegna_verifica_squadra_precedente_e_destinazione(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable[
        [str], typing.Awaitable[mersenne_backend.persistenza.utente.Utente]
    ],
    crea_client_inseritore: typing.Callable[
        ..., typing.Awaitable[httpx.AsyncClient]
    ],
) -> None:
    """Una revisione richiede l'assegnazione a entrambe le squadre."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Autorizzazione revisione"}
        )
    ).json()
    squadra_precedente = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Precedente"},
        )
    ).json()
    squadra_destinazione = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 2, "nome": "Destinazione"},
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    inseritore = await crea_inseritore("inseritore-revisione-consegna")
    inseritore_client = await crea_client_inseritore(inseritore)
    try:
        assert (
            await client_amministratore.put(
                f"/api/gare/{gara['id']}/inseritori/"
                "inseritore-revisione-consegna"
            )
        ).status_code == 204
        assert (
            await client_amministratore.put(
                f"/api/gare/{gara['id']}/squadre/"
                f"{squadra_precedente['id']}/inseritori/"
                "inseritore-revisione-consegna"
            )
        ).status_code == 204
        assert (
            await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
        ).status_code == 204
        consegna = await inseritore_client.post(
            f"/api/gare/{gara['id']}/squadre/{squadra_precedente['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 41},
        )
        assert consegna.status_code == 201
        assert (
            await client_amministratore.post(
                f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}"
                "/revisioni",
                json={
                    "tipo": "modifica",
                    "squadra_id": squadra_destinazione["id"],
                },
            )
        ).status_code == 201

        senza_precedente = await inseritore_client.post(
            f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}"
            "/revisioni",
            json={"tipo": "modifica", "squadra_id": squadra_precedente["id"]},
        )
        assert senza_precedente.status_code == 403

        assert (
            await client_amministratore.put(
                f"/api/gare/{gara['id']}/squadre/"
                f"{squadra_destinazione['id']}/inseritori/"
                "inseritore-revisione-consegna"
            )
        ).status_code == 204
        assert (
            await client_amministratore.delete(
                f"/api/gare/{gara['id']}/squadre/"
                f"{squadra_precedente['id']}/inseritori/"
                "inseritore-revisione-consegna"
            )
        ).status_code == 204
        senza_destinazione = await inseritore_client.post(
            f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}"
            "/revisioni",
            json={"tipo": "modifica", "squadra_id": squadra_precedente["id"]},
        )
        assert senza_destinazione.status_code == 403

        assert (
            await client_amministratore.put(
                f"/api/gare/{gara['id']}/squadre/"
                f"{squadra_precedente['id']}/inseritori/"
                "inseritore-revisione-consegna"
            )
        ).status_code == 204
        revisione_autorizzata = await inseritore_client.post(
            f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}"
            "/revisioni",
            json={"tipo": "modifica", "squadra_id": squadra_destinazione["id"]},
        )
        assert revisione_autorizzata.status_code == 201
    finally:
        await inseritore_client.aclose()


percorso_main = pathlib.Path(__file__).parents[3] / "main.py"
spec = importlib.util.spec_from_file_location("main", percorso_main)
if spec is None or spec.loader is None:
    raise ImportError("Impossibile caricare il modulo principale")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)


@pytest.mark.anyio
async def test_eventi_operativi_conservano_1001_millisecondi(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Consegne, jolly e bonus usano la precisione temporale esatta."""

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
        mersenne_backend.api.bonus_manuale,
        mersenne_backend.api.consegna,
        mersenne_backend.api.gara,
        mersenne_backend.api.jolly,
        mersenne_backend.persistenza.tempo,
    ):
        monkeypatch.setattr(modulo, "dt", OrologioModulo())
    monkeypatch.setattr(
        mersenne_backend.persistenza.identita,
        "ora_corrente_utc",
        lambda: Orologio.corrente,
    )

    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Precisione operativa"}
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
    Orologio.corrente += dt.timedelta(milliseconds=1001)

    jolly = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    bonus = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/bonus-manuali",
        json={"punti": 3},
    )
    consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert jolly.status_code == bonus.status_code == consegna.status_code == 201
    assert jolly.json()["tempo_gara"] == bonus.json()["tempo_gara"]
    assert consegna.json()["tempo_gara"] == jolly.json()["tempo_gara"]
    assert (
        await mersenne_backend.persistenza.jolly.Jolly.get(
            id=jolly.json()["id"]
        )
    ).tempo_gara_millisecondi == 1001
    assert (
        await mersenne_backend.persistenza.bonus_manuale.BonusManuale.get(
            id=bonus.json()["id"]
        )
    ).tempo_gara_millisecondi == 1001
    assert (
        await mersenne_backend.persistenza.consegna.Consegna.get(
            id=consegna.json()["id"]
        )
    ).tempo_gara_millisecondi == 1001

    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
            json={
                "tipo": "modifica",
                "risposta_consegnata": 42,
                "tempo_gara_millisecondi": 1002,
            },
        )
    ).status_code == 422
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/jolly/{jolly.json()['id']}/revisioni",
            json={
                "problema_id": problema["id"],
                "tempo_gara_millisecondi": 1002,
            },
        )
    ).status_code == 422
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/bonus-manuali/{bonus.json()['id']}/revisioni",
            json={"punti": 4, "tempo_gara_millisecondi": 1002},
        )
    ).status_code == 422


@pytest.mark.anyio
async def test_stato_problemi_esclude_la_consegna_eliminata(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'eliminazione di una consegna aggiorna lo stato del problema."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Eliminazione stato"}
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
    consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201
    assert (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/stato-problemi"
        )
    ).json()["dati"][0]["risolto"] is True

    revisione = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )
    assert revisione.status_code == 201
    cronologia = await client_amministratore.get(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni"
    )
    assert cronologia.status_code == 200

    stato = await client_amministratore.get(
        f"/api/gare/{gara['id']}/stato-problemi"
    )
    assert stato.json()["dati"][0]["risolto"] is False
    assert stato.json()["dati"][0]["risposte_errate"] == 0
    incrementale = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/incrementale",
        json={
            "punto_iniziale": {"sequenza": 0},
            "punto_finale": {"sequenza": 0},
        },
    )
    assert incrementale.status_code == 200
    assert incrementale.json()["elementi_modificati"] == {"dati": []}


@pytest.mark.anyio
async def test_inseritore_registra_consegna_solo_per_squadra_assegnata(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable[..., typing.Awaitable[object]],
    crea_client_inseritore: typing.Callable[
        ..., typing.Awaitable[httpx.AsyncClient]
    ],
) -> None:
    """Registra una consegna e rifiuta un inseritore non assegnato."""
    inseritore = await crea_inseritore("inseritore-consegne")
    creazione_gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara con consegne"}
    )
    gara_id = creazione_gara.json()["id"]
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    squadra_id = squadra.json()["id"]
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    problema_id = problema.json()["id"]
    inseritore_client = await crea_client_inseritore(inseritore)
    try:
        inseritore_non_assegnato = await crea_inseritore(
            "inseritore-consegne-non-assegnato"
        )
        client_non_assegnato_consegna = await crea_client_inseritore(
            inseritore_non_assegnato
        )
        consegna_non_autorizzata = await client_non_assegnato_consegna.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={"problema_id": problema_id, "risposta_consegnata": 42},
        )
        assert consegna_non_autorizzata.status_code == 403
        consegna = await inseritore_client.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={"problema_id": problema_id, "risposta_consegnata": 42},
        )
        assert consegna.status_code == 201
        revisione_non_autorizzata = await client_non_assegnato_consegna.post(
            f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
            json={"tipo": "modifica", "risposta_consegnata": 41},
        )
        eliminazione_non_autorizzata = await client_non_assegnato_consegna.post(
            f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
            json={"tipo": "eliminazione"},
        )
        assert revisione_non_autorizzata.status_code == 403
        assert eliminazione_non_autorizzata.status_code == 403
        assert consegna.json()["corretta"] is True
        revisione = await inseritore_client.post(
            f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
            json={"tipo": "modifica", "risposta_consegnata": 41},
        )
        assert revisione.status_code == 201
        jolly = await inseritore_client.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/jolly",
            json={"problema_id": problema_id},
        )
        assert jolly.status_code == 201
        sequenza_prima_rimozione = (
            await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
                gara_id=gara_id
            )
        ).ultima
        await client_amministratore.delete(
            f"/api/gare/{gara_id}/inseritori/inseritore-consegne"
        )
        consegna_dopo_rimozione_gara = await inseritore_client.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={"problema_id": problema_id, "risposta_consegnata": 42},
        )
        assert consegna_dopo_rimozione_gara.status_code == 403
        assert (
            await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
                gara_id=gara_id
            )
        ).ultima == sequenza_prima_rimozione
        assert (
            await client_amministratore.put(
                f"/api/gare/{gara_id}/inseritori/inseritore-consegne"
            )
        ).status_code == 204
        creazione_inseritore_non_assegnato = await client_amministratore.post(
            "/api/utenti",
            json={
                "nome_utente": "inseritore-jolly-non-assegnato",
                "password": "password-sintetica-lunga",
            },
        )
        assert creazione_inseritore_non_assegnato.status_code == 201
        inseritore_non_assegnato = (
            await mersenne_backend.persistenza.utente.Utente.get(
                nome_utente="inseritore-jolly-non-assegnato"
            )
        )
        client_non_assegnato = await crea_client_inseritore(
            inseritore_non_assegnato
        )
        revisione_non_assegnato = await client_non_assegnato.post(
            f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
            json={"problema_id": problema_id},
        )
        eliminazione_non_assegnato = await client_non_assegnato.delete(
            f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}"
        )
        assert revisione_non_assegnato.status_code == 403
        assert eliminazione_non_assegnato.status_code == 403
        eliminazione_inseritore = await inseritore_client.delete(
            f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}"
        )
        assert eliminazione_inseritore.status_code == 403
        chiusura = await client_amministratore.post(
            f"/api/gare/{gara_id}/termina"
        )
        assert chiusura.status_code == 204
        consegna_dopo_chiusura = await inseritore_client.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={"problema_id": problema_id, "risposta_consegnata": 42},
        )
        assert consegna_dopo_chiusura.status_code == 409
        jolly_dopo_chiusura = await inseritore_client.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/jolly",
            json={"problema_id": problema_id},
        )
        assert jolly_dopo_chiusura.status_code == 409
        revisione_jolly_dopo_chiusura = await inseritore_client.post(
            f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
            json={"problema_id": problema_id},
        )
        assert revisione_jolly_dopo_chiusura.status_code == 409
        revisione_consegna_dopo_chiusura = await inseritore_client.post(
            f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
            json={"tipo": "modifica", "risposta_consegnata": 42},
        )
        assert revisione_consegna_dopo_chiusura.status_code == 409
        revisione_amministratore = await client_amministratore.post(
            f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
            json={"tipo": "modifica", "risposta_consegnata": 42},
        )
        assert revisione_amministratore.status_code == 201
        consegna_amministratore = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={"problema_id": problema_id, "risposta_consegnata": 41},
        )
        assert consegna_amministratore.status_code == 201
        seconda_squadra = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre", json={"num": 2, "nome": "Squadra 2"}
        )
        jolly_amministratore = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre/{seconda_squadra.json()['id']}/jolly",
            json={"problema_id": problema_id},
        )
        assert jolly_amministratore.status_code == 201
        revisione_jolly_amministratore = await client_amministratore.post(
            f"/api/gare/{gara_id}/jolly/{jolly.json()['id']}/revisioni",
            json={"problema_id": problema_id},
        )
        assert revisione_jolly_amministratore.status_code == 201
    finally:
        await inseritore_client.aclose()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "condizione",
    ("sessione-revocata", "sessione-scaduta", "account-disattivato"),
)
async def test_sessione_o_account_non_utilizzabile_non_consuma_sequenza(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable[
        [str], typing.Awaitable[mersenne_backend.persistenza.utente.Utente]
    ],
    crea_client_inseritore: typing.Callable[
        ..., typing.Awaitable[httpx.AsyncClient]
    ],
    condizione: str,
) -> None:
    """Lo stato corrente di sessione e account protegge la scrittura."""
    inseritore = await crea_inseritore("inseritore-sessione-revocata")
    await crea_client_inseritore(inseritore)
    gara_risposta = await client_amministratore.post(
        "/api/gare", json={"nome": "Sessione revocata prima della scrittura"}
    )
    gara_id = gara_risposta.json()["id"]
    squadra_risposta = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
    )
    problema_risposta = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    sessione = await (
        mersenne_backend.persistenza.utente.SessioneUtente.filter(
            utente=inseritore
        )
        .select_related("utente")
        .order_by("-creata_il")
        .first()
    )
    assert sessione is not None
    if condizione == "sessione-revocata":
        await mersenne_backend.persistenza.utente.SessioneUtente.filter(
            id=sessione.id
        ).update(revocata_il=1)
    elif condizione == "sessione-scaduta":
        await mersenne_backend.persistenza.utente.SessioneUtente.filter(
            id=sessione.id
        ).update(scade_il=1)
    else:
        disattivazione = await client_amministratore.put(
            f"/api/utenti/{inseritore.id}/attivazione", json={"attivo": False}
        )
        assert disattivazione.status_code == 204
    sequenza_iniziale = await (
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.filter(
            gara_id=gara_id
        ).first()
    )
    assert sequenza_iniziale is not None
    ultima_sequenza = sequenza_iniziale.ultima
    with pytest.raises(
        mersenne_backend.api.consegna.fastapi.HTTPException
    ) as errore:
        await mersenne_backend.api.consegna.crea_consegna(
            gara_id,
            squadra_risposta.json()["id"],
            mersenne_backend.api.consegna.ConsegnaCreazione(
                problema_id=problema_risposta.json()["id"],
                risposta_consegnata=42,
            ),
            sessione,
        )

    assert errore.value.status_code == 401
    await sequenza_iniziale.refresh_from_db()
    assert sequenza_iniziale.ultima == ultima_sequenza
    assert not await mersenne_backend.persistenza.consegna.Consegna.filter(
        gara_id=gara_id
    ).exists()


@pytest.mark.anyio
async def test_consegne_rifiutano_risorse_e_payload_non_validi(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Gli endpoint rifiutano risorse inesistenti e payload incoerenti."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Risorse consegne"}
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
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201

    squadra_inesistente = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/999999/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    problema_inesistente = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": 999999, "risposta_consegnata": 42},
    )
    assert squadra_inesistente.status_code == 404
    assert problema_inesistente.status_code == 404

    modifica_senza_risposta = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "modifica"},
    )
    eliminazione_con_dati = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "eliminazione", "risposta_consegnata": 42},
    )
    assert modifica_senza_risposta.status_code == 422
    assert eliminazione_con_dati.status_code == 422
    assert (
        await mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
            gara_id=gara["id"], consegna_id=consegna.json()["id"]
        ).count()
        == 0
    )

    revisione_inesistente = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/999999/revisioni",
        json={"tipo": "eliminazione"},
    )
    cronologia_inesistente = await client_amministratore.get(
        f"/api/gare/{gara['id']}/consegne/999999/revisioni"
    )
    gara_inesistente = await client_amministratore.get(
        "/api/gare/999999/consegne"
    )
    assert revisione_inesistente.status_code == 404
    assert cronologia_inesistente.status_code == 404
    assert gara_inesistente.status_code == 404


@pytest.mark.anyio
async def test_inseritore_non_amministratore_non_revisiona_consegna_sospesa(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable[..., typing.Awaitable[object]],
    crea_client_inseritore: typing.Callable[
        ..., typing.Awaitable[httpx.AsyncClient]
    ],
) -> None:
    """Una revisione dell'inseritore è rifiutata durante una sospensione."""
    inseritore = await crea_inseritore("inseritore-consegna-sospesa")
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Consegna sospesa"}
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
    consegna = await client_inseritore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 41},
    )
    assert consegna.status_code == 201
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/sospendi")
    ).status_code == 204

    consegna_sospesa = await client_inseritore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna_sospesa.status_code == 409

    revisione = await client_inseritore.post(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )
    assert revisione.status_code == 409
    assert (
        await mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
            gara_id=gara["id"], consegna_id=consegna.json()["id"]
        ).count()
        == 0
    )


@pytest.mark.anyio
async def test_consegna_rifiutata_prima_dell_avvio_della_gara(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Non si possono registrare consegne prima dell'avvio della gara."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara non iniziata"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    risposta = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )

    assert risposta.status_code == 409
    assert risposta.json()["detail"] == "La gara non è ancora iniziata"


@pytest.mark.anyio
async def test_elenco_consegne_rispetta_assegnazioni_alla_gara_e_squadra(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable,
    crea_client_inseritore: typing.Callable,
) -> None:
    """L'inseritore vede solo le consegne delle squadre autorizzate."""
    assegnato = await crea_inseritore("inseritore-lettura-consegne")
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara lettura consegne"}
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra autorizzata"},
        )
    ).json()
    altra_squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 2, "nome": "Squadra non autorizzata"},
        )
    ).json()
    assert (
        await client_amministratore.delete(
            f"/api/gare/{gara['id']}/squadre/{altra_squadra['id']}/"
            f"inseritori/{assegnato.nome_utente}"
        )
    ).status_code == 204
    non_assegnato = await crea_inseritore("inseritore-lettura-assente")
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema lettura", "risposta_corretta": 42},
        )
    ).json()
    await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    for id_squadra, risposta in (
        (squadra["id"], 42),
        (altra_squadra["id"], 41),
    ):
        creazione = await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{id_squadra}/consegne",
            json={
                "problema_id": problema["id"],
                "risposta_consegnata": risposta,
            },
        )
        assert creazione.status_code == 201
    client_assegnato = await crea_client_inseritore(assegnato)
    client_non_assegnato = await crea_client_inseritore(non_assegnato)

    lettura_assegnata = await client_assegnato.get(
        f"/api/gare/{gara['id']}/consegne"
    )
    lettura_non_assegnata = await client_non_assegnato.get(
        f"/api/gare/{gara['id']}/consegne"
    )
    lettura_amministrativa = await client_amministratore.get(
        f"/api/gare/{gara['id']}/consegne"
    )

    dati_assegnati = lettura_assegnata.json()["dati"]
    dati_non_assegnati = lettura_non_assegnata.json()["dati"]
    dati_amministrativi = lettura_amministrativa.json()["dati"]
    assert len(dati_assegnati) == 2
    assert dati_assegnati[0]["risposta_consegnata"] == 42
    assert dati_assegnati[1]["risposta_consegnata"] is None
    assert len(dati_non_assegnati) == 2
    assert all(
        elemento["risposta_consegnata"] is None
        for elemento in dati_non_assegnati
    )
    assert all(
        elemento["risposta_consegnata"] is not None
        for elemento in dati_amministrativi
    )


@pytest.mark.anyio
async def test_inseritore_assegnato_non_modifica_evento_altrui(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable,
    crea_client_inseritore: typing.Callable,
) -> None:
    """Un inseritore non può revisionare o eliminare consegne altrui."""
    primo = await crea_inseritore("inseritore-autore-consegna")
    secondo = await crea_inseritore("inseritore-secondo-consegna")
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara autori consegna"}
        )
    ).json()
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra autori"},
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema autori", "risposta_corretta": 42},
        )
    ).json()
    await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    client_primo = await crea_client_inseritore(primo)
    client_secondo = await crea_client_inseritore(secondo)
    consegna = await client_primo.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201

    revisione = await client_secondo.post(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 41},
    )
    eliminazione = await client_secondo.post(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )

    assert revisione.status_code == 403
    assert eliminazione.status_code == 403


@pytest.mark.anyio
async def test_premio_a_parita_va_alla_risposta_consegnata_prima(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """A parità di premio prevale la prima risposta consegnata."""
    gara = await client_amministratore.post(
        "/api/gare",
        json={
            "nome": "Gara parità premio",
            "criterio_assegnazione_premi": (
                "migliore_risposta_esclusa_prima_classificata"
            ),
        },
    )
    gara_id = gara.json()["id"]
    squadre = []
    for numero in (1, 2, 3):
        squadra = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": numero, "nome": f"Squadra {numero}"},
        )
        squadre.append(squadra.json()["id"])
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={
            "nome": "Problema parità premio",
            "risposta_corretta": 42,
            "valore_iniziale": 10,
        },
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    for squadra_id in squadre:
        risposta = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={
                "problema_id": problema.json()["id"],
                "risposta_consegnata": 42,
            },
        )
        assert risposta.status_code == 201
    bonus = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadre[0]}/bonus-manuali",
        json={"punti": 10},
    )
    assert bonus.status_code == 201

    classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    righe = {riga["squadra_id"]: riga for riga in classifica.json()["dati"]}

    assert righe[squadre[0]]["premio_assegnato"] is False
    assert righe[squadre[1]]["premio_assegnato"] is True
    assert righe[squadre[2]]["premio_assegnato"] is False


@pytest.mark.anyio
async def test_eliminazione_consegna_esclude_dai_contatori(
    client_amministratore: httpx.AsyncClient,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
) -> None:
    """Una consegna eliminata non contribuisce più ai contatori."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara eliminazione"}
    )
    gara_id = gara.json()["id"]
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(hours=3),
    )
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )

    revisione_oltre_durata = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 42,
            "tempo_gara_millisecondi": 7_200_001,
        },
    )
    assert revisione_oltre_durata.status_code == 201

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )
    assert revisione.status_code == 201
    contatori = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )

    assert contatori.json()["dati"][0]["risposte_corrette"] == 0
    assert contatori.json()["dati"][0]["risposte_errate"] == 0


@pytest.mark.anyio
async def test_consegna_squadra_ospite_esclusa_dai_contatori_globali(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una risposta ospite non modifica i contatori globali della gara."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara ospite"}
    )
    gara_id = gara.json()["id"]
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre",
        json={"num": 1, "nome": "Squadra ospite", "ospite": True},
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201

    contatori = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )

    assert contatori.json()["dati"][0]["risposte_corrette"] == 0
    assert contatori.json()["dati"][0]["risposte_errate"] == 0
    assert contatori.json()["dati"][0]["per_squadra"][
        str(squadra.json()["id"])
    ] == {
        "risposte_corrette": 1,
        "risposte_errate": 0,
        "punti_problema": 20,
        "penalita_punti_per_risposte_errate": 0,
        "bonus_punti_per_ordine_risposte_corrette": 20,
        "sequenza_prima_risposta_corretta": 2,
        "ha_jolly": False,
        "jolly_utilizzato": False,
        "punteggio_per_premio": None,
    }


@pytest.mark.anyio
async def test_revisione_parametro_ricalcola_consegna_precedente(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una revisione retroattiva aggiorna l'esito storico della consegna."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara retroattiva"}
    )
    gara_id = gara.json()["id"]
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 41},
    )
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    assert consegna.json()["corretta"] is False

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problema.json()['id']}/"
        "revisioni-parametri",
        json={"risposta_corretta": 42},
    )
    assert revisione.status_code == 201

    consegne = await client_amministratore.get(f"/api/gare/{gara_id}/consegne")

    assert consegne.json()["dati"][0]["corretta"] is True
    revisione_consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )
    assert revisione_consegna.status_code == 201
    classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    assert (
        classifica.json()["dati"][0]["bonus_punti_per_soluzione_completa"] == 50
    )


@pytest.mark.anyio
async def test_revisioni_consegna_formano_una_catena_lineare(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Due revisioni successive conservano la catena e lo storico."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara catena consegna"}
        )
    ).json()
    gara_id = gara["id"]
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/problemi",
            json={"nome": "Problema", "risposta_corretta": 43},
        )
    ).json()
    squadra_filler = (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": 2, "nome": "Squadra filler"},
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    filler = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_filler['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 40},
    )
    assert filler.status_code == 201
    filler_revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{filler.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 40},
    )
    assert filler_revisione.status_code == 201
    filler_seconda_revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{filler.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 40},
    )
    assert filler_seconda_revisione.status_code == 201
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 41},
    )
    assert consegna.status_code == 201
    consegna_dati = consegna.json()
    prima = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna_dati['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )
    seconda = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna_dati['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 43},
    )
    assert prima.status_code == 201
    assert seconda.status_code == 201
    prima_dati = prima.json()
    seconda_dati = seconda.json()
    assert consegna_dati["id"] != prima_dati["id"]
    assert consegna_dati["id"] != seconda_dati["id"]
    assert prima_dati["id"] != seconda_dati["id"]
    revisioni = await (
        mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
            gara_id=gara_id, consegna_id=consegna_dati["id"]
        ).order_by("sequenza")
    )
    assert len(revisioni) == 2
    assert revisioni[0].__dict__["revisione_precedente_id"] is None
    assert revisioni[1].__dict__["revisione_precedente_id"] == revisioni[0].id

    prima_proiezione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/incrementale",
        json={"punto_finale": {"sequenza": consegna_dati["sequenza"]}},
    )
    seconda_proiezione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/incrementale",
        json={"punto_finale": {"sequenza": prima_dati["sequenza"]}},
    )
    finale = await client_amministratore.get(f"/api/gare/{gara_id}/consegne")
    prima_dati_proiettati = next(
        elemento
        for elemento in prima_proiezione.json()["dati"]
        if elemento["id"] == consegna_dati["id"]
    )
    seconda_dati_proiettati = next(
        elemento
        for elemento in seconda_proiezione.json()["dati"]
        if elemento["id"] == consegna_dati["id"]
    )
    finale_dati_proiettati = next(
        elemento
        for elemento in finale.json()["dati"]
        if elemento["id"] == consegna_dati["id"]
    )
    assert prima_dati_proiettati["risposta_consegnata"] == 41
    assert seconda_dati_proiettati["risposta_consegnata"] == 42
    assert finale_dati_proiettati["risposta_consegnata"] == 43
    assert (
        prima_dati_proiettati["tempo_gara"]
        == seconda_dati_proiettati["tempo_gara"]
    )
    assert seconda_dati_proiettati["corretta"] is False
    assert finale_dati_proiettati["corretta"] is True
    terza = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna_dati['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )
    assert terza.status_code == 201
    terza_dati = terza.json()
    revisioni = await (
        mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
            gara_id=gara_id, consegna_id=consegna_dati["id"]
        ).order_by("sequenza")
    )
    assert len(revisioni) == 3
    assert revisioni[0].__dict__["revisione_precedente_id"] is None
    assert revisioni[1].__dict__["revisione_precedente_id"] == revisioni[0].id
    assert revisioni[2].__dict__["revisione_precedente_id"] == revisioni[1].id
    storico_terza = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/incrementale",
        json={"punto_finale": {"sequenza": terza_dati["sequenza"]}},
    )
    terza_proiettata = next(
        elemento
        for elemento in storico_terza.json()["dati"]
        if elemento["id"] == consegna_dati["id"]
    )
    assert terza_proiettata["risposta_consegnata"] == 42
    assert terza_proiettata["corretta"] is False
    sequenza_prima_eliminazione = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima
    eliminazione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna_dati['id']}/revisioni",
        json={"tipo": "eliminazione"},
    )
    assert eliminazione.status_code == 201
    sequenza_dopo_eliminazione = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima
    assert sequenza_dopo_eliminazione == sequenza_prima_eliminazione + 1
    revisione_dopo_eliminazione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna_dati['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 43},
    )
    assert revisione_dopo_eliminazione.status_code == 404
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima == sequenza_dopo_eliminazione


@pytest.mark.anyio
async def test_revisione_tempo_oltre_crescita_conserva_penalita_e_storico(
    client_amministratore: httpx.AsyncClient,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
) -> None:
    """Spostare un errore oltre la crescita modifica solo l'incremento."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara limite errori"}
        )
    ).json()
    gara_id = gara["id"]
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/revisioni-parametri",
            json={
                "durata_secondi": 7_200,
                "durata_crescita_secondi": 6_000,
                "incremento_punti_problema_per_risposta_errata": 5,
                "penalita_punti_squadra_per_risposta_errata": 7,
            },
        )
    ).status_code == 201
    squadra = (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/problemi",
            json={
                "nome": "Problema",
                "risposta_corretta": 42,
                "valore_iniziale": 20,
            },
        )
    ).json()
    avvio = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=110)
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=avvio,
    )
    consegna = typing.cast(
        "mersenne_backend.persistenza.consegna.Consegna",
        await crea_evento_sintetico(
            mersenne_backend.persistenza.consegna.Consegna,
            gara_id=gara_id,
            squadra_id=squadra["id"],
            problema_id=problema["id"],
            inseritore_id=1,
            risposta_consegnata=0,
            tempo_gara_millisecondi=90 * 60 * 1_000,
            avvenuto_il=avvio + dt.timedelta(minutes=90),
        ),
    )
    sequenza_consegna = consegna.sequenza
    prima = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )
    contatori_prima = prima.json()["dati"][0]
    assert contatori_prima["valore_iniziale"] == 20
    assert contatori_prima["incremento_punti_per_risposte_errate"] == 5
    assert (
        prima.json()["dati"][0]["per_squadra"][str(squadra["id"])][
            "penalita_punti_per_risposte_errate"
        ]
        == -7
    )
    punteggi_prima = await client_amministratore.get(
        f"/api/gare/{gara_id}/punteggi-problemi"
    )
    assert punteggi_prima.json()["dati"][0]["valore_problema"] == (
        contatori_prima["valore_iniziale"]
        + contatori_prima["crescita_punti_per_tempo"]
        + contatori_prima["incremento_punti_per_risposte_errate"]
    )
    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna.id}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 0,
            "tempo_gara_millisecondi": 105 * 60 * 1_000,
        },
    )
    assert revisione.status_code == 201
    dopo = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )
    contatori_dopo = dopo.json()["dati"][0]
    assert contatori_dopo["valore_iniziale"] == 20
    assert contatori_dopo["incremento_punti_per_risposte_errate"] == 0
    assert (
        dopo.json()["dati"][0]["per_squadra"][str(squadra["id"])][
            "penalita_punti_per_risposte_errate"
        ]
        == -7
    )
    stato = await client_amministratore.get(
        f"/api/gare/{gara_id}/stato-problemi"
    )
    punteggi = await client_amministratore.get(
        f"/api/gare/{gara_id}/punteggi-problemi"
    )
    classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    classifica_unica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-unica"
    )
    assert stato.json()["dati"][0]["risposte_errate"] == 1
    assert punteggi.json()["dati"][0]["valore_problema"] == (
        contatori_dopo["valore_iniziale"]
        + contatori_dopo["crescita_punti_per_tempo"]
        + contatori_dopo["incremento_punti_per_risposte_errate"]
    )
    assert classifica.json()["dati"][0]["punti_problemi"] == 0
    assert (
        classifica.json()["dati"][0]["penalita_punti_per_risposte_errate"] == -7
    )
    valore_problema_classifica_unica = classifica_unica.json()[
        "punteggi_problemi"
    ][0]["valore_problema"]
    assert (
        valore_problema_classifica_unica
        == punteggi.json()["dati"][0]["valore_problema"]
    )
    assert (
        classifica_unica.json()["classifica_squadre"][0]["punti_problemi"] == 0
    )
    assert (
        classifica_unica.json()["classifica_squadre"][0][
            "penalita_punti_per_risposte_errate"
        ]
        == -7
    )
    storico = await client_amministratore.post(
        f"/api/gare/{gara_id}/contatori-problemi/incrementale",
        json={"punto_finale": {"sequenza": sequenza_consegna}},
    )
    assert storico.status_code == 200
    contatori_storici = storico.json()["dati"][0]
    assert contatori_storici["incremento_punti_per_risposte_errate"] == 5
    punteggi_storici = await client_amministratore.post(
        f"/api/gare/{gara_id}/punteggi-problemi/incrementale",
        json={"punto_finale": {"sequenza": sequenza_consegna}},
    )
    assert punteggi_storici.status_code == 200
    assert punteggi_storici.json()["dati"][0]["valore_problema"] == (
        contatori_storici["valore_iniziale"]
        + contatori_storici["crescita_punti_per_tempo"]
        + contatori_storici["incremento_punti_per_risposte_errate"]
    )


@pytest.mark.anyio
async def test_consegna_consentita_dopo_la_durata_della_gara(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable[..., typing.Awaitable[object]],
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
    crea_client_inseritore: typing.Callable[
        ..., typing.Awaitable[httpx.AsyncClient]
    ],
) -> None:
    """Una consegna oltre la durata configurata viene registrata."""
    inseritore = await crea_inseritore("inseritore-durata")
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara terminata"}
    )
    gara_id = gara.json()["id"]
    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"durata_secondi": 60, "durata_crescita_secondi": 30},
    )
    assert revisione.status_code == 201
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(hours=3),
    )
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    secondo_problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 2", "risposta_corretta": 43},
    )
    inseritore_client = await crea_client_inseritore(inseritore)
    risposta = await inseritore_client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    revisione = await inseritore_client.post(
        f"/api/gare/{gara_id}/consegne/{risposta.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 41,
            "tempo_gara_millisecondi": 7_200_001,
        },
    )
    jolly = await inseritore_client.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/jolly",
        json={"problema_id": secondo_problema.json()["id"]},
    )
    seconda_squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 2, "nome": "Squadra 2"}
    )
    await client_amministratore.post(
        f"/api/gare/{gara_id}/fine-inserimenti-jolly"
    )
    jolly_dopo_chiusura = await inseritore_client.post(
        f"/api/gare/{gara_id}/squadre/{seconda_squadra.json()['id']}/jolly",
        json={"problema_id": secondo_problema.json()["id"]},
    )

    assert risposta.status_code == 201
    assert revisione.status_code == 201
    assert jolly.status_code == 201
    assert jolly_dopo_chiusura.status_code == 409


@pytest.mark.anyio
async def test_revisione_consegna_rifiuta_tempo_di_gara_futuro(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una revisione non può spostare un evento nel futuro della gara."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Gara futura"}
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
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    consegna = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )

    revisione = await client_amministratore.post(
        f"/api/gare/{gara['id']}/consegne/{consegna.json()['id']}/revisioni",
        json={
            "tipo": "modifica",
            "risposta_consegnata": 42,
            "tempo_gara_millisecondi": 86_400_000,
        },
    )

    assert revisione.status_code == 422
    assert (
        await mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
            gara_id=gara["id"], consegna_id=consegna.json()["id"]
        ).count()
        == 0
    )
    contatore = await (
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    )
    assert contatore.ultima == 2
    proiezione = await client_amministratore.get(
        f"/api/gare/{gara['id']}/consegne"
    )
    assert proiezione.status_code == 200
    assert proiezione.json()["dati"][0]["risposta_consegnata"] == 42
    assert proiezione.json()["dati"][0]["corretta"] is True


@pytest.mark.anyio
async def test_revisioni_consegna_non_condividono_la_sequenza(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La stessa gara non può avere due revisioni con la stessa sequenza."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara revisione"}
    )
    gara_id = gara.json()["id"]
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 41},
    )
    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/consegne/{consegna.json()['id']}/revisioni",
        json={"tipo": "modifica", "risposta_consegnata": 42},
    )
    modello = await (
        mersenne_backend.persistenza.consegna.RevisioneConsegna
    ).get(id=revisione.json()["id"])
    consegna_modello = await modello.consegna
    inseritore = await modello.inseritore

    with pytest.raises(ValueError, match="sequenza richiesta"):
        await (
            mersenne_backend.persistenza.consegna.RevisioneConsegna
        ).crea_importato(
            gara_id=gara_id,
            consegna_id=consegna_modello.id,
            inseritore_id=inseritore.id,
            tipo="modifica",
            risposta_consegnata=43,
            avvenuto_il=modello.avvenuto_il,
            sequenza=modello.sequenza,
        )
