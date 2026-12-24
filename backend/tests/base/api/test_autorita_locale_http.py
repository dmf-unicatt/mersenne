# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica via HTTP le mutazioni sulle gare senza autorità locale."""

import typing

import pytest
import tortoise

import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.utente

if typing.TYPE_CHECKING:
    import collections.abc

    import httpx

_DETTAGLIO_RIFIUTO = (
    "L'installazione locale non ha autorità di scrittura per la gara"
)


async def _crea_gara_per_operazione(
    client: httpx.AsyncClient,
    caso: str,
    suffisso: str,
    crea_client_inseritore: collections.abc.Callable[
        ..., collections.abc.Awaitable[httpx.AsyncClient]
    ],
) -> tuple[int, str, str, dict[str, typing.Any] | None]:
    """Prepara una gara e risorse valide per una singola route mutativa."""
    casi_operativi = {
        "crea-consegna",
        "revisiona-consegna",
        "crea-jolly",
        "revisiona-jolly",
    }
    if caso in casi_operativi:
        operatore = await mersenne_backend.persistenza.utente.Utente.create(
            nome_utente=f"operatore-{caso}-{suffisso}",
            hash_password="hash sintetico di prova",
            ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
        )
        client_operatore = await crea_client_inseritore(operatore)

    risposta_gara = await client.post(
        "/api/gare", json={"nome": f"Gara {caso} {suffisso}"}
    )
    assert risposta_gara.status_code == 201
    gara_id = risposta_gara.json()["id"]
    squadre: list[int] = []
    for numero in range(1, 4):
        risposta_squadra = await client.post(
            f"/api/gare/{gara_id}/squadre",
            json={"num": numero, "nome": f"Squadra {numero} {suffisso}"},
        )
        assert risposta_squadra.status_code == 201
        squadre.append(risposta_squadra.json()["id"])
    problemi: list[int] = []
    for numero in range(1, 4):
        risposta_problema = await client.post(
            f"/api/gare/{gara_id}/problemi",
            json={
                "nome": f"Problema {numero} {suffisso}",
                "risposta_corretta": 40 + numero,
            },
        )
        assert risposta_problema.status_code == 201
        problemi.append(risposta_problema.json()["id"])

    percorso = ""
    metodo = "post"
    dati: dict[str, typing.Any] | None = None
    squadra_id = squadre[0]
    problema_id = problemi[0]
    consegna_id = 0
    jolly_id = 0
    bonus_id = 0
    if caso not in casi_operativi:
        operatore = await mersenne_backend.persistenza.utente.Utente.create(
            nome_utente=f"operatore-{caso}-{suffisso}",
            hash_password="hash sintetico di prova",
            ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
        )
        client_operatore = await crea_client_inseritore(operatore)

    if caso in {
        "crea-consegna",
        "revisiona-consegna",
        "elimina-consegna",
        "crea-jolly",
        "revisiona-jolly",
        "elimina-jolly",
        "crea-bonus",
        "revisiona-bonus",
        "elimina-bonus",
        "sospendi",
        "riprendi",
        "chiudi-jolly",
        "termina",
        "reset",
    }:
        risposta_avvio = await client.post(f"/api/gare/{gara_id}/inizia")
        assert risposta_avvio.status_code == 204

    if caso == "riprendi":
        risposta_sospensione = await client.post(
            f"/api/gare/{gara_id}/sospendi"
        )
        assert risposta_sospensione.status_code == 204

    if caso in {"revisiona-consegna", "elimina-consegna"}:
        client_creazione_consegna = (
            client_operatore if caso == "revisiona-consegna" else client
        )
        risposta_consegna = await client_creazione_consegna.post(
            f"/api/gare/{gara_id}/squadre/{squadre[0]}/consegne",
            json={"problema_id": problemi[0], "risposta_consegnata": 41},
        )
        assert risposta_consegna.status_code == 201
        consegna_id = risposta_consegna.json()["id"]
    if caso in {"revisiona-jolly", "elimina-jolly"}:
        client_creazione_jolly = (
            client_operatore if caso == "revisiona-jolly" else client
        )
        risposta_jolly = await client_creazione_jolly.post(
            f"/api/gare/{gara_id}/squadre/{squadre[0]}/jolly",
            json={"problema_id": problemi[0]},
        )
        assert risposta_jolly.status_code == 201
        jolly_id = risposta_jolly.json()["id"]
    if caso in {"revisiona-bonus", "elimina-bonus"}:
        risposta_bonus = await client.post(
            f"/api/gare/{gara_id}/squadre/{squadre[0]}/bonus-manuali",
            json={"punti": 5},
        )
        assert risposta_bonus.status_code == 201
        bonus_id = risposta_bonus.json()["id"]

    if caso in {"assegna-inseritore-gara", "rimuovi-inseritore-gara"}:
        metodo = "put" if caso.startswith("assegna") else "delete"
        percorso = f"/api/gare/{gara_id}/inseritori/{operatore.nome_utente}"
        if caso.startswith("rimuovi"):
            risposta_assegnazione = await client.put(percorso)
            assert risposta_assegnazione.status_code == 204
    elif caso in {"assegna-inseritore-squadra", "rimuovi-inseritore-squadra"}:
        metodo = "put" if caso.startswith("assegna") else "delete"
        percorso = (
            f"/api/gare/{gara_id}/squadre/{squadre[0]}/inseritori/"
            f"{operatore.nome_utente}"
        )
        if caso.startswith("rimuovi"):
            risposta_assegnazione = await client.put(percorso)
            assert risposta_assegnazione.status_code == 204
    elif caso == "parametri-gara":
        percorso = f"/api/gare/{gara_id}/revisioni-parametri"
        dati = {"durata_secondi": 7201}
    elif caso == "crea-squadra":
        percorso = f"/api/gare/{gara_id}/squadre"
        dati = {"num": 4, "nome": f"Quarta squadra {suffisso}"}
    elif caso == "revisiona-squadra":
        percorso = (
            f"/api/gare/{gara_id}/squadre/{squadra_id}/revisioni-parametri"
        )
        dati = {"nome": f"Squadra revisionata {suffisso}"}
    elif caso == "elimina-squadra":
        metodo = "delete"
        percorso = f"/api/gare/{gara_id}/squadre/{squadra_id}"
    elif caso == "crea-problema":
        percorso = f"/api/gare/{gara_id}/problemi"
        dati = {"nome": f"Quarto problema {suffisso}", "risposta_corretta": 44}
    elif caso == "revisiona-problema":
        percorso = (
            f"/api/gare/{gara_id}/problemi/{problema_id}/revisioni-parametri"
        )
        dati = {"nome": f"Problema revisionato {suffisso}"}
    elif caso == "elimina-problema":
        metodo = "delete"
        percorso = f"/api/gare/{gara_id}/problemi/{problema_id}"
    elif caso == "crea-consegna":
        percorso = f"/api/gare/{gara_id}/squadre/{squadre[1]}/consegne"
        dati = {"problema_id": problemi[1], "risposta_consegnata": 42}
    elif caso in {"revisiona-consegna", "elimina-consegna"}:
        percorso = f"/api/gare/{gara_id}/consegne/{consegna_id}/revisioni"
        dati = (
            {"tipo": "modifica", "risposta_consegnata": 42}
            if caso == "revisiona-consegna"
            else {"tipo": "eliminazione"}
        )
    elif caso == "crea-jolly":
        percorso = f"/api/gare/{gara_id}/squadre/{squadre[1]}/jolly"
        dati = {"problema_id": problemi[1]}
    elif caso == "revisiona-jolly":
        percorso = f"/api/gare/{gara_id}/jolly/{jolly_id}/revisioni"
        dati = {"problema_id": problemi[1]}
    elif caso == "elimina-jolly":
        metodo = "delete"
        percorso = f"/api/gare/{gara_id}/jolly/{jolly_id}"
    elif caso == "crea-bonus":
        percorso = f"/api/gare/{gara_id}/squadre/{squadre[1]}/bonus-manuali"
        dati = {"punti": 7}
    elif caso == "revisiona-bonus":
        percorso = f"/api/gare/{gara_id}/bonus-manuali/{bonus_id}/revisioni"
        dati = {"punti": 7}
    elif caso == "elimina-bonus":
        metodo = "delete"
        percorso = f"/api/gare/{gara_id}/bonus-manuali/{bonus_id}"
    elif caso in {
        "inizia",
        "sospendi",
        "riprendi",
        "chiudi-jolly",
        "termina",
        "reset",
    }:
        percorso = {
            "inizia": f"/api/gare/{gara_id}/inizia",
            "sospendi": f"/api/gare/{gara_id}/sospendi",
            "riprendi": f"/api/gare/{gara_id}/riprendi",
            "chiudi-jolly": f"/api/gare/{gara_id}/fine-inserimenti-jolly",
            "termina": f"/api/gare/{gara_id}/termina",
            "reset": f"/api/gare/{gara_id}/reset",
        }[caso]
    elif caso == "elimina-gara":
        metodo = "delete"
        percorso = f"/api/gare/{gara_id}"
    else:
        raise AssertionError(f"Caso non riconosciuto: {caso}")
    return gara_id, metodo, percorso, dati


