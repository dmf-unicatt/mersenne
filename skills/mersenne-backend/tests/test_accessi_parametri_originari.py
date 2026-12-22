# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica i limiti di accesso ai campi originari revisionabili."""

import subprocess
import sys
import typing

import pytest

if typing.TYPE_CHECKING:
    import collections.abc
    import pathlib

FAMIGLIE = [
    ("Gara", "persistenza.gara.Gara", "durata_secondi", "RevisioneGara"),
    ("Problema", "persistenza.problema.Problema", "num", "RevisioneProblema"),
    ("Squadra", "persistenza.squadra.Squadra", "nome", "RevisioneSquadra"),
    (
        "Consegna",
        "persistenza.consegna.Consegna",
        "corretta",
        "RevisioneConsegna",
    ),
    ("Jolly", "persistenza.jolly.Jolly", "problema_id", "RevisioneJolly"),
    (
        "BonusManuale",
        "persistenza.bonus_manuale.BonusManuale",
        "punti",
        "RevisioneBonusManuale",
    ),
]


def scrivi(percorso: pathlib.Path, sorgente: str) -> pathlib.Path:
    """Scrive un modulo temporaneo nella cartella richiesta dal caso."""
    percorso.parent.mkdir(parents=True, exist_ok=True)
    percorso.write_text(sorgente, encoding="utf-8")
    return percorso


def esegui_checker_con_radice(
    script: pathlib.Path, radice: pathlib.Path, percorso: str, cwd: pathlib.Path
) -> subprocess.CompletedProcess[str]:
    """Invoca il codice reale del checker con una radice di prova esplicita."""
    codice = (
        "import pathlib, runpy, sys\n"
        "namespace = runpy.run_path(sys.argv[1], run_name='test_checker')\n"
        "errori = namespace['controlla_file'](\n"
        "    sys.argv[3], pathlib.Path(sys.argv[2])\n"
        ")\n"
        "print('\\n'.join(errori))\n"
        "sys.exit(1 if errori else 0)\n"
    )
    return subprocess.run(
        [sys.executable, "-c", codice, str(script), str(radice), percorso],
        cwd=cwd,
        capture_output=True,
        check=False,
        text=True,
    )


