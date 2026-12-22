# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Rifiuta l'accesso ai parametri originari fuori dalla loro proiezione."""

import ast
import io
import os
import pathlib
import sys
import tokenize

CAMPI_REVISIONABILI = {
    "Gara": {
        "durata_secondi",
        "durata_crescita_secondi",
        "durata_oscuramento_secondi",
        "incremento_punti_problema_per_intervallo",
        "blocco_incremento_punti_problema_dopo_soluzioni_corrette",
        "incremento_punti_problema_per_risposta_errata",
        "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette",
        "max_risposte_errate_per_squadra_per_incremento_punti_problema",
        "penalita_punti_squadra_per_risposta_errata",
        "bonus_punti_per_ordine_risposte_corrette",
        "bonus_punti_per_soluzione_completa",
        "criteri_spareggio",
        "punti_iniziali_squadra",
        "moltiplicatore_jolly",
        "criterio_assegnazione_premi",
    },
    "Problema": {"num", "nome", "risposta_corretta", "valore_iniziale"},
    "Squadra": {"num", "nome", "ospite"},
    "Consegna": {"risposta_consegnata", "corretta", "tempo_gara_millisecondi"},
    "Jolly": {"problema_id", "tempo_gara_millisecondi"},
    "BonusManuale": {"punti", "tempo_gara_millisecondi"},
}

MODULI_MODELLI = {
    "gara": "Gara",
    "problema": "Problema",
    "squadra": "Squadra",
    "consegna": "Consegna",
    "jolly": "Jolly",
    "bonus_manuale": "BonusManuale",
}

REVISIONI_MODELLI = {
    "Gara": {"RevisioneGara"},
    "Problema": {"RevisioneProblema"},
    "Squadra": {"RevisioneSquadra"},
    "Consegna": {"RevisioneConsegna"},
    "Jolly": {"RevisioneJolly"},
    "BonusManuale": {"RevisioneBonusManuale"},
}

FILE_REVISIONI = {
    "Gara": "gara.py",
    "Problema": "problema.py",
    "Squadra": "squadra.py",
    "Consegna": "consegna.py",
    "Jolly": "jolly.py",
    "BonusManuale": "bonus_manuale.py",
}

FUNZIONI_PROIEZIONE_PARAMETRI = {
    "Gara": "proietta_gara",
    "Problema": "proietta_problema",
    "Squadra": "proietta_squadra",
}
ACCESSI_ORIGINARI_TEST = {
    (
        "test_punteggio_persistenza.py",
        "test_classifica_applica_la_crescita_temporale_del_problema",
    ): {("Consegna", "risposta_consegnata")}
}

MARCATORE_ACCESSO_ORIGINALE = "accesso-parametro-originario-consentito"
PERCORSO_TEST_API = pathlib.Path("backend/tests/base/api")
ISTRUZIONI_SEMPLICI = (
    ast.Assert,
    ast.Assign,
    ast.AnnAssign,
    ast.AugAssign,
    ast.Delete,
    ast.Expr,
    ast.Raise,
    ast.Return,
)

RELAZIONI = {
    ("Problema", "gara"): "Gara",
    ("Squadra", "gara"): "Gara",
    ("Consegna", "gara"): "Gara",
    ("Consegna", "squadra"): "Squadra",
    ("Consegna", "problema"): "Problema",
    ("Jolly", "gara"): "Gara",
    ("Jolly", "squadra"): "Squadra",
    ("BonusManuale", "gara"): "Gara",
    ("BonusManuale", "squadra"): "Squadra",
}


def testo_nodo(nodo: ast.AST) -> str:
    """Restituisce il codice sorgente normalizzato di un nodo."""
    return ast.unparse(nodo)


def valore_senza_attesa(valore: ast.expr) -> ast.expr:
    """Rimuove un'attesa prima di analizzare un valore assegnato."""
    return valore.value if isinstance(valore, ast.Await) else valore


def modello_da_chiamata(nodo: ast.AST) -> str | None:
    """Individua un modello in una chiamata persistente qualificata."""
    testo = testo_nodo(nodo)
    for modulo, modello in MODULI_MODELLI.items():
        if f"persistenza.{modulo}.{modello}." in testo:
            return modello
    return None


def radice_repository() -> pathlib.Path:
    """Individua la radice dalla posizione effettiva del checker."""
    return pathlib.Path(__file__).resolve().parents[2]


