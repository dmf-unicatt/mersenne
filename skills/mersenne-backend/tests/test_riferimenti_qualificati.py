# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica riferimenti qualificati e ambito dell'eccezione autorizzativa."""

import importlib.util
import pathlib
import tokenize
import typing

import pytest

if typing.TYPE_CHECKING:
    import collections.abc
    import subprocess
    import types


@pytest.fixture
def checker_qualificati(
    radice_repository: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
) -> types.ModuleType:
    """Carica il checker reale con una radice temporanea per i test."""
    script = (
        radice_repository
        / "skills/mersenne-backend/verifica-riferimenti-qualificati.py"
    )
    spec = importlib.util.spec_from_file_location("checker_riferimenti", script)
    assert spec is not None and spec.loader is not None
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    monkeypatch.setattr(checker, "RADICE_REPOSITORY", tmp_path / "repository")
    return checker


def scrivi_sorgente(
    checker: types.ModuleType, percorso: pathlib.Path, sorgente: str
) -> pathlib.Path:
    """Scrive il sorgente sintetico nella radice configurata del checker."""
    file = checker.RADICE_REPOSITORY / percorso
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(sorgente, encoding="utf-8")
    return file


@pytest.mark.parametrize(
    ("nome", "riferimento"),
    [
        ("modulo_locale", "mersenne_backend.dominio.punteggio"),
        ("classe_locale", "mersenne_backend.dominio.punteggio.Calcolo"),
        ("funzione_locale", "mersenne_backend.dominio.punteggio.calcola"),
    ],
)
def test_alias_diretti_di_modulo_classe_e_funzione_rifiutati(
    nome: str,
    riferimento: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Rifiuta alias che riprendono un modulo importato o un suo simbolo."""
    percorso = tmp_path / "controllo.py"
    percorso.write_text(
        f"import mersenne_backend.dominio.punteggio\n{nome} = {riferimento}\n",
        encoding="utf-8",
    )

    risultato = esegui_script(
        "verifica-riferimenti-qualificati.py", str(percorso)
    )

    assert risultato.returncode == 1
    assert (
        f"alias locale di riferimento qualificato non consentito: {nome}"
        in (risultato.stdout)
    )
    assert ":2:" in risultato.stdout


@pytest.mark.parametrize(
    ("assegnazione", "nomi_attesi"),
    [
        (
            "primo = secondo = mersenne_backend.dominio.punteggio.calcola",
            ("primo", "secondo"),
        ),
        (
            (
                "primo, (secondo, terzo) = ("
                "mersenne_backend.dominio.punteggio.calcola, "
                "(1, mersenne_backend.dominio.punteggio.Calcolo))"
            ),
            ("primo", "terzo"),
        ),
        (
            "primo, secondo = [mersenne_backend.dominio.punteggio.calcola, 1]",
            ("primo",),
        ),
        (
            (
                "primo, *resto, ultimo = (1, "
                "mersenne_backend.dominio.punteggio.calcola, 2)"
            ),
            ("resto",),
        ),
        (
            (
                "primo, (*resto, ultimo) = (1, ("
                "mersenne_backend.dominio.punteggio.Calcolo, 2))"
            ),
            ("resto",),
        ),
    ],
)
def test_chained_e_unpacking_rilevano_i_nomi_che_ricevono_riferimenti(
    assegnazione: str,
    nomi_attesi: tuple[str, ...],
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Abbina target e valori anche nelle assegnazioni composte e annidate."""
    percorso = tmp_path / "unpacking.py"
    percorso.write_text(
        "import mersenne_backend.dominio.punteggio\n" + assegnazione + "\n",
        encoding="utf-8",
    )

    risultato = esegui_script(
        "verifica-riferimenti-qualificati.py", str(percorso)
    )

    assert risultato.returncode == 1
    assert ":2:" in risultato.stdout
    for nome in nomi_attesi:
        assert (
            f"alias locale di riferimento qualificato non consentito: {nome}"
            in (risultato.stdout)
        )
    assert risultato.stdout.count(
        "alias locale di riferimento qualificato"
    ) == len(nomi_attesi)


@pytest.mark.parametrize(
    ("assegnazione", "nome_atteso"),
    [
        ("modulo: object = mersenne_backend.dominio.punteggio", "modulo"),
        (
            "classe: object = mersenne_backend.dominio.punteggio.Calcolo",
            "classe",
        ),
        (
            "funzione: object = mersenne_backend.dominio.punteggio.calcola",
            "funzione",
        ),
        (
            "funzione: object; funzione = "
            "mersenne_backend.dominio.punteggio.calcola",
            "funzione",
        ),
        ("funzione = (mersenne_backend.dominio.punteggio.calcola)", "funzione"),
        (
            "risultato = (funzione := "
            "mersenne_backend.dominio.punteggio.calcola)",
            "funzione",
        ),
    ],
)
def test_assegnazioni_annotate_e_equivalenti_rilevate(
    assegnazione: str,
    nome_atteso: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Rileva AnnAssign e forme che assegnano direttamente un alias."""
    percorso = tmp_path / "annotato.py"
    percorso.write_text(
        "import mersenne_backend.dominio.punteggio\n" + assegnazione + "\n",
        encoding="utf-8",
    )

    risultato = esegui_script(
        "verifica-riferimenti-qualificati.py", str(percorso)
    )

    assert risultato.returncode == 1
    assert ":2:" in risultato.stdout
    assert f"non consentito: {nome_atteso}" in risultato.stdout


def test_alias_da_import_con_nome_locale_rifiutato(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Tiene conto del nome assegnato a un modulo importato con as."""
    percorso = tmp_path / "import_alias.py"
    percorso.write_text(
        "import mersenne_backend.dominio.punteggio as punteggio\n"
        "funzione = punteggio.calcola\n",
        encoding="utf-8",
    )

    risultato = esegui_script(
        "verifica-riferimenti-qualificati.py", str(percorso)
    )

    assert risultato.returncode == 1
    assert ":2:" in risultato.stdout
    assert "non consentito: funzione" in risultato.stdout


def test_alias_di_modulo_importato_rifiutato_sulla_dichiarazione(
    checker_qualificati: types.ModuleType,
) -> None:
    """Un alias dell'import non aggira il controllo dei riferimenti."""
    file = scrivi_sorgente(
        checker_qualificati,
        pathlib.Path("modulo.py"),
        "import mersenne_backend.persistenza.sequenza_gara as contatore\n",
    )
    violazioni, errori = checker_qualificati.analizza_sorgente(
        file.read_text(encoding="utf-8"), file
    )
    assert errori == []
    assert len(violazioni) == 1
    assert ":1:" in violazioni[0]
    assert "non consentito: contatore" in violazioni[0]


def test_alias_datetime_dt_rimane_autorizzato(
    checker_qualificati: types.ModuleType,
) -> None:
    """Conserva l'alias esplicitamente ammesso dalle convenzioni."""
    violazioni, errori = checker_qualificati.analizza_sorgente(
        "import datetime as dt\nvalore = dt.datetime.now()\n",
        pathlib.Path("modulo.py"),
    )
    assert violazioni == []
    assert errori == []


@pytest.mark.parametrize(
    "sorgente",
    [
        (
            "import mersenne_backend.dominio.punteggio\n"
            "def calcola():\n"
            "    return mersenne_backend.dominio.punteggio.Calcolo\n"
        ),
        "import mersenne_backend.dominio.punteggio\nvalore = 1\n",
        "import mersenne_backend.dominio.punteggio\nvalore: int = 1\n",
        "import mersenne_backend.dominio.punteggio\nvalore = costruisci()\n",
        (
            "import mersenne_backend.dominio.punteggio\n"
            "stato = mersenne_backend.dominio.punteggio.Stato.APERTO\n"
            "campo = mersenne_backend.dominio.punteggio.Configurazione.valore\n"
        ),
        (
            "import mersenne_backend.persistenza.utente\n"
            "ruolo: mersenne_backend.persistenza.utente.RuoloUtente = "
            "mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE\n"
        ),
        (
            "import mersenne_backend.dominio.punteggio\n"
            "contenitore.alias = mersenne_backend.dominio.punteggio.calcola\n"
        ),
    ],
)
def test_usi_diretti_valori_e_dati_applicativi_ammessi(
    sorgente: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Non segnala usi diretti, valori di attributo, chiamate o dati normali."""
    percorso = tmp_path / "conforme.py"
    percorso.write_text(sorgente, encoding="utf-8")

    risultato = esegui_script(
        "verifica-riferimenti-qualificati.py", str(percorso)
    )

    assert risultato.returncode == 0, risultato.stdout + risultato.stderr


@pytest.mark.parametrize(
    ("percorso_relativo", "usa_percorso_assoluto"),
    [
        ("backend/tests/io/test_patch.py", False),
        ("backend/tests/persistenza/nested/test_patch.py", True),
        ("skills/mersenne-backend/tests/test_patch.py", True),
        ("skills/mersenne-backend/tests/nested/test_patch.py", False),
    ],
)
def test_commento_adiacente_autorizzato_nei_test(
    percorso_relativo: str,
    usa_percorso_assoluto: bool,
    checker_qualificati: types.ModuleType,
) -> None:
    """Accetta il riferimento originale solo nei percorsi di test previsti."""
    percorso = scrivi_sorgente(
        checker_qualificati,
        pathlib.Path(percorso_relativo),
        "import mersenne_backend.dominio.punteggio\n"
        "def test_sostituzione(monkeypatch):\n"
        "    # alias-riferimento-qualificato-consentito\n"
        "    funzione_originale = (\n"
        "        mersenne_backend.dominio.punteggio.calcola\n"
        "    )\n"
        "    monkeypatch.setattr(\n"
        "        mersenne_backend.dominio.punteggio, 'calcola', lambda: None\n"
        "    )\n"
        "    assert funzione_originale is not "
        "mersenne_backend.dominio.punteggio.calcola\n",
    )

    argomento = (
        str(percorso)
        if usa_percorso_assoluto
        else str(percorso.relative_to(checker_qualificati.RADICE_REPOSITORY))
    )
    risultato = checker_qualificati.main(argomento)

    assert risultato == 0


@pytest.mark.parametrize(
    "percorso_relativo",
    [
        "backend/src/mersenne_backend/modulo.py",
        "backend/src/tests_ingannevole/modulo.py",
        "benchmarks/tests/modulo.py",
        "docs/tests/esempio.py",
    ],
)
@pytest.mark.parametrize("usa_percorso_assoluto", [False, True])
def test_commento_fuori_perimetro_rifiutato_senza_alias(
    percorso_relativo: str,
    usa_percorso_assoluto: bool,
    checker_qualificati: types.ModuleType,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Rifiuta il marcatore fuori ambito anche senza alias riconosciuti."""
    percorso = scrivi_sorgente(
        checker_qualificati,
        pathlib.Path(percorso_relativo),
        "# alias-riferimento-qualificato-consentito\nvalore = costruisci()\n",
    )
    argomento = (
        str(percorso)
        if usa_percorso_assoluto
        else str(percorso.relative_to(checker_qualificati.RADICE_REPOSITORY))
    )

    risultato = checker_qualificati.main(argomento)
    cattura = capsys.readouterr()

    assert risultato == 1
    assert (
        "commento autorizzativo fuori dal perimetro dei test consentito"
        in cattura.out
    )
    assert (
        "alias locale di riferimento qualificato non consentito"
        not in cattura.out
    )


@pytest.mark.parametrize(
    "separatore",
    [
        '"# alias-riferimento-qualificato-consentito"\n',
        "'''\n# alias-riferimento-qualificato-consentito\n'''\n",
        "if True: # alias-riferimento-qualificato-consentito\n    ",
        "# alias-riferimento-qualificato-consentito con spiegazione\n",
        "# altro_alias-riferimento-qualificato-consentito\n",
        "# alias-riferimento-qualificato-consentito_altro\n",
        "# alias-riferimento-qualificato-consentito\n\n",
        "if True:\n# alias-riferimento-qualificato-consentito\n    ",
    ],
)
def test_stringhe_commenti_inline_o_non_adiacenti_non_autorizzano(
    separatore: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Solo un token commento standalone, esatto e adiacente può autorizzare."""
    percorso = tmp_path / "commento.py"
    prefisso = "import mersenne_backend.dominio.punteggio\n"
    sorgente = (
        prefisso
        + separatore
        + "riferimento = mersenne_backend.dominio.punteggio.calcola\n"
    )
    percorso.write_text(sorgente, encoding="utf-8")

    risultato = esegui_script(
        "verifica-riferimenti-qualificati.py", str(percorso)
    )

    assert risultato.returncode == 1
    assert "riferimento" in risultato.stdout


def test_un_commento_non_autorizza_assegnazioni_successive(
    checker_qualificati: types.ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    """L'autorizzazione vale per una sola istruzione di assegnazione."""
    percorso = scrivi_sorgente(
        checker_qualificati,
        pathlib.Path("backend/tests/una_autorizzazione.py"),
        "import mersenne_backend.dominio.punteggio\n"
        "# alias-riferimento-qualificato-consentito\n"
        "prima = mersenne_backend.dominio.punteggio.calcola\n"
        "seconda = mersenne_backend.dominio.punteggio.Calcolo\n",
    )

    risultato = checker_qualificati.main(str(percorso))
    output = capsys.readouterr().out

    assert risultato == 1
    assert "seconda" in output
    assert "prima" not in output


@pytest.mark.parametrize(
    ("scenario", "errore"),
    [
        ("inesistente", "errore operativo durante la lettura"),
        ("directory", "errore operativo durante la lettura"),
        ("sintassi", "errore di sintassi o tokenizzazione"),
        ("codifica", "errore operativo durante la lettura"),
    ],
)
def test_errori_operativi_e_di_analisi_non_risultano_conformi(
    scenario: str,
    errore: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Propaga errori di accesso, decodifica e sintassi con esito negativo."""
    percorso = tmp_path / "non_valido.py"
    if scenario == "directory":
        percorso.mkdir()
    elif scenario == "sintassi":
        percorso.write_text("import\n", encoding="utf-8")
    elif scenario == "codifica":
        percorso.write_bytes(b"\xff")

    risultato = esegui_script(
        "verifica-riferimenti-qualificati.py", str(percorso)
    )

    assert risultato.returncode == 1
    assert errore in risultato.stderr


def test_errore_di_tokenizzazione_non_risulta_conforme(
    radice_repository: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Propaga TokenError attraverso la funzione main effettiva del checker."""
    script = (
        radice_repository
        / "skills/mersenne-backend/verifica-riferimenti-qualificati.py"
    )
    spec = importlib.util.spec_from_file_location("checker_riferimenti", script)
    assert spec is not None and spec.loader is not None
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)

    def token_error(
        _readline: collections.abc.Callable[[], str],
    ) -> typing.NoReturn:
        raise tokenize.TokenError("errore simulato", (1, 1))

    monkeypatch.setattr(checker.tokenize, "generate_tokens", token_error)
    percorso = tmp_path / "valido.py"
    percorso.write_text("valore = 1\n", encoding="utf-8")

    risultato = checker.main(str(percorso))
    cattura = capsys.readouterr()

    assert risultato == 1
    assert "errore di sintassi o tokenizzazione" in cattura.err
    assert str(percorso) in cattura.err


def test_script_reale_esamina_tutti_i_file_e_propaga_il_risultato(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Fallisce se almeno un file contiene un alias vietato."""
    conforme = tmp_path / "conforme.py"
    non_conforme = tmp_path / "non_conforme.py"
    conforme.write_text("valore = 1\n", encoding="utf-8")
    non_conforme.write_text(
        "import mersenne_backend.dominio.punteggio\n"
        "alias_locale = mersenne_backend.dominio.punteggio\n",
        encoding="utf-8",
    )

    risultato = esegui_script(
        "verifica-riferimenti-qualificati.py", str(conforme), str(non_conforme)
    )

    assert risultato.returncode == 1
    assert "non_conforme.py:2" in risultato.stdout
