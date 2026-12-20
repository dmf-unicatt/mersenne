# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica il dispatcher locale e i suoi hook in repository temporanei."""

import argparse
import importlib.util
import json
import os
import pathlib
import shlex
import shutil
import subprocess
import sys
import time
import typing

import pytest


class ModuloSistema(typing.Protocol):
    """Parte del modulo sys modificata dai test del dispatcher."""

    prefix: str


class Gestore(typing.Protocol):
    """Interfaccia ridotta del modulo caricato dal percorso file."""

    NOME_STATO: str
    NOME_GESTORE: str
    sys: ModuloSistema

    def evento_modifica_input(
        self,
        radice: pathlib.Path,
        hook: str,
        hook_args: list[str],
        rewrite_file: str,
        profilo: dict[str, object],
    ) -> bool:
        """Determina se un evento Git ha modificato gli input uv."""

    def esegui_sincronizzazione(self, profilo: dict[str, object]) -> int | None:
        """Esegue il preflight e la sincronizzazione locked."""

    def main(self, argv: list[str] | None = None) -> int:
        """Esegue l'interfaccia CLI del gestore."""

    def percorso_profilo(self, gitdir: pathlib.Path) -> pathlib.Path:
        """Restituisce il percorso del profilo del worktree."""

    def percorso_managed(self, comune: pathlib.Path) -> pathlib.Path:
        """Restituisce la directory condivisa dei wrapper installati."""

    def ripristina_configurazione(
        self, radice: pathlib.Path, valori: list[str]
    ) -> None:
        """Ripristina i valori originali della configurazione Git."""

    def contesto_repository(
        self, directory: pathlib.Path
    ) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path]:
        """Legge il contesto Git del repository temporaneo."""

    def valori_configurazione_locale(
        self, radice: pathlib.Path, chiave: str
    ) -> list[str]:
        """Legge i valori locali di una chiave Git nella fixture."""

    def contenuto_wrapper(
        self, hook: str, delegate: pathlib.Path, directory_managed: pathlib.Path
    ) -> str:
        """Genera il wrapper hook effettivo per la fixture."""

    def ambiente_per_uv(self, venv: pathlib.Path) -> dict[str, str]:
        """Fissa il venv e rimuove override uv incompatibili."""

    def carica_profilo(
        self, profilo_path: pathlib.Path, radice: pathlib.Path
    ) -> dict[str, object]:
        """Valida il profilo persistente del worktree."""

    def scrivi_esclusivo(
        self, percorso: pathlib.Path, contenuto: bytes, modalita: int
    ) -> None:
        """Crea un file senza sostituire contenuti preesistenti."""

    def dispatch(self, argomenti: argparse.Namespace) -> int:
        """Esegue il dispatcher per un evento Git sintetico."""


RADICE = pathlib.Path(__file__).resolve().parents[3]
PERCORSO_GESTORE = RADICE / "skills/mersenne-backend/gestisci-hook-uv.py"


@pytest.fixture(autouse=True)
def ambiente_isolato(monkeypatch: pytest.MonkeyPatch) -> None:
    """Impedisce ai test di usare configurazioni Git globali dell'utente."""
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)


@pytest.fixture(scope="module")
def gestore() -> Gestore:
    """Carica il gestore reale dal file della skill."""
    specifica = importlib.util.spec_from_file_location(
        "gestisci_hook_uv", PERCORSO_GESTORE
    )
    assert specifica is not None and specifica.loader is not None
    modulo = importlib.util.module_from_spec(specifica)
    specifica.loader.exec_module(modulo)
    return typing.cast("Gestore", modulo)


def ambiente_git(ambiente: dict[str, str] | None = None) -> dict[str, str]:
    """Isola i repository sintetici dalla configurazione Git dell'utente."""
    risultato = os.environ.copy()
    risultato.update(
        {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.invalid",
        }
    )
    if ambiente:
        risultato.update(ambiente)
    return risultato


def git(radice: pathlib.Path, *argomenti: str) -> str:
    """Esegue Git in un repository di prova con configurazione isolata."""
    risultato = subprocess.run(
        ["git", *argomenti],
        cwd=radice,
        env=ambiente_git(),
        capture_output=True,
        check=False,
        text=True,
    )
    assert risultato.returncode == 0, risultato.stderr
    return risultato.stdout.strip()


