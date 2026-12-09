# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Esportazione dei journal nativo esteso e legacy di mersenne.

Il journal è una proiezione testuale della cronologia già ricostruita
dall'exporter JSON.  Questo modulo non contiene un secondo replay del dominio:
usa il JSON come rappresentazione intermedia e applica soltanto la grammatica
del formato richiesto.
"""

import dataclasses
import datetime as dt
import typing

import mersenne_backend.dominio.gara
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.tempo
import mersenne_backend.io.esportazione_json
import mersenne_backend.io.json
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo

_DEFAULT_CRITERI = ["punteggio_jolly", "punteggi_problemi"]


def _dati(valore: object) -> dict[str, object]:
    return typing.cast("dict[str, object]", valore)


def _lista(valore: object) -> list[object]:
    return typing.cast("list[object]", valore)


def _intero(valore: object) -> int:
    return typing.cast("int", valore)


def _lista_interi(valore: object) -> list[int]:
    return [_intero(elemento) for elemento in _lista(valore)]


def _tempo(valore: object) -> str:
    """Formatta un tempo del JSON, distinguendo ``NULL`` da zero."""
    return "NULL" if valore is None else str(valore)


def _tempo_legacy(valore: object) -> str:
    """Restituisce un timestamp legacy, rifiutando il valore nullo."""
    if valore is None:
        raise ValueError(
            "Il journal legacy non può rappresentare un evento senza tempo"
        )
    return str(valore)


def _tempo_gara_legacy(evento: dict[str, object]) -> dt.timedelta:
    valore = evento.get("tempo_gara")
    if valore is None:
        raise ValueError(
            "Il journal legacy non può rappresentare un evento senza tempo"
        )
    return mersenne_backend.io.json._parse_tempo(str(valore))


def _numero_incrementi_temporali(
    inizio: dt.timedelta, fine: dt.timedelta, intervallo: dt.timedelta
) -> int:
    return (mersenne_backend.dominio.tempo.calcola_numero_incrementi_temporali)(
        inizio, fine, intervallo
    )


def _punto_intestazione(punto: object) -> str:
    dati = _dati(punto)
    sequenza = dati["sequenza"]
    sequenza_testo = sequenza if sequenza is not None else "NULL"
    return f"{sequenza_testo}@{_tempo(dati['tempo'])}"


def _escape(valore: object) -> str:
    testo = str(valore)
    if "\n" in testo or "\r" in testo:
        raise ValueError("Il journal non può rappresentare nomi multilinea")
    return testo.replace("\\", "\\\\").replace("|", "\\|")


def _riferimento_numero(
    riferimento: object, definizioni: list[dict[str, object]]
) -> int:
    riferimento_testo = str(riferimento)
    for definizione in definizioni:
        if definizione["riferimento"] == riferimento_testo:
            return _intero(definizione["num"])
    raise ValueError(f"Riferimento logico non trovato: {riferimento_testo}")


def _configurazione_compatta(
    configurazione: dict[str, object],
    numero_squadre: int,
    numero_ospiti: int,
    numero_problemi: int,
) -> str:
    iniziali = configurazione["punti_iniziali_squadra"]
    valore = configurazione.get("valore_iniziale_predefinito")
    # Il JSON conserva il valore nei problemi, mentre la configurazione
    # compatta del journal lo riceve dal chiamante.
    if valore is None:
        raise ValueError("Manca il valore iniziale predefinito")
    blocco = configurazione[
        "blocco_incremento_punti_problema_dopo_soluzioni_corrette"
    ]
    limite = configurazione[
        "max_risposte_errate_per_squadra_per_incremento_punti_problema"
    ]
    blocco_errori = configurazione[
        "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette"
    ]

    def intero_o_null(numero: object) -> str:
        return "NULL" if numero is None else str(numero)

    prefisso_squadre = str(numero_squadre)
    if numero_ospiti:
        prefisso_squadre += f"+{numero_ospiti}"
    prefisso_squadre += f":{intero_o_null(iniziali)}"
    blocco_errori_testo = (
        f"{intero_o_null(blocco)}.{intero_o_null(limite)}"
        f";{intero_o_null(blocco_errori)}"
    )
    durata = _intero(configurazione["durata_secondi"])
    crescita = _intero(configurazione["durata_crescita_secondi"])
    riduzione = durata - crescita
    criteri_valori = _lista(configurazione["criteri_spareggio"])
    criteri = (
        "[]"
        if not criteri_valori
        else "|".join(str(criterio) for criterio in criteri_valori)
    )
    premio = configurazione["criterio_assegnazione_premi"]
    return (
        f"{prefisso_squadre} {numero_problemi}:{valore} "
        f"{blocco_errori_testo} {durata}-{riduzione} "
        f"{configurazione['durata_oscuramento_secondi']} "
        f"{configurazione['intervallo_incremento_punti_problema_secondi']} "
        f"{configurazione['incremento_punti_problema_per_intervallo']} "
        f"{configurazione['incremento_punti_problema_per_risposta_errata']} "
        f"{configurazione['penalita_punti_squadra_per_risposta_errata']} "
        f"{configurazione['moltiplicatore_jolly']} {criteri} "
        f"{('NULL' if premio is None else premio)}"
    )


def _punto_documento(
    documento: dict[str, object], nome: str
) -> mersenne_backend.persistenza.punto_gara.PuntoGara:
    punto = mersenne_backend.io.json.PuntoRisposta.model_validate(
        documento[nome]
    )
    return mersenne_backend.persistenza.punto_gara.PuntoGara(
        sequenza=punto.sequenza, tempo=punto.tempo
    )


def _configurazione_dominio_dict(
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


def _calendario_virtuale_legacy(
    elementi: list[dict[str, object]],
    configurazione: dict[str, object],
    punto_finale: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> list[dict[str, object]]:
    """Genera il calendario legacy dalla configurazione rappresentata."""
    intervallo = dt.timedelta(
        seconds=_intero(
            configurazione["intervallo_incremento_punti_problema_secondi"]
        )
    )
    limite = dt.timedelta(
        seconds=_intero(configurazione["durata_crescita_secondi"])
    )
    risultato: list[dict[str, object]] = []
    precedente_tempo: dt.timedelta | None = None
    precedente_sequenza = 0
    terminata = False

    def aggiungi(
        inizio: dt.timedelta, fine: dt.timedelta, sequenza: int
    ) -> None:
        limite_intervallo = min(fine, limite)
        if limite_intervallo <= inizio:
            return
        numero = _numero_incrementi_temporali(
            inizio, limite_intervallo, intervallo
        )
        primo = inizio // intervallo + 1
        for offset in range(numero):
            tempo_virtuale = (primo + offset) * intervallo
            testo = mersenne_backend.io.json._serializza_tempo(tempo_virtuale)
            risultato.append(
                {
                    "evento": {
                        "tipo": "avanzamento_tempo",
                        "persistente": False,
                        "sequenza": None,
                        "punto": {"sequenza": sequenza, "tempo": testo},
                        "tempo_gara": testo,
                    }
                }
            )

    for elemento in elementi:
        evento = _dati(elemento["evento"])
        if not evento.get("persistente", False):
            continue
        sequenza_raw = evento.get("sequenza")
        if sequenza_raw is None:
            continue
        sequenza = _intero(sequenza_raw)
        tempo_testo = evento.get(
            "tempo_registrazione", evento.get("tempo_gara")
        )
        if tempo_testo is None:
            tempo = None
        elif isinstance(tempo_testo, dt.timedelta):
            tempo = tempo_testo
        else:
            tempo = mersenne_backend.io.json._parse_tempo(str(tempo_testo))
        if tempo is not None and precedente_tempo is not None:
            fine = (
                tempo
                if punto_finale.tempo is None
                else min(tempo, punto_finale.tempo)
            )
            aggiungi(precedente_tempo, fine, precedente_sequenza)
        precedente_tempo = tempo if tempo is not None else precedente_tempo
        precedente_sequenza = sequenza
        if evento["tipo"] == "termine":
            terminata = True
            break
    if (
        not terminata
        and precedente_tempo is not None
        and punto_finale.tempo is not None
    ):
        aggiungi(precedente_tempo, punto_finale.tempo, precedente_sequenza)
    return risultato


async def _proiezioni_legacy(
    gara_id: int, documento: dict[str, object], nome_punto: str
) -> tuple[
    dict[str, object],
    list[dict[str, object]],
    list[dict[str, object]],
    list[dict[str, object]],
]:
    """Costruisce lo stato legacy usando proiezioni autorevoli."""
    punto = _punto_documento(documento, nome_punto)
    gara = await mersenne_backend.persistenza.gara.Gara.get(id=gara_id)
    squadre_persistite = (
        await mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=gara_id
        )
    )
    problemi_persistiti = (
        await mersenne_backend.persistenza.problema.Problema.filter(
            gara_id=gara_id
        )
    )
    gara_proiettata = await mersenne_backend.persistenza.gara.proietta_gara(
        gara, punto
    )
    squadre_proiettate = (
        await mersenne_backend.persistenza.squadra.proietta_squadre(
            gara_id, punto
        )
    )
    problemi_proiettati = (
        await mersenne_backend.persistenza.problema.proietta_problemi(
            gara_id, punto
        )
    )
    consegne_proiettate = (
        await mersenne_backend.persistenza.consegna.proietta_consegne(
            gara_id, problemi_proiettati, punto
        )
    )
    jolly_proiettati = await mersenne_backend.persistenza.jolly.proietta_jolly(
        gara_id, punto
    )
    bonus_proiettati = (
        await mersenne_backend.persistenza.bonus_manuale.proietta_bonus_manuali(
            gara_id, punto
        )
    )

    definizioni_squadre = {
        _intero(definizione["num"]): definizione
        for definizione in (
            _dati(elemento) for elemento in _lista(documento["squadre"])
        )
    }
    definizioni_problemi = {
        _intero(definizione["num"]): definizione
        for definizione in (
            _dati(elemento) for elemento in _lista(documento["problemi"])
        )
    }
    originari_squadre = {squadra.id: squadra for squadra in squadre_persistite}
    originari_problemi = {
        problema.id: problema for problema in problemi_persistiti
    }
    squadre_legacy = [
        {
            **definizioni_squadre[originari_squadre[squadra.id].num],
            "num": squadra.num,
            "nome": squadra.nome,
            "ospite": squadra.ospite,
        }
        for squadra in squadre_proiettate
    ]
    problemi_legacy = [
        {
            **definizioni_problemi[originari_problemi[problema.id].num],
            "num": problema.num,
            "nome": problema.nome,
            "risposta_corretta": problema.risposta_corretta,
            "valore_iniziale": problema.valore_iniziale,
        }
        for problema in problemi_proiettati
    ]
    riferimenti_squadre = {
        squadra.id: definizioni_squadre[originari_squadre[squadra.id].num][
            "riferimento"
        ]
        for squadra in squadre_persistite
    }
    riferimenti_problemi = {
        problema.id: definizioni_problemi[originari_problemi[problema.id].num][
            "riferimento"
        ]
        for problema in problemi_persistiti
    }
    elementi_documento = [
        _dati(elemento) for elemento in _lista(documento["cronologia"])
    ]
    eventi_originari = {
        str(_dati(elemento["evento"])["riferimento"]): _dati(elemento["evento"])
        for elemento in elementi_documento
        if _dati(elemento["evento"])["tipo"]
        in {"consegna", "jolly", "bonus_manuale"}
    }
    eventi_persistenti = [
        elemento
        for elemento in elementi_documento
        if _dati(elemento["evento"])["persistente"]
    ]
    eventi_legacy = [
        elemento
        for elemento in eventi_persistenti
        if _dati(elemento["evento"])["tipo"]
        in {
            "avvio",
            "sospensione",
            "ripresa",
            "termine",
            "fine_inserimento_jolly",
        }
    ]
    configurazione_legacy = _configurazione_dominio_dict(gara_proiettata)
    eventi_legacy.extend(
        _calendario_virtuale_legacy(
            eventi_persistenti, configurazione_legacy, punto
        )
    )

    def evento_operativo(
        evento: dict[str, object],
        squadra_id: int,
        problema_id: int | None,
        tempo: dt.timedelta | None,
        **campi: object,
    ) -> dict[str, object]:
        risultato = {
            **evento,
            "persistente": True,
            "squadra": riferimenti_squadre[squadra_id],
            "tempo_gara": (
                None
                if tempo is None
                else mersenne_backend.io.json._serializza_tempo(tempo)
            ),
        }
        if problema_id is not None:
            risultato["problema"] = riferimenti_problemi[problema_id]
        risultato.update(campi)
        return risultato

    attive_squadre = {squadra.id for squadra in squadre_proiettate}
    attivi_problemi = {problema.id for problema in problemi_proiettati}
    consegne_persistite = await (
        mersenne_backend.persistenza.consegna.Consegna.filter(gara_id=gara_id)
    )
    per_id_consegna = {
        consegna.id: consegna for consegna in consegne_persistite
    }
    for consegna in consegne_proiettate:
        originario = per_id_consegna[consegna.id]
        riferimento = f"consegna:PROT:{originario.sequenza}"
        if (
            consegna.squadra_id not in attive_squadre
            or consegna.problema_id not in attivi_problemi
        ):
            continue
        eventi_legacy.append(
            {
                "evento": evento_operativo(
                    eventi_originari[riferimento],
                    consegna.squadra_id,
                    consegna.problema_id,
                    consegna.tempo_gara,
                    risposta_consegnata=consegna.risposta_consegnata,
                    corretta=consegna.corretta,
                    sequenza=consegna.sequenza,
                )
            }
        )
    per_id_jolly = {
        jolly.id: jolly
        for jolly in await mersenne_backend.persistenza.jolly.Jolly.filter(
            gara_id=gara_id
        )
    }
    for jolly in jolly_proiettati:
        originario = per_id_jolly[jolly.id]
        riferimento = f"jolly:PROT:{originario.sequenza}"
        if (
            jolly.squadra_id not in attive_squadre
            or jolly.problema_id not in attivi_problemi
        ):
            continue
        eventi_legacy.append(
            {
                "evento": evento_operativo(
                    eventi_originari[riferimento],
                    jolly.squadra_id,
                    jolly.problema_id,
                    jolly.tempo_gara,
                    sequenza=jolly.sequenza,
                )
            }
        )
    bonus_persistiti = await (
        mersenne_backend.persistenza.bonus_manuale.BonusManuale.filter(
            gara_id=gara_id
        )
    )
    per_id_bonus = {bonus.id: bonus for bonus in bonus_persistiti}
    for bonus in bonus_proiettati:
        originario = per_id_bonus[bonus.id]
        riferimento = f"bonus-manuale:PROT:{originario.sequenza}"
        if bonus.squadra_id not in attive_squadre:
            continue
        eventi_legacy.append(
            {
                "evento": evento_operativo(
                    eventi_originari[riferimento],
                    bonus.squadra_id,
                    None,
                    bonus.tempo_gara,
                    punti=bonus.punti,
                    sequenza=bonus.sequenza,
                )
            }
        )

    def chiave(evento: dict[str, object]) -> tuple[str, int, int]:
        dati = _dati(evento["evento"])
        punto = _dati(dati.get("punto", {}))
        sequenza = dati.get("sequenza", punto.get("sequenza"))
        return (
            _tempo_legacy(dati.get("tempo_gara")),
            0 if not dati["persistente"] else 1,
            -1 if sequenza is None else _intero(sequenza),
        )

    eventi_legacy.sort(key=chiave)
    _verifica_eventi_dopo_termine_legacy(eventi_legacy)
    return (
        configurazione_legacy,
        problemi_legacy,
        squadre_legacy,
        eventi_legacy,
    )


def _configurazione_linea(
    configurazione: dict[str, object],
    squadre: list[dict[str, object]],
    problemi: list[dict[str, object]],
) -> str:
    configurazione = {
        **configurazione,
        "valore_iniziale_predefinito": _valore_problema(problemi),
    }
    numero_ospiti = sum(bool(squadra["ospite"]) for squadra in squadre)
    return _configurazione_compatta(
        configurazione,
        len(squadre) - numero_ospiti,
        numero_ospiti,
        len(problemi),
    )


def _linea_definizione(
    definizione: dict[str, object], famiglia: str, esteso: bool
) -> str:
    creazione = (
        f"CREAZIONE:{definizione['sequenza_creazione']}@"
        f"{_tempo(definizione['tempo_creazione'])}"
    )
    nome = _escape(definizione["nome"]) if esteso else _nome_legacy(definizione)
    if famiglia == "problema":
        risposta = definizione["risposta_corretta"] if esteso else "0000"
        campo = (
            f"{definizione['num']} {definizione['valore_iniziale']} {risposta}"
        )
        if esteso:
            return f"--- 004 {campo} {creazione} {nome}"
        return f"--- 004 {campo} {nome}"
    ospite = int(bool(definizione["ospite"]))
    if esteso:
        return (
            f"--- 005 {definizione['num']} {definizione['chiave_sorteggio']} "
            f"{ospite} {creazione} {nome} (--)"
        )
    return f"--- 005 {definizione['num']} {ospite} {nome} (--)"


def _nome_legacy(definizione: dict[str, object]) -> str:
    """Restituisce un nome legacy senza alterarlo o introdurre escape."""
    nome = str(definizione["nome"])
    if "\n" in nome or "\r" in nome:
        raise ValueError(
            "Il journal legacy non può rappresentare nomi multilinea"
        )
    return nome


def _tempo_evento(evento: dict[str, object]) -> str:
    return _tempo(evento.get("tempo_registrazione", evento.get("tempo_gara")))


def _verifica_evento_esteso_rappresentabile(
    evento: dict[str, object], tipo: str
) -> None:
    """Rifiuta gli eventi estesi con due tempi non rappresentabili."""
    if tipo not in {"consegna", "jolly", "bonus_manuale"}:
        return
    tempo_gara = evento.get("tempo_gara")
    tempo_registrazione = evento.get("tempo_registrazione")
    if tempo_gara is None or tempo_registrazione is None:
        raise ValueError(
            "Il journal esteso richiede entrambi i tempi dell'evento operativo"
        )
    tempo_gara_parsed = (
        tempo_gara
        if isinstance(tempo_gara, dt.timedelta)
        else mersenne_backend.io.json._parse_tempo(str(tempo_gara))
    )
    tempo_registrazione_parsed = (
        tempo_registrazione
        if isinstance(tempo_registrazione, dt.timedelta)
        else mersenne_backend.io.json._parse_tempo(str(tempo_registrazione))
    )
    if tempo_gara_parsed != tempo_registrazione_parsed:
        raise ValueError(
            "Il journal esteso non può rappresentare tempi effettivi e "
            "di registrazione differenti per un evento operativo"
        )


def _tempo_evento_legacy(evento: dict[str, object]) -> str:
    return _tempo_legacy(
        evento.get("tempo_registrazione", evento.get("tempo_gara"))
    )


def _tempo_effettivo_legacy(evento: dict[str, object]) -> str:
    """Tempo operativo risultante, distinto dal timestamp amministrativo."""
    return _tempo_legacy(evento.get("tempo_gara"))


def _linea_revisione_operativa(
    evento: dict[str, object],
    eventi: list[dict[str, object]],
    squadre: list[dict[str, object]],
    problemi: list[dict[str, object]],
    codice: str,
) -> str:
    del eventi
    snapshot = _dati(evento["snapshot"])
    team = _riferimento_numero(snapshot["squadra"], squadre)
    problema = (
        _riferimento_numero(snapshot["problema"], problemi)
        if "problema" in snapshot
        else None
    )
    pred = str(evento["riferimento_revisione_precedente"])
    tempo_effettivo = _tempo(snapshot.get("tempo_gara"))
    if codice == "111":
        return (
            f"{_tempo_evento(evento)} 111 {pred} {tempo_effettivo} "
            f"{team} {problema} {snapshot['risposta_consegnata']} "
            f"PROT:{evento['sequenza']}"
        )
    if codice == "122":
        return (
            f"{_tempo_evento(evento)} 122 {pred} {tempo_effettivo} "
            f"{team} {problema} PROT:{evento['sequenza']}"
        )
    return (
        f"{_tempo_evento(evento)} 131 {pred} {tempo_effettivo} {team} "
        f"{snapshot['punti']} PROT:{evento['sequenza']}"
    )


def _linea_evento_esteso(
    elemento: dict[str, object],
    eventi: list[dict[str, object]],
    squadre: list[dict[str, object]],
    problemi: list[dict[str, object]],
) -> str:
    evento = _dati(elemento["evento"])
    tipo = str(evento["tipo"])
    _verifica_evento_esteso_rappresentabile(evento, tipo)
    if not evento["persistente"]:
        return f"{_tempo(evento['tempo_gara'])} 101 aggiorna punteggio esercizi"
    tempo = _tempo_evento(evento)
    sequenza = evento["sequenza"]
    if tipo in {"avvio", "sospensione", "ripresa", "termine"}:
        codici = {
            "avvio": ("200", "inizio gara"),
            "sospensione": ("201", "sospensione gara"),
            "ripresa": ("202", "ripresa gara"),
            "termine": ("210", "fine gara"),
        }
        codice, testo = codici[tipo]
        return f"{tempo} {codice} {testo} PROT:{sequenza}"
    if tipo == "fine_inserimento_jolly":
        return f"{tempo} 121 fine inserimenti jolly PROT:{sequenza}"
    if tipo == "consegna":
        return (
            f"{tempo} 110 {_riferimento_numero(evento['squadra'], squadre)} "
            f"{_riferimento_numero(evento['problema'], problemi)} "
            f"{evento['risposta_consegnata']} PROT:{sequenza}"
        )
    if tipo == "jolly":
        return (
            f"{tempo} 120 {_riferimento_numero(evento['squadra'], squadre)} "
            f"{_riferimento_numero(evento['problema'], problemi)} "
            f"PROT:{sequenza}"
        )
    if tipo == "bonus_manuale":
        return (
            f"{tempo} 130 {_riferimento_numero(evento['squadra'], squadre)} "
            f"{evento['punti']} PROT:{sequenza}"
        )
    if tipo in {"revisione_consegna", "eliminazione_consegna"}:
        if tipo.startswith("eliminazione"):
            return (
                f"{tempo} 112 {evento['riferimento_revisione_precedente']} "
                f"PROT:{sequenza}"
            )
        return _linea_revisione_operativa(
            evento, eventi, squadre, problemi, "111"
        )
    if tipo in {"revisione_jolly", "eliminazione_jolly"}:
        if tipo.startswith("eliminazione"):
            return (
                f"{tempo} 123 {evento['riferimento_revisione_precedente']} "
                f"PROT:{sequenza}"
            )
        return _linea_revisione_operativa(
            evento, eventi, squadre, problemi, "122"
        )
    if tipo in {"revisione_bonus_manuale", "eliminazione_bonus_manuale"}:
        if tipo.startswith("eliminazione"):
            return (
                f"{tempo} 132 {evento['riferimento_revisione_precedente']} "
                f"PROT:{sequenza}"
            )
        return _linea_revisione_operativa(
            evento, eventi, squadre, problemi, "131"
        )
    if tipo in {
        "revisione_gara",
        "revisione_bonus_ordine",
        "revisione_superbonus",
    }:
        snapshot = _dati(evento["snapshot"])
        config_linea = _configurazione_compatta(
            {
                **snapshot,
                "valore_iniziale_predefinito": _valore_problema(problemi),
            },
            len(squadre) - sum(bool(x["ospite"]) for x in squadre),
            sum(bool(x["ospite"]) for x in squadre),
            len(problemi),
        )
        if tipo == "revisione_bonus_ordine":
            lista = _lista(snapshot["bonus_punti_per_ordine_risposte_corrette"])
            valori = " ".join(map(str, lista))
            return (
                f"{tempo} 041 {len(lista)}"
                + (f" {valori}" if valori else "")
                + f" PROT:{sequenza}"
            )
        if tipo == "revisione_superbonus":
            lista = _lista(snapshot["bonus_punti_per_soluzione_completa"])
            valori = " ".join(map(str, lista))
            return (
                f"{tempo} 042 {len(lista)}"
                + (f" {valori}" if valori else "")
                + f" PROT:{sequenza}"
            )
        ordine = _lista(snapshot["bonus_punti_per_ordine_risposte_corrette"])
        superbonus = _lista(snapshot["bonus_punti_per_soluzione_completa"])
        ordine_testo = " ".join(map(str, ordine))
        superbonus_testo = " ".join(map(str, superbonus))
        parti = [f"{tempo} 031 {config_linea}", str(len(ordine))]
        if ordine_testo:
            parti.append(ordine_testo)
        parti.append(str(len(superbonus)))
        if superbonus_testo:
            parti.append(superbonus_testo)
        parti.append(f"PROT:{sequenza}")
        return " ".join(parti)
    if tipo in {
        "revisione_problema",
        "revisione_squadra",
        "eliminazione_problema",
        "eliminazione_squadra",
    }:
        problema = tipo.endswith("problema")
        codice = "032" if problema else "035"
        if tipo.startswith("eliminazione"):
            codice = "034" if problema else "037"
        snapshot = _dati(evento["snapshot"])
        pred = str(evento["predecessore"])
        origine = _intero(snapshot["num_originario"])
        if tipo.startswith("eliminazione"):
            return f"{tempo} {codice} {pred} {origine} PROT:{sequenza}"
        if problema:
            return (
                f"{tempo} {codice} {pred} {origine} {snapshot['num']} "
                f"{snapshot['valore_iniziale']} "
                f"{snapshot['risposta_corretta']} "
                f"{_escape(snapshot['nome'])} PROT:{sequenza}"
            )
        return (
            f"{tempo} {codice} {pred} {origine} {snapshot['num']} "
            f"{int(bool(snapshot['ospite']))} {_escape(snapshot['nome'])} "
            f"(--) PROT:{sequenza}"
        )
    if tipo in {"revisione_multiaria_problemi", "revisione_multiaria_squadre"}:
        problema = tipo.endswith("problemi")
        codice = "033" if problema else "036"
        parti = [tempo, codice, str(len(_lista(evento["elementi"])))]
        for elemento_raw in _lista(evento["elementi"]):
            dato = _dati(elemento_raw)
            snapshot = _dati(dato["snapshot"])
            origine = _intero(snapshot["num_originario"])
            if problema:
                payload = (
                    f"{origine} {snapshot['num']} "
                    f"{snapshot['valore_iniziale']} "
                    f"{snapshot['risposta_corretta']} "
                    f"{_escape(snapshot['nome'])}"
                )
            else:
                payload = (
                    f"{origine} {snapshot['num']} "
                    f"{int(bool(snapshot['ospite']))} "
                    f"{_escape(snapshot['nome'])} (--)"
                )
            parti.extend(["|", str(dato["predecessore"]), payload])
        parti.extend(["|", f"PROT:{sequenza}"])
        return " ".join(parti)
    raise ValueError(f"Evento non rappresentabile nel journal esteso: {tipo}")


def _valore_problema(problemi: list[dict[str, object]]) -> int:
    """Restituisce il default ausiliario deterministico della riga 002/031.

    Il journal storico ha un solo campo per il valore predefinito, mentre il
    JSON conserva il valore di ogni problema.  In assenza di problemi si usa
    zero; altrimenti si usa il problema col numero più basso.  I valori
    individuali restano nelle righe 004/032/033.
    """
    if not problemi:
        return 0
    problema = min(
        enumerate(problemi),
        key=lambda coppia: _intero(coppia[1].get("num", coppia[0])),
    )[1]
    return _intero(problema["valore_iniziale"])


async def _documento(
    gara_id: int,
    punto_iniziale: mersenne_backend.dominio.punto_gara.PuntoGara | None,
    punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara | None,
    incrementale: bool,
) -> dict[str, object]:
    if incrementale:
        documento = await (
            mersenne_backend.io.esportazione_json._esporta_json_sorgente_incrementale
        )(gara_id, punto_iniziale, punto_finale)
    else:
        documento = await (
            mersenne_backend.io.esportazione_json._esporta_json_sorgente_completo
        )(gara_id, punto_finale)
    return typing.cast("dict[str, object]", documento.model_dump(mode="json"))


async def _risolvi_punto_legacy(
    gara_id: int,
    punto: mersenne_backend.dominio.punto_gara.PuntoGara | None,
    punto_iniziale: bool = False,
) -> mersenne_backend.persistenza.punto_gara.PuntoGara:
    """Risolve un estremo legacy secondo la semantica di X oppure Y."""
    if punto is None or (
        not punto_iniziale and punto.sequenza is None and punto.tempo is None
    ):
        return await mersenne_backend.persistenza.tempo.risolvi_punto_corrente(
            gara_id
        )
    if punto.sequenza is None and punto.tempo is None:
        return mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=0, tempo=None
        )
    return await mersenne_backend.persistenza.tempo.risolvi_punto_scambio(
        gara_id, punto
    )


def _linee_intestazione_estesa(
    documento: dict[str, object], chiave: int
) -> list[str]:
    modalita = str(documento["modalita"])
    if modalita == "completo":
        return [
            "--- 001 inizializzazione simulatore, formato mersenne esteso "
            f"completo CHIAVE:{chiave} "
            f"Y={_punto_intestazione(documento['punto_finale'])}"
        ]
    return [
        "--- 001 inizializzazione simulatore, formato mersenne esteso "
        f"incrementale CHIAVE:{chiave} "
        f"X={_punto_intestazione(documento['punto_iniziale'])} "
        f"Y={_punto_intestazione(documento['punto_finale'])}"
    ]


def _esporta_journal_esteso_da_documento(documento: dict[str, object]) -> str:
    """Genera il journal esteso dal documento JSON già disponibile."""
    incrementale = documento["modalita"] == "incrementale"
    gara = _dati(documento["gara"])
    squadre = [_dati(x) for x in _lista(documento["squadre"])]
    problemi = [_dati(x) for x in _lista(documento["problemi"])]
    elementi = [_dati(x) for x in _lista(documento["cronologia"])]
    linee = _linee_intestazione_estesa(
        documento, _intero(gara["chiave_sorteggio"])
    )
    includi_origini = not incrementale
    if includi_origini:
        configurazione = _dati(gara["configurazione_iniziale"])
        bonus_ordine = _lista_interi(
            configurazione["bonus_punti_per_ordine_risposte_corrette"]
        )
        linee.append(
            "--- 002 "
            + _configurazione_linea(configurazione, squadre, problemi)
        )
        linee.append(
            "--- 011 " + " ".join(map(str, [len(bonus_ordine), *bonus_ordine]))
        )
        superbonus = _lista_interi(
            configurazione["bonus_punti_per_soluzione_completa"]
        )
        linee.append(
            "--- 012 " + " ".join(map(str, [len(superbonus), *superbonus]))
        )
        linee.extend(_linea_definizione(x, "problema", True) for x in problemi)
        linee.extend(_linea_definizione(x, "squadra", True) for x in squadre)
    linee.extend(
        _linea_evento_esteso(x, elementi, squadre, problemi) for x in elementi
    )
    linee.append("--- 999 fine simulatore")
    return "\n".join(linee) + "\n"


async def esporta_journal_esteso(
    gara_id: int,
    punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara | None = None,
    punto_iniziale: mersenne_backend.dominio.punto_gara.PuntoGara | None = None,
) -> str:
    """Esporta un journal esteso completo o incrementale."""
    incrementale = punto_iniziale is not None
    documento = await _documento(
        gara_id, punto_iniziale, punto_finale, incrementale
    )
    return _esporta_journal_esteso_da_documento(documento)


async def esporta_journal_esteso_completo(
    gara_id: int,
    punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara | None = None,
) -> str:
    """Esporta il journal esteso completo."""
    return await esporta_journal_esteso(gara_id, punto_finale)


async def esporta_journal_esteso_incrementale(
    gara_id: int,
    punto_iniziale: mersenne_backend.dominio.punto_gara.PuntoGara | None = None,
    punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara | None = None,
) -> str:
    """Esporta il journal esteso incrementale."""
    if punto_iniziale is None:
        # L'export dall'inizio è un completo con una modalità esplicita, come
        # richiesto dal contratto: non si inventa una base X.
        return await esporta_journal_esteso_completo(gara_id, punto_finale)
    return await esporta_journal_esteso(gara_id, punto_finale, punto_iniziale)


def _legacy_configurazione_rappresentabile(
    configurazione: dict[str, object],
) -> None:
    if (
        _intero(configurazione["durata_secondi"]) % 60
        or _intero(configurazione["durata_crescita_secondi"]) % 60
    ):
        raise ValueError("La durata non è rappresentabile in minuti nel legacy")
    valori_attesi = {
        "durata_oscuramento_secondi": 0,
        "intervallo_incremento_punti_problema_secondi": 60,
        "incremento_punti_problema_per_intervallo": 1,
        "incremento_punti_problema_per_risposta_errata": 2,
        "penalita_punti_squadra_per_risposta_errata": 10,
        "moltiplicatore_jolly": 2,
        "criteri_spareggio": _DEFAULT_CRITERI,
        "criterio_assegnazione_premi": None,
    }
    for campo, valore in valori_attesi.items():
        if configurazione[campo] != valore:
            raise ValueError(
                f"Il parametro {campo} non è rappresentabile nel legacy"
            )
    if (
        configurazione[
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette"
        ]
        != 1
    ):
        raise ValueError(
            "Il blocco per risposta errata deve valere 1 nel legacy"
        )


def _linea_configurazione_legacy(
    configurazione: dict[str, object],
    squadre: list[dict[str, object]],
    problemi: list[dict[str, object]],
) -> str:
    _legacy_configurazione_rappresentabile(configurazione)
    numero_ospiti = sum(bool(x["ospite"]) for x in squadre)
    numero_squadre = len(squadre) - numero_ospiti
    iniziali = configurazione["punti_iniziali_squadra"]
    blocco = configurazione[
        "blocco_incremento_punti_problema_dopo_soluzioni_corrette"
    ]
    limite = configurazione[
        "max_risposte_errate_per_squadra_per_incremento_punti_problema"
    ]
    blocco_errori = configurazione[
        "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette"
    ]
    if blocco is None or limite is None or blocco_errori is None:
        raise ValueError(
            "I parametri nullable della configurazione non sono "
            "rappresentabili nel legacy"
        )
    prefisso = str(numero_squadre)
    if numero_ospiti:
        prefisso += f"+{numero_ospiti}"
    prefisso += "" if iniziali is None else f":{iniziali}"
    durata = _intero(configurazione["durata_secondi"]) // 60
    riduzione = (
        _intero(configurazione["durata_secondi"])
        - _intero(configurazione["durata_crescita_secondi"])
    ) // 60
    return (
        f"{prefisso} {len(problemi)}:{_valore_problema(problemi)} "
        f"{blocco}.{limite};{blocco_errori} "
        f"{durata}-{riduzione}"
    )


def _linea_operativa_legacy(
    evento: dict[str, object],
    squadre: list[dict[str, object]],
    problemi: list[dict[str, object]],
) -> str:
    """Serializza un evento operativo nella grammatica legacy storica."""
    tempo = _tempo_effettivo_legacy(evento)
    protocollo = f"PROT:{evento['sequenza']}"
    tipo = str(evento["tipo"])
    if tipo not in {"consegna", "jolly", "bonus_manuale"}:
        raise ValueError(f"Evento operativo legacy non rappresentabile: {tipo}")
    squadra_numero = _riferimento_numero(evento["squadra"], squadre)
    if tipo == "consegna":
        problema_numero = _riferimento_numero(evento["problema"], problemi)
        corretta = typing.cast("bool", evento["corretta"])
        esito = int(corretta)
        descrizione_esito = "corretta" if corretta else "errata"
        return (
            f"{tempo} 110 {squadra_numero} {problema_numero} {esito} "
            f"{protocollo} squadra {squadra_numero}, "
            f"Problema {problema_numero}: {descrizione_esito}"
        )
    if tipo == "jolly":
        problema_numero = _riferimento_numero(evento["problema"], problemi)
        return (
            f"{tempo} 120 {squadra_numero} {problema_numero} {protocollo} "
            f"squadra {squadra_numero} sceglie Problema {problema_numero} "
            "come jolly"
        )
    if tipo == "bonus_manuale":
        return (
            f"{tempo} 130 {squadra_numero} {evento['punti']} {protocollo} "
            f"squadra {squadra_numero} bonus manuale"
        )


def _verifica_numerazione_legacy(
    definizioni: list[dict[str, object]], famiglia: str
) -> None:
    numeri = sorted(_intero(definizione["num"]) for definizione in definizioni)
    if numeri != list(range(1, len(numeri) + 1)):
        raise ValueError(
            f"La numerazione legacy delle {famiglia} non è contigua: {numeri}"
        )


def _verifica_stato_legacy(
    configurazione: dict[str, object],
    problemi: list[dict[str, object]],
    squadre: list[dict[str, object]],
) -> None:
    """Verifica una rappresentazione legacy completa e riutilizzabile."""
    _legacy_configurazione_rappresentabile(configurazione)
    if any(
        configurazione[campo] is None
        for campo in (
            "blocco_incremento_punti_problema_dopo_soluzioni_corrette",
            "max_risposte_errate_per_squadra_per_incremento_punti_problema",
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette",
        )
    ):
        raise ValueError(
            "I parametri nullable della configurazione non sono "
            "rappresentabili nel legacy"
        )
    _verifica_numerazione_legacy(problemi, "problemi")
    _verifica_numerazione_legacy(squadre, "squadre")
    _lista_interi(configurazione["bonus_punti_per_ordine_risposte_corrette"])
    _lista_interi(configurazione["bonus_punti_per_soluzione_completa"])
    for definizione in [*problemi, *squadre]:
        _nome_legacy(definizione)


def _verifica_tempo_suffisso_legacy(
    eventi: list[dict[str, object]],
    punto_iniziale: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> None:
    """Rifiuta eventi del suffisso collocati prima della base legacy."""
    tempo_x = punto_iniziale.tempo
    sequenza_x = punto_iniziale.sequenza
    for elemento in eventi:
        evento = _dati(elemento["evento"])
        tempo = _tempo_gara_legacy(evento)
        if tempo_x is None or tempo > tempo_x:
            continue
        if tempo < tempo_x:
            raise ValueError(
                "Il delta legacy contiene un evento effettivo anteriore a X"
            )
        sequenza = evento.get("sequenza")
        punto = _dati(evento.get("punto", {}))
        if sequenza is None:
            sequenza = punto.get("sequenza")
        if sequenza_x is None or sequenza is None:
            raise ValueError(
                "Il delta legacy contiene un evento simultaneo non ordinabile"
            )
        if _intero(sequenza) <= sequenza_x:
            raise ValueError(
                "Il delta legacy contiene un evento non successivo a X"
            )


def _verifica_eventi_dopo_termine_legacy(
    eventi: list[dict[str, object]],
) -> None:
    """Rifiuta ogni riga che il reader storico ignorerebbe dopo TERMINE."""
    termine_visto = False
    for elemento in eventi:
        tipo = str(_dati(elemento["evento"])["tipo"])
        if tipo == "termine":
            termine_visto = True
            continue
        if termine_visto:
            raise ValueError(
                "Il journal legacy contiene un'operazione effettiva "
                "dopo TERMINE"
            )


async def _verifica_creazioni_legacy_incrementale(
    gara_id: int,
    punto_iniziale: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> None:
    """Riutilizza il controllo F.4.C per la base legacy esplicita."""
    squadre = list(
        await mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=gara_id
        )
    )
    problemi = list(
        await mersenne_backend.persistenza.problema.Problema.filter(
            gara_id=gara_id
        )
    )
    riferimenti_squadre = {
        squadra.id: f"squadra:origine:{squadra.num}" for squadra in squadre
    }
    riferimenti_problemi = {
        problema.id: f"problema:origine:{problema.num}" for problema in problemi
    }
    mersenne_backend.io.esportazione_json._verifica_rappresentabilita_creazioni(
        squadre,
        problemi,
        punto_iniziale,
        riferimenti_squadre,
        riferimenti_problemi,
        False,
    )


def _linea_evento_legacy(
    evento: dict[str, object],
    squadre: list[dict[str, object]],
    problemi: list[dict[str, object]],
) -> str:
    """Serializza una voce già proiettata nella grammatica legacy."""
    tipo = str(evento["tipo"])
    if not evento["persistente"]:
        return (
            f"{_tempo_legacy(evento['tempo_gara'])} "
            "101 aggiorna punteggio esercizi"
        )
    if tipo in {"avvio", "sospensione", "ripresa", "termine"}:
        codice = {
            "avvio": "200",
            "sospensione": "201",
            "ripresa": "202",
            "termine": "210",
        }[tipo]
        testo = {
            "avvio": "inizio gara",
            "sospensione": "sospensione gara",
            "ripresa": "ripresa gara",
            "termine": "fine gara",
        }[tipo]
        return f"{_tempo_evento_legacy(evento)} {codice} {testo}"
    if tipo == "fine_inserimento_jolly":
        return f"{_tempo_evento_legacy(evento)} 121 fine inserimenti jolly"
    if tipo in {"consegna", "jolly", "bonus_manuale"}:
        return _linea_operativa_legacy(evento, squadre, problemi)
    raise ValueError(f"Evento legacy non rappresentabile: {tipo}")


async def _esporta_journal_legacy_da_documento(
    gara_id: int, documento: dict[str, object]
) -> str:
    """Genera il journal legacy dal documento JSON già disponibile."""
    (
        configurazione,
        problemi_legacy,
        squadre_legacy,
        eventi_legacy,
    ) = await _proiezioni_legacy(gara_id, documento, "punto_finale")
    _verifica_stato_legacy(configurazione, problemi_legacy, squadre_legacy)
    linee = ["--- 001 inizializzazione simulatore"]
    bonus_ordine = _lista_interi(
        configurazione["bonus_punti_per_ordine_risposte_corrette"]
    )
    linee.append(
        "--- 002 "
        + _linea_configurazione_legacy(
            configurazione, squadre_legacy, problemi_legacy
        )
    )
    linee.append(
        "--- 011 " + " ".join(map(str, [len(bonus_ordine), *bonus_ordine]))
    )
    superbonus = _lista_interi(
        configurazione["bonus_punti_per_soluzione_completa"]
    )
    linee.append(
        "--- 012 " + " ".join(map(str, [len(superbonus), *superbonus]))
    )
    linee.extend(
        _linea_definizione(x, "problema", False) for x in problemi_legacy
    )
    linee.extend(
        _linea_definizione(x, "squadra", False) for x in squadre_legacy
    )
    for elemento in eventi_legacy:
        linee.append(
            _linea_evento_legacy(
                _dati(elemento["evento"]), squadre_legacy, problemi_legacy
            )
        )
    linee.append("--- 999 fine simulatore")
    return "\n".join(linee) + "\n"


async def esporta_journal_legacy_completo(
    gara_id: int,
    punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara | None = None,
) -> str:
    """Esporta il journal legacy dello stato proiettato al punto finale."""
    documento = await _documento(gara_id, None, punto_finale, False)
    return await _esporta_journal_legacy_da_documento(gara_id, documento)


async def esporta_journal_legacy_incrementale(
    gara_id: int,
    punto_iniziale: mersenne_backend.dominio.punto_gara.PuntoGara | None = None,
    punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara | None = None,
) -> str:
    """Esporta una transizione legacy verificandone la rappresentabilità."""
    if punto_iniziale is None:
        return await esporta_journal_legacy_completo(gara_id, punto_finale)
    punto_x = await _risolvi_punto_legacy(
        gara_id, punto_iniziale, punto_iniziale=True
    )
    punto_y = await _risolvi_punto_legacy(
        gara_id, punto_finale, punto_iniziale=False
    )
    await _verifica_creazioni_legacy_incrementale(gara_id, punto_x)
    if (
        mersenne_backend.io.esportazione_json._confronta_punti_export(
            punto_y, punto_x
        )
        < 0
    ):
        raise ValueError("Il punto finale precede quello iniziale")
    documento_x = await _documento(
        gara_id,
        None,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=punto_x.sequenza, tempo=punto_x.tempo
        ),
        False,
    )
    documento_y = await _documento(
        gara_id,
        None,
        mersenne_backend.dominio.punto_gara.PuntoGara(
            sequenza=punto_y.sequenza, tempo=punto_y.tempo
        ),
        False,
    )
    (
        configurazione_x,
        problemi_x,
        squadre_x,
        eventi_x,
    ) = await _proiezioni_legacy(gara_id, documento_x, "punto_finale")
    (
        configurazione_y,
        problemi_y,
        squadre_y,
        eventi_y,
    ) = await _proiezioni_legacy(gara_id, documento_y, "punto_finale")
    _verifica_stato_legacy(configurazione_x, problemi_x, squadre_x)
    _verifica_stato_legacy(configurazione_y, problemi_y, squadre_y)
    if configurazione_x != configurazione_y:
        raise ValueError(
            "Il delta legacy modifica la configurazione rappresentata"
        )
    if problemi_x != problemi_y or squadre_x != squadre_y:
        raise ValueError(
            "Il delta legacy modifica definizioni già necessarie alla base"
        )
    elementi_delta = eventi_y[len(eventi_x) :]
    _verifica_tempo_suffisso_legacy(elementi_delta, punto_x)
    if len(eventi_x) > len(eventi_y) or any(
        sinistra["evento"] != destra["evento"]
        for sinistra, destra in zip(eventi_x, eventi_y, strict=False)
    ):
        raise ValueError(
            "La rappresentazione legacy alla base non è un prefisso "
            "invariato dello stato finale"
        )
    linee = ["--- 001 inizializzazione simulatore"]
    for elemento in elementi_delta:
        linee.append(
            _linea_evento_legacy(
                _dati(elemento["evento"]), squadre_y, problemi_y
            )
        )
    linee.append("--- 999 fine simulatore")
    return "\n".join(linee) + "\n"


# Alias espliciti utili ai chiamanti interni, senza introdurre endpoint.
esporta_journal_completo = esporta_journal_esteso_completo
esporta_journal_incrementale = esporta_journal_esteso_incrementale
