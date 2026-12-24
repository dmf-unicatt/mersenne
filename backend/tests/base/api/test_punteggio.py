# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica gli endpoint minimi di gestione delle gare."""

import datetime as dt
import hashlib
import importlib.util
import pathlib
import typing

import pytest

if typing.TYPE_CHECKING:
    import httpx

import mersenne_backend.api.consegna
import mersenne_backend.api.punteggio
import mersenne_backend.api.utente
import mersenne_backend.config.impostazioni
import mersenne_backend.dominio.consegna
import mersenne_backend.dominio.gara
import mersenne_backend.dominio.jolly
import mersenne_backend.dominio.problema
import mersenne_backend.dominio.punteggio
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.squadra
import mersenne_backend.dominio.tempo
import mersenne_backend.io.esportazione_json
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

percorso_main = pathlib.Path(__file__).parents[3] / "main.py"
spec = importlib.util.spec_from_file_location("main", percorso_main)
if spec is None or spec.loader is None:
    raise ImportError("Impossibile caricare il modulo principale")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)


@pytest.mark.anyio
async def test_durata_crescita_non_supera_la_durata_della_gara(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Creazione e revisione rifiutano una crescita più lunga della gara."""
    creazione = await client_amministratore.post(
        "/api/gare",
        json={
            "nome": "Gara durata non valida",
            "durata_secondi": 60,
            "durata_crescita_secondi": 61,
        },
    )
    assert creazione.status_code == 422

    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara durata valida"}
    )
    revisione = await client_amministratore.post(
        f"/api/gare/{gara.json()['id']}/revisioni-parametri",
        json={"durata_secondi": 60, "durata_crescita_secondi": 61},
    )

    assert revisione.status_code == 422


@pytest.mark.anyio
async def test_classifica_oscurata_al_pubblico_fino_al_termine(
    client_amministratore: httpx.AsyncClient,
    client_pubblico: httpx.AsyncClient,
    crea_inseritore: typing.Callable[..., typing.Awaitable[object]],
    crea_client_inseritore: typing.Callable[
        ..., typing.Awaitable[httpx.AsyncClient]
    ],
) -> None:
    """Il termine rende pubblica la classifica precedentemente oscurata."""
    creazione = await client_amministratore.post(
        "/api/gare",
        json={
            "nome": "Gara con classifica oscurata",
            "durata_secondi": 60,
            "durata_crescita_secondi": 60,
            "durata_oscuramento_secondi": 30,
        },
    )
    gara_id = creazione.json()["id"]
    prima_dell_avvio = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    assert prima_dell_avvio.status_code == 200
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(seconds=45),
        sequenza=1,
    )

    oscurata = await client_pubblico.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    proiezione_pre_oscuramento = await client_pubblico.post(
        f"/api/gare/{gara_id}/classifica-squadre/incrementale",
        json={"punto_finale": {"sequenza": 1}},
    )
    assert oscurata.status_code == 409
    assert proiezione_pre_oscuramento.status_code == 200
    punto_oscuramento = (
        await client_amministratore.get(
            f"/api/gare/{gara_id}/classifica-squadre"
        )
    ).json()["punto_corrente"]

    viste_pubbliche = [
        f"/api/gare/{gara_id}",
        f"/api/gare/{gara_id}/stato",
        f"/api/gare/{gara_id}/problemi",
        f"/api/gare/{gara_id}/squadre",
        f"/api/gare/{gara_id}/consegne",
        f"/api/gare/{gara_id}/jolly",
        f"/api/gare/{gara_id}/bonus-manuali",
        f"/api/gare/{gara_id}/contatori-problemi",
        f"/api/gare/{gara_id}/stato-problemi",
        f"/api/gare/{gara_id}/punteggi-problemi",
        f"/api/gare/{gara_id}/classifica-unica",
    ]
    for percorso in viste_pubbliche:
        assert (await client_pubblico.get(percorso)).status_code == 409

    viste_incrementali = [
        "problemi",
        "squadre",
        "consegne",
        "jolly",
        "bonus-manuali",
        "contatori-problemi",
        "stato-problemi",
        "punteggi-problemi",
        "classifica-unica",
    ]
    for vista in viste_incrementali:
        assert (
            await client_pubblico.post(
                f"/api/gare/{gara_id}/{vista}/incrementale",
                json={"punto_finale": {"tempo": punto_oscuramento["tempo"]}},
            )
        ).status_code == 409, vista

    inseritore = await crea_inseritore("inseritore-classifica")
    client_inseritore = await crea_client_inseritore(inseritore)
    risposta_inseritore = await client_inseritore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    assert risposta_inseritore.status_code == 200

    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/sospendi")
    ).status_code == 204
    durante_sospensione = await client_pubblico.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    assert durante_sospensione.status_code == 409

    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/termina")
    ).status_code == 204
    pubblicata = await client_pubblico.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    assert pubblicata.status_code == 200


@pytest.mark.anyio
async def test_punteggi_problemi_restituisce_i_contatori_aggregati(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """I punteggi dei problemi sono distinti dallo stato squadra-problema."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Punteggi problemi"}
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()

    risposta = await client_amministratore.get(
        f"/api/gare/{gara['id']}/punteggi-problemi"
    )

    assert risposta.status_code == 200
    assert risposta.json()["dati"][0]["problema_id"] == problema["id"]
    assert risposta.json()["dati"][0] == {
        "problema_id": problema["id"],
        "num": 1,
        "nome": "Problema",
        "valore_problema": 20,
        "bonus_punti_per_ordine_risposte_corrette": 0,
        "bloccato": False,
    }


