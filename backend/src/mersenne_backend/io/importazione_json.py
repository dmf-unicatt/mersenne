# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Importazione completa del JSON nativo di mersenne."""

import copy
import datetime as dt
import typing

import tortoise.transactions

import mersenne_backend.dominio.problema
import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.squadra
import mersenne_backend.io.esportazione_json
import mersenne_backend.io.json
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente


def _millisecondi(valore: dt.timedelta) -> int:
    """Converte un tempo di gara già validato in millisecondi interi."""
    if valore.microseconds % 1000 != 0:
        raise ValueError(
            "Il tempo di gara importato deve avere precisione al millisecondo"
        )
    return valore // dt.timedelta(milliseconds=1)


def _protocollo(predecessore: str) -> int:
    """Estrae il numero da un predecessore PROT già validato."""
    if not predecessore.startswith("PROT:"):
        raise ValueError("Il predecessore deve usare il protocollo PROT")
    try:
        return int(predecessore[5:])
    except ValueError as errore:
        raise ValueError(
            "Il protocollo del predecessore non è numerico"
        ) from errore


def _valore_snapshot(campo: str, valore: object) -> object:
    """Converte un valore modificato nella rappresentazione dello snapshot."""
    if campo == "tempo_gara" and isinstance(valore, str):
        return mersenne_backend.io.json._parse_tempo(valore)
    return copy.deepcopy(valore)


def _snapshot_modificato(
    precedente: dict[str, object],
    campi_modificati: dict[str, object],
    eliminato: bool,
) -> dict[str, object]:
    """Applica le modifiche allo snapshot precedente senza usare il nuovo."""
    risultato = copy.deepcopy(precedente)
    for campo, valore in campi_modificati.items():
        risultato[campo] = _valore_snapshot(campo, valore)
    if eliminato and "attiva" in risultato:
        risultato["attiva"] = False
    return risultato


def _verifica_snapshot(
    snapshot: object,
    atteso: dict[str, object],
    ignora_correttezza: bool = False,
) -> None:
    """Rifiuta uno snapshot diverso da quello ricostruito dalla catena."""
    ricevuto = typing.cast(
        "dict[str, object]",
        typing.cast(
            "mersenne_backend.io.json.ModelloJson", snapshot
        ).model_dump(mode="json"),
    )
    ricevuto = typing.cast("dict[str, object]", _normalizza_timestamp(ricevuto))
    atteso = {
        campo: (
            mersenne_backend.io.json._serializza_tempo(valore)
            if isinstance(valore, dt.timedelta)
            else mersenne_backend.io.json._serializza_timestamp(valore)
            if isinstance(valore, dt.datetime)
            else valore
        )
        for campo, valore in atteso.items()
    }
    atteso = typing.cast("dict[str, object]", _normalizza_timestamp(atteso))
    if ignora_correttezza:
        ricevuto.pop("corretta", None)
        atteso = copy.deepcopy(atteso)
        atteso.pop("corretta", None)
    if ricevuto != atteso:
        raise ValueError("Lo snapshot non coincide con la catena ricostruita")


def _snapshot_consegna(evento: object) -> dict[str, object]:
    """Costruisce lo snapshot iniziale di una consegna."""
    consegna = typing.cast("mersenne_backend.io.json.EventoConsegna", evento)
    return {
        "riferimento": consegna.riferimento,
        "squadra": consegna.squadra,
        "problema": consegna.problema,
        "risposta_consegnata": consegna.risposta_consegnata,
        "tempo_gara": consegna.tempo_gara,
        "corretta": consegna.corretta,
        "consegnata_il": consegna.consegnata_il,
        "attiva": True,
    }


def _snapshot_jolly(evento: object) -> dict[str, object]:
    """Costruisce lo snapshot iniziale di un jolly."""
    jolly = typing.cast("mersenne_backend.io.json.EventoJolly", evento)
    return {
        "riferimento": jolly.riferimento,
        "squadra": jolly.squadra,
        "problema": jolly.problema,
        "tempo_gara": jolly.tempo_gara,
        "creato_il": jolly.creato_il,
        "attiva": True,
    }


def _snapshot_bonus(evento: object) -> dict[str, object]:
    """Costruisce lo snapshot iniziale di un bonus manuale."""
    bonus = typing.cast("mersenne_backend.io.json.EventoBonusManuale", evento)
    return {
        "riferimento": bonus.riferimento,
        "squadra": bonus.squadra,
        "punti": bonus.punti,
        "tempo_gara": bonus.tempo_gara,
        "creato_il": bonus.creato_il,
        "attiva": True,
    }


def _snapshot_problema(
    definizione: mersenne_backend.io.json.ProblemaIniziale,
) -> dict[str, object]:
    """Costruisce lo snapshot iniziale di un problema."""
    return {
        "riferimento": definizione.riferimento,
        "num_originario": definizione.num,
        "num": definizione.num,
        "nome": definizione.nome,
        "risposta_corretta": definizione.risposta_corretta,
        "valore_iniziale": definizione.valore_iniziale,
    }


def _snapshot_squadra(
    definizione: mersenne_backend.io.json.SquadraIniziale,
) -> dict[str, object]:
    """Costruisce lo snapshot iniziale di una squadra."""
    return {
        "riferimento": definizione.riferimento,
        "num_originario": definizione.num,
        "num": definizione.num,
        "nome": definizione.nome,
        "ospite": definizione.ospite,
    }


def _normalizza_vista(
    vista: dict[str, object],
    riferimenti_squadre: dict[str, str],
    riferimenti_problemi: dict[str, str],
) -> dict[str, object]:
    """Riporta i riferimenti dell'exporter a quelli del documento importato."""
    risultato = copy.deepcopy(vista)
    for riga in typing.cast(
        "list[dict[str, object]]", risultato["classifica_squadre"]
    ):
        riga["squadra"] = riferimenti_squadre[
            typing.cast("str", riga["squadra"])
        ]
        if riga["premio_problema"] is not None:
            riga["premio_problema"] = riferimenti_problemi[
                typing.cast("str", riga["premio_problema"])
            ]
    for riga in typing.cast(
        "list[dict[str, object]]", risultato["stato_problemi"]
    ):
        riga["problema"] = riferimenti_problemi[
            typing.cast("str", riga["problema"])
        ]
        riga["squadra"] = riferimenti_squadre[
            typing.cast("str", riga["squadra"])
        ]
    for riga in typing.cast(
        "list[dict[str, object]]", risultato["contatori_problemi"]
    ):
        riga["problema"] = riferimenti_problemi[
            typing.cast("str", riga["problema"])
        ]
        riga["per_squadra"] = {
            riferimenti_squadre[riferimento]: dati
            for riferimento, dati in typing.cast(
                "dict[str, object]", riga["per_squadra"]
            ).items()
        }
    for riga in typing.cast(
        "list[dict[str, object]]", risultato["punteggi_problemi"]
    ):
        riga["problema"] = riferimenti_problemi[
            typing.cast("str", riga["problema"])
        ]
    return risultato


def _cronologia_con_viste(
    documento: mersenne_backend.io.json.DocumentoJsonNativo,
) -> typing.Iterator[
    tuple[mersenne_backend.io.json.Cronologia, dict[str, object]]
]:
    """Produce un elemento e la sua vista corrente senza conservarli."""
    viste = mersenne_backend.io.json.ricostruisci_viste(documento.cronologia)
    for elemento, vista in zip(documento.cronologia, viste, strict=True):
        yield elemento, vista.model_dump(mode="python")


