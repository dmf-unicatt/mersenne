# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Installa e gestisce dispatcher locali per l'ambiente uv di mersenne."""

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import pathlib
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import types
import typing

HOOKS = (
    "applypatch-msg",
    "pre-applypatch",
    "post-applypatch",
    "pre-commit",
    "prepare-commit-msg",
    "commit-msg",
    "post-commit",
    "pre-rebase",
    "post-checkout",
    "post-merge",
    "post-index-change",
    "pre-push",
    "pre-receive",
    "update",
    "proc-receive",
    "post-receive",
    "post-update",
    "reference-transaction",
    "push-to-checkout",
    "pre-auto-gc",
    "post-rewrite",
    "sendemail-validate",
    "fsmonitor-watchman",
    "p4-changelist",
    "p4-prepare-changelist",
    "p4-post-changelist",
    "p4-pre-submit",
)
HOOKS_SINCRONIZZAZIONE = frozenset(
    {"post-checkout", "post-commit", "post-merge", "post-rewrite"}
)
CHIAVE_HOOK_PATH = "core.hooksPath"
CHIAVE_PROFILO = "mersenne-uv-profile.json"
CHIAVE_UV_PATH = "mersenne-uv-uv"
NOME_GESTORE = "gestisci-hook-uv.py"
NOME_DIRECTORY = "mersenne-uv"
NOME_STATO = "installazione.json"


def scrivi_stdout(testo: str) -> None:
    """Scrive una riga CLI senza output di debug implicito."""
    sys.stdout.write(f"{testo}\n")


def scrivi_stderr(testo: str) -> None:
    """Scrive una riga diagnostica CLI."""
    sys.stderr.write(f"{testo}\n")


def ambiente_git_pulito() -> dict[str, str]:
    """Evita che i comandi Git interni ereditino il contesto di un hook."""
    ambiente = os.environ.copy()
    for chiave in (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_PREFIX",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_QUARANTINE_PATH",
        "GIT_SHALLOW_FILE",
    ):
        ambiente.pop(chiave, None)
    return ambiente


def esegui_git(
    directory: pathlib.Path, *argomenti: str, consenti_assenza: bool = False
) -> subprocess.CompletedProcess[str]:
    """Esegue Git senza shell e conserva stderr per la diagnosi."""
    risultato = subprocess.run(
        ["git", *argomenti],
        cwd=directory,
        env=ambiente_git_pulito(),
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if risultato.returncode and not consenti_assenza:
        dettaglio = risultato.stderr.strip() or risultato.stdout.strip()
        raise RuntimeError(
            f"git {' '.join(argomenti)} exit "
            f"{risultato.returncode}: {dettaglio}"
        )
    return risultato


def output_git(directory: pathlib.Path, *argomenti: str) -> str:
    """Restituisce stdout di Git dopo averne controllato il codice di uscita."""
    return esegui_git(directory, *argomenti).stdout.strip()


def contesto_repository(
    directory: pathlib.Path,
) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path]:
    """Restituisce radice del worktree, gitdir e gitdir comune assoluti."""
    directory = directory.resolve()
    radice = pathlib.Path(output_git(directory, "rev-parse", "--show-toplevel"))
    gitdir = pathlib.Path(
        output_git(directory, "rev-parse", "--absolute-git-dir")
    )
    comune = pathlib.Path(
        output_git(
            directory, "rev-parse", "--path-format=absolute", "--git-common-dir"
        )
    )
    return radice.resolve(), gitdir.resolve(), comune.resolve()


def valori_configurazione_locale(
    radice: pathlib.Path, chiave: str
) -> list[str]:
    """Legge tutti i valori locali nell'ordine effettivo."""
    risultato = esegui_git(
        radice, "config", "--local", "--get-all", chiave, consenti_assenza=True
    )
    if risultato.returncode == 1:
        return []
    if risultato.returncode != 0:
        raise RuntimeError(
            f"lettura della configurazione locale {chiave}: "
            f"exit {risultato.returncode}: {risultato.stderr.strip()}"
        )
    return risultato.stdout.splitlines()


def percorso_hook_effettivo(radice: pathlib.Path) -> pathlib.Path:
    """Calcola il percorso effettivo prima dell'installazione."""
    risultato = esegui_git(
        radice,
        "config",
        "--path",
        "--get",
        CHIAVE_HOOK_PATH,
        consenti_assenza=True,
    )
    if risultato.returncode == 1:
        predefinito = pathlib.Path(
            output_git(radice, "rev-parse", "--git-path", "hooks")
        )
        if not predefinito.is_absolute():
            predefinito = radice / predefinito
        return predefinito.resolve()
    if risultato.returncode != 0:
        raise RuntimeError(
            f"lettura di {CHIAVE_HOOK_PATH}: exit {risultato.returncode}: "
            f"{risultato.stderr.strip()}"
        )
    valore = pathlib.Path(risultato.stdout.strip()).expanduser()
    if not valore.is_absolute():
        valore = radice / valore
    return valore.resolve()


def percorso_managed(comune: pathlib.Path) -> pathlib.Path:
    """Individua la directory stabile di dispatcher e wrapper."""
    return comune / NOME_DIRECTORY


def percorso_profilo(gitdir: pathlib.Path) -> pathlib.Path:
    """Individua il profilo specifico del worktree."""
    return gitdir / CHIAVE_PROFILO


def scrivi_atomico(
    percorso: pathlib.Path, contenuto: bytes, modalita: int
) -> None:
    """Sostituisce un file nella stessa directory con rename atomico."""
    percorso.parent.mkdir(parents=True, exist_ok=True)
    descrittore, nome_temporaneo = tempfile.mkstemp(
        prefix=f".{percorso.name}.", suffix=".tmp", dir=percorso.parent
    )
    temporaneo = pathlib.Path(nome_temporaneo)
    try:
        os.fchmod(descrittore, modalita)
        with os.fdopen(descrittore, "wb") as file_temporaneo:
            file_temporaneo.write(contenuto)
            file_temporaneo.flush()
            os.fsync(file_temporaneo.fileno())
        temporaneo.replace(percorso)
    except BaseException:
        temporaneo.unlink(missing_ok=True)
        raise


def esiste_percorso(percorso: pathlib.Path) -> bool:
    """Riconosce anche symlink interrotti come collisioni esistenti."""
    return percorso.exists() or percorso.is_symlink()


def scrivi_esclusivo(
    percorso: pathlib.Path, contenuto: bytes, modalita: int
) -> None:
    """Crea un file senza seguire o sostituire file e symlink preesistenti."""
    descrittore = os.open(
        percorso,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
        modalita,
    )
    with os.fdopen(descrittore, "wb") as file_nuovo:
        file_nuovo.write(contenuto)
        file_nuovo.flush()
        os.fsync(file_nuovo.fileno())


def serializza_json(valore: dict[str, object]) -> bytes:
    """Serializza JSON stabile e leggibile."""
    return (json.dumps(valore, ensure_ascii=False, indent=2) + "\n").encode(
        "utf-8"
    )