@pytest.mark.anyio
async def test_punteggi_problemi_rifiuta_gara_inesistente(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """I punteggi dei problemi segnalano una gara inesistente."""
    risposta = await client_amministratore.get(
        "/api/gare/999999/punteggi-problemi"
    )

    assert risposta.status_code == 404


@pytest.mark.anyio
async def test_classifica_unica_restituisce_tutte_le_viste(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La classifica unica restituisce un payload composto coerente."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Classifica unica"}
        )
    ).json()
    problema = await client_amministratore.post(
        f"/api/gare/{gara['id']}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    squadra = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre", json={"num": 1, "nome": "Squadra"}
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra.json()['id']}/consegne",
            json={
                "problema_id": problema.json()["id"],
                "risposta_consegnata": 42,
            },
        )
    ).status_code == 201

    chiamate = 0
    # alias-riferimento-qualificato-consentito
    funzione_originale = (
        mersenne_backend.persistenza.punteggio.proietta_dati_contributi
    )

    async def conta_chiamate(
        gara_id: int,
        problemi: list[mersenne_backend.dominio.problema.Problema],
        punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
        *,
        includi_jolly_registrati: bool = True,
        includi_chiavi_sorteggio_squadre: bool = True,
    ) -> mersenne_backend.persistenza.punteggio.DatiContributiProiettati:
        nonlocal chiamate
        chiamate += 1
        return await funzione_originale(
            gara_id,
            problemi,
            punto_proiezione,
            includi_jolly_registrati=includi_jolly_registrati,
            includi_chiavi_sorteggio_squadre=includi_chiavi_sorteggio_squadre,
        )

    monkeypatch.setattr(
        mersenne_backend.persistenza.punteggio,
        "proietta_dati_contributi",
        conta_chiamate,
    )
    assert (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/stato-problemi"
        )
    ).status_code == 200
    assert (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/contatori-problemi"
        )
    ).status_code == 200
    assert (
        await client_amministratore.get(
            f"/api/gare/{gara['id']}/punteggi-problemi"
        )
    ).status_code == 200
    assert chiamate == 3
    chiamate = 0
    calcoli = 0
    # alias-riferimento-qualificato-consentito
    calcolo_originale = (
        mersenne_backend.dominio.punteggio.calcola_contributi_squadre
    )

    def conta_calcoli(
        configurazione: mersenne_backend.dominio.gara.Gara,
        consegne: typing.Iterable[mersenne_backend.dominio.consegna.Consegna],
        squadre: typing.Sequence[mersenne_backend.dominio.squadra.Squadra],
        valore_problema: int,
        jolly_per_squadra: (
            dict[int, mersenne_backend.dominio.jolly.Jolly] | None
        ) = None,
        *,
        jolly_selezionati_per_squadra: (
            dict[int, mersenne_backend.dominio.jolly.Jolly] | None
        ) = None,
    ) -> dict[
        int, mersenne_backend.dominio.punteggio.ContributiSquadraProblema
    ]:
        nonlocal calcoli
        calcoli += 1
        return calcolo_originale(
            configurazione,
            consegne,
            squadre,
            valore_problema,
            jolly_per_squadra,
            jolly_selezionati_per_squadra=jolly_selezionati_per_squadra,
        )

    monkeypatch.setattr(
        mersenne_backend.dominio.punteggio,
        "calcola_contributi_squadre",
        conta_calcoli,
    )

    risposta = await client_amministratore.get(
        f"/api/gare/{gara['id']}/classifica-unica"
    )
    assert chiamate == 1
    assert calcoli == 1
    risposta_proiezione = await client_amministratore.post(
        f"/api/gare/{gara['id']}/classifica-unica/incrementale",
        json={"punto_finale": {"sequenza": 2}},
    )
    assert chiamate == 2
    risposta_con_punto_iniziale = await client_amministratore.post(
        f"/api/gare/{gara['id']}/classifica-unica/incrementale",
        json={
            "punto_iniziale": {"sequenza": 0},
            "punto_finale": {"sequenza": 2},
        },
    )

    assert risposta.status_code == 200
    assert risposta_proiezione.status_code == 200
    assert risposta_con_punto_iniziale.status_code == 200
    assert chiamate == 4
    assert set(risposta.json()) | {"elementi_modificati"} == set(
        risposta_proiezione.json()
    )
    assert {
        chiave: valore
        for chiave, valore in risposta_con_punto_iniziale.json().items()
        if chiave != "elementi_modificati"
    } == {
        chiave: valore
        for chiave, valore in risposta_proiezione.json().items()
        if chiave != "elementi_modificati"
    }
    assert "punto_corrente" in risposta.json()
    assert "punto_corrente" in risposta_proiezione.json()
    modifiche = risposta_con_punto_iniziale.json()["elementi_modificati"]
    for nome_sezione in (
        "classifica_squadre",
        "stato_problemi",
        "contatori_problemi",
        "punteggi_problemi",
    ):
        assert len(modifiche[nome_sezione]) >= 1
        assert "identificatore" in modifiche[nome_sezione][0]
        assert "valori_precedenti" in modifiche[nome_sezione][0]
    assert len(risposta.json()["classifica_squadre"]) == 1
    assert len(risposta.json()["stato_problemi"]) == 1
    assert len(risposta.json()["contatori_problemi"]) == 1
    assert len(risposta.json()["punteggi_problemi"]) == 1

    risposta_senza_modifiche = await client_amministratore.post(
        f"/api/gare/{gara['id']}/classifica-unica/incrementale",
        json={
            "punto_iniziale": {"sequenza": 2},
            "punto_finale": {"sequenza": 2},
        },
    )
    assert risposta_senza_modifiche.json()["elementi_modificati"] == {
        "classifica_squadre": [],
        "stato_problemi": [],
        "contatori_problemi": [],
        "punteggi_problemi": [],
    }


@pytest.mark.anyio
async def test_classifica_unica_conserva_il_punto_risolto_durante_una_scrittura(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un evento fra le sezioni non cambia il punto della risposta."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Punto coerente"}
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
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201
    # alias-riferimento-qualificato-consentito
    proietta_originale = (
        mersenne_backend.persistenza.punteggio.proietta_dati_punteggio
    )
    inserita = False

    async def inserisci_consegna_dopo_la_proiezione(
        gara_id: int,
        punto_proiezione: mersenne_backend.persistenza.punto_gara.PuntoGara,
        *,
        includi_jolly_registrati: bool = True,
        includi_chiavi_sorteggio_squadre: bool = True,
    ) -> mersenne_backend.persistenza.punteggio.DatiPunteggioProiettati:
        nonlocal inserita
        risultato = await proietta_originale(
            gara_id,
            punto_proiezione,
            includi_jolly_registrati=includi_jolly_registrati,
            includi_chiavi_sorteggio_squadre=includi_chiavi_sorteggio_squadre,
        )
        if not inserita:
            inserita = True
            amministratore = (
                await mersenne_backend.persistenza.utente.Utente.get(
                    nome_utente="admin"
                )
            )
            istante = int(dt.datetime.now(dt.UTC).timestamp())
            sessione = (
                await mersenne_backend.persistenza.utente.SessioneUtente.create(
                    utente=amministratore,
                    creata_il=istante,
                    scade_il=istante + 3600,
                )
            )
            await mersenne_backend.api.consegna.crea_consegna(
                gara["id"],
                squadra["id"],
                mersenne_backend.api.consegna.ConsegnaCreazione(
                    problema_id=problema["id"], risposta_consegnata=0
                ),
                sessione,
            )
        return risultato

    monkeypatch.setattr(
        mersenne_backend.persistenza.punteggio,
        "proietta_dati_punteggio",
        inserisci_consegna_dopo_la_proiezione,
    )

    risposta = await client_amministratore.get(
        f"/api/gare/{gara['id']}/classifica-unica"
    )

    assert risposta.status_code == 200
    corpo = risposta.json()
    assert corpo["punto_corrente"]["sequenza"] == 2
    assert corpo["contatori_problemi"][0]["risposte_errate"] == 0
    assert corpo["stato_problemi"][0]["risposte_errate"] == 0
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima == 3
    lettura_successiva = await client_amministratore.get(
        f"/api/gare/{gara['id']}/classifica-unica"
    )
    assert (
        lettura_successiva.json()["contatori_problemi"][0]["risposte_errate"]
        == 1
    )


