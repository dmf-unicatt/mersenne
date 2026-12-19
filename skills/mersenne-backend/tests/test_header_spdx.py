# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Testa l'entry SPDX e il perimetro dei file tracciati da Git."""

import os
import subprocess
import typing

import pytest

if typing.TYPE_CHECKING:
    import collections.abc
    import pathlib


def crea_repository(radice: pathlib.Path) -> pathlib.Path:
    """Inizializza un repository sintetico per il controllo reale."""
    radice.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=radice, check=True)
    return radice


def aggiungi(radice: pathlib.Path, *nomi: str) -> None:
    """Aggiunge i percorsi sintetici all'indice Git."""
    subprocess.run(["git", "add", "--", *nomi], cwd=radice, check=True)


def esegui_spdx(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    radice: pathlib.Path,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Invoca l'entrypoint SPDX reale sul repository sintetico."""
    return esegui_script(
        "verifica-header-spdx.py", "--repository-root", str(radice), env=env
    )


def test_header_alla_settima_riga_ed_estensione_toml_controllata(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Accetta l'header alla riga sette e il TOML con intestazione."""
    radice = crea_repository(tmp_path / "repo")
    righe = ("uno", "due", "tre", "quattro", "cinque", "sei")
    (radice / "valido.txt").write_text(
        "\n".join((*righe, "# SPDX-License-Identifier: MIT", "")),
        encoding="utf-8",
    )
    (radice / "config.toml").write_text(
        "# SPDX-License-Identifier: MIT\n", encoding="utf-8"
    )
    aggiungi(radice, "valido.txt", "config.toml")

    risultato = esegui_spdx(esegui_script, radice)

    assert risultato.returncode == 0, risultato.stderr
    assert "controllati=2" in risultato.stdout
    assert "esclusi=0" in risultato.stdout
    assert "mancanti=0" in risultato.stdout


def test_header_mancante_e_oltre_la_settima_riga(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Rifiuta un header assente o posizionato dopo il limite dichiarato."""
    radice = crea_repository(tmp_path / "repo")
    (radice / "manca.txt").write_text("senza header\n", encoding="utf-8")
    (radice / "tardi.txt").write_text(
        "uno\ndue\ntre\nquattro\ncinque\nsei\nsette\n"
        "# SPDX-License-Identifier: MIT\n",
        encoding="utf-8",
    )
    aggiungi(radice, "manca.txt", "tardi.txt")

    risultato = esegui_spdx(esegui_script, radice)

    assert risultato.returncode == 1
    assert "SPDX mancante: 'manca.txt'" in risultato.stdout
    assert "SPDX mancante: 'tardi.txt'" in risultato.stdout
    assert "mancanti=2" in risultato.stdout


def test_uv_lock_escluso_esattamente(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Mantiene l'esclusione puntuale per il lock rigenerato da uv."""
    radice = crea_repository(tmp_path / "repo")
    (radice / "uv.lock").write_text("lock\n", encoding="utf-8")
    aggiungi(radice, "uv.lock")

    risultato = esegui_spdx(esegui_script, radice)

    assert risultato.returncode == 0, risultato.stderr
    assert "controllati=0" in risultato.stdout
    assert "esclusi=1" in risultato.stdout


def test_header_yaml_con_document_start_accettato(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Accetta l'intestazione SPDX completa di un file YAML."""
    radice = crea_repository(tmp_path / "repo")
    (radice / "config.yml").write_text(
        "# Copyright (C) 2026 degli autori di mersenne\n"
        "#\n"
        "# Questo file fa parte di mersenne.\n"
        "#\n"
        "# SPDX-License-Identifier: MIT\n"
        "---\n"
        "version: 1\n",
        encoding="utf-8",
    )
    aggiungi(radice, "config.yml")

    risultato = esegui_spdx(esegui_script, radice)

    assert risultato.returncode == 0, risultato.stderr
    assert "controllati=1" in risultato.stdout
    assert "mancanti=0" in risultato.stdout


def test_esclusioni_puntuali_e_formati_di_configurazione_controllati(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Esclude solo eccezioni motivate, non intere estensioni."""
    radice = crea_repository(tmp_path / "repo")
    esclusi = (
        "uv.lock",
        "backend/src/mersenne_backend/py.typed",
        "AUTHORS",
        "LICENSE",
        "backend/tests/storici/data/storico.journal",
        "backend/tests/storici/data/storico.extended_journal",
        "backend/tests/storici/data/2024/gara.arricchito.json",
    )
    for nome in esclusi:
        percorso = radice / nome
        percorso.parent.mkdir(parents=True, exist_ok=True)
        percorso.write_text(
            "contenuto sintetico senza header\n", encoding="utf-8"
        )
    controllati = (
        ".dockerignore",
        ".env",
        ".gitignore",
        "dipendenze.lock",
        "config.toml",
        "config.typed",
        "config.yml",
        "config.yaml",
        "backend/tests/storici/data/2024/gara.json",
        "backend/tests/storici/data/esempi/gara.arricchito.json",
    )
    for nome in controllati:
        percorso = radice / nome
        percorso.parent.mkdir(parents=True, exist_ok=True)
        percorso.write_text("senza header\n", encoding="utf-8")
    aggiungi(radice, *esclusi, *controllati)

    risultato = esegui_spdx(esegui_script, radice)

    assert risultato.returncode == 1
    assert "controllati=10" in risultato.stdout
    assert "esclusi=7" in risultato.stdout
    for nome in controllati:
        assert f"SPDX mancante: {nome!r}" in risultato.stdout
    for nome in esclusi:
        assert f"SPDX mancante: {nome!r}" not in risultato.stdout


def test_nomi_con_newline(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Enumera senza ambiguità i percorsi Git con newline."""
    radice = crea_repository(tmp_path / "repo")
    nome = "file\ncon newline.txt"
    (radice / nome).write_text("senza header\n", encoding="utf-8")
    aggiungi(radice, nome)

    risultato = esegui_spdx(esegui_script, radice)

    assert risultato.returncode == 1
    assert repr(nome) in risultato.stdout


def test_file_rimossi_e_link_non_regolari(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Distingue assenti e non regolari senza saltare i file regolari."""
    radice = crea_repository(tmp_path / "repo")
    (radice / "target.txt").write_text(
        "# SPDX-License-Identifier: MIT\n", encoding="utf-8"
    )
    (radice / "directory-target").mkdir()
    (radice / "alias.txt").symlink_to("target.txt")
    (radice / "directory-link").symlink_to("directory-target")
    (radice / "dangling.txt").symlink_to("manca.txt")
    (radice / "cancellato.txt").write_text("temporaneo\n", encoding="utf-8")
    aggiungi(
        radice,
        "target.txt",
        "alias.txt",
        "directory-link",
        "dangling.txt",
        "cancellato.txt",
    )
    (radice / "cancellato.txt").unlink()

    risultato = esegui_spdx(esegui_script, radice)

    assert risultato.returncode == 0, risultato.stderr
    assert "controllati=2" in risultato.stdout
    assert "assenti=2" in risultato.stdout
    assert "non_regolari=1" in risultato.stdout


def test_errore_git_senza_repository(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Propaga il fallimento di Git se la radice non è un repository."""
    risultato = esegui_spdx(esegui_script, tmp_path)
    assert risultato.returncode != 0
    assert "Errore Git ls-files" in risultato.stderr
    assert "not a git repository" in risultato.stderr


def test_errore_git_con_exit_nonzero_iniettato(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Propaga anche un exit code Git simulato diverso da zero."""
    radice = crea_repository(tmp_path / "repo")
    directory_bin = tmp_path / "bin"
    directory_bin.mkdir()
    git_falso = directory_bin / "git"
    git_falso.write_text(
        "#!/bin/sh\necho 'errore Git simulato' >&2\nexit 23\n", encoding="utf-8"
    )
    git_falso.chmod(0o755)
    ambiente = os.environ.copy()
    ambiente["PATH"] = f"{directory_bin}{os.pathsep}{ambiente['PATH']}"

    risultato = esegui_spdx(esegui_script, radice, ambiente)

    assert risultato.returncode != 0
    assert "exit 23" in risultato.stderr
    assert "errore Git simulato" in risultato.stderr


def test_errore_operativo_di_lettura(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Propaga PermissionError simulato senza dipendere dai permessi utente."""
    radice = crea_repository(tmp_path / "repo")
    file = radice / "leggibile.txt"
    file.write_text("# SPDX-License-Identifier: MIT\n", encoding="utf-8")
    aggiungi(radice, "leggibile.txt")
    fault = tmp_path / "fault"
    fault.mkdir()
    (fault / "sitecustomize.py").write_text(
        "import io, os\n"
        "_apri = io.open\n"
        "def _apri_con_errore(file, *args, **kwargs):\n"
        "    valido = isinstance(file, (str, bytes, os.PathLike))\n"
        "    percorso = os.path.abspath(os.fspath(file)) if valido else None\n"
        "    if percorso == os.environ['SPDX_FAULT_READ']:\n"
        "        raise PermissionError('errore di lettura simulato')\n"
        "    return _apri(file, *args, **kwargs)\n"
        "io.open = _apri_con_errore\n",
        encoding="utf-8",
    )
    ambiente = os.environ.copy()
    ambiente["PYTHONPATH"] = str(fault)
    ambiente["SPDX_FAULT_READ"] = str(file)

    risultato = esegui_spdx(esegui_script, radice, ambiente)

    assert risultato.returncode != 0
    assert "Errore lettura" in risultato.stderr
    assert "errore di lettura simulato" in risultato.stderr


@pytest.mark.parametrize(
    "tipo", ["symlink-directory", "symlink-regolare", "symlink-dangling"]
)
def test_path_non_regolari_sono_contati_senza_errori(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
    tipo: str,
) -> None:
    """Verifica il trattamento previsto delle tre forme non regolari."""
    radice = crea_repository(tmp_path / "repo")
    if tipo == "symlink-directory":
        (radice / "target").mkdir()
        (radice / "oggetto").symlink_to("target")
    elif tipo == "symlink-regolare":
        (radice / "target").write_text(
            "# SPDX-License-Identifier: MIT\n", encoding="utf-8"
        )
        (radice / "oggetto").symlink_to("target")
    else:
        (radice / "oggetto").symlink_to("non-esistente")
    aggiungi(radice, "oggetto")

    risultato = esegui_spdx(esegui_script, radice)

    assert risultato.returncode == 0
    if tipo == "symlink-directory":
        assert "non_regolari=1" in risultato.stdout
    elif tipo == "symlink-regolare":
        assert "controllati=1" in risultato.stdout
    else:
        assert "assenti=1" in risultato.stdout
