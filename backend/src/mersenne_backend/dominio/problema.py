# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello e proiezione dei parametri di un problema."""

import dataclasses
import enum
import typing


class TipoRevisioneProblema(enum.StrEnum):
    """Categoria della revisione precedente di un oggetto."""

    UNARIA = "unaria"
    MULTIARIA = "multiaria"


class TipoOperazioneRevisioneProblema(enum.StrEnum):
    """Operazione applicata da una revisione unaria."""

    MODIFICA = "modifica"
    ELIMINAZIONE = "eliminazione"


@dataclasses.dataclass(frozen=True)
class Problema:
    """Parametri di un problema validi a un punto della cronologia."""

    id: int
    num: int
    nome: str
    risposta_corretta: int
    valore_iniziale: int


@dataclasses.dataclass(frozen=True)
class RevisioneUnariaProblema:
    """Modifica unaria e ordinata dei parametri di un problema."""

    id: int
    problema_id: int
    num: int | None
    nome: str | None
    risposta_corretta: int | None
    valore_iniziale: int | None
    sequenza: int
    revisione_precedente_tipo: TipoRevisioneProblema | None
    revisione_precedente_id: int | None
    tipo: TipoOperazioneRevisioneProblema = (
        TipoOperazioneRevisioneProblema.MODIFICA
    )


@dataclasses.dataclass(frozen=True)
class RevisioneMultiariaProblema:
    """Modifica atomica e ordinata di più problemi."""

    id: int
    problemi_id: tuple[int, ...]
    num: tuple[int | None, ...]
    nomi: tuple[str | None, ...]
    risposte_corrette: tuple[int | None, ...]
    valori_iniziali: tuple[int | None, ...]
    sequenza: int
    revisioni_precedenti_tipo: tuple[TipoRevisioneProblema | None, ...]
    revisioni_precedenti_id: tuple[int | None, ...]


def _applica_valori(
    problema: Problema,
    num: int | None,
    nome: str | None,
    risposta_corretta: int | None,
    valore_iniziale: int | None,
) -> Problema:
    risultato = dataclasses.replace(
        problema,
        num=problema.num if num is None else num,
        nome=problema.nome if nome is None else nome,
        risposta_corretta=(
            problema.risposta_corretta
            if risposta_corretta is None
            else risposta_corretta
        ),
        valore_iniziale=(
            problema.valore_iniziale
            if valore_iniziale is None
            else valore_iniziale
        ),
    )
    if risultato.num < 1:
        raise ValueError("Il numero del problema deve essere positivo")
    if not risultato.nome.strip():
        raise ValueError("Il nome del problema non può essere vuoto")
    if not 0 <= risultato.risposta_corretta <= 9999:
        raise ValueError("La risposta corretta non è valida")
    if risultato.valore_iniziale < 0:
        raise ValueError("Il valore iniziale non può essere negativo")
    return risultato


def _verifica_numeri_univoci(problemi: typing.Mapping[int, Problema]) -> None:
    """Verifica che i problemi proiettati abbiano numeri distinti."""
    numeri = [problema.num for problema in problemi.values()]
    if len(numeri) != len(set(numeri)):
        raise ValueError("Due problemi hanno lo stesso numero")


def _verifica_numeri_attivi(
    problemi: typing.Mapping[int, Problema],
    attivi: set[int],
    numeri_eliminati: set[int],
) -> None:
    numeri = [problemi[problema_id].num for problema_id in attivi]
    if len(numeri) != len(set(numeri)) or set(numeri) & numeri_eliminati:
        raise ValueError("Due problemi hanno lo stesso numero")