@pytest.mark.anyio
async def test_classifica_squadre_accetta_una_proiezione_a_sequenza(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La classifica delle squadre può essere letta a una sequenza storica."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Proiezione classifica"}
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
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201

    classifica_storica = await client_amministratore.post(
        f"/api/gare/{gara['id']}/classifica-squadre/incrementale",
        json={
            "punto_iniziale": {"sequenza": 0},
            "punto_finale": {"sequenza": 2},
        },
    )
    classifica_corrente = await client_amministratore.get(
        f"/api/gare/{gara['id']}/classifica-squadre"
    )
    tempo_dopo_consegna = classifica_corrente.json()["punto_corrente"]["tempo"]
    classifica_a_istante = await client_amministratore.post(
        f"/api/gare/{gara['id']}/classifica-squadre/incrementale",
        json={"punto_finale": {"tempo": tempo_dopo_consegna}},
    )

    assert classifica_storica.status_code == 200
    assert classifica_corrente.status_code == 200
    assert classifica_a_istante.status_code == 200
    assert classifica_storica.json()["punto_corrente"]["sequenza"] == 2
    assert classifica_storica.json()["punto_corrente"]["tempo"].startswith(
        "00:00:00."
    )
    assert classifica_storica.json()["elementi_modificati"] == {
        "dati": [
            {
                "identificatore": {"squadra_id": squadra["id"]},
                "valori_precedenti": {
                    "bonus_punti_per_ordine_risposte_corrette": 0,
                    "bonus_punti_per_soluzione_completa": 0,
                    "punteggio_totale": 10,
                    "punti_problemi": 0,
                },
            }
        ]
    }
    assert "tempo" in classifica_corrente.json()["punto_corrente"]
    assert classifica_storica.json()["dati"][0]["punti_problemi"] == 20
    assert classifica_corrente.json()["dati"][0]["punti_problemi"] == 20
    assert classifica_a_istante.json()["dati"][0]["punti_problemi"] == 20


@pytest.mark.anyio
async def test_differenziale_classifica_unica_separa_le_sezioni(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il differenziale della classifica unica separa le viste cambiate."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Differenziale unica"}
        )
    ).json()
    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    squadra_uno = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 1, "nome": "Squadra uno"},
        )
    ).json()
    squadra_due = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre",
            json={"num": 2, "nome": "Squadra due"},
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra_uno['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 41},
        )
    ).status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra_due['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
    ).status_code == 201

    risposta = await client_amministratore.post(
        f"/api/gare/{gara['id']}/classifica-unica/incrementale",
        json={
            "punto_iniziale": {"sequenza": 2},
            "punto_finale": {"sequenza": 3},
        },
    )

    assert risposta.status_code == 200
    modifiche = risposta.json()["elementi_modificati"]
    assert modifiche["classifica_squadre"][0]["identificatore"] == {
        "squadra_id": squadra_due["id"]
    }
    assert modifiche["stato_problemi"][0]["identificatore"] == {
        "squadra_id": squadra_due["id"],
        "problema_id": problema["id"],
    }
    assert modifiche["contatori_problemi"][0]["identificatore"] == {
        "problema_id": problema["id"]
    }
    assert modifiche["punteggi_problemi"][0]["identificatore"] == {
        "problema_id": problema["id"]
    }