def _verifica_correttezza_consegne(
    documento_importato: mersenne_backend.io.json.DocumentoJsonBase,
    documento_esportato: mersenne_backend.io.json.DocumentoJsonBase,
) -> None:
    """Confronta gli esiti ricalcolati delle consegne e delle revisioni."""
    eventi_importati = {
        elemento.evento.sequenza: elemento.evento
        for elemento in documento_importato.cronologia
        if elemento.evento.persistente
    }
    eventi_esportati = {
        elemento.evento.sequenza: elemento.evento
        for elemento in documento_esportato.cronologia
        if elemento.evento.persistente
    }
    for sequenza, evento_importato in eventi_importati.items():
        evento_esportato = eventi_esportati.get(sequenza)
        if evento_esportato is None:
            raise ValueError("La cronologia esportata non coincide")
        if isinstance(
            evento_importato,
            (
                mersenne_backend.io.json.EventoConsegna,
                mersenne_backend.io.json.EventoRevisioneConsegna,
            ),
        ):
            if isinstance(
                evento_importato, mersenne_backend.io.json.EventoConsegna
            ):
                correttezza_esportata = typing.cast(
                    "mersenne_backend.io.json.EventoConsegna", evento_esportato
                ).corretta
            else:
                correttezza_esportata = typing.cast(
                    "mersenne_backend.io.json.EventoRevisioneConsegna",
                    evento_esportato,
                ).corretta
            if evento_importato.corretta != correttezza_esportata:
                raise ValueError("La correttezza della consegna non coincide")
            if isinstance(
                evento_importato,
                mersenne_backend.io.json.EventoRevisioneConsegna,
            ) and evento_importato.snapshot.corretta != (
                typing.cast(
                    "mersenne_backend.io.json.EventoRevisioneConsegna",
                    evento_esportato,
                ).snapshot.corretta
            ):
                raise ValueError("La correttezza dello snapshot non coincide")


def _mappa_riferimenti_eventi(
    documento_importato: mersenne_backend.io.json.DocumentoJsonBase,
    documento_esportato: mersenne_backend.io.json.DocumentoJsonBase,
) -> tuple[dict[str, str], dict[int, dict[str, str]]]:
    """Collega i riferimenti opachi agli eventi con la stessa sequenza."""
    mappa: dict[str, str] = {}
    mappa_elementi: dict[int, dict[str, str]] = {}
    mappa["gara:origine"] = documento_importato.gara.riferimento
    for definizione in documento_importato.squadre:
        mappa[f"squadra:origine:{definizione.num}"] = definizione.riferimento
    for definizione in documento_importato.problemi:
        mappa[f"problema:origine:{definizione.num}"] = definizione.riferimento
    eventi_importati = {
        elemento.evento.sequenza: elemento.evento
        for elemento in documento_importato.cronologia
        if elemento.evento.persistente
    }
    for elemento in documento_esportato.cronologia:
        evento = elemento.evento
        if not evento.persistente or not hasattr(evento, "riferimento"):
            continue
        evento_importato = eventi_importati.get(evento.sequenza)
        if evento_importato is None:
            raise ValueError(
                "Le cronologie non contengono gli stessi eventi persistenti"
            )
        if type(evento_importato) is not type(evento):
            raise ValueError(
                "Gli eventi persistenti appartengono a famiglie differenti"
            )
        mappa[typing.cast("str", evento.riferimento)] = typing.cast(
            "str",
            typing.cast(
                "dict[str, object]", evento_importato.model_dump(mode="json")
            )["riferimento"],
        )
        elementi_importati = getattr(evento_importato, "elementi", ())
        elementi_esportati = getattr(evento, "elementi", ())
        mappa_locale: dict[str, str] = {}
        for elemento_esportato in elementi_esportati:
            campo_risorsa = (
                "problema"
                if hasattr(elemento_esportato, "problema")
                else "squadra"
            )
            riferimento_risorsa = getattr(elemento_esportato, campo_risorsa)
            riferimento_importato = mappa.get(
                riferimento_risorsa, riferimento_risorsa
            )
            elemento_importato = next(
                (
                    candidato
                    for candidato in elementi_importati
                    if getattr(candidato, campo_risorsa)
                    == riferimento_importato
                ),
                None,
            )
            if elemento_importato is None:
                raise ValueError(
                    "Gli elementi delle revisioni multiarie non coincidono"
                )
            mappa_locale[elemento_esportato.riferimento] = mappa.get(
                elemento_esportato.riferimento_evento_originale,
                elemento_importato.riferimento_evento_originale,
            )
        if mappa_locale:
            mappa_elementi[evento.sequenza] = mappa_locale
    return mappa, mappa_elementi


def _mappa_elementi_documento(
    documento: mersenne_backend.io.json.DocumentoJsonBase, mappa: dict[str, str]
) -> dict[int, dict[str, str]]:
    """Collega i riferimenti locali degli elementi alla risorsa originaria."""
    risultato: dict[int, dict[str, str]] = {}
    for elemento_cronologia in documento.cronologia:
        evento = elemento_cronologia.evento
        elementi = getattr(evento, "elementi", ())
        if not elementi or evento.sequenza is None:
            continue
        risultato[evento.sequenza] = {
            elemento.riferimento: mappa.get(
                elemento.riferimento_evento_originale,
                elemento.riferimento_evento_originale,
            )
            for elemento in elementi
        }
    return risultato


def _normalizza_timestamp(valore: object) -> object:
    """Normalizza soltanto i campi che contengono timestamp assoluti."""
    campi_timestamp = {"avvenuto_il", "creato_il", "creata_il", "consegnata_il"}
    if isinstance(valore, dict):
        return {
            str(chiave): (
                mersenne_backend.io.json._serializza_timestamp(
                    mersenne_backend.io.json._parse_timestamp(
                        contenuto
                    ).astimezone(dt.UTC)
                )
                if str(chiave) in campi_timestamp
                else _normalizza_timestamp(contenuto)
            )
            for chiave, contenuto in valore.items()
        }
    if isinstance(valore, list):
        return [_normalizza_timestamp(elemento) for elemento in valore]
    return valore


def _normalizza_campo_riferimento(
    valore: dict[str, object], campo: str, mappa: dict[str, str]
) -> None:
    """Normalizza un campo noto come riferimento logico."""
    riferimento = valore.get(campo)
    if isinstance(riferimento, str):
        valore[campo] = mappa.get(riferimento, riferimento)


def _normalizza_evento_riferimenti(
    evento: dict[str, object],
    mappa: dict[str, str],
    mappa_elementi: dict[int, dict[str, str]] | None = None,
) -> dict[str, object]:
    """Normalizza soltanto i riferimenti previsti dalla struttura evento."""
    risultato = typing.cast(
        "dict[str, object]", _normalizza_timestamp(copy.deepcopy(evento))
    )
    campi_evento = (
        "riferimento",
        "riferimento_evento_originale",
        "riferimento_revisione_precedente",
        "squadra",
        "problema",
    )
    for campo in campi_evento:
        _normalizza_campo_riferimento(risultato, campo, mappa)
    snapshot = risultato.get("snapshot")
    if isinstance(snapshot, dict):
        for campo in ("riferimento", "squadra", "problema"):
            _normalizza_campo_riferimento(snapshot, campo, mappa)
    campi_modificati = risultato.get("campi_modificati")
    if isinstance(campi_modificati, dict):
        for campo in ("riferimento", "squadra", "problema"):
            _normalizza_campo_riferimento(campi_modificati, campo, mappa)
    elementi = risultato.get("elementi")
    if isinstance(elementi, list):
        sequenza = risultato.get("sequenza")
        mappa_locale = (
            {}
            if mappa_elementi is None or not isinstance(sequenza, int)
            else mappa_elementi.get(sequenza, {})
        )
        for elemento_oggetto in elementi:
            elemento = typing.cast("dict[str, object]", elemento_oggetto)
            riferimento = typing.cast("str", elemento["riferimento"])
            elemento["riferimento"] = mappa_locale.get(riferimento, riferimento)
            for campo in (
                "riferimento_evento_originale",
                "squadra",
                "problema",
            ):
                _normalizza_campo_riferimento(elemento, campo, mappa)
            elemento_snapshot = typing.cast(
                "dict[str, object]", elemento["snapshot"]
            )
            riferimento_snapshot = typing.cast(
                "str", elemento_snapshot["riferimento"]
            )
            elemento_snapshot["riferimento"] = mappa_locale.get(
                riferimento_snapshot, riferimento_snapshot
            )
            for campo in ("squadra", "problema"):
                _normalizza_campo_riferimento(elemento_snapshot, campo, mappa)
            elemento_modificati = typing.cast(
                "dict[str, object]", elemento["campi_modificati"]
            )
            for campo in ("squadra", "problema"):
                _normalizza_campo_riferimento(elemento_modificati, campo, mappa)
    return risultato


