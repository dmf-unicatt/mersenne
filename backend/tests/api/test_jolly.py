# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica gli endpoint minimi di gestione delle gare."""

import importlib.util
import pathlib
import typing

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

percorso_main = pathlib.Path(__file__).parents[2] / "main.py"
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
    assert await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara_id,
        amministratore_id=1,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.FINE_INSERIMENTO_JOLLY,
    ).exists()

    jolly_amministratore = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_due['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert jolly_amministratore.status_code == 201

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
    ] == [jolly_amministratore.json()["id"]]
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
    crea_client_inseritore: collections.abc.Callable,
) -> None:
    """Le scelte dei jolly sono filtrate prima della chiusura."""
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
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    await mersenne_backend.api.utente.crea_utente(
        mersenne_backend.api.utente.UtenteCreazione(
            nome_utente="inseritore-jolly-visibile", password="password"
        ),
        amministratore,
    )
    await mersenne_backend.api.utente.crea_utente(
        mersenne_backend.api.utente.UtenteCreazione(
            nome_utente="inseritore-jolly-nascosto", password="password"
        ),
        amministratore,
    )
    await client_amministratore.put(
        f"/api/gare/{gara['id']}/squadre/{squadra_assegnata['id']}/inseritori/"
        "inseritore-jolly-visibile"
    )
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
    inseritore_assegnato = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="inseritore-jolly-visibile"
    )
    inseritore_non_assegnato = (
        await mersenne_backend.persistenza.utente.Utente.get(
            nome_utente="inseritore-jolly-nascosto"
        )
    )
    client_assegnato = await crea_client_inseritore(inseritore_assegnato)
    client_non_assegnato = await crea_client_inseritore(
        inseritore_non_assegnato
    )
    try:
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
    assert prima_chiusura.json()["dati"][0]["jolly_utilizzato"] is False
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
async def test_jolly_rifiutato_dopo_risposta_corretta(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: collections.abc.Callable[
        ..., collections.abc.Awaitable[object]
    ],
    crea_client_inseritore: collections.abc.Callable[
        ..., collections.abc.Awaitable[httpx.AsyncClient]
    ],
) -> None:
    """Una squadra non può scegliere il jolly dopo una risposta corretta."""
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
    inseritore = await crea_inseritore("inseritore-jolly-dopo-corretta")
    await client_amministratore.put(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/inseritori/"
        "inseritore-jolly-dopo-corretta"
    )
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
    assert jolly.status_code == 409
    assert (
        await mersenne_backend.persistenza.jolly.Jolly.filter(
            gara_id=gara_id, squadra_id=squadra.json()["id"]
        ).count()
        == 0
    )
    sequenza_prima = await (
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    )
    jolly_amministratore = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/jolly",
        json={"problema_id": problema.json()["id"]},
    )
    assert jolly_amministratore.status_code == 201
    assert await mersenne_backend.persistenza.jolly.Jolly.filter(
        id=jolly_amministratore.json()["id"],
        gara_id=gara_id,
        squadra_id=squadra.json()["id"],
        problema_id=problema.json()["id"],
    ).exists()
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara_id
        )
    ).ultima == sequenza_prima.ultima + 1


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
    inseritore = await crea_inseritore("inseritore-jolly-validazioni")
    await client_amministratore.put(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/inseritori/"
        "inseritore-jolly-validazioni"
    )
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
    inseritore = await crea_inseritore("inseritore-jolly-revisioni")
    await client_amministratore.put(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/inseritori/"
        "inseritore-jolly-revisioni"
    )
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
    assert revisione_dopo_corretta.status_code == 409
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