def proietta_problemi(
    problemi: typing.Iterable[Problema],
    revisioni_unarie: typing.Iterable[RevisioneUnariaProblema],
    revisioni_multiarie: typing.Iterable[RevisioneMultiariaProblema],
) -> list[Problema]:
    """Applica in ordine globale le revisioni unarie e multiarie."""
    risultato = {problema.id: problema for problema in problemi}
    _verifica_numeri_univoci(risultato)
    ultima_revisione: dict[
        int, tuple[TipoRevisioneProblema | None, int | None]
    ] = dict.fromkeys(risultato, (None, None))
    attivi = set(risultato)
    numeri_eliminati: set[int] = set()
    eventi: list[RevisioneUnariaProblema | RevisioneMultiariaProblema] = [
        *revisioni_unarie,
        *revisioni_multiarie,
    ]
    sequenze = [revisione.sequenza for revisione in eventi]
    if len(sequenze) != len(set(sequenze)):
        raise ValueError("Le revisioni hanno sequenze globali duplicate")
    for revisione in sorted(eventi, key=lambda elemento: elemento.sequenza):
        if isinstance(revisione, RevisioneUnariaProblema):
            if revisione.problema_id not in risultato:
                raise ValueError(
                    "La revisione riguarda un problema inesistente"
                )
            predecessore = (
                revisione.revisione_precedente_tipo,
                revisione.revisione_precedente_id,
            )
            if predecessore != ultima_revisione[revisione.problema_id]:
                raise ValueError(
                    "La revisione unaria non segue la catena del problema"
                )
            if revisione.problema_id not in attivi:
                raise ValueError("Non si può revisionare un problema eliminato")
            if revisione.tipo is TipoOperazioneRevisioneProblema.ELIMINAZIONE:
                if any(
                    valore is not None
                    for valore in (
                        revisione.num,
                        revisione.nome,
                        revisione.risposta_corretta,
                        revisione.valore_iniziale,
                    )
                ):
                    raise ValueError(
                        "Un'eliminazione non può modificare i parametri"
                    )
                numeri_eliminati.add(risultato[revisione.problema_id].num)
                attivi.remove(revisione.problema_id)
                ultima_revisione[revisione.problema_id] = (
                    TipoRevisioneProblema.UNARIA,
                    revisione.id,
                )
                continue
            if all(
                valore is None
                for valore in (
                    revisione.num,
                    revisione.nome,
                    revisione.risposta_corretta,
                    revisione.valore_iniziale,
                )
            ):
                raise ValueError("La modifica deve indicare un parametro")
            nuovo_problema = _applica_valori(
                risultato[revisione.problema_id],
                revisione.num,
                revisione.nome,
                revisione.risposta_corretta,
                revisione.valore_iniziale,
            )
            risultato_candidato = dict(risultato)
            risultato_candidato[revisione.problema_id] = nuovo_problema
            _verifica_numeri_attivi(
                risultato_candidato, attivi, numeri_eliminati
            )
            risultato[revisione.problema_id] = nuovo_problema
            ultima_revisione[revisione.problema_id] = (
                TipoRevisioneProblema.UNARIA,
                revisione.id,
            )
            continue
        lunghezza = len(revisione.problemi_id)
        if lunghezza < 2 or len(set(revisione.problemi_id)) != lunghezza:
            raise ValueError(
                "Una revisione multiaria richiede oggetti distinti"
            )
        liste = (
            revisione.num,
            revisione.nomi,
            revisione.risposte_corrette,
            revisione.valori_iniziali,
            revisione.revisioni_precedenti_tipo,
            revisione.revisioni_precedenti_id,
        )
        if any(len(valori) != lunghezza for valori in liste):
            raise ValueError(
                "Le tuple della revisione multiaria non sono allineate"
            )
        for indice, problema_id in enumerate(revisione.problemi_id):
            if problema_id not in risultato:
                raise ValueError(
                    "La revisione riguarda un problema inesistente"
                )
            if problema_id not in attivi:
                raise ValueError("Non si può revisionare un problema eliminato")
            predecessore = (
                revisione.revisioni_precedenti_tipo[indice],
                revisione.revisioni_precedenti_id[indice],
            )
            if predecessore != ultima_revisione[problema_id]:
                raise ValueError(
                    "La revisione multiaria non segue la catena del problema"
                )
        nuovi_valori = [
            _applica_valori(
                risultato[problema_id],
                revisione.num[indice],
                revisione.nomi[indice],
                revisione.risposte_corrette[indice],
                revisione.valori_iniziali[indice],
            )
            for indice, problema_id in enumerate(revisione.problemi_id)
        ]
        risultato_candidato = dict(risultato)
        for _indice, problema_id in enumerate(revisione.problemi_id):
            risultato_candidato[problema_id] = nuovi_valori[_indice]
        _verifica_numeri_attivi(risultato_candidato, attivi, numeri_eliminati)
        for problema_id in revisione.problemi_id:
            risultato[problema_id] = risultato_candidato[problema_id]
            ultima_revisione[problema_id] = (
                TipoRevisioneProblema.MULTIARIA,
                revisione.id,
            )
    return sorted(
        (risultato[problema_id] for problema_id in attivi),
        key=lambda problema: problema.num,
    )


def proietta_problema(
    problemi: typing.Iterable[Problema],
    revisioni_unarie: typing.Iterable[RevisioneUnariaProblema],
    revisioni_multiarie: typing.Iterable[RevisioneMultiariaProblema],
    problema_id: int,
) -> Problema:
    """Proietta un problema usando il contesto completo della gara."""
    problemi_proiettati = proietta_problemi(
        problemi, revisioni_unarie, revisioni_multiarie
    )
    try:
        return next(
            problema
            for problema in problemi_proiettati
            if problema.id == problema_id
        )
    except StopIteration as errore:
        raise ValueError("Il problema richiesto non esiste") from errore