def _definizioni_normalizzate(
    documento: mersenne_backend.io.json.DocumentoJsonBase, mappa: dict[str, str]
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Restituisce definizioni ordinate per famiglia e numero originario."""
    squadre = sorted(documento.squadre, key=lambda definizione: definizione.num)
    problemi = sorted(
        documento.problemi, key=lambda definizione: definizione.num
    )
    return (
        [
            _normalizza_evento_riferimenti(
                definizione.model_dump(mode="json"), mappa
            )
            for definizione in squadre
        ],
        [
            _normalizza_evento_riferimenti(
                definizione.model_dump(mode="json"), mappa
            )
            for definizione in problemi
        ],
    )


def _evento_con_riferimento(
    documento: mersenne_backend.io.json.DocumentoJsonBase, riferimento: str
) -> dict[str, object] | None:
    """Restituisce l'evento persistente associato al riferimento."""
    for elemento in documento.cronologia:
        evento = elemento.evento
        if (
            evento.persistente
            and getattr(evento, "riferimento", None) == riferimento
        ):
            return evento.model_dump(mode="json")
    return None


def _snapshot_precedente(
    documento: mersenne_backend.io.json.DocumentoJsonBase,
    evento: dict[str, object],
) -> dict[str, object] | None:
    """Ricostruisce il precedente locale utile alle modifiche dichiarate."""
    predecessore = evento.get("predecessore")
    if isinstance(predecessore, str):
        if predecessore.startswith("PROT:"):
            sequenza = _protocollo(predecessore)
            precedente = next(
                (
                    elemento.evento
                    for elemento in documento.cronologia
                    if elemento.evento.persistente
                    and elemento.evento.sequenza == sequenza
                ),
                None,
            )
            if precedente is None:
                return None
            elementi = getattr(precedente, "elementi", ())
            campo_risorsa = "problema" if "problema" in evento else "squadra"
            riferimento_risorsa = evento.get(campo_risorsa)
            elemento = next(
                (
                    candidato
                    for candidato in elementi
                    if getattr(candidato, campo_risorsa, None)
                    == riferimento_risorsa
                ),
                None,
            )
            precedente_dict = (
                elemento.model_dump(mode="json")
                if elemento is not None
                else precedente.model_dump(mode="json")
            )
            return typing.cast(
                "dict[str, object]",
                precedente_dict.get("snapshot", precedente_dict),
            )
        try:
            numero_originario = int(predecessore[4:])
        except ValueError:
            return None
        campo_risorsa = "problema" if "problema" in evento else "squadra"
        definizioni = (
            documento.problemi
            if campo_risorsa == "problema"
            else documento.squadre
        )
        definizione = next(
            (
                elemento
                for elemento in definizioni
                if elemento.num == numero_originario
            ),
            None,
        )
        return (
            None if definizione is None else definizione.model_dump(mode="json")
        )
    riferimento = evento.get("riferimento_revisione_precedente")
    if riferimento is None:
        riferimento = evento.get("riferimento_evento_originale")
    if isinstance(riferimento, str):
        if riferimento.startswith("PROT:"):
            sequenza = _protocollo(riferimento)
            precedente = next(
                (
                    elemento.evento.model_dump(mode="json")
                    for elemento in documento.cronologia
                    if elemento.evento.persistente
                    and elemento.evento.sequenza == sequenza
                ),
                None,
            )
        else:
            precedente = _evento_con_riferimento(documento, riferimento)
        if precedente is not None:
            return typing.cast(
                "dict[str, object]", precedente.get("snapshot", precedente)
            )
    if (
        evento.get("tipo")
        in {"revisione_gara", "revisione_bonus_ordine", "revisione_superbonus"}
        and riferimento is None
    ):
        return documento.gara.configurazione_iniziale.model_dump(mode="json")
    return None


def _rimuovi_modifiche_invarianti(
    evento: dict[str, object],
    documento: mersenne_backend.io.json.DocumentoJsonBase,
) -> None:
    """Ignora assegnazioni a valori che la persistenza non distingue."""
    if evento.get("tipo") not in {"revisione_jolly", "revisione_bonus_manuale"}:
        return
    campi = evento.get("campi_modificati")
    if not isinstance(campi, dict):
        return
    precedente = _snapshot_precedente(documento, evento)
    if precedente is None:
        return
    if evento.get("tipo") == "revisione_bonus_manuale":
        # ``punti`` nullable conserva l'informazione che il campo sia stato
        # assegnato esplicitamente, anche quando il valore non cambia. Il
        # tempo, invece, viene omesso dall'exporter quando resta invariato.
        evento["campi_modificati"] = {
            campo: valore
            for campo, valore in campi.items()
            if campo == "punti"
            or campo not in precedente
            or precedente[campo] != valore
        }
        return
    evento["campi_modificati"] = {
        campo: valore
        for campo, valore in campi.items()
        if campo not in precedente or precedente[campo] != valore
    }


def _verifica_dati_sorgente(
    documento_importato: mersenne_backend.io.json.DocumentoJsonBase,
    documento_esportato: mersenne_backend.io.json.DocumentoJsonBase,
) -> None:
    """Verifica che la persistenza ricostruita conservi i dati sorgente."""
    mappa, mappa_elementi = _mappa_riferimenti_eventi(
        documento_importato, documento_esportato
    )
    mappa_elementi_importati = _mappa_elementi_documento(
        documento_importato, {}
    )
    gara_importata = _normalizza_timestamp(
        documento_importato.gara.model_dump(mode="json")
    )
    gara_esportata = _normalizza_evento_riferimenti(
        documento_esportato.gara.model_dump(mode="json"), mappa
    )
    if gara_importata != gara_esportata:
        raise ValueError("La gara riesportata non coincide")
    definizioni_importate = _definizioni_normalizzate(documento_importato, {})
    definizioni_esportate = _definizioni_normalizzate(
        documento_esportato, mappa
    )
    if definizioni_importate != definizioni_esportate:
        raise ValueError("Le definizioni originarie non coincidono")
    eventi_importati: list[object] = []
    for elemento in documento_importato.cronologia:
        if not elemento.evento.persistente:
            continue
        evento = elemento.evento.model_dump(mode="json")
        _rimuovi_modifiche_invarianti(evento, documento_importato)
        evento = _normalizza_evento_riferimenti(
            evento, {}, mappa_elementi_importati
        )
        evento.pop("corretta", None)
        snapshot = evento.get("snapshot")
        if isinstance(snapshot, dict):
            snapshot.pop("corretta", None)
        eventi_importati.append(evento)
    eventi_esportati: list[object] = []
    for elemento in documento_esportato.cronologia:
        if not elemento.evento.persistente:
            continue
        evento = elemento.evento.model_dump(mode="json")
        _rimuovi_modifiche_invarianti(evento, documento_esportato)
        evento = _normalizza_evento_riferimenti(evento, mappa, mappa_elementi)
        evento.pop("corretta", None)
        snapshot = evento.get("snapshot")
        if isinstance(snapshot, dict):
            snapshot.pop("corretta", None)
        eventi_esportati.append(evento)
    if eventi_importati != eventi_esportati:
        for importato, esportato in zip(
            eventi_importati, eventi_esportati, strict=False
        ):
            if importato != esportato:
                sequenza = typing.cast("dict[str, object]", importato).get(
                    "sequenza"
                )
                raise ValueError(
                    "Gli eventi persistenti riesportati non coincidono "
                    f"alla sequenza {sequenza}: "
                    f"{importato} != {esportato}"
                )
        raise ValueError("Gli eventi persistenti riesportati non coincidono")


def _punto_da_documento(
    punto: mersenne_backend.io.json.PuntoRisposta,
) -> mersenne_backend.dominio.punto_gara.PuntoGara:
    """Converte un punto JSON nel punto usato dalle proiezioni."""
    return mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=punto.sequenza,
        tempo=(
            None
            if punto.tempo is None
            else mersenne_backend.io.json._parse_tempo(punto.tempo)
        ),
    )