def crea_repository(radice: pathlib.Path) -> pathlib.Path:
    """Crea un progetto Git minimo con manifest e lockfile."""
    radice.mkdir(parents=True)
    git(radice, "init", "-q", "-b", "main")
    (radice / "backend").mkdir()
    (radice / "backend/pyproject.toml").write_text(
        '[project]\nname = "toy"\nversion = "0.1.0"\n', encoding="utf-8"
    )
    (radice / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["backend"]\n', encoding="utf-8"
    )
    (radice / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    git(radice, "add", ".")
    git(radice, "commit", "-qm", "iniziale")
    return radice


def crea_venv_minimo(radice: pathlib.Path) -> pathlib.Path:
    """Predispone un interprete eseguibile confinato alla fixture."""
    percorso = radice / "bin/python"
    percorso.parent.mkdir(parents=True, exist_ok=True)
    percorso.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    percorso.chmod(0o755)
    return radice


def commit_file(radice: pathlib.Path, nome: str, contenuto: str) -> str:
    """Crea un commit sintetico e restituisce il nuovo HEAD."""
    percorso = radice / nome
    percorso.parent.mkdir(parents=True, exist_ok=True)
    percorso.write_text(contenuto, encoding="utf-8")
    git(radice, "add", "--", nome)
    git(radice, "commit", "-qm", "aggiorna")
    return git(radice, "rev-parse", "HEAD")


def profilo(
    radice: pathlib.Path, venv: pathlib.Path, uv: pathlib.Path
) -> dict[str, object]:
    """Costruisce il profilo esplicito usato dal dispatcher."""
    return {
        "owner": "mersenne",
        "project_root": str(radice),
        "project_relative": "backend",
        "venv": str(venv),
        "python": str(venv / "bin/python"),
        "control_python": str(
            pathlib.Path(getattr(sys, "_base_executable", sys.executable))
        ),
        "uv": str(uv),
        "groups": ["dev", "test"],
        "extras": ["docs"],
        "inputs": [
            "uv.lock",
            "pyproject.toml",
            "uv.toml",
            "backend/pyproject.toml",
            "backend/uv.toml",
        ],
        "version": 1,
    }


def crea_uv_finto(
    percorso: pathlib.Path, log: pathlib.Path, esito_sync: int = 0
) -> pathlib.Path:
    """Crea un eseguibile uv isolato che registra i comandi ricevuti."""
    percorso.parent.mkdir(parents=True, exist_ok=True)
    percorso.write_text(
        "#!/bin/sh\n"
        f"printf '%s\\n' \"$*\" >> {str(log)!r}\n"
        'case "$1" in\n'
        '  lock) exit "${LOCK_EXIT:-0}" ;;\n'
        '  sync) if [ -n "${SYNC_MUTATE:-}" ]; then '
        'printf \'%s\\n\' "$SYNC_MUTATE_TEXT" > "$SYNC_MUTATE"; fi; '
        f'exit "${{SYNC_EXIT:-{esito_sync}}}" ;;\n'
        "  *) exit 91 ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    percorso.chmod(0o755)
    return percorso


def test_eventi_git_rilevanti_richiedono_una_verifica_uv(
    gestore: Gestore, tmp_path: pathlib.Path
) -> None:
    """Gli eventi riconosciuti verificano uv anche senza delta di input."""
    radice = crea_repository(tmp_path / "repo")
    prof = profilo(radice, tmp_path / "venv", tmp_path / "uv")
    commit_file(radice, "note.txt", "nota\n")
    assert gestore.evento_modifica_input(radice, "post-commit", [], "", prof)
    commit_file(radice, "backend/pyproject.toml", '[project]\nname="toy"\n')
    assert gestore.evento_modifica_input(radice, "post-commit", [], "", prof)
    assert gestore.evento_modifica_input(
        radice, "post-checkout", ["prima", "dopo", "1"], "", prof
    )


def test_post_checkout_file_e_rewrite_riconoscono_i_ripristini(
    gestore: Gestore, tmp_path: pathlib.Path
) -> None:
    """Rileva delta branch, rewrite e ripristini anche senza diff da HEAD."""
    radice = crea_repository(tmp_path / "repo")
    prof = profilo(radice, tmp_path / "venv", tmp_path / "uv")
    base = git(radice, "rev-parse", "HEAD")
    commit_file(radice, "backend/pyproject.toml", "[project]\nname='b'\n")
    aggiornato = git(radice, "rev-parse", "HEAD")
    assert gestore.evento_modifica_input(
        radice, "post-checkout", [base, aggiornato, "1"], "", prof
    )
    assert gestore.evento_modifica_input(
        radice, "post-checkout", [aggiornato, aggiornato, "1"], "", prof
    )
    commit_file(radice, "backend/pyproject.toml", "[project]\nname='c'\n")
    nuovo = git(radice, "rev-parse", "HEAD")
    mappa = tmp_path / "rewrite-map"
    mappa.write_text(f"{aggiornato} {nuovo}\n", encoding="ascii")
    assert gestore.evento_modifica_input(
        radice, "post-rewrite", ["rebase"], str(mappa), prof
    )
    assert gestore.evento_modifica_input(
        radice, "post-rewrite", ["amend"], str(mappa), prof
    )
    (radice / "backend/pyproject.toml").write_text(
        "[project]\nname='toy'\n", encoding="utf-8"
    )
    assert gestore.evento_modifica_input(
        radice, "post-checkout", [nuovo, nuovo, "0"], "", prof
    )


def test_lock_incoerente_arresta_prima_di_uv_sync(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un preflight fallito non esegue il comando mutativo sync."""
    radice = crea_repository(tmp_path / "repo")
    venv = tmp_path / "venv"
    venv.mkdir()
    (venv / "bin").mkdir()
    python = venv / "bin/python"
    python.write_text("interpreter marker\n", encoding="utf-8")
    log = tmp_path / "uv.log"
    uv = crea_uv_finto(tmp_path / "bin/uv", log)
    prof = profilo(radice, venv, uv)
    monkeypatch.setattr(gestore.sys, "prefix", str(venv))
    monkeypatch.setenv("LOCK_EXIT", "17")

    esito = gestore.esegui_sincronizzazione(prof)

    assert esito == 17
    assert log.read_text(encoding="utf-8").splitlines() == [
        f"lock --check --project {radice / 'backend'} --python {python}"
    ]


def test_manifest_modificato_durante_sync_non_viene_dichiarato_allineato(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una modifica concorrente richiede una nuova sync esplicita."""
    radice = crea_repository(tmp_path / "repo")
    venv = crea_venv_minimo(tmp_path / "venv")
    uv = crea_uv_finto(tmp_path / "bin/uv", tmp_path / "uv.log")
    prof = profilo(radice, venv, uv)
    monkeypatch.setattr(gestore.sys, "prefix", str(venv))
    monkeypatch.setenv("SYNC_MUTATE", str(radice / "backend/pyproject.toml"))
    monkeypatch.setenv(
        "SYNC_MUTATE_TEXT", '[project]\nname="cambiato durante sync"'
    )

    esito = gestore.esegui_sincronizzazione(prof)

    assert esito == 1
    assert (radice / "backend/pyproject.toml").read_text(encoding="utf-8") == (
        '[project]\nname="cambiato durante sync"\n'
    )


def test_interruzione_uv_termina_il_figlio_e_rilascia_la_sync(
    tmp_path: pathlib.Path,
) -> None:
    """La readiness arriva soltanto dopo il trap e la sync è riutilizzabile."""
    attivo = tmp_path / "uv-attivo"
    pronto = tmp_path / "uv-pronto"
    lento = tmp_path / "uv-lento"
    lento.write_text(
        "#!/bin/sh\n"
        f'trap \'kill "$figlio" 2>/dev/null || :; '
        f'wait "$figlio" 2>/dev/null || :; rm -f {shlex.quote(str(attivo))}; '
        "exit 0' TERM INT\n"
        "sleep 30 &\n"
        "figlio=$!\n"
        f"touch {shlex.quote(str(attivo))}\n"
        f'printf \'%s %s\\n\' "$$" "$figlio" > {shlex.quote(str(pronto))}\n'
        'wait "$figlio"\n'
        f"rm -f {shlex.quote(str(attivo))}\n",
        encoding="utf-8",
    )
    lento.chmod(0o755)
    rapido = tmp_path / "uv-rapido"
    rapido.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    rapido.chmod(0o755)
    codice = "\n".join(
        [
            "import importlib.util, pathlib, os, sys",
            "spec = importlib.util.spec_from_file_location(",
            f"    'hook', {str(PERCORSO_GESTORE)!r})",
            "mod = importlib.util.module_from_spec(spec)",
            "spec.loader.exec_module(mod)",
            "primo = mod.esegui_uv_interruptibile(",
            "    [sys.argv[1]], pathlib.Path.cwd(), os.environ)",
            "secondo = mod.esegui_uv_interruptibile(",
            "    [sys.argv[2]], pathlib.Path.cwd(), os.environ)",
            "print(f'{primo.returncode}:{secondo.returncode}')",
        ]
    )
    processo = subprocess.Popen(
        [sys.executable, "-c", codice, str(lento), str(rapido)],
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    gruppo_uv: int | None = None
    try:
        limite = time.monotonic() + 5
        while not pronto.is_file() and time.monotonic() < limite:
            if processo.poll() is not None:
                break
            time.sleep(0.01)
        assert pronto.is_file()
        _, pid_figlio = (int(valore) for valore in pronto.read_text().split())
        gruppo_uv = int(pronto.read_text().split()[0])
        assert attivo.is_file()
        processo.send_signal(15)
        stdout, stderr = processo.communicate(timeout=10)

        assert processo.returncode == 0, stderr
        assert stdout.strip() == "143:0"
        assert not attivo.exists()
        with pytest.raises(ProcessLookupError):
            os.kill(pid_figlio, 0)
    finally:
        if gruppo_uv is not None:
            try:
                os.killpg(gruppo_uv, 9)
            except ProcessLookupError:
                pass
        if processo.poll() is None:
            try:
                os.killpg(processo.pid, 9)
            except ProcessLookupError:
                pass
            processo.communicate(timeout=10)


def test_sigterm_durante_avvio_uv_viene_accodato_e_termina_il_figlio(
    tmp_path: pathlib.Path,
) -> None:
    """Il segnale ricevuto dentro Popen è inoltrato appena esiste il figlio."""
    uv = tmp_path / "uv-lento"
    uv.write_text(
        "#!/bin/sh\n"
        'trap \'kill "$figlio" 2>/dev/null || :; '
        'wait "$figlio" 2>/dev/null || :; exit 0\' TERM INT\n'
        "sleep 30 &\n"
        "figlio=$!\n"
        f"printf '%s\\n' \"$figlio\" > "
        f"{shlex.quote(str(tmp_path / 'child.pid'))}\n"
        f"touch {shlex.quote(str(tmp_path / 'uv-pronto'))}\n"
        f"while [ ! -e {shlex.quote(str(tmp_path / 'rilascia-popen'))} ]; "
        "do sleep 0.01; done\n"
        'wait "$figlio"\n',
        encoding="utf-8",
    )
    uv.chmod(0o755)
    codice = "\n".join(
        [
            "import importlib.util, pathlib, os, signal, subprocess, sys, time",
            "spec=importlib.util.spec_from_file_location(",
            f"    'hook', {str(PERCORSO_GESTORE)!r})",
            "mod=importlib.util.module_from_spec(spec)",
            "spec.loader.exec_module(mod)",
            "reale_signal=signal.signal",
            f"ack=pathlib.Path({str(tmp_path / 'segnale-ricevuto')!r})",
            "def signal_tracciato(numero, handler):",
            "    if getattr(handler, '__name__', '') == 'interrompi':",
            "        def segnala(sig, frame):",
            "            ack.touch()",
            "            return handler(sig, frame)",
            "        return reale_signal(numero, segnala)",
            "    return reale_signal(numero, handler)",
            "mod.signal.signal=signal_tracciato",
            "popen_reale=mod.subprocess.Popen",
            "def popen_bloccato(*args, **kwargs):",
            "    figlio=popen_reale(*args, **kwargs)",
            "    percorso_pid=pathlib.Path(",
            f"        {str(tmp_path / 'figlio.pid')!r})",
            "    percorso_pid.write_text(str(figlio.pid))",
            "    percorso_attesa=pathlib.Path(",
            f"        {str(tmp_path / 'popen-in-corso')!r})",
            "    percorso_attesa.touch()",
            f"    rilascio=pathlib.Path({str(tmp_path / 'rilascia-popen')!r})",
            "    while not rilascio.exists(): time.sleep(0.005)",
            "    return figlio",
            "mod.subprocess.Popen=popen_bloccato",
            "esito=mod.esegui_uv_interruptibile(",
            "    [sys.argv[1]], pathlib.Path.cwd(), os.environ)",
            "print(esito.returncode)",
        ]
    )
    processo = subprocess.Popen(
        [sys.executable, "-c", codice, str(uv)],
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    pid_uv: int | None = None
    pid_figlio: int | None = None
    try:
        limite = time.monotonic() + 5
        popen_in_corso = tmp_path / "popen-in-corso"
        while not popen_in_corso.is_file() and time.monotonic() < limite:
            if processo.poll() is not None:
                break
            time.sleep(0.01)
        assert popen_in_corso.is_file()
        pid_uv = int((tmp_path / "figlio.pid").read_text())
        uv_pronto = tmp_path / "uv-pronto"
        limite = time.monotonic() + 5
        while not uv_pronto.is_file() and processo.poll() is None:
            assert time.monotonic() < limite
            time.sleep(0.01)
        assert uv_pronto.is_file()
        pid_figlio = int((tmp_path / "child.pid").read_text())
        processo.send_signal(15)
        segnale_ricevuto = tmp_path / "segnale-ricevuto"
        limite = time.monotonic() + 5
        while not segnale_ricevuto.is_file() and processo.poll() is None:
            assert time.monotonic() < limite
            time.sleep(0.01)
        assert segnale_ricevuto.is_file()
        (tmp_path / "rilascia-popen").touch()
        stdout, stderr = processo.communicate(timeout=10)

        assert processo.returncode == 0, stderr
        assert stdout.strip() == "143"
        with pytest.raises(ProcessLookupError):
            os.kill(pid_uv, 0)
        with pytest.raises(ProcessLookupError):
            os.kill(pid_figlio, 0)
    finally:
        (tmp_path / "rilascia-popen").touch()
        if pid_uv is not None:
            try:
                os.killpg(pid_uv, 9)
            except ProcessLookupError:
                pass
        if processo.poll() is None:
            try:
                os.killpg(processo.pid, 9)
            except ProcessLookupError:
                pass
            processo.communicate(timeout=10)


def test_sigterm_dispatch_termina_uv_rilascia_lock_e_consente_sync_successiva(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una sync interrotta rilascia il lock del dispatcher per la successiva."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    venv = crea_venv_minimo(tmp_path / "venv")
    pronto = tmp_path / "uv-pronto"
    attivo = tmp_path / "uv-attivo"
    pid_file = tmp_path / "child.pid"
    pid_uv_file = tmp_path / "uv.pid"
    log = tmp_path / "uv.log"
    uv = tmp_path / "bin/uv"
    uv.parent.mkdir()
    uv.write_text(
        "#!/bin/sh\n"
        f"printf '%s\\n' \"$1\" >> {shlex.quote(str(log))}\n"
        'if [ "$1" = sync ] && [ "${M6_SLOW_UV:-}" = 1 ]; then\n'
        f'  trap \'kill "$figlio" 2>/dev/null || :; '
        f'wait "$figlio" 2>/dev/null || :; rm -f {shlex.quote(str(attivo))}; '
        "exit 0' TERM INT\n"
        "  sleep 30 &\n"
        "  figlio=$!\n"
        f"  printf '%s\\n' \"$$\" > {shlex.quote(str(pid_uv_file))}\n"
        f"  printf '%s\\n' \"$figlio\" > {shlex.quote(str(pid_file))}\n"
        f"  touch {shlex.quote(str(pronto))} {shlex.quote(str(attivo))}\n"
        '  wait "$figlio"\n'
        "fi\n"
        "exit 0\n",
        encoding="utf-8",
    )
    uv.chmod(0o755)
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv),
                "--python",
                str(venv / "bin/python"),
                "--uv",
                str(uv),
            ]
        )
        == 0
    )
    codice = "\n".join(
        [
            "import argparse, importlib.util, pathlib, sys",
            "spec=importlib.util.spec_from_file_location(",
            f"    'hook', {str(PERCORSO_GESTORE)!r})",
            "mod=importlib.util.module_from_spec(spec)",
            "spec.loader.exec_module(mod)",
            "args=argparse.Namespace(",
            "    hook='post-checkout', hook_args=['old','new','1'],",
            "    rewrite_file='', delegate_exit=0)",
            "print(mod.dispatch(args))",
        ]
    )
    processo = subprocess.Popen(
        [sys.executable, "-c", codice],
        cwd=radice,
        env=ambiente_git({"M6_SLOW_UV": "1"}),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    pid_uv: int | None = None
    pid_figlio: int | None = None
    try:
        limite = time.monotonic() + 5
        while not pronto.is_file() and processo.poll() is None:
            assert time.monotonic() < limite
            time.sleep(0.01)
        assert pronto.is_file()
        pid_uv = int(pid_uv_file.read_text())
        pid_figlio = int(pid_file.read_text())
        processo.send_signal(15)
        stdout, stderr = processo.communicate(timeout=10)
        assert processo.returncode == 0, stderr
        assert stdout.strip() == "143"
        assert not attivo.exists()
        with pytest.raises(ProcessLookupError):
            os.kill(pid_figlio, 0)
        with pytest.raises(ProcessLookupError):
            os.kill(pid_uv, 0)

        monkeypatch.delenv("M6_SLOW_UV", raising=False)
        argomenti = argparse.Namespace(
            hook="post-checkout",
            hook_args=["old", "new", "1"],
            rewrite_file="",
            delegate_exit=0,
        )
        assert gestore.dispatch(argomenti) == 0
        assert log.read_text(encoding="utf-8").splitlines() == [
            "lock",
            "sync",
            "lock",
            "sync",
        ]
    finally:
        if pid_figlio is not None:
            try:
                os.kill(pid_figlio, 9)
            except ProcessLookupError:
                pass
        if pid_uv is not None:
            try:
                os.killpg(pid_uv, 9)
            except ProcessLookupError:
                pass
        if processo.poll() is None:
            try:
                os.killpg(processo.pid, 9)
            except ProcessLookupError:
                pass
            processo.communicate(timeout=10)


def test_sync_usa_gruppi_extras_espliciti_e_non_scarica_python(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una sync bloccata preserva interprete, gruppi ed extras selezionati."""
    radice = crea_repository(tmp_path / "repo con spazi")
    venv = tmp_path / "venv scelto"
    venv.mkdir()
    (venv / "bin").mkdir()
    python = venv / "bin/python"
    python.write_text("interpreter marker\n", encoding="utf-8")
    log = tmp_path / "uv.log"
    uv = crea_uv_finto(tmp_path / "bin/uv", log)
    prof = profilo(radice, venv, uv)
    monkeypatch.setattr(gestore.sys, "prefix", str(venv))

    esito = gestore.esegui_sincronizzazione(prof)

    assert esito == 0
    righe = log.read_text(encoding="utf-8").splitlines()
    assert righe[0].startswith("lock --check --project ")
    assert righe[1].startswith("sync --project ")
    assert f"--python {python}" in righe[1]
    assert "--locked" in righe[1]
    assert "--no-python-downloads" in righe[1]
    assert "--no-default-groups" in righe[1]
    assert "--group dev --group test --extra docs" in righe[1]
    assert (radice / "uv.lock").read_text(encoding="utf-8") == "version = 1\n"


def test_venv_assente_non_crea_ambiente(
    gestore: Gestore, tmp_path: pathlib.Path
) -> None:
    """Un worktree privo di venv viene lasciato per il recupero manuale."""
    radice = crea_repository(tmp_path / "repo")
    log = tmp_path / "uv.log"
    uv = crea_uv_finto(tmp_path / "bin/uv", log)
    prof = profilo(radice, tmp_path / "assente", uv)

    esito = gestore.esegui_sincronizzazione(prof)

    assert esito is None
    assert not (tmp_path / "assente").exists()
    assert not log.exists()


def test_interprete_sostituito_non_sincronizza_un_venv_incompatibile(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un interprete 3.15 in un venv registrato 3.14 viene rifiutato."""
    radice = crea_repository(tmp_path / "repo")
    venv = tmp_path / "venv"
    (venv / "bin").mkdir(parents=True)
    (venv / "pyvenv.cfg").write_text(
        "version_info = 3.14.11\n", encoding="utf-8"
    )
    incompatibile = venv / "bin/python3.15"
    incompatibile.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    incompatibile.chmod(0o755)
    (venv / "bin/python").symlink_to(incompatibile)
    log = tmp_path / "uv.log"
    uv = crea_uv_finto(tmp_path / "bin/uv", log)
    monkeypatch.setattr(gestore.sys, "prefix", str(venv))

    esito = gestore.esegui_sincronizzazione(profilo(radice, venv, uv))

    assert esito == 1
    assert not log.exists()


def test_installazione_e_rimozione_preservano_hook_locale(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """L'installazione delega il hook precedente e ripristina la config."""
    radice = crea_repository(tmp_path / "repo")
    hook_precedente = tmp_path / "hooks originali"
    hook_precedente.mkdir()
    log = tmp_path / "delegate.log"
    hook = hook_precedente / "post-checkout"
    hook.write_text(
        f"#!/bin/sh\nprintf '%s\\n' \"$*\" > {str(log)!r}\n", encoding="utf-8"
    )
    hook.chmod(0o755)
    git(radice, "config", "--local", "core.hooksPath", str(hook_precedente))
    monkeypatch.chdir(radice)
    venv = tmp_path / "venv-assente"
    risultato = gestore.main(
        ["install", "--venv", str(venv), "--python", str(venv / "bin/python")]
    )
    assert risultato == 0
    managed = pathlib.Path(
        git(radice, "config", "--local", "--get", "core.hooksPath")
    )
    assert managed.name == "hooks"
    subprocess.run(
        [managed / "post-checkout", "a", "b", "1"], cwd=radice, check=True
    )
    assert log.read_text(encoding="utf-8").strip() == "a b 1"

    assert gestore.main(["uninstall"]) == 0

    assert git(radice, "config", "--local", "--get", "core.hooksPath") == str(
        hook_precedente
    )
    assert not (radice / ".git/mersenne-uv").exists()


def test_profili_worktree_condividono_dispatcher_e_rimozione_selettiva(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un profilo rimosso lascia attivo il dispatcher dell'altro worktree."""
    radice = crea_repository(tmp_path / "repo")
    git(radice, "worktree", "add", "-qb", "secondo", str(tmp_path / "wt2"))
    venv1 = crea_venv_minimo(tmp_path / "venv1")
    venv2 = crea_venv_minimo(tmp_path / "venv2")
    log_uv = tmp_path / "uv.log"
    log_uv.touch()
    uv = crea_uv_finto(tmp_path / "bin/uv", log_uv)
    monkeypatch.chdir(radice)
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv1),
                "--python",
                str(venv1 / "bin/python"),
                "--uv",
                str(uv),
            ]
        )
        == 0
    )
    git(
        radice,
        "config",
        "--local",
        "core.hooksPath",
        str(radice / ".git/mersenne-uv/hooks"),
    )
    monkeypatch.chdir(tmp_path / "wt2")
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv2),
                "--python",
                str(venv2 / "bin/python"),
                "--uv",
                str(uv),
            ]
        )
        == 0
    )
    dispatcher = radice / ".git/mersenne-uv/hooks/post-commit"
    assert dispatcher.is_file()
    assert gestore.main(["uninstall"]) == 0
    assert dispatcher.is_file()
    assert (radice / ".git/mersenne-uv-profile.json").is_file()
    assert pathlib.Path(
        git(radice, "config", "--local", "--get", "core.hooksPath")
    ) == (radice / ".git/mersenne-uv/hooks")
    prima = len(log_uv.read_text(encoding="utf-8").splitlines())
    git(radice, "switch", "-c", "sync-after-uninstall")
    dopo = len(log_uv.read_text(encoding="utf-8").splitlines())
    assert dopo > prima


