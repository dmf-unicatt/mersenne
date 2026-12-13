# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica l'ordine dei modelli persistenti col checker reale."""

import importlib.util
import sys


def carica_checker(radice_repository):
    """Carica il modulo reale per sostituire solo il percorso di input."""
    percorso = (
        radice_repository
        / "skills/mersenne-backend/verifica-ordine-modelli-database.py"
    )
    specifica = importlib.util.spec_from_file_location("checker_ordine", percorso)
    assert specifica is not None
    assert specifica.loader is not None
    modulo = importlib.util.module_from_spec(specifica)
    sys.modules[specifica.name] = modulo
    specifica.loader.exec_module(modulo)
    return modulo


def test_elenco_ordinato_accettato(radice_repository, tmp_path, monkeypatch):
    """Accetta un elenco alfabetico letto dal sorgente temporaneo."""
    modulo = carica_checker(radice_repository)
    database = tmp_path / "database.py"
    database.write_text(
        'CONFIG = {"models": ["app.Alfa", "app.Beta", "app.Gamma"]}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(modulo, "PERCORSO_DATABASE", database)
    assert modulo.main() == 0


def test_elenco_fuori_ordine_rifiutato_con_lista_diagnostica(
    radice_repository, tmp_path, monkeypatch, capsys
):
    """Mostra l'ordine presente e quello alfabetico richiesto."""
    modulo = carica_checker(radice_repository)
    database = tmp_path / "database.py"
    database.write_text(
        'CONFIG = {"models": ["app.Beta", "app.Alfa"]}\n', encoding="utf-8"
    )
    monkeypatch.setattr(modulo, "PERCORSO_DATABASE", database)
    assert modulo.main() == 1
    errore = capsys.readouterr().err
    assert "non sono in ordine alfabetico" in errore
    assert "app.Beta" in errore
    assert "Ordine richiesto" in errore


def test_elenco_assente_fallisce_con_diagnostica(
    radice_repository, tmp_path, monkeypatch, capsys
):
    """Non tratta come positivo un database senza la lista models."""
    modulo = carica_checker(radice_repository)
    database = tmp_path / "database.py"
    database.write_text("CONFIG = {}\n", encoding="utf-8")
    monkeypatch.setattr(modulo, "PERCORSO_DATABASE", database)
    assert modulo.main() == 1
    assert "Non è stato trovato l'elenco dei modelli" in capsys.readouterr().err