def _verifica_punto_finale(
    documento_importato: mersenne_backend.io.json.DocumentoJsonBase,
    documento_esportato: mersenne_backend.io.json.DocumentoJsonBase,
) -> None:
    """Verifica il punto finale, distinguendo tempo nullo e tempo zero."""
    importato = documento_importato.punto_finale
    esportato = documento_esportato.punto_finale
    tempo_importato = (
        None
        if importato.tempo is None
        else mersenne_backend.io.json._parse_tempo(importato.tempo)
    )
    tempo_esportato = (
        None
        if esportato.tempo is None
        else mersenne_backend.io.json._parse_tempo(esportato.tempo)
    )
    if (
        importato.sequenza != esportato.sequenza
        or tempo_importato != tempo_esportato
    ):
        raise ValueError("Il punto finale riesportato non coincide")


def _verifica_eventi_virtuali(
    documento_importato: mersenne_backend.io.json.DocumentoJsonNativo,
    documento_esportato: mersenne_backend.io.json.DocumentoJsonNativo,
) -> None:
    """Verifica i virtuali presenti senza imporre un insieme esaustivo.

    Il documento canonico può omettere virtuali a fini illustrativi. Ogni
    virtuale presente deve però essere uno dei virtuali realmente rigenerati,
    con lo stesso punto, periodo e viste; un duplicato non è rappresentabile.
    """
    riferimenti_squadre = {
        f"squadra:origine:{definizione.num}": definizione.riferimento
        for definizione in documento_importato.squadre
    }
    riferimenti_problemi = {
        f"problema:origine:{definizione.num}": definizione.riferimento
        for definizione in documento_importato.problemi
    }

    def chiave_virtuale(
        elemento: mersenne_backend.io.json.Cronologia,
    ) -> tuple[int | None, dt.timedelta | None, int]:
        evento = typing.cast(
            "mersenne_backend.io.json.EventoAvanzamentoTempo", elemento.evento
        )
        return (
            evento.punto.sequenza,
            evento.punto.tempo,
            evento.periodo_incremento,
        )

    esportati = iter(_cronologia_con_viste(documento_esportato))

    def prossimo_virtuale() -> (
        tuple[mersenne_backend.io.json.Cronologia, dict[str, object]] | None
    ):
        for elemento, viste in esportati:
            if isinstance(
                elemento.evento, mersenne_backend.io.json.EventoAvanzamentoTempo
            ):
                return elemento, viste
        return None

    candidato = prossimo_virtuale()
    for elemento, vista_importata in _cronologia_con_viste(documento_importato):
        evento = elemento.evento
        if not isinstance(
            evento, mersenne_backend.io.json.EventoAvanzamentoTempo
        ):
            continue
        chiave = chiave_virtuale(elemento)
        while candidato is not None and chiave_virtuale(candidato[0]) != chiave:
            candidato = prossimo_virtuale()
        if candidato is None:
            raise ValueError(
                "L'aggiornamento virtuale non è presente nella cronologia "
                "rigenerata o è duplicato"
            )
        candidato, vista_esportata = candidato
        if evento.model_dump(mode="json") != candidato.evento.model_dump(
            mode="json"
        ):
            raise ValueError("L'aggiornamento virtuale non coincide")
        vista_esportata = _normalizza_vista(
            vista_esportata, riferimenti_squadre, riferimenti_problemi
        )
        for nome in (
            "classifica_squadre",
            "stato_problemi",
            "contatori_problemi",
            "punteggi_problemi",
        ):
            if vista_importata[nome] != vista_esportata[nome]:
                raise ValueError(
                    f"La vista virtuale importata non coincide: {nome}"
                )
        candidato = prossimo_virtuale()


