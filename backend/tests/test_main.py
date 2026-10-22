# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica gli endpoint fondamentali dell'applicazione."""

import importlib
import importlib.util
import pathlib

import fastapi.testclient
import pytest

percorso_main = pathlib.Path(__file__).parents[1] / "main.py"
spec = importlib.util.spec_from_file_location("main", percorso_main)
if spec is None or spec.loader is None:
    raise ImportError("Impossibile caricare il modulo principale")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)


def test_health() -> None:
    """L'endpoint di salute segnala che il backend è attivo."""
    client = fastapi.testclient.TestClient(main.app)

    risposta = client.get("/api/health")

    assert risposta.status_code == 200
    assert risposta.json() == {"stato": "ok"}


def test_richiesta_incrementale_rifiuta_campi_sconosciuti() -> None:
    """La richiesta incrementale accetta soltanto il punto finale."""
    with pytest.raises(main.pydantic.ValidationError):
        main.RichiestaProiezioneIncrementale(
            punto_finale={"sequenza": 1},
            altro_campo=1,
        )
