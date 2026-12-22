# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Esportazione completa del JSON nativo di mersenne."""

import dataclasses
import datetime as dt
import typing

import mersenne_backend.api.punteggio
import mersenne_backend.dominio.gara
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.tempo
import mersenne_backend.io.json
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.contesto_proiezione
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punteggio
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo


def _riferimento(famiglia: str, sequenza: int) -> str:
    return f"{famiglia}:PROT:{sequenza}"


def _riferimento_origine(famiglia: str, numero: int) -> str:
    return f"{famiglia}:origine:{numero}"


def _timestamp(valore: dt.datetime) -> dt.datetime:
    if valore.tzinfo is None or valore.utcoffset() is None:
        return valore.replace(tzinfo=dt.UTC)
    return valore


def _tempo_normalizzato(valore: dt.timedelta | None) -> dt.timedelta | None:
    if valore is None:
        return None
    return dt.timedelta(milliseconds=valore // dt.timedelta(milliseconds=1))


def _tempo_millisecondi(valore: int | None) -> dt.timedelta | None:
    """Converte un tempo persistito nella rappresentazione del JSON."""
    return None if valore is None else dt.timedelta(milliseconds=valore)


def _punto(
    sequenza: int | None, tempo: dt.timedelta | None
) -> dict[str, int | str | None]:
    tempo_normalizzato = _tempo_normalizzato(tempo)
    return {
        "sequenza": sequenza,
        "tempo": (
            None
            if tempo_normalizzato is None
            else mersenne_backend.io.json._serializza_tempo(tempo_normalizzato)
        ),
    }


def _configurazione_dict(
    configurazione: mersenne_backend.dominio.gara.Gara,
) -> dict[str, object]:
    risultato = typing.cast(
        "dict[str, object]", dataclasses.asdict(configurazione)
    )
    for campo in (
        "bonus_punti_per_ordine_risposte_corrette",
        "bonus_punti_per_soluzione_completa",
        "criteri_spareggio",
    ):
        risultato[campo] = list(
            typing.cast("tuple[object, ...]", risultato[campo])
        )
    return risultato


async def _tempo_registrazione(
    cronologia: mersenne_backend.dominio.tempo.CronologiaGara,
    istante: dt.datetime,
) -> dt.timedelta | None:
    return _tempo_normalizzato(
        mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
            cronologia, _timestamp(istante)
        )
    )


def _configurazione_iniziale(
    gara: mersenne_backend.persistenza.gara.Gara,
) -> dict[str, object]:
    campi = (
        "durata_secondi",
        "durata_crescita_secondi",
        "durata_oscuramento_secondi",
        "intervallo_incremento_punti_problema_secondi",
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
    )
    risultato = {campo: getattr(gara, campo) for campo in campi}
    for campo in (
        "bonus_punti_per_ordine_risposte_corrette",
        "bonus_punti_per_soluzione_completa",
        "criteri_spareggio",
    ):
        risultato[campo] = list(
            typing.cast("tuple[object, ...]", risultato[campo])
        )
    return risultato


async def _viste(
    gara_id: int,
    punto: mersenne_backend.persistenza.punto_gara.PuntoGara,
    riferimenti_squadre: dict[int, str],
    riferimenti_problemi: dict[int, str],
    *,
    contesto_strutturale: (
        mersenne_backend.persistenza.contesto_proiezione.ContestoDatiStrutturali
        | None
    ) = None,
    contesto_operativo: (
        mersenne_backend.persistenza.contesto_proiezione.ContestoDatiOperativi
        | None
    ) = None,
) -> dict[str, object]:
    dati_punteggio = await (
        mersenne_backend.persistenza.punteggio.proietta_dati_punteggio(
            gara_id,
            punto,
            contesto_strutturale=contesto_strutturale,
            contesto_operativo=contesto_operativo,
        )
    )
    risultato_classifica = await (
        mersenne_backend.persistenza.punteggio.calcola_dati_classifica_squadre_gara
    )(gara_id, punto, dati_punteggio, contesto_operativo=contesto_operativo)
    classifica = mersenne_backend.api.punteggio._classifica_da_risultato(
        risultato_classifica
    )
    dati_contatori = dati_punteggio.contatori
    stato = mersenne_backend.api.punteggio._elenca_stato_problemi(
        dati_contatori, None
    )
    contatori = mersenne_backend.api.punteggio._elenca_contatori_problemi(
        dati_contatori, None
    )
    punteggi = mersenne_backend.api.punteggio._elenca_punteggi_problemi(
        dati_contatori
    )
    classifica_dati = []
    for elemento in classifica:
        valore = elemento.model_dump(mode="python")
        valore["squadra"] = riferimenti_squadre[valore.pop("squadra_id")]
        premio = valore.pop("premio_problema_id")
        valore["premio_problema"] = (
            None if premio is None else riferimenti_problemi[premio]
        )
        classifica_dati.append(valore)
    stato_dati = []
    for elemento in stato:
        valore = elemento.model_dump(mode="python")
        valore["problema"] = riferimenti_problemi[valore.pop("problema_id")]
        valore["squadra"] = riferimenti_squadre[valore.pop("squadra_id")]
        stato_dati.append(valore)
    contatori_dati = []
    for elemento in contatori:
        valore = elemento.model_dump(mode="python")
        valore["problema"] = riferimenti_problemi[valore.pop("problema_id")]
        per_squadra = valore.pop("per_squadra")
        valore["per_squadra"] = {
            riferimenti_squadre[squadra_id]: dati
            for squadra_id, dati in per_squadra.items()
        }
        contatori_dati.append(valore)
    punteggi_dati = []
    for elemento in punteggi:
        valore = elemento.model_dump(mode="python")
        valore["problema"] = riferimenti_problemi[valore.pop("problema_id")]
        punteggi_dati.append(valore)
    return {
        "classifica_squadre": classifica_dati,
        "stato_problemi": stato_dati,
        "contatori_problemi": contatori_dati,
        "punteggi_problemi": punteggi_dati,
    }


async def _snapshot_problema(
    gara_id: int,
    problema_id: int,
    sequenza: int,
    riferimento: str,
    num_originario: int,
    *,
    contesto_strutturale: (
        mersenne_backend.persistenza.contesto_proiezione.ContestoDatiStrutturali
        | None
    ) = None,
) -> dict[str, object]:
    problemi = await mersenne_backend.persistenza.problema.proietta_problemi(
        gara_id,
        mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=sequenza, tempo=None
        ),
        contesto_strutturale=contesto_strutturale,
    )
    problema = next(
        problema for problema in problemi if problema.id == problema_id
    )
    return {
        "riferimento": riferimento,
        "num_originario": num_originario,
        "num": problema.num,
        "nome": problema.nome,
        "risposta_corretta": problema.risposta_corretta,
        "valore_iniziale": problema.valore_iniziale,
    }


