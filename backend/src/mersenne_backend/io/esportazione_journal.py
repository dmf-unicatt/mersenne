# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Esportazione del journal compatibile con MathRace."""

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


def _tempo_journal(valore: object) -> str:
    """Restituisce un timestamp journal, rifiutando il valore nullo."""
    if valore is None:
        raise ValueError(
            "Il journal non può rappresentare un evento senza tempo"
        )
    return str(valore)


def _numero_incrementi_temporali(
    inizio: dt.timedelta, fine: dt.timedelta, intervallo: dt.timedelta
) -> int:
    return (mersenne_backend.dominio.tempo.calcola_numero_incrementi_temporali)(
        inizio, fine, intervallo
    )


def _riferimento_numero(
    riferimento: object, definizioni: list[dict[str, object]]
) -> int:
    riferimento_testo = str(riferimento)
    for definizione in definizioni:
        if definizione["riferimento"] == riferimento_testo:
            return _intero(definizione["num"])
    raise ValueError(f"Riferimento logico non trovato: {riferimento_testo}")


def _punto_documento(
    documento: dict[str, object],
) -> mersenne_backend.persistenza.punto_gara.PuntoGara:
    punto = mersenne_backend.io.json.PuntoRisposta.model_validate(
        documento["punto_finale"]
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


def _calendario_virtuale(
    elementi: list[dict[str, object]],
    configurazione: dict[str, object],
    punto_finale: mersenne_backend.persistenza.punto_gara.PuntoGara,
) -> list[dict[str, object]]:
    """Genera il calendario journal dalla configurazione rappresentata."""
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


async def _proiezioni(
    gara_id: int, documento: dict[str, object]
) -> tuple[
    dict[str, object],
    list[dict[str, object]],
    list[dict[str, object]],
    list[dict[str, object]],
]:
    """Costruisce lo stato journal usando proiezioni autorevoli."""
    punto = _punto_documento(documento)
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
    squadre = [
        {
            **definizioni_squadre[originari_squadre[squadra.id].num],
            "num": squadra.num,
            "nome": squadra.nome,
            "ospite": squadra.ospite,
        }
        for squadra in squadre_proiettate
    ]
    problemi = [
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
    eventi = [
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
    configurazione = _configurazione_dominio_dict(gara_proiettata)
    eventi.extend(
        _calendario_virtuale(eventi_persistenti, configurazione, punto)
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
        eventi.append(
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
        eventi.append(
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
        eventi.append(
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
            _tempo_journal(dati.get("tempo_gara")),
            0 if not dati["persistente"] else 1,
            -1 if sequenza is None else _intero(sequenza),
        )

    eventi.sort(key=chiave)
    _verifica_eventi_dopo_termine(eventi)
    return (configurazione, problemi, squadre, eventi)


def _linea_definizione(definizione: dict[str, object], famiglia: str) -> str:
    nome = _nome(definizione)
    if famiglia == "problema":
        campo = f"{definizione['num']} {definizione['valore_iniziale']} 0000"
        return f"--- 004 {campo} {nome}"
    ospite = int(bool(definizione["ospite"]))
    return f"--- 005 {definizione['num']} {ospite} {nome} (--)"


def _nome(definizione: dict[str, object]) -> str:
    """Restituisce un nome journal senza alterarlo o introdurre escape."""
    nome = str(definizione["nome"])
    if "\n" in nome or "\r" in nome:
        raise ValueError("Il journal non può rappresentare nomi multilinea")
    return nome


def _tempo_evento(evento: dict[str, object]) -> str:
    return _tempo_journal(
        evento.get("tempo_registrazione", evento.get("tempo_gara"))
    )


def _tempo_effettivo(evento: dict[str, object]) -> str:
    """Tempo operativo risultante, distinto dal timestamp amministrativo."""
    return _tempo_journal(evento.get("tempo_gara"))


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
    punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara | None,
) -> dict[str, object]:
    documento = await (
        mersenne_backend.io.esportazione_json._esporta_json_sorgente_completo
    )(gara_id, punto_finale)
    return typing.cast("dict[str, object]", documento.model_dump(mode="json"))


def _configurazione_rappresentabile(configurazione: dict[str, object]) -> None:
    if (
        _intero(configurazione["durata_secondi"]) % 60
        or _intero(configurazione["durata_crescita_secondi"]) % 60
    ):
        raise ValueError(
            "La durata non è rappresentabile in minuti nel journal"
        )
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
                f"Il parametro {campo} non è rappresentabile nel journal"
            )
    if (
        configurazione[
            "blocco_incremento_punti_problema_per_risposta_"
            "errata_dopo_soluzioni_corrette"
        ]
        != 1
    ):
        raise ValueError(
            "Il blocco per risposta errata deve valere 1 nel journal"
        )


def _linea_configurazione(
    configurazione: dict[str, object],
    squadre: list[dict[str, object]],
    problemi: list[dict[str, object]],
) -> str:
    _configurazione_rappresentabile(configurazione)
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
        "blocco_incremento_punti_problema_per_risposta_errata_"
        "dopo_soluzioni_corrette"
    ]
    if blocco is None or limite is None or blocco_errori is None:
        raise ValueError(
            "I parametri nullable della configurazione non sono "
            "rappresentabili nel journal"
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


def _linea_operativa(
    evento: dict[str, object],
    squadre: list[dict[str, object]],
    problemi: list[dict[str, object]],
) -> str:
    """Serializza un evento operativo nella grammatica journal storica."""
    tempo = _tempo_effettivo(evento)
    protocollo = f"PROT:{evento['sequenza']}"
    tipo = str(evento["tipo"])
    if tipo not in {"consegna", "jolly", "bonus_manuale"}:
        raise ValueError(
            f"Evento operativo journal non rappresentabile: {tipo}"
        )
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
    return (
        f"{tempo} 130 {squadra_numero} {evento['punti']} {protocollo} "
        f"squadra {squadra_numero} bonus manuale"
    )


def _verifica_numerazione(
    definizioni: list[dict[str, object]], famiglia: str
) -> None:
    numeri = sorted(_intero(definizione["num"]) for definizione in definizioni)
    if numeri != list(range(1, len(numeri) + 1)):
        raise ValueError(
            f"La numerazione journal delle {famiglia} non è contigua: {numeri}"
        )


def _verifica_stato(
    configurazione: dict[str, object],
    problemi: list[dict[str, object]],
    squadre: list[dict[str, object]],
) -> None:
    """Verifica una rappresentazione journal completa e riutilizzabile."""
    _configurazione_rappresentabile(configurazione)
    if any(
        configurazione[campo] is None
        for campo in (
            "blocco_incremento_punti_problema_dopo_soluzioni_corrette",
            "max_risposte_errate_per_squadra_per_incremento_punti_problema",
            "blocco_incremento_punti_problema_per_risposta_"
            "errata_dopo_soluzioni_corrette",
        )
    ):
        raise ValueError(
            "I parametri nullable della configurazione non sono "
            "rappresentabili nel journal"
        )
    _verifica_numerazione(problemi, "problemi")
    _verifica_numerazione(squadre, "squadre")
    _lista_interi(configurazione["bonus_punti_per_ordine_risposte_corrette"])
    _lista_interi(configurazione["bonus_punti_per_soluzione_completa"])
    for definizione in [*problemi, *squadre]:
        _nome(definizione)


def _verifica_eventi_dopo_termine(eventi: list[dict[str, object]]) -> None:
    """Rifiuta ogni riga che il reader storico ignorerebbe dopo TERMINE."""
    termine_visto = False
    for elemento in eventi:
        tipo = str(_dati(elemento["evento"])["tipo"])
        if tipo == "termine":
            termine_visto = True
            continue
        if termine_visto:
            raise ValueError(
                "Il journal contiene un'operazione effettiva dopo TERMINE"
            )


def _linea_evento(
    evento: dict[str, object],
    squadre: list[dict[str, object]],
    problemi: list[dict[str, object]],
) -> str:
    """Serializza una voce già proiettata nella grammatica journal."""
    tipo = str(evento["tipo"])
    if not evento["persistente"]:
        return (
            f"{_tempo_journal(evento['tempo_gara'])} "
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
        return f"{_tempo_evento(evento)} {codice} {testo}"
    if tipo == "fine_inserimento_jolly":
        return f"{_tempo_evento(evento)} 121 fine inserimenti jolly"
    if tipo in {"consegna", "jolly", "bonus_manuale"}:
        return _linea_operativa(evento, squadre, problemi)
    raise ValueError(f"Evento journal non rappresentabile: {tipo}")


async def _esporta_journal_da_documento(
    gara_id: int, documento: dict[str, object]
) -> str:
    """Genera il journal dal documento JSON già disponibile."""
    (configurazione, problemi, squadre, eventi) = await _proiezioni(
        gara_id, documento
    )
    _verifica_stato(configurazione, problemi, squadre)
    linee = ["--- 001 inizializzazione simulatore"]
    bonus_ordine = _lista_interi(
        configurazione["bonus_punti_per_ordine_risposte_corrette"]
    )
    linee.append(
        "--- 002 " + _linea_configurazione(configurazione, squadre, problemi)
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
    linee.extend(_linea_definizione(x, "problema") for x in problemi)
    linee.extend(_linea_definizione(x, "squadra") for x in squadre)
    for elemento in eventi:
        linee.append(
            _linea_evento(_dati(elemento["evento"]), squadre, problemi)
        )
    linee.append("--- 999 fine simulatore")
    return "\n".join(linee) + "\n"


async def esporta_journal(
    gara_id: int,
    punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara | None = None,
) -> str:
    """Esporta il journal dello stato proiettato al punto finale."""
    documento = await _documento(gara_id, punto_finale)
    return await _esporta_journal_da_documento(gara_id, documento)
