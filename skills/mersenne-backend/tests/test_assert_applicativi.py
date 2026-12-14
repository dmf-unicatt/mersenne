# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica il divieto di assert nei file applicativi selezionati."""

import re
import typing

import pytest

if typing.TYPE_CHECKING:
    import collections.abc
    import pathlib
    import subprocess


def test_assert_rifiutato_con_riga_diagnostica(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Individua l'istruzione assert nel sorgente passato allo script reale."""
    percorso = tmp_path / "app.py"
    percorso.write_text(
        "def calcola(valore):\n    assert valore > 0\n    return valore\n",
        encoding="utf-8",
    )
    risultato = esegui_script("verifica-assert-applicativi.py", str(percorso))
    assert risultato.returncode == 1
    assert (
        ":2: istruzione assert vietata nel codice applicativo"
        in risultato.stdout
    )


@pytest.mark.parametrize(
    "sorgente",
    [
        "def calcola(valore):\n    return valore\n",
        (
            "def calcola(valore):\n"
            "    if valore <= 0:\n"
            "        raise ValueError('valore non positivo')\n"
            "    return valore\n"
        ),
    ],
)
def test_validazione_esplicita_senza_assert_accettata(
    sorgente: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Accetta sorgente senza assert, incluso il controllo tramite eccezione."""
    percorso = tmp_path / "app.py"
    percorso.write_text(sorgente, encoding="utf-8")
    risultato = esegui_script("verifica-assert-applicativi.py", str(percorso))
    assert risultato.returncode == 0, risultato.stdout + risultato.stderr


def test_filtro_prek_include_main_e_src_ma_esclude_i_test(
    blocco_hook: collections.abc.Callable[[str], str],
    campo_stringa_hook: collections.abc.Callable[[str, str], str],
) -> None:
    """Verifica il perimetro applicativo effettivo dichiarato dall'hook."""
    blocco = blocco_hook("assert-codice-applicativo")
    selettore = re.compile(campo_stringa_hook(blocco, "files"))
    assert selettore.search("backend/main.py")
    assert selettore.search("backend/src/mersenne_backend/main.py")
    assert not selettore.search("backend/tests/test_esempio.py")