def commento_autorizzativo_valido(commento: str) -> bool:
    """Riconosce il marker autonomo e l'eventuale motivazione esplicita."""
    contenuto = commento.removeprefix("#").strip()
    if contenuto == MARCATORE_ACCESSO_ORIGINALE:
        return True
    prefisso = f"{MARCATORE_ACCESSO_ORIGINALE}:"
    return contenuto.startswith(prefisso) and bool(
        contenuto.removeprefix(prefisso).strip()
    )


def percorso_nel_perimetro_test_api(
    percorso_lessicale: pathlib.Path,
    percorso_reale: pathlib.Path,
    radice: pathlib.Path,
) -> bool:
    """Richiede che sia il percorso indicato sia il target siano test API."""
    try:
        relativo_lessicale = percorso_lessicale.relative_to(radice)
        relativo_reale = percorso_reale.relative_to(radice)
    except ValueError:
        return False
    return relativo_lessicale.is_relative_to(
        PERCORSO_TEST_API
    ) and relativo_reale.is_relative_to(PERCORSO_TEST_API)


def attributi_istruzione_semplice(istruzione: ast.stmt) -> set[int]:
    """Raccoglie attributi di un'istruzione senza scendere nei blocchi."""
    attributi: set[int] = set()
    da_visitare = list(ast.iter_child_nodes(istruzione))
    while da_visitare:
        nodo = da_visitare.pop()
        if isinstance(nodo, ast.stmt):
            continue
        if isinstance(nodo, ast.Attribute):
            attributi.add(id(nodo))
        da_visitare.extend(ast.iter_child_nodes(nodo))
    return attributi


def istruzioni_autorizzate(
    sorgente: str,
    albero: ast.Module,
    tokens: list[tokenize.TokenInfo],
    percorso_lessicale: pathlib.Path,
    percorso_reale: pathlib.Path,
    radice: pathlib.Path,
) -> tuple[dict[int, int], dict[int, str], list[str]]:
    """Associa il commento alla sola istruzione immediatamente seguente."""
    righe = sorgente.splitlines()
    istruzioni_per_posizione = {
        (nodo.lineno, nodo.col_offset): nodo
        for nodo in ast.walk(albero)
        if isinstance(nodo, ast.stmt)
    }
    istruzioni_per_riga: dict[int, list[ast.stmt]] = {}
    for nodo in ast.walk(albero):
        if isinstance(nodo, ast.stmt):
            istruzioni_per_riga.setdefault(nodo.lineno, []).append(nodo)
    righe_con_marker = {
        token.start[0]
        for token in tokens
        if token.type == tokenize.COMMENT
        and MARCATORE_ACCESSO_ORIGINALE in token.string
    }

    perimetro_consentito = percorso_nel_perimetro_test_api(
        percorso_lessicale, percorso_reale, radice
    )
    autorizzazioni: dict[int, int] = {}
    righe_marker: dict[int, str] = {}
    errori: list[str] = []
    for token in tokens:
        if token.type != tokenize.COMMENT:
            continue
        if MARCATORE_ACCESSO_ORIGINALE not in token.string:
            continue

        numero_riga = token.start[0]
        if not perimetro_consentito:
            errori.append(
                f"{percorso_reale}:{numero_riga}: commento autorizzativo "
                "fuori dal perimetro backend/tests/base/api"
            )
            continue
        if not commento_autorizzativo_valido(token.string):
            errori.append(
                f"{percorso_reale}:{numero_riga}: commento autorizzativo "
                "non conforme alla formulazione prevista"
            )
            continue

        prefisso_riga = righe[numero_riga - 1][: token.start[1]]
        if prefisso_riga.strip():
            errori.append(
                f"{percorso_reale}:{numero_riga}: il commento autorizzativo "
                "deve essere autonomo"
            )
            continue

        posizione_istruzione = (numero_riga + 1, token.start[1])
        istruzione = istruzioni_per_posizione.get(posizione_istruzione)
        if istruzione is None:
            istruzioni_riga_successiva = istruzioni_per_riga.get(
                numero_riga + 1, []
            )
            if numero_riga + 1 in righe_con_marker:
                dettaglio = (
                    "duplicato prima del marker associato all'istruzione"
                )
            elif istruzioni_riga_successiva:
                dettaglio = "con indentazione diversa"
            else:
                dettaglio = "senza un'istruzione immediatamente successiva"
            errori.append(
                f"{percorso_reale}:{numero_riga}: commento autorizzativo "
                f"{dettaglio}"
            )
            continue
        if not isinstance(istruzione, ISTRUZIONI_SEMPLICI):
            errori.append(
                f"{percorso_reale}:{numero_riga}: il commento autorizzativo "
                "non può precedere un blocco di istruzioni"
            )
            continue

        attributi = attributi_istruzione_semplice(istruzione)
        if not attributi:
            errori.append(
                f"{percorso_reale}:{numero_riga}: commento autorizzativo "
                "orfano, l'istruzione successiva non contiene accessi"
            )
            continue
        for identificativo in attributi:
            autorizzazioni[identificativo] = numero_riga
        righe_marker[numero_riga] = str(percorso_reale)
    return autorizzazioni, righe_marker, errori