def test_installazione_rifiuta_venv_condiviso_fra_worktree(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Due worktree dello stesso repository non condividono il venv."""
    radice = crea_repository(tmp_path / "repo")
    secondo = tmp_path / "wt2"
    git(radice, "worktree", "add", "-qb", "secondo", str(secondo))
    venv = crea_venv_minimo(tmp_path / "venv")
    monkeypatch.chdir(radice)
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv),
                "--python",
                str(venv / "bin/python"),
            ]
        )
        == 0
    )
    monkeypatch.chdir(secondo)

    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv),
                "--python",
                str(venv / "bin/python"),
            ]
        )
        == 1
    )
    gitdir_secondo = gestore.contesto_repository(secondo)[1]
    assert not gestore.percorso_profilo(gitdir_secondo).exists()


def test_worktree_distinti_possono_condividere_interprete_base(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Venv separati restano indipendenti anche con lo stesso Python base."""
    radice = crea_repository(tmp_path / "repo")
    secondo = tmp_path / "wt2"
    git(radice, "worktree", "add", "-qb", "secondo", str(secondo))
    interprete_base = pathlib.Path(sys.executable).resolve()
    venv1 = tmp_path / "venv1"
    venv2 = tmp_path / "venv2"
    for venv in (venv1, venv2):
        (venv / "bin").mkdir(parents=True)
        (venv / "bin/python").symlink_to(interprete_base)
    monkeypatch.chdir(radice)
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv1),
                "--python",
                str(venv1 / "bin/python"),
            ]
        )
        == 0
    )
    monkeypatch.chdir(secondo)

    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv2),
                "--python",
                str(venv2 / "bin/python"),
            ]
        )
        == 0
    )