@pytest.mark.anyio
async def test_classifica_vuota_non_assegna_premi(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una gara senza squadre espone una classifica vuota senza premi."""
    gara = await client_amministratore.post(
        "/api/gare",
        json={
            "nome": "Gara senza squadre",
            "criterio_assegnazione_premi": (
                "migliore_risposta_esclusa_prima_classificata"
            ),
        },
    )
    assert gara.status_code == 201

    classifica = await client_amministratore.get(
        f"/api/gare/{gara.json()['id']}/classifica-squadre"
    )

    assert classifica.status_code == 200
    assert classifica.json()["dati"] == []


@pytest.mark.anyio
async def test_classifica_gara_leggibile_dall_api(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Espone la classifica calcolata dalla proiezione persistita."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara classifica"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    squadra_id = squadra.json()["id"]
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 42},
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    jolly = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/jolly",
        json={"problema_id": problema.json()["id"]},
    )
    assert jolly.status_code == 201
    assert (
        await client_amministratore.post(
            f"/api/gare/{gara_id}/fine-inserimenti-jolly"
        )
    ).status_code == 204
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201
    bonus = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra_id}/bonus-manuali",
        json={"punti": -7},
    )
    assert bonus.status_code == 201

    classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )

    assert classifica.status_code == 200
    assert classifica.json()["dati"] == [
        {
            "posizione": 1,
            "squadra_id": squadra_id,
            "punti_iniziali": 10,
            "punti_problemi": 40,
            "penalita_punti_per_risposte_errate": 0,
            "bonus_punti_per_ordine_risposte_corrette": 40,
            "bonus_punti_per_soluzione_completa": 50,
            "bonus_manuali": -7,
            "punteggio_totale": 133,
            "premio_assegnato": False,
            "premio_problema_id": None,
            "punteggio_premio": None,
        }
    ]


@pytest.mark.anyio
async def test_classifica_visualizza_zero_ma_ordina_i_punteggi_algebrici(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'API tronca a zero senza perdere l'ordine algebrico."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara punteggi negativi"}
    )
    gara_id = gara.json()["id"]
    squadre = []
    for numero in (1, 2, 3):
        risposta = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": numero, "nome": f"Squadra {numero}"},
        )
        squadre.append(risposta.json()["id"])
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    for squadra_id, punti in zip(squadre, (-10, -5, 0), strict=True):
        risposta = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/bonus-manuali",
            json={"punti": punti},
        )
        assert risposta.status_code == 201

    classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )

    assert classifica.status_code == 200
    assert [
        riga["squadra_id"] for riga in classifica.json()["dati"]
    ] == squadre[::-1]
    assert [riga["punteggio_totale"] for riga in classifica.json()["dati"]] == [
        0,
        0,
        0,
    ]

    classifica_incrementale = await client_amministratore.post(
        f"/api/gare/{gara_id}/classifica-squadre/incrementale",
        json={"punto_finale": {}},
    )

    assert classifica_incrementale.status_code == 200
    assert [
        riga["squadra_id"] for riga in classifica_incrementale.json()["dati"]
    ] == squadre[::-1]
    assert [
        riga["punteggio_totale"]
        for riga in classifica_incrementale.json()["dati"]
    ] == [0, 0, 0]


@pytest.mark.anyio
async def test_default_criteri_spareggio_api_e_orm_coincidono(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """API e modello persistente usano gli stessi criteri predefiniti."""
    risposta = await client_amministratore.post(
        "/api/gare", json={"nome": "Default sorteggio"}
    )
    assert risposta.status_code == 201
    gara = await mersenne_backend.persistenza.gara.Gara.get(
        id=risposta.json()["id"]
    )
    assert risposta.json()["criteri_spareggio"] == [
        "punteggio_jolly",
        "punteggi_problemi",
    ]
    configurazione = await mersenne_backend.persistenza.gara.proietta_gara(
        gara, mersenne_backend.persistenza.punto_gara.PuntoGara(None, None)
    )
    assert configurazione.criteri_spareggio == (
        "punteggio_jolly",
        "punteggi_problemi",
    )
    gara_orm = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Default sorteggio ORM"
    )
    configurazione_orm = await mersenne_backend.persistenza.gara.proietta_gara(
        gara_orm, mersenne_backend.persistenza.punto_gara.PuntoGara(None, None)
    )
    assert configurazione_orm.criteri_spareggio == (
        "punteggio_jolly",
        "punteggi_problemi",
    )


def _ordine_sorteggio_atteso(
    chiave_gara: int, chiavi_squadre: list[int]
) -> list[int]:
    """Calcola indipendentemente l'ordine del sorteggio per un gruppo."""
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


@pytest.mark.anyio
async def test_scenario_integrato_sorteggio_con_gruppi_variabili(
    client_amministratore: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Il sorteggio reale usa le chiavi e segue i gruppi di parità."""
    monkeypatch.setattr(
        mersenne_backend.persistenza.gara.secrets,
        "randbelow",
        lambda _limite: 100,
    )
    gara = (
        await client_amministratore.post(
            "/api/gare",
            json={
                "nome": "Sorteggio integrato",
                "bonus_punti_per_ordine_risposte_corrette": [0, 0, 0, 0],
                "bonus_punti_per_soluzione_completa": [0, 0, 0, 0],
            },
        )
    ).json()
    gara_persistita = await mersenne_backend.persistenza.gara.Gara.get(
        id=gara["id"]
    )
    squadre = [
        (
            await client_amministratore.post(
                f"/api/gare/{gara['id']}/squadre",
                json={"num": numero, "nome": f"S{numero}"},
            )
        ).json()
        for numero in (1, 2, 3, 4)
    ]
    # La creazione API impone numeri consecutivi; qui lasciamo libero il 5
    # per esercitare una revisione unaria reale della quinta squadra.
    squadra_con_numero_libero = await (
        mersenne_backend.persistenza.squadra.Squadra.create(
            gara_id=gara["id"],
            chiave_sorteggio=5,
            num=6,
            nome="S6",
            ospite=False,
        )
    )
    squadre.append(
        {
            "id": squadra_con_numero_libero.id,
            "num": squadra_con_numero_libero.num,
            "nome": squadra_con_numero_libero.nome,
            "ospite": squadra_con_numero_libero.ospite,
        }
    )
    squadre_persistite = await (
        mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=gara["id"]
        ).order_by("id")
    )
    chiavi = {
        squadra.id: squadra.chiave_sorteggio for squadra in squadre_persistite
    }
    classifica_iniziale = await client_amministratore.get(
        f"/api/gare/{gara['id']}/classifica-squadre"
    )
    assert classifica_iniziale.status_code == 200
    ordine_iniziale = [
        riga["squadra_id"] for riga in classifica_iniziale.json()["dati"]
    ]
    assert [chiavi[squadra_id] for squadra_id in ordine_iniziale] == (
        _ordine_sorteggio_atteso(
            gara_persistita.chiave_sorteggio, list(chiavi.values())
        )
    )

    revisione_multiaria = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[0]['id']}/revisioni-parametri",
        json={"num": 2},
    )
    assert revisione_multiaria.status_code == 201
    chiavi_dopo_revisione = await (
        mersenne_backend.persistenza.squadra.Squadra.filter(gara_id=gara["id"])
    )
    assert {
        squadra.id: squadra.chiave_sorteggio
        for squadra in chiavi_dopo_revisione
    } == chiavi

    revisione_unaria = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[4]['id']}/revisioni-parametri",
        json={"num": 5},
    )
    assert revisione_unaria.status_code == 201, revisione_unaria.text

    problema = (
        await client_amministratore.post(
            f"/api/gare/{gara['id']}/problemi",
            json={"nome": "Problema", "risposta_corretta": 42},
        )
    ).json()
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/inizia")
    ).status_code == 204
    for squadra in squadre[:2]:
        consegna = await client_amministratore.post(
            f"/api/gare/{gara['id']}/squadre/{squadra['id']}/consegne",
            json={"problema_id": problema["id"], "risposta_consegnata": 42},
        )
        assert consegna.status_code == 201
    classifica_variata = await client_amministratore.get(
        f"/api/gare/{gara['id']}/classifica-squadre"
    )
    assert classifica_variata.status_code == 200
    ordine_variato = [
        riga["squadra_id"] for riga in classifica_variata.json()["dati"]
    ]
    dati_variati = classifica_variata.json()["dati"]
    assert (
        dati_variati[0]["punteggio_totale"]
        == dati_variati[1]["punteggio_totale"]
    )
    assert (
        dati_variati[2]["punteggio_totale"]
        == dati_variati[3]["punteggio_totale"]
    )
    assert (
        dati_variati[0]["punteggio_totale"]
        > dati_variati[2]["punteggio_totale"]
    )
    assert [chiavi[squadra_id] for squadra_id in ordine_variato[:2]] == (
        _ordine_sorteggio_atteso(
            gara_persistita.chiave_sorteggio,
            [chiavi[squadre[0]["id"]], chiavi[squadre[1]["id"]]],
        )
    )
    assert [chiavi[squadra_id] for squadra_id in ordine_variato[2:]] == (
        _ordine_sorteggio_atteso(
            gara_persistita.chiave_sorteggio,
            [
                chiavi[squadre[2]["id"]],
                chiavi[squadre[3]["id"]],
                chiavi[squadre[4]["id"]],
            ],
        )
    )

    consegna_terza = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadre[2]['id']}/consegne",
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna_terza.status_code == 201
    classifica_storica = await client_amministratore.post(
        f"/api/gare/{gara['id']}/classifica-squadre/incrementale",
        json={
            "punto_finale": {"sequenza": consegna_terza.json()["sequenza"] - 1}
        },
    )
    assert classifica_storica.status_code == 200
    ordine_storico = [
        riga["squadra_id"] for riga in classifica_storica.json()["dati"]
    ]
    assert ordine_storico == ordine_variato

    eliminazione_pre_reset = await client_amministratore.delete(
        f"/api/gare/{gara['id']}/squadre/{squadre[3]['id']}"
    )
    assert eliminazione_pre_reset.status_code == 201

    eliminazione_seconda = await client_amministratore.delete(
        f"/api/gare/{gara['id']}/squadre/{squadre[1]['id']}"
    )
    assert eliminazione_seconda.status_code == 201
    squadre_dopo_unaria = await (
        mersenne_backend.persistenza.squadra.Squadra.filter(gara_id=gara["id"])
    )
    chiavi_dopo_unaria = {
        squadra.id: squadra.chiave_sorteggio for squadra in squadre_dopo_unaria
    }
    assert chiavi_dopo_unaria == chiavi

    sequenza_prima_reset = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima
    documento_prima_reset = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara["id"],
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=sequenza_prima_reset, tempo=None
            ),
        )
    )
    documento_prima_reset_validato = (
        mersenne_backend.io.json.valida_documento_json(
            documento_prima_reset.model_dump_json()
        )
    )
    amministratore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    gara_importata = await (
        mersenne_backend.io.importazione_json.importa_json_completo(
            documento_prima_reset_validato.model_dump_json(),
            amministratore.id,
            verifica_viste=True,
        )
    )
    documento_riesportato = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara_importata.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=sequenza_prima_reset, tempo=None
            ),
        )
    )
    atteso_prima_reset = documento_prima_reset.model_dump(mode="json")
    ottenuto_prima_reset = documento_riesportato.model_dump(mode="json")
    atteso_prima_reset.pop("esportato_il", None)
    ottenuto_prima_reset.pop("esportato_il", None)
    for documento in (atteso_prima_reset, ottenuto_prima_reset):
        documento["gara"].pop("identita", None)
        documento["gara"].pop("esecuzione_id", None)
        documento["gara"].pop("linea_autorita_id", None)
        for elemento in documento["cronologia"]:
            evento = elemento["evento"]
            evento.pop("esecuzione_id", None)
            evento.pop("linea_autorita_id", None)
    assert ottenuto_prima_reset == atteso_prima_reset
    assert gara_importata.id != gara["id"]
    squadre_importate = await (
        mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=gara_importata.id
        )
    )
    assert {squadra.id for squadra in squadre_importate}.isdisjoint(
        {squadra["id"] for squadra in squadre}
    )
    gara_importata_persistita = await (
        mersenne_backend.persistenza.gara.Gara.get(id=gara_importata.id)
    )
    assert gara_importata_persistita.chiave_sorteggio == (
        gara_persistita.chiave_sorteggio
    )
    viste_prima_reset = {
        elemento.evento.sequenza: viste
        for elemento, viste in zip(
            documento_prima_reset.cronologia,
            mersenne_backend.io.json.ricostruisci_viste(
                documento_prima_reset.cronologia
            ),
            strict=True,
        )
    }
    viste_riesportate = {
        elemento.evento.sequenza: viste
        for elemento, viste in zip(
            documento_riesportato.cronologia,
            mersenne_backend.io.json.ricostruisci_viste(
                documento_riesportato.cronologia
            ),
            strict=True,
        )
    }
    assert (
        viste_riesportate[5].classifica_squadre
        == viste_prima_reset[5].classifica_squadre
    )

    reset = await client_amministratore.post(f"/api/gare/{gara['id']}/reset")
    assert reset.status_code == 204
    squadre_dopo_reset = await (
        mersenne_backend.persistenza.squadra.Squadra.filter(gara_id=gara["id"])
    )
    chiavi_dopo_reset = {
        squadra.id: squadra.chiave_sorteggio for squadra in squadre_dopo_reset
    }
    assert chiavi_dopo_reset == chiavi


@pytest.mark.anyio
async def test_creazione_squadra_dopo_reset_non_riutilizza_chiave(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una squadra nuova dopo reset non riusa chiavi appartenute ad altre."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Chiavi dopo reset"}
        )
    ).json()
    squadre = []
    for numero in (1, 2):
        squadre.append(
            (
                await client_amministratore.post(
                    f"/api/gare/{gara['id']}/squadre",
                    json={"num": numero, "nome": f"S{numero}"},
                )
            ).json()
        )
    chiave_eliminata = (
        await mersenne_backend.persistenza.squadra.Squadra.get(
            id=squadre[1]["id"]
        )
    ).chiave_sorteggio
    eliminata = await client_amministratore.delete(
        f"/api/gare/{gara['id']}/squadre/{squadre[1]['id']}"
    )
    assert eliminata.status_code == 201
    assert (
        await client_amministratore.post(f"/api/gare/{gara['id']}/reset")
    ).status_code == 204
    nuova = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre", json={"num": 3, "nome": "S3"}
    )
    assert nuova.status_code == 201
    nuova_persistita = await mersenne_backend.persistenza.squadra.Squadra.get(
        id=nuova.json()["id"]
    )
    assert nuova_persistita.chiave_sorteggio != chiave_eliminata


@pytest.mark.anyio
async def test_gara_persiste_e_revisiona_i_criteri_spareggio(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """I criteri di spareggio sono configurabili e storicizzati."""
    gara = await client_amministratore.post(
        "/api/gare",
        json={
            "nome": "Gara spareggi",
            "criteri_spareggio": [
                "punteggi_problemi",
                "punteggio_jolly",
                "numero_squadra",
            ],
        },
    )
    gara_id = gara.json()["id"]

    assert gara.status_code == 201
    assert gara.json()["criteri_spareggio"] == [
        "punteggi_problemi",
        "punteggio_jolly",
        "numero_squadra",
    ]

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"criteri_spareggio": ["numero_squadra"]},
    )

    assert revisione.status_code == 201
    gare = await client_amministratore.get("/api/gare")
    assert gare.json()[0]["criteri_spareggio"] == ["numero_squadra"]


@pytest.mark.anyio
async def test_classifica_assegna_il_premio_esclusa_la_prima(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il premio identifica squadra, problema e punteggio della risposta."""
    gara = await client_amministratore.post(
        "/api/gare",
        json={
            "nome": "Gara premio",
            "criterio_assegnazione_premi": (
                "migliore_risposta_esclusa_prima_classificata"
            ),
        },
    )
    gara_id = gara.json()["id"]
    squadre = []
    for numero in (1, 2):
        squadra = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": numero, "nome": f"Squadra {numero}"},
        )
        squadre.append(squadra.json()["id"])
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={
            "nome": "Problema premio",
            "risposta_corretta": 42,
            "valore_iniziale": 10,
        },
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    for squadra_id in (squadre[0],):
        consegna = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre/{squadra_id}/consegne",
            json={
                "problema_id": problema.json()["id"],
                "risposta_consegnata": 42,
            },
        )
        assert consegna.status_code == 201
    risposta_errata = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadre[1]}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 41},
    )
    assert risposta_errata.status_code == 201
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadre[1]}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201

    classifica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    righe = {riga["squadra_id"]: riga for riga in classifica.json()["dati"]}

    assert righe[squadre[0]]["premio_assegnato"] is False
    assert righe[squadre[1]]["premio_assegnato"] is True
    assert righe[squadre[1]]["premio_problema_id"] == problema.json()["id"]
    assert righe[squadre[1]]["punteggio_premio"] == 25
    assert righe[squadre[1]]["penalita_punti_per_risposte_errate"] == -10


