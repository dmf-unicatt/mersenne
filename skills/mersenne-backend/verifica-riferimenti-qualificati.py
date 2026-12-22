# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Rifiuta alias locali per riferimenti qualificati a moduli o classi."""

import ast
import io
import pathlib
import sys
import tokenize

MARCATORE_AUTORIZZATIVO = "alias-riferimento-qualificato-consentito"
RADICE_REPOSITORY = pathlib.Path(__file__).resolve().parents[2]
PERCORSI_TEST_CONSENTITI = (
    pathlib.Path("backend/tests"),
    pathlib.Path("skills/mersenne-backend/tests"),
)


def valore_senza_attesa(valore: ast.expr) -> ast.expr:
    """Rimuove un'attesa prima di analizzare il valore assegnato."""
    return valore.value if isinstance(valore, ast.Await) else valore


def percorso_espressione(espressione: ast.expr) -> tuple[str, ...] | None:
    """Scompone un riferimento composto da un nome e dai suoi attributi."""
    parti: list[str] = []
    while isinstance(espressione, ast.Attribute):
        parti.append(espressione.attr)
        espressione = espressione.value
    if not isinstance(espressione, ast.Name):
        return None
    return (espressione.id, *reversed(parti))


def riferisce_oggetto_importato(
    espressione: ast.expr,
    nomi_importati: dict[str, tuple[str, ...]],
    moduli_importati: set[tuple[str, ...]],
) -> bool:
    """Riconosce moduli importati e i loro riferimenti diretti a simboli."""
    espressione = valore_senza_attesa(espressione)
    percorso = percorso_espressione(espressione)
    if percorso is None:
        return False
    nome_locale = percorso[0]
    modulo_locale = nomi_importati.get(nome_locale)
    if modulo_locale is None:
        return False
    percorso_completo = (*modulo_locale, *percorso[1:])

    # Un prefisso importato è un riferimento al package o al modulo.
    if any(
        len(percorso_completo) <= len(modulo)
        and modulo[: len(percorso_completo)] == percorso_completo
        for modulo in moduli_importati
    ):
        return True

    # Un solo attributo oltre il modulo importato è un riferimento diretto a un
    # simbolo. Gli accessi profondi rappresentano valori o membri di oggetti.
    return any(
        len(percorso_completo) == len(modulo) + 1
        and percorso_completo[: len(modulo)] == modulo
        for modulo in moduli_importati
    )


def importazioni_modulo(
    albero: ast.Module,
) -> tuple[dict[str, tuple[str, ...]], set[tuple[str, ...]]]:
    """Raccoglie le importazioni di modulo al livello principale del file."""
    nomi_importati: dict[str, tuple[str, ...]] = {}
    moduli_importati: set[tuple[str, ...]] = set()
    for nodo in albero.body:
        if not isinstance(nodo, ast.Import):
            continue
        for importazione in nodo.names:
            percorso = tuple(importazione.name.split("."))
            nome_locale = importazione.asname or percorso[0]
            percorso_locale = (
                percorso if importazione.asname else (percorso[0],)
            )
            nomi_importati[nome_locale] = percorso_locale
            moduli_importati.add(percorso)
            moduli_importati.add(percorso_locale)
    return nomi_importati, moduli_importati


def obiettivi_nome(obiettivo: ast.expr) -> list[ast.Name]:
    """Restituisce i nomi locali assegnati, anche da unpacking annidati."""
    if isinstance(obiettivo, ast.Name):
        return [obiettivo]
    if isinstance(obiettivo, ast.Starred):
        return obiettivi_nome(obiettivo.value)
    if isinstance(obiettivo, (ast.Tuple, ast.List)):
        return [
            nome
            for elemento in obiettivo.elts
            for nome in obiettivi_nome(elemento)
        ]
    return []


