# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Controlla le scritture ORM protette senza inizializzare il database."""

import ast
import pathlib
import sys


def _percorso_qualificato(espressione: ast.expr) -> tuple[str, ...]:
    """Restituisce il percorso sintattico di un nome o di un attributo."""
    parti: list[str] = []
    while isinstance(espressione, ast.Attribute):
        parti.append(espressione.attr)
        espressione = espressione.value
    if isinstance(espressione, ast.Name):
        return (espressione.id, *reversed(parti))
    return ()


def _radice_repository(percorso: pathlib.Path) -> pathlib.Path:
    """Trova la radice dalla struttura del file controllato."""
    file = percorso.resolve()
    for antenato in file.parents:
        if (antenato / "backend/src/mersenne_backend/persistenza").is_dir():
            return antenato
    return pathlib.Path(__file__).resolve().parents[2]


def _modelli_evento_sorgente(
    percorso: pathlib.Path,
) -> tuple[dict[str, bool], list[str]]:
    """Deriva famiglie e capacità delle revisioni dalle classi dichiarate."""
    cartella = (
        _radice_repository(percorso)
        / "backend/src/mersenne_backend/persistenza"
    )
    modelli: dict[str, bool] = {}
    famiglie: dict[str, str] = {}
    errori: list[str] = []
    for file in sorted(cartella.glob("*.py")):
        albero = ast.parse(file.read_text(encoding="utf-8"), str(file))
        for nodo in albero.body:
            if not isinstance(nodo, ast.ClassDef) or nodo.name == "Evento":
                continue
            basi = [_percorso_qualificato(base) for base in nodo.bases]
            if not any(base and base[-1] == "Evento" for base in basi):
                continue
            dichiarazioni = {
                assegnazione.target.id: assegnazione.value
                for assegnazione in nodo.body
                if isinstance(assegnazione, ast.AnnAssign)
                and isinstance(assegnazione.target, ast.Name)
                and assegnazione.value is not None
            }
            dichiarazioni.update(
                {
                    bersaglio.id: assegnazione.value
                    for assegnazione in nodo.body
                    if isinstance(assegnazione, ast.Assign)
                    for bersaglio in assegnazione.targets
                    if isinstance(bersaglio, ast.Name)
                }
            )
            famiglia = dichiarazioni.get("famiglia_evento")
            politica = dichiarazioni.get("conserva_al_reset")
            if (
                not isinstance(famiglia, ast.Constant)
                or not isinstance(famiglia.value, str)
                or not famiglia.value
                or not isinstance(politica, ast.Constant)
                or not isinstance(politica.value, bool)
            ):
                errori.append(
                    f"{file}:{nodo.lineno}: famiglia evento senza "
                    "discriminante o politica di reset dichiarati"
                )
            elif famiglia.value in famiglie:
                errori.append(
                    f"{file}:{nodo.lineno}: discriminante evento duplicato "
                    f"rispetto a {famiglie[famiglia.value]}"
                )
            else:
                famiglie[famiglia.value] = f"{file}:{nodo.lineno}"
            modelli[nodo.name] = any(
                base and base[-1] == "EventoConTempoCorrettivo" for base in basi
            )
    modelli.setdefault("Evento", False)
    return modelli, errori