@pytest.mark.parametrize(
    ("campo", "valore", "diagnostica"),
    [
        ("owner", "estraneo", "non appartenente a mersenne"),
        ("version", True, "versione del profilo"),
        ("groups", "dev", "campo profilo non valido: groups"),
    ],
)
def test_profilo_corrotto_fallisce_chiaramente(
    gestore: Gestore,
    tmp_path: pathlib.Path,
    campo: str,
    valore: object,
    diagnostica: str,
) -> None:
    """Un profilo malformato o di versione/tipo errato non avvia uv."""
    radice = crea_repository(tmp_path / "repo")
    percorso = gestore.percorso_profilo(gestore.contesto_repository(radice)[1])
    valore_profilo = profilo(radice, tmp_path / "venv", tmp_path / "uv")
    valore_profilo[campo] = valore
    percorso.write_text(json.dumps(valore_profilo), encoding="utf-8")

    with pytest.raises(RuntimeError, match=diagnostica):
        gestore.carica_profilo(percorso, radice)


def test_installazione_interrotta_non_punta_git_al_dispatcher_incompleto(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un errore nella scrittura profilo lascia Git sui hook precedenti."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    originale = gestore.scrivi_esclusivo
    chiamate = 0

    def fallisci_durante_puntatori(
        percorso: pathlib.Path, contenuto: bytes, modalita: int
    ) -> None:
        nonlocal chiamate
        if percorso.parent == radice / ".git" and percorso.name.startswith(
            "mersenne-uv-"
        ):
            chiamate += 1
            if chiamate == 2:
                raise OSError("interruzione simulata scrittura puntatori")
        originale(percorso, contenuto, modalita)

    monkeypatch.setattr(gestore, "scrivi_esclusivo", fallisci_durante_puntatori)

    esito = gestore.main(
        [
            "install",
            "--venv",
            str(tmp_path / "venv"),
            "--python",
            str(tmp_path / "venv/bin/python"),
            "--uv",
            str(tmp_path / "uv"),
        ]
    )

    assert esito == 1
    assert not gestore.valori_configurazione_locale(radice, "core.hooksPath")
    assert not (radice / ".git/mersenne-uv-profile.json").exists()
    assert not (radice / ".git/mersenne-uv-venv").exists()
    assert not (radice / ".git/mersenne-uv-python").exists()
    assert not (radice / ".git/mersenne-uv-uv").exists()
    assert not (radice / ".git/mersenne-uv").exists()
    monkeypatch.setattr(gestore, "scrivi_esclusivo", originale)
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(tmp_path / "venv"),
                "--python",
                str(tmp_path / "venv/bin/python"),
                "--uv",
                str(tmp_path / "uv"),
            ]
        )
        == 0
    )


def test_disinstallazione_interrotta_puo_riprendere_senza_hook_path(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Il marker pending consente il completamento non distruttivo."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    venv = tmp_path / "venv"
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv),
                "--python",
                str(venv / "bin/python"),
            ]
        )
        == 0
    )
    gitdir = gestore.contesto_repository(radice)[1]
    profilo_path = gestore.percorso_profilo(gitdir)
    prof = json.loads(profilo_path.read_text(encoding="utf-8"))
    prof["uninstall_pending"] = True
    profilo_path.write_text(json.dumps(prof), encoding="utf-8")
    git(radice, "config", "--local", "--unset-all", "core.hooksPath")
    (gitdir / "mersenne-uv-python").unlink()

    assert gestore.main(["uninstall"]) == 0
    assert not profilo_path.exists()
    assert not (gitdir / "mersenne-uv").exists()
    assert not gestore.valori_configurazione_locale(radice, "core.hooksPath")


def test_uninstall_riprende_residuo_dopo_rimozione_ultimo_profilo(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Completa soltanto la rimozione di una directory managed integra."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    venv = tmp_path / "venv"
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv),
                "--python",
                str(venv / "bin/python"),
            ]
        )
        == 0
    )
    gitdir = gestore.contesto_repository(radice)[1]
    profilo_path = gestore.percorso_profilo(gitdir)
    gestore.carica_profilo(profilo_path, radice)
    gestore.ripristina_configurazione(radice, [])
    for nome in ("mersenne-uv-venv", "mersenne-uv-python", "mersenne-uv-uv"):
        (gitdir / nome).unlink()
    profilo_path.unlink()

    assert gestore.main(["status"]) == 0
    assert gestore.main(["uninstall"]) == 0
    assert not (radice / ".git/mersenne-uv").exists()