def riferimenti_unpacked(
    obiettivo: ast.expr,
    valore: ast.expr,
    nomi_importati: dict[str, tuple[str, ...]],
    moduli_importati: set[tuple[str, ...]],
) -> list[ast.Name]:
    """Abbina ricorsivamente gli elementi di un unpacking letterale."""
    valore = valore_senza_attesa(valore)
    if isinstance(obiettivo, ast.Starred):
        elementi = (
            valore.elts if isinstance(valore, (ast.Tuple, ast.List)) else []
        )
        return [
            nome
            for elemento in elementi
            if riferisce_oggetto_importato(
                elemento, nomi_importati, moduli_importati
            )
            for nome in obiettivi_nome(obiettivo.value)
        ]
    if isinstance(obiettivo, (ast.Tuple, ast.List)):
        if not isinstance(valore, (ast.Tuple, ast.List)):
            return []
        obiettivi = obiettivo.elts
        valori = valore.elts
        indici_star = [
            indice
            for indice, elemento in enumerate(obiettivi)
            if isinstance(elemento, ast.Starred)
        ]
        if len(indici_star) > 1:
            return []
        if not indici_star:
            if len(obiettivi) != len(valori):
                return []
            return [
                nome
                for parte_obiettivo, parte_valore in zip(
                    obiettivi, valori, strict=True
                )
                for nome in riferimenti_unpacked(
                    parte_obiettivo,
                    parte_valore,
                    nomi_importati,
                    moduli_importati,
                )
            ]
        indice_star = indici_star[0]
        elementi_prima = obiettivi[:indice_star]
        elementi_dopo = obiettivi[indice_star + 1 :]
        if len(valori) < len(elementi_prima) + len(elementi_dopo):
            return []
        risultati = [
            nome
            for parte_obiettivo, parte_valore in zip(
                elementi_prima, valori[: len(elementi_prima)], strict=True
            )
            for nome in riferimenti_unpacked(
                parte_obiettivo, parte_valore, nomi_importati, moduli_importati
            )
        ]
        fine_dopo = len(valori) - len(elementi_dopo)
        obiettivo_star = obiettivi[indice_star]
        if isinstance(obiettivo_star, ast.Starred) and any(
            riferisce_oggetto_importato(
                elemento, nomi_importati, moduli_importati
            )
            for elemento in valori[len(elementi_prima) : fine_dopo]
        ):
            risultati.extend(obiettivi_nome(obiettivo_star.value))
        risultati.extend(
            nome
            for parte_obiettivo, parte_valore in zip(
                elementi_dopo, valori[fine_dopo:], strict=True
            )
            for nome in riferimenti_unpacked(
                parte_obiettivo, parte_valore, nomi_importati, moduli_importati
            )
        )
        return risultati
    if isinstance(obiettivo, ast.Name) and riferisce_oggetto_importato(
        valore, nomi_importati, moduli_importati
    ):
        return [obiettivo]
    return []


def commenti_autorizzativi(sorgente: str) -> list[tokenize.TokenInfo]:
    """Trova i token commento che contengono il marcatore esatto."""
    return [
        token
        for token in tokenize.generate_tokens(io.StringIO(sorgente).readline)
        if token.type == tokenize.COMMENT
        and token.string[1:].strip() == MARCATORE_AUTORIZZATIVO
    ]


def percorso_test_consentito(
    percorso: pathlib.Path, radice_repository: pathlib.Path | None = None
) -> bool:
    """Limita le eccezioni ai file nelle directory di test previste."""
    radice = (radice_repository or RADICE_REPOSITORY).resolve()
    file = percorso if percorso.is_absolute() else radice / percorso
    try:
        relativo = file.resolve().relative_to(radice)
    except ValueError:
        return False
    return any(
        relativo == directory or directory in relativo.parents
        for directory in PERCORSI_TEST_CONSENTITI
    )


