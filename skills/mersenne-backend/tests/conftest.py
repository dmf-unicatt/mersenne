# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Fixture infrastrutturali per i test degli strumenti della skill."""

import json
import pathlib
import re
import shlex
import subprocess
import sys
import typing

import pytest

if typing.TYPE_CHECKING:
    import collections.abc

RADICE_REPOSITORY = pathlib.Path(__file__).resolve().parents[3]


@pytest.fixture
def radice_repository() -> pathlib.Path:
    """Restituisce la radice del repository senza inizializzare il backend."""
    return RADICE_REPOSITORY


@pytest.fixture
def esegui_script(
    radice_repository: pathlib.Path,
) -> collections.abc.Callable[..., subprocess.CompletedProcess[str]]:
    """Esegue uno script reale della skill con Python e argomenti temporanei."""

    def esegui(
        nome: str,
        *argomenti: str,
        cwd: pathlib.Path | None = None,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        script = radice_repository / "skills/mersenne-backend" / nome
        return subprocess.run(
            [sys.executable, str(script), *argomenti],
            cwd=cwd or radice_repository,
            env=env,
            capture_output=True,
            check=False,
            text=True,
        )

    return esegui


@pytest.fixture
def blocco_hook(
    radice_repository: pathlib.Path,
) -> collections.abc.Callable[[str], str]:
    """Estrae il blocco effettivo di un hook dalla configurazione Prek."""

    def estrai(identificativo: str) -> str:
        contenuto = (radice_repository / "prek.toml").read_text(
            encoding="utf-8"
        )
        posizione = contenuto.index(f'id = "{identificativo}"')
        inizio = contenuto.rfind("    {", 0, posizione)
        fine = contenuto.index("\n    },", posizione) + len("\n    },")
        return contenuto[inizio:fine]

    return estrai


@pytest.fixture
def campo_stringa_hook() -> collections.abc.Callable[[str, str], str]:
    """Decodifica un campo stringa TOML del blocco di un hook."""

    def estrai(blocco: str, nome: str) -> str:
        pattern = rf'{re.escape(nome)}\s*=\s*"((?:\\.|[^"])*)"'
        corrispondenza = re.search(pattern, blocco)
        if corrispondenza is None:
            raise AssertionError(f"Campo {nome!r} assente dal blocco hook")
        return json.loads(f'"{corrispondenza.group(1)}"')

    return estrai


@pytest.fixture
def entry_hook(
    blocco_hook: collections.abc.Callable[[str], str],
) -> collections.abc.Callable[[str], list[str]]:
    """Restituisce i token dell'entry shell realmente dichiarato in Prek."""

    def estrai(identificativo: str) -> list[str]:
        blocco = blocco_hook(identificativo)
        pattern = r"entry\s*=\s*(?:'''(.*?)'''|\"((?:\\.|[^\"])*)\")"
        corrispondenza = re.search(pattern, blocco, re.DOTALL)
        if corrispondenza is None:
            raise AssertionError(f"Entry assente per l'hook {identificativo!r}")
        comando = corrispondenza.group(1)
        if comando is None:
            comando = json.loads(f'"{corrispondenza.group(2)}"')
        return shlex.split(comando)

    return estrai