def test_merge_esamina_solo_il_delta_dal_primo_genitore(
    gestore: Gestore, tmp_path: pathlib.Path
) -> None:
    """Un merge rileva gli input importati ma ignora un merge vuoto."""
    radice = crea_repository(tmp_path / "repo")
    prof = profilo(radice, tmp_path / "venv", tmp_path / "uv")
    git(radice, "switch", "-qc", "ramo")
    commit_file(radice, "backend/pyproject.toml", '[project]\nname="ramo"\n')
    git(radice, "switch", "-q", "main")
    primo_genitore = git(radice, "rev-parse", "HEAD")
    git(radice, "merge", "--no-ff", "-qm", "merge", "ramo")
    assert gestore.evento_modifica_input(radice, "post-merge", [], "", prof)
    assert git(radice, "rev-parse", "HEAD^") == primo_genitore


def test_dispatch_restituisce_errore_uv_dopo_il_commit_gia_avvenuto(
    gestore: Gestore,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Il fallimento sync è distinto dal nuovo HEAD già registrato da Git."""
    radice = crea_repository(tmp_path / "repo")
    venv = pathlib.Path(sys.prefix)
    log = tmp_path / "uv.log"
    uv = crea_uv_finto(tmp_path / "bin/uv", log, esito_sync=23)
    prof = profilo(radice, venv, uv)
    prof["original_local_hooks_path"] = []
    commit_file(radice, "backend/pyproject.toml", '[project]\nname="nuovo"\n')
    head_prima_dispatch = git(radice, "rev-parse", "HEAD")
    monkeypatch.chdir(radice)
    monkeypatch.setattr(gestore.sys, "prefix", str(venv))
    monkeypatch.setattr(
        gestore.sys,
        "executable",
        str(pathlib.Path(getattr(sys, "_base_executable", sys.executable))),
    )
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv),
                "--python",
                str(venv / "bin/python"),
                "--uv",
                str(uv),
                "--group",
                "test",
                "--extra",
                "docs",
            ]
        )
        == 0
    )

    esito = gestore.dispatch(
        argparse.Namespace(
            hook="post-commit",
            hook_args=[],
            rewrite_file="",
            rewrite_kind="",
            delegate_exit=0,
        )
    )

    assert esito == 23
    assert git(radice, "rev-parse", "HEAD") == head_prima_dispatch
    assert "MERSENNE_UV_FAILED fase=sync exit=23" in capsys.readouterr().err


def test_dispatch_riprova_dopo_fallimento_restore_e_modifica_esterna(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un fingerprint dei manifest non può sopprimere una nuova verifica."""
    radice = crea_repository(tmp_path / "repo")
    base = git(radice, "rev-parse", "HEAD")
    commit_file(radice, "backend/pyproject.toml", '[project]\nname="B"\n')
    venv = crea_venv_minimo(tmp_path / "venv")
    log = tmp_path / "uv.log"
    uv = crea_uv_finto(tmp_path / "bin/uv", log)
    monkeypatch.chdir(radice)
    monkeypatch.setattr(gestore.sys, "prefix", str(venv))
    monkeypatch.setattr(
        gestore.sys,
        "executable",
        str(pathlib.Path(getattr(sys, "_base_executable", sys.executable))),
    )
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv),
                "--python",
                str(venv / "bin/python"),
                "--uv",
                str(uv),
                "--group",
                "test",
                "--extra",
                "docs",
            ]
        )
        == 0
    )
    monkeypatch.setenv("SYNC_EXIT", "23")
    argomenti = argparse.Namespace(
        hook="post-checkout",
        hook_args=[base, git(radice, "rev-parse", "HEAD"), "1"],
        rewrite_file="",
        rewrite_kind="",
        delegate_exit=0,
    )

    assert gestore.dispatch(argomenti) == 23
    git(radice, "config", "--local", "--unset-all", "core.hooksPath")
    git(radice, "switch", "-q", "--detach", base)
    monkeypatch.setenv("SYNC_EXIT", "0")
    argomenti.hook_args = [base, base, "1"]
    assert gestore.dispatch(argomenti) == 0
    (venv / "external-change-marker").write_text("changed", encoding="utf-8")
    assert gestore.dispatch(argomenti) == 0

    comando_lock = (
        f"lock --check --project {radice / 'backend'} "
        f"--python {venv / 'bin/python'}"
    )
    comando_sync = (
        f"sync --project {radice / 'backend'} --python {venv / 'bin/python'} "
        "--locked --no-python-downloads --no-default-groups "
        "--group test --extra docs"
    )
    assert log.read_text(encoding="utf-8").splitlines() == [
        comando_lock,
        comando_sync,
        comando_lock,
        comando_sync,
        comando_lock,
        comando_sync,
    ]


