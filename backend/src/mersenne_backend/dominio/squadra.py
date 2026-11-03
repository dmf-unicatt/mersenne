# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Modello di dominio e proiezione delle squadre."""

import dataclasses
import enum
import typing


@dataclasses.dataclass(frozen=True)
class Squadra:
    """Parametri di una squadra validi a un punto della cronologia."""

    id: int
    num: int
    nome: str
    ospite: bool


class TipoRevisioneSquadra(enum.StrEnum):
    """Categoria della revisione precedente di una squadra."""

    UNARIA = "unaria"
    MULTIARIA = "multiaria"


class TipoOperazioneRevisioneSquadra(enum.StrEnum):
    """Operazione applicata da una revisione unaria."""

    MODIFICA = "modifica"
    ELIMINAZIONE = "eliminazione"


@dataclasses.dataclass(frozen=True)
class RevisioneUnariaSquadra:
    """Revisione unaria e parziale dei parametri di una squadra."""

    id: int
    squadra_id: int
    num: int | None
    nome: str | None
    ospite: bool | None
    sequenza: int
    revisione_precedente_tipo: TipoRevisioneSquadra | None
    revisione_precedente_id: int | None
    tipo: TipoOperazioneRevisioneSquadra = (
        TipoOperazioneRevisioneSquadra.MODIFICA
    )


@dataclasses.dataclass(frozen=True)
class RevisioneMultiariaSquadra:
    """Revisione atomica e parziale di più squadre."""

    id: int
    squadre_id: tuple[int, ...]
    num: tuple[int | None, ...]
    nomi: tuple[str | None, ...]
    ospiti: tuple[bool | None, ...]
    sequenza: int
    revisioni_precedenti_tipo: tuple[TipoRevisioneSquadra | None, ...]
    revisioni_precedenti_id: tuple[int | None, ...]


def _applica_valori(
    squadra: Squadra, num: int | None, nome: str | None, ospite: bool | None
) -> Squadra:
    """Applica i valori non nulli e verifica i vincoli della squadra."""
    risultato = dataclasses.replace(
        squadra,
        num=squadra.num if num is None else num,
        nome=squadra.nome if nome is None else nome,
        ospite=squadra.ospite if ospite is None else ospite,
    )
    if risultato.num < 1:
        raise ValueError("Il numero della squadra deve essere positivo")
    if not risultato.nome.strip():
        raise ValueError("Il nome della squadra non può essere vuoto")
    return risultato


def _verifica_numeri_univoci(squadre: typing.Mapping[int, Squadra]) -> None:
    """Verifica che le squadre proiettate abbiano numeri distinti."""
    numeri = [squadra.num for squadra in squadre.values()]
    if len(numeri) != len(set(numeri)):
        raise ValueError("Due squadre hanno lo stesso numero")


def _verifica_numeri_attivi(
    squadre: typing.Mapping[int, Squadra],
    attive: set[int],
    numeri_eliminati: set[int],
) -> None:
    numeri = [squadre[squadra_id].num for squadra_id in attive]
    if len(numeri) != len(set(numeri)) or set(numeri) & numeri_eliminati:
        raise ValueError("Due squadre hanno lo stesso numero")


