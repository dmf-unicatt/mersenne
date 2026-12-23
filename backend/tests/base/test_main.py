# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica gli endpoint fondamentali dell'applicazione."""

import importlib
import importlib.util
import pathlib

import coverage
import fastapi.testclient
import pydantic
import pytest

import mersenne_backend
import mersenne_backend.api.punto_gara

percorso_main = pathlib.Path(__file__).parents[2] / "main.py"
spec = importlib.util.spec_from_file_location("main", percorso_main)
if spec is None or spec.loader is None:
    raise ImportError("Impossibile caricare il modulo principale")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)


def test_configurazione_coverage_include_tutto_il_backend() -> None:
    """La coverage attiva misura tutto il codice applicativo del backend."""
    percorso_backend = pathlib.Path(__file__).parents[2]
    percorso_pyproject = percorso_backend / "pyproject.toml"
    istanza = coverage.Coverage.current()
    if istanza is None:
        istanza = coverage.Coverage(config_file=percorso_pyproject)

    assert istanza.config.config_file is not None
    assert (
        pathlib.Path(istanza.config.config_file).resolve()
        == percorso_pyproject.resolve()
    )
    assert istanza.get_option("run:branch") is True
    assert istanza.get_option("run:source") == ["mersenne_backend", "main"]
    assert istanza.get_option("run:include") == []
    assert istanza.get_option("run:omit") == []
    assert istanza.get_option("report:include") is None
    assert istanza.get_option("report:omit") is None
    assert (percorso_backend / "main.py").is_file()
    assert pathlib.Path(mersenne_backend.__file__).is_file()


def test_health() -> None:
    """L'endpoint di salute segnala che il backend è attivo."""
    client = fastapi.testclient.TestClient(main.app)

    risposta = client.get("/api/health")

    assert risposta.status_code == 200
    assert risposta.json() == {"stato": "ok"}


def test_errore_validazione_api_non_autenticazione_conserva_il_campo() -> None:
    """Gli errori API non relativi alle credenziali conservano il campo."""
    client = fastapi.testclient.TestClient(main.app)

    risposta = client.get("/api/gare/identificatore-non-numerico")

    assert risposta.status_code == 422
    dettagli = risposta.json()["detail"]
    assert dettagli[0]["loc"] == ["path", "gara_id"]
    assert "input" not in dettagli[0]
    assert "identificatore-non-numerico" not in risposta.text


def test_lifespan_inizializza_e_chiude_il_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Il client con context manager esegue davvero il lifespan."""
    chiamate: list[str] = []

    async def inizializza(
        url: str,
        password_amministratore: str,
        numero_utenti_giuria: int,
        password_giuria: str,
    ) -> None:
        del url, password_amministratore, numero_utenti_giuria, password_giuria
        chiamate.append("inizializzazione")

    async def chiudi() -> None:
        chiamate.append("chiusura")

    monkeypatch.setattr(
        main.mersenne_backend.persistenza.database,
        "inizializza_database_applicazione",
        inizializza,
    )
    monkeypatch.setattr(
        main.mersenne_backend.persistenza.database, "chiudi_database", chiudi
    )

    with fastapi.testclient.TestClient(main.app) as client:
        risposta = client.get("/api/health")

    assert risposta.status_code == 200
    assert chiamate == ["inizializzazione", "chiusura"]


def test_richiesta_incrementale_rifiuta_campi_sconosciuti() -> None:
    """La richiesta incrementale accetta soltanto il punto finale."""
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.api.punto_gara.RichiestaProiezioneIncrementale.model_validate(
            {"punto_finale": {"sequenza": 1}, "altro_campo": 1}
        )


def test_richiesta_incrementale_accetta_il_punto_iniziale() -> None:
    """La richiesta incrementale può indicare il punto iniziale."""
    richiesta = mersenne_backend.api.punto_gara.RichiestaProiezioneIncrementale(
        punto_iniziale={"sequenza": 20, "tempo": "00:10:00.000"},
        punto_finale={"sequenza": 25, "tempo": "00:12:30.000"},
    )

    assert richiesta.punto_iniziale is not None
    assert richiesta.punto_iniziale.sequenza == 20