def profilo_da_argomenti(
    radice: pathlib.Path, argomenti: argparse.Namespace
) -> dict[str, object]:
    """Costruisce il profilo esplicito del worktree."""
    venv = pathlib.Path(argomenti.venv).expanduser()
    if not venv.is_absolute():
        venv = radice / venv
    venv = venv.absolute()
    python = pathlib.Path(argomenti.python).expanduser()
    if not python.is_absolute():
        python = radice / python
    python = python.absolute()
    uv = argomenti.uv or shutil.which("uv") or ""
    if uv:
        uv_path = pathlib.Path(uv).expanduser()
        if not uv_path.is_absolute():
            trovato = shutil.which(str(uv_path))
            if trovato is None:
                raise RuntimeError(f"uv non individuato: {uv}")
            uv_path = pathlib.Path(trovato)
        uv = str(uv_path.absolute())
    interprete_controllo = pathlib.Path(
        getattr(sys, "_base_executable", sys.executable)
    ).absolute()
    progetto = pathlib.Path(argomenti.project)
    if progetto.is_absolute() or ".." in progetto.parts:
        raise RuntimeError(
            "--project deve essere un percorso relativo interno al repository"
        )
    directory_progetto = radice / progetto
    if not (directory_progetto / "pyproject.toml").is_file():
        raise RuntimeError(f"pyproject.toml assente: {directory_progetto}")
    if not (radice / "uv.lock").is_file():
        raise RuntimeError(f"uv.lock assente nella radice: {radice}")
    gruppi = argomenti.group if argomenti.group is not None else ["dev"]
    extras = argomenti.extra if argomenti.extra is not None else []
    if any(not valore or "\n" in valore for valore in [*gruppi, *extras]):
        raise RuntimeError(
            "gruppi ed extras devono essere nomi non vuoti su una sola riga"
        )
    return {
        "project_root": str(radice),
        "project_relative": progetto.as_posix(),
        "venv": str(venv),
        "python": str(python),
        "control_python": str(interprete_controllo),
        "uv": uv,
        "groups": gruppi,
        "extras": extras,
        "inputs": [
            "uv.lock",
            "pyproject.toml",
            "uv.toml",
            f"{progetto.as_posix()}/pyproject.toml",
            f"{progetto.as_posix()}/uv.toml",
        ],
        "owner": "mersenne",
        "version": 1,
    }


def contenuto_wrapper(
    hook: str,
    delegate: pathlib.Path,
    directory_managed: pathlib.Path,
    interprete_controllo: pathlib.Path | None = None,
) -> str:
    """Genera uno shim POSIX che conserva delegate, argomenti e stdin."""
    delegato = shlex.quote(str(delegate))
    dispatcher = shlex.quote(str(directory_managed / NOME_GESTORE))
    bootstrap = shlex.quote(
        str(
            interprete_controllo
            or pathlib.Path(getattr(sys, "_base_executable", sys.executable))
        )
    )
    return f"""#!/bin/sh
# SPDX-License-Identifier: MIT
GITDIR=$(git rev-parse --absolute-git-dir 2>/dev/null) || exit 1
COMUNE=$(git rev-parse --path-format=absolute \
    --git-common-dir 2>/dev/null) || exit 1
SCOPE="$COMUNE|{hook}"
SCOPES="
${{MERSENNE_UV_HOOK_SCOPES:-}}
"
case "$SCOPES" in
    *"
$SCOPE
"*) exit 0 ;;
esac
if [ -n "${{MERSENNE_UV_HOOK_SCOPES:-}}" ]; then
    export MERSENNE_UV_HOOK_SCOPES="${{MERSENNE_UV_HOOK_SCOPES}}
$SCOPE"
else
    export MERSENNE_UV_HOOK_SCOPES="$SCOPE"
fi
DELEGATE={delegato}
ESITO_DELEGATO=0
REWRITE_FILE=
FILE_UV="$GITDIR/{CHIAVE_UV_PATH}"
if [ {shlex.quote(hook)} = "post-rewrite" ]; then
    umask 077
    REWRITE_FILE=$(mktemp \
        "${{TMPDIR:-/tmp}}/mersenne-uv-rewrite.XXXXXX") || exit 1
    trap 'rm -f "$REWRITE_FILE"' EXIT HUP INT TERM
    cat > "$REWRITE_FILE" || exit 1
    if [ -x "$DELEGATE" ]; then
        "$DELEGATE" "$@" < "$REWRITE_FILE"
        ESITO_DELEGATO=$?
    fi
elif [ -x "$DELEGATE" ]; then
    "$DELEGATE" "$@"
    ESITO_DELEGATO=$?
fi
case {shlex.quote(hook)} in
    post-checkout|post-commit|post-merge|post-rewrite)
        GITDIR=$(git rev-parse --absolute-git-dir 2>/dev/null) || \
            exit "$ESITO_DELEGATO"
        FILE_VENV="$GITDIR/mersenne-uv-venv"
        FILE_PYTHON="$GITDIR/mersenne-uv-python"
        if [ ! -f "$GITDIR/{CHIAVE_PROFILO}" ]; then
            exit "$ESITO_DELEGATO"
        fi
        if [ ! -r "$FILE_VENV" ] || [ ! -r "$FILE_PYTHON" ] || \
            [ ! -r "$FILE_UV" ]; then
            printf '%s\n' \
                'MERSENNE_UV_ERROR profilo installato incompleto' >&2
            exit 1
        fi
        IFS= read -r VENV < "$FILE_VENV" || VENV=
        IFS= read -r PYTHON < "$FILE_PYTHON" || PYTHON=
        if [ ! -d "$VENV" ]; then
            printf '%s\n' 'MERSENNE_UV_SKIPPED venv locale assente' >&2
            exit "$ESITO_DELEGATO"
        fi
        IFS= read -r UV < "$FILE_UV" || UV=
        if [ -z "$UV" ] || [ ! -x "$UV" ]; then
            UV=$(command -v uv 2>/dev/null) || UV=
        fi
        if [ -z "$UV" ] || [ ! -x "$UV" ]; then
            printf '%s\n' 'MERSENNE_UV_SKIPPED uv non disponibile' >&2
            exit "$ESITO_DELEGATO"
        fi
        if [ ! -x {bootstrap} ]; then
            printf '%s\n' \
                'MERSENNE_UV_ERROR interprete di controllo assente' >&2
            exit 1
        fi
        REWRITE_KIND=
        if [ {shlex.quote(hook)} = "post-rewrite" ]; then
            REWRITE_KIND=${{1:-}}
        fi
        {bootstrap} {dispatcher} dispatch --hook {shlex.quote(hook)} \
            --delegate-exit "$ESITO_DELEGATO" --rewrite-kind "$REWRITE_KIND" \
            --rewrite-file "$REWRITE_FILE" --hook-args "$@"
        exit $?
        ;;
    *)
        exit "$ESITO_DELEGATO"
        ;;
esac
"""


def percorso_hook_path_locale(radice: pathlib.Path) -> pathlib.Path | None:
    """Restituisce il valore locale corrente, se presente."""
    valori = valori_configurazione_locale(radice, CHIAVE_HOOK_PATH)
    if not valori:
        return None
    valore = pathlib.Path(valori[-1]).expanduser()
    if not valore.is_absolute():
        valore = radice / valore
    return valore.resolve()


def verifica_configurazione_worktree(radice: pathlib.Path) -> None:
    """Rifiuta un core.hooksPath specifico del worktree non componibile."""
    abilitata = esegui_git(
        radice,
        "config",
        "--local",
        "--get",
        "extensions.worktreeConfig",
        consenti_assenza=True,
    )
    if abilitata.returncode == 0 and abilitata.stdout.strip().lower() in {
        "true",
        "yes",
        "on",
        "1",
    }:
        specifica = esegui_git(
            radice,
            "config",
            "--worktree",
            "--get-all",
            CHIAVE_HOOK_PATH,
            consenti_assenza=True,
        )
        if specifica.returncode == 0:
            raise RuntimeError(
                "core.hooksPath worktree-specifico preesistente; "
                "non sovrascrivo"
            )
        if specifica.returncode != 1:
            raise RuntimeError(
                "lettura core.hooksPath worktree-specifico: "
                f"exit {specifica.returncode}: {specifica.stderr.strip()}"
            )