def _scritture_coordinate_protette(
    percorso: pathlib.Path, albero: ast.Module
) -> tuple[list[int], list[str]]:
    """Individua scritture ORM esplicite delle identità persistenti."""
    parti = percorso.as_posix().split("/")
    if "backend" not in parti or not {"src", "tests"}.intersection(parti):
        return [], []
    directory = "src" if "src" in parti else "tests"
    if directory == "src" and percorso.name in {
        "identita.py",
        "sequenza_gara.py",
    }:
        return [], []
    coordinate = {
        "sequenza",
        "esecuzione_id",
        "linea_autorita_id",
        "avvenuto_il",
        "registrato_il",
        "tempo_gara_millisecondi",
    }
    modelli_evento, errori_modelli = _modelli_evento_sorgente(percorso)
    nomi_modelli = set(modelli_evento) | {"SequenzaGara"}

    def terminale(espressione: ast.expr) -> str | None:
        if isinstance(espressione, ast.Await):
            return terminale(espressione.value)
        while isinstance(espressione, ast.Call):
            espressione = espressione.func
        while isinstance(espressione, ast.Attribute):
            if espressione.attr in nomi_modelli:
                return espressione.attr
            espressione = espressione.value
        if isinstance(espressione, ast.Name) and espressione.id in nomi_modelli:
            return espressione.id
        return None

    genitori: dict[ast.AST, ast.AST] = {
        figlio: nodo
        for nodo in ast.walk(albero)
        for figlio in ast.iter_child_nodes(nodo)
    }

    def test_negativo(nodo: ast.AST) -> bool:
        if directory != "tests":
            return False
        corrente = nodo
        while corrente in genitori:
            corrente = genitori[corrente]
            if isinstance(corrente, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return corrente.name in {
                    "test_evento_rifiuta_coordinate_di_creazione_non_autorizzate",
                    "test_evento_rifiuta_famiglie_non_dichiarate_e_coordinate_immutabili",
                    "test_sequenza_richiesta_non_puo_essere_riutilizzata",
                    "test_ingressi_orm_evento_non_autorizzati",
                    "test_contatore_assente_non_viene_ricreato_implicitamente",
                    "test_contatore_rifiuta_scrittura_diretta_e_reset_senza_record",
                    "test_contatore_rifiuta_creazioni_e_mutazioni_esterne",
                }
        return False

    variabili_evento: set[str] = set()
    variabili_contatore: set[str] = set()
    for nodo in ast.walk(albero):
        if not isinstance(nodo, (ast.Assign, ast.AnnAssign)):
            continue
        valore = nodo.value
        if valore is None:
            continue
        modello = terminale(valore)
        annotazione = (
            nodo.annotation if isinstance(nodo, ast.AnnAssign) else None
        )
        annotazione_modello = (
            terminale(annotazione) if annotazione is not None else None
        )
        if (
            modello not in modelli_evento
            and annotazione_modello not in modelli_evento
        ):
            if modello != "SequenzaGara":
                continue
        bersagli = (
            nodo.targets if isinstance(nodo, ast.Assign) else [nodo.target]
        )
        variabili_evento.update(
            bersaglio.id
            for bersaglio in bersagli
            if isinstance(bersaglio, ast.Name) and modello in modelli_evento
        )
        variabili_contatore.update(
            bersaglio.id
            for bersaglio in bersagli
            if isinstance(bersaglio, ast.Name) and modello == "SequenzaGara"
        )

    errori: list[int] = []
    for nodo in ast.walk(albero):
        if isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Attribute):
            modello = terminale(nodo.func.value)
            if modello is None and isinstance(nodo.func.value, ast.Name):
                if nodo.func.value.id in variabili_evento:
                    modello = "Evento"
                elif nodo.func.value.id in variabili_contatore:
                    modello = "SequenzaGara"
            metodo = nodo.func.attr
            if modello == "SequenzaGara":
                if metodo in {
                    "create",
                    "get_or_create",
                    "update_or_create",
                    "update",
                    "bulk_create",
                    "bulk_update",
                    "delete",
                } and not test_negativo(nodo):
                    errori.append(nodo.lineno)
                if (
                    metodo == "save"
                    and not test_negativo(nodo)
                    and any(
                        parola.arg == "update_fields"
                        and isinstance(
                            parola.value, (ast.List, ast.Tuple, ast.Set)
                        )
                        and any(
                            isinstance(elemento, ast.Constant)
                            and elemento.value == "ultima"
                            for elemento in parola.value.elts
                        )
                        for parola in nodo.keywords
                    )
                ):
                    errori.append(nodo.lineno)
                continue
            if metodo == "crea_importato" and directory == "src":
                relativo = percorso.resolve().relative_to(
                    _radice_repository(percorso).resolve()
                )
                if relativo not in {
                    pathlib.Path(
                        "backend/src/mersenne_backend/io/importazione_json.py"
                    ),
                    pathlib.Path(
                        "backend/src/mersenne_backend/io/importazione_journal.py"
                    ),
                }:
                    errori.append(nodo.lineno)
                    continue
            if modello in modelli_evento:
                scrittura = metodo in {
                    "create",
                    "get_or_create",
                    "update_or_create",
                    "update",
                    "bulk_create",
                    "bulk_update",
                    "delete",
                }
                if metodo == "registra":
                    coordinate_protette = coordinate
                    if modelli_evento[modello]:
                        coordinate_protette = coordinate - {
                            "tempo_gara_millisecondi"
                        }
                    scrittura = any(
                        parola.arg in coordinate_protette | {"famiglia"}
                        for parola in nodo.keywords
                    )
                if scrittura and not test_negativo(nodo):
                    errori.append(nodo.lineno)
                    continue
                if metodo == "save" and not test_negativo(nodo):
                    for parola in nodo.keywords:
                        if (
                            parola.arg == "update_fields"
                            and isinstance(
                                parola.value, (ast.List, ast.Tuple, ast.Set)
                            )
                            and any(
                                isinstance(elemento, ast.Constant)
                                and elemento.value in coordinate
                                for elemento in parola.value.elts
                            )
                        ):
                            errori.append(nodo.lineno)
                            break
        if isinstance(nodo, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            bersagli = (
                nodo.targets if isinstance(nodo, ast.Assign) else [nodo.target]
            )
            if any(
                isinstance(bersaglio, ast.Attribute)
                and isinstance(bersaglio.value, ast.Name)
                and bersaglio.value.id in variabili_evento
                and bersaglio.attr in coordinate
                for bersaglio in bersagli
            ) and not test_negativo(nodo):
                errori.append(nodo.lineno)
            if any(
                isinstance(bersaglio, ast.Attribute)
                and isinstance(bersaglio.value, ast.Name)
                and bersaglio.value.id in variabili_contatore
                and bersaglio.attr == "ultima"
                for bersaglio in bersagli
            ) and not test_negativo(nodo):
                errori.append(nodo.lineno)
    return sorted(set(errori)), errori_modelli


def _assegnazioni_dirette_inseritori(
    percorso: pathlib.Path, albero: ast.Module
) -> list[int]:
    """Individua modifiche dirette delle assegnazioni degli inseritori."""
    parti = percorso.resolve().as_posix().split("/")
    if "backend" not in parti or "src" not in parti:
        return []
    if (
        percorso.resolve()
        .as_posix()
        .endswith(
            "/backend/src/mersenne_backend/persistenza/assegnazione_inseritori.py"
        )
    ):
        return []
    righe: list[int] = []
    for nodo in ast.walk(albero):
        if not isinstance(nodo, ast.Call) or not isinstance(
            nodo.func, ast.Attribute
        ):
            continue
        relazione = nodo.func.value
        if (
            nodo.func.attr in {"add", "remove", "clear"}
            and isinstance(relazione, ast.Attribute)
            and relazione.attr == "inseritori"
        ):
            righe.append(nodo.lineno)
    return sorted(set(righe))


def main() -> int:
    """Controlla le dichiarazioni dei modelli e le scritture ricevute."""
    errore = False
    for nome in sys.argv[1:]:
        percorso = pathlib.Path(nome)
        if percorso.suffix != ".py":
            continue
        albero = ast.parse(percorso.read_text(encoding="utf-8"), str(percorso))
        righe_coordinate, errori_modelli = _scritture_coordinate_protette(
            percorso, albero
        )
        righe_assegnazioni = _assegnazioni_dirette_inseritori(percorso, albero)
        for riga in righe_coordinate:
            print(  # noqa: T201
                f"{percorso}:{riga}: scrittura diretta di "
                "coordinate persistenti non consentita"
            )
            errore = True
        for messaggio in errori_modelli:
            print(messaggio)  # noqa: T201
            errore = True
        for riga in righe_assegnazioni:
            print(  # noqa: T201
                f"{percorso}:{riga}: mutazione diretta della relazione "
                "inseritori non consentita"
            )
            errore = True
    return int(errore)


if __name__ == "__main__":
    raise SystemExit(main())