@pytest.mark.anyio
async def test_classifica_ordina_i_problemi_con_i_numeri_revisionati(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """La classifica ordina i punteggi con i numeri effettivi dei problemi."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara numeri problemi"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    problemi = []
    for numero, risposta, valore in ((1, 41, 10), (2, 42, 20)):
        problema = await client_amministratore.post(
            f"/api/gare/{gara_id}/problemi",
            json={
                "nome": f"Problema {numero}",
                "risposta_corretta": risposta,
                "valore_iniziale": valore,
            },
        )
        problemi.append((problema.json(), risposta))
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    for problema, risposta in problemi:
        consegna = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
            json={
                "problema_id": problema["id"],
                "risposta_consegnata": risposta,
            },
        )
        assert consegna.status_code == 201
    for (problema, _), numero in zip(problemi, (2, 1), strict=True):
        revisione = await client_amministratore.post(
            f"/api/gare/{gara_id}/problemi/{problema['id']}/revisioni-parametri",
            json={"num": numero},
        )
        assert revisione.status_code == 201

    punto_proiezione = (
        await mersenne_backend.persistenza.tempo.risolvi_punto_gara(
            gara_id, mersenne_backend.dominio.punto_gara.PuntoGara()
        )
    )
    classifica = (
        await mersenne_backend.persistenza.punteggio.classifica_squadre_gara(
            gara_id, punto_proiezione=punto_proiezione
        )
    )

    assert classifica[0][1].punti_problemi == 30


@pytest.mark.anyio
async def test_classifica_rifiuta_gara_inesistente(
    client_amministratore: httpx.AsyncClient, client_pubblico: httpx.AsyncClient
) -> None:
    """Le letture ordinarie e incrementali rifiutano gare inesistenti."""
    risposta = await client_amministratore.get(
        "/api/gare/999999/classifica-squadre"
    )

    assert risposta.status_code == 404
    assert risposta.json()["detail"] == "Gara non trovata"

    incrementale_pubblica = await client_pubblico.post(
        "/api/gare/999999/classifica-squadre/incrementale",
        json={"punto_finale": {}},
    )

    assert incrementale_pubblica.status_code == 404
    assert incrementale_pubblica.json()["detail"] == "Gara non trovata"

    incrementale_amministrativa = await client_amministratore.post(
        "/api/gare/999999/classifica-squadre/incrementale",
        json={"punto_finale": {}},
    )

    assert incrementale_amministrativa.status_code == 404
    assert incrementale_amministrativa.json()["detail"] == "Gara non trovata"


@pytest.mark.anyio
async def test_classifica_leggibile_senza_autenticazione(
    client_amministratore: httpx.AsyncClient, client_pubblico: httpx.AsyncClient
) -> None:
    """La classifica è disponibile in sola lettura senza token."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara pubblica"}
    )
    gara_id = gara.json()["id"]
    risposta = await client_pubblico.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )

    assert risposta.status_code == 200
    assert risposta.json()["dati"] == []


