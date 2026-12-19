# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica l'estrazione unica della versione uv e il suo uso nella CI."""

import hashlib
import os
import subprocess
import typing

import pytest
import yaml

if typing.TYPE_CHECKING:
    import collections.abc
    import pathlib


@pytest.mark.parametrize(
    ("riga_from", "attesa"),
    [
        ("FROM ghcr.io/astral-sh/uv:0.14.0-python3.15-trixie", "0.14.0"),
        ("FROM ghcr.io/astral-sh/uv:0.13.13-python3.14-bookworm", "0.13.13"),
        ("FROM ghcr.io/astral-sh/uv:0.13.13-python3.15-alpine", "0.13.13"),
        (
            "  from --platform=linux/amd64 "
            "ghcr.io/astral-sh/uv:0.14.0-python3.15-trixie AS strumenti  ",
            "0.14.0",
        ),
    ],
)
def test_estrazione_versione_da_tag_valido(
    riga_from: str,
    attesa: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Ignora la versione Python e il sistema operativo nel suffisso."""
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text(
        f"# commento con immagine ghcr.io/astral-sh/uv:latest\n\n{riga_from}\n",
        encoding="utf-8",
    )
    digest_prima = hashlib.sha256(dockerfile.read_bytes()).hexdigest()

    risultato = esegui_script(
        "leggi-versione-uv.py", "--dockerfile", str(dockerfile)
    )

    assert risultato.returncode == 0, risultato.stderr
    assert risultato.stdout == f"{attesa}\n"
    assert risultato.stderr == ""
    assert hashlib.sha256(dockerfile.read_bytes()).hexdigest() == digest_prima


def test_legge_versione_corrente_senza_modificare_dockerfile(
    radice_repository: pathlib.Path,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
) -> None:
    """Legge il Dockerfile reale e preserva esattamente il suo contenuto."""
    dockerfile = radice_repository / "backend/docker/Dockerfile"
    contenuto = dockerfile.read_text(encoding="utf-8")
    riferimenti = [
        riga.strip().split()[1]
        for riga in contenuto.splitlines()
        if riga.lstrip().startswith("FROM ghcr.io/astral-sh/uv:")
    ]
    assert len(riferimenti) == 1
    tag = riferimenti[0].partition(":")[2]
    attesa, separatore, suffisso = tag.partition("-")
    assert separatore and suffisso
    digest_prima = hashlib.sha256(dockerfile.read_bytes()).hexdigest()

    risultato = esegui_script("leggi-versione-uv.py")

    assert risultato.returncode == 0, risultato.stderr
    assert risultato.stdout == f"{attesa}\n"
    assert risultato.stderr == ""
    assert hashlib.sha256(dockerfile.read_bytes()).hexdigest() == digest_prima


@pytest.mark.parametrize(
    ("contenuto", "diagnostica"),
    [
        ("FROM python:3.15-slim\n", "Nessun riferimento FROM"),
        ("FROM ghcr.io/astral-sh/uv\n", "Tag uv assente"),
        (
            "FROM ghcr.io/astral-sh/uv:python3.15-trixie\n",
            "Tag uv non deterministico o malformato",
        ),
        (
            "FROM ghcr.io/astral-sh/uv:latest\n",
            "Tag uv non deterministico o malformato",
        ),
        (
            "FROM ghcr.io/astral-sh/uv:0.14.0-python3.15-trixie extra\n",
            "Sintassi FROM non supportata",
        ),
        (
            "FROM ghcr.io/altro/uv:0.14.0-python3.15-trixie\n",
            "Nessun riferimento FROM",
        ),
    ],
)
def test_rifiuta_configurazioni_uv_non_valide(
    contenuto: str,
    diagnostica: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Non sceglie fallback per immagine assente o tag non deterministico."""
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text(contenuto, encoding="utf-8")

    risultato = esegui_script(
        "leggi-versione-uv.py", "--dockerfile", str(dockerfile)
    )

    assert risultato.returncode != 0
    assert risultato.stdout == ""
    assert diagnostica in risultato.stderr


def test_rifiuta_riferimenti_uv_multipli(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Rifiuta due immagini uv invece di sceglierne una arbitrariamente."""
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text(
        "FROM ghcr.io/astral-sh/uv:0.13.13-python3.15-trixie AS uno\n"
        "FROM ghcr.io/astral-sh/uv:0.14.0-python3.15-trixie AS due\n",
        encoding="utf-8",
    )

    risultato = esegui_script(
        "leggi-versione-uv.py", "--dockerfile", str(dockerfile)
    )

    assert risultato.returncode != 0
    assert risultato.stdout == ""
    assert "Riferimenti uv multipli e ambigui" in risultato.stderr
    assert "1, 2" in risultato.stderr


def _carica_yaml(percorso: pathlib.Path) -> dict[str, typing.Any]:
    """Carica il workflow mantenendo stringhe anche per la chiave `on`."""
    contenuto = percorso.read_text(encoding="utf-8")
    risultato = yaml.load(contenuto, Loader=yaml.BaseLoader)
    assert isinstance(risultato, dict)
    return risultato


def _verifica_job_versione_uv(steps: list[dict[str, typing.Any]]) -> None:
    """Verifica ordine, output dinamico e controllo della versione.

    Conferma anche la versione installata.
    """
    indice_python = next(
        indice
        for indice, step in enumerate(steps)
        if step.get("name") == "Installa Python"
    )
    indice_estrazione = next(
        indice
        for indice, step in enumerate(steps)
        if step.get("id") == "versione-uv"
    )
    indice_installazione = next(
        indice
        for indice, step in enumerate(steps)
        if step.get("id") == "installa-uv"
    )
    indice_verifica = next(
        indice
        for indice, step in enumerate(steps)
        if step.get("name") == "Verifica la versione uv installata"
    )
    assert indice_python < indice_estrazione < indice_installazione
    assert indice_installazione < indice_verifica

    estrazione = steps[indice_estrazione]
    assert "skills/mersenne-backend/leggi-versione-uv.py" in estrazione.get(
        "run", ""
    )
    assert "|| exit $?" in estrazione.get("run", "")
    assert '>> "$GITHUB_OUTPUT"' in estrazione.get("run", "")

    installazione = steps[indice_installazione]
    assert installazione.get("uses", "").startswith("astral-sh/setup-uv@")
    assert installazione.get("with", {}).get("version") == (
        "${{ steps.versione-uv.outputs.versione }}"
    )

    verifica = steps[indice_verifica]
    assert verifica.get("env", {}).get("VERSIONE_ATTESA") == (
        "${{ steps.versione-uv.outputs.versione }}"
    )
    assert verifica.get("env", {}).get("VERSIONE_INSTALLATA") == (
        "${{ steps.installa-uv.outputs.uv-version }}"
    )
    comando_verifica = verifica.get("run", "")
    assert 'test "$VERSIONE_ATTESA" = "$VERSIONE_INSTALLATA"' in (
        comando_verifica
    )
    assert 'output_uv="$(uv --version)" || exit $?' in comando_verifica
    assert '"uv $VERSIONE_ATTESA ("*")"' in comando_verifica
    assert "*[!A-Za-z0-9._-]*" in comando_verifica


def test_i_tre_job_installano_uv_dalla_stessa_immagine(
    radice_repository: pathlib.Path,
) -> None:
    """I tre job leggono il Dockerfile prima di setup-uv.

    Nessun job fissa una versione di uv separata.
    """
    workflow_precommit = _carica_yaml(
        radice_repository / ".github/workflows/pre-commit.yml"
    )
    workflow_backend = _carica_yaml(
        radice_repository / ".github/workflows/backend.yml"
    )
    job_precommit = workflow_precommit["jobs"]["prek"]
    _verifica_job_versione_uv(job_precommit["steps"])

    jobs_backend = workflow_backend["jobs"]
    for nome in ("test-sqlite", "test-postgres-redis"):
        _verifica_job_versione_uv(jobs_backend[nome]["steps"])

    riferimenti_setup = [
        step
        for workflow in (workflow_precommit, workflow_backend)
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
        if step.get("uses", "").startswith("astral-sh/setup-uv@")
    ]
    assert len(riferimenti_setup) == 3
    assert all(
        step.get("with", {}).get("version")
        == "${{ steps.versione-uv.outputs.versione }}"
        for step in riferimenti_setup
    )


@pytest.mark.parametrize(
    (
        "versione_attesa",
        "versione_action",
        "output_uv",
        "exit_uv",
        "esito_atteso",
        "uv_deve_essere_eseguito",
    ),
    [
        ("0.13.13", "0.13.13", "uv 0.13.13", 0, True, True),
        (
            "0.13.13",
            "0.13.13",
            "uv 0.13.13 (x86_64-unknown-linux-musl)",
            0,
            True,
            True,
        ),
        (
            "0.14.0",
            "0.14.0",
            "uv 0.14.0 (x86_64-unknown-linux-gnu)",
            0,
            True,
            True,
        ),
        ("0.14.0", "0.14.0", "uv 0.13.13", 0, False, True),
        ("0.14.0", "0.14.0", "uv 0.14.0rc1", 0, False, True),
        ("0.14.0", "0.14.0", "uv 0.14.0.dev1", 0, False, True),
        ("0.14.0", "0.14.0", "", 0, False, True),
        ("0.14.0", "0.14.0", "versione non interpretabile", 0, False, True),
        ("0.14.0", "0.14.0", "uv 0.14.0", 17, False, True),
        ("0.14.0", "0.13.13", "uv 0.14.0", 0, False, False),
    ],
)
def test_blocchi_workflow_confrontano_la_versione_uv_effettiva(
    versione_attesa: str,
    versione_action: str,
    output_uv: str,
    exit_uv: int,
    esito_atteso: bool,
    uv_deve_essere_eseguito: bool,
    radice_repository: pathlib.Path,
    tmp_path: pathlib.Path,
) -> None:
    """Esegue i controlli shell originali dei tre job con uno shim isolato."""
    workflow_precommit = _carica_yaml(
        radice_repository / ".github/workflows/pre-commit.yml"
    )
    workflow_backend = _carica_yaml(
        radice_repository / ".github/workflows/backend.yml"
    )
    blocchi = [
        workflow_precommit["jobs"]["prek"]["steps"],
        workflow_backend["jobs"]["test-sqlite"]["steps"],
        workflow_backend["jobs"]["test-postgres-redis"]["steps"],
    ]
    directory_shim = tmp_path / "bin"
    directory_shim.mkdir()
    shim = directory_shim / "uv"
    marker = tmp_path / "uv-eseguito.txt"
    shim.write_text(
        "#!/bin/sh\n"
        ': > "$UV_MARKER"\n'
        "printf '%s' \"$UV_OUTPUT\"\n"
        'exit "$UV_EXIT"\n',
        encoding="utf-8",
    )
    shim.chmod(0o755)
    ambiente = os.environ.copy()
    ambiente.update(
        {
            "PATH": f"{directory_shim}{os.pathsep}{ambiente['PATH']}",
            "VERSIONE_ATTESA": versione_attesa,
            "VERSIONE_INSTALLATA": versione_action,
            "UV_OUTPUT": output_uv,
            "UV_EXIT": str(exit_uv),
            "UV_MARKER": str(marker),
        }
    )
    for passi in blocchi:
        controllo = next(
            passo["run"]
            for passo in passi
            if passo.get("name") == "Verifica la versione uv installata"
        )
        risultato = subprocess.run(
            [
                "bash",
                "--noprofile",
                "--norc",
                "-e",
                "-o",
                "pipefail",
                "-c",
                controllo,
            ],
            check=False,
            capture_output=True,
            cwd=radice_repository,
            env=ambiente,
            text=True,
        )
        assert (risultato.returncode == 0) is esito_atteso, (
            risultato.stdout,
            risultato.stderr,
            risultato.returncode,
        )
        assert marker.exists() is uv_deve_essere_eseguito
        marker.unlink(missing_ok=True)