def test_ambiente_uv_filtra_override_di_bersaglio_e_lock(
    gestore: Gestore, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """Il processo uv non eredita override che allentano il profilo."""
    chiavi = {
        "UV_PROJECT_ENVIRONMENT": "/altro/venv",
        "UV_PYTHON": "3.15",
        "UV_LOCKED": "0",
        "UV_FROZEN": "0",
        "UV_EXACT": "0",
        "UV_INEXACT": "1",
        "UV_GROUP": "danger",
        "UV_NO_GROUP": "dev",
        "UV_DEFAULT_GROUP": "danger",
        "UV_EXTRA": "danger",
        "UV_ALL_EXTRAS": "1",
        "UV_NO_EXTRA": "docs",
        "UV_NO_INSTALL_PROJECT": "1",
        "UV_NO_EDITABLE": "1",
        "UV_CACHE_DIR": "/cache/conservata",
        "HTTP_PROXY": "http://proxy.invalid",
    }
    for chiave, valore in chiavi.items():
        monkeypatch.setenv(chiave, valore)

    ambiente = gestore.ambiente_per_uv(tmp_path / "venv")

    assert ambiente["UV_PROJECT_ENVIRONMENT"] == str(tmp_path / "venv")
    assert ambiente["UV_NO_PYTHON_DOWNLOADS"] == "1"
    assert all(
        chiave not in ambiente
        for chiave in chiavi
        if chiave.startswith("UV_")
        and chiave not in {"UV_CACHE_DIR", "UV_PROJECT_ENVIRONMENT"}
    )
    assert ambiente["UV_CACHE_DIR"] == "/cache/conservata"
    assert ambiente["HTTP_PROXY"] == "http://proxy.invalid"


def test_post_rewrite_delega_argomenti_e_stdin_prima_della_sync(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Il wrapper riproduce allo hook precedente gli stessi byte di stdin."""
    radice = crea_repository(tmp_path / "repo")
    hook_precedente = tmp_path / "hooks-globali"
    hook_precedente.mkdir()
    log_delegate = tmp_path / "delegate.bin"
    delegate = hook_precedente / "post-rewrite"
    delegate.write_text(
        "#!/bin/sh\n"
        f"printf 'arg:%s\\n' \"$@\" > {str(log_delegate)!r}\n"
        f"cat >> {str(log_delegate)!r}\n",
        encoding="utf-8",
    )
    delegate.chmod(0o755)
    globale = tmp_path / "gitconfig"
    globale.write_text(
        f"[core]\n\thooksPath = {hook_precedente}\n", encoding="utf-8"
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(globale))
    vecchio = git(radice, "rev-parse", "HEAD")
    nuovo = commit_file(
        radice, "backend/pyproject.toml", '[project]\nname="new"\n'
    )
    corpo = f"{vecchio} {nuovo}\n".encode("ascii")
    uv_log = tmp_path / "uv.log"
    uv_log.touch()
    uv = crea_uv_finto(tmp_path / "bin/uv", uv_log)
    monkeypatch.chdir(radice)
    venv = pathlib.Path(sys.prefix)
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv),
                "--python",
                sys.executable,
                "--uv",
                str(uv),
            ]
        )
        == 0
    )
    hooks_path = pathlib.Path(
        git(radice, "config", "--local", "--get", "core.hooksPath")
    )

    risultato = subprocess.run(
        [str(hooks_path / "post-rewrite"), "rebase"],
        cwd=radice,
        env=ambiente_git({"GIT_CONFIG_GLOBAL": str(globale)}),
        input=corpo,
        capture_output=True,
        check=False,
    )

    assert risultato.returncode == 0, risultato.stderr.decode()
    assert log_delegate.read_bytes() == b"arg:rebase\n" + corpo
    assert [riga.split()[0] for riga in uv_log.read_text().splitlines()] == [
        "lock",
        "sync",
    ]


def test_installazione_ripetuta_e_dry_run_non_mutano_hook(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Install e dry-run ripetuti non duplicano profili o cambiano config."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    venv = tmp_path / "venv-assente"
    argomenti = [
        "install",
        "--venv",
        str(venv),
        "--python",
        str(venv / "bin/python"),
    ]
    assert gestore.main([*argomenti, "--dry-run"]) == 0
    assert not (radice / ".git/mersenne-uv").exists()
    assert gestore.main(argomenti) == 0
    hooks_path = git(radice, "config", "--local", "--get", "core.hooksPath")
    assert gestore.main(argomenti) == 0
    assert (
        git(radice, "config", "--local", "--get", "core.hooksPath")
        == hooks_path
    )
    assert gestore.main(["uninstall", "--dry-run"]) == 0
    assert (radice / ".git/mersenne-uv").is_dir()


def test_uninstall_dry_run_nel_recupero_parziale_non_modifica_risorse(
    gestore: Gestore,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Il dry-run preserva lo stato residuo prima del recupero reale."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    git(radice, "config", "--local", "core.hooksPath", "hooks-originali")
    venv = tmp_path / "venv-assente"
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv),
                "--python",
                str(venv / "bin/python"),
            ]
        )
        == 0
    )

    directory = radice / ".git/mersenne-uv"
    profilo = radice / ".git/mersenne-uv-profile.json"
    puntatori = [
        radice / ".git/mersenne-uv-venv",
        radice / ".git/mersenne-uv-python",
        radice / ".git/mersenne-uv-uv",
    ]
    stato = json.loads((directory / "installazione.json").read_text())
    gestore.ripristina_configurazione(
        radice, stato["original_local_hooks_path"]
    )
    profilo.unlink()
    for puntatore in puntatori:
        puntatore.unlink()
    assert git(radice, "config", "--local", "--get", "core.hooksPath") == (
        "hooks-originali"
    )

    def inventario() -> dict[str, bytes]:
        percorsi = [
            directory / "installazione.json",
            directory / gestore.NOME_GESTORE,
            *sorted((directory / "hooks").iterdir()),
        ]
        return {
            percorso.relative_to(radice).as_posix(): percorso.read_bytes()
            for percorso in percorsi
        }

    iniziale = inventario()
    config_iniziale = git(
        radice, "config", "--local", "--get", "core.hooksPath"
    )
    assert gestore.main(["uninstall", "--dry-run"]) == 0
    assert "DRY_RUN remove_directory=" in capsys.readouterr().out
    assert inventario() == iniziale
    assert config_iniziale == git(
        radice, "config", "--local", "--get", "core.hooksPath"
    )
    assert not profilo.exists()
    assert all(not puntatore.exists() for puntatore in puntatori)

    assert gestore.main(["uninstall"]) == 0
    assert not directory.exists()
    assert config_iniziale == git(
        radice, "config", "--local", "--get", "core.hooksPath"
    )


def test_disinstallazione_rifiuta_file_estranei_nella_directory_managed(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un file aggiunto da terzi impedisce una rimozione ricorsiva."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    venv = tmp_path / "venv-assente"
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv),
                "--python",
                str(venv / "bin/python"),
            ]
        )
        == 0
    )
    estraneo = radice / ".git/mersenne-uv/hook-personale"
    estraneo.write_text("non eliminare\n", encoding="utf-8")

    esito = gestore.main(["uninstall"])

    assert esito == 1
    assert estraneo.read_text(encoding="utf-8") == "non eliminare\n"
    assert (radice / ".git/mersenne-uv/hooks/post-commit").is_file()
    assert git(radice, "config", "--local", "--get", "core.hooksPath") == str(
        radice / ".git/mersenne-uv/hooks"
    )


def test_uv_assente_con_venv_presente_e_noop(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """L'assenza di uv non blocca un hook con un venv locale esistente."""
    radice = crea_repository(tmp_path / "repo")
    venv = tmp_path / "venv"
    venv.mkdir()
    (venv / "bin").mkdir()
    python = venv / "bin/python"
    python.write_text("interpreter marker\n", encoding="utf-8")
    prof = profilo(radice, venv, tmp_path / "uv-assente")
    monkeypatch.setattr(gestore.sys, "prefix", str(venv))
    monkeypatch.setenv("PATH", str(tmp_path / "path-vuoto"))

    esito = gestore.esegui_sincronizzazione(prof)

    assert esito is None
    assert not (tmp_path / "uv.log").exists()


@pytest.mark.parametrize("collisione", ["profilo", "venv", "python", "uv"])
def test_installazione_non_sovrascrive_file_o_symlink_estranei(
    gestore: Gestore,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    collisione: str,
) -> None:
    """Ogni nome riservato è preflightato, inclusi symlink interrotti."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    gitdir = radice / ".git"
    nomi = {
        "profilo": "mersenne-uv-profile.json",
        "venv": "mersenne-uv-venv",
        "python": "mersenne-uv-python",
        "uv": "mersenne-uv-uv",
    }
    percorso = gitdir / nomi[collisione]
    destinazione = tmp_path / "target-assente"
    percorso.symlink_to(destinazione)

    esito_dry_run = gestore.main(
        [
            "install",
            "--venv",
            str(tmp_path / "venv"),
            "--python",
            str(tmp_path / "venv/bin/python"),
            "--uv",
            str(tmp_path / "uv"),
            "--dry-run",
        ]
    )

    assert esito_dry_run == 1
    assert "collisione nel dry-run" in capsys.readouterr().err
    assert percorso.is_symlink()
    assert not (gitdir / "mersenne-uv").exists()

    esito = gestore.main(
        [
            "install",
            "--venv",
            str(tmp_path / "venv"),
            "--python",
            str(tmp_path / "venv/bin/python"),
            "--uv",
            str(tmp_path / "uv"),
        ]
    )

    assert esito == 1
    assert percorso.is_symlink()
    assert percorso.readlink() == destinazione
    assert not (gitdir / "mersenne-uv").exists()
    assert not gestore.valori_configurazione_locale(radice, "core.hooksPath")


def test_installazione_rifiuta_hooks_path_worktree_specifico(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una configurazione hooksPath per-worktree non viene sovrascritta."""
    radice = crea_repository(tmp_path / "repo")
    git(radice, "config", "--local", "extensions.worktreeConfig", "true")
    git(radice, "config", "--worktree", "core.hooksPath", "hooks-speciali")
    monkeypatch.chdir(radice)
    esito = gestore.main(
        [
            "install",
            "--venv",
            str(tmp_path / "venv"),
            "--python",
            str(tmp_path / "venv/bin/python"),
            "--uv",
            str(tmp_path / "uv"),
        ]
    )
    assert esito == 1
    assert (
        git(radice, "config", "--worktree", "--get", "core.hooksPath")
        == "hooks-speciali"
    )
    assert not (radice / ".git/mersenne-uv").exists()


def test_collisione_directory_managed_non_modifica_contenuto(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una directory omonima preesistente non viene adottata né svuotata."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    directory = radice / ".git/mersenne-uv"
    directory.mkdir()
    sentinella = directory / "foreign"
    sentinella.write_text("estraneo\n", encoding="utf-8")

    esito = gestore.main(
        [
            "install",
            "--venv",
            str(tmp_path / "venv"),
            "--uv",
            str(tmp_path / "uv"),
        ]
    )

    assert esito == 1
    assert sentinella.read_text(encoding="utf-8") == "estraneo\n"
    assert not gestore.valori_configurazione_locale(radice, "core.hooksPath")


def test_status_distingue_un_installazione_parziale(
    gestore: Gestore,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Uno stato lasciato a metà non viene dichiarato installato o assente."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    (radice / ".git/mersenne-uv").mkdir()
    assert gestore.main(["status"]) == 0
    output = capsys.readouterr().out
    assert "stato=parziale" in output
    assert "installato=false" in output


def test_install_riprende_dispatcher_pubblicato_prima_di_core_hookspath(
    gestore: Gestore,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Il retry completa solo un dispatcher integro con marker pending."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    venv = tmp_path / "venv"
    args = [
        "install",
        "--venv",
        str(venv),
        "--python",
        str(venv / "bin/python"),
    ]
    assert gestore.main(args) == 0
    gitdir = gestore.contesto_repository(radice)[1]
    managed = gestore.percorso_managed(gestore.contesto_repository(radice)[2])
    stato_path = managed / gestore.NOME_STATO
    stato = json.loads(stato_path.read_text(encoding="utf-8"))
    stato["install_pending"] = True
    stato_path.write_text(json.dumps(stato), encoding="utf-8")
    gestore.ripristina_configurazione(radice, [])

    assert gestore.main(["status"]) == 0
    assert "stato=parziale" in capsys.readouterr().out
    assert gestore.main(args) == 0
    assert (
        pathlib.Path(
            git(radice, "config", "--local", "--get", "core.hooksPath")
        )
        == managed / "hooks"
    )
    assert (
        json.loads(stato_path.read_text(encoding="utf-8"))["install_pending"]
        is False
    )
    assert gestore.percorso_profilo(gitdir).is_file()


def test_shell_noop_con_uv_assente_prima_di_python_non_eseguibile(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Docker-only salta prima di tentare un interprete configurato assente."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    venv = tmp_path / "venv-presente"
    venv.mkdir()
    python = venv / "bin/python"
    profilo_path = gestore.percorso_profilo(
        gestore.contesto_repository(radice)[1]
    )
    prof = profilo(radice, venv, tmp_path / "uv-assente")
    prof["original_local_hooks_path"] = []
    profilo_path.write_text(json.dumps(prof), encoding="utf-8")
    gitdir = gestore.contesto_repository(radice)[1]
    (gitdir / "mersenne-uv-venv").write_text(f"{venv}\n", encoding="utf-8")
    (gitdir / "mersenne-uv-python").write_text(f"{python}\n", encoding="utf-8")
    (gitdir / "mersenne-uv-uv").write_text(
        f"{tmp_path / 'uv-assente'}\n", encoding="utf-8"
    )
    managed = tmp_path / "managed"
    managed.mkdir()
    dispatcher = managed / "gestisci-hook-uv.py"
    dispatcher.write_text("#!/bin/sh\nexit 99\n", encoding="utf-8")
    dispatcher.chmod(0o755)
    wrapper = managed / "post-checkout"
    wrapper.write_text(
        gestore.contenuto_wrapper(
            "post-checkout", tmp_path / "delegate-missing", managed
        ).replace(
            shlex.quote(str(managed / "gestisci-hook-uv.py")),
            shlex.quote(str(dispatcher)),
        ),
        encoding="utf-8",
    )
    wrapper.chmod(0o755)
    percorso_path = tmp_path / "path"
    percorso_path.mkdir()
    git_bin = pathlib.Path(shutil.which("git") or "/usr/bin/git")
    (percorso_path / "git").symlink_to(git_bin)
    esito = subprocess.run(
        [str(wrapper), "old", "new", "1"],
        cwd=radice,
        env=ambiente_git({"PATH": str(percorso_path)}),
        capture_output=True,
        text=True,
        check=False,
    )

    assert esito.returncode == 0, esito.stderr
    assert "uv non disponibile" in esito.stderr
    assert "interprete configurato" not in esito.stderr


@pytest.mark.parametrize("uv_configurato", [False, True])
def test_shell_noop_con_venv_assente(
    gestore: Gestore,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    uv_configurato: bool,
) -> None:
    """Un venv assente è un no-op con uv presente o assente."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    venv = tmp_path / "venv-assente"
    uv = (
        crea_uv_finto(tmp_path / "uv-bin/uv", tmp_path / "uv.log")
        if uv_configurato
        else tmp_path / "uv-assente"
    )
    prof = profilo(radice, venv, uv)
    prof["original_local_hooks_path"] = []
    gitdir = gestore.contesto_repository(radice)[1]
    gestore.percorso_profilo(gitdir).write_text(
        json.dumps(prof), encoding="utf-8"
    )
    (gitdir / "mersenne-uv-venv").write_text(f"{venv}\n", encoding="utf-8")
    (gitdir / "mersenne-uv-python").write_text(
        f"{venv / 'bin/python'}\n", encoding="utf-8"
    )
    (gitdir / "mersenne-uv-uv").write_text(f"{uv}\n", encoding="utf-8")
    managed = tmp_path / "managed"
    managed.mkdir()
    (managed / "gestisci-hook-uv.py").write_bytes(PERCORSO_GESTORE.read_bytes())
    wrapper = managed / "post-checkout"
    wrapper.write_text(
        gestore.contenuto_wrapper(
            "post-checkout", tmp_path / "missing-delegate", managed
        ),
        encoding="utf-8",
    )
    wrapper.chmod(0o755)

    esito = subprocess.run(
        [str(wrapper), "old", "new", "1"],
        cwd=radice,
        env=ambiente_git(),
        capture_output=True,
        text=True,
        check=False,
    )

    assert esito.returncode == 0, esito.stderr
    assert "venv locale assente" in esito.stderr
    assert not (tmp_path / "uv.log").exists()


def test_interprete_non_eseguibile_con_uv_presente_fallisce(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Con uv disponibile un venv presente ma danneggiato è diagnosticato."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    venv = tmp_path / "venv"
    venv.mkdir()
    python = venv / "bin/python"
    python.parent.mkdir()
    python.write_text("non eseguibile\n", encoding="utf-8")
    uv = crea_uv_finto(tmp_path / "bin/uv", tmp_path / "uv.log")
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv),
                "--python",
                str(python),
                "--uv",
                str(uv),
            ]
        )
        == 0
    )
    hooks = pathlib.Path(
        git(radice, "config", "--local", "--get", "core.hooksPath")
    )
    wrapper = hooks / "post-checkout"

    esito = subprocess.run(
        [str(wrapper), "old", "new", "1"],
        cwd=radice,
        env=ambiente_git({"PATH": os.environ["PATH"]}),
        capture_output=True,
        text=True,
        check=False,
    )

    assert esito.returncode == 1
    assert "interprete configurato assente" in esito.stderr


def test_hook_globale_compone_prek_e_cleaner_senza_duplicarli(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Il dispatcher delega una sola volta wrapper globale, Prek e cleaner."""
    radice = crea_repository(tmp_path / "repo")
    hooks_globali = tmp_path / "hooks-globali"
    hooks_globali.mkdir()
    log = tmp_path / "hook-order.log"
    log_shell = shlex.quote(str(log))
    locale = radice / ".git/hooks/pre-commit"
    locale.parent.mkdir(parents=True, exist_ok=True)
    locale.write_text(
        f"#!/bin/sh\nprintf 'prek:%s\\n' \"$*\" >> {log_shell}\n",
        encoding="utf-8",
    )
    locale.chmod(0o755)
    precommit = hooks_globali / "pre-commit"
    precommit.write_text(
        "#!/bin/sh\n"
        f"echo global >> {log_shell}\n"
        "ROOT=$(git rev-parse --show-toplevel)\n"
        '"$ROOT/.git/hooks/pre-commit" "$@"\n'
        f"echo cleaner >> {log_shell}\n",
        encoding="utf-8",
    )
    precommit.chmod(0o755)
    globale = tmp_path / "gitconfig"
    globale.write_text(
        f"[core]\n\thooksPath = {hooks_globali}\n", encoding="utf-8"
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(globale))
    monkeypatch.chdir(radice)
    venv = tmp_path / "venv-assente"
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv),
                "--python",
                str(venv / "bin/python"),
            ]
        )
        == 0
    )
    hooks_path = pathlib.Path(
        git(radice, "config", "--local", "--get", "core.hooksPath")
    )

    subprocess.run(
        [str(hooks_path / "pre-commit"), "--stage", "commit"],
        cwd=radice,
        env=ambiente_git({"GIT_CONFIG_GLOBAL": str(globale)}),
        check=True,
    )

    assert log.read_text(encoding="utf-8").splitlines() == [
        "global",
        "prek:--stage commit",
        "cleaner",
    ]
    assert gestore.main(["uninstall"]) == 0


def test_rimozione_primo_worktree_preserva_dispatcher_del_secondo(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La config comune resta fino alla rimozione dell'ultimo profilo."""
    radice = crea_repository(tmp_path / "repo")
    secondo = tmp_path / "wt2"
    git(radice, "worktree", "add", "-qb", "secondo", str(secondo))
    uv_log = tmp_path / "uv.log"
    uv_log.touch()
    uv = crea_uv_finto(tmp_path / "bin/uv", uv_log)
    venv1 = crea_venv_minimo(tmp_path / "venv1")
    venv2 = crea_venv_minimo(tmp_path / "venv2")
    monkeypatch.chdir(radice)
    for venv in (venv1,):
        assert (
            gestore.main(
                [
                    "install",
                    "--venv",
                    str(venv),
                    "--python",
                    str(venv / "bin/python"),
                    "--uv",
                    str(uv),
                ]
            )
            == 0
        )
    monkeypatch.chdir(secondo)
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv2),
                "--python",
                str(venv2 / "bin/python"),
                "--uv",
                str(uv),
            ]
        )
        == 0
    )
    monkeypatch.chdir(radice)
    assert gestore.main(["uninstall"]) == 0
    hooks = pathlib.Path(
        git(secondo, "config", "--local", "--get", "core.hooksPath")
    )
    assert hooks.is_dir()
    before = len(uv_log.read_text(encoding="utf-8").splitlines())
    git(secondo, "switch", "-c", "sync-after-uninstall")
    after = len(uv_log.read_text(encoding="utf-8").splitlines())
    assert after > before
    monkeypatch.chdir(secondo)
    assert gestore.main(["uninstall"]) == 0
    assert not (radice / ".git/mersenne-uv").exists()
    assert gestore.valori_configurazione_locale(secondo, "core.hooksPath") == []