class ControlloAccessi(ast.NodeVisitor):
    """Controlla gli accessi con una semplice inferenza dei tipi locali."""

    def __init__(
        self, percorso: pathlib.Path, autorizzazioni: dict[int, int]
    ) -> None:
        """Inizializza il controllo per un file Python."""
        self.percorso = percorso
        self.autorizzazioni = autorizzazioni
        self.marker_utilizzati: set[int] = set()
        self.modelli: dict[str, str] = {}
        self.collezioni: dict[str, str] = {}
        self.creati: set[str] = set()
        self.funzioni: list[str] = []
        self.proiezioni: list[set[str]] = []
        self.errori: list[str] = []

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        """Visita una funzione sincrona."""
        self._visita_funzione(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        """Visita una funzione asincrona."""
        self._visita_funzione(node)

    def _visita_funzione(
        self, nodo: ast.FunctionDef | ast.AsyncFunctionDef
    ) -> None:
        modelli_precedenti = self.modelli
        collezioni_precedenti = self.collezioni
        creati_precedenti = self.creati
        self.modelli = {}
        self.collezioni = {}
        self.creati = set()
        self.funzioni.append(nodo.name)
        testo_funzione = testo_nodo(nodo)
        self.proiezioni.append(
            {
                modello
                for modello, nomi in REVISIONI_MODELLI.items()
                if any(nome in testo_funzione for nome in nomi)
            }
        )
        for argomento in (
            *nodo.args.posonlyargs,
            *nodo.args.args,
            *nodo.args.kwonlyargs,
        ):
            if argomento.annotation is not None:
                modello = next(
                    (
                        nome
                        for nome in CAMPI_REVISIONABILI
                        if (
                            "persistenza." in testo_nodo(argomento.annotation)
                            and testo_nodo(argomento.annotation).endswith(
                                f".{nome}"
                            )
                        )
                    ),
                    None,
                )
                if modello is not None:
                    self.modelli[argomento.arg] = modello
        for istruzione in nodo.body:
            self.visit(istruzione)
        self.funzioni.pop()
        self.proiezioni.pop()
        self.modelli = modelli_precedenti
        self.collezioni = collezioni_precedenti
        self.creati = creati_precedenti

    def visit_Assign(self, node: ast.Assign) -> None:
        """Registra i tipi deducibili dalle assegnazioni."""
        modello = modello_da_chiamata(node.value)
        for obiettivo in node.targets:
            self._registra_obiettivo(obiettivo, modello, node.value)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        """Registra i tipi deducibili dalle assegnazioni annotate."""
        modello = modello_da_chiamata(node.value) if node.value else None
        self._registra_obiettivo(node.target, modello, node.value)
        self.generic_visit(node)

    def _registra_obiettivo(
        self, obiettivo: ast.expr, modello: str | None, valore: ast.expr | None
    ) -> None:
        if not isinstance(obiettivo, ast.Name):
            return
        valore = None if valore is None else valore_senza_attesa(valore)
        if modello is not None and valore is not None:
            testo_valore = testo_nodo(valore)
            if any(
                f".{metodo}(" in testo_valore
                for metodo in ("create", "registra", "crea_importato")
            ):
                self.modelli[obiettivo.id] = modello
                self.creati.add(obiettivo.id)
            elif ".filter(" in testo_valore or ".all(" in testo_valore:
                self.collezioni[obiettivo.id] = modello
            else:
                self.modelli[obiettivo.id] = modello
        elif isinstance(valore, ast.Name):
            if valore.id in self.modelli:
                self.modelli[obiettivo.id] = self.modelli[valore.id]
            if valore.id in self.collezioni:
                self.collezioni[obiettivo.id] = self.collezioni[valore.id]
        elif isinstance(valore, ast.Attribute) and isinstance(
            valore.value, ast.Name
        ):
            modello_origine = self.modelli.get(valore.value.id)
            modello_relazione = RELAZIONI.get((modello_origine, valore.attr))
            if modello_relazione is not None:
                self.modelli[obiettivo.id] = modello_relazione

    def visit_For(self, node: ast.For) -> None:
        """Propaga il tipo del modello negli elementi di una query."""
        if (
            isinstance(node.iter, ast.Name)
            and node.iter.id in self.collezioni
            and isinstance(node.target, ast.Name)
        ):
            self.modelli[node.target.id] = self.collezioni[node.iter.id]
        self.generic_visit(node)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        """Visita una lambda senza ereditare falsi tipi dai nomi ombreggiati."""
        nomi = {
            argomento.arg
            for argomento in (
                *node.args.posonlyargs,
                *node.args.args,
                *node.args.kwonlyargs,
            )
        }
        modelli_precedenti = self.modelli
        self.modelli = {
            nome: modello
            for nome, modello in self.modelli.items()
            if nome not in nomi
        }
        self.generic_visit(node)
        self.modelli = modelli_precedenti

    def visit_Attribute(self, node: ast.Attribute) -> None:
        """Controlla l'accesso a un attributo di un modello persistente."""
        if isinstance(node.value, ast.Name):
            modello = self.modelli.get(node.value.id)
            if (
                modello is not None
                and node.attr in CAMPI_REVISIONABILI[modello]
            ):
                file_proiezione = self.percorso.name == FILE_REVISIONI[modello]
                funzione_proiezione = FUNZIONI_PROIEZIONE_PARAMETRI.get(modello)
                funzione_corrente = self.funzioni[-1] if self.funzioni else ""
                accesso_consentito = (
                    file_proiezione
                    and funzione_proiezione is not None
                    and funzione_proiezione in self.funzioni
                ) or modello in self.proiezioni[-1]
                accesso_consentito = accesso_consentito or (
                    node.value.id in self.creati
                )
                accesso_consentito = accesso_consentito or (
                    (modello, node.attr)
                    in ACCESSI_ORIGINARI_TEST.get(
                        (self.percorso.name, funzione_corrente), set()
                    )
                )
                riga_marker = self.autorizzazioni.get(id(node))
                if riga_marker is not None and not accesso_consentito:
                    self.marker_utilizzati.add(riga_marker)
                    accesso_consentito = True
                if not accesso_consentito:
                    self.errori.append(
                        f"{self.percorso}:{node.lineno}: accesso al campo "
                        f"originario revisionabile {modello}.{node.attr} "
                        "fuori dalla proiezione dei parametri effettivi"
                    )
        self.generic_visit(node)


def controlla_file(percorso: str, radice: pathlib.Path) -> list[str]:
    """Analizza un file e restituisce le violazioni o gli errori operativi."""
    radice = radice.resolve()
    fornito = pathlib.Path(percorso)
    if not fornito.is_absolute():
        fornito = radice / fornito
    percorso_lessicale = pathlib.Path(os.path.normpath(fornito))
    try:
        percorso_reale = fornito.resolve(strict=True)
        sorgente = percorso_reale.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as errore:
        return [
            f"{percorso_lessicale}: errore di lettura: "
            f"{type(errore).__name__}: {errore}"
        ]

    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(sorgente).readline))
    except (IndentationError, tokenize.TokenError) as errore:
        return [
            f"{percorso_reale}: errore di tokenizzazione: "
            f"{type(errore).__name__}: {errore}"
        ]
    try:
        albero = ast.parse(sorgente, str(percorso_reale))
    except SyntaxError as errore:
        return [
            f"{percorso_reale}: errore di sintassi: "
            f"{type(errore).__name__}: {errore}"
        ]

    autorizzazioni, righe_marker, errori_marker = istruzioni_autorizzate(
        sorgente, albero, tokens, percorso_lessicale, percorso_reale, radice
    )
    controllo = ControlloAccessi(percorso_reale, autorizzazioni)
    controllo.visit(albero)
    errori = [*errori_marker, *controllo.errori]
    for riga_marker, percorso_marker in righe_marker.items():
        if riga_marker not in controllo.marker_utilizzati:
            errori.append(
                f"{percorso_marker}:{riga_marker}: commento autorizzativo "
                "orfano, nessun accesso originario è stato autorizzato"
            )
    return errori


def main(percorso: str) -> int:
    """Controlla un file Python dalla radice individuata dal checker."""
    errori = controlla_file(percorso, radice_repository())
    for errore in errori:
        print(errore)  # noqa: T201
    return 1 if errori else 0


if __name__ == "__main__":
    sys.exit(max((main(percorso) for percorso in sys.argv[1:]), default=0))
