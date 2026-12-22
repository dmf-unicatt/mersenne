# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica il controllo statico delle scritture persistenti protette."""

import typing

import pytest

if typing.TYPE_CHECKING:
    import collections.abc
    import pathlib
    import subprocess


@pytest.mark.parametrize(
    "sorgente",
    [
        "Evento.registra(gara_id=1, sequenza=1)\n",
        "SequenzaGara.filter(id=1).update(ultima=4)\n",
        "evento = await Evento.get(id=1)\nevento.sequenza = 3\n",
        "Evento.bulk_update([istanza], fields=['linea_autorita_id'])\n",
    ],
)
def test_scritture_coordinate_persistenti_sono_controllate(
    sorgente: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Individua scritture ORM esplicite fuori dal modulo allocatore."""
    percorso = tmp_path / "backend" / "src" / "modulo.py"
    percorso.parent.mkdir(parents=True)
    percorso.write_text(sorgente, encoding="utf-8")
    risultato = esegui_script("verifica-scritture-protette.py", str(percorso))
    assert risultato.returncode == 1
    assert (
        "scrittura diretta di coordinate persistenti non consentita"
        in risultato.stdout
    )


@pytest.mark.parametrize(
    "sorgente",
    [
        "Evento.create(gara_id=1, sequenza=1)\n",
        "Evento.registra(gara_id=1, avvenuto_il=istante)\n",
        "SequenzaGara.filter(gara_id=1).update(ultima=4)\n",
        "evento = await StatoGara.get(id=1)\nevento.registrato_il = istante\n",
        "evento = await Consegna.get(id=1)\n"
        "evento.save(update_fields=['esecuzione_id'])\n",
        "Evento.bulk_create([evento])\n",
    ],
)
def test_checker_individua_scritture_orm_evento_nei_test(
    sorgente: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Il controllo ORM si applica ai test senza ispezionare nomi generici."""
    percorso = tmp_path / "backend" / "tests" / "base" / "test_modello.py"
    percorso.parent.mkdir(parents=True)
    percorso.write_text(sorgente, encoding="utf-8")
    risultato = esegui_script("verifica-scritture-protette.py", str(percorso))
    assert risultato.returncode == 1
    assert (
        "scrittura diretta di coordinate persistenti non consentita"
        in risultato.stdout
    )


def test_checker_non_segnala_coordinate_di_oggetti_di_dominio(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Una coordinata omonima in un oggetto non ORM resta lecita."""
    percorso = tmp_path / "backend" / "tests" / "base" / "test_modello.py"
    percorso.parent.mkdir(parents=True)
    percorso.write_text("punto.sequenza = 3\n", encoding="utf-8")
    risultato = esegui_script("verifica-scritture-protette.py", str(percorso))
    assert risultato.returncode == 0


def test_checker_consente_il_test_negativo_del_create_protetto(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """L'eccezione resta limitata al regressivo del percorso vietato."""
    percorso = tmp_path / "backend" / "tests" / "base" / "test_modello.py"
    percorso.parent.mkdir(parents=True)
    percorso.write_text(
        "async def test_evento_rifiuta_coordinate_di_creazione_"
        "non_autorizzate():\n"
        "    await StatoGara.create(sequenza=0)\n",
        encoding="utf-8",
    )
    risultato = esegui_script("verifica-scritture-protette.py", str(percorso))
    assert risultato.returncode == 0


def test_checker_consente_il_test_negativo_degli_ingressi_orm(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """L'eccezione copre solo i regressivi che verificano i rifiuti ORM."""
    percorso = tmp_path / "backend" / "tests" / "base" / "test_modello.py"
    percorso.parent.mkdir(parents=True)
    percorso.write_text(
        "async def test_ingressi_orm_evento_non_autorizzati():\n"
        "    await StatoGara.get_or_create(gara_id=1)\n"
        "    await StatoGara.update_or_create(gara_id=1)\n",
        encoding="utf-8",
    )
    risultato = esegui_script("verifica-scritture-protette.py", str(percorso))
    assert risultato.returncode == 0


@pytest.mark.parametrize(
    "modello",
    [
        "RevisioneGara",
        "RevisioneUnariaProblema",
        "RevisioneMultiariaProblema",
        "RevisioneUnariaSquadra",
        "RevisioneMultiariaSquadra",
    ],
)
def test_checker_individua_tutte_le_famiglie_dichiarate_nei_modelli(
    modello: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Le famiglie concrete sono ricavate dai moduli persistenti reali."""
    percorso = tmp_path / "backend/tests/base/test_modello.py"
    percorso.parent.mkdir(parents=True)
    percorso.write_text(f"{modello}.registra(gara_id=1, sequenza=2)\n")
    risultato = esegui_script("verifica-scritture-protette.py", str(percorso))
    assert risultato.returncode == 1
    assert f"{percorso}:1: scrittura diretta di coordinate" in risultato.stdout


def test_checker_rileva_una_nuova_famiglia_senza_elenco_parallelo(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Una nuova classe evento entra subito nel controllo statico."""
    radice = tmp_path / "backend"
    modelli = radice / "src/mersenne_backend/persistenza/modello.py"
    modelli.parent.mkdir(parents=True)
    modelli.write_text(
        "class Evento: pass\n"
        "class NuovoEvento(Evento):\n"
        "    famiglia_evento: str = 'nuovo'\n"
        "    conserva_al_reset: bool = False\n"
    )
    percorso = radice / "tests/base/test_modello.py"
    percorso.parent.mkdir(parents=True)
    percorso.write_text("NuovoEvento.registra(gara_id=1, sequenza=2)\n")
    risultato = esegui_script("verifica-scritture-protette.py", str(percorso))
    assert risultato.returncode == 1
    assert "scrittura diretta di coordinate" in risultato.stdout


def test_checker_distingue_registra_ordinario_e_revisione_temporale(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Ammette il tempo correttivo soltanto sulla famiglia dichiarata."""
    radice = tmp_path / "backend"
    modelli = radice / "src/mersenne_backend/persistenza/modello.py"
    modelli.parent.mkdir(parents=True)
    modelli.write_text(
        "class Evento: pass\n"
        "class EventoConTempoCorrettivo: pass\n"
        "class Consegna(Evento):\n"
        "    famiglia_evento: str = 'consegna'\n"
        "    conserva_al_reset: bool = False\n"
        "class RevisioneConsegna(EventoConTempoCorrettivo, Evento):\n"
        "    famiglia_evento: str = 'revisione_consegna'\n"
        "    conserva_al_reset: bool = False\n"
    )
    percorso = radice / "tests/base/test_modello.py"
    percorso.parent.mkdir(parents=True)
    percorso.write_text(
        "Consegna.registra(gara_id=1, tempo_gara_millisecondi=5)\n"
        "RevisioneConsegna.registra(gara_id=1, "
        "tempo_gara_millisecondi=5)\n"
        "RevisioneConsegna.registra(gara_id=1, avvenuto_il=istante)\n"
    )
    risultato = esegui_script("verifica-scritture-protette.py", str(percorso))
    assert risultato.returncode == 1
    assert ":1: scrittura diretta di coordinate" in risultato.stdout
    assert ":3: scrittura diretta di coordinate" in risultato.stdout
    assert ":2: scrittura diretta di coordinate" not in risultato.stdout


@pytest.mark.parametrize(
    "operazione",
    [
        "SequenzaGara.create(gara_id=1, ultima=4)",
        "SequenzaGara.filter(gara_id=1).update(ultima=4)",
        "SequenzaGara.filter(gara_id=1).delete()",
        "SequenzaGara.bulk_create([contatore])",
    ],
)
def test_checker_rifiuta_scritture_dirette_del_contatore(
    operazione: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Le mutazioni ORM del contatore restano nel nucleo autorizzato."""
    percorso = tmp_path / "backend/src/modulo.py"
    percorso.parent.mkdir(parents=True)
    percorso.write_text(operazione + "\n")
    risultato = esegui_script("verifica-scritture-protette.py", str(percorso))
    assert risultato.returncode == 1
    assert "scrittura diretta di coordinate" in risultato.stdout


@pytest.mark.parametrize("metodo", ["add", "remove", "clear"])
def test_checker_rifiuta_mutazioni_dirette_degli_inseritori(
    metodo: str,
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Le assegnazioni usano il percorso transazionale autorizzato."""
    percorso = tmp_path / "backend/src/modulo.py"
    percorso.parent.mkdir(parents=True)
    percorso.write_text(f"gara.inseritori.{metodo}(utente)\n")
    risultato = esegui_script("verifica-scritture-protette.py", str(percorso))
    assert risultato.returncode == 1
    assert "mutazione diretta della relazione inseritori" in risultato.stdout


def test_checker_non_vieta_mutazioni_di_collezioni_python(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Il controllo riguarda solo attributi chiamati inseritori."""
    percorso = tmp_path / "backend/src/modulo.py"
    percorso.parent.mkdir(parents=True)
    percorso.write_text("insieme.add(utente)\n")
    risultato = esegui_script("verifica-scritture-protette.py", str(percorso))
    assert risultato.returncode == 0


def test_checker_consente_mutazioni_nel_percorso_autorizzato(
    esegui_script: collections.abc.Callable[
        ..., subprocess.CompletedProcess[str]
    ],
    tmp_path: pathlib.Path,
) -> None:
    """Le assegnazioni sono modificabili solo tramite la funzione comune."""
    percorso = (
        tmp_path
        / "backend/src/mersenne_backend/persistenza/assegnazione_inseritori.py"
    )
    percorso.parent.mkdir(parents=True)
    percorso.write_text("gara.inseritori.add(utente)\n")
    risultato = esegui_script("verifica-scritture-protette.py", str(percorso))
    assert risultato.returncode == 0
