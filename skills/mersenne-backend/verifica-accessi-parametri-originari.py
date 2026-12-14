# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Rifiuta l'accesso ai parametri originari fuori dalla loro proiezione."""

import ast
import pathlib
import sys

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


class ControlloAccessi(ast.NodeVisitor):
    """Controlla gli accessi con una semplice inferenza dei tipi locali."""

    def __init__(self, percorso: pathlib.Path) -> None:
        """Inizializza il controllo per un file Python."""
        self.percorso = percorso
        self.righe = percorso.read_text(encoding="utf-8").splitlines()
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
            if ".create(" in testo_valore:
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
                accesso_consentito = (
                    file_proiezione
                    and funzione_proiezione is not None
                    and funzione_proiezione in self.funzioni
                ) or modello in self.proiezioni[-1]
                accesso_consentito = accesso_consentito or (
                    node.value.id in self.creati
                )
                accesso_consentito = accesso_consentito or (
                    self.percorso.parent.name == "api"
                    and node.lineno > 1
                    and "accesso-parametro-originario-consentito"
                    in self.righe[node.lineno - 2]
                )
                if not accesso_consentito:
                    self.errori.append(
                        f"{self.percorso}:{node.lineno}: accesso al campo "
                        f"originario revisionabile {modello}.{node.attr} "
                        "fuori dalla proiezione dei parametri effettivi"
                    )
        self.generic_visit(node)


def main(percorso: str) -> int:
    """Controlla un file Python."""
    file = pathlib.Path(percorso)
    albero = ast.parse(file.read_text(encoding="utf-8"), str(file))
    controllo = ControlloAccessi(file)
    controllo.visit(albero)
    for errore in controllo.errori:
        print(errore)  # noqa: T201
    return 1 if controllo.errori else 0


if __name__ == "__main__":
    sys.exit(max((main(percorso) for percorso in sys.argv[1:]), default=0))
