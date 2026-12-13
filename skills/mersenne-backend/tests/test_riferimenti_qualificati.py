# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica la policy di alias e l'eccezione di riferimento originale."""

import pytest


@pytest.mark.parametrize(
    ("alias", "espressione"),
    [
        ("modulo_locale", "mersenne_backend.dominio"),
        ("classe_locale", "mersenne_backend.dominio.punteggio.Calcolo"),
        ("funzione_locale", "mersenne_backend.dominio.punteggio.calcola"),
    ],
)
def test_alias_locali_di_modulo_classe_e_funzione_rifiutati(
    alias, espressione, esegui_script, tmp_path
):
    """Rifiuta assegnazioni di riferimenti qualificati importati."""
    percorso = tmp_path / "controllo.py"
    percorso.write_text(
        f"import mersenne_backend.dominio.punteggio\n{alias} = {espressione}\n",
        encoding="utf-8",
    )
    risultato = esegui_script("verifica-riferimenti-qualificati.py", str(percorso))
    assert risultato.returncode == 1
    assert f"alias locale di riferimento qualificato non consentito: {alias}" in (
        risultato.stdout
    )
    assert ":2:" in risultato.stdout


@pytest.mark.parametrize(
    "sorgente",
    [
        (
            "import mersenne_backend.dominio.punteggio\n"
            "def calcola():\n"
            "    return mersenne_backend.dominio.punteggio.Calcolo\n"
        ),
        ("import mersenne_backend.dominio.punteggio\nvalore = 1\n"),
        ("import mersenne_backend.dominio.punteggio\nvalore = costruisci()\n"),
    ],
)
def test_riferimento_diretto_e_dati_applicativi_ammessi(
    sorgente, esegui_script, tmp_path
):
    """Non confonde l'uso diretto o un dato con un alias di riferimento."""
    percorso = tmp_path / "conforme.py"
    percorso.write_text(sorgente, encoding="utf-8")
    risultato = esegui_script("verifica-riferimenti-qualificati.py", str(percorso))
    assert risultato.returncode == 0, risultato.stdout + risultato.stderr


def test_commento_autorizza_la_conservazione_del_riferimento_originale(
    esegui_script, tmp_path
):
    """Accetta il riferimento originale col commento subito sopra l'alias."""
    percorso = tmp_path / "test_patch.py"
    percorso.write_text(
        "import mersenne_backend.dominio.punteggio\n"
        "# alias-riferimento-qualificato-consentito\n"
        "funzione_originale = mersenne_backend.dominio.punteggio.calcola\n"
        "def test_sostituzione(monkeypatch):\n"
        "    monkeypatch.setattr(\n"
        "        mersenne_backend.dominio.punteggio, 'calcola', lambda: None\n"
        "    )\n"
        "    assert funzione_originale is not "
        "mersenne_backend.dominio.punteggio.calcola\n",
        encoding="utf-8",
    )
    risultato = esegui_script("verifica-riferimenti-qualificati.py", str(percorso))
    assert risultato.returncode == 0, risultato.stdout + risultato.stderr


@pytest.mark.parametrize(
    "commento",
    ["# alias-riferimento-qualificato-consentito\n# separatore\n"],
)
def test_commento_fuori_dalla_riga_precedente_non_autorizza(
    commento, esegui_script, tmp_path
):
    """L'eccezione ha effetto soltanto se il commento è sulla riga precedente."""
    percorso = tmp_path / "test_patch.py"
    percorso.write_text(
        "import mersenne_backend.dominio.punteggio\n"
        + commento
        + "funzione_originale = mersenne_backend.dominio.punteggio.calcola\n",
        encoding="utf-8",
    )
    risultato = esegui_script("verifica-riferimenti-qualificati.py", str(percorso))
    assert risultato.returncode == 1
    assert "funzione_originale" in risultato.stdout


def test_script_reale_esamina_piu_file(esegui_script, tmp_path):
    """Restituisce errore se uno dei file passati contiene un alias vietato."""
    conforme = tmp_path / "conforme.py"
    non_conforme = tmp_path / "non_conforme.py"
    conforme.write_text("valore = 1\n", encoding="utf-8")
    non_conforme.write_text(
        "import mersenne_backend.dominio\nalias_locale = mersenne_backend.dominio\n",
        encoding="utf-8",
    )
    risultato = esegui_script(
        "verifica-riferimenti-qualificati.py", str(conforme), str(non_conforme)
    )
    assert risultato.returncode == 1
    assert "non_conforme.py:2" in risultato.stdout
