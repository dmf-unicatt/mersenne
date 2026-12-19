# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Regressioni degli entrypoint grep usati realmente da Prek."""

import subprocess
import typing

import pytest

if typing.TYPE_CHECKING:
    import collections.abc
    import pathlib


@pytest.mark.parametrize(
    ("hook", "termine_vietato", "termine_conforme"),
    [
        ("vocabolario-esiti-risposte", "gi" + "ustamente", "corretta"),
        ("grafia-mersenne-minuscola", "Mer" + "senne", "mersenne"),
    ],
)
def test_entry_grep_propaga_match_ed_errori_operativi(
    hook: str,
    termine_vietato: str,
    termine_conforme: str,
    entry_hook: collections.abc.Callable[[str], list[str]],
    tmp_path: pathlib.Path,
) -> None:
    """Distingue conformità, match e errori anche con file speciali."""
    entry = entry_hook(hook)
    file_spazi = tmp_path / "file conforme con spazi.txt"
    file_spazi.write_text(f"testo {termine_conforme}\n", encoding="utf-8")

    conforme = subprocess.run(
        [*entry, file_spazi.name],
        cwd=tmp_path,
        capture_output=True,
        check=False,
        text=True,
    )
    assert conforme.returncode == 0
    assert conforme.stdout == ""
    assert conforme.stderr == ""

    file_spazi.write_text(f"testo {termine_vietato}\n", encoding="utf-8")
    non_conforme = subprocess.run(
        [*entry, file_spazi.name],
        cwd=tmp_path,
        capture_output=True,
        check=False,
        text=True,
    )
    assert non_conforme.returncode == 1
    assert termine_vietato in non_conforme.stdout
    assert non_conforme.stderr == ""

    mancante = subprocess.run(
        [*entry, "file-inesistente.txt"],
        cwd=tmp_path,
        capture_output=True,
        check=False,
        text=True,
    )
    assert mancante.returncode > 1
    assert "file-inesistente.txt" in mancante.stderr

    file_vietato = tmp_path / "file vietato.txt"
    file_vietato.write_text(termine_vietato, encoding="utf-8")
    match_e_errore = subprocess.run(
        [*entry, file_vietato.name, "file-inesistente.txt"],
        cwd=tmp_path,
        capture_output=True,
        check=False,
        text=True,
    )
    assert match_e_errore.returncode > 1
    assert termine_vietato in match_e_errore.stdout
    assert "file-inesistente.txt" in match_e_errore.stderr

    file_opzione = tmp_path / "-file vietato con spazi.txt"
    file_opzione.write_text(termine_vietato, encoding="utf-8")
    opzione = subprocess.run(
        [*entry, file_opzione.name],
        cwd=tmp_path,
        capture_output=True,
        check=False,
        text=True,
    )
    assert opzione.returncode == 1
    assert termine_vietato in opzione.stdout
    assert opzione.stderr == ""


@pytest.mark.parametrize(
    ("hook", "esclusione"),
    [
        (
            "vocabolario-esiti-risposte",
            (
                "^(prek.toml|skills/mersenne-backend/SKILL.md|"
                "backend/tests/storici/data/.*\\.journal$)"
            ),
        ),
        ("grafia-mersenne-minuscola", "^prek.toml$"),
    ],
)
def test_entry_grep_conserva_tipo_e_perimetro(
    hook: str,
    esclusione: str,
    blocco_hook: collections.abc.Callable[[str], str],
    campo_stringa_hook: collections.abc.Callable[[str, str], str],
) -> None:
    """Protegge il filtro di file e l'esclusione esistente di ciascun hook."""
    blocco = blocco_hook(hook)
    assert 'types = ["text"]' in blocco
    assert campo_stringa_hook(blocco, "exclude") == esclusione