@pytest.mark.anyio
async def test_revisione_parametro_aggiorna_i_contatori(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una risposta corretta modificata ricalcola i contatori storici."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara ricalcolo"}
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
    problema_id = problema.json()["id"]
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema_id, "risposta_consegnata": 42},
    )
    assert consegna.json()["corretta"] is False

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi/{problema_id}/revisioni-parametri",
        json={"risposta_corretta": 42, "valore_iniziale": 30},
    )
    assert revisione.status_code == 201
    contatori = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )

    assert contatori.json()["dati"][0]["risposte_corrette"] == 1
    assert contatori.json()["dati"][0]["risposte_errate"] == 0
    assert contatori.json()["dati"][0]["valore_iniziale"] == 30
    assert (
        contatori.json()["dati"][0]["incremento_punti_per_risposte_errate"] == 0
    )
    assert contatori.json()["dati"][0]["per_squadra"][
        str(squadra.json()["id"])
    ] == {
        "risposte_corrette": 1,
        "risposte_errate": 0,
        "punti_problema": 30,
        "penalita_punti_per_risposte_errate": 0,
        "bonus_punti_per_ordine_risposte_corrette": 20,
        "sequenza_prima_risposta_corretta": 2,
        "ha_jolly": False,
        "jolly_utilizzato": False,
        "punteggio_per_premio": None,
    }


@pytest.mark.anyio
async def test_contatori_contano_le_risposte_errate_successive(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Le risposte errate successive alla prima corretta sono conteggiate."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara successive"}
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
    url = f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne"
    for risposta in (41, 42, 41, 42):
        consegna = await client_amministratore.post(
            url,
            json={
                "problema_id": problema.json()["id"],
                "risposta_consegnata": risposta,
            },
        )
        assert consegna.status_code == 201

    contatori = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )

    assert contatori.json()["dati"][0]["risposte_corrette"] == 1
    assert contatori.json()["dati"][0]["risposte_errate"] == 2
    assert (
        contatori.json()["dati"][0]["per_squadra"][str(squadra.json()["id"])][
            "penalita_punti_per_risposte_errate"
        ]
        == -20
    )


@pytest.mark.anyio
async def test_contatori_restituiscono_lista_vuota_se_la_gara_non_ha_problemi(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una gara senza problemi restituisce una lista vuota."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara senza problemi"}
    )
    gara_id = gara.json()["id"]

    contatori = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )

    assert contatori.status_code == 200
    assert contatori.json()["dati"] == []


@pytest.mark.anyio
async def test_contatori_rifiutano_una_gara_inesistente(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una gara inesistente produce una risposta 404."""
    contatori = await client_amministratore.get(
        "/api/gare/999999/contatori-problemi"
    )

    assert contatori.status_code == 404


@pytest.mark.anyio
async def test_contatori_nascondono_jolly_senza_assegnazione_alla_gara(
    client_amministratore: httpx.AsyncClient,
    crea_inseritore: typing.Callable[..., typing.Awaitable[object]],
    crea_client_inseritore: typing.Callable[
        ..., typing.Awaitable[httpx.AsyncClient]
    ],
) -> None:
    """La lettura dei punteggi non rivela jolly senza assegnazione alla gara."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Jolly senza assegnazione gara"}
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
    assert jolly.status_code == 201

    inseritore = await crea_inseritore("inseritore-jolly-senza-gara")
    client_inseritore = await crea_client_inseritore(inseritore)
    contatori = await client_inseritore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )

    assert contatori.status_code == 200
    assert contatori.json()["dati"][0]["per_squadra"] == {}


@pytest.mark.anyio
async def test_contatori_usano_incremento_persistito_della_gara(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il valore statico usa l'incremento memorizzato nella gara."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara incremento"}
    )
    gara_id = gara.json()["id"]
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={
            (
                "blocco_incremento_punti_problema_"
                "per_risposta_errata_dopo_soluzioni_corrette"
            ): 1,
            "incremento_punti_problema_per_risposta_errata": 5,
        },
    )
    assert revisione.status_code == 201
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={
            "nome": "Problema 1",
            "risposta_corretta": 42,
            "valore_iniziale": 30,
        },
    )
    await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 41},
    )

    contatori = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )

    assert (
        contatori.json()["dati"][0]["incremento_punti_per_risposte_errate"] == 5
    )