async def _imposta_gara_discendente(gara_id: int) -> None:
    """Marca la partecipazione senza passare da API applicative."""
    partecipazione = (
        await mersenne_backend.persistenza.identita.PartecipazioneLocale.get(
            gara_id=gara_id
        )
    )
    tabella = partecipazione._meta.db_table
    campo_ruolo = (
        partecipazione._meta.fields_map["ruolo"].source_field or "ruolo"
    )
    await tortoise.Tortoise.get_connection("default").execute_query(
        f'UPDATE "{tabella}" SET "{campo_ruolo}" = \'discendente\' '
        f'WHERE "gara_id" = {gara_id}'
    )


async def _istantanea_persistenza() -> dict[str, object]:
    """Cattura record e assegnazioni prima di una richiesta rifiutata."""
    istantanea: dict[str, object] = {}
    for nome_modello, modello in sorted(
        tortoise.Tortoise.apps["modelli"].items()
    ):
        if modello._meta.abstract:
            continue
        istantanea[nome_modello] = (
            await modello.all().order_by(modello._meta.pk_attr).values()
        )
    for gara in await mersenne_backend.persistenza.gara.Gara.all():
        istantanea[f"gara:{gara.id}:inseritori"] = await (
            gara.inseritori.all().order_by("id").values_list("id", flat=True)
        )
    for squadra in await mersenne_backend.persistenza.squadra.Squadra.all():
        istantanea[f"squadra:{squadra.id}:inseritori"] = await (
            squadra.inseritori.all().order_by("id").values_list("id", flat=True)
        )
    return istantanea