def proietta_squadre(
    squadre: typing.Iterable[Squadra],
    revisioni_unarie: typing.Iterable[RevisioneUnariaSquadra],
    revisioni_multiarie: typing.Iterable[RevisioneMultiariaSquadra],
) -> list[Squadra]:
    """Applica in ordine globale le revisioni unarie e multiarie."""
    risultato = {squadra.id: squadra for squadra in squadre}
    _verifica_numeri_univoci(risultato)
    ultima_revisione: dict[
        int, tuple[TipoRevisioneSquadra | None, int | None]
    ] = dict.fromkeys(risultato, (None, None))
    attive = set(risultato)
    numeri_eliminati: set[int] = set()
    eventi: list[RevisioneUnariaSquadra | RevisioneMultiariaSquadra] = [
        *revisioni_unarie,
        *revisioni_multiarie,
    ]
    sequenze = [revisione.sequenza for revisione in eventi]
    if len(sequenze) != len(set(sequenze)):
        raise ValueError("Le revisioni hanno sequenze globali duplicate")
    for revisione in sorted(eventi, key=lambda elemento: elemento.sequenza):
        if isinstance(revisione, RevisioneUnariaSquadra):
            if revisione.squadra_id not in risultato:
                raise ValueError(
                    "La revisione riguarda una squadra inesistente"
                )
            predecessore = (
                revisione.revisione_precedente_tipo,
                revisione.revisione_precedente_id,
            )
            if predecessore != ultima_revisione[revisione.squadra_id]:
                raise ValueError(
                    "La revisione unaria non segue la catena della squadra"
                )
            if revisione.squadra_id not in attive:
                raise ValueError("Non si può revisionare una squadra eliminata")
            if revisione.tipo is TipoOperazioneRevisioneSquadra.ELIMINAZIONE:
                if any(
                    valore is not None
                    for valore in (
                        revisione.num,
                        revisione.nome,
                        revisione.ospite,
                    )
                ):
                    raise ValueError(
                        "Un'eliminazione non può modificare i parametri"
                    )
                numeri_eliminati.add(risultato[revisione.squadra_id].num)
                attive.remove(revisione.squadra_id)
                ultima_revisione[revisione.squadra_id] = (
                    TipoRevisioneSquadra.UNARIA,
                    revisione.id,
                )
                continue
            if all(
                valore is None
                for valore in (revisione.num, revisione.nome, revisione.ospite)
            ):
                raise ValueError("La modifica deve indicare un parametro")
            nuova_squadra = _applica_valori(
                risultato[revisione.squadra_id],
                revisione.num,
                revisione.nome,
                revisione.ospite,
            )
            risultato_candidato = dict(risultato)
            risultato_candidato[revisione.squadra_id] = nuova_squadra
            _verifica_numeri_attivi(
                risultato_candidato, attive, numeri_eliminati
            )
            risultato[revisione.squadra_id] = nuova_squadra
            ultima_revisione[revisione.squadra_id] = (
                TipoRevisioneSquadra.UNARIA,
                revisione.id,
            )
            continue
        lunghezza = len(revisione.squadre_id)
        if lunghezza < 2 or len(set(revisione.squadre_id)) != lunghezza:
            raise ValueError(
                "Una revisione multiaria richiede squadre distinte"
            )
        liste = (
            revisione.num,
            revisione.nomi,
            revisione.ospiti,
            revisione.revisioni_precedenti_tipo,
            revisione.revisioni_precedenti_id,
        )
        if any(len(valori) != lunghezza for valori in liste):
            raise ValueError(
                "Le tuple della revisione multiaria non sono allineate"
            )
        for indice, squadra_id in enumerate(revisione.squadre_id):
            if squadra_id not in risultato:
                raise ValueError(
                    "La revisione riguarda una squadra inesistente"
                )
            if squadra_id not in attive:
                raise ValueError("Non si può revisionare una squadra eliminata")
            predecessore = (
                revisione.revisioni_precedenti_tipo[indice],
                revisione.revisioni_precedenti_id[indice],
            )
            if predecessore != ultima_revisione[squadra_id]:
                raise ValueError(
                    "La revisione multiaria non segue la catena della squadra"
                )
        nuovi_valori = [
            _applica_valori(
                risultato[squadra_id],
                revisione.num[indice],
                revisione.nomi[indice],
                revisione.ospiti[indice],
            )
            for indice, squadra_id in enumerate(revisione.squadre_id)
        ]
        risultato_candidato = dict(risultato)
        for indice, squadra_id in enumerate(revisione.squadre_id):
            risultato_candidato[squadra_id] = nuovi_valori[indice]
        _verifica_numeri_attivi(risultato_candidato, attive, numeri_eliminati)
        for squadra_id in revisione.squadre_id:
            risultato[squadra_id] = risultato_candidato[squadra_id]
            ultima_revisione[squadra_id] = (
                TipoRevisioneSquadra.MULTIARIA,
                revisione.id,
            )
    return sorted(
        (risultato[squadra_id] for squadra_id in attive),
        key=lambda squadra: squadra.num,
    )


def proietta_squadra(
    squadre: typing.Iterable[Squadra],
    revisioni_unarie: typing.Iterable[RevisioneUnariaSquadra],
    revisioni_multiarie: typing.Iterable[RevisioneMultiariaSquadra],
    squadra_id: int,
) -> Squadra:
    """Proietta una squadra usando il contesto completo della gara."""
    squadre_proiettate = proietta_squadre(
        squadre, revisioni_unarie, revisioni_multiarie
    )
    try:
        return next(
            squadra
            for squadra in squadre_proiettate
            if squadra.id == squadra_id
        )
    except StopIteration as errore:
        raise ValueError("La squadra richiesta non esiste") from errore