@pytest.mark.anyio
async def test_contatori_calcolano_la_crescita_temporale(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Il valore temporale cresce con i minuti effettivi di gara."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara temporale"}
    )
    gara_id = gara.json()["id"]
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC) - dt.timedelta(minutes=2),
        sequenza=1,
    )
    await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema temporale", "risposta_corretta": 42},
    )

    contatori = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )

    assert (
        contatori.json()["dati"][0]["incremento_punti_per_risposte_errate"] == 0
    )
    assert contatori.json()["dati"][0]["crescita_punti_per_tempo"] == 2
    assert contatori.json()["punto_corrente"]["sequenza"] == 1
    assert contatori.json()["punto_corrente"]["tempo"] != "00:00:00"


@pytest.mark.anyio
async def test_viste_correnti_calcolano_la_crescita_a_sequenza_invariata(
    client_amministratore: httpx.AsyncClient,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
) -> None:
    """La crescita temporale non richiede un nuovo evento nella cronologia."""
    gara = await client_amministratore.post(
        "/api/gare",
        json={
            "nome": "Crescita senza eventi",
            "intervallo_incremento_punti_problema_secondi": 10,
            "incremento_punti_problema_per_intervallo": 2,
        },
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema", "risposta_corretta": 42},
    )
    inizio = dt.datetime.now(dt.UTC) - dt.timedelta(seconds=30)
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
        sequenza=1,
    )
    await crea_evento_sintetico(
        mersenne_backend.persistenza.consegna.Consegna,
        gara_id=gara_id,
        squadra_id=squadra.json()["id"],
        problema_id=problema.json()["id"],
        inseritore_id=(
            await mersenne_backend.persistenza.utente.Utente.get(
                nome_utente="admin"
            )
        ).id,
        risposta_consegnata=42,
        avvenuto_il=inizio,
        tempo_gara_millisecondi=0,
    )

    punteggi = await client_amministratore.get(
        f"/api/gare/{gara_id}/punteggi-problemi"
    )
    classifica_unica = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-unica"
    )

    assert punteggi.status_code == 200
    assert classifica_unica.status_code == 200
    assert punteggi.json()["punto_corrente"]["sequenza"] == 2
    assert classifica_unica.json()["punto_corrente"]["sequenza"] == 2
    assert punteggi.json()["dati"][0]["valore_problema"] == 26
    assert (
        classifica_unica.json()["punteggi_problemi"][0]["valore_problema"] == 26
    )
    assert (
        classifica_unica.json()["classifica_squadre"][0]["punti_problemi"] == 26
    )


@pytest.mark.anyio
async def test_contatori_bloccano_la_crescita_al_limite_configurato(
    client_amministratore: httpx.AsyncClient,
    crea_evento_sintetico: typing.Callable[..., typing.Awaitable[object]],
) -> None:
    """La crescita si ferma alla soluzione della squadra soglia."""
    gara = await client_amministratore.post(
        "/api/gare",
        json={
            "nome": (
                "Gara blocco_incremento_punti_problema_dopo_soluzioni_corrette"
            )
        },
    )
    gara_id = gara.json()["id"]
    inizio = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=10)
    await crea_evento_sintetico(
        mersenne_backend.persistenza.tempo.StatoGara,
        gara_id=gara_id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=inizio,
    )
    squadre = []
    for numero in (1, 2):
        squadra = await client_amministratore.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": numero, "nome": f"Squadra {numero}"},
        )
        squadre.append(squadra.json()["id"])
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={
            "nome": (
                "Problema blocco_incremento_punti_problema_"
                "dopo_soluzioni_corrette"
            ),
            "risposta_corretta": 42,
        },
    )
    inseritore = await mersenne_backend.persistenza.utente.Utente.get(
        nome_utente="admin"
    )
    for squadra_id, minuto in zip(squadre, (3, 5), strict=True):
        await crea_evento_sintetico(
            mersenne_backend.persistenza.consegna.Consegna,
            gara_id=gara_id,
            squadra_id=squadra_id,
            problema_id=problema.json()["id"],
            inseritore_id=inseritore.id,
            risposta_consegnata=42,
            avvenuto_il=inizio + dt.timedelta(minutes=minuto),
            tempo_gara_millisecondi=minuto * 60_000,
        )

    contatori = await client_amministratore.get(
        f"/api/gare/{gara_id}/contatori-problemi"
    )

    assert contatori.json()["dati"][0]["crescita_punti_per_tempo"] == 5