@pytest.mark.parametrize("forma", ["directory_vuota", "hooks_symlink"])
def test_uninstall_rifiuta_directory_estranee_e_hooks_symlink(
    gestore: Gestore,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    forma: str,
) -> None:
    """L'inventario include directory vuote e rifiuta hooks simbolica."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    venv = tmp_path / "venv"
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv),
                "--python",
                str(venv / "bin/python"),
            ]
        )
        == 0
    )
    managed = radice / ".git/mersenne-uv"
    if forma == "directory_vuota":
        estranea = managed / "directory-estranea"
        estranea.mkdir()
    else:
        hooks = managed / "hooks"
        destinazione = tmp_path / "hooks-salvata"
        hooks.rename(destinazione)
        hooks.symlink_to(destinazione, target_is_directory=True)
        estranea = destinazione
    assert gestore.main(["uninstall"]) == 1
    assert estranea.exists()
    assert managed.exists()


@pytest.mark.parametrize("forma", ["contenuto", "symlink"])
def test_wrapper_non_esegue_il_puntatore_python_prima_della_validazione(
    gestore: Gestore,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    forma: str,
) -> None:
    """Un puntatore ostile viene rifiutato dal bootstrap senza esecuzione."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    uv_log = tmp_path / "uv.log"
    uv = crea_uv_finto(tmp_path / "bin/uv", uv_log)
    venv = crea_venv_minimo(tmp_path / "venv")
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv),
                "--python",
                str(venv / "bin/python"),
                "--uv",
                str(uv),
            ]
        )
        == 0
    )
    gitdir = gestore.contesto_repository(radice)[1]
    marker = tmp_path / "python-eseguito"
    malicious = tmp_path / "python-ostile"
    malicious.write_text(
        f"#!/bin/sh\nprintf executed > {shlex.quote(str(marker))}\n",
        encoding="utf-8",
    )
    malicious.chmod(0o755)
    pointer = gitdir / "mersenne-uv-python"
    if forma == "symlink":
        pointer.unlink()
        pointer.symlink_to(malicious)
    else:
        pointer.write_text(f"{malicious}\n", encoding="utf-8")
    hook = (
        pathlib.Path(
            git(radice, "config", "--local", "--get", "core.hooksPath")
        )
        / "post-checkout"
    )
    esito = subprocess.run(
        [str(hook), "old", "new", "1"],
        cwd=radice,
        env=ambiente_git(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert esito.returncode == 1
    assert any(
        messaggio in esito.stderr
        for messaggio in (
            "puntatore esterno modificato",
            "puntatore simbolico non autorizzato",
        )
    )
    assert not marker.exists()
    assert not uv_log.exists()


def test_installazioni_concorrenti_non_condividono_lo_stesso_venv(
    tmp_path: pathlib.Path,
) -> None:
    """Il lock comune serializza il controllo del venv condiviso."""
    radice = crea_repository(tmp_path / "repo")
    secondo = tmp_path / "wt2"
    git(radice, "worktree", "add", "-qb", "secondo", str(secondo))
    venv = tmp_path / "venv-condiviso"
    release = tmp_path / "release"
    child = tmp_path / "child.py"
    child.write_text(
        "import os, pathlib, subprocess, sys, time\n"
        "while not pathlib.Path(os.environ['M611B_RELEASE']).exists():\n"
        "    time.sleep(0.005)\n"
        "result = subprocess.run([sys.executable, os.environ['M611B_MANAGER'], "
        "'install', '--venv', os.environ['M611B_VENV'], '--python', "
        "os.environ['M611B_PYTHON'], '--uv', os.environ['M611B_UV']], "
        "cwd=os.getcwd(), capture_output=True, text=True)\n"
        "print(result.stdout, end='')\n"
        "print(result.stderr, end='', file=sys.stderr)\n"
        "raise SystemExit(result.returncode)\n",
        encoding="utf-8",
    )
    env = ambiente_git(
        {
            "M611B_MANAGER": str(PERCORSO_GESTORE),
            "M611B_VENV": str(venv),
            "M611B_PYTHON": str(venv / "bin/python"),
            "M611B_UV": str(tmp_path / "uv"),
            "M611B_RELEASE": str(release),
        }
    )
    processes = [
        subprocess.Popen(
            [sys.executable, str(child)],
            cwd=worktree,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for worktree in (radice, secondo)
    ]
    release.touch()
    results = [
        (*process.communicate(timeout=20), process.returncode)
        for process in processes
    ]
    assert sorted(result[2] for result in results) == [0, 1]
    profiles = list((radice / ".git").glob("**/mersenne-uv-profile.json"))
    assert len(profiles) == 1


def test_pull_e_merge_reali_invocano_dispatcher_sul_worktree_attivo(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pull con merge e merge locale completano e raggiungono uv nel hook."""
    radice = crea_repository(tmp_path / "repo")
    remote = tmp_path / "remote.git"
    partner = tmp_path / "partner"
    git(radice, "clone", "--bare", str(radice), str(remote))
    git(radice, "remote", "add", "origin", str(remote))
    git(radice, "push", "-u", "origin", "main")
    git(radice, "clone", str(remote), str(partner))
    git(partner, "config", "user.name", "Test")
    git(partner, "config", "user.email", "test@example.invalid")
    uv_log = tmp_path / "uv.log"
    uv_log.touch()
    uv = crea_uv_finto(tmp_path / "bin/uv", uv_log)
    venv = crea_venv_minimo(tmp_path / "venv")
    monkeypatch.chdir(radice)
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv),
                "--python",
                str(venv / "bin/python"),
                "--uv",
                str(uv),
            ]
        )
        == 0
    )
    commit_file(partner, "backend/pyproject.toml", '[project]\nname="remote"\n')
    git(partner, "push", "origin", "main")
    commit_file(radice, "local-note.txt", "local\n")
    prima_pull = len(uv_log.read_text(encoding="utf-8").splitlines())
    git(radice, "pull", "--no-rebase")
    dopo_pull = len(uv_log.read_text(encoding="utf-8").splitlines())
    assert dopo_pull > prima_pull
    git(radice, "switch", "-c", "merge-source")
    commit_file(radice, "merge-note.txt", "merge\n")
    git(radice, "switch", "main")
    prima_merge = len(uv_log.read_text(encoding="utf-8").splitlines())
    git(radice, "merge", "--no-ff", "merge-source", "-m", "merge test")
    dopo_merge = len(uv_log.read_text(encoding="utf-8").splitlines())
    assert dopo_merge > prima_merge


def test_uninstall_attende_la_sync_attiva_senza_rimuovere_il_dispatcher(
    gestore: Gestore, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La sync mantiene il lock comune fino al termine prima dell'uninstall."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    started = tmp_path / "sync-started"
    release = tmp_path / "sync-release"
    uv = tmp_path / "bin/uv"
    uv.parent.mkdir()
    uv.write_text(
        "#!/bin/sh\n"
        f'if [ "$1" = sync ]; then touch {shlex.quote(str(started))}; '
        f"while [ ! -e {shlex.quote(str(release))} ]; do sleep 0.01; done; fi\n"
        "exit 0\n",
        encoding="utf-8",
    )
    uv.chmod(0o755)
    venv = crea_venv_minimo(tmp_path / "venv")
    assert (
        gestore.main(
            [
                "install",
                "--venv",
                str(venv),
                "--python",
                str(venv / "bin/python"),
                "--uv",
                str(uv),
            ]
        )
        == 0
    )
    hooks = pathlib.Path(
        git(radice, "config", "--local", "--get", "core.hooksPath")
    )
    dispatch = subprocess.Popen(
        [str(hooks / "post-checkout"), "old", "new", "1"],
        cwd=radice,
        env=ambiente_git(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 5
    while not started.exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert started.exists()
    uninstall = subprocess.Popen(
        [sys.executable, str(PERCORSO_GESTORE), "uninstall"],
        cwd=radice,
        env=ambiente_git(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    time.sleep(0.1)
    assert gestore.percorso_profilo(
        gestore.contesto_repository(radice)[1]
    ).exists()
    assert hooks.is_dir()
    release.touch()
    _, dispatch_stderr = dispatch.communicate(timeout=10)
    _, uninstall_stderr = uninstall.communicate(timeout=10)
    assert dispatch.returncode == 0, dispatch_stderr
    assert uninstall.returncode == 0, uninstall_stderr
    assert not (radice / ".git/mersenne-uv").exists()


def test_stato_parziale_con_stage_interrotto_non_viene_rimosso_alla_cieca(
    gestore: Gestore,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Uno stage senza stato completo è segnalato e preservato per ispezione."""
    radice = crea_repository(tmp_path / "repo")
    monkeypatch.chdir(radice)
    staging = radice / ".git/.mersenne-uv-install-interrotto"
    staging.mkdir()
    sentinella = staging / "foreign-or-partial"
    sentinella.write_text("preservare\n", encoding="utf-8")

    assert gestore.main(["status"]) == 0

    assert "stato=parziale" in capsys.readouterr().out
    assert sentinella.read_text(encoding="utf-8") == "preservare\n"