async def importa_json_completo(
    documento: mersenne_backend.io.json.DocumentoJsonNativo
    | mersenne_backend.io.json.DocumentoJsonSorgente
    | str
    | bytes
    | dict[str, object],
    utente_id: int,
    verifica_viste: bool = False,
    verifica_in_transazione: typing.Callable[
        [
            mersenne_backend.persistenza.gara.Gara,
            mersenne_backend.io.json.DocumentoJsonNativo,
        ],
        typing.Awaitable[None],
    ]
    | None = None,
    verifica_in_transazione_sorgente: typing.Callable[
        [
            mersenne_backend.persistenza.gara.Gara,
            mersenne_backend.io.json.DocumentoJsonSorgenteModello,
        ],
        typing.Awaitable[None],
    ]
    | None = None,
) -> mersenne_backend.persistenza.gara.Gara:
    """Importa un documento completo in una nuova gara atomica.

    Le viste del documento non vengono persistite. Se ``verifica_viste`` è
    attivo, l'exporter viene eseguito nella stessa transazione e una
    discrepanza interrompe l'importazione prima del commit.
    """
    sorgente_interno = isinstance(
        documento, mersenne_backend.io.json.DocumentoJsonSorgente
    )
    if sorgente_interno and verifica_viste:
        raise ValueError(
            "Un documento sorgente non può essere usato per verificare le viste"
        )
    if sorgente_interno:
        documento_validato = mersenne_backend.io.json.DocumentoJsonSorgenteModello.model_validate(  # noqa: E501
            documento.documento.model_dump(mode="python")
        )
    elif isinstance(documento, (str, bytes)):
        documento_validato = mersenne_backend.io.json.valida_documento_json(
            documento
        )
    elif isinstance(documento, dict):
        documento_validato = (
            mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
                documento
            )
        )
    elif not isinstance(
        documento, mersenne_backend.io.json.DocumentoJsonNativo
    ):
        raise ValueError(
            "L'importatore completo richiede un documento completo"
        )
    else:
        documento_validato = (
            mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
                documento.model_dump(mode="python")
            )
        )
    if documento_validato.modalita != "completo":
        raise ValueError(
            "L'importatore completo richiede un documento completo"
        )
    utente = await mersenne_backend.persistenza.utente.Utente.get_or_none(
        id=utente_id
    )
    if utente is None:
        raise ValueError("L'utente importatore non esiste")

    async with tortoise.transactions.in_transaction() as connessione:
        configurazione = documento_validato.gara.configurazione_iniziale
        gara = await mersenne_backend.persistenza.gara.Gara.create(
            using_db=connessione,
            chiave_sorteggio=documento_validato.gara.chiave_sorteggio,
            nome=documento_validato.gara.nome,
            durata_secondi=configurazione.durata_secondi,
            durata_crescita_secondi=configurazione.durata_crescita_secondi,
            durata_oscuramento_secondi=configurazione.durata_oscuramento_secondi,
            intervallo_incremento_punti_problema_secondi=(
                configurazione.intervallo_incremento_punti_problema_secondi
            ),
            incremento_punti_problema_per_intervallo=(
                configurazione.incremento_punti_problema_per_intervallo
            ),
            blocco_incremento_punti_problema_dopo_soluzioni_corrette=(
                configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette
            ),
            incremento_punti_problema_per_risposta_errata=(
                configurazione.incremento_punti_problema_per_risposta_errata
            ),
            blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=(
                configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
            ),
            max_risposte_errate_per_squadra_per_incremento_punti_problema=(
                configurazione.max_risposte_errate_per_squadra_per_incremento_punti_problema
            ),
            penalita_punti_squadra_per_risposta_errata=(
                configurazione.penalita_punti_squadra_per_risposta_errata
            ),
            bonus_punti_per_ordine_risposte_corrette=(
                configurazione.bonus_punti_per_ordine_risposte_corrette
            ),
            bonus_punti_per_soluzione_completa=(
                configurazione.bonus_punti_per_soluzione_completa
            ),
            criteri_spareggio=configurazione.criteri_spareggio,
            punti_iniziali_squadra=configurazione.punti_iniziali_squadra,
            moltiplicatore_jolly=configurazione.moltiplicatore_jolly,
            criterio_assegnazione_premi=configurazione.criterio_assegnazione_premi,
        )
        riferimenti_squadre: dict[
            str, mersenne_backend.persistenza.squadra.Squadra
        ] = {}
        for definizione in documento_validato.squadre:
            squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
                using_db=connessione,
                gara_id=gara.id,
                chiave_sorteggio=definizione.chiave_sorteggio,
                num=definizione.num,
                nome=definizione.nome,
                ospite=definizione.ospite,
                sequenza_creazione=definizione.sequenza_creazione,
                tempo_creazione_millisecondi=(
                    None
                    if definizione.tempo_creazione is None
                    else _millisecondi(definizione.tempo_creazione)
                ),
            )
            riferimenti_squadre[definizione.riferimento] = squadra
        riferimenti_problemi: dict[
            str, mersenne_backend.persistenza.problema.Problema
        ] = {}
        for definizione in documento_validato.problemi:
            problema = (
                await mersenne_backend.persistenza.problema.Problema.create(
                    using_db=connessione,
                    gara_id=gara.id,
                    num=definizione.num,
                    nome=definizione.nome,
                    risposta_corretta=definizione.risposta_corretta,
                    valore_iniziale=definizione.valore_iniziale,
                    sequenza_creazione=definizione.sequenza_creazione,
                    tempo_creazione_millisecondi=(
                        None
                        if definizione.tempo_creazione is None
                        else _millisecondi(definizione.tempo_creazione)
                    ),
                )
            )
            riferimenti_problemi[definizione.riferimento] = problema

        snapshot_risorse: dict[str, dict[str, object]] = {
            **{
                definizione.riferimento: _snapshot_squadra(definizione)
                for definizione in documento_validato.squadre
            },
            **{
                definizione.riferimento: _snapshot_problema(definizione)
                for definizione in documento_validato.problemi
            },
        }
        snapshot_origini = copy.deepcopy(snapshot_risorse)
        snapshot_predecessori: dict[tuple[str, int], dict[str, object]] = {}
        snapshot_configurazioni: dict[int, dict[str, object]] = {}
        snapshot_configurazione = (
            documento_validato.gara.configurazione_iniziale.model_dump(
                mode="python"
            )
        )

        eventi_originari: dict[str, tuple[str, typing.Any]] = {}
        revisioni_consegne: dict[int, typing.Any] = {}
        revisioni_jolly: dict[int, typing.Any] = {}
        revisioni_bonus: dict[int, typing.Any] = {}
        revisioni_gara: dict[int, typing.Any] = {}
        revisioni_problemi: dict[int, tuple[str, typing.Any]] = {}
        revisioni_squadre: dict[int, tuple[str, typing.Any]] = {}
        sequenze_persistenti: list[int] = []

        for elemento in documento_validato.cronologia:
            evento = elemento.evento
            if not evento.persistente:
                continue
            sequenze_persistenti.append(evento.sequenza)
            if isinstance(evento, mersenne_backend.io.json.EventoStato):
                stato = (
                    await mersenne_backend.persistenza.tempo.StatoGara.create(
                        using_db=connessione,
                        gara_id=gara.id,
                        amministratore_id=utente.id,
                        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara(
                            evento.tipo
                        ),
                        avvenuto_il=evento.avvenuto_il,
                        sequenza=evento.sequenza,
                        creato_il=evento.creato_il,
                    )
                )
                stato.creato_il = evento.creato_il
                await stato.save(
                    using_db=connessione, update_fields=["creato_il"]
                )
                continue
            if isinstance(evento, mersenne_backend.io.json.EventoConsegna):
                consegna = (
                    await mersenne_backend.persistenza.consegna.Consegna.create(
                        using_db=connessione,
                        gara_id=gara.id,
                        squadra_id=riferimenti_squadre[evento.squadra].id,
                        problema_id=riferimenti_problemi[evento.problema].id,
                        inseritore_id=utente.id,
                        risposta_consegnata=evento.risposta_consegnata,
                        sequenza=evento.sequenza,
                        tempo_gara_millisecondi=_millisecondi(
                            evento.tempo_gara
                        ),
                        consegnata_il=evento.consegnata_il,
                    )
                )
                consegna.consegnata_il = evento.consegnata_il
                await consegna.save(
                    using_db=connessione, update_fields=["consegnata_il"]
                )
                eventi_originari[evento.riferimento] = ("consegna", consegna)
                snapshot_risorse[evento.riferimento] = _snapshot_consegna(
                    evento
                )
                snapshot_predecessori[(evento.riferimento, evento.sequenza)] = (
                    _snapshot_consegna(evento)
                )
                continue
            if isinstance(evento, mersenne_backend.io.json.EventoJolly):
                jolly = await mersenne_backend.persistenza.jolly.Jolly.create(
                    using_db=connessione,
                    gara_id=gara.id,
                    squadra_id=riferimenti_squadre[evento.squadra].id,
                    problema_id=riferimenti_problemi[evento.problema].id,
                    inseritore_id=utente.id,
                    tempo_gara_millisecondi=_millisecondi(evento.tempo_gara),
                    sequenza=evento.sequenza,
                    creato_il=evento.creato_il,
                )
                jolly.creato_il = evento.creato_il
                await jolly.save(
                    using_db=connessione, update_fields=["creato_il"]
                )
                eventi_originari[evento.riferimento] = ("jolly", jolly)
                snapshot_risorse[evento.riferimento] = _snapshot_jolly(evento)
                snapshot_predecessori[(evento.riferimento, evento.sequenza)] = (
                    _snapshot_jolly(evento)
                )
                continue
            if isinstance(evento, mersenne_backend.io.json.EventoBonusManuale):
                bonus = await (
                    mersenne_backend.persistenza.bonus_manuale.BonusManuale
                ).create(
                    using_db=connessione,
                    gara_id=gara.id,
                    squadra_id=riferimenti_squadre[evento.squadra].id,
                    inseritore_id=utente.id,
                    punti=evento.punti,
                    sequenza=evento.sequenza,
                    tempo_gara_millisecondi=_millisecondi(evento.tempo_gara),
                    creato_il=evento.creato_il,
                )
                bonus.creato_il = evento.creato_il
                await bonus.save(
                    using_db=connessione, update_fields=["creato_il"]
                )
                eventi_originari[evento.riferimento] = ("bonus_manuale", bonus)
                snapshot_risorse[evento.riferimento] = _snapshot_bonus(evento)
                snapshot_predecessori[(evento.riferimento, evento.sequenza)] = (
                    _snapshot_bonus(evento)
                )
                continue
            if isinstance(
                evento, mersenne_backend.io.json.EventoRevisioneConsegna
            ):
                originale = eventi_originari.get(
                    evento.riferimento_evento_originale
                )
                if originale is None or originale[0] != "consegna":
                    raise ValueError(  # pragma: no cover - schema già validato
                        "La revisione indica una consegna inesistente"
                    )
                precedente = None
                protocollo_precedente = None
                if evento.riferimento_revisione_precedente is not None:
                    protocollo_precedente = _protocollo(
                        evento.riferimento_revisione_precedente
                    )
                    precedente = revisioni_consegne.get(protocollo_precedente)
                    if (
                        precedente is None
                        and protocollo_precedente != originale[1].sequenza
                    ):
                        raise ValueError(  # pragma: no cover
                            "Il predecessore della consegna non è disponibile"
                        )
                if protocollo_precedente is None:  # pragma: no cover
                    raise ValueError(
                        "La revisione della consegna non ha un predecessore"
                    )
                snapshot_precedente = snapshot_predecessori.get(
                    (evento.riferimento_evento_originale, protocollo_precedente)
                )
                if snapshot_precedente is None:  # pragma: no cover
                    raise ValueError(
                        "Lo snapshot precedente della consegna "
                        "non è disponibile"
                    )
                snapshot_atteso = _snapshot_modificato(
                    snapshot_precedente,
                    evento.campi_modificati,
                    evento.operazione == "ELIMINAZIONE",
                )
                _verifica_snapshot(
                    evento.snapshot, snapshot_atteso, ignora_correttezza=True
                )
                tipo = (
                    mersenne_backend.persistenza.consegna.TipoRevisioneConsegna.ELIMINAZIONE
                    if evento.operazione == "ELIMINAZIONE"
                    else (
                        mersenne_backend.persistenza.consegna.TipoRevisioneConsegna.MODIFICA
                    )
                )
                revisione = await (
                    mersenne_backend.persistenza.consegna.RevisioneConsegna
                ).create(
                    using_db=connessione,
                    gara_id=gara.id,
                    consegna_id=originale[1].id,
                    inseritore_id=utente.id,
                    tipo=tipo,
                    squadra_id=(
                        None
                        if evento.operazione == "ELIMINAZIONE"
                        or "squadra" not in evento.campi_modificati
                        else riferimenti_squadre[
                            typing.cast(
                                "str", evento.campi_modificati["squadra"]
                            )
                        ].id
                    ),
                    problema_id=(
                        None
                        if evento.operazione == "ELIMINAZIONE"
                        or "problema" not in evento.campi_modificati
                        else riferimenti_problemi[
                            typing.cast(
                                "str", evento.campi_modificati["problema"]
                            )
                        ].id
                    ),
                    risposta_consegnata=(
                        None
                        if evento.operazione == "ELIMINAZIONE"
                        else evento.campi_modificati.get("risposta_consegnata")
                    ),
                    sequenza=evento.sequenza,
                    tempo_gara_millisecondi=(
                        None
                        if evento.operazione == "ELIMINAZIONE"
                        or "tempo_gara" not in evento.campi_modificati
                        else _millisecondi(
                            mersenne_backend.io.json._parse_tempo(
                                evento.campi_modificati["tempo_gara"]
                            )
                        )
                    ),
                    revisione_precedente=precedente,
                    creata_il=evento.creata_il,
                )
                revisione.creata_il = evento.creata_il
                await revisione.save(
                    using_db=connessione, update_fields=["creata_il"]
                )
                revisioni_consegne[evento.sequenza] = revisione
                snapshot_predecessori[
                    (evento.riferimento_evento_originale, evento.sequenza)
                ] = snapshot_atteso
                continue
            if isinstance(
                evento, mersenne_backend.io.json.EventoRevisioneJolly
            ):
                originale = eventi_originari.get(
                    evento.riferimento_evento_originale
                )
                if originale is None or originale[0] != "jolly":
                    raise ValueError(  # pragma: no cover - schema già validato
                        "La revisione indica un jolly inesistente"
                    )
                precedente = None
                protocollo_precedente = None
                if evento.riferimento_revisione_precedente is not None:
                    protocollo_precedente = _protocollo(
                        evento.riferimento_revisione_precedente
                    )
                    precedente = revisioni_jolly.get(protocollo_precedente)
                    if (
                        precedente is None
                        and protocollo_precedente != originale[1].sequenza
                    ):
                        raise ValueError(  # pragma: no cover
                            "Il predecessore del jolly non è disponibile"
                        )
                if protocollo_precedente is None:  # pragma: no cover
                    raise ValueError(
                        "La revisione del jolly non ha un predecessore"
                    )
                snapshot_precedente = snapshot_predecessori.get(
                    (evento.riferimento_evento_originale, protocollo_precedente)
                )
                if snapshot_precedente is None:  # pragma: no cover
                    raise ValueError(
                        "Lo snapshot precedente del jolly non è disponibile"
                    )
                snapshot_atteso = _snapshot_modificato(
                    snapshot_precedente,
                    evento.campi_modificati,
                    evento.operazione == "ELIMINAZIONE",
                )
                _verifica_snapshot(evento.snapshot, snapshot_atteso)
                revisione = await (
                    mersenne_backend.persistenza.jolly.RevisioneJolly
                ).create(
                    using_db=connessione,
                    gara_id=gara.id,
                    jolly_id=originale[1].id,
                    inseritore_id=utente.id,
                    tipo=(
                        mersenne_backend.persistenza.jolly.TipoRevisioneJolly.ELIMINAZIONE
                        if evento.operazione == "ELIMINAZIONE"
                        else (
                            mersenne_backend.persistenza.jolly.TipoRevisioneJolly.MODIFICA
                        )
                    ),
                    squadra_id=(
                        None
                        if evento.operazione == "ELIMINAZIONE"
                        or "squadra" not in evento.campi_modificati
                        else riferimenti_squadre[
                            typing.cast(
                                "str", evento.campi_modificati["squadra"]
                            )
                        ].id
                    ),
                    problema_id=riferimenti_problemi[
                        typing.cast("str", evento.campi_modificati["problema"])
                    ].id
                    if "problema" in evento.campi_modificati
                    else None,
                    tempo_gara_millisecondi=(
                        None
                        if evento.operazione == "ELIMINAZIONE"
                        or "tempo_gara" not in evento.campi_modificati
                        else _millisecondi(
                            mersenne_backend.io.json._parse_tempo(
                                evento.campi_modificati["tempo_gara"]
                            )
                        )
                    ),
                    sequenza=evento.sequenza,
                    revisione_precedente=precedente,
                    creata_il=evento.creata_il,
                )
                revisione.creata_il = evento.creata_il
                await revisione.save(
                    using_db=connessione, update_fields=["creata_il"]
                )
                revisioni_jolly[evento.sequenza] = revisione
                snapshot_predecessori[
                    (evento.riferimento_evento_originale, evento.sequenza)
                ] = snapshot_atteso
                continue
            if isinstance(
                evento, mersenne_backend.io.json.EventoRevisioneBonusManuale
            ):
                originale = eventi_originari.get(
                    evento.riferimento_evento_originale
                )
                if originale is None or originale[0] != "bonus_manuale":
                    raise ValueError(  # pragma: no cover - schema già validato
                        "La revisione indica un bonus inesistente"
                    )
                precedente = None
                protocollo_precedente = None
                if evento.riferimento_revisione_precedente is not None:
                    protocollo_precedente = _protocollo(
                        evento.riferimento_revisione_precedente
                    )
                    precedente = revisioni_bonus.get(protocollo_precedente)
                    if (
                        precedente is None
                        and protocollo_precedente != originale[1].sequenza
                    ):
                        raise ValueError(  # pragma: no cover
                            "Il predecessore del bonus non è disponibile"
                        )
                if protocollo_precedente is None:  # pragma: no cover
                    raise ValueError(
                        "La revisione del bonus non ha un predecessore"
                    )
                snapshot_precedente = snapshot_predecessori.get(
                    (evento.riferimento_evento_originale, protocollo_precedente)
                )
                if snapshot_precedente is None:  # pragma: no cover
                    raise ValueError(
                        "Lo snapshot precedente del bonus non è disponibile"
                    )
                snapshot_atteso = _snapshot_modificato(
                    snapshot_precedente,
                    evento.campi_modificati,
                    evento.operazione == "ELIMINAZIONE",
                )
                _verifica_snapshot(evento.snapshot, snapshot_atteso)
                revisione = await (
                    mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale
                ).create(
                    using_db=connessione,
                    gara_id=gara.id,
                    bonus_id=originale[1].id,
                    inseritore_id=utente.id,
                    tipo=(
                        mersenne_backend.persistenza.bonus_manuale.TipoRevisioneBonusManuale.ELIMINAZIONE
                        if evento.operazione == "ELIMINAZIONE"
                        else (
                            mersenne_backend.persistenza.bonus_manuale.TipoRevisioneBonusManuale.MODIFICA
                        )
                    ),
                    squadra_id=(
                        None
                        if evento.operazione == "ELIMINAZIONE"
                        or "squadra" not in evento.campi_modificati
                        else riferimenti_squadre[
                            typing.cast(
                                "str", evento.campi_modificati["squadra"]
                            )
                        ].id
                    ),
                    punti=(
                        None
                        if evento.operazione == "ELIMINAZIONE"
                        else typing.cast(
                            "int | None", evento.campi_modificati.get("punti")
                        )
                    ),
                    tempo_gara_millisecondi=(
                        None
                        if evento.operazione == "ELIMINAZIONE"
                        else (
                            None
                            if "tempo_gara" not in evento.campi_modificati
                            else _millisecondi(
                                mersenne_backend.io.json._parse_tempo(
                                    evento.campi_modificati["tempo_gara"]
                                )
                            )
                        )
                    ),
                    sequenza=evento.sequenza,
                    revisione_precedente=precedente,
                    creata_il=evento.creata_il,
                )
                revisione.creata_il = evento.creata_il
                await revisione.save(
                    using_db=connessione, update_fields=["creata_il"]
                )
                revisioni_bonus[evento.sequenza] = revisione
                snapshot_predecessori[
                    (evento.riferimento_evento_originale, evento.sequenza)
                ] = snapshot_atteso
                continue
            if isinstance(evento, mersenne_backend.io.json.EventoRevisioneGara):
                precedente = None
                if evento.riferimento_revisione_precedente is not None:
                    precedente = revisioni_gara.get(
                        _protocollo(evento.riferimento_revisione_precedente)
                    )
                    if precedente is None:
                        raise ValueError(  # pragma: no cover
                            "Il predecessore della gara non è disponibile"
                        )
                campi = evento.campi_modificati
                snapshot_precedente = snapshot_configurazione
                if evento.riferimento_revisione_precedente is not None:
                    snapshot_precedente = snapshot_configurazioni.get(
                        _protocollo(evento.riferimento_revisione_precedente), {}
                    )
                if not snapshot_precedente:  # pragma: no cover
                    raise ValueError(
                        "Lo snapshot precedente della gara non è disponibile"
                    )
                snapshot_atteso = _snapshot_modificato(
                    snapshot_precedente, campi, False
                )
                _verifica_snapshot(evento.snapshot, snapshot_atteso)
                revisione = await (
                    mersenne_backend.persistenza.gara.RevisioneGara
                ).create(
                    using_db=connessione,
                    gara_id=gara.id,
                    inseritore_id=utente.id,
                    **{
                        campo: campi.get(campo)
                        for campo in (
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
                    },
                    campi_modificati=list(campi),
                    sequenza=evento.sequenza,
                    revisione_precedente=precedente,
                    creata_il=evento.creata_il,
                )
                revisione.creata_il = evento.creata_il
                await revisione.save(
                    using_db=connessione, update_fields=["creata_il"]
                )
                revisioni_gara[evento.sequenza] = revisione
                snapshot_configurazioni[evento.sequenza] = snapshot_atteso
                snapshot_configurazione = snapshot_atteso
                continue
            if isinstance(
                evento, mersenne_backend.io.json.EventoRevisioneProblema
            ):
                problema = riferimenti_problemi[evento.problema]
                precedente_tipo = None
                precedente_id = None
                if evento.predecessore.startswith("PROT:"):
                    precedente = revisioni_problemi.get(
                        _protocollo(evento.predecessore)
                    )
                    if precedente is None:
                        raise ValueError(  # pragma: no cover
                            "Il predecessore del problema non è disponibile"
                        )
                    precedente_tipo, precedente_record = precedente
                    precedente_id = precedente_record.id
                campi = evento.campi_modificati
                snapshot_precedente = snapshot_origini[evento.problema]
                if evento.predecessore.startswith("PROT:"):
                    snapshot_precedente = snapshot_predecessori.get(
                        (evento.problema, _protocollo(evento.predecessore)), {}
                    )
                if not snapshot_precedente:  # pragma: no cover
                    raise ValueError(
                        "Lo snapshot precedente del problema non è disponibile"
                    )
                snapshot_atteso = _snapshot_modificato(
                    snapshot_precedente,
                    campi,
                    evento.operazione == "ELIMINAZIONE",
                )
                _verifica_snapshot(evento.snapshot, snapshot_atteso)
                revisione = await (
                    mersenne_backend.persistenza.problema.RevisioneUnariaProblema
                ).create(
                    using_db=connessione,
                    gara_id=gara.id,
                    problema_id=problema.id,
                    inseritore_id=utente.id,
                    tipo=(
                        mersenne_backend.dominio.problema.TipoOperazioneRevisioneProblema.ELIMINAZIONE
                        if evento.operazione == "ELIMINAZIONE"
                        else (
                            mersenne_backend.dominio.problema.TipoOperazioneRevisioneProblema.MODIFICA
                        )
                    ),
                    num=campi.get("num"),
                    nome=campi.get("nome"),
                    risposta_corretta=campi.get("risposta_corretta"),
                    valore_iniziale=campi.get("valore_iniziale"),
                    sequenza=evento.sequenza,
                    revisione_precedente_tipo=precedente_tipo,
                    revisione_precedente_id=precedente_id,
                    creata_il=evento.creata_il,
                )
                revisione.creata_il = evento.creata_il
                await revisione.save(
                    using_db=connessione, update_fields=["creata_il"]
                )
                revisioni_problemi[evento.sequenza] = ("unaria", revisione)
                snapshot_predecessori[(evento.problema, evento.sequenza)] = (
                    snapshot_atteso
                )
                snapshot_risorse[evento.problema] = snapshot_atteso
                continue
            if isinstance(
                evento,
                mersenne_backend.io.json.EventoRevisioneMultiariaProblemi,
            ):
                problemi_id: list[int] = []
                numeri: list[int | None] = []
                nomi: list[str | None] = []
                risposte: list[int | None] = []
                valori: list[int | None] = []
                tipi_precedenti: list[str | None] = []
                id_precedenti: list[int | None] = []
                for elemento_multiario in evento.elementi:
                    problema = riferimenti_problemi[elemento_multiario.problema]
                    problemi_id.append(problema.id)
                    campi = elemento_multiario.campi_modificati
                    numeri.append(typing.cast("int | None", campi.get("num")))
                    nomi.append(typing.cast("str | None", campi.get("nome")))
                    risposte.append(
                        typing.cast(
                            "int | None", campi.get("risposta_corretta")
                        )
                    )
                    valori.append(
                        typing.cast("int | None", campi.get("valore_iniziale"))
                    )
                    snapshot_precedente = snapshot_origini[
                        elemento_multiario.problema
                    ]
                    if elemento_multiario.predecessore.startswith("PROT:"):
                        precedente = revisioni_problemi.get(
                            _protocollo(elemento_multiario.predecessore)
                        )
                        if precedente is None:
                            raise ValueError(  # pragma: no cover
                                "Il predecessore multiario del problema "
                                "non è disponibile"
                            )
                        tipi_precedenti.append(precedente[0])
                        id_precedenti.append(precedente[1].id)
                        snapshot_precedente = snapshot_predecessori.get(
                            (
                                elemento_multiario.problema,
                                _protocollo(elemento_multiario.predecessore),
                            ),
                            {},
                        )
                    else:
                        tipi_precedenti.append(None)
                        id_precedenti.append(None)
                    if not snapshot_precedente:  # pragma: no cover
                        raise ValueError(
                            "Lo snapshot precedente multiario del problema "
                            "non è disponibile"
                        )
                    snapshot_atteso = _snapshot_modificato(
                        snapshot_precedente,
                        elemento_multiario.campi_modificati,
                        False,
                    )
                    _verifica_snapshot(
                        elemento_multiario.snapshot, snapshot_atteso
                    )
                    snapshot_predecessori[
                        (elemento_multiario.problema, evento.sequenza)
                    ] = snapshot_atteso
                    snapshot_risorse[elemento_multiario.problema] = (
                        snapshot_atteso
                    )
                revisione = await (
                    mersenne_backend.persistenza.problema.RevisioneMultiariaProblema
                ).create(
                    using_db=connessione,
                    gara_id=gara.id,
                    inseritore_id=utente.id,
                    problemi_id=problemi_id,
                    num=numeri,
                    nomi=nomi,
                    risposte_corrette=risposte,
                    valori_iniziali=valori,
                    sequenza=evento.sequenza,
                    revisioni_precedenti_tipo=tipi_precedenti,
                    revisioni_precedenti_id=id_precedenti,
                    creata_il=evento.creata_il,
                )
                revisione.creata_il = evento.creata_il
                await revisione.save(
                    using_db=connessione, update_fields=["creata_il"]
                )
                revisioni_problemi[evento.sequenza] = ("multiaria", revisione)
                continue
            if isinstance(
                evento, mersenne_backend.io.json.EventoRevisioneSquadra
            ):
                squadra = riferimenti_squadre[evento.squadra]
                precedente_tipo = None
                precedente_id = None
                if evento.predecessore.startswith("PROT:"):
                    precedente = revisioni_squadre.get(
                        _protocollo(evento.predecessore)
                    )
                    if precedente is None:
                        raise ValueError(  # pragma: no cover
                            "Il predecessore della squadra non è disponibile"
                        )
                    precedente_tipo, precedente_record = precedente
                    precedente_id = precedente_record.id
                campi = evento.campi_modificati
                snapshot_precedente = snapshot_origini[evento.squadra]
                if evento.predecessore.startswith("PROT:"):
                    snapshot_precedente = snapshot_predecessori.get(
                        (evento.squadra, _protocollo(evento.predecessore)), {}
                    )
                if not snapshot_precedente:  # pragma: no cover
                    raise ValueError(
                        "Lo snapshot precedente della squadra non è disponibile"
                    )
                snapshot_atteso = _snapshot_modificato(
                    snapshot_precedente,
                    campi,
                    evento.operazione == "ELIMINAZIONE",
                )
                _verifica_snapshot(evento.snapshot, snapshot_atteso)
                revisione = await (
                    mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra
                ).create(
                    using_db=connessione,
                    gara_id=gara.id,
                    squadra_id=squadra.id,
                    amministratore_id=utente.id,
                    tipo=(
                        mersenne_backend.dominio.squadra.TipoOperazioneRevisioneSquadra.ELIMINAZIONE
                        if evento.operazione == "ELIMINAZIONE"
                        else (
                            mersenne_backend.dominio.squadra.TipoOperazioneRevisioneSquadra.MODIFICA
                        )
                    ),
                    num=campi.get("num"),
                    nome=campi.get("nome"),
                    ospite=campi.get("ospite"),
                    sequenza=evento.sequenza,
                    revisione_precedente_tipo=precedente_tipo,
                    revisione_precedente_id=precedente_id,
                    creata_il=evento.creata_il,
                )
                revisione.creata_il = evento.creata_il
                await revisione.save(
                    using_db=connessione, update_fields=["creata_il"]
                )
                revisioni_squadre[evento.sequenza] = ("unaria", revisione)
                snapshot_predecessori[(evento.squadra, evento.sequenza)] = (
                    snapshot_atteso
                )
                snapshot_risorse[evento.squadra] = snapshot_atteso
                continue
            if isinstance(
                evento, mersenne_backend.io.json.EventoRevisioneMultiariaSquadre
            ):
                squadre_id: list[int] = []
                numeri: list[int | None] = []
                nomi: list[str | None] = []
                ospiti: list[bool | None] = []
                tipi_precedenti: list[str | None] = []
                id_precedenti: list[int | None] = []
                for elemento_multiario in evento.elementi:
                    squadra = riferimenti_squadre[elemento_multiario.squadra]
                    squadre_id.append(squadra.id)
                    campi = elemento_multiario.campi_modificati
                    numeri.append(typing.cast("int | None", campi.get("num")))
                    nomi.append(typing.cast("str | None", campi.get("nome")))
                    ospiti.append(
                        typing.cast("bool | None", campi.get("ospite"))
                    )
                    snapshot_precedente = snapshot_origini[
                        elemento_multiario.squadra
                    ]
                    if elemento_multiario.predecessore.startswith("PROT:"):
                        precedente = revisioni_squadre.get(
                            _protocollo(elemento_multiario.predecessore)
                        )
                        if precedente is None:
                            raise ValueError(  # pragma: no cover
                                "Il predecessore multiario della squadra "
                                "non è disponibile"
                            )
                        tipi_precedenti.append(precedente[0])
                        id_precedenti.append(precedente[1].id)
                        snapshot_precedente = snapshot_predecessori.get(
                            (
                                elemento_multiario.squadra,
                                _protocollo(elemento_multiario.predecessore),
                            ),
                            {},
                        )
                    else:
                        tipi_precedenti.append(None)
                        id_precedenti.append(None)
                    if not snapshot_precedente:  # pragma: no cover
                        raise ValueError(
                            "Lo snapshot precedente multiario della squadra "
                            "non è disponibile"
                        )
                    snapshot_atteso = _snapshot_modificato(
                        snapshot_precedente,
                        elemento_multiario.campi_modificati,
                        False,
                    )
                    _verifica_snapshot(
                        elemento_multiario.snapshot, snapshot_atteso
                    )
                    snapshot_predecessori[
                        (elemento_multiario.squadra, evento.sequenza)
                    ] = snapshot_atteso
                    snapshot_risorse[elemento_multiario.squadra] = (
                        snapshot_atteso
                    )
                revisione = await (
                    mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra
                ).create(
                    using_db=connessione,
                    gara_id=gara.id,
                    amministratore_id=utente.id,
                    squadre_id=squadre_id,
                    num=numeri,
                    nomi=nomi,
                    ospiti=ospiti,
                    sequenza=evento.sequenza,
                    revisioni_precedenti_tipo=tipi_precedenti,
                    revisioni_precedenti_id=id_precedenti,
                    creata_il=evento.creata_il,
                )
                revisione.creata_il = evento.creata_il
                await revisione.save(
                    using_db=connessione, update_fields=["creata_il"]
                )
                revisioni_squadre[evento.sequenza] = ("multiaria", revisione)
                continue
            raise ValueError(  # pragma: no cover - union dello schema esaustiva
                f"Evento persistente non gestito: {evento.tipo}"
            )

        ultima = max(sequenze_persistenti, default=0)
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.create(
            using_db=connessione, gara_id=gara.id, ultima=ultima
        )
        punto_verifica = _punto_da_documento(documento_validato.punto_finale)
        documento_esportato_sorgente = None
        documento_esportato = None
        if verifica_viste or verifica_in_transazione is not None:
            documento_esportato = await (
                mersenne_backend.io.esportazione_json.esporta_json_completo
            )(gara.id, punto_verifica)
            _verifica_dati_sorgente(documento_validato, documento_esportato)
            _verifica_punto_finale(documento_validato, documento_esportato)
            if verifica_viste:
                if not isinstance(  # pragma: no cover - rifiutato al confine
                    documento_validato,
                    mersenne_backend.io.json.DocumentoJsonNativo,
                ):
                    raise ValueError(
                        "La verifica delle viste richiede un documento "
                        "arricchito"
                    )
                _verifica_correttezza_consegne(
                    documento_validato, documento_esportato
                )
                riferimenti_squadre_export = {
                    f"squadra:origine:{definizione.num}": (
                        definizione.riferimento
                    )
                    for definizione in documento_validato.squadre
                }
                riferimenti_problemi_export = {
                    f"problema:origine:{definizione.num}": (
                        definizione.riferimento
                    )
                    for definizione in documento_validato.problemi
                }
                _verifica_eventi_virtuali(
                    documento_validato, documento_esportato
                )
                viste_importate = (
                    viste
                    for elemento, viste in _cronologia_con_viste(
                        documento_validato
                    )
                    if elemento.evento.persistente
                )
                viste_esportate = (
                    _normalizza_vista(
                        viste,
                        riferimenti_squadre_export,
                        riferimenti_problemi_export,
                    )
                    for elemento, viste in _cronologia_con_viste(
                        documento_esportato
                    )
                    if elemento.evento.persistente
                )
                for importato, nuovo in zip(
                    viste_importate, viste_esportate, strict=True
                ):
                    for nome in (
                        "classifica_squadre",
                        "stato_problemi",
                        "contatori_problemi",
                        "punteggi_problemi",
                    ):
                        if importato[nome] != nuovo[nome]:
                            raise ValueError(
                                f"La vista importata non coincide: {nome}"
                            )
        else:
            documento_esportato_sorgente = await (
                mersenne_backend.io.esportazione_json._esporta_json_sorgente_completo
            )(gara.id, punto_verifica)
            _verifica_dati_sorgente(
                documento_validato, documento_esportato_sorgente
            )
            _verifica_punto_finale(
                documento_validato, documento_esportato_sorgente
            )
        if verifica_in_transazione_sorgente is not None:
            if documento_esportato_sorgente is None:
                if documento_esportato is None:  # pragma: no cover
                    documento_esportato_sorgente = await (
                        mersenne_backend.io.esportazione_json._esporta_json_sorgente_completo
                    )(gara.id, punto_verifica)
                else:
                    documento_esportato_sorgente = mersenne_backend.io.json._documento_sorgente_da_arricchito(  # noqa: E501
                        documento_esportato
                    )
            await verifica_in_transazione_sorgente(
                gara, documento_esportato_sorgente
            )
        if verifica_in_transazione is not None:
            if documento_esportato is None:  # pragma: no cover - invariabile
                raise ValueError(
                    "Il callback arricchito richiede un documento arricchito"
                )
            await verifica_in_transazione(gara, documento_esportato)
        return gara