@pytest.mark.anyio
async def test_creazione_gara_rifiuta_crescita_più_lunga_della_gara(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """L'API rifiuta una crescita più lunga della gara."""
    risposta = await client_amministratore.post(
        "/api/gare",
        json={
            "nome": "Gara non valida",
            "durata_secondi": 600,
            "durata_crescita_secondi": 601,
        },
    )

    assert risposta.status_code == 422


@pytest.mark.anyio
async def test_revisione_parametro_gara_ricalcola_classifica_precedente(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Una revisione dei parametri ricalcola la classifica storica."""
    gara = await client_amministratore.post(
        "/api/gare", json={"nome": "Gara parametri"}
    )
    gara_id = gara.json()["id"]
    squadra = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre", json={"num": 1, "nome": "Squadra 1"}
    )
    problema = await client_amministratore.post(
        f"/api/gare/{gara_id}/problemi",
        json={"nome": "Problema 1", "risposta_corretta": 41},
    )
    assert (
        await client_amministratore.post(f"/api/gare/{gara_id}/inizia")
    ).status_code == 204
    consegna = await client_amministratore.post(
        f"/api/gare/{gara_id}/squadre/{squadra.json()['id']}/consegne",
        json={"problema_id": problema.json()["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201

    classifica_iniziale = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    assert (
        classifica_iniziale.json()["dati"][0][
            "penalita_punti_per_risposte_errate"
        ]
        == -10
    )

    revisione = await client_amministratore.post(
        f"/api/gare/{gara_id}/revisioni-parametri",
        json={"penalita_punti_squadra_per_risposta_errata": 25},
    )
    assert revisione.status_code == 201

    classifica_revisionata = await client_amministratore.get(
        f"/api/gare/{gara_id}/classifica-squadre"
    )
    assert (
        classifica_revisionata.json()["dati"][0][
            "penalita_punti_per_risposte_errate"
        ]
        == -25
    )


@pytest.mark.anyio
async def test_incrementali_escludono_problema_eliminato_nelle_viste_aggregate(
    client_amministratore: httpx.AsyncClient,
) -> None:
    """Le viste aggregate attraversano una eliminazione di problema."""
    gara = (
        await client_amministratore.post(
            "/api/gare", json={"nome": "Incrementale eliminazione"}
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
        json={"problema_id": problema["id"], "risposta_consegnata": 42},
    )
    assert consegna.status_code == 201
    jolly = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/jolly",
        json={"problema_id": problema["id"]},
    )
    assert jolly.status_code == 201
    bonus = await client_amministratore.post(
        f"/api/gare/{gara['id']}/squadre/{squadra['id']}/bonus-manuali",
        json={"punti": 25},
    )
    assert bonus.status_code == 201
    punto_iniziale = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara["id"]
        )
    ).ultima
    eliminazione = await client_amministratore.delete(
        f"/api/gare/{gara['id']}/problemi/{problema['id']}"
    )
    assert eliminazione.status_code == 201
    for percorso in ("consegne", "jolly", "bonus-manuali"):
        storico_eventi = await client_amministratore.post(
            f"/api/gare/{gara['id']}/{percorso}/incrementale",
            json={"punto_finale": {"sequenza": punto_iniziale}},
        )
        corrente_eventi = await client_amministratore.get(
            f"/api/gare/{gara['id']}/{percorso}"
        )
        assert storico_eventi.status_code == 200, percorso
        assert corrente_eventi.status_code == 200, percorso
        assert storico_eventi.json()["dati"]
        differenziale_eventi = await client_amministratore.post(
            f"/api/gare/{gara['id']}/{percorso}/incrementale",
            json={
                "punto_iniziale": {"sequenza": punto_iniziale},
                "punto_finale": {},
            },
        )
        assert differenziale_eventi.status_code == 200, percorso
        modifiche_eventi = differenziale_eventi.json()["elementi_modificati"][
            "dati"
        ]
        identificativo_evento = (
            consegna.json()["id"]
            if percorso == "consegne"
            else jolly.json()["id"]
            if percorso == "jolly"
            else bonus.json()["id"]
        )
        chiave_identificatore = {
            "consegne": "consegna_id",
            "jolly": "jolly_id",
            "bonus-manuali": "bonus_manuale_id",
        }[percorso]
        if percorso == "bonus-manuali":
            assert modifiche_eventi == []
            assert [
                elemento["id"] for elemento in corrente_eventi.json()["dati"]
            ] == [bonus.json()["id"]]
        else:
            assert [
                elemento["identificatore"] for elemento in modifiche_eventi
            ] == [{chiave_identificatore: identificativo_evento}]
            assert (
                modifiche_eventi[0]["valori_precedenti"]["problema_id"]
                == (problema["id"])
            )
            assert corrente_eventi.json()["dati"] == [], percorso
    for vista in (
        "contatori-problemi",
        "stato-problemi",
        "punteggi-problemi",
        "classifica-squadre",
        "classifica-unica",
    ):
        punto_storico = await client_amministratore.post(
            f"/api/gare/{gara['id']}/{vista}/incrementale",
            json={"punto_finale": {"sequenza": punto_iniziale}},
        )
        punto_corrente = await client_amministratore.get(
            f"/api/gare/{gara['id']}/{vista}"
        )
        assert punto_storico.status_code == 200, vista
        assert punto_corrente.status_code == 200, vista
        storico_json = punto_storico.json()
        corrente_json = punto_corrente.json()
        if vista == "contatori-problemi":
            storico = storico_json["dati"][0]
            assert storico["problema_id"] == problema["id"]
            assert storico["risposte_corrette"] == 1
            assert (
                storico["per_squadra"][str(squadra["id"])]["punti_problema"] > 0
            )
            assert corrente_json["dati"] == []
        elif vista == "stato-problemi":
            storico = storico_json["dati"][0]
            assert storico["problema_id"] == problema["id"]
            assert storico["risolto"] is True
            assert corrente_json["dati"] == []
        elif vista == "punteggi-problemi":
            assert storico_json["dati"][0]["problema_id"] == problema["id"]
            assert storico_json["dati"][0]["valore_problema"] > 0
            assert corrente_json["dati"] == []
        elif vista == "classifica-squadre":
            storico_punteggio = storico_json["dati"][0]["punteggio_totale"]
            corrente_punteggio = corrente_json["dati"][0]["punteggio_totale"]
            assert storico_json["dati"][0]["squadra_id"] == squadra["id"]
            assert corrente_json["dati"][0]["squadra_id"] == squadra["id"]
            assert storico_punteggio > corrente_punteggio
        else:
            storico_punteggio = storico_json["classifica_squadre"][0][
                "punteggio_totale"
            ]
            corrente_punteggio = corrente_json["classifica_squadre"][0][
                "punteggio_totale"
            ]
            assert storico_punteggio > corrente_punteggio
        risposta = await client_amministratore.post(
            f"/api/gare/{gara['id']}/{vista}/incrementale",
            json={
                "punto_iniziale": {"sequenza": punto_iniziale},
                "punto_finale": {},
            },
        )
        assert risposta.status_code == 200, vista
        if vista in {
            "contatori-problemi",
            "stato-problemi",
            "punteggi-problemi",
        }:
            assert all(
                elemento.get("problema_id") != problema["id"]
                for elemento in risposta.json()["dati"]
            )
            modifiche = risposta.json()["elementi_modificati"]["dati"]
            assert len(modifiche) == 1
            assert (
                modifiche[0]["identificatore"]["problema_id"] == problema["id"]
            )
            valori_precedenti = modifiche[0]["valori_precedenti"]
            if vista == "contatori-problemi":
                assert valori_precedenti["risposte_corrette"] == 1
                assert valori_precedenti["per_squadra"]
            elif vista == "stato-problemi":
                assert valori_precedenti["risolto"] is True
            else:
                assert valori_precedenti["valore_problema"] > 0
        else:
            if vista == "classifica-squadre":
                assert squadra["id"] in {
                    elemento["squadra_id"]
                    for elemento in risposta.json()["dati"]
                }
                modifiche = risposta.json()["elementi_modificati"]["dati"]
                assert [
                    elemento["identificatore"] for elemento in modifiche
                ] == [{"squadra_id": squadra["id"]}]
                assert (
                    modifiche[0]["valori_precedenti"]["punteggio_totale"]
                    == storico_punteggio
                )
            else:
                modifiche = risposta.json()["elementi_modificati"]
                assert all(
                    modifiche[nome_sezione] for nome_sezione in modifiche
                )
                assert (
                    modifiche["classifica_squadre"][0]["valori_precedenti"][
                        "punteggio_totale"
                    ]
                    == storico_punteggio
                )
                for nome_sezione in (
                    "classifica_squadre",
                    "stato_problemi",
                    "contatori_problemi",
                    "punteggi_problemi",
                ):
                    dati_sezione = risposta.json()[nome_sezione]
                    if dati_sezione:
                        assert any(
                            elemento["squadra_id"] == squadra["id"]
                            for elemento in dati_sezione
                        )