async def _snapshot_squadra(
    gara_id: int,
    squadra_id: int,
    sequenza: int,
    riferimento: str,
    num_originario: int,
    *,
    contesto_strutturale: (
        mersenne_backend.persistenza.contesto_proiezione.ContestoDatiStrutturali
        | None
    ) = None,
) -> dict[str, object]:
    squadre = await mersenne_backend.persistenza.squadra.proietta_squadre(
        gara_id,
        mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=sequenza, tempo=None
        ),
        contesto_strutturale=contesto_strutturale,
    )
    squadra = next(squadra for squadra in squadre if squadra.id == squadra_id)
    return {
        "riferimento": riferimento,
        "num_originario": num_originario,
        "num": squadra.num,
        "nome": squadra.nome,
        "ospite": squadra.ospite,
    }


async def _eventi(
    gara: mersenne_backend.persistenza.gara.Gara,
    punto_finale: mersenne_backend.persistenza.punto_gara.PuntoGara,
    squadre: list[mersenne_backend.persistenza.squadra.Squadra],
    problemi: list[mersenne_backend.persistenza.problema.Problema],
    riferimenti_squadre: dict[int, str],
    riferimenti_problemi: dict[int, str],
    cronologia: mersenne_backend.dominio.tempo.CronologiaGara,
    contesto_strutturale: (
        mersenne_backend.persistenza.contesto_proiezione.ContestoDatiStrutturali
        | None
    ) = None,
    contesto_operativo: (
        mersenne_backend.persistenza.contesto_proiezione.ContestoDatiOperativi
        | None
    ) = None,
) -> list[dict[str, object]]:
    gara_id = gara.id
    # I percorsi di export passano punti finali risolti con sequenza numerica.
    limite: int = typing.cast("int", punto_finale.sequenza)
    if contesto_operativo is not None:
        contesto_operativo.verifica_punto(gara_id, punto_finale)
        if (
            contesto_strutturale is not None
            and contesto_strutturale is not contesto_operativo.strutturale
        ):
            raise ValueError(
                "I contesti strutturale e operativo non coincidono"
            )
        contesto_strutturale = contesto_operativo.strutturale
    elif contesto_strutturale is not None:
        contesto_strutturale.verifica_punto(gara_id, punto_finale)
    if contesto_strutturale is None:
        contesto_strutturale = await (
            mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_strutturali
        )(gara_id, punto_finale)
    if contesto_operativo is None:
        contesto_operativo = await (
            mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_operativi
        )(contesto_strutturale, punto_finale)
    stati = contesto_operativo.stati
    consegne = contesto_operativo.consegne
    revisioni_consegne = contesto_operativo.revisioni_consegne
    jolly = contesto_operativo.jolly
    revisioni_jolly = contesto_operativo.revisioni_jolly
    bonus = contesto_operativo.bonus_manuali
    revisioni_bonus = contesto_operativo.revisioni_bonus_manuali
    revisioni_gara = contesto_strutturale.revisioni_gara
    revisioni_problemi = contesto_strutturale.revisioni_unarie_problemi
    revisioni_problemi_multi = contesto_strutturale.revisioni_multiarie_problemi
    revisioni_squadre = contesto_strutturale.revisioni_unarie_squadre
    revisioni_squadre_multi = contesto_strutturale.revisioni_multiarie_squadre
    tutti: list[tuple[int, str, typing.Any]] = [
        *[(x.sequenza, "stato", x) for x in stati],
        *[(x.sequenza, "consegna", x) for x in consegne],
        *[(x.sequenza, "revisione_consegna", x) for x in revisioni_consegne],
        *[(x.sequenza, "jolly", x) for x in jolly],
        *[(x.sequenza, "revisione_jolly", x) for x in revisioni_jolly],
        *[(x.sequenza, "bonus", x) for x in bonus],
        *[(x.sequenza, "revisione_bonus", x) for x in revisioni_bonus],
        *[(x.sequenza, "revisione_gara", x) for x in revisioni_gara],
        *[(x.sequenza, "revisione_problema", x) for x in revisioni_problemi],
        *[
            (x.sequenza, "revisione_problema_multi", x)
            for x in revisioni_problemi_multi
        ],
        *[(x.sequenza, "revisione_squadra", x) for x in revisioni_squadre],
        *[
            (x.sequenza, "revisione_squadra_multi", x)
            for x in revisioni_squadre_multi
        ],
    ]
    tutti = [evento for evento in tutti if evento[0] <= limite]
    if len({evento[0] for evento in tutti}) != len(tutti):
        raise ValueError("La cronologia non ha sequenze globali uniche")
    per_id_consegna = {x.id: x.sequenza for x in revisioni_consegne}
    per_id_jolly = {x.id: x.sequenza for x in revisioni_jolly}
    per_id_bonus = {x.id: x.sequenza for x in revisioni_bonus}
    per_id_gara = {x.id: x.sequenza for x in revisioni_gara}
    per_id_problema = {("unaria", x.id): x.sequenza for x in revisioni_problemi}
    per_id_problema.update(
        {("multiaria", x.id): x.sequenza for x in revisioni_problemi_multi}
    )
    per_id_squadra = {("unaria", x.id): x.sequenza for x in revisioni_squadre}
    per_id_squadra.update(
        {("multiaria", x.id): x.sequenza for x in revisioni_squadre_multi}
    )
    risultato: list[dict[str, object]] = []
    for sequenza, famiglia, record in sorted(
        tutti, key=lambda evento: evento[0]
    ):
        timestamp = _timestamp(typing.cast("dt.datetime", record.avvenuto_il))
        tempo = await _tempo_registrazione(cronologia, timestamp)
        punto = _punto(sequenza, tempo)
        base: dict[str, object] = {
            "persistente": True,
            "sequenza": sequenza,
            "esecuzione_id": record.__dict__["esecuzione_id"],
            "linea_autorita_id": record.__dict__["linea_autorita_id"],
            "avvenuto_il": timestamp,
            "punto": punto,
            "tempo_registrazione": tempo,
        }
        if famiglia == "stato":
            tipo = record.tipo.value
            base.update({"tipo": tipo, "stato": tipo, "tempo_gara": tempo})
        elif famiglia == "consegna":
            problema = (
                await mersenne_backend.persistenza.problema.proietta_problemi(
                    gara_id,
                    mersenne_backend.persistenza.punto_gara.PuntoGara(
                        sequenza=sequenza, tempo=tempo
                    ),
                    contesto_strutturale=contesto_strutturale,
                )
            )
            problema_ref = riferimenti_problemi[record.__dict__["problema_id"]]
            problema_effettivo = next(
                elemento
                for elemento in problema
                if elemento.id == record.__dict__["problema_id"]
            )
            base.update(
                {
                    "tipo": "consegna",
                    "riferimento": _riferimento("consegna", sequenza),
                    "squadra": riferimenti_squadre[
                        record.__dict__["squadra_id"]
                    ],
                    "problema": problema_ref,
                    "risposta_consegnata": record.risposta_consegnata,
                    "tempo_gara": dt.timedelta(
                        milliseconds=record.tempo_gara_millisecondi
                    ),
                    "corretta": record.risposta_consegnata
                    == problema_effettivo.risposta_corretta,
                }
            )
        elif famiglia == "jolly":
            base.update(
                {
                    "tipo": "jolly",
                    "riferimento": _riferimento("jolly", sequenza),
                    "riferimento_evento_originale": _riferimento(
                        "jolly", sequenza
                    ),
                    "squadra": riferimenti_squadre[
                        record.__dict__["squadra_id"]
                    ],
                    "problema": riferimenti_problemi[record.problema_id],
                    "tempo_gara": dt.timedelta(
                        milliseconds=record.tempo_gara_millisecondi
                    ),
                }
            )
        elif famiglia == "bonus":
            base.update(
                {
                    "tipo": "bonus_manuale",
                    "riferimento": _riferimento("bonus-manuale", sequenza),
                    "riferimento_evento_originale": _riferimento(
                        "bonus-manuale", sequenza
                    ),
                    "squadra": riferimenti_squadre[
                        record.__dict__["squadra_id"]
                    ],
                    "punti": record.punti,
                    "tempo_gara": dt.timedelta(
                        milliseconds=record.tempo_gara_millisecondi
                    ),
                }
            )
        elif famiglia == "revisione_gara":
            revisione_precedente_id = record.__dict__["revisione_precedente_id"]
            precedente = (
                None
                if revisione_precedente_id is None
                else f"PROT:{per_id_gara[revisione_precedente_id]}"
            )
            configurazione = (
                await mersenne_backend.persistenza.gara.proietta_gara(
                    gara,
                    mersenne_backend.persistenza.punto_gara.PuntoGara(
                        sequenza=sequenza, tempo=tempo
                    ),
                    contesto_strutturale=contesto_strutturale,
                )
            )
            modificati = list(record.campi_modificati)
            snapshot = _configurazione_dict(configurazione)
            tipo = (
                "revisione_bonus_ordine"
                if modificati == ["bonus_punti_per_ordine_risposte_corrette"]
                else "revisione_superbonus"
                if modificati == ["bonus_punti_per_soluzione_completa"]
                else "revisione_gara"
            )
            base.update(
                {
                    "tipo": tipo,
                    "riferimento": _riferimento("revisione-gara", sequenza),
                    "riferimento_revisione_precedente": precedente,
                    "operazione": "MODIFICA",
                    "campi_modificati": {
                        campo: snapshot[campo] for campo in modificati
                    },
                    "snapshot": snapshot,
                }
            )
        elif famiglia in {
            "revisione_consegna",
            "revisione_jolly",
            "revisione_bonus",
        }:
            if famiglia == "revisione_consegna":
                originario = next(
                    elemento
                    for elemento in consegne
                    if elemento.id == record.__dict__["consegna_id"]
                )
                riferimento_originario = _riferimento(
                    "consegna", originario.sequenza
                )
                precedente_id = record.__dict__["revisione_precedente_id"]
                precedente_sequenza = (
                    None
                    if precedente_id is None
                    else per_id_consegna[precedente_id]
                )
                problemi_punto = await (
                    mersenne_backend.persistenza.problema.proietta_problemi(
                        gara_id,
                        mersenne_backend.persistenza.punto_gara.PuntoGara(
                            sequenza=sequenza, tempo=tempo
                        ),
                        contesto_strutturale=contesto_strutturale,
                    )
                )
                effettive = await (
                    mersenne_backend.persistenza.consegna.proietta_consegne(
                        gara_id,
                        problemi_punto,
                        mersenne_backend.persistenza.punto_gara.PuntoGara(
                            sequenza=sequenza, tempo=tempo
                        ),
                        contesto_operativo=contesto_operativo,
                    )
                )
                if record.tipo.value == "eliminazione":
                    stato_precedente = await (
                        mersenne_backend.persistenza.consegna.proietta_consegne(
                            gara_id,
                            problemi_punto,
                            mersenne_backend.persistenza.punto_gara.PuntoGara(
                                sequenza=sequenza - 1, tempo=None
                            ),
                            contesto_operativo=contesto_operativo,
                        )
                    )
                    stato = next(
                        elemento
                        for elemento in stato_precedente
                        if elemento.id == originario.id
                    )
                else:
                    stato = next(
                        elemento
                        for elemento in effettive
                        if elemento.id == originario.id
                    )
                snapshot = {
                    "riferimento": riferimento_originario,
                    "squadra": riferimenti_squadre[stato.squadra_id],
                    "problema": riferimenti_problemi[stato.problema_id],
                    "risposta_consegnata": stato.risposta_consegnata,
                    "tempo_gara": stato.tempo_gara,
                    "corretta": (
                        stato.risposta_consegnata
                        == next(
                            problema.risposta_corretta
                            for problema in problemi_punto
                            if problema.id == stato.problema_id
                        )
                    ),
                    "avvenuto_il": _timestamp(originario.avvenuto_il),
                    "attiva": record.tipo.value != "eliminazione",
                }
                tipo = (
                    "eliminazione_consegna"
                    if record.tipo.value == "eliminazione"
                    else "revisione_consegna"
                )
                precedente = (
                    f"PROT:{originario.sequenza}"
                    if precedente_sequenza is None
                    else f"PROT:{precedente_sequenza}"
                )
                base.update(
                    {
                        "tipo": tipo,
                        "riferimento": _riferimento(
                            "revisione-consegna", sequenza
                        ),
                        "riferimento_evento_originale": riferimento_originario,
                        "riferimento_revisione_precedente": precedente,
                        "operazione": (
                            "ELIMINAZIONE"
                            if record.tipo.value == "eliminazione"
                            else "MODIFICA"
                        ),
                        "campi_modificati": (
                            {}
                            if record.tipo.value == "eliminazione"
                            else {
                                **(
                                    {}
                                    if record.squadra_id is None
                                    else {
                                        "squadra": riferimenti_squadre[
                                            record.squadra_id
                                        ]
                                    }
                                ),
                                **(
                                    {}
                                    if record.problema_id is None
                                    else {
                                        "problema": riferimenti_problemi[
                                            record.problema_id
                                        ]
                                    }
                                ),
                                **(
                                    {}
                                    if record.risposta_consegnata is None
                                    else {
                                        "risposta_consegnata": (
                                            record.risposta_consegnata
                                        )
                                    }
                                ),
                                **(
                                    {}
                                    if record.tempo_gara_millisecondi is None
                                    else {
                                        "tempo_gara": (
                                            mersenne_backend.io.json._serializza_tempo(
                                                dt.timedelta(
                                                    milliseconds=record.tempo_gara_millisecondi
                                                )
                                            )
                                        )
                                    }
                                ),
                            }
                        ),
                        "snapshot": snapshot,
                        "tempo_gara": stato.tempo_gara,
                        "corretta": snapshot["corretta"],
                    }
                )
            else:
                originario_id = (
                    record.__dict__["jolly_id"]
                    if famiglia == "revisione_jolly"
                    else record.__dict__["bonus_id"]
                )
                originari = jolly if famiglia == "revisione_jolly" else bonus
                originario = next(
                    elemento
                    for elemento in originari
                    if elemento.id == originario_id
                )
                famiglia_originaria = (
                    "jolly"
                    if famiglia == "revisione_jolly"
                    else "bonus-manuale"
                )
                riferimento_originario = _riferimento(
                    famiglia_originaria, originario.sequenza
                )
                precedenti = (
                    per_id_jolly
                    if famiglia == "revisione_jolly"
                    else per_id_bonus
                )
                precedente_id = record.__dict__["revisione_precedente_id"]
                precedente = (
                    f"PROT:{originario.sequenza}"
                    if precedente_id is None
                    else f"PROT:{precedenti[precedente_id]}"
                )
                punto_stato = mersenne_backend.persistenza.punto_gara.PuntoGara(
                    sequenza=sequenza, tempo=tempo
                )
                punto_precedente = (
                    mersenne_backend.persistenza.punto_gara.PuntoGara(
                        sequenza=sequenza - 1, tempo=None
                    )
                )
                if famiglia == "revisione_jolly":
                    effettive_precedenti = (
                        await mersenne_backend.persistenza.jolly.proietta_jolly(
                            gara_id,
                            punto_precedente,
                            contesto_operativo=contesto_operativo,
                        )
                    )
                else:
                    effettive_precedenti = await (
                        mersenne_backend.persistenza.bonus_manuale.proietta_bonus_manuali
                    )(
                        gara_id,
                        punto_precedente,
                        contesto_operativo=contesto_operativo,
                    )
                precedente_effettivo = next(
                    elemento
                    for elemento in effettive_precedenti
                    if elemento.id == originario.id
                )
                tempo_precedente_millisecondi = (
                    precedente_effettivo.tempo_gara
                    // dt.timedelta(milliseconds=1)
                )
                tempo_modificato = (
                    {}
                    if record.tempo_gara_millisecondi is None
                    or record.tempo_gara_millisecondi
                    == tempo_precedente_millisecondi
                    else {
                        "tempo_gara": (
                            mersenne_backend.io.json._serializza_tempo(
                                dt.timedelta(
                                    milliseconds=record.tempo_gara_millisecondi
                                )
                            )
                        )
                    }
                )
                if famiglia == "revisione_jolly":
                    effettive = (
                        await mersenne_backend.persistenza.jolly.proietta_jolly(
                            gara_id,
                            punto_stato,
                            contesto_operativo=contesto_operativo,
                        )
                    )
                    if record.tipo.value == "eliminazione":
                        effettive = await (
                            mersenne_backend.persistenza.jolly.proietta_jolly
                        )(
                            gara_id,
                            mersenne_backend.persistenza.punto_gara.PuntoGara(
                                sequenza=sequenza - 1, tempo=None
                            ),
                            contesto_operativo=contesto_operativo,
                        )
                    stato = next(
                        elemento
                        for elemento in effettive
                        if elemento.id == originario.id
                    )
                    snapshot = {
                        "riferimento": riferimento_originario,
                        "squadra": riferimenti_squadre[stato.squadra_id],
                        "problema": riferimenti_problemi[stato.problema_id],
                        "tempo_gara": stato.tempo_gara,
                        "avvenuto_il": _timestamp(originario.avvenuto_il),
                        "attiva": record.tipo.value != "eliminazione",
                    }
                    tipo = (
                        "eliminazione_jolly"
                        if record.tipo.value == "eliminazione"
                        else "revisione_jolly"
                    )
                    modificati = (
                        {}
                        if record.tipo.value == "eliminazione"
                        else {
                            **(
                                {}
                                if record.squadra_id is None
                                else {
                                    "squadra": riferimenti_squadre[
                                        record.squadra_id
                                    ]
                                }
                            ),
                            **(
                                {}
                                if record.problema_id is None
                                else {
                                    "problema": riferimenti_problemi[
                                        record.problema_id
                                    ]
                                }
                            ),
                            **tempo_modificato,
                        }
                    )
                else:
                    effettive = await (
                        mersenne_backend.persistenza.bonus_manuale.proietta_bonus_manuali
                    )(
                        gara_id,
                        punto_stato,
                        contesto_operativo=contesto_operativo,
                    )
                    if record.tipo.value == "eliminazione":
                        effettive = await (
                            mersenne_backend.persistenza.bonus_manuale.proietta_bonus_manuali
                        )(
                            gara_id,
                            mersenne_backend.persistenza.punto_gara.PuntoGara(
                                sequenza=sequenza - 1, tempo=None
                            ),
                            contesto_operativo=contesto_operativo,
                        )
                    stato = next(
                        elemento
                        for elemento in effettive
                        if elemento.id == originario.id
                    )
                    snapshot = {
                        "riferimento": riferimento_originario,
                        "squadra": riferimenti_squadre[stato.squadra_id],
                        "punti": stato.punti,
                        "tempo_gara": stato.tempo_gara,
                        "avvenuto_il": _timestamp(originario.avvenuto_il),
                        "attiva": record.tipo.value != "eliminazione",
                    }
                    tipo = (
                        "eliminazione_bonus_manuale"
                        if record.tipo.value == "eliminazione"
                        else "revisione_bonus_manuale"
                    )
                    modificati = (
                        {}
                        if record.tipo.value == "eliminazione"
                        else {
                            **(
                                {}
                                if record.punti is None
                                else {"punti": record.punti}
                            ),
                            **(
                                {}
                                if record.squadra_id is None
                                else {
                                    "squadra": riferimenti_squadre[
                                        record.squadra_id
                                    ]
                                }
                            ),
                            **tempo_modificato,
                        }
                    )
                base.update(
                    {
                        "tipo": tipo,
                        "riferimento": _riferimento(
                            "revisione-jolly"
                            if famiglia == "revisione_jolly"
                            else "revisione-bonus-manuale",
                            sequenza,
                        ),
                        "riferimento_evento_originale": riferimento_originario,
                        "riferimento_revisione_precedente": precedente,
                        "avvenuto_il": _timestamp(record.avvenuto_il),
                        "operazione": "ELIMINAZIONE"
                        if record.tipo.value == "eliminazione"
                        else "MODIFICA",
                        "campi_modificati": modificati,
                        "snapshot": snapshot,
                        "tempo_gara": stato.tempo_gara,
                    }
                )
        elif famiglia in {
            "revisione_problema",
            "revisione_problema_multi",
            "revisione_squadra",
            "revisione_squadra_multi",
        }:
            problema = famiglia.startswith("revisione_problema")
            multiaria = famiglia.endswith("_multi")
            famiglia_risorsa = "problema" if problema else "squadra"
            if multiaria:
                elementi = []
                ids = record.problemi_id if problema else record.squadre_id
                numeri = record.num
                nomi = record.nomi
                tipi_precedenti = record.revisioni_precedenti_tipo
                ids_precedenti = record.revisioni_precedenti_id
                for indice, risorsa_id in enumerate(ids):
                    riferimento = (
                        riferimenti_problemi[risorsa_id]
                        if problema
                        else riferimenti_squadre[risorsa_id]
                    )
                    numero_origine = next(
                        risorsa.num
                        for risorsa in (problemi if problema else squadre)
                        if risorsa.id == risorsa_id
                    )
                    snapshot = await (
                        _snapshot_problema if problema else _snapshot_squadra
                    )(
                        gara_id,
                        risorsa_id,
                        sequenza,
                        riferimento,
                        numero_origine,
                        contesto_strutturale=contesto_strutturale,
                    )
                    tipo_precedente = tipi_precedenti[indice]
                    precedente = (
                        f"DEF:{snapshot['num_originario']}"
                        if tipo_precedente is None
                        else "PROT:"
                        + str(
                            per_id_problema[
                                (tipo_precedente, ids_precedenti[indice])
                            ]
                            if problema
                            else per_id_squadra[
                                (tipo_precedente, ids_precedenti[indice])
                            ]
                        )
                    )
                    valori = {"num": numeri[indice], "nome": nomi[indice]}
                    if problema:
                        valori.update(
                            {
                                "risposta_corretta": record.risposte_corrette[
                                    indice
                                ],
                                "valore_iniziale": record.valori_iniziali[
                                    indice
                                ],
                            }
                        )
                        campi = {
                            chiave: valore
                            for chiave, valore in valori.items()
                            if valore is not None
                        }
                    else:
                        valori["ospite"] = typing.cast(
                            "list[bool]", record.ospiti
                        )[indice]
                        campi = {
                            chiave: valore
                            for chiave, valore in valori.items()
                            if valore is not None
                        }
                    elementi.append(
                        {
                            "riferimento": riferimento,
                            famiglia_risorsa: riferimento,
                            "predecessore": precedente,
                            "riferimento_evento_originale": riferimento,
                            "campi_modificati": campi,
                            "snapshot": snapshot,
                        }
                    )
                base.update(
                    {
                        "tipo": "revisione_multiaria_problemi"
                        if problema
                        else "revisione_multiaria_squadre",
                        "riferimento": _riferimento(
                            "revisione-multiaria-problemi"
                            if problema
                            else "revisione-multiaria-squadre",
                            sequenza,
                        ),
                        "avvenuto_il": _timestamp(record.avvenuto_il),
                        "operazione": "MODIFICA",
                        "elementi": elementi,
                    }
                )
            else:
                risorsa_id = (
                    record.__dict__["problema_id"]
                    if problema
                    else record.__dict__["squadra_id"]
                )
                riferimento = (
                    riferimenti_problemi[risorsa_id]
                    if problema
                    else riferimenti_squadre[risorsa_id]
                )
                numero_origine = next(
                    r.num
                    for r in (problemi if problema else squadre)
                    if r.id == risorsa_id
                )
                tipo_precedente = record.revisione_precedente_tipo
                precedente = (
                    f"DEF:{numero_origine}"
                    if tipo_precedente is None
                    else "PROT:"
                    + str(
                        per_id_problema[
                            (tipo_precedente, record.revisione_precedente_id)
                        ]
                        if problema
                        else per_id_squadra[
                            (tipo_precedente, record.revisione_precedente_id)
                        ]
                    )
                )
                numero_origine = next(
                    risorsa.num
                    for risorsa in (problemi if problema else squadre)
                    if risorsa.id == risorsa_id
                )
                snapshot = await (
                    _snapshot_problema if problema else _snapshot_squadra
                )(
                    gara_id,
                    risorsa_id,
                    sequenza - 1
                    if record.tipo.value == "eliminazione"
                    else sequenza,
                    riferimento,
                    numero_origine,
                    contesto_strutturale=contesto_strutturale,
                )
                if problema:
                    valori = {
                        "num": record.num,
                        "nome": record.nome,
                        "risposta_corretta": record.risposta_corretta,
                        "valore_iniziale": record.valore_iniziale,
                    }
                    tipo = (
                        "eliminazione_problema"
                        if record.tipo.value == "eliminazione"
                        else "revisione_problema"
                    )
                else:
                    valori = {
                        "num": record.num,
                        "nome": record.nome,
                        "ospite": record.ospite,
                    }
                    tipo = (
                        "eliminazione_squadra"
                        if record.tipo.value == "eliminazione"
                        else "revisione_squadra"
                    )
                base.update(
                    {
                        "tipo": tipo,
                        "riferimento": _riferimento(
                            f"revisione-{famiglia_risorsa}", sequenza
                        ),
                        f"{famiglia_risorsa}": riferimento,
                        "riferimento_evento_originale": riferimento,
                        "predecessore": precedente,
                        "avvenuto_il": _timestamp(record.avvenuto_il),
                        "operazione": "ELIMINAZIONE"
                        if record.tipo.value == "eliminazione"
                        else "MODIFICA",
                        "campi_modificati": {}
                        if record.tipo.value == "eliminazione"
                        else {
                            chiave: valore
                            for chiave, valore in valori.items()
                            if valore is not None
                        },
                        "snapshot": snapshot,
                    }
                )
        else:  # pragma: no cover
            raise ValueError(f"Famiglia persistente non gestita: {famiglia}")
        risultato.append(base)
    return risultato