@pytest.mark.parametrize("modello,annotazione,campo,_revisione", FAMIGLIE)
def test_accesso_originario_fuori_proiezione_rifiutato(
    modello: str,
    annotazione: str,
    campo: str,
    _revisione: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Il controllo copre campi revisionabili delle sei famiglie."""
    percorso = scrivi(
        tmp_path / "lettura.py",
        f"def leggi(oggetto: {annotazione}):\n    return oggetto.{campo}\n",
    )
    risultato = esegui_script(
        "verifica-accessi-parametri-originari.py", str(percorso)
    )
    assert risultato.returncode == 1
    assert f"{modello}.{campo}" in risultato.stdout
    assert "fuori dalla proiezione" in risultato.stdout


@pytest.mark.parametrize("modello,annotazione,campo,_revisione", FAMIGLIE[:3])
def test_accessi_ammessi_nelle_proiezioni_di_parametri(
    modello: str,
    annotazione: str,
    campo: str,
    _revisione: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Consente i campi configurati nelle tre proiezioni di parametri."""
    percorso_file = f"{modello.lower()}.py"
    nome_funzione = f"proietta_{modello.lower()}"
    percorso = scrivi(
        tmp_path / percorso_file,
        f"def {nome_funzione}(oggetto: {annotazione}):\n"
        f"    return oggetto.{campo}\n",
    )
    risultato = esegui_script(
        "verifica-accessi-parametri-originari.py", str(percorso)
    )
    assert risultato.returncode == 0, risultato.stdout + risultato.stderr


@pytest.mark.parametrize("_modello,annotazione,campo,revisione", FAMIGLIE[3:])
def test_accessi_ammessi_nelle_proiezioni_operazioni(
    _modello: str,
    annotazione: str,
    campo: str,
    revisione: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """La revisione della stessa famiglia identifica il contesto proiettato."""
    percorso = scrivi(
        tmp_path / "proiezione_operativa.py",
        f"def proietta(oggetto: {annotazione}, revisione: {revisione}):\n"
        f"    return oggetto.{campo}\n",
    )
    risultato = esegui_script(
        "verifica-accessi-parametri-originari.py", str(percorso)
    )
    assert risultato.returncode == 0, risultato.stdout + risultato.stderr


def test_accesso_api_autorizzato_solo_con_commento_immediato(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    radice_repository: pathlib.Path,
    tmp_path: pathlib.Path,
) -> None:
    """Accetta le due verifiche reali dal cwd e dal percorso assoluto."""
    percorso = radice_repository / "backend/tests/base/api/test_gara.py"
    risultato_assoluto = esegui_script(
        "verifica-accessi-parametri-originari.py", str(percorso), cwd=tmp_path
    )
    risultato_relativo = esegui_script(
        "verifica-accessi-parametri-originari.py",
        "backend/tests/base/api/test_gara.py",
        cwd=tmp_path,
    )
    assert risultato_assoluto.returncode == 0, (
        risultato_assoluto.stdout + risultato_assoluto.stderr
    )
    assert risultato_relativo.returncode == 0, (
        risultato_relativo.stdout + risultato_relativo.stderr
    )


def test_accesso_api_senza_commento_autorizzativo_rifiutato(
    radice_repository: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    """Rifiuta un accesso privo di marker nel perimetro API legittimo."""
    radice = tmp_path / "repository"
    percorso = scrivi(
        radice / "backend/tests/base/api/test_gara.py",
        "def verifica(gara: persistenza.gara.Gara):\n"
        "    return gara.durata_secondi\n",
    )
    risultato = esegui_checker_con_radice(
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py",
        radice,
        str(percorso),
        tmp_path,
    )
    assert risultato.returncode == 1
    assert "Gara.durata_secondi" in risultato.stdout


def test_accesso_api_autorizzato_con_riferimento_relativo_e_assoluto(
    radice_repository: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    """Risolve allo stesso modo i due riferimenti allo stesso test API."""
    radice = tmp_path / "repository"
    percorso = scrivi(
        radice / "backend/tests/base/api/test_immutabilita.py",
        "def verifica(gara: persistenza.gara.Gara):\n"
        "    # accesso-parametro-originario-consentito\n"
        "    return gara.durata_secondi\n",
    )
    script = (
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py"
    )
    relativo = "backend/tests/base/api/test_immutabilita.py"
    risultato_relativo = esegui_checker_con_radice(
        script, radice, relativo, tmp_path
    )
    risultato_assoluto = esegui_checker_con_radice(
        script, radice, str(percorso), tmp_path
    )
    assert risultato_relativo.returncode == 0, risultato_relativo.stdout
    assert risultato_assoluto.returncode == 0, risultato_assoluto.stdout


def test_marker_superfluo_su_istanza_creata_viene_segnalato(
    radice_repository: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    """Segnala il marker se l'accesso è già ammesso nel flusso corrente."""
    radice = tmp_path / "repository"
    percorso = scrivi(
        radice / "backend/tests/base/api/test_immutabilita.py",
        "async def verifica():\n"
        "    gara = await persistenza.gara.Gara.create()\n"
        "    # accesso-parametro-originario-consentito: motivazione valida\n"
        "    return gara.durata_secondi\n",
    )
    risultato = esegui_checker_con_radice(
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py",
        radice,
        str(percorso),
        tmp_path,
    )
    assert risultato.returncode == 1
    assert "commento autorizzativo orfano" in risultato.stdout
    assert "fuori dalla proiezione" not in risultato.stdout


@pytest.mark.parametrize(
    "percorso_relativo",
    [
        "backend/src/mersenne_backend/api/route.py",
        "backend/benchmarks/api/controllo.py",
        "backend/tests/dominio/api/test_dominio.py",
        "backend/tests/api/test_gara.py",
        "backend/tests-like/api/test_ingannevole.py",
    ],
)
def test_marker_fuori_dai_test_api_autorizzati_rifiutato(
    radice_repository: pathlib.Path,
    tmp_path: pathlib.Path,
    percorso_relativo: str,
) -> None:
    """Il nome api o tests nel percorso non basta a concedere l'eccezione."""
    radice = tmp_path / "repository"
    percorso = scrivi(
        radice / percorso_relativo,
        "# accesso-parametro-originario-consentito\n",
    )
    risultato = esegui_checker_con_radice(
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py",
        radice,
        str(percorso),
        tmp_path,
    )
    assert risultato.returncode == 1
    assert "fuori dal perimetro backend/tests/base/api" in risultato.stdout


def test_accesso_nel_codice_api_non_autorizzato_dal_marker(
    radice_repository: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    """Il marker non autorizza lo stesso accesso nel codice applicativo."""
    radice = tmp_path / "repository"
    percorso = scrivi(
        radice / "backend/src/mersenne_backend/api/route.py",
        "def leggi(oggetto: persistenza.gara.Gara):\n"
        "    # accesso-parametro-originario-consentito\n"
        "    return oggetto.durata_secondi\n",
    )
    risultato = esegui_checker_con_radice(
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py",
        radice,
        str(percorso),
        tmp_path,
    )
    assert risultato.returncode == 1
    assert "fuori dal perimetro backend/tests/base/api" in risultato.stdout
    assert "Gara.durata_secondi" in risultato.stdout


def test_marker_su_percorso_esterno_rifiutato(
    radice_repository: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    """Un percorso assoluto esterno al repository non eredita l'eccezione."""
    radice = tmp_path / "repository"
    percorso = scrivi(
        tmp_path / "api" / "test_esterno.py",
        "# accesso-parametro-originario-consentito\n",
    )
    risultato = esegui_checker_con_radice(
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py",
        radice,
        str(percorso),
        tmp_path,
    )
    assert risultato.returncode == 1
    assert "fuori dal perimetro backend/tests/base/api" in risultato.stdout


@pytest.mark.parametrize(
    "sorgente",
    [
        "def leggi(oggetto: persistenza.gara.Gara):\n"
        '    marker = "accesso-parametro-originario-consentito"\n'
        "    return oggetto.durata_secondi\n",
        "def leggi(oggetto: persistenza.gara.Gara):\n"
        '    """accesso-parametro-originario-consentito"""\n'
        "    return oggetto.durata_secondi\n",
        "def leggi(oggetto: persistenza.gara.Gara):\n"
        '    testo = """\n'
        "    accesso-parametro-originario-consentito\n"
        '    """\n'
        "    return oggetto.durata_secondi\n",
    ],
)
def test_stringhe_e_docstring_non_autorizzano_accessi(
    radice_repository: pathlib.Path, tmp_path: pathlib.Path, sorgente: str
) -> None:
    """Solo token COMMENT possono autorizzare la lettura originaria."""
    radice = tmp_path / "repository"
    percorso = scrivi(
        radice / "backend/tests/base/api/test_immutabilita.py", sorgente
    )
    risultato = esegui_checker_con_radice(
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py",
        radice,
        str(percorso),
        tmp_path,
    )
    assert risultato.returncode == 1
    assert "Gara.durata_secondi" in risultato.stdout


@pytest.mark.parametrize(
    "commento,spaziatura,diagnostica",
    [
        (
            "# accesso-parametro-originario-consentito per comodità",
            "",
            "non conforme alla formulazione",
        ),
        (
            "# accesso-parametro-originario-consentito",
            "\n",
            "senza un'istruzione immediatamente successiva",
        ),
        ("# accesso-parametro-originario-consentito", "", "orfano"),
    ],
)
def test_marker_malformato_orfano_o_non_immediato_rifiutato(
    radice_repository: pathlib.Path,
    tmp_path: pathlib.Path,
    commento: str,
    spaziatura: str,
    diagnostica: str,
) -> None:
    """Rifiuta marker non esatti o non associati a una lettura."""
    radice = tmp_path / "repository"
    if diagnostica == "orfano":
        sorgente = (
            "def verifica(gara: persistenza.gara.Gara):\n"
            f"    {commento}\n"
            "    nome = 'nessuna lettura'\n"
            "    return nome\n"
        )
    else:
        sorgente = (
            "def verifica(gara: persistenza.gara.Gara):\n"
            f"    {commento}\n"
            f"{spaziatura}    return gara.durata_secondi\n"
        )
    percorso = scrivi(
        radice / "backend/tests/base/api/test_immutabilita.py", sorgente
    )
    risultato = esegui_checker_con_radice(
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py",
        radice,
        str(percorso),
        tmp_path,
    )
    assert risultato.returncode == 1
    assert diagnostica in risultato.stdout


def test_marker_precede_istruzione_diversa_non_autorizza_la_successiva(
    radice_repository: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    """Il marker vale solo per la singola istruzione che segue."""
    radice = tmp_path / "repository"
    percorso = scrivi(
        radice / "backend/tests/base/api/test_immutabilita.py",
        "def verifica(gara: persistenza.gara.Gara):\n"
        "    # accesso-parametro-originario-consentito\n"
        "    nome = 'Squadra'\n"
        "    return gara.durata_secondi\n",
    )
    risultato = esegui_checker_con_radice(
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py",
        radice,
        str(percorso),
        tmp_path,
    )
    assert risultato.returncode == 1
    assert "orfano" in risultato.stdout
    assert "Gara.durata_secondi" in risultato.stdout


def test_marker_duplicato_viene_segnalato(
    radice_repository: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    """Un marker duplicato non autorizza due istruzioni o resta orfano."""
    radice = tmp_path / "repository"
    percorso = scrivi(
        radice / "backend/tests/base/api/test_immutabilita.py",
        "def verifica(gara: persistenza.gara.Gara):\n"
        "    # accesso-parametro-originario-consentito\n"
        "    # accesso-parametro-originario-consentito\n"
        "    return gara.durata_secondi\n",
    )
    risultato = esegui_checker_con_radice(
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py",
        radice,
        str(percorso),
        tmp_path,
    )
    assert risultato.returncode == 1
    assert "duplicato" in risultato.stdout
    assert "Gara.durata_secondi" not in risultato.stdout


def test_marker_con_indentazione_diversa_rifiutato(
    radice_repository: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    """L'indentazione del marker deve coincidere con quella dell'assert."""
    radice = tmp_path / "repository"
    percorso = scrivi(
        radice / "backend/tests/base/api/test_immutabilita.py",
        "def verifica(gara: persistenza.gara.Gara):\n"
        "    if True:\n"
        "    # accesso-parametro-originario-consentito\n"
        "        return gara.durata_secondi\n",
    )
    risultato = esegui_checker_con_radice(
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py",
        radice,
        str(percorso),
        tmp_path,
    )
    assert risultato.returncode == 1
    assert "indentazione diversa" in risultato.stdout
    assert "Gara.durata_secondi" in risultato.stdout


def test_marker_inline_non_e_autonomo(
    radice_repository: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    """Un commento a fine istruzione non è un'autorizzazione autonoma."""
    radice = tmp_path / "repository"
    percorso = scrivi(
        radice / "backend/tests/base/api/test_immutabilita.py",
        "def verifica(gara: persistenza.gara.Gara):\n"
        "    nome = 'Squadra'  # accesso-parametro-originario-consentito\n"
        "    return gara.durata_secondi\n",
    )
    risultato = esegui_checker_con_radice(
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py",
        radice,
        str(percorso),
        tmp_path,
    )
    assert risultato.returncode == 1
    assert "deve essere autonomo" in risultato.stdout
    assert "Gara.durata_secondi" in risultato.stdout


def test_percorso_simbolico_non_estende_il_perimetro(
    radice_repository: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    """Un symlink nell'API che punta al codice non è un test autorizzato."""
    radice = tmp_path / "repository"
    destinazione = scrivi(
        radice / "backend/src/mersenne_backend/api/route.py",
        "# accesso-parametro-originario-consentito\n",
    )
    percorso = radice / "backend/tests/base/api/test_symlink.py"
    percorso.parent.mkdir(parents=True, exist_ok=True)
    percorso.symlink_to(destinazione)
    risultato = esegui_checker_con_radice(
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py",
        radice,
        str(percorso),
        tmp_path,
    )
    assert risultato.returncode == 1
    assert "fuori dal perimetro backend/tests/base/api" in risultato.stdout


@pytest.mark.parametrize(
    "sorgente,diagnostica",
    [
        ("def non_valida():\n    return )\n", "errore di sintassi"),
        ('valore = """stringa incompleta\n', "errore di tokenizzazione"),
    ],
)
def test_errori_di_sintassi_e_tokenizzazione_falliti(
    radice_repository: pathlib.Path,
    tmp_path: pathlib.Path,
    sorgente: str,
    diagnostica: str,
) -> None:
    """Gli errori che impediscono l'analisi producono exit code negativo."""
    radice = tmp_path / "repository"
    percorso = scrivi(
        radice / "backend/tests/base/api/test_sintassi.py", sorgente
    )
    risultato = esegui_checker_con_radice(
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py",
        radice,
        str(percorso),
        tmp_path,
    )
    assert risultato.returncode == 1
    assert diagnostica in risultato.stdout


def test_errori_di_lettura_e_decodifica_falliscono(
    radice_repository: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    """Un percorso non file o un sorgente non UTF-8 non passa inosservato."""
    radice = tmp_path / "repository"
    directory = radice / "backend/tests/base/api/directory.py"
    directory.mkdir(parents=True)
    errore_lettura = esegui_checker_con_radice(
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py",
        radice,
        str(directory),
        tmp_path,
    )
    assert errore_lettura.returncode == 1
    assert "errore di lettura" in errore_lettura.stdout

    sorgente_non_utf8 = radice / "backend/tests/base/api/non_utf8.py"
    sorgente_non_utf8.parent.mkdir(parents=True, exist_ok=True)
    sorgente_non_utf8.write_bytes(b"\xff\xfe")
    errore_decodifica = esegui_checker_con_radice(
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py",
        radice,
        str(sorgente_non_utf8),
        tmp_path,
    )
    assert errore_decodifica.returncode == 1
    assert "errore di lettura" in errore_decodifica.stdout


def test_file_non_leggibile_fallisce_con_diagnostica(
    radice_repository: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    """Propaga un errore operativo di lettura su un file regolare."""
    radice = tmp_path / "repository"
    percorso = scrivi(
        radice / "backend/tests/base/api/test_non_leggibile.py", "valore = 1\n"
    )
    script = (
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py"
    )
    codice = (
        "import pathlib, runpy, sys\n"
        "namespace = runpy.run_path(sys.argv[1], run_name='test_checker')\n"
        "destinazione = pathlib.Path(sys.argv[4]).resolve()\n"
        "lettura_originale = pathlib.Path.read_text\n"
        "def leggi(percorso, *args, **kwargs):\n"
        "    if percorso.resolve() == destinazione:\n"
        "        raise PermissionError('accesso negato di prova')\n"
        "    return lettura_originale(percorso, *args, **kwargs)\n"
        "pathlib.Path.read_text = leggi\n"
        "errori = namespace['controlla_file'](\n"
        "    sys.argv[3], pathlib.Path(sys.argv[2])\n"
        ")\n"
        "print('\\n'.join(errori))\n"
        "sys.exit(1 if errori else 0)\n"
    )
    risultato = subprocess.run(
        [
            sys.executable,
            "-c",
            codice,
            str(script),
            str(radice),
            str(percorso),
            str(percorso),
        ],
        cwd=tmp_path,
        capture_output=True,
        check=False,
        text=True,
    )
    assert risultato.returncode == 1
    assert "errore di lettura: PermissionError" in risultato.stdout


def test_istanza_creata_nel_flusso_corrente_e_ammessa(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Non tratta come parametri originari i campi di una nuova istanza."""
    percorso = scrivi(
        tmp_path / "creazione.py",
        "async def crea():\n"
        "    gara = await persistenza.gara.Gara.create()\n"
        "    return gara.durata_secondi\n",
    )
    risultato = esegui_script(
        "verifica-accessi-parametri-originari.py", str(percorso)
    )
    assert risultato.returncode == 0, risultato.stdout + risultato.stderr


@pytest.mark.parametrize("metodo", ["registra", "crea_importato"])
def test_istanza_registrata_nel_flusso_corrente_e_ammessa(
    metodo: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Gli ingressi evento autorizzati restituiscono una nuova istanza."""
    percorso = scrivi(
        tmp_path / "creazione.py",
        "async def crea():\n"
        f"    consegna = await persistenza.consegna.Consegna.{metodo}()\n"
        "    return consegna.risposta_consegnata\n",
    )
    risultato = esegui_script(
        "verifica-accessi-parametri-originari.py", str(percorso)
    )
    assert risultato.returncode == 0, risultato.stdout + risultato.stderr


@pytest.mark.parametrize(
    ("nome_funzione", "atteso"),
    [
        ("test_classifica_applica_la_crescita_temporale_del_problema", 0),
        ("test_qualunque_altro_nome", 1),
    ],
)
def test_origine_persistita_ammessa_solo_nel_regressivo_specifico(
    nome_funzione: str,
    atteso: int,
    radice_repository: pathlib.Path,
    tmp_path: pathlib.Path,
) -> None:
    """La lettura raw dei test resta limitata all'asserzione nominata."""
    radice = tmp_path / "repository"
    percorso = scrivi(
        radice / "backend/tests/base/persistenza/test_punteggio_persistenza.py",
        f"async def {nome_funzione}():\n"
        "    consegna = await persistenza.consegna.Consegna.get(id=1)\n"
        "    return consegna.risposta_consegnata\n",
    )
    risultato = esegui_checker_con_radice(
        radice_repository
        / "skills/mersenne-backend/verifica-accessi-parametri-originari.py",
        radice,
        str(percorso),
        tmp_path,
    )
    assert risultato.returncode == atteso, risultato.stdout + risultato.stderr
