# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica i default AST e il selettore Prek del controllo punteggio."""

import re

import pytest


def controlla_sorgente(esegui_script, tmp_path, sorgente, nome="punteggio.py"):
    """Passa al checker reale un modulo Python temporaneo."""
    percorso = tmp_path / nome
    percorso.write_text(sorgente, encoding="utf-8")
    return esegui_script("verifica-default-fallback-punteggio.py", str(percorso))


@pytest.mark.parametrize(
    "sorgente",
    [
        "def f(bonus=0):\n    pass\n",
        "def f(*, bonus=0):\n    pass\n",
        "def f(bonus=0, *, altra):\n    pass\n",
        "def f(bonus=0, /):\n    pass\n",
        "async def f(altra=1, *, bonus=None):\n    pass\n",
    ],
)
def test_default_zero_o_none_sui_contributi_rifiutato(
    sorgente, esegui_script, tmp_path
):
    """Rifiuta i default vietati in parametri posizionali e keyword-only."""
    risultato = controlla_sorgente(esegui_script, tmp_path, sorgente)
    assert risultato.returncode != 0
    assert "default vietato per il contributo 'bonus'" in risultato.stdout


@pytest.mark.parametrize(
    "sorgente",
    [
        "def f(bonus):\n    pass\n",
        "def f(*, bonus):\n    pass\n",
        "def f(bonus=5):\n    pass\n",
        "def f(altra=0, *, bonus):\n    pass\n",
        "def f(altra=0, *, bonus, penalita=5):\n    pass\n",
    ],
)
def test_parametri_obbligatori_e_default_non_vietati_accettati(
    sorgente, esegui_script, tmp_path
):
    """Non associa al parametro contributo il default di un altro parametro."""
    risultato = controlla_sorgente(esegui_script, tmp_path, sorgente)
    assert risultato.returncode == 0, risultato.stdout + risultato.stderr


@pytest.mark.parametrize(
    ("sorgente", "diagnostica"),
    [
        (
            "def f(dati, chiave):\n    return dati.get(chiave, 0)\n",
            "fallback numerico o nullo",
        ),
        (
            "def f(dati, chiave):\n    return dati.get(chiave, None)\n",
            "fallback numerico o nullo",
        ),
    ],
)
def test_fallback_get_esplicito_zero_o_none_rifiutato(
    sorgente, diagnostica, esegui_script, tmp_path
):
    """Rifiuta i fallback posizionali espliciti già vietati."""
    risultato = controlla_sorgente(esegui_script, tmp_path, sorgente)
    assert risultato.returncode != 0
    assert diagnostica in risultato.stdout


@pytest.mark.parametrize(
    "sorgente",
    [
        "def f(contributi, chiave):\n    return contributi.get(chiave)\n",
        "def f(dati, chiave):\n    return dati.get(chiave)\n",
        (
            "def f(candidati_per_contributo, chiave):\n"
            "    return candidati_per_contributo.get(chiave)\n"
        ),
        "def f(contributi, chiave):\n    return contributi.get(chiave, 5)\n",
        "def f(dati, chiave):\n    return dati.get(chiave, default=0)\n",
        "def f(dati, chiave):\n    return dati.get(chiave, default=None)\n",
    ],
)
def test_checker_accetta_lookup_senza_fallback_o_con_keyword(
    sorgente, esegui_script, tmp_path
):
    """Non interpreta una keyword come argomento posizionale del lookup."""
    risultato = controlla_sorgente(esegui_script, tmp_path, sorgente)
    assert risultato.returncode == 0, risultato.stdout + risultato.stderr


@pytest.mark.parametrize("default", ["0", "None"])
def test_metodo_get_personalizzato_accetta_default_keyword(
    default, esegui_script, tmp_path
):
    """La keyword default non è interpretata come secondo argomento posizionale."""
    sorgente = f"""\
class Archivio:
    def get(self, chiave, *, default):
        return default

def leggi(dati, chiave):
    return dati.get(chiave, default={default})
"""
    risultato = controlla_sorgente(esegui_script, tmp_path, sorgente)
    assert risultato.returncode == 0, risultato.stdout + risultato.stderr

    class Archivio:
        def get(self, chiave: str, *, default: object) -> object:
            return default

    valore_atteso = 0 if default == "0" else None
    assert Archivio().get("assente", default=valore_atteso) is valore_atteso


@pytest.mark.parametrize(
    ("sorgente", "atteso"),
    [("num: int\n", 0), ("num: int = 0\n", 1), ("num: int | None = None\n", 1)],
)
def test_campo_num_obbligatorio(sorgente, atteso, esegui_script, tmp_path):
    """Il campo num passa senza default e diagnostica un default assegnato."""
    risultato = controlla_sorgente(esegui_script, tmp_path, sorgente, "problema.py")
    assert (risultato.returncode == 0) is (atteso == 0)
    if atteso:
        assert "il campo num del dominio" in risultato.stdout


def test_selettore_prek_include_esattamente_i_due_moduli(
    blocco_hook, campo_stringa_hook
):
    """Il filtro esegue il controllo su punteggio.py e problema.py soltanto."""
    blocco = blocco_hook("default-fallback-punteggio")
    selettore = re.compile(campo_stringa_hook(blocco, "files"))
    assert 'types = ["python"]' in blocco
    assert selettore.search("backend/src/mersenne_backend/dominio/punteggio.py")
    assert selettore.search("backend/src/mersenne_backend/dominio/problema.py")
    assert not selettore.search("backend/src/mersenne_backend/dominio/gara.py")
    assert not selettore.search("backend/tests/dominio/test_problema.py")