def _punto_evento(
    evento: dict[str, object],
) -> mersenne_backend.persistenza.punto_gara.PuntoGara:
    """Restituisce il punto serializzato di un evento."""
    punto = typing.cast("dict[str, object]", evento["punto"])
    tempo = punto["tempo"]
    return mersenne_backend.persistenza.punto_gara.PuntoGara(
        sequenza=typing.cast("int | None", punto["sequenza"]),
        tempo=(
            None
            if tempo is None
            else mersenne_backend.io.json._parse_tempo(
                typing.cast("str", tempo)
            )
        ),
    )


def _confronta_punti_export(
    primo: mersenne_backend.persistenza.punto_gara.PuntoGara,
    secondo: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> int:
    """Confronta punti risolti per la selezione della cronologia esportata.

    I chiamanti risolvono entrambi i punti prima di arrivare a questo
    confronto. Gli eventi virtuali conservano una sequenza nel punto di gara,
    distinta dalla loro sequenza persistente nulla.
    """
    primo_sequenza = typing.cast("int", primo.sequenza)
    secondo_sequenza = typing.cast("int", secondo.sequenza)
    if primo_sequenza != secondo_sequenza:
        return -1 if primo_sequenza < secondo_sequenza else 1
    if primo.tempo is None or secondo.tempo is None:
        return 0
    if primo.tempo == secondo.tempo:
        return 0
    return -1 if primo.tempo < secondo.tempo else 1


def _verifica_rappresentabilita_creazioni(
    squadre: list[mersenne_backend.persistenza.squadra.Squadra],
    problemi: list[mersenne_backend.persistenza.problema.Problema],
    punto_iniziale: mersenne_backend.persistenza.punto_gara.PuntoGara,
    riferimenti_squadre: dict[int, str],
    riferimenti_problemi: dict[int, str],
    punto_iniziale_omesso: bool,
) -> None:
    """Rifiuta aggiunte dirette non dimostrabili nella base."""
    sequenza_x = punto_iniziale.sequenza or 0
    tempo_x = punto_iniziale.tempo
    risorse = [
        (
            "squadra",
            squadra.sequenza_creazione,
            squadra.tempo_creazione_millisecondi,
            riferimenti_squadre[squadra.id],
        )
        for squadra in squadre
    ] + [
        (
            "problema",
            problema.sequenza_creazione,
            problema.tempo_creazione_millisecondi,
            riferimenti_problemi[problema.id],
        )
        for problema in problemi
    ]
    for famiglia, sequenza, tempo_millisecondi, riferimento in risorse:
        tempo_creazione = (
            None
            if tempo_millisecondi is None
            else dt.timedelta(milliseconds=tempo_millisecondi)
        )
        if sequenza < sequenza_x:
            continue
        if sequenza > sequenza_x:
            raise ValueError(
                f"La {famiglia} {riferimento} è stata creata dopo il punto X"
            )
        if punto_iniziale_omesso and sequenza_x == 0 and tempo_x is None:
            continue
        if tempo_creazione is not None and tempo_x is not None:
            if tempo_creazione < tempo_x:
                continue
            if tempo_creazione > tempo_x:
                raise ValueError(
                    f"La creazione della {famiglia} {riferimento} "
                    "è successiva al punto X"
                )
        raise ValueError(
            f"La creazione della {famiglia} {riferimento} è ambigua "
            "rispetto al punto X"
        )


def _verifica_definizioni_al_punto_finale(
    squadre: list[mersenne_backend.persistenza.squadra.Squadra],
    problemi: list[mersenne_backend.persistenza.problema.Problema],
    punto_finale: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> None:
    """Rifiuta definizioni originarie non rappresentabili a Y."""
    sequenza_y = punto_finale.sequenza or 0
    tempo_y = punto_finale.tempo
    risorse = [
        (
            "squadra",
            squadra.sequenza_creazione,
            squadra.tempo_creazione_millisecondi,
        )
        for squadra in squadre
    ] + [
        (
            "problema",
            problema.sequenza_creazione,
            problema.tempo_creazione_millisecondi,
        )
        for problema in problemi
    ]
    for famiglia, sequenza, tempo_millisecondi in risorse:
        if sequenza > sequenza_y:
            raise ValueError(
                f"La definizione originaria della {famiglia} "
                "segue il punto finale storico"
            )
        if tempo_millisecondi is None:
            continue
        tempo_creazione = dt.timedelta(milliseconds=tempo_millisecondi)
        if tempo_y is None or tempo_creazione > tempo_y:
            raise ValueError(
                f"Il tempo di creazione della {famiglia} "
                "segue il punto finale storico"
            )


async def _eventi_virtuali(
    gara: mersenne_backend.persistenza.gara.Gara,
    eventi_persistenti: list[dict[str, object]],
    punto_finale: mersenne_backend.persistenza.punto_gara.PuntoGara,
    contesto_strutturale: (
        mersenne_backend.persistenza.contesto_proiezione.ContestoDatiStrutturali
        | None
    ) = None,
    contesto_operativo: (
        mersenne_backend.persistenza.contesto_proiezione.ContestoDatiOperativi
        | None
    ) = None,
) -> list[dict[str, object]]:
    """Materializza aggiornamenti temporali senza record persistenti."""
    if contesto_operativo is not None:
        contesto_operativo.verifica_punto(gara.id, punto_finale)
        if (
            contesto_strutturale is not None
            and contesto_strutturale is not contesto_operativo.strutturale
        ):
            raise ValueError(
                "I contesti strutturale e operativo non coincidono"
            )
        contesto_strutturale = contesto_operativo.strutturale
    elif contesto_strutturale is not None:
        contesto_strutturale.verifica_punto(gara.id, punto_finale)
    if contesto_strutturale is None:
        contesto_strutturale = await (
            mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_strutturali
        )(gara.id, punto_finale)
    risultato: list[dict[str, object]] = []
    precedente_tempo: dt.timedelta | None = None
    precedente_sequenza = 0

    async def aggiungi_intervallo(
        inizio: dt.timedelta | None, fine: dt.timedelta | None, sequenza: int
    ) -> None:
        if inizio is None or fine is None or fine <= inizio:
            return
        configurazione = await mersenne_backend.persistenza.gara.proietta_gara(
            gara,
            mersenne_backend.persistenza.punto_gara.PuntoGara(
                sequenza=sequenza, tempo=inizio
            ),
            contesto_strutturale=contesto_strutturale,
        )
        intervallo = dt.timedelta(
            seconds=configurazione.intervallo_incremento_punti_problema_secondi
        )
        limite = min(
            fine, dt.timedelta(seconds=configurazione.durata_crescita_secondi)
        )
        # Dopo la fine della crescita possono esistere ulteriori eventi
        # persistenti. In tal caso l'intervallo residuo è vuoto e non deve
        # essere passato al dominio, che rifiuta correttamente gli intervalli
        # invertiti.
        if limite <= inizio:
            return
        numero_incrementi = (
            mersenne_backend.dominio.tempo.calcola_numero_incrementi_temporali(
                inizio, limite, intervallo
            )
        )
        primo = inizio // intervallo + 1
        for offset in range(numero_incrementi):
            periodo = primo + offset
            tempo_virtuale = periodo * intervallo
            risultato.append(
                {
                    "tipo": "avanzamento_tempo",
                    "persistente": False,
                    "sequenza": None,
                    "punto": _punto(sequenza, tempo_virtuale),
                    "operazione": "avanzamento_tempo",
                    "punto_richiesto": _punto(sequenza, tempo_virtuale),
                    "tempo_gara": tempo_virtuale,
                    "periodo_incremento": periodo,
                }
            )

    for evento in eventi_persistenti:
        tempo = typing.cast(
            "dt.timedelta | None", evento["tempo_registrazione"]
        )
        sequenza = typing.cast("int", evento["sequenza"])
        await aggiungi_intervallo(precedente_tempo, tempo, precedente_sequenza)
        if tempo is not None:
            precedente_tempo = tempo
        precedente_sequenza = sequenza
    await aggiungi_intervallo(
        precedente_tempo, punto_finale.tempo, precedente_sequenza
    )
    return risultato


async def _costruisci_documento(
    gara_id: int,
    punto_finale: mersenne_backend.persistenza.punto_gara.PuntoGara,
    punto_iniziale: mersenne_backend.persistenza.punto_gara.PuntoGara | None,
    modalita: typing.Literal["completo", "incrementale"],
    punto_iniziale_omesso: bool = False,
    includi_viste: bool = True,
) -> (
    mersenne_backend.io.json.DocumentoJsonNativo
    | mersenne_backend.io.json.DocumentoJsonSorgenteModello
):
    contesto_strutturale = await (
        mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_strutturali
    )(gara_id, punto_finale)
    contesto_operativo = await (
        mersenne_backend.persistenza.contesto_proiezione.acquisisci_contesto_dati_operativi
    )(contesto_strutturale, punto_finale)
    gara = contesto_strutturale.gara
    esecuzione = await (
        mersenne_backend.persistenza.identita.Esecuzione.filter(gara_id=gara_id)
        .order_by("-generazione")
        .first()
    )
    linea_autorita = await (
        mersenne_backend.persistenza.identita.LineaAutorita.filter(
            gara_id=gara_id
        )
        .order_by("-generazione")
        .first()
    )
    if esecuzione is None or linea_autorita is None:
        raise RuntimeError("La gara non ha coordinate correnti persistite")
    squadre = list(contesto_strutturale.squadre)
    problemi = list(contesto_strutturale.problemi)
    if modalita == "completo":
        _verifica_definizioni_al_punto_finale(
            list(squadre), list(problemi), punto_finale
        )
    riferimenti_squadre = {
        squadra.id: _riferimento_origine("squadra", squadra.num)
        for squadra in squadre
    }
    riferimenti_problemi = {
        problema.id: _riferimento_origine("problema", problema.num)
        for problema in problemi
    }
    cronologia = mersenne_backend.persistenza.tempo.cronologia_dominio_da_stati(
        contesto_operativo.stati
    )
    eventi_persistenti = await _eventi(
        gara,
        punto_finale,
        list(squadre),
        list(problemi),
        riferimenti_squadre,
        riferimenti_problemi,
        cronologia,
        contesto_strutturale,
        contesto_operativo,
    )
    if modalita == "incrementale" and punto_iniziale is not None:
        _verifica_rappresentabilita_creazioni(
            list(squadre),
            list(problemi),
            punto_iniziale,
            riferimenti_squadre,
            riferimenti_problemi,
            punto_iniziale_omesso,
        )
    eventi_virtuali = await _eventi_virtuali(
        gara,
        eventi_persistenti,
        punto_finale,
        contesto_strutturale,
        contesto_operativo,
    )
    eventi_tutti = [*eventi_persistenti, *eventi_virtuali]
    if punto_iniziale is not None:
        eventi_tutti = [
            evento
            for evento in eventi_tutti
            if _confronta_punti_export(punto_iniziale, _punto_evento(evento))
            < 0
        ]
    eventi_tutti.sort(
        key=lambda evento: (
            -1
            if _punto_evento(evento).sequenza is None
            else _punto_evento(evento).sequenza,
            (
                dt.timedelta()
                if _punto_evento(evento).tempo is None
                else _punto_evento(evento).tempo
            ),
        )
    )
    cronologia_json: list[dict[str, object]] = []
    viste_precedenti: mersenne_backend.io.json.Viste | None = None
    for evento in eventi_tutti:
        punto_evento = _punto_evento(evento)
        if includi_viste:
            viste_correnti = mersenne_backend.io.json.Viste.model_validate(
                await _viste(
                    gara_id,
                    punto_evento,
                    dict(riferimenti_squadre),
                    dict(riferimenti_problemi),
                    contesto_strutturale=contesto_strutturale,
                    contesto_operativo=contesto_operativo,
                )
            )
            if viste_precedenti is None:
                cronologia_json.append(
                    {"evento": evento, "viste": viste_correnti}
                )
            else:
                cronologia_json.append(
                    {
                        "evento": evento,
                        "variazioni_viste": (
                            mersenne_backend.io.json.calcola_variazioni(
                                viste_precedenti, viste_correnti
                            )
                        ),
                    }
                )
            viste_precedenti = viste_correnti
        else:
            cronologia_json.append({"evento": evento})
    documento = {
        "formato": "mersenne",
        "versione_formato": 1,
        "esportato_il": dt.datetime.now(dt.UTC),
        "modalita": modalita,
        "punto_iniziale": (
            None
            if punto_iniziale is None
            else _punto(punto_iniziale.sequenza, punto_iniziale.tempo)
        ),
        "punto_finale": _punto(punto_finale.sequenza, punto_finale.tempo),
        "gara": {
            "riferimento": "gara:origine",
            "identita": gara.identita,
            "esecuzione_id": esecuzione.identita,
            "linea_autorita_id": linea_autorita.identita,
            "nome": gara.nome,
            "chiave_sorteggio": gara.chiave_sorteggio,
            "configurazione_iniziale": _configurazione_iniziale(gara),
        },
        "squadre": [
            {
                "riferimento": riferimenti_squadre[squadra.id],
                "identita": squadra.identita,
                "chiave_sorteggio": squadra.chiave_sorteggio,
                "num": squadra.num,
                "nome": squadra.nome,
                "ospite": squadra.ospite,
                "sequenza_creazione": squadra.sequenza_creazione,
                "tempo_creazione": _tempo_millisecondi(
                    squadra.tempo_creazione_millisecondi
                ),
            }
            for squadra in squadre
        ],
        "problemi": [
            {
                "riferimento": riferimenti_problemi[problema.id],
                "identita": problema.identita,
                "num": problema.num,
                "nome": problema.nome,
                "risposta_corretta": problema.risposta_corretta,
                "valore_iniziale": problema.valore_iniziale,
                "sequenza_creazione": problema.sequenza_creazione,
                "tempo_creazione": _tempo_millisecondi(
                    problema.tempo_creazione_millisecondi
                ),
            }
            for problema in problemi
        ],
        "cronologia": cronologia_json,
    }
    if includi_viste:
        return mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
            documento
        )
    return mersenne_backend.io.json.DocumentoJsonSorgenteModello.model_validate(
        documento
    )


async def _esporta_json_completo(
    gara_id: int,
    punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara | None,
    includi_viste: bool,
) -> (
    mersenne_backend.io.json.DocumentoJsonNativo
    | mersenne_backend.io.json.DocumentoJsonSorgenteModello
):
    punto_finale_omesso = punto_finale is None or (
        punto_finale.sequenza is None and punto_finale.tempo is None
    )
    if punto_finale_omesso:
        punto = await mersenne_backend.persistenza.tempo.risolvi_punto_corrente(
            gara_id
        )
    else:
        punto = await mersenne_backend.persistenza.tempo.risolvi_punto_scambio(
            gara_id, punto_finale
        )
    return await _costruisci_documento(
        gara_id, punto, None, "completo", includi_viste=includi_viste
    )


async def esporta_json_completo(
    gara_id: int,
    punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara | None = None,
) -> mersenne_backend.io.json.DocumentoJsonNativo:
    """Esporta la parte sorgente e le viste di una gara a un punto finale."""
    documento = await _esporta_json_completo(gara_id, punto_finale, True)
    if not isinstance(documento, mersenne_backend.io.json.DocumentoJsonNativo):
        raise TypeError(
            "L'export JSON completo non ha prodotto un documento arricchito"
        )
    return documento


async def _esporta_json_sorgente_completo(
    gara_id: int,
    punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara | None = None,
) -> mersenne_backend.io.json.DocumentoJsonSorgenteModello:
    """Esporta soltanto il livello sorgente, senza calcolare le viste."""
    documento = await _esporta_json_completo(gara_id, punto_finale, False)
    if not isinstance(
        documento, mersenne_backend.io.json.DocumentoJsonSorgenteModello
    ):
        raise TypeError(
            "L'export JSON sorgente non ha prodotto il modello sorgente"
        )
    return documento


async def _esporta_json_incrementale(
    gara_id: int,
    punto_iniziale: mersenne_backend.dominio.punto_gara.PuntoGara | None,
    punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara | None,
    includi_viste: bool,
) -> (
    mersenne_backend.io.json.DocumentoJsonNativo
    | mersenne_backend.io.json.DocumentoJsonSorgenteModello
):
    punto_iniziale_omesso = punto_iniziale is None
    if punto_iniziale_omesso:
        iniziale = mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=0, tempo=None
        )
    elif punto_iniziale.sequenza is None and punto_iniziale.tempo is None:
        iniziale = mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=0, tempo=None
        )
    else:
        iniziale = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_scambio(
                gara_id, punto_iniziale
            )
        )
    if punto_finale is None or (
        punto_finale.sequenza is None and punto_finale.tempo is None
    ):
        finale = (
            await mersenne_backend.persistenza.tempo.risolvi_punto_corrente(
                gara_id
            )
        )
    else:
        finale = await mersenne_backend.persistenza.tempo.risolvi_punto_scambio(
            gara_id, punto_finale
        )
    if _confronta_punti_export(finale, iniziale) < 0:
        raise ValueError("Il punto finale precede quello iniziale")
    return await _costruisci_documento(
        gara_id,
        finale,
        iniziale,
        "incrementale",
        punto_iniziale_omesso,
        includi_viste,
    )