@pytest.mark.anyio
@pytest.mark.parametrize(
    "caso",
    [
        "parametri-gara",
        "crea-squadra",
        "revisiona-squadra",
        "elimina-squadra",
        "crea-problema",
        "revisiona-problema",
        "elimina-problema",
        "crea-consegna",
        "revisiona-consegna",
        "elimina-consegna",
        "crea-jolly",
        "revisiona-jolly",
        "elimina-jolly",
        "crea-bonus",
        "revisiona-bonus",
        "elimina-bonus",
        "inizia",
        "sospendi",
        "riprendi",
        "chiudi-jolly",
        "termina",
        "reset",
        "assegna-inseritore-gara",
        "rimuovi-inseritore-gara",
        "assegna-inseritore-squadra",
        "rimuovi-inseritore-squadra",
        "elimina-gara",
    ],
)
async def test_endpoint_mutativo_rifiuta_gara_discendente(
    caso: str,
    database: None,
    client_amministratore: httpx.AsyncClient,
    crea_client_inseritore: collections.abc.Callable[
        ..., collections.abc.Awaitable[httpx.AsyncClient]
    ],
) -> None:
    """Ogni endpoint mutativo rifiuta l'autorità assente senza effetti."""
    del database
    (
        _,
        metodo_autorevole,
        percorso_autorevole,
        dati_autorevoli,
    ) = await _crea_gara_per_operazione(
        client_amministratore, caso, "autorevole", crea_client_inseritore
    )
    client_autorevole = client_amministratore
    client_discendente = client_amministratore
    casi_operativi = {
        "crea-consegna",
        "revisiona-consegna",
        "crea-jolly",
        "revisiona-jolly",
    }
    if caso in casi_operativi:
        operatore_autorevole = (
            await mersenne_backend.persistenza.utente.Utente.get(
                nome_utente=f"operatore-{caso}-autorevole"
            )
        )
        client_autorevole = await crea_client_inseritore(operatore_autorevole)
    risposta_autorevole = await client_autorevole.request(
        metodo_autorevole.upper(), percorso_autorevole, json=dati_autorevoli
    )
    assert risposta_autorevole.status_code in {200, 201, 204}, (
        caso,
        risposta_autorevole.text,
    )
    gara_id, metodo, percorso, dati = await _crea_gara_per_operazione(
        client_amministratore, caso, "discendente", crea_client_inseritore
    )
    if caso in casi_operativi:
        operatore_discendente = (
            await mersenne_backend.persistenza.utente.Utente.get(
                nome_utente=f"operatore-{caso}-discendente"
            )
        )
        client_discendente = await crea_client_inseritore(operatore_discendente)
    await _imposta_gara_discendente(gara_id)
    prima = await _istantanea_persistenza()
    risposta = await client_discendente.request(
        metodo.upper(), percorso, json=dati
    )
    assert risposta.status_code == 409, (caso, risposta.text)
    assert risposta.json()["detail"] == _DETTAGLIO_RIFIUTO
    assert await _istantanea_persistenza() == prima