@contextlib.contextmanager
def blocco_directory(comune: pathlib.Path) -> typing.Generator[None]:
    """Serializza installazioni e rimozioni tramite lock sulla directory Git."""
    descrittore = os.open(comune, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        fcntl.flock(descrittore, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(descrittore, fcntl.LOCK_UN)
        os.close(descrittore)


@contextlib.contextmanager
def blocco_profilo(percorso: pathlib.Path) -> typing.Generator[typing.BinaryIO]:
    """Serializza sync e rimozione sul file stabile del worktree."""
    file_profilo = percorso.open("r+b")
    try:
        fcntl.flock(file_profilo.fileno(), fcntl.LOCK_EX)
        try:
            stato = percorso.stat()
            descrittore = os.fstat(file_profilo.fileno())
            if (stato.st_dev, stato.st_ino) != (
                descrittore.st_dev,
                descrittore.st_ino,
            ):
                raise RuntimeError(
                    "il profilo è stato sostituito durante "
                    "l'acquisizione del lock"
                )
        except FileNotFoundError as errore:
            raise RuntimeError(
                "profilo rimosso durante l'acquisizione del lock"
            ) from errore
        yield file_profilo
    finally:
        fcntl.flock(file_profilo.fileno(), fcntl.LOCK_UN)
        file_profilo.close()


def crea_directory_managed(
    directory: pathlib.Path,
    delegate: pathlib.Path,
    locale_precedente: list[str],
    radice_script: pathlib.Path,
) -> None:
    """Costruisce una directory temporanea e la pubblica con rename atomico."""
    if esiste_percorso(directory):
        raise RuntimeError(f"collisione con directory esistente: {directory}")
    stage = pathlib.Path(
        tempfile.mkdtemp(prefix=".mersenne-uv-install-", dir=directory.parent)
    )
    try:
        stage.chmod(0o700)
        hooks = stage / "hooks"
        hooks.mkdir(mode=0o700)
        contenuto_gestore = radice_script.read_bytes()
        interprete_controllo = pathlib.Path(
            getattr(sys, "_base_executable", sys.executable)
        ).absolute()
        scrivi_esclusivo(stage / NOME_GESTORE, contenuto_gestore, 0o600)
        stato: dict[str, object] = {
            "owner": "mersenne",
            "version": 1,
            "hooks_path": str(directory / "hooks"),
            "delegate_hooks_path": str(delegate),
            "original_local_hooks_path": locale_precedente,
            "dispatcher_sha256": hashlib.sha256(contenuto_gestore).hexdigest(),
            "control_python": str(interprete_controllo),
            "install_pending": True,
        }
        scrivi_esclusivo(stage / NOME_STATO, serializza_json(stato), 0o600)
        for hook in HOOKS:
            scrivi_esclusivo(
                hooks / hook,
                contenuto_wrapper(
                    hook, delegate / hook, directory, interprete_controllo
                ).encode("utf-8"),
                0o755,
            )
        stage.rename(directory)
    except BaseException:
        # Rimuove soltanto la directory temporanea di questo tentativo.
        shutil.rmtree(stage, ignore_errors=True)
        raise


def carica_stato(directory: pathlib.Path) -> dict[str, object]:
    """Carica soltanto lo stato con marcatore di proprietà riconosciuto."""
    percorso = directory / NOME_STATO
    if percorso.is_symlink() or not percorso.is_file():
        raise RuntimeError(f"stato del dispatcher assente: {percorso}")
    valore = json.loads(percorso.read_text(encoding="utf-8"))
    if (
        not isinstance(valore, dict)
        or valore.get("owner") != "mersenne"
        or type(valore.get("version")) is not int
        or valore["version"] != 1
    ):
        raise RuntimeError(
            "directory hook preesistente non appartenente a mersenne"
        )
    control = valore.get("control_python")
    if not isinstance(control, str) or not pathlib.Path(control).is_absolute():
        raise RuntimeError("interprete di controllo non valido nello stato")
    if not isinstance(valore.get("install_pending"), bool):
        raise RuntimeError("stato transazionale del dispatcher non valido")
    hooks_path = valore.get("hooks_path")
    delegate = valore.get("delegate_hooks_path")
    precedente = valore.get("original_local_hooks_path")
    if (
        not isinstance(hooks_path, str)
        or not pathlib.Path(hooks_path).is_absolute()
        or not isinstance(delegate, str)
        or not pathlib.Path(delegate).is_absolute()
        or not isinstance(precedente, list)
        or not all(isinstance(elemento, str) for elemento in precedente)
    ):
        raise RuntimeError(
            "configurazione di proprietà del dispatcher non valida"
        )
    return valore


def carica_profilo(
    profilo_path: pathlib.Path, radice: pathlib.Path
) -> dict[str, object]:
    """Carica un profilo non linkato e marcato come proprietà del tool."""
    if profilo_path.is_symlink() or not profilo_path.is_file():
        raise RuntimeError(f"profilo assente o non regolare: {profilo_path}")
    valore = json.loads(profilo_path.read_text(encoding="utf-8"))
    if not isinstance(valore, dict) or valore.get("owner") != "mersenne":
        raise RuntimeError("profilo del worktree non appartenente a mersenne")
    if pathlib.Path(str(valore.get("project_root", ""))).resolve() != radice:
        raise RuntimeError("profilo appartenente a un altro worktree")
    if type(valore.get("version")) is not int or valore["version"] != 1:
        raise RuntimeError("versione del profilo non supportata")
    for nome in (
        "project_root",
        "project_relative",
        "venv",
        "python",
        "control_python",
        "uv",
    ):
        if not isinstance(valore.get(nome), str):
            raise RuntimeError(f"campo profilo non valido: {nome}")
    root = pathlib.Path(typing.cast("str", valore["project_root"]))
    venv = pathlib.Path(typing.cast("str", valore["venv"]))
    python = pathlib.Path(typing.cast("str", valore["python"]))
    control_python = pathlib.Path(typing.cast("str", valore["control_python"]))
    progetto = pathlib.Path(typing.cast("str", valore["project_relative"]))
    if (
        not root.is_absolute()
        or not venv.is_absolute()
        or not python.is_absolute()
        or not control_python.is_absolute()
    ):
        raise RuntimeError("i percorsi del profilo devono essere assoluti")
    if any(
        ".." in percorso.parts
        for percorso in (root, venv, python, control_python)
    ):
        raise RuntimeError("percorso con '..' non valido nel profilo")
    if progetto.is_absolute() or ".." in progetto.parts:
        raise RuntimeError("percorso progetto non valido nel profilo")
    try:
        python.relative_to(venv)
    except ValueError as errore:
        raise RuntimeError("interprete fuori dal venv del profilo") from errore
    for nome in ("groups", "extras", "inputs", "original_local_hooks_path"):
        campo = valore.get(nome)
        if not isinstance(campo, list) or not all(
            isinstance(elemento, str) for elemento in campo
        ):
            raise RuntimeError(f"campo profilo non valido: {nome}")
    for nome in ("groups", "extras"):
        if any(not elemento or "\n" in elemento for elemento in valore[nome]):
            raise RuntimeError(f"valori non validi nel profilo: {nome}")
    for nome in typing.cast("list[str]", valore["inputs"]):
        relativo = pathlib.Path(nome)
        if relativo.is_absolute() or ".." in relativo.parts:
            raise RuntimeError("input non relativo nel profilo")
    if not isinstance(valore.get("uninstall_pending", False), bool):
        raise RuntimeError("campo profilo non valido: uninstall_pending")
    return valore


def verifica_puntatori_profilo(
    gitdir: pathlib.Path,
    profilo: dict[str, object],
    *,
    consenti_assenti: bool = False,
) -> None:
    """Rifiuta puntatori modificati esternamente prima di rimuoverli."""
    attesi = {
        "mersenne-uv-venv": str(profilo["venv"]),
        "mersenne-uv-python": str(profilo["python"]),
        CHIAVE_UV_PATH: str(profilo["uv"]),
    }
    for nome, atteso in attesi.items():
        percorso = gitdir / nome
        if percorso.is_symlink():
            raise RuntimeError(f"puntatore simbolico non autorizzato: {nome}")
        if not esiste_percorso(percorso) and consenti_assenti:
            continue
        if not percorso.is_file():
            raise RuntimeError(f"puntatore assente o non regolare: {nome}")
        if percorso.read_text(encoding="utf-8") != f"{atteso}\n":
            raise RuntimeError(f"puntatore esterno modificato: {nome}")


def scrivi_profilo(
    profilo_path: pathlib.Path, profilo: dict[str, object], gitdir: pathlib.Path
) -> None:
    """Crea puntatori e poi il profilo senza sostituire file esistenti."""
    puntatori = {
        gitdir / "mersenne-uv-venv": str(profilo["venv"]) + "\n",
        gitdir / "mersenne-uv-python": str(profilo["python"]) + "\n",
        gitdir / CHIAVE_UV_PATH: str(profilo["uv"]) + "\n",
        profilo_path: serializza_json(profilo).decode("utf-8"),
    }
    collisioni = [
        percorso for percorso in puntatori if esiste_percorso(percorso)
    ]
    if collisioni:
        elenco = ", ".join(str(percorso) for percorso in collisioni)
        raise RuntimeError(f"collisione con file preesistente: {elenco}")
    creati: list[tuple[pathlib.Path, bytes]] = []
    try:
        for percorso, contenuto in puntatori.items():
            byte = contenuto.encode("utf-8")
            scrivi_esclusivo(percorso, byte, 0o600)
            creati.append((percorso, byte))
    except BaseException:
        for percorso, byte in reversed(creati):
            if percorso.is_symlink() or not percorso.is_file():
                continue
            if percorso.read_bytes() == byte:
                percorso.unlink()
        raise


def installa(argomenti: argparse.Namespace) -> int:
    """Installa dispatcher repository-local e profilo del worktree corrente."""
    radice, gitdir, comune = contesto_repository(pathlib.Path.cwd())
    directory = percorso_managed(comune)
    hook_path = directory / "hooks"
    profilo_path = percorso_profilo(gitdir)
    profilo = profilo_da_argomenti(radice, argomenti)
    verifica_configurazione_worktree(radice)
    if argomenti.dry_run:
        with blocco_directory(comune):
            verifica_venv_non_condiviso(comune, profilo_path, profilo)
            if not esiste_percorso(directory):
                collisioni = [
                    percorso
                    for percorso in (
                        profilo_path,
                        gitdir / "mersenne-uv-venv",
                        gitdir / "mersenne-uv-python",
                        gitdir / CHIAVE_UV_PATH,
                    )
                    if esiste_percorso(percorso)
                ]
                if collisioni:
                    raise RuntimeError(
                        "collisione nel dry-run: "
                        + ", ".join(str(percorso) for percorso in collisioni)
                    )
        scrivi_stdout(f"DRY_RUN root={radice}")
        scrivi_stdout(f"DRY_RUN hooksPath={hook_path}")
        scrivi_stdout(f"DRY_RUN profile={profilo_path}")
        scrivi_stdout(f"DRY_RUN delegate={percorso_hook_effettivo(radice)}")
        return 0
    with blocco_directory(comune):
        verifica_configurazione_worktree(radice)
        # Serializzare la verifica impedisce a installazioni concorrenti di
        # creare profili distinti che condividono lo stesso venv.
        verifica_venv_non_condiviso(comune, profilo_path, profilo)
        if esiste_percorso(directory):
            if directory.is_symlink() or not directory.is_dir():
                raise RuntimeError(
                    "directory managed non regolare; non sovrascrivo"
                )
            stato = carica_stato(directory)
            verifica_directory_managed(directory, stato)
            corrente = percorso_hook_path_locale(radice)
            recupero_installazione = stato["install_pending"] is True
            originale_stato = typing.cast(
                "list[str]", stato["original_local_hooks_path"]
            )
            hook_originale = percorso_hook_path_da_valori(
                radice, originale_stato
            )
            altri_profili = [
                percorso
                for percorso in directory_profili(comune)
                if percorso != profilo_path
            ]
            if corrente != hook_path.resolve() and not (
                recupero_installazione
                and corrente == hook_originale
                and not altri_profili
            ):
                raise RuntimeError(
                    "core.hooksPath locale è cambiato; non sovrascrivo"
                )
            profilo["original_local_hooks_path"] = stato[
                "original_local_hooks_path"
            ]
            if esiste_percorso(profilo_path):
                with blocco_profilo(profilo_path):
                    precedente = carica_profilo(profilo_path, radice)
                    verifica_puntatori_profilo(gitdir, precedente)
                    candidato = dict(profilo)
                    candidato["original_local_hooks_path"] = stato[
                        "original_local_hooks_path"
                    ]
                    if precedente != candidato:
                        raise RuntimeError(
                            "profilo già installato con opzioni diverse; "
                            "disinstallare esplicitamente prima di modificarlo"
                        )
            else:
                scrivi_profilo(profilo_path, profilo, gitdir)
            if recupero_installazione:
                risultato = esegui_git(
                    radice,
                    "config",
                    "--local",
                    CHIAVE_HOOK_PATH,
                    str(hook_path),
                    consenti_assenza=False,
                )
                if risultato.returncode != 0:
                    raise RuntimeError(risultato.stderr.strip())
                stato["install_pending"] = False
                scrivi_atomico(
                    directory / NOME_STATO, serializza_json(stato), 0o600
                )
            scrivi_stdout(
                f"INSTALLATO root={radice} hooksPath={stato['hooks_path']}"
            )
            return 0
        collisioni = [
            percorso
            for percorso in (
                profilo_path,
                gitdir / "mersenne-uv-venv",
                gitdir / "mersenne-uv-python",
                gitdir / CHIAVE_UV_PATH,
            )
            if esiste_percorso(percorso)
        ]
        if collisioni:
            elenco = ", ".join(str(percorso) for percorso in collisioni)
            raise RuntimeError(f"collisione con file preesistente: {elenco}")
        locale_precedente = valori_configurazione_locale(
            radice, CHIAVE_HOOK_PATH
        )
        delegate = percorso_hook_effettivo(radice)
        crea_directory_managed(
            directory,
            delegate,
            locale_precedente,
            pathlib.Path(__file__).resolve(),
        )
        try:
            nuovo_profilo = dict(profilo)
            nuovo_profilo["original_local_hooks_path"] = locale_precedente
            scrivi_profilo(profilo_path, nuovo_profilo, gitdir)
            risultato = esegui_git(
                radice,
                "config",
                "--local",
                CHIAVE_HOOK_PATH,
                str(hook_path),
                consenti_assenza=False,
            )
            if risultato.returncode != 0:
                raise RuntimeError(risultato.stderr.strip())
            stato_installato = carica_stato(directory)
            stato_installato["install_pending"] = False
            scrivi_atomico(
                directory / NOME_STATO, serializza_json(stato_installato), 0o600
            )
        except BaseException:
            # Il rollback è limitato agli artefatti creati in questo tentativo.
            attesi = {
                gitdir / "mersenne-uv-venv": str(nuovo_profilo["venv"]) + "\n",
                gitdir / "mersenne-uv-python": str(nuovo_profilo["python"])
                + "\n",
                gitdir / CHIAVE_UV_PATH: str(nuovo_profilo["uv"]) + "\n",
            }
            for puntatore, contenuto in attesi.items():
                if (
                    puntatore.is_file()
                    and not puntatore.is_symlink()
                    and puntatore.read_text(encoding="utf-8") == contenuto
                ):
                    puntatore.unlink()
            if (
                profilo_path.is_file()
                and not profilo_path.is_symlink()
                and profilo_path.read_bytes() == serializza_json(nuovo_profilo)
            ):
                profilo_path.unlink()
            if percorso_hook_path_locale(radice) == hook_path.resolve():
                ripristina_configurazione(radice, locale_precedente)
            if esiste_percorso(directory):
                stato_creato = carica_stato(directory)
                verifica_directory_managed(directory, stato_creato)
                shutil.rmtree(directory)
            raise
    scrivi_stdout(f"INSTALLATO root={radice} hooksPath={hook_path}")
    return 0


def directory_profili(comune: pathlib.Path) -> list[pathlib.Path]:
    """Trova profili dei worktree principale e collegati."""
    directory = [comune / CHIAVE_PROFILO]
    worktrees = comune / "worktrees"
    if worktrees.is_dir():
        directory.extend(sorted(worktrees.glob(f"*/{CHIAVE_PROFILO}")))
    return [percorso for percorso in directory if esiste_percorso(percorso)]


def verifica_venv_non_condiviso(
    comune: pathlib.Path,
    profilo_corrente: pathlib.Path,
    profilo: dict[str, object],
) -> None:
    """Rifiuta due worktree che puntano allo stesso ambiente virtuale."""
    venv_corrente = pathlib.Path(str(profilo["venv"])).resolve(strict=False)
    python_corrente = pathlib.Path(os.path.normpath(str(profilo["python"])))
    for altro_path in directory_profili(comune):
        if altro_path == profilo_corrente:
            continue
        if altro_path.is_symlink() or not altro_path.is_file():
            raise RuntimeError(f"profilo worktree non regolare: {altro_path}")
        raw = json.loads(altro_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not isinstance(
            raw.get("project_root"), str
        ):
            raise RuntimeError(f"profilo worktree non valido: {altro_path}")
        altro = carica_profilo(
            altro_path, pathlib.Path(str(raw["project_root"])).resolve()
        )
        venv_altro = pathlib.Path(str(altro["venv"])).resolve(strict=False)
        python_altro = pathlib.Path(os.path.normpath(str(altro["python"])))
        if venv_corrente == venv_altro or python_corrente == python_altro:
            raise RuntimeError("venv condiviso fra worktree non consentito")


def ripristina_configurazione(
    radice: pathlib.Path, valori_originali: list[str]
) -> None:
    """Ripristina fedelmente i valori locali precedenti di core.hooksPath."""
    cancellazione = esegui_git(
        radice,
        "config",
        "--local",
        "--unset-all",
        CHIAVE_HOOK_PATH,
        consenti_assenza=True,
    )
    if cancellazione.returncode not in (0, 1, 5):
        raise RuntimeError(
            f"ripristino core.hooksPath exit {cancellazione.returncode}: "
            f"{cancellazione.stderr.strip()}"
        )
    for valore in valori_originali:
        esegui_git(
            radice, "config", "--local", "--add", CHIAVE_HOOK_PATH, valore
        )


def verifica_directory_managed(
    directory: pathlib.Path, stato: dict[str, object]
) -> None:
    """Rifiuta la rimozione se la directory contiene file non propri."""
    if directory.is_symlink() or not directory.is_dir():
        raise RuntimeError("directory managed non regolare; non rimuovo")
    if pathlib.Path(str(stato.get("hooks_path", ""))) != directory / "hooks":
        raise RuntimeError(
            "hooksPath nello stato non coincide con la directory"
        )
    delegate = pathlib.Path(str(stato["delegate_hooks_path"]))
    previsti = {NOME_STATO, NOME_GESTORE, "hooks"}
    if (directory / "hooks").is_symlink() or not (directory / "hooks").is_dir():
        raise RuntimeError("directory hooks modificata; non rimuovo")
    interprete_controllo = pathlib.Path(str(stato["control_python"]))
    for hook in HOOKS:
        relativo = pathlib.Path("hooks") / hook
        previsti.add(relativo.as_posix())
        percorso = directory / relativo
        if (
            percorso.is_symlink()
            or not percorso.is_file()
            or percorso.read_text(encoding="utf-8")
            != contenuto_wrapper(
                hook, delegate / hook, directory, interprete_controllo
            )
        ):
            raise RuntimeError(f"wrapper modificato o assente: {relativo}")
    gestore = directory / NOME_GESTORE
    digest = hashlib.sha256(gestore.read_bytes()).hexdigest()
    if digest != stato.get("dispatcher_sha256"):
        raise RuntimeError("dispatcher installato modificato; non rimuovo")
    effettivi = {
        percorso.relative_to(directory).as_posix()
        for percorso in directory.rglob("*")
    }
    if effettivi != previsti:
        raise RuntimeError(
            "directory managed contiene file estranei; non rimuovo"
        )


def disinstalla(argomenti: argparse.Namespace) -> int:
    """Rimuove soltanto profilo e file marcati come proprietà del tool."""
    radice, gitdir, comune = contesto_repository(pathlib.Path.cwd())
    directory = percorso_managed(comune)
    hook_path = directory / "hooks"
    profilo_path = percorso_profilo(gitdir)
    if not esiste_percorso(directory):
        scrivi_stdout("NON_INSTALLATO")
        return 0
    if not esiste_percorso(profilo_path):
        # Recupero esplicito dell'interruzione avvenuta dopo la rimozione
        # dell'ultimo profilo. Non elimina puntatori o file non verificati.
        with blocco_directory(comune):
            if directory_profili(comune):
                scrivi_stdout("NON_INSTALLATO altri_worktree_attivi")
                return 0
            stato_residuo = carica_stato(directory)
            verifica_directory_managed(directory, stato_residuo)
            hook_originale = percorso_hook_path_da_valori(
                radice,
                typing.cast(
                    "list[str]", stato_residuo["original_local_hooks_path"]
                ),
            )
            if percorso_hook_path_locale(radice) != hook_originale:
                raise RuntimeError(
                    "core.hooksPath non è stato ripristinato; "
                    "non completo la rimozione"
                )
            residui = [
                gitdir / "mersenne-uv-venv",
                gitdir / "mersenne-uv-python",
                gitdir / CHIAVE_UV_PATH,
            ]
            if any(esiste_percorso(percorso) for percorso in residui):
                raise RuntimeError(
                    "puntatori residui non verificati; "
                    "rimozione manuale richiesta"
                )
            if argomenti.dry_run:
                scrivi_stdout(
                    "DRY_RUN remove_directory="
                    f"{directory} recupero_installazione_parziale"
                )
                return 0
            shutil.rmtree(directory)
        scrivi_stdout("RECUPERO_COMPLETATO directory managed rimossa")
        return 0
    stato = carica_stato(directory)
    corrente = percorso_hook_path_locale(radice)
    profilo = carica_profilo(profilo_path, radice)
    pending = profilo.get("uninstall_pending") is True
    originale = typing.cast(
        "list[str]", profilo.get("original_local_hooks_path", [])
    )
    hook_originale = percorso_hook_path_da_valori(radice, originale)
    if corrente != hook_path.resolve() and not (
        pending and corrente == hook_originale
    ):
        raise RuntimeError(
            "core.hooksPath è stato modificato esternamente; non rimuovo file"
        )
    verifica_puntatori_profilo(gitdir, profilo, consenti_assenti=pending)
    if argomenti.dry_run:
        scrivi_stdout(f"DRY_RUN remove_profile={profilo_path}")
        if len(directory_profili(comune)) == 1:
            scrivi_stdout(
                "DRY_RUN restore_hooksPath="
                f"{stato['original_local_hooks_path']}"
            )
        return 0
    with blocco_directory(comune):
        with blocco_profilo(profilo_path):
            profilo = carica_profilo(profilo_path, radice)
            pending = profilo.get("uninstall_pending") is True
            originale = typing.cast(
                "list[str]", profilo.get("original_local_hooks_path", [])
            )
            hook_originale = percorso_hook_path_da_valori(radice, originale)
            corrente = percorso_hook_path_locale(radice)
            if corrente != hook_path.resolve() and not (
                pending and corrente == hook_originale
            ):
                raise RuntimeError(
                    "core.hooksPath modificato durante la disinstallazione"
                )
            verifica_puntatori_profilo(
                gitdir, profilo, consenti_assenti=pending
            )
            profili = directory_profili(comune)
            altri = [
                percorso for percorso in profili if percorso != profilo_path
            ]
            if not altri:
                verifica_directory_managed(directory, stato)
            if not pending:
                profilo["uninstall_pending"] = True
                scrivi_atomico(profilo_path, serializza_json(profilo), 0o600)
            if not altri and corrente == hook_path.resolve():
                ripristina_configurazione(radice, originale)
                if percorso_hook_path_locale(radice) != hook_originale:
                    raise RuntimeError(
                        "core.hooksPath non coincide con il valore ripristinato"
                    )
            for nome, atteso in (
                ("mersenne-uv-venv", str(profilo["venv"])),
                ("mersenne-uv-python", str(profilo["python"])),
                (CHIAVE_UV_PATH, str(profilo["uv"])),
            ):
                puntatore = gitdir / nome
                if not esiste_percorso(puntatore):
                    continue
                if puntatore.is_symlink() or not puntatore.is_file():
                    raise RuntimeError(f"puntatore non regolare: {nome}")
                if puntatore.read_text(encoding="utf-8") != f"{atteso}\n":
                    raise RuntimeError(
                        f"puntatore modificato durante uninstall: {nome}"
                    )
                puntatore.unlink()
            profilo_path.unlink()
            if altri:
                scrivi_stdout(f"PROFILO_RIMOSSO altri_worktree={len(altri)}")
                return 0
            shutil.rmtree(directory)
    scrivi_stdout("DISINSTALLATO core.hooksPath ripristinato")
    return 0


def percorso_hook_path_da_valori(
    radice: pathlib.Path, valori: list[str]
) -> pathlib.Path | None:
    """Risolve il valore locale precedente, preservando il caso assente."""
    if not valori:
        return None
    valore = pathlib.Path(valori[-1]).expanduser()
    if not valore.is_absolute():
        valore = radice / valore
    return valore.resolve()


def rebase_in_corso(radice: pathlib.Path) -> bool:
    """Riconosce le directory di stato usate da Git durante un rebase."""
    for nome in ("rebase-merge", "rebase-apply"):
        percorso = pathlib.Path(
            output_git(radice, "rev-parse", "--git-path", nome)
        )
        if not percorso.is_absolute():
            percorso = radice / percorso
        if percorso.exists():
            return True
    return False


def stato_installazione() -> int:
    """Mostra lo stato senza avviare sincronizzazioni."""
    radice, gitdir, comune = contesto_repository(pathlib.Path.cwd())
    directory = percorso_managed(comune)
    profilo = percorso_profilo(gitdir)
    corrente = percorso_hook_path_locale(radice)
    esiste_directory = esiste_percorso(directory)
    esiste_profilo = esiste_percorso(profilo)
    staging_interrotti = list(comune.glob(".mersenne-uv-install-*"))
    stato = "non_installato"
    contenuto: dict[str, object] | None = None
    if esiste_directory and esiste_profilo:
        try:
            if directory.is_symlink():
                raise RuntimeError("directory managed simbolica")
            stato_managed = carica_stato(directory)
            verifica_directory_managed(directory, stato_managed)
            contenuto = carica_profilo(profilo, radice)
            verifica_puntatori_profilo(gitdir, contenuto)
            if contenuto.get("uninstall_pending") is True:
                stato = "disinstallazione_pendente"
            elif stato_managed.get("install_pending") is True:
                stato = "parziale"
            elif corrente == (directory / "hooks").resolve():
                stato = "installato"
            else:
                stato = "parziale"
        except OSError, RuntimeError, json.JSONDecodeError:
            stato = "parziale"
    elif esiste_directory or esiste_profilo:
        stato = "parziale"
    if staging_interrotti:
        stato = "parziale"
    installato = stato == "installato"
    scrivi_stdout(f"stato={stato}")
    scrivi_stdout(f"installato={str(installato).lower()}")
    scrivi_stdout(f"worktree={radice}")
    scrivi_stdout(f"gitdir={gitdir}")
    if contenuto is not None:
        scrivi_stdout(
            f"venv_presente={str(pathlib.Path(str(contenuto['venv'])).is_dir()).lower()}"
        )
        scrivi_stdout(
            f"uv_configurato={str(bool(contenuto.get('uv'))).lower()}"
        )
        scrivi_stdout(
            f"gruppi={','.join(typing.cast('list[str]', contenuto['groups']))}"
        )
        scrivi_stdout(
            f"extras={','.join(typing.cast('list[str]', contenuto['extras']))}"
        )
    return 0


def ambiente_uv(profilo: dict[str, object]) -> pathlib.Path | None:
    """Risolva uv dal percorso configurato o dal PATH corrente."""
    configurato = str(profilo.get("uv", ""))
    if configurato:
        percorso = pathlib.Path(configurato)
        if percorso.is_file() and os.access(percorso, os.X_OK):
            return percorso
    trovato = shutil.which("uv")
    return pathlib.Path(trovato) if trovato else None


def ambiente_per_uv(venv: pathlib.Path) -> dict[str, str]:
    """Preserva cache, proxy e indici, ma fissa il venv bersaglio."""
    ambiente = os.environ.copy()
    for chiave in (
        "UV_PROJECT_ENVIRONMENT",
        "UV_PYTHON",
        "UV_PYTHON_INSTALL_DIR",
        "UV_PYTHON_PREFERENCE",
        "UV_NO_PROJECT",
        "UV_NO_SYNC",
        "UV_LOCKED",
        "UV_FROZEN",
        "UV_EXACT",
        "UV_INEXACT",
        "UV_NO_DEFAULT_GROUPS",
        "UV_ALL_GROUPS",
        "UV_GROUP",
        "UV_NO_GROUP",
        "UV_DEFAULT_GROUP",
        "UV_EXTRA",
        "UV_ALL_EXTRAS",
        "UV_NO_EXTRA",
        "UV_NO_INSTALL_PROJECT",
        "UV_NO_INSTALL_WORKSPACE",
        "UV_NO_EDITABLE",
        "UV_PYTHON_DOWNLOADS",
        "VIRTUAL_ENV",
        "PYTHONHOME",
        "PYTHONPATH",
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
    ):
        ambiente.pop(chiave, None)
    ambiente["UV_PROJECT_ENVIRONMENT"] = str(venv)
    ambiente["UV_NO_PYTHON_DOWNLOADS"] = "1"
    return ambiente


def verifica_versione_interprete_venv(
    venv: pathlib.Path, python: pathlib.Path
) -> None:
    """Rifiuta un eseguibile Python noto incompatibile con pyvenv.cfg."""
    configurazione = venv / "pyvenv.cfg"
    if not configurazione.is_file():
        return
    versione: str | None = None
    for riga in configurazione.read_text(encoding="utf-8").splitlines():
        chiave, separatore, valore = riga.partition("=")
        if separatore and chiave.strip() == "version_info":
            versione = valore.strip()
            break
    if versione is None:
        return
    parti = versione.split(".")
    if len(parti) < 2 or not all(parte.isdigit() for parte in parti[:2]):
        raise RuntimeError("version_info non valido in pyvenv.cfg")
    nome = python.resolve(strict=False).name
    corrispondenza = re.fullmatch(r"python(\d+)\.(\d+)", nome)
    if corrispondenza is not None and (
        corrispondenza.group(1),
        corrispondenza.group(2),
    ) != tuple(parti[:2]):
        raise RuntimeError(
            "interprete configurato incompatibile con la versione del venv"
        )


def redigi_credenziali(testo: str) -> str:
    """Oscura credenziali URL eventualmente emesse da uv."""
    return re.sub(r"(?i)(https?://)[^/\s@]+@", r"\1<redacted>@", testo)


class InterruzioneUvError(Exception):
    """Segnale ricevuto mentre uv è attivo."""

    def __init__(self, numero: int) -> None:
        """Conserva il segnale che ha richiesto la terminazione di uv."""
        super().__init__(f"uv interrotto dal segnale {numero}")
        self.numero = numero


def esegui_uv_interruptibile(
    comando: list[str], cwd: pathlib.Path, ambiente: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    """Propaga i segnali al gruppo uv e attende la fine del figlio."""
    segnali = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    precedenti: dict[signal.Signals, object] = {}
    principale = threading.current_thread() is threading.main_thread()
    processo: subprocess.Popen[str] | None = None
    segnale_pendente: int | None = None
    pulizia_in_corso = False

    def interrompi(numero: int, frame: object) -> None:
        nonlocal segnale_pendente
        if not isinstance(frame, types.FrameType):
            raise RuntimeError("uv interrotto senza frame di segnale")
        if segnale_pendente is None:
            segnale_pendente = numero
        if processo is not None and not pulizia_in_corso:
            raise InterruzioneUvError(numero)

    try:
        if principale:
            for numero in segnali:
                precedenti[numero] = signal.signal(numero, interrompi)
        processo = subprocess.Popen(
            comando,
            cwd=cwd,
            env=ambiente,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            start_new_session=True,
        )
        try:
            if segnale_pendente is not None:
                raise InterruzioneUvError(segnale_pendente)
            stdout, stderr = processo.communicate()
        except InterruzioneUvError as errore:
            numero = errore.numero
            pulizia_in_corso = True
            try:
                os.killpg(processo.pid, numero)
            except ProcessLookupError:
                pass
            stdout, stderr = processo.communicate()
            return subprocess.CompletedProcess(
                comando, 128 + numero, stdout, stderr
            )
        return subprocess.CompletedProcess(
            comando, processo.returncode, stdout, stderr
        )
    except BaseException:
        if processo is not None and processo.poll() is None:
            pulizia_in_corso = True
            try:
                os.killpg(processo.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                processo.communicate()
            except BaseException:
                processo.kill()
                processo.communicate()
        raise
    finally:
        for numero, precedente in precedenti.items():
            signal.signal(numero, typing.cast("signal.Handlers", precedente))


def esegui_sincronizzazione(
    profilo: dict[str, object], *, da_hook: bool = False
) -> int | None:
    """Controlla lock e sincronizza in modo locked il venv del worktree."""
    venv = pathlib.Path(str(profilo["venv"]))
    python = pathlib.Path(str(profilo["python"]))
    radice = pathlib.Path(str(profilo["project_root"]))
    progetto = radice / str(profilo["project_relative"])
    if not venv.is_dir():
        scrivi_stderr("MERSENNE_UV_SKIPPED venv locale assente")
        return None
    uv = ambiente_uv(profilo)
    if uv is None:
        scrivi_stderr("MERSENNE_UV_SKIPPED uv non disponibile")
        return None
    try:
        if da_hook:
            interprete_controllo = pathlib.Path(
                str(profilo["control_python"])
            ).resolve()
            if pathlib.Path(sys.executable).resolve() != interprete_controllo:
                scrivi_stderr(
                    "MERSENNE_UV_ERROR interprete bootstrap non autorizzato"
                )
                return 1
        elif pathlib.Path(sys.prefix).resolve() != venv.resolve():
            scrivi_stderr(
                "MERSENNE_UV_ERROR interprete dispatcher fuori "
                "dal venv configurato"
            )
            return 1
        if not python.is_file() or (da_hook and not os.access(python, os.X_OK)):
            scrivi_stderr(
                "MERSENNE_UV_ERROR interprete configurato assente "
                "nel venv presente"
            )
            return 1
        verifica_versione_interprete_venv(venv, python)
        if (
            not (progetto / "pyproject.toml").is_file()
            or not (radice / "uv.lock").is_file()
        ):
            scrivi_stderr("MERSENNE_UV_ERROR manifest o lockfile assente")
            return 1
        impronta_pre_sync = impronta_input(profilo)
        ambiente = ambiente_per_uv(venv)
        comandi = [
            (
                "lock-check",
                [
                    str(uv),
                    "lock",
                    "--check",
                    "--project",
                    str(progetto),
                    "--python",
                    str(python),
                ],
            ),
            (
                "sync",
                [
                    str(uv),
                    "sync",
                    "--project",
                    str(progetto),
                    "--python",
                    str(python),
                    "--locked",
                    "--no-python-downloads",
                    "--no-default-groups",
                    *[
                        valore
                        for gruppo in typing.cast(
                            "list[str]", profilo["groups"]
                        )
                        for valore in ("--group", gruppo)
                    ],
                    *[
                        valore
                        for extra in typing.cast("list[str]", profilo["extras"])
                        for valore in ("--extra", extra)
                    ],
                ],
            ),
        ]
        for fase, comando in comandi:
            scrivi_stderr(f"MERSENNE_UV_START fase={fase}")
            risultato = esegui_uv_interruptibile(comando, radice, ambiente)
            if risultato.stdout:
                sys.stdout.write(risultato.stdout)
            if risultato.stderr:
                sys.stderr.write(redigi_credenziali(risultato.stderr))
            if risultato.returncode != 0:
                scrivi_stderr(
                    f"MERSENNE_UV_FAILED fase={fase} "
                    f"exit={risultato.returncode}; "
                    "Git ha già completato l'operazione; verificare il venv"
                )
                return risultato.returncode
        if impronta_input(profilo) != impronta_pre_sync:
            scrivi_stderr(
                "MERSENNE_UV_ERROR manifest modificato durante "
                "la sincronizzazione; "
                "ripetere sync manualmente"
            )
            return 1
        scrivi_stderr("MERSENNE_UV_SYNCED")
        return 0
    except OSError as errore:
        scrivi_stderr(f"MERSENNE_UV_ERROR {errore}")
        return 1
    except RuntimeError as errore:
        scrivi_stderr(f"MERSENNE_UV_ERROR {errore}")
        return 1


def output_git_bytes(directory: pathlib.Path, *argomenti: str) -> bytes:
    """Esegue Git e restituisce stdout senza perdere i separatori NUL."""
    risultato = subprocess.run(
        ["git", *argomenti],
        cwd=directory,
        env=ambiente_git_pulito(),
        check=False,
        capture_output=True,
    )
    if risultato.returncode:
        dettaglio = risultato.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(
            f"git {' '.join(argomenti)} exit "
            f"{risultato.returncode}: {dettaglio}"
        )
    return risultato.stdout


def nomi_modificati(
    radice: pathlib.Path, *argomenti: str, inputs: list[str]
) -> set[str]:
    """Restituisce i path modificati fra gli input espliciti."""
    if not inputs:
        return set()
    risultato = output_git_bytes(
        radice, "diff", "--name-only", "-z", *argomenti, "--", *inputs
    )
    return {
        nome.decode("utf-8", errors="surrogateescape")
        for nome in risultato.split(b"\0")
        if nome
    }


def impronta_input(profilo: dict[str, object]) -> str:
    """Calcola un'impronta dei manifest effettivi, inclusi i ripristini."""
    radice = pathlib.Path(str(profilo["project_root"]))
    inputs = typing.cast("list[str]", profilo.get("inputs", []))
    digest = hashlib.sha256()
    for nome in sorted(inputs):
        percorso = radice / nome
        digest.update(nome.encode("utf-8"))
        digest.update(b"\0")
        if percorso.is_file():
            digest.update(b"file\0")
            digest.update(percorso.read_bytes())
        else:
            digest.update(b"missing\0")
        digest.update(b"\0")
    return digest.hexdigest()


def evento_modifica_input(
    radice: pathlib.Path,
    hook: str,
    hook_args: list[str],
    rewrite_file: str,
    profilo: dict[str, object],
) -> bool:
    """Riconosce callback pertinenti senza inferire lo stato del venv."""
    if hook == "post-checkout" and len(hook_args) < 3:
        raise RuntimeError("argomenti post-checkout incompleti")
    if hook not in HOOKS_SINCRONIZZAZIONE:
        return False
    if pathlib.Path(str(profilo["project_root"])).resolve() != radice:
        raise RuntimeError("profilo appartenente a un altro worktree")
    if hook == "post-rewrite" and (
        not rewrite_file or not pathlib.Path(rewrite_file).is_file()
    ):
        raise RuntimeError("mappatura post-rewrite assente")
    return True


def dispatch(argomenti: argparse.Namespace) -> int:
    """Esegue una sync verificata dopo ogni callback Git pertinente."""
    try:
        radice, gitdir, comune = contesto_repository(pathlib.Path.cwd())
        if argomenti.hook in {
            "post-checkout",
            "post-commit",
        } and rebase_in_corso(radice):
            scrivi_stderr("MERSENNE_UV_DEFERRED rebase in corso")
            return argomenti.delegate_exit
        profilo_path = percorso_profilo(gitdir)
        if not profilo_path.is_file():
            return argomenti.delegate_exit
        with blocco_directory(comune):
            if not profilo_path.is_file():
                return argomenti.delegate_exit
            profilo = carica_profilo(profilo_path, radice)
            stato_managed = carica_stato(percorso_managed(comune))
            verifica_directory_managed(percorso_managed(comune), stato_managed)
            if profilo["control_python"] != stato_managed["control_python"]:
                raise RuntimeError(
                    "interprete bootstrap del profilo non coincide con "
                    "quello gestito"
                )
            verifica_puntatori_profilo(gitdir, profilo)
            if not evento_modifica_input(
                radice,
                argomenti.hook,
                argomenti.hook_args,
                argomenti.rewrite_file,
                profilo,
            ):
                scrivi_stderr("MERSENNE_UV_NO_CHANGE")
                return argomenti.delegate_exit
            exit_sync = esegui_sincronizzazione(profilo, da_hook=True)
            if exit_sync is None:
                return argomenti.delegate_exit
            return exit_sync if exit_sync else argomenti.delegate_exit
    except (OSError, RuntimeError, json.JSONDecodeError) as errore:
        scrivi_stderr(f"MERSENNE_UV_ERROR {errore}")
        return 1


def costruisci_parser() -> argparse.ArgumentParser:
    """Costruisce la CLI indipendente dal backend applicativo."""
    parser = argparse.ArgumentParser(description=__doc__)
    sottocomandi = parser.add_subparsers(dest="azione", required=True)
    installa_parser = sottocomandi.add_parser("install")
    installa_parser.add_argument("--venv", default=".venv")
    installa_parser.add_argument("--python")
    installa_parser.add_argument("--uv")
    installa_parser.add_argument("--project", default="backend")
    installa_parser.add_argument("--group", action="append")
    installa_parser.add_argument("--extra", action="append")
    installa_parser.add_argument("--dry-run", action="store_true")
    disinstalla_parser = sottocomandi.add_parser("uninstall")
    disinstalla_parser.add_argument("--dry-run", action="store_true")
    sottocomandi.add_parser("status")
    sottocomandi.add_parser("sync")
    dispatch_parser = sottocomandi.add_parser("dispatch")
    dispatch_parser.add_argument(
        "--hook", required=True, choices=sorted(HOOKS_SINCRONIZZAZIONE)
    )
    dispatch_parser.add_argument("--delegate-exit", type=int, default=0)
    dispatch_parser.add_argument("--rewrite-kind", default="")
    dispatch_parser.add_argument("--rewrite-file", default="")
    dispatch_parser.add_argument("--hook-args", nargs="*", default=[])
    return parser


def main(argv: list[str] | None = None) -> int:
    """Esegue comando di installazione, rimozione, stato o sincronizzazione."""
    argomenti = costruisci_parser().parse_args(argv)
    try:
        if argomenti.azione == "install":
            if argomenti.python is None:
                argomenti.python = str(
                    pathlib.Path(argomenti.venv) / "bin" / "python"
                )
            return installa(argomenti)
        if argomenti.azione == "uninstall":
            return disinstalla(argomenti)
        if argomenti.azione == "status":
            return stato_installazione()
        if argomenti.azione == "dispatch":
            return dispatch(argomenti)
        radice, gitdir, comune = contesto_repository(pathlib.Path.cwd())
        profilo_path = percorso_profilo(gitdir)
        if not profilo_path.is_file():
            raise RuntimeError(
                "profilo non installato; eseguire install prima di sync"
            )
        with blocco_directory(comune):
            profilo = carica_profilo(profilo_path, radice)
            verifica_puntatori_profilo(gitdir, profilo)
            esito = esegui_sincronizzazione(profilo)
            return esito or 0
    except (
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
        json.JSONDecodeError,
    ) as errore:
        scrivi_stderr(f"MERSENNE_UV_ERROR {errore}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