async def esporta_json_incrementale(
    gara_id: int,
    punto_iniziale: mersenne_backend.dominio.punto_gara.PuntoGara | None = None,
    punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara | None = None,
) -> mersenne_backend.io.json.DocumentoJsonNativo:
    """Esporta l'intervallo aperto a sinistra e chiuso a destra."""
    documento = await _esporta_json_incrementale(
        gara_id, punto_iniziale, punto_finale, True
    )
    if not isinstance(documento, mersenne_backend.io.json.DocumentoJsonNativo):
        raise TypeError(
            "L'export JSON incrementale non ha prodotto un documento arricchito"
        )
    return documento


async def _esporta_json_sorgente_incrementale(
    gara_id: int,
    punto_iniziale: mersenne_backend.dominio.punto_gara.PuntoGara | None = None,
    punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara | None = None,
) -> mersenne_backend.io.json.DocumentoJsonSorgenteModello:
    """Esporta un intervallo sorgente senza calcolare le quattro viste."""
    documento = await _esporta_json_incrementale(
        gara_id, punto_iniziale, punto_finale, False
    )
    if not isinstance(
        documento, mersenne_backend.io.json.DocumentoJsonSorgenteModello
    ):
        raise TypeError(
            "L'export JSON sorgente non ha prodotto il modello sorgente"
        )
    return documento