def righe_autorizzative(
    sorgente: str, commenti: list[tokenize.TokenInfo] | None = None
) -> set[tuple[int, int]]:
    """Trova commenti standalone effettivi con il marcatore esatto."""
    righe = sorgente.splitlines()
    autorizzazioni: set[tuple[int, int]] = set()
    for token in (
        commenti if commenti is not None else commenti_autorizzativi(sorgente)
    ):
        prefisso = righe[token.start[0] - 1][: token.start[1]]
        if prefisso.strip():
            continue
        autorizzazioni.add((token.start[0], token.start[1]))
    return autorizzazioni


def analizza_sorgente(
    sorgente: str, percorso: pathlib.Path
) -> tuple[list[str], list[str]]:
    """Restituisce le violazioni e gli errori di lettura o analisi del file."""
    try:
        albero = ast.parse(sorgente, filename=str(percorso))
        commenti = commenti_autorizzativi(sorgente)
        autorizzazioni = righe_autorizzative(sorgente, commenti)
    except (SyntaxError, tokenize.TokenError, IndentationError) as errore:
        riga = getattr(errore, "lineno", None)
        posizione = f":{riga}" if riga is not None else ""
        return [], [
            f"{percorso}{posizione}: errore di sintassi o "
            f"tokenizzazione: {errore}"
        ]

    nomi_importati, moduli_importati = importazioni_modulo(albero)
    errori: list[str] = []
    for nodo in albero.body:
        if not isinstance(nodo, ast.Import):
            continue
        for importazione in nodo.names:
            if importazione.asname is None:
                continue
            if importazione.name == "datetime" and importazione.asname == "dt":
                continue
            errori.append(
                f"{percorso}:{nodo.lineno}: alias locale di riferimento "
                f"qualificato non consentito: {importazione.asname}"
            )
    percorso_consentito = percorso_test_consentito(percorso)
    if not percorso_consentito:
        for commento in commenti:
            errori.append(
                f"{percorso}:{commento.start[0]}: commento autorizzativo "
                "fuori dal perimetro dei test consentito"
            )
        autorizzazioni = set()

    def controlla(
        nodo: ast.Assign | ast.AnnAssign | ast.NamedExpr,
        obiettivo: ast.expr,
        valore: ast.expr,
    ) -> None:
        if (nodo.lineno - 1, nodo.col_offset) in autorizzazioni:
            return
        for nome in riferimenti_unpacked(
            obiettivo, valore, nomi_importati, moduli_importati
        ):
            errori.append(
                f"{percorso}:{nome.lineno}: alias locale di "
                "riferimento qualificato "
                f"non consentito: {nome.id}"
            )

    for nodo in ast.walk(albero):
        if isinstance(nodo, ast.Assign):
            for obiettivo in nodo.targets:
                controlla(nodo, obiettivo, nodo.value)
        elif (
            isinstance(nodo, (ast.AnnAssign, ast.NamedExpr))
            and nodo.value is not None
        ):
            controlla(nodo, nodo.target, nodo.value)

    return errori, []


def main(percorso: str) -> int:
    """Controlla un file e propaga come errore i problemi operativi."""
    file = pathlib.Path(percorso)
    if not file.is_absolute():
        file = RADICE_REPOSITORY / file
    try:
        contenuto = file.read_bytes()
        codifica, _ = tokenize.detect_encoding(io.BytesIO(contenuto).readline)
        sorgente = contenuto.decode(codifica)
    except (OSError, SyntaxError, UnicodeDecodeError) as errore:
        print(  # noqa: T201
            f"{file}: errore operativo durante la lettura: {errore}",
            file=sys.stderr,
        )
        return 1

    violazioni, errori = analizza_sorgente(sorgente, file)
    for messaggio in (*violazioni, *errori):
        print(messaggio, file=sys.stderr if messaggio in errori else sys.stdout)
    return 1 if violazioni or errori else 0


if __name__ == "__main__":
    sys.exit(max((main(percorso) for percorso in sys.argv[1:]), default=0))
