# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Parsing e importazione del journal mersenne esteso.

Il parser produce soltanto dati sorgente. Le viste derivate non sono presenti
nel journal e vengono quindi ricalcolate dal backend dopo la persistenza.
"""

import copy
import dataclasses
import datetime as dt
import re
import typing

import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.tempo
import mersenne_backend.io.esportazione_journal
import mersenne_backend.io.importazione_json
import mersenne_backend.io.json
import mersenne_backend.persistenza.gara

_TEMPO = r"(?:NULL|\d{2}:\d{2}:\d{2}\.\d{3})"
_PROTOCOLLO = re.compile(r"\A(?:DEF|PROT):[1-9]\d*\Z")
_HEADER = re.compile(
    r"\A--- 001 inizializzazione simulatore, formato mersenne esteso "
    r"(?P<modalita>completo|incrementale) CHIAVE:(?P<chiave>[1-9]\d*) "
    r"(?:(?:X=(?P<x>[^ ]+) )?Y=(?P<y>[^ ]+))\Z"
)
_CREAZIONE = re.compile(rf"\ACREAZIONE:(?P<sequenza>\d+)@(?P<tempo>{_TEMPO})\Z")
_CHIAVE_SORTEGGIO_MASSIMA = 2_147_483_647


@dataclasses.dataclass(frozen=True)
class RigaJournal:
    """Riga di evento del journal conservata durante l'analisi."""

    testo: str
    tempo: dt.timedelta | None
    codice: str
    corpo: str
    protocollo: int | None


class AnalisiJournalIncrementale:
    """Rappresentazione sintattica di un frammento incrementale.

    Non è un documento JSON e non contiene configurazioni o definizioni
    inventate. Il campo ``documento`` punta all'analisi stessa per mantenere
    l'accesso uniforme ai punti usato dagli strumenti di verifica.
    """

    def __init__(
        self,
        chiave_sorteggio: int,
        punto_iniziale: mersenne_backend.io.json.PuntoRisposta,
        punto_finale: mersenne_backend.io.json.PuntoRisposta,
        righe: tuple[str, ...],
        eventi: tuple[RigaJournal, ...],
    ) -> None:
        """Conserva intestazione e righe senza inventare dati sorgente."""
        self.documento = self
        self.modalita = "incrementale"
        self.chiave_sorteggio = chiave_sorteggio
        self.punto_iniziale = punto_iniziale
        self.punto_finale = punto_finale
        self.righe = righe
        self.eventi = eventi


@dataclasses.dataclass(frozen=True)
class EventoJournalLegacy:
    """Evento sintattico del journal legacy già normalizzato."""

    codice: str
    tempo: dt.timedelta
    squadra: int | None = None
    problema: int | None = None
    punti: int | None = None
    esito: int | None = None
    protocollo: int | None = None
    testo: str = ""
    timestamp: dt.timedelta | None = None


class AnalisiJournalLegacy:
    """Documento sorgente ricostruito da un journal legacy completo."""

    def __init__(
        self,
        documento: mersenne_backend.io.json.DocumentoJsonSorgente,
        modalita_temporale: str,
        strict: bool,
        eventi: tuple[EventoJournalLegacy, ...],
    ) -> None:
        """Conserva documento, modalità temporale e politica strict."""
        self.documento = documento
        self.modalita_temporale = modalita_temporale
        self.strict = strict
        self.eventi = eventi


def _tempo(valore: str) -> dt.timedelta | None:
    if valore == "NULL":
        return None
    return mersenne_backend.io.json._parse_tempo(valore)


def _punto(
    sequenza: int | None, tempo: dt.timedelta | None
) -> mersenne_backend.io.json.PuntoRisposta:
    return mersenne_backend.io.json.PuntoRisposta.model_construct(
        sequenza=sequenza, tempo=tempo
    )


def _protocollo(valore: str) -> int:
    if _PROTOCOLLO.fullmatch(valore) is None:
        raise ValueError(f"Protocollo non valido: {valore}")
    if valore.startswith("DEF:"):
        return int(valore[4:])
    return int(valore[5:])


def _riferimento(famiglia: str, sequenza: int) -> str:
    return f"{famiglia}:PROT:{sequenza}"


def _origine(famiglia: str, numero: int) -> str:
    return f"{famiglia}:origine:{numero}"


def _non_escapa(valore: str) -> str:
    risultato: list[str] = []
    indice = 0
    while indice < len(valore):
        carattere = valore[indice]
        if carattere == "\\":
            indice += 1
            if indice >= len(valore) or valore[indice] not in {"\\", "|"}:
                raise ValueError("Escaping non valido nel nome del journal")
            risultato.append(valore[indice])
        else:
            risultato.append(carattere)
        indice += 1
    return "".join(risultato)


def _parti_pipe(valore: str) -> list[str]:
    parti: list[str] = []
    corrente: list[str] = []
    indice = 0
    while indice < len(valore):
        carattere = valore[indice]
        if carattere == "\\":
            if indice + 1 >= len(valore):
                raise ValueError(
                    "Escaping incompleto nella revisione multiaria"
                )
            corrente.extend([carattere, valore[indice + 1]])
            indice += 2
            continue
        if carattere == "|":
            parti.append("".join(corrente))
            corrente = []
        else:
            corrente.append(carattere)
        indice += 1
    parti.append("".join(corrente))
    return parti


def _intero_o_null(valore: str) -> int | None:
    return None if valore == "NULL" else int(valore)


def _configurazione_base(tokens: list[str]) -> dict[str, object]:
    if len(tokens) != 12:
        raise ValueError("La configurazione estesa ha cardinalità errata")
    squadre, problemi = tokens[0], tokens[1]
    corrispondenza_squadre = re.fullmatch(
        r"(?P<ufficiali>\d+)(?:\+(?P<ospiti>\d+))?:(?P<iniziali>NULL|\d+)",
        squadre,
    )
    corrispondenza_problemi = re.fullmatch(r"\d+:(?:NULL|\d+)", problemi)
    if corrispondenza_squadre is None or corrispondenza_problemi is None:
        raise ValueError("Prefisso della configurazione non valido")
    blocco = re.fullmatch(r"(NULL|\d+)\.(NULL|\d+);(NULL|\d+)", tokens[2])
    durata = re.fullmatch(r"(\d+)-(\d+)", tokens[3])
    if blocco is None or durata is None:
        raise ValueError("Blocco o durata della configurazione non validi")
    criteri = [] if tokens[10] == "[]" else tokens[10].split("|")
    if any(not criterio for criterio in criteri):
        raise ValueError("Criterio di spareggio vuoto")
    return {
        "durata_secondi": int(durata[1]),
        "durata_crescita_secondi": int(durata[1]) - int(durata[2]),
        "durata_oscuramento_secondi": int(tokens[4]),
        "intervallo_incremento_punti_problema_secondi": int(tokens[5]),
        "incremento_punti_problema_per_intervallo": int(tokens[6]),
        "blocco_incremento_punti_problema_dopo_soluzioni_corrette": (
            _intero_o_null(blocco[1])
        ),
        "incremento_punti_problema_per_risposta_errata": int(tokens[7]),
        "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_"
        "corrette": (_intero_o_null(blocco[3])),
        "max_risposte_errate_per_squadra_per_incremento_punti_problema": (
            _intero_o_null(blocco[2])
        ),
        "penalita_punti_squadra_per_risposta_errata": int(tokens[8]),
        "bonus_punti_per_ordine_risposte_corrette": [],
        "bonus_punti_per_soluzione_completa": [],
        "criteri_spareggio": criteri,
        "punti_iniziali_squadra": _intero_o_null(
            corrispondenza_squadre["iniziali"]
        ),
        "moltiplicatore_jolly": int(tokens[9]),
        "criterio_assegnazione_premi": (
            None if tokens[11] == "NULL" else tokens[11]
        ),
    }


def _configurazione(
    tokens: list[str],
) -> mersenne_backend.io.json.ConfigurazioneGara:
    dati = _configurazione_base(tokens)
    return mersenne_backend.io.json.ConfigurazioneGara.model_validate(dati)


def _creazione(valore: str) -> tuple[int, dt.timedelta | None]:
    corrispondenza = _CREAZIONE.fullmatch(valore)
    if corrispondenza is None:
        raise ValueError("Metadato di creazione non valido")
    return int(corrispondenza["sequenza"]), _tempo(corrispondenza["tempo"])


def _cronologia(evento: object) -> mersenne_backend.io.json.CronologiaSorgente:
    return mersenne_backend.io.json.CronologiaSorgente.model_validate(
        {"evento": evento}
    )


def _differenze(
    precedente: dict[str, typing.Any], attuale: dict[str, typing.Any]
) -> dict[str, typing.Any]:
    return {
        campo: copy.deepcopy(valore)
        for campo, valore in attuale.items()
        if campo in precedente and precedente[campo] != valore
    }


def _intero(valore: str) -> bool:
    """Indica se il token è un intero con segno opzionale."""
    return re.fullmatch(r"-?\d+", valore) is not None


def _scomponi_riga_evento(riga: str) -> RigaJournal:
    """Scompone una riga evento comune a completo e incrementale."""
    corrispondenza_101 = re.fullmatch(
        rf"(?P<tempo>{_TEMPO}) 101 aggiorna punteggio esercizi", riga
    )
    if corrispondenza_101 is not None:
        tempo = _tempo(corrispondenza_101["tempo"])
        if tempo is None:
            raise ValueError("Un aggiornamento 101 non può avere tempo nullo")
        return RigaJournal(riga, tempo, "101", "", None)
    corrispondenza = re.fullmatch(
        rf"(?P<tempo>{_TEMPO}) (?P<codice>\d{{3}}) (?P<resto>.*)", riga
    )
    if corrispondenza is None:
        raise ValueError("Riga incrementale non valida")
    tempo = _tempo(corrispondenza["tempo"])
    codice = corrispondenza["codice"]
    corpo = corrispondenza["resto"]
    protocollo = re.search(r"\s(PROT:[1-9]\d*)\Z", corpo)
    if protocollo is None:
        raise ValueError("Riga incrementale priva di protocollo")
    # Il carattere immediatamente precedente a ``PROT`` è il separatore
    # grammaticale.  Gli eventuali spazi ulteriori appartengono invece al
    # nome e devono sopravvivere al round-trip.
    corpo = corpo[: protocollo.start()]
    if codice in {"033", "036"}:
        if not corpo.endswith("|"):
            raise ValueError(
                "Revisione multiaria priva del delimitatore finale"
            )
        # Il separatore finale appartiene alla grammatica della riga e
        # precede il protocollo, non costituisce un elemento vuoto.  Non
        # rimuovere gli eventuali spazi semantici del nome finale.
        corpo = corpo[:-1]
    return RigaJournal(riga, tempo, codice, corpo, _protocollo(protocollo[1]))


def _valida_configurazione_generale(corpo: str) -> None:
    """Valida il payload completo della riga 031."""
    parti = corpo.split()
    if len(parti) < 14:
        raise ValueError("Revisione della gara non valida")
    configurazione = _configurazione_base(parti[:12])
    indice = 12
    numero_bonus = int(parti[indice])
    if numero_bonus < 0:
        raise ValueError("Cardinalità bonus non valida")
    indice += 1 + numero_bonus
    if indice >= len(parti):
        raise ValueError("Lista superbonus mancante")
    numero_superbonus = int(parti[indice])
    if numero_superbonus < 0:
        raise ValueError("Cardinalità superbonus non valida")
    indice += 1 + numero_superbonus
    configurazione["bonus_punti_per_ordine_risposte_corrette"] = [
        int(valore) for valore in parti[13 : 13 + numero_bonus]
    ]
    configurazione["bonus_punti_per_soluzione_completa"] = [
        int(valore) for valore in parti[indice - numero_superbonus : indice]
    ]
    try:
        mersenne_backend.io.json.ConfigurazioneGara.model_validate(
            configurazione
        )
    except (TypeError, ValueError) as errore:
        raise ValueError("Configurazione della gara non valida") from errore
    if indice != len(parti):
        raise ValueError("Payload della revisione gara non valido")


def _segmento_multiario(segmento: str) -> str:
    """Rimuove soltanto gli spazi dei separatori ``|``."""
    if segmento.startswith(" "):
        segmento = segmento[1:]
    if segmento.endswith(" "):
        segmento = segmento[:-1]
    return segmento


def _parti_strutturali(corpo: str, problema: bool) -> list[str]:
    """Divide i campi strutturali preservando gli spazi del nome."""
    numero_campi = 5 if problema else 4
    parti: list[str] = []
    resto = corpo
    for _ in range(numero_campi):
        corrispondenza = re.match(r"\S+ ", resto)
        if corrispondenza is None:
            raise ValueError("Revisione strutturale non valida")
        fine = corrispondenza.end() - 1
        parti.append(resto[:fine])
        resto = resto[corrispondenza.end() :]
    parti.append(resto)
    return parti


def _valida_strutturale(codice: str, corpo: str) -> None:
    """Valida il payload di una revisione strutturale."""
    problema = codice in {"032", "033", "034"}
    if codice in {"032", "035"}:
        parti = _parti_strutturali(corpo, problema)
        if _PROTOCOLLO.fullmatch(parti[0]) is None or not _intero(parti[1]):
            raise ValueError("Predecessore strutturale non valido")
        numeri = parti[2:5] if problema else parti[2:4]
        if not all(_intero(parte) for parte in numeri):
            raise ValueError("Valore strutturale non valido")
        if int(parti[1]) < 1 or int(parti[2]) < 1:
            raise ValueError("Numero della risorsa non valido")
        if not problema:
            if parti[3] not in {"0", "1"}:
                raise ValueError("Flag ospite non valido")
            if not parti[4].endswith(" (--)") or not parti[4][:-5]:
                raise ValueError("Revisione di squadra non valida")
            _non_escapa(parti[4][:-5])
        else:
            if not 0 <= int(parti[4]) <= 9999:
                raise ValueError("Risposta corretta non rappresentabile")
            _non_escapa(parti[5])
        return
    if codice in {"034", "037"}:
        parti = corpo.split()
        if (
            len(parti) != 2
            or _PROTOCOLLO.fullmatch(parti[0]) is None
            or not _intero(parti[1])
        ):
            raise ValueError("Eliminazione strutturale non valida")
        if int(parti[1]) < 1:
            raise ValueError("Numero della risorsa non valido")
        return
    parti = _parti_pipe(corpo)
    if len(parti) < 2 or not parti[0].strip().isdigit():
        raise ValueError("Revisione multiaria non valida")
    numero_elementi = int(parti[0].strip())
    segmenti = parti[1:]
    if numero_elementi < 2 or len(segmenti) != numero_elementi:
        raise ValueError("Cardinalità multiaria incoerente")
    codice_elemento = "032" if problema else "035"
    origini: set[int] = set()
    for segmento_grezzo in segmenti:
        segmento = _segmento_multiario(segmento_grezzo)
        if not segmento.strip():
            raise ValueError("Elemento multiario vuoto")
        try:
            parti_elemento = _parti_strutturali(segmento, problema)
        except ValueError as errore:
            raise ValueError("Elemento multiario non valido") from errore
        origine = int(parti_elemento[1])
        if origine in origini:
            raise ValueError("Risorsa duplicata nella revisione multiaria")
        origini.add(origine)
        _valida_strutturale(codice_elemento, segmento)


def _valida_payload_evento(codice: str, corpo: str) -> None:
    """Valida i payload condivisi dalle righe complete e incrementali."""
    codici = {
        "031",
        "032",
        "033",
        "034",
        "035",
        "036",
        "037",
        "041",
        "042",
        "110",
        "111",
        "112",
        "120",
        "121",
        "122",
        "123",
        "130",
        "131",
        "132",
        "200",
        "201",
        "202",
        "210",
    }
    if codice not in codici:
        raise ValueError(f"Codice incrementale sconosciuto: {codice}")
    stati = {
        "200": "inizio gara",
        "201": "sospensione gara",
        "202": "ripresa gara",
        "210": "fine gara",
        "121": "fine inserimenti jolly",
    }
    if codice in stati:
        if corpo != stati[codice]:
            raise ValueError("Evento di stato incrementale non valido")
        return
    parti = corpo.split()
    cardinalita = {"110": 3, "120": 2, "130": 2}
    if codice in cardinalita:
        if len(parti) != cardinalita[codice] or not all(
            _intero(parte) for parte in parti
        ):
            raise ValueError("Evento operativo incrementale non valido")
        if codice in {"110", "120"} and (
            int(parti[0]) < 1 or int(parti[1]) < 1
        ):
            raise ValueError("Numero della risorsa non valido")
        if codice == "130" and int(parti[0]) < 1:
            raise ValueError("Numero della squadra non valido")
        if codice == "110" and not 0 <= int(parti[2]) <= 9999:
            raise ValueError("Risposta consegnata non rappresentabile")
        return
    if codice == "031":
        _valida_configurazione_generale(corpo)
        return
    if codice in {"032", "033", "034", "035", "036", "037"}:
        _valida_strutturale(codice, corpo)
        return
    if codice in {"041", "042"}:
        if not parti or not parti[0].isdigit():
            raise ValueError("Lista bonus incrementale non valida")
        quantita = int(parti[0])
        if quantita != len(parti) - 1:
            raise ValueError("Cardinalità della lista bonus incoerente")
        if not all(_intero(parte) for parte in parti[1:]):
            raise ValueError("Valore della lista bonus non valido")
        return
    if codice in {"112", "123", "132"}:
        if len(parti) != 1 or _PROTOCOLLO.fullmatch(parti[0]) is None:
            raise ValueError("Eliminazione incrementale non valida")
        return
    if codice in {"111", "122", "131"}:
        quantita = {"111": 5, "122": 4, "131": 4}[codice]
        if len(parti) != quantita or _PROTOCOLLO.fullmatch(parti[0]) is None:
            raise ValueError("Revisione operativa incrementale non valida")
        if not all(_intero(parte) for parte in parti[2:]):
            raise ValueError("Payload operativo incrementale non valido")
        if codice == "111" and not 0 <= int(parti[4]) <= 9999:
            raise ValueError("Risposta consegnata non rappresentabile")
        if codice in {"111", "122"} and (
            int(parti[2]) < 1 or int(parti[3]) < 1
        ):
            raise ValueError("Numero della risorsa non valido")
        if codice == "131" and int(parti[2]) < 1:
            raise ValueError("Numero della squadra non valido")
        if _tempo(parti[1]) is None:
            raise ValueError("Il tempo effettivo non può essere nullo")
        return


def _valida_riga_incrementale(riga: str) -> RigaJournal:
    """Valida una riga evento senza risolvere la base."""
    risultato = _scomponi_riga_evento(riga)
    if risultato.codice != "101":
        _valida_payload_evento(risultato.codice, risultato.corpo)
        if risultato.protocollo is not None:
            parti = risultato.corpo.split()
            if risultato.codice in {
                "032",
                "033",
                "034",
                "035",
                "036",
                "037",
                "111",
                "112",
                "122",
                "123",
                "131",
                "132",
            }:
                predecessori: list[str]
                if risultato.codice in {"033", "036"}:
                    segmenti = _parti_pipe(risultato.corpo)[1:]
                    predecessori = [
                        segmento.strip().split(maxsplit=1)[0]
                        for segmento in segmenti
                        if segmento.strip()
                    ]
                else:
                    predecessori = [parti[0]] if parti else []
                for predecessore in predecessori:
                    if predecessore.startswith("PROT:") and (
                        _protocollo(predecessore) >= risultato.protocollo
                    ):
                        raise ValueError(
                            "Il predecessore deve precedere la revisione"
                        )
                    if risultato.codice in {
                        "111",
                        "112",
                        "122",
                        "123",
                        "131",
                        "132",
                    } and not predecessore.startswith("PROT:"):
                        raise ValueError(
                            "La revisione operativa richiede "
                            "un predecessore PROT"
                        )
    return risultato


def _predecessori_riga_incrementale(riga: RigaJournal) -> list[str]:
    """Estrae tutti i predecessori dichiarati da una riga incrementale."""
    if riga.codice in {"033", "036"}:
        return [
            segmento.strip().split(maxsplit=1)[0]
            for segmento in _parti_pipe(riga.corpo)[1:]
            if segmento.strip()
        ]
    if riga.codice in {
        "032",
        "034",
        "035",
        "037",
        "111",
        "112",
        "122",
        "123",
        "131",
        "132",
    }:
        parti = riga.corpo.split()
        return parti[:1]
    return []


def _famiglia_riga_incrementale(codice: str) -> str | None:
    if codice in {"110", "111", "112"}:
        return "consegna"
    if codice in {"120", "122", "123"}:
        return "jolly"
    if codice in {"130", "131", "132"}:
        return "bonus"
    if codice in {"032", "033", "034"}:
        return "problema"
    if codice in {"035", "036", "037"}:
        return "squadra"
    if codice in {"031", "041", "042"}:
        return "configurazione"
    if codice in {"121", "200", "201", "202", "210"}:
        return "stato"
    return None


def _identita_righe_incrementali(riga: RigaJournal) -> list[tuple[str, ...]]:
    """Restituisce le identità delle catene dichiarate dalla riga."""
    famiglia_strutturale = {
        "032": "problema",
        "033": "problema",
        "034": "problema",
        "035": "squadra",
        "036": "squadra",
        "037": "squadra",
    }.get(riga.codice)
    if famiglia_strutturale is not None:
        if riga.codice in {"033", "036"}:
            return [
                (famiglia_strutturale, parti[1])
                for segmento in _parti_pipe(riga.corpo)[1:]
                for parti in [
                    _parti_strutturali(
                        _segmento_multiario(segmento),
                        famiglia_strutturale == "problema",
                    )
                ]
            ]
        parti = riga.corpo.split()
        if len(parti) >= 2:
            return [(famiglia_strutturale, parti[1])]
        return []
    if riga.codice in {"031", "041", "042"}:
        return [("configurazione",)]
    if riga.codice in {"110", "111", "112"}:
        if riga.codice == "110" and riga.protocollo is not None:
            return [("consegna", f"PROT:{riga.protocollo}")]
    if riga.codice in {"120", "122", "123"}:
        if riga.codice == "120" and riga.protocollo is not None:
            return [("jolly", f"PROT:{riga.protocollo}")]
    if riga.codice in {"130", "131", "132"}:
        if riga.codice == "130" and riga.protocollo is not None:
            return [("bonus", f"PROT:{riga.protocollo}")]
    return []


def _predecessori_con_identita_incrementali(
    riga: RigaJournal,
) -> list[tuple[str, tuple[str, ...] | None]]:
    """Associa ogni predecessore alla catena dichiarata dalla riga."""
    if riga.codice in {"033", "036"}:
        famiglia = "problema" if riga.codice == "033" else "squadra"
        risultato: list[tuple[str, tuple[str, ...] | None]] = []
        for segmento in _parti_pipe(riga.corpo)[1:]:
            parti = _parti_strutturali(
                _segmento_multiario(segmento), famiglia == "problema"
            )
            risultato.append((parti[0], (famiglia, parti[1])))
        return risultato
    parti = riga.corpo.split()
    if not parti:
        return []
    identita = _identita_righe_incrementali(riga)
    if riga.codice in {"032", "035", "034", "037"} and identita:
        return [(parti[0], identita[0])]
    if riga.codice in {"111", "112", "122", "123", "131", "132"}:
        return [(parti[0], None)]
    return []


class _Parser:
    def __init__(
        self,
        righe: list[str],
        nome_gara: str,
        riferimento_temporale: dt.datetime | None = None,
    ) -> None:
        self.righe = righe
        self.nome_gara = nome_gara
        self.riferimento_temporale = riferimento_temporale or dt.datetime.now(
            dt.UTC
        )
        self.origine_assoluta = self.riferimento_temporale
        self.squadre: dict[int, mersenne_backend.io.json.SquadraIniziale] = {}
        self.problemi: dict[int, mersenne_backend.io.json.ProblemaIniziale] = {}
        self.eventi: list[object] = []
        self.origini: dict[str, tuple[str, dict[str, typing.Any], int]] = {}
        self.snapshot_protocollo: dict[int, dict[str, typing.Any]] = {}
        self.snapshot_risorsa_protocollo: dict[
            tuple[int, str], dict[str, typing.Any]
        ] = {}
        self.snapshot_configurazione: dict[str, typing.Any] | None = None
        self.ultimo_protocollo_configurazione: int | None = None
        self.riferimento_protocollo: dict[int, str] = {}
        self.originario_protocollo: dict[int, str] = {}
        self.configurazione: (
            mersenne_backend.io.json.ConfigurazioneGara | None
        ) = None
        self.bonus_ordine: list[int] | None = None
        self.superbonus: list[int] | None = None
        self.protocolli: set[int] = set()
        self.chiavi_squadre: set[int] = set()
        self.offset_assoluto = dt.timedelta(0)
        self.ultimo_stato: str | None = None
        self.sospensione_aperta = False
        self.avviata = False
        self.terminata = False
        self.virtuali: list[RigaJournal] = []
        self.cardinalita_iniziale: tuple[int, int, int] | None = None

    def _verifica_cardinalita(
        self, cardinalita: tuple[int, int, int] | int | None = None
    ) -> None:
        """Confronta una riga di configurazione con tutte le definizioni."""
        dichiarate = (
            self.cardinalita_iniziale
            if cardinalita is None or isinstance(cardinalita, int)
            else cardinalita
        )
        if dichiarate is None:
            return
        ufficiali, ospiti, problemi = dichiarate
        if (
            sum(not squadra.ospite for squadra in self.squadre.values())
            != ufficiali
        ):
            raise ValueError(
                "La cardinalità delle squadre ufficiali non coincide"
            )
        if sum(squadra.ospite for squadra in self.squadre.values()) != ospiti:
            raise ValueError("La cardinalità delle squadre ospiti non coincide")
        if len(self.problemi) != problemi:
            raise ValueError("La cardinalità dei problemi non coincide")

    def _timestamp_evento(self, tempo: dt.timedelta | None) -> dt.datetime:
        """Deriva un timestamp stabile rispettando le riprese simultanee."""
        if tempo is None:
            # Un evento amministrativo pre-avvio conserva tempo NULL, ma il
            # timestamp assoluto deve precedere l'AVVIO esplicito, non
            # coincidere con il suo istante sintetico.
            return (
                self.origine_assoluta
                - dt.timedelta(microseconds=1)
                + self.offset_assoluto
            )
        return self.origine_assoluta + tempo + self.offset_assoluto

    def _imposta_origine(self, tempo_finale: dt.timedelta | None) -> None:
        """Allinea il punto finale all'unico istante di riferimento scelto."""
        riprese = sum(
            re.fullmatch(rf"{_TEMPO} 202 ripresa gara PROT:[1-9]\d*", riga)
            is not None
            for riga in self.righe
        )
        self.origine_assoluta = (
            self.riferimento_temporale
            - (dt.timedelta(0) if tempo_finale is None else tempo_finale)
            - dt.timedelta(microseconds=riprese)
        )

    def _risposta_problema(self, numero: int) -> int:
        """Restituisce la risposta effettiva al punto dell'operazione."""
        riferimento_origine = _origine("problema", numero)
        candidati = [
            (sequenza_snapshot, snapshot)
            for (sequenza_snapshot, riferimento), snapshot in (
                self.snapshot_risorsa_protocollo.items()
            )
            if (
                riferimento == riferimento_origine
                and "risposta_corretta" in snapshot
            )
        ]
        if candidati:
            return int(
                max(candidati, key=lambda elemento: elemento[0])[1][
                    "risposta_corretta"
                ]
            )
        try:
            return self.problemi[numero].risposta_corretta
        except KeyError as errore:
            raise ValueError("Problema operativo inesistente") from errore

    def _evento_base(
        self, sequenza: int, tempo: dt.timedelta | None
    ) -> dict[str, typing.Any]:
        return {
            "persistente": True,
            "sequenza": sequenza,
            "punto": _punto(sequenza, tempo),
            "tempo_registrazione": tempo,
        }

    def _registra(self, evento: object, sequenza: int) -> None:
        if sequenza in self.protocolli:
            raise ValueError("Protocollo duplicato nel journal")
        if self.protocolli and sequenza != max(self.protocolli) + 1:
            raise ValueError("I protocolli del journal non sono consecutivi")
        self.protocolli.add(sequenza)
        riferimento = getattr(evento, "riferimento", None)
        if isinstance(riferimento, str):
            self.riferimento_protocollo[sequenza] = riferimento
        originario = getattr(evento, "riferimento_evento_originale", None)
        if isinstance(originario, str):
            self.originario_protocollo[sequenza] = originario
        elif isinstance(riferimento, str):
            self.originario_protocollo[sequenza] = riferimento
        self.eventi.append(evento)

    def _parse_definizione(self, riga: str) -> None:
        if riga.startswith("--- 004 "):
            corrispondenza = re.match(
                rf"\A--- 004 (\d+) (\d+) (\d+) "
                rf"(?P<creazione>CREAZIONE:\d+@{_TEMPO}) "
                rf"(?P<nome>.*)\Z",
                riga,
            )
            if corrispondenza is None:
                raise ValueError("Definizione 004 non valida")
            numero = int(corrispondenza[1])
            if numero in self.problemi:
                raise ValueError("Definizione di problema duplicata")
            sequenza, tempo = _creazione(corrispondenza["creazione"])
            nome = _non_escapa(corrispondenza["nome"])
            self.problemi[numero] = (
                mersenne_backend.io.json.ProblemaIniziale.model_validate(
                    {
                        "riferimento": _origine("problema", numero),
                        "num": numero,
                        "nome": nome,
                        "risposta_corretta": int(corrispondenza[3]),
                        "valore_iniziale": int(corrispondenza[2]),
                        "sequenza_creazione": sequenza,
                        "tempo_creazione": tempo,
                    }
                )
            )
            definizione = self.problemi[numero]
            self.origini[definizione.riferimento] = (
                "problema",
                {
                    "riferimento": definizione.riferimento,
                    "num_originario": definizione.num,
                    "num": definizione.num,
                    "nome": definizione.nome,
                    "risposta_corretta": definizione.risposta_corretta,
                    "valore_iniziale": definizione.valore_iniziale,
                },
                0,
            )
            return
        if riga.startswith("--- 005 "):
            corpo = riga[8:]
            corrispondenza = re.match(
                rf"\A(\d+) (\d+) ([01]) "
                rf"(?P<creazione>CREAZIONE:\d+@{_TEMPO}) "
                rf"(?P<nome>.*) \(--\)\Z",
                corpo,
            )
            if corrispondenza is None:
                raise ValueError("Definizione 005 non valida")
            numero = int(corrispondenza[1])
            if numero in self.squadre:
                raise ValueError("Definizione di squadra duplicata")
            chiave_sorteggio = int(corrispondenza[2])
            if chiave_sorteggio in self.chiavi_squadre:
                raise ValueError("Chiave di sorteggio della squadra duplicata")
            self.chiavi_squadre.add(chiave_sorteggio)
            sequenza, tempo = _creazione(corrispondenza["creazione"])
            self.squadre[numero] = (
                mersenne_backend.io.json.SquadraIniziale.model_validate(
                    {
                        "riferimento": _origine("squadra", numero),
                        "chiave_sorteggio": chiave_sorteggio,
                        "num": numero,
                        "nome": _non_escapa(corrispondenza["nome"]),
                        "ospite": corrispondenza[3] == "1",
                        "sequenza_creazione": sequenza,
                        "tempo_creazione": tempo,
                    }
                )
            )
            definizione = self.squadre[numero]
            self.origini[definizione.riferimento] = (
                "squadra",
                {
                    "riferimento": definizione.riferimento,
                    "num_originario": definizione.num,
                    "num": definizione.num,
                    "nome": definizione.nome,
                    "ospite": definizione.ospite,
                },
                0,
            )
            return
        raise ValueError("Riga di definizione non riconosciuta")

    def _inizializza_configurazione(self, riga: str) -> None:
        if not riga.startswith("--- 002 "):
            raise ValueError("La configurazione originaria deve essere 002")
        tokens = riga[8:].split()
        self.configurazione = _configurazione(tokens)
        self.snapshot_configurazione = self.configurazione.model_dump(
            mode="python"
        )
        squadre = re.fullmatch(r"(\d+)(?:\+(\d+))?:(?:NULL|\d+)", tokens[0])
        problemi = re.fullmatch(r"(\d+):(?:NULL|\d+)", tokens[1])
        if squadre is None or problemi is None:
            raise ValueError("Prefisso della configurazione non valido")
        self.cardinalita_iniziale = (
            int(squadre[1]),
            int(squadre[2] or 0),
            int(problemi[1]),
        )

    def _evento_stato(
        self, codice: str, sequenza: int, tempo: dt.timedelta | None
    ) -> object:
        tipi = {
            "200": "avvio",
            "201": "sospensione",
            "202": "ripresa",
            "210": "termine",
            "121": "fine_inserimento_jolly",
        }
        tipo = tipi[codice]
        if codice == "200":
            if self.avviata:
                raise ValueError("La gara non può avere due avvii")
            self.avviata = True
        elif codice == "201":
            if not self.avviata or self.sospensione_aperta:
                raise ValueError("Sospensione non valida")
            self.sospensione_aperta = True
        elif codice == "202":
            if not self.sospensione_aperta:
                raise ValueError("Ripresa senza sospensione aperta")
            self.offset_assoluto += dt.timedelta(microseconds=1)
            self.sospensione_aperta = False
        elif codice == "210":
            if self.terminata:
                raise ValueError("Termine non valido")
            self.terminata = True
        self.ultimo_stato = codice
        dati = self._evento_base(sequenza, tempo)
        dati.update(
            {
                "tipo": tipo,
                "stato": tipo,
                # Il journal conserva il tempo di gara, ma non il tempo
                # assoluto. Un microsecondo derivato dal protocollo mantiene
                # l'ordine degli stati simultanei senza alterare il cronometro.
                "avvenuto_il": self._timestamp_evento(tempo),
                "creato_il": self._timestamp_evento(tempo),
                "tempo_gara": tempo,
            }
        )
        return mersenne_backend.io.json.EventoStato.model_construct(**dati)

    def _snapshot_operativo(
        self,
        famiglia: str,
        numero_squadra: int,
        numero_problema: int | None,
        tempo: dt.timedelta,
        risposta: int | None,
        punti: int | None,
        attiva: bool,
        sequenza_origine: int,
    ) -> dict[str, typing.Any]:
        squadra = _origine("squadra", numero_squadra)
        if numero_problema is None and famiglia in {"consegna", "jolly"}:
            raise ValueError("Manca il problema dell'operazione")
        base: dict[str, typing.Any] = {
            "riferimento": _riferimento(famiglia, sequenza_origine),
            "squadra": squadra,
            "tempo_gara": tempo,
            "attiva": attiva,
        }
        if numero_problema is not None:
            base["problema"] = _origine("problema", numero_problema)
        if famiglia == "consegna":
            base.update(
                {
                    "risposta_consegnata": risposta,
                    "corretta": risposta
                    == self._risposta_problema(
                        typing.cast("int", numero_problema)
                    ),
                    "consegnata_il": self._timestamp_evento(tempo),
                }
            )
        elif famiglia == "jolly":
            base["creato_il"] = self._timestamp_evento(tempo)
        else:
            base["punti"] = typing.cast("int", punti)
            base["creato_il"] = self._timestamp_evento(tempo)
        return base

    def _evento_operativo(
        self, codice: str, dati: list[str], sequenza: int, tempo: dt.timedelta
    ) -> object:
        if codice == "110":
            squadra, problema, risposta = (
                int(dati[0]),
                int(dati[1]),
                int(dati[2]),
            )
            snapshot = self._snapshot_operativo(
                "consegna",
                squadra,
                problema,
                tempo,
                int(risposta),
                None,
                True,
                sequenza,
            )
            evento = mersenne_backend.io.json.EventoConsegna.model_construct(
                **self._evento_base(sequenza, tempo),
                tipo="consegna",
                riferimento=_riferimento("consegna", sequenza),
                squadra=_origine("squadra", squadra),
                problema=_origine("problema", problema),
                risposta_consegnata=int(risposta),
                tempo_gara=tempo,
                corretta=bool(snapshot["corretta"]),
                consegnata_il=snapshot["consegnata_il"],
            )
            self.origini[evento.riferimento] = ("consegna", snapshot, sequenza)
            self.snapshot_protocollo[sequenza] = snapshot
            return evento
        if codice == "120":
            squadra, problema = int(dati[0]), int(dati[1])
            snapshot = self._snapshot_operativo(
                "jolly", squadra, problema, tempo, None, None, True, sequenza
            )
            evento = mersenne_backend.io.json.EventoJolly.model_construct(
                **self._evento_base(sequenza, tempo),
                tipo="jolly",
                riferimento=_riferimento("jolly", sequenza),
                riferimento_evento_originale=_riferimento("jolly", sequenza),
                squadra=snapshot["squadra"],
                problema=snapshot["problema"],
                tempo_gara=tempo,
                creato_il=snapshot["creato_il"],
            )
            self.origini[evento.riferimento] = ("jolly", snapshot, sequenza)
            self.snapshot_protocollo[sequenza] = snapshot
            return evento
        squadra, punti = int(dati[0]), int(dati[1])
        snapshot = self._snapshot_operativo(
            "bonus-manuale", squadra, None, tempo, None, punti, True, sequenza
        )
        evento = mersenne_backend.io.json.EventoBonusManuale.model_construct(
            **self._evento_base(sequenza, tempo),
            tipo="bonus_manuale",
            riferimento=_riferimento("bonus-manuale", sequenza),
            riferimento_evento_originale=_riferimento(
                "bonus-manuale", sequenza
            ),
            squadra=snapshot["squadra"],
            punti=punti,
            tempo_gara=tempo,
            creato_il=snapshot["creato_il"],
        )
        self.origini[evento.riferimento] = ("bonus-manuale", snapshot, sequenza)
        self.snapshot_protocollo[sequenza] = snapshot
        return evento

    def _revisione_operativa(
        self, codice: str, corpo: str, sequenza: int, tempo: dt.timedelta
    ) -> object:
        parti = corpo.split()
        pred, effettivo = parti[0], _tempo(parti[1])
        if effettivo is None:
            raise ValueError(
                "Una revisione operativa richiede un tempo effettivo"
            )
        if codice == "111":
            squadra, problema, risposta = (
                int(parti[2]),
                int(parti[3]),
                int(parti[4]),
            )
            famiglia, tipo = "consegna", "revisione_consegna"
            snapshot = self._snapshot_operativo(
                famiglia,
                squadra,
                problema,
                effettivo,
                risposta,
                None,
                True,
                self._protocollo_origine(pred),
            )
            # alias-riferimento-qualificato-consentito
            evento_cls = mersenne_backend.io.json.EventoRevisioneConsegna
        elif codice == "122":
            squadra, problema = int(parti[2]), int(parti[3])
            famiglia, tipo = "jolly", "revisione_jolly"
            snapshot = self._snapshot_operativo(
                famiglia,
                squadra,
                problema,
                effettivo,
                None,
                None,
                True,
                self._protocollo_origine(pred),
            )
            # alias-riferimento-qualificato-consentito
            evento_cls = mersenne_backend.io.json.EventoRevisioneJolly
        else:
            squadra, punti = int(parti[2]), int(parti[3])
            famiglia, tipo = "bonus-manuale", "revisione_bonus_manuale"
            snapshot = self._snapshot_operativo(
                famiglia,
                squadra,
                None,
                effettivo,
                None,
                punti,
                True,
                self._protocollo_origine(pred),
            )
            # alias-riferimento-qualificato-consentito
            evento_cls = mersenne_backend.io.json.EventoRevisioneBonusManuale
        originario, precedente = self._origine_predecessore(pred)
        precedente_snapshot = (
            self.snapshot_protocollo.get(_protocollo(pred))
            if pred.startswith("PROT:")
            else self.origini[originario][1]
        )
        if precedente_snapshot is None:
            raise ValueError("Snapshot predecessore inesistente")
        for campo in ("consegnata_il", "creato_il"):
            if campo in precedente_snapshot:
                snapshot[campo] = precedente_snapshot[campo]
        modello = {
            "consegna": mersenne_backend.io.json.SnapshotConsegna,
            "jolly": mersenne_backend.io.json.SnapshotJolly,
            "bonus-manuale": mersenne_backend.io.json.SnapshotBonusManuale,
        }[famiglia].model_construct(**snapshot)
        modificati = _differenze(precedente_snapshot, snapshot)
        modificati.pop("riferimento", None)
        modificati.pop("corretta", None)
        modificati.pop("attiva", None)
        modificati.pop("consegnata_il", None)
        modificati.pop("creato_il", None)
        if isinstance(modificati.get("tempo_gara"), dt.timedelta):
            modificati["tempo_gara"] = (
                mersenne_backend.io.json._serializza_tempo(
                    modificati["tempo_gara"]
                )
            )
        evento = evento_cls.model_construct(
            **self._evento_base(sequenza, tempo),
            tipo=tipo,
            riferimento=_riferimento(f"revisione-{famiglia}", sequenza),
            riferimento_evento_originale=originario,
            riferimento_revisione_precedente=precedente,
            creata_il=self._timestamp_evento(tempo),
            operazione="MODIFICA",
            campi_modificati=modificati,
            snapshot=modello,
            tempo_gara=effettivo,
            **(
                {"corretta": bool(snapshot.get("corretta", False))}
                if codice == "111"
                else {}
            ),
        )
        self.snapshot_protocollo[sequenza] = snapshot
        return evento

    def _protocollo_origine(self, predecessore: str) -> int:
        if predecessore.startswith("DEF:"):
            return 0
        return self.origini[self._origine_predecessore(predecessore)[0]][2]

    def _snapshot_predecessore(
        self, predecessore: str, famiglia: str, numero: int | None = None
    ) -> tuple[str, dict[str, typing.Any]]:
        """Risolve origine e snapshot di una revisione strutturale."""
        if predecessore.startswith("DEF:"):
            numero = int(predecessore[4:])
            origine = _origine(famiglia, numero)
            try:
                return origine, copy.deepcopy(self.origini[origine][1])
            except KeyError as errore:
                raise ValueError(
                    "Definizione predecessore inesistente"
                ) from errore
        sequenza = _protocollo(predecessore)
        if numero is not None:
            origine = _origine(famiglia, numero)
            snapshot = self.snapshot_risorsa_protocollo.get((sequenza, origine))
            if snapshot is not None:
                return origine, copy.deepcopy(snapshot)
        origine = self.originario_protocollo.get(sequenza)
        snapshot = self.snapshot_protocollo.get(sequenza)
        if origine is None or snapshot is None:
            raise ValueError("Snapshot predecessore inesistente")
        return origine, copy.deepcopy(snapshot)

    def _snapshot_strutturale(
        self,
        famiglia: str,
        predecessore: str,
        valori: dict[str, typing.Any],
        eliminazione: bool,
        numero: int | None = None,
    ) -> tuple[str, dict[str, typing.Any], dict[str, typing.Any]]:
        origine, precedente = self._snapshot_predecessore(
            predecessore, famiglia, numero
        )
        snapshot = copy.deepcopy(precedente)
        snapshot.update(valori)
        campi = _differenze(precedente, snapshot)
        if eliminazione:
            campi = {}
        return origine, snapshot, campi

    def _evento_strutturale(
        self, codice: str, corpo: str, sequenza: int, tempo: dt.timedelta | None
    ) -> object:
        eliminazione = codice in {"034", "037"}
        problema = codice in {"032", "033", "034"}
        famiglia = "problema" if problema else "squadra"
        tipo = (
            f"eliminazione_{famiglia}"
            if eliminazione
            else f"revisione_{famiglia}"
        )
        if eliminazione:
            parti = corpo.split()
            if len(parti) != 2:
                raise ValueError("Eliminazione strutturale non valida")
            predecessore, numero = parti
            origine, snapshot, campi = self._snapshot_strutturale(
                famiglia, predecessore, {}, True, int(numero)
            )
            elementi: list[object] = []
        elif codice in {"032", "035"}:
            parti = _parti_strutturali(corpo, problema)
            predecessore, numero = parti[0], int(parti[1])
            if problema:
                valori = {
                    "num": int(parti[2]),
                    "valore_iniziale": int(parti[3]),
                    "risposta_corretta": int(parti[4]),
                    "nome": _non_escapa(parti[5]),
                }
            else:
                testo = parti[4]
                if not testo.endswith(" (--)"):
                    raise ValueError("Revisione di squadra non valida")
                valori = {
                    "num": int(parti[2]),
                    "ospite": parti[3] == "1",
                    "nome": _non_escapa(testo[:-5]),
                }
            origine, snapshot, campi = self._snapshot_strutturale(
                famiglia, predecessore, valori, False, numero
            )
            elementi = []
        else:
            parti = _parti_pipe(corpo)
            if len(parti) < 2 or not parti[0].strip().isdigit():
                raise ValueError("Revisione multiaria non valida")
            numero_elementi = int(parti[0].strip())
            segmenti = parti[1:]
            if len(segmenti) != numero_elementi:
                raise ValueError("Cardinalità multiaria incoerente")
            elementi: list[object] = []
            for segmento_grezzo in segmenti:
                segmento = _segmento_multiario(segmento_grezzo)
                try:
                    valori_parti = _parti_strutturali(segmento, problema)
                except ValueError as errore:
                    raise ValueError(
                        "Elemento multiario non valido"
                    ) from errore
                predecessore = valori_parti[0]
                numero = int(valori_parti[1])
                if problema:
                    valori = {
                        "num": int(valori_parti[2]),
                        "valore_iniziale": int(valori_parti[3]),
                        "risposta_corretta": int(valori_parti[4]),
                        "nome": _non_escapa(valori_parti[5]),
                    }
                else:
                    testo = valori_parti[4]
                    if not testo.endswith(" (--)"):
                        raise ValueError("Elemento squadra non valido")
                    valori = {
                        "num": int(valori_parti[2]),
                        "ospite": valori_parti[3] == "1",
                        "nome": _non_escapa(testo[:-5]),
                    }
                origine, snapshot, campi = self._snapshot_strutturale(
                    famiglia, predecessore, valori, False, numero
                )
                snapshot["riferimento"] = origine
                elemento_dati: dict[str, typing.Any] = {
                    "riferimento": origine,
                    famiglia: origine,
                    "predecessore": predecessore,
                    "riferimento_evento_originale": origine,
                    "campi_modificati": campi,
                    "snapshot": (
                        mersenne_backend.io.json.SnapshotProblema.model_construct(
                            **snapshot
                        )
                        if problema
                        else (
                            mersenne_backend.io.json.SnapshotSquadra.model_construct(
                                **snapshot
                            )
                        )
                    ),
                }
                if problema:
                    elementi.append(
                        mersenne_backend.io.json.ElementoRevisioneProblema.model_construct(
                            **elemento_dati
                        )
                    )
                else:
                    elementi.append(
                        mersenne_backend.io.json.ElementoRevisioneSquadra.model_construct(
                            **elemento_dati
                        )
                    )
                self.snapshot_protocollo[sequenza] = snapshot
                self.snapshot_risorsa_protocollo[(sequenza, origine)] = snapshot
                self.originario_protocollo[sequenza] = origine
            if len(elementi) < 2:
                raise ValueError(
                    "Una revisione multiaria richiede due elementi"
                )
            evento = (
                mersenne_backend.io.json.EventoRevisioneMultiariaProblemi
                if problema
                else mersenne_backend.io.json.EventoRevisioneMultiariaSquadre
            ).model_construct(
                **self._evento_base(sequenza, tempo),
                tipo=tipo.replace(
                    "revisione_problema", "revisione_multiaria_problemi"
                ).replace("revisione_squadra", "revisione_multiaria_squadre"),
                riferimento=_riferimento(
                    "revisione-multiaria-problemi"
                    if problema
                    else "revisione-multiaria-squadre",
                    sequenza,
                ),
                creata_il=self._timestamp_evento(tempo),
                operazione="MODIFICA",
                elementi=elementi,
            )
            return evento
        snapshot["riferimento"] = origine
        modello = (
            mersenne_backend.io.json.SnapshotProblema.model_construct(
                **snapshot
            )
            if problema
            else mersenne_backend.io.json.SnapshotSquadra.model_construct(
                **snapshot
            )
        )
        evento = (
            mersenne_backend.io.json.EventoRevisioneProblema
            if problema
            else mersenne_backend.io.json.EventoRevisioneSquadra
        ).model_construct(
            **self._evento_base(sequenza, tempo),
            tipo=tipo,
            riferimento=_riferimento(f"revisione-{famiglia}", sequenza),
            problema=origine if problema else None,
            squadra=origine if not problema else None,
            riferimento_evento_originale=origine,
            predecessore=predecessore,
            creata_il=self._timestamp_evento(tempo),
            operazione="ELIMINAZIONE" if eliminazione else "MODIFICA",
            campi_modificati=campi,
            snapshot=modello,
        )
        self.snapshot_protocollo[sequenza] = snapshot
        self.snapshot_risorsa_protocollo[(sequenza, origine)] = snapshot
        self.originario_protocollo[sequenza] = origine
        return evento

    def _evento_configurazione(
        self, codice: str, corpo: str, sequenza: int, tempo: dt.timedelta | None
    ) -> object:
        parti = corpo.split()
        if codice == "031":
            _valida_configurazione_generale(corpo)
            prefisso = re.fullmatch(
                r"(\d+)(?:\+(\d+))?:(?:NULL|\d+) (\d+):(?:NULL|\d+)",
                " ".join(parti[:2]),
            )
            if prefisso is None:
                raise ValueError("Prefisso della configurazione non valido")
            self._verifica_cardinalita(
                (int(prefisso[1]), int(prefisso[2] or 0), int(prefisso[3]))
            )
            configurazione = _configurazione(parti[:12]).model_dump(
                mode="python"
            )
            indice = 12
            numero_bonus = int(parti[indice])
            indice += 1
            bonus = [int(x) for x in parti[indice : indice + numero_bonus]]
            indice += numero_bonus
            if indice >= len(parti):
                raise ValueError("Lista superbonus mancante")
            numero_superbonus = int(parti[indice])
            indice += 1
            superbonus = [
                int(x) for x in parti[indice : indice + numero_superbonus]
            ]
            indice += numero_superbonus
            if indice != len(parti):
                raise ValueError("Payload della revisione gara non valido")
            configurazione["bonus_punti_per_ordine_risposte_corrette"] = bonus
            configurazione["bonus_punti_per_soluzione_completa"] = superbonus
            tipo = "revisione_gara"
        elif codice in {"041", "042"}:
            if self.snapshot_configurazione is None:
                raise ValueError("Manca la configurazione precedente")
            configurazione = copy.deepcopy(self.snapshot_configurazione)
            if not parti:
                raise ValueError("Lista bonus non valida")
            quantita = int(parti[0])
            valori = [int(x) for x in parti[1:]]
            if len(valori) != quantita:
                raise ValueError("Cardinalità della lista bonus incoerente")
            campo = (
                "bonus_punti_per_ordine_risposte_corrette"
                if codice == "041"
                else "bonus_punti_per_soluzione_completa"
            )
            configurazione[campo] = valori
            tipo = (
                "revisione_bonus_ordine"
                if codice == "041"
                else "revisione_superbonus"
            )
        else:
            raise ValueError("Codice di configurazione non valido")
        modello = mersenne_backend.io.json.ConfigurazioneGara.model_validate(
            configurazione
        )
        precedente = self.ultimo_protocollo_configurazione
        campi = (
            _differenze(self.snapshot_configurazione, configurazione)
            if self.snapshot_configurazione is not None
            else configurazione
        )
        if codice == "031":
            # Il codice generale deve restare distinguibile anche quando la
            # sola differenza effettiva riguarda una delle due liste.
            campi = copy.deepcopy(configurazione)
        elif codice == "041":
            campi = {
                "bonus_punti_per_ordine_risposte_corrette": copy.deepcopy(
                    configurazione["bonus_punti_per_ordine_risposte_corrette"]
                )
            }
        elif codice == "042":
            campi = {
                "bonus_punti_per_soluzione_completa": copy.deepcopy(
                    configurazione["bonus_punti_per_soluzione_completa"]
                )
            }
        evento = mersenne_backend.io.json.EventoRevisioneGara.model_construct(
            **self._evento_base(sequenza, tempo),
            tipo=tipo,
            riferimento=_riferimento("revisione-gara", sequenza),
            riferimento_revisione_precedente=(
                None if precedente is None else f"PROT:{precedente}"
            ),
            creata_il=self._timestamp_evento(tempo),
            operazione="MODIFICA",
            campi_modificati=campi,
            snapshot=modello,
        )
        self.configurazione = modello
        self.snapshot_configurazione = modello.model_dump(mode="python")
        self.ultimo_protocollo_configurazione = sequenza
        return evento

    def _origine_predecessore(self, predecessore: str) -> tuple[str, str]:
        if not _PROTOCOLLO.fullmatch(predecessore):
            raise ValueError("Predecessore non valido")
        if predecessore.startswith("DEF:"):
            numero = int(predecessore[4:])
            if numero in self.problemi:
                return _origine("problema", numero), predecessore
            if numero in self.squadre:
                return _origine("squadra", numero), predecessore
            raise ValueError("Definizione predecessore inesistente")
        sequenza = int(predecessore[5:])
        riferimento = self.riferimento_protocollo.get(sequenza)
        if riferimento is not None:
            originario = self.originario_protocollo.get(sequenza)
            if isinstance(originario, str):
                return originario, predecessore
            return riferimento, predecessore
        raise ValueError("Predecessore inesistente")

    def parse(
        self,
    ) -> (
        mersenne_backend.io.json.DocumentoJsonSorgente
        | AnalisiJournalIncrementale
    ):
        if not self.righe or self.righe[-1] != "--- 999 fine simulatore":
            raise ValueError("Il journal deve terminare con 999")
        corrispondenza = _HEADER.fullmatch(self.righe[0])
        if corrispondenza is None:
            raise ValueError("Intestazione journal esteso non valida")
        modalita = corrispondenza["modalita"]

        def punto_header(valore: str) -> mersenne_backend.io.json.PuntoRisposta:
            sequenza, tempo = valore.split("@", 1)
            if sequenza != "NULL" and int(sequenza) < 0:
                raise ValueError(
                    "La sequenza del punto non può essere negativa"
                )
            return _punto(
                None if sequenza == "NULL" else int(sequenza), _tempo(tempo)
            )

        punto_iniziale = (
            punto_header(corrispondenza["x"])
            if modalita == "incrementale" and corrispondenza["x"] is not None
            else None
        )
        if modalita == "incrementale" and punto_iniziale is None:
            raise ValueError("Un journal incrementale deve contenere X")
        chiave_sorteggio = int(corrispondenza["chiave"])
        if not 1 <= chiave_sorteggio <= _CHIAVE_SORTEGGIO_MASSIMA:
            raise ValueError("Chiave di sorteggio fuori intervallo")
        if (
            modalita == "incrementale"
            and punto_iniziale is not None
            and punto_iniziale.sequenza is None
        ):
            raise ValueError("X deve avere una sequenza esplicita")
        if modalita == "completo" and corrispondenza["x"] is not None:
            raise ValueError("Un journal completo non può contenere X")
        punto_finale = punto_header(corrispondenza["y"])
        self._imposta_origine(punto_finale.tempo)
        if modalita == "incrementale":
            punto_iniziale = typing.cast(
                "mersenne_backend.io.json.PuntoRisposta", punto_iniziale
            )
            if punto_finale.sequenza is None:
                raise ValueError("Y deve avere una sequenza esplicita")
            if (
                mersenne_backend.io.json._confronta_punti(
                    punto_iniziale, punto_finale
                )
                > 0
            ):
                raise ValueError("Il punto iniziale non può seguire Y")
            eventi: list[RigaJournal] = []
            protocolli: set[int] = set()
            famiglie_protocollo: dict[int, str] = {}
            ultimo_protocollo: int | None = None
            ultimo_punto_evento: (
                mersenne_backend.io.json.PuntoRisposta | None
            ) = None
            ultimo_evento_persistente = False
            ultimo_tempo_registrazione: dt.timedelta | None = None
            punti_virtuali: set[tuple[int, dt.timedelta]] = set()
            avviata_locale = punto_iniziale.tempo is not None
            sospensione_locale: bool | None = (
                False if not avviata_locale else None
            )
            tempo_sospensione_locale: dt.timedelta | None = None
            terminata_locale = False
            identita_protocollo: dict[int, set[tuple[str, ...]]] = {}
            teste_identita: dict[tuple[str, ...], int] = {}
            identita_eliminate: set[tuple[str, ...]] = set()
            famiglie_predecessori_sconosciuti: dict[int, str] = {}
            squadra_per_jolly: dict[str, int | None] = {}
            origine_per_protocollo: dict[str, str] = {}
            for riga in self.righe[1:-1]:
                evento = _valida_riga_incrementale(riga)
                famiglia_attesa = _famiglia_riga_incrementale(evento.codice)
                if famiglia_attesa is not None:
                    for predecessore in _predecessori_riga_incrementale(evento):
                        if predecessore.startswith("PROT:"):
                            protocollo_predecessore = _protocollo(predecessore)
                            famiglia_predecessore = famiglie_protocollo.get(
                                protocollo_predecessore
                            )
                            if (
                                famiglia_predecessore is not None
                                and famiglia_predecessore != famiglia_attesa
                            ):
                                raise ValueError(
                                    "Il predecessore incrementale ha un tipo "
                                    "incompatibile"
                                )
                for (
                    predecessore,
                    identita,
                ) in _predecessori_con_identita_incrementali(evento):
                    if predecessore.startswith("DEF:"):
                        if (
                            identita is not None
                            and predecessore[4:] != identita[-1]
                        ):
                            raise ValueError(
                                "Il predecessore strutturale ha "
                                "un'identità incompatibile"
                            )
                        if identita is not None:
                            if identita in identita_eliminate:
                                raise ValueError(
                                    "Il predecessore strutturale appartiene "
                                    "a una catena eliminata"
                                )
                            if identita in teste_identita:
                                raise ValueError(
                                    "Il predecessore strutturale non è più "
                                    "testa della catena"
                                )
                        continue
                    protocollo_predecessore = _protocollo(predecessore)
                    identita_predecessore = identita_protocollo.get(
                        protocollo_predecessore
                    )
                    if identita_predecessore is None:
                        famiglia_predecessore = None
                        if identita is not None:
                            famiglia_predecessore = identita[0]
                        elif famiglia_attesa in {"consegna", "jolly", "bonus"}:
                            famiglia_predecessore = famiglia_attesa
                        if famiglia_predecessore is not None:
                            famiglia_nota = (
                                famiglie_predecessori_sconosciuti.get(
                                    protocollo_predecessore
                                )
                            )
                            if (
                                famiglia_nota is not None
                                and famiglia_nota != famiglia_predecessore
                            ):
                                raise ValueError(
                                    "Il predecessore incrementale ha un tipo "
                                    "incompatibile"
                                )
                            famiglie_predecessori_sconosciuti[
                                protocollo_predecessore
                            ] = famiglia_predecessore
                        identita_simbolica = identita
                        if identita_simbolica is None and famiglia_attesa in {
                            "consegna",
                            "jolly",
                            "bonus",
                        }:
                            identita_simbolica = (famiglia_attesa, predecessore)
                        if identita_simbolica is not None:
                            if identita_simbolica in identita_eliminate:
                                raise ValueError(
                                    "Il predecessore incrementale appartiene "
                                    "a una catena eliminata"
                                )
                            testa = teste_identita.get(identita_simbolica)
                            if (
                                testa is not None
                                and testa != protocollo_predecessore
                            ):
                                raise ValueError(
                                    "Il predecessore incrementale non è più "
                                    "testa della catena"
                                )
                        continue
                    identita_verificata = identita
                    if identita_verificata is None:
                        identita_verificata = next(iter(identita_predecessore))
                    if identita_verificata not in identita_predecessore:
                        raise ValueError(
                            "Il predecessore strutturale ha "
                            "un'identità incompatibile"
                        )
                    if identita_verificata in identita_eliminate:
                        raise ValueError(
                            "Il predecessore incrementale appartiene "
                            "a una catena eliminata"
                        )
                    if (
                        teste_identita.get(identita_verificata)
                        != protocollo_predecessore
                    ):
                        raise ValueError(
                            "Il predecessore incrementale non è più "
                            "testa della catena"
                        )
                sequenza_evento = (
                    evento.protocollo
                    or ultimo_protocollo
                    or punto_iniziale.sequenza
                    or 0
                )
                punto_evento = _punto(sequenza_evento, evento.tempo)
                if ultimo_punto_evento is not None:
                    confronto_precedente = (
                        mersenne_backend.io.json._confronta_punti(
                            punto_evento, ultimo_punto_evento
                        )
                    )
                    if confronto_precedente < 0 or (
                        confronto_precedente == 0
                        and evento.protocollo is None
                        and ultimo_evento_persistente
                    ):
                        raise ValueError(
                            "Gli eventi incrementali non sono ordinati"
                        )
                if (
                    mersenne_backend.io.json._confronta_punti(
                        punto_evento, punto_iniziale
                    )
                    <= 0
                ):
                    raise ValueError("L'evento incrementale non supera X")
                if (
                    mersenne_backend.io.json._confronta_punti(
                        punto_evento, punto_finale
                    )
                    > 0
                ):
                    raise ValueError("L'evento incrementale supera Y")
                if evento.tempo is None:
                    if ultimo_tempo_registrazione is not None:
                        raise ValueError(
                            "Un evento pre-avvio non può seguire "
                            "un evento temporizzato"
                        )
                    if punto_iniziale.tempo is not None:
                        raise ValueError(
                            "Un evento pre-avvio non è compatibile con X"
                        )
                    if evento.codice in {
                        "110",
                        "111",
                        "112",
                        "120",
                        "122",
                        "123",
                        "130",
                        "131",
                        "132",
                        "200",
                        "201",
                        "202",
                    }:
                        if punto_finale.tempo is not None:
                            raise ValueError(
                                "Un evento senza tempo non è compatibile con Y"
                            )
                        raise ValueError(
                            "L'evento operativo pre-avvio non è rappresentabile"
                        )
                else:
                    if punto_finale.tempo is None:
                        raise ValueError(
                            "Un evento temporizzato non è compatibile con "
                            "un punto finale pre-avvio"
                        )
                    if not avviata_locale and evento.codice not in {
                        "121",
                        "200",
                        "210",
                    }:
                        raise ValueError(
                            "L'evento temporizzato richiede un avvio "
                            "rappresentato"
                        )
                    if (
                        punto_iniziale.tempo is not None
                        and evento.tempo < punto_iniziale.tempo
                    ):
                        raise ValueError(
                            "L'evento incrementale precede temporalmente X"
                        )
                    if (
                        punto_finale.tempo is not None
                        and evento.tempo > punto_finale.tempo
                    ):
                        raise ValueError(
                            "L'evento incrementale supera temporalmente Y"
                        )
                    if sospensione_locale is True and evento.codice != "202":
                        if (
                            tempo_sospensione_locale is None
                            or evento.tempo != tempo_sospensione_locale
                        ):
                            raise ValueError(
                                "L'evento incrementale supera il tempo "
                                "congelato della sospensione"
                            )
                    if (
                        ultimo_tempo_registrazione is not None
                        and evento.tempo < ultimo_tempo_registrazione
                    ):
                        raise ValueError(
                            "Gli eventi incrementali non sono ordinati "
                            "temporalmente"
                        )
                    ultimo_tempo_registrazione = evento.tempo
                    if evento.codice == "200" and (
                        evento.tempo != dt.timedelta(0)
                    ):
                        raise ValueError(
                            "L'avvio della gara deve avere tempo zero"
                        )
                if evento.codice == "200":
                    if avviata_locale:
                        raise ValueError("La gara ha già un avvio")
                    avviata_locale = True
                elif evento.codice == "201":
                    if sospensione_locale is True:
                        raise ValueError("Sospensione incrementale non valida")
                    sospensione_locale = True
                    tempo_sospensione_locale = evento.tempo
                elif evento.codice == "202":
                    if sospensione_locale is False:
                        raise ValueError(
                            "Ripresa incrementale senza sospensione"
                        )
                    if (
                        sospensione_locale is None
                        and punto_iniziale.tempo is not None
                        and evento.tempo != punto_iniziale.tempo
                    ):
                        raise ValueError(
                            "La ripresa della base deve coincidere con il "
                            "tempo di X"
                        )
                    if (
                        sospensione_locale is True
                        and evento.tempo != tempo_sospensione_locale
                    ):
                        raise ValueError(
                            "La ripresa incrementale non coincide con il "
                            "tempo congelato"
                        )
                    sospensione_locale = False
                    tempo_sospensione_locale = None
                elif evento.codice == "210":
                    if terminata_locale:
                        raise ValueError("La gara ha già un termine")
                    terminata_locale = True
                if evento.protocollo is None:
                    punto_virtuale = (
                        sequenza_evento,
                        typing.cast("dt.timedelta", evento.tempo),
                    )
                    if punto_virtuale in punti_virtuali:
                        raise ValueError("Aggiornamento virtuale duplicato")
                    punti_virtuali.add(punto_virtuale)
                if evento.protocollo is not None:
                    if evento.protocollo in protocolli:
                        raise ValueError("Protocollo duplicato nel journal")
                    protocolli.add(evento.protocollo)
                    ultimo_protocollo = evento.protocollo
                    famiglia = _famiglia_riga_incrementale(evento.codice)
                    if famiglia is not None:
                        famiglie_protocollo[evento.protocollo] = famiglia
                    if evento.codice in {"120", "122", "123"}:
                        parti = evento.corpo.split()
                        if evento.codice == "120":
                            riferimento = f"PROT:{evento.protocollo}"
                            squadra = int(parti[0])
                        else:
                            predecessore = parti[0]
                            riferimento = origine_per_protocollo.get(
                                predecessore, predecessore
                            )
                            squadra = (
                                None
                                if evento.codice == "123"
                                else int(parti[2])
                            )
                        jolly_precedenti = squadra_per_jolly.items()
                        if squadra is not None and any(
                            altra_squadra == squadra
                            for altro, altra_squadra in jolly_precedenti
                            if (
                                altro != riferimento
                                and altra_squadra is not None
                            )
                        ):
                            raise ValueError(
                                "Una squadra non può avere più di un jolly "
                                "effettivo"
                            )
                        squadra_per_jolly[riferimento] = squadra
                        origine_per_protocollo[f"PROT:{evento.protocollo}"] = (
                            riferimento
                        )
                    identita = set(_identita_righe_incrementali(evento))
                    if not identita and evento.codice in {
                        "111",
                        "112",
                        "122",
                        "123",
                        "131",
                        "132",
                    }:
                        predecessori = _predecessori_riga_incrementale(evento)
                        if predecessori and predecessori[0].startswith("PROT:"):
                            predecessore = predecessori[0]
                            protocollo_predecessore = _protocollo(predecessore)
                            identita.update(
                                identita_protocollo.get(
                                    protocollo_predecessore,
                                    {(famiglia or "operazione", predecessore)},
                                )
                            )
                    identita_protocollo[evento.protocollo] = identita
                    eliminazione = evento.codice in {
                        "112",
                        "123",
                        "132",
                        "034",
                        "037",
                    }
                    for identita_evento in identita:
                        if eliminazione:
                            identita_eliminate.add(identita_evento)
                        else:
                            teste_identita[identita_evento] = evento.protocollo
                eventi.append(evento)
                ultimo_punto_evento = punto_evento
                ultimo_evento_persistente = evento.protocollo is not None
            if punto_finale.tempo is None:
                if avviata_locale:
                    raise ValueError(
                        "Y pre-avvio non è compatibile con una gara avviata"
                    )
            elif not avviata_locale:
                raise ValueError(
                    "Y temporizzato richiede un avvio rappresentato"
                )
            if sospensione_locale is True and (
                tempo_sospensione_locale is None
                or punto_finale.tempo != tempo_sospensione_locale
            ):
                raise ValueError(
                    "Y non coincide con il tempo congelato della sospensione"
                )
            if (
                punto_iniziale.sequenza is not None
                and punto_finale.sequenza is not None
            ):
                attesi = set(
                    range(
                        punto_iniziale.sequenza + 1, punto_finale.sequenza + 1
                    )
                )
                if protocolli != attesi:
                    raise ValueError(
                        "I protocolli incrementali non coprono "
                        "esattamente l'intervallo"
                    )
            return AnalisiJournalIncrementale(
                chiave_sorteggio,
                punto_iniziale,
                punto_finale,
                tuple(self.righe),
                tuple(eventi),
            )

        indice = 1
        if indice >= len(self.righe) or not self.righe[indice].startswith(
            "--- 002 "
        ):
            raise ValueError("Manca la configurazione originaria 002")
        self._inizializza_configurazione(self.righe[indice])
        indice += 1
        if indice >= len(self.righe) or not self.righe[indice].startswith(
            "--- 011 "
        ):
            raise ValueError("Manca la lista bonus 011")
        parti = self.righe[indice][8:].split()
        if not parti or int(parti[0]) != len(parti) - 1:
            raise ValueError("Cardinalità 011 incoerente")
        self.bonus_ordine = [int(x) for x in parti[1:]]
        indice += 1
        if indice >= len(self.righe) or not self.righe[indice].startswith(
            "--- 012 "
        ):
            raise ValueError("Manca la lista superbonus 012")
        parti = self.righe[indice][8:].split()
        if not parti or int(parti[0]) != len(parti) - 1:
            raise ValueError("Cardinalità 012 incoerente")
        self.superbonus = [int(x) for x in parti[1:]]
        indice += 1
        if self.configurazione is None:
            raise ValueError("Manca la configurazione originaria")
        configurazione = self.configurazione.model_dump(mode="python")
        configurazione["bonus_punti_per_ordine_risposte_corrette"] = (
            self.bonus_ordine
        )
        configurazione["bonus_punti_per_soluzione_completa"] = self.superbonus
        self.configurazione = (
            mersenne_backend.io.json.ConfigurazioneGara.model_validate(
                configurazione
            )
        )
        self.snapshot_configurazione = self.configurazione.model_dump(
            mode="python"
        )
        configurazione_iniziale = self.configurazione
        while indice < len(self.righe) and (
            self.righe[indice].startswith("--- 004 ")
            or self.righe[indice].startswith("--- 005 ")
        ):
            self._parse_definizione(self.righe[indice])
            indice += 1
        self._verifica_cardinalita()
        while indice < len(self.righe) - 1:
            evento = _valida_riga_incrementale(self.righe[indice])
            if evento.codice == "101":
                self.virtuali.append(evento)
            else:
                self._parse_evento(self.righe[indice])
            indice += 1
        sequenza_finale = punto_finale.sequenza
        attesi = (
            set(range(1, sequenza_finale + 1))
            if sequenza_finale is not None
            else None
        )
        if attesi is None or self.protocolli != attesi:
            raise ValueError(
                "I protocolli del journal non coincidono con il punto finale"
            )
        if len(self.squadre) == 0 and len(self.problemi) == 0:
            pass
        gara = mersenne_backend.io.json.GaraIniziale.model_validate(
            {
                "riferimento": "gara:journal:1",
                "nome": self.nome_gara,
                "chiave_sorteggio": int(corrispondenza["chiave"]),
                "configurazione_iniziale": configurazione_iniziale,
            }
        )
        documento = mersenne_backend.io.json.DocumentoJsonSorgenteModello.model_validate(  # noqa: E501
            {
                "formato": "mersenne",
                "versione_formato": 1,
                "esportato_il": self.riferimento_temporale,
                "modalita": "completo",
                "punto_iniziale": None,
                "punto_finale": punto_finale,
                "gara": gara,
                "squadre": list(self.squadre.values()),
                "problemi": list(self.problemi.values()),
                "cronologia": [_cronologia(evento) for evento in self.eventi],
            }
        )
        return mersenne_backend.io.json.DocumentoJsonSorgente(
            documento, tuple(self.righe), tuple(self.virtuali)
        )

    def _parse_evento(self, riga: str) -> None:
        riga_101 = re.fullmatch(
            rf"(?P<tempo>{_TEMPO}) 101 aggiorna punteggio esercizi", riga
        )
        if riga_101 is not None:
            tempo = _tempo(riga_101["tempo"])
            if tempo is None:
                raise ValueError(
                    "Un aggiornamento 101 non può avere tempo nullo"
                )
            self.eventi.append(
                mersenne_backend.io.json.EventoAvanzamentoTempo.model_construct(
                    tipo="avanzamento_tempo",
                    persistente=False,
                    sequenza=None,
                    punto=_punto(max(self.protocolli, default=0), tempo),
                    punto_richiesto=_punto(
                        max(self.protocolli, default=0), tempo
                    ),
                    operazione="avanzamento_tempo",
                    tempo_gara=tempo,
                    periodo_incremento=1,
                )
            )
            return
        corrispondenza = re.match(
            rf"\A(?P<tempo>{_TEMPO}) (?P<codice>\d+) (?P<resto>.*)\Z", riga
        )
        if corrispondenza is None:
            raise ValueError("Riga evento non valida")
        tempo = _tempo(corrispondenza["tempo"])
        codice = corrispondenza["codice"]
        resto = corrispondenza["resto"]
        match_protocollo = re.search(r"\sPROT:(\d+)\Z", resto)
        if match_protocollo is None:
            raise ValueError("Evento esteso privo di protocollo")
        sequenza = int(match_protocollo[1])
        corpo = resto[: match_protocollo.start()]
        if codice in {"033", "036"}:
            if not corpo.endswith("|"):
                raise ValueError(
                    "Revisione multiaria priva del delimitatore finale"
                )
            corpo = corpo[:-1]
        if codice in {"200", "201", "202", "210", "121"}:
            self._registra(
                self._evento_stato(codice, sequenza, tempo), sequenza
            )
            return
        if codice in {"031", "041", "042"}:
            self._registra(
                self._evento_configurazione(codice, corpo, sequenza, tempo),
                sequenza,
            )
            return
        if codice in {"032", "033", "034", "035", "036", "037"}:
            self._registra(
                self._evento_strutturale(codice, corpo, sequenza, tempo),
                sequenza,
            )
            return
        if codice in {"110", "120", "130"}:
            self._registra(
                self._evento_operativo(
                    codice,
                    corpo.split(),
                    sequenza,
                    typing.cast("dt.timedelta", tempo),
                ),
                sequenza,
            )
            return
        if codice in {"111", "122", "131"}:
            self._registra(
                self._revisione_operativa(
                    codice, corpo, sequenza, typing.cast("dt.timedelta", tempo)
                ),
                sequenza,
            )
            return
        if codice in {"112", "123", "132"}:
            famiglia = {
                "112": "consegna",
                "123": "jolly",
                "132": "bonus-manuale",
            }[codice]
            pred = corpo.split()
            if len(pred) != 1:
                raise ValueError("Eliminazione operativa non valida")
            originario, precedente = self._origine_predecessore(pred[0])
            precedente_snapshot = self.snapshot_protocollo.get(
                _protocollo(pred[0])
            )
            if precedente_snapshot is None:
                precedente_snapshot = self.origini[originario][1]
            snapshot = copy.deepcopy(precedente_snapshot)
            snapshot["attiva"] = False
            if famiglia == "consegna":
                riferimento_problema = snapshot.get("problema")
                if isinstance(riferimento_problema, str):
                    numero_problema = int(
                        riferimento_problema.rsplit(":", 1)[1]
                    )
                    snapshot["corretta"] = snapshot.get(
                        "risposta_consegnata"
                    ) == self._risposta_problema(numero_problema)
            modello_cls = {
                "consegna": mersenne_backend.io.json.SnapshotConsegna,
                "jolly": mersenne_backend.io.json.SnapshotJolly,
                "bonus-manuale": mersenne_backend.io.json.SnapshotBonusManuale,
            }[famiglia]
            evento_cls = {
                "consegna": mersenne_backend.io.json.EventoRevisioneConsegna,
                "jolly": mersenne_backend.io.json.EventoRevisioneJolly,
                "bonus-manuale": (
                    mersenne_backend.io.json.EventoRevisioneBonusManuale
                ),
            }[famiglia]
            evento = evento_cls.model_construct(
                **self._evento_base(sequenza, tempo),
                tipo=f"eliminazione_{famiglia.replace('-', '_')}",
                riferimento=_riferimento(f"revisione-{famiglia}", sequenza),
                riferimento_evento_originale=originario,
                riferimento_revisione_precedente=precedente,
                creata_il=self._timestamp_evento(tempo),
                operazione="ELIMINAZIONE",
                campi_modificati={},
                snapshot=modello_cls.model_construct(**snapshot),
                tempo_gara=snapshot["tempo_gara"],
                **(
                    {"corretta": bool(snapshot.get("corretta", False))}
                    if famiglia == "consegna"
                    else {}
                ),
            )
            self.snapshot_protocollo[sequenza] = snapshot
            self.originario_protocollo[sequenza] = originario
            self._registra(evento, sequenza)
            return
        raise ValueError(
            f"Codice esteso non ancora gestito dal parser: {codice}"
        )


_LEGACY_CONFIGURAZIONE = re.compile(
    r"\A--- 002 "
    r"(?P<squadre>\d+(?:\+\d+)?(?::\d+)?) "
    r"(?P<problemi>\d+):(?P<valore>\d+) "
    r"(?P<blocco>\d+)(?:\.(?P<limite>\d+))?(?:;(?P<blocco_errati>\d+))? "
    r"(?P<durata>\d+)(?:-(?P<riduzione>\d+))?\Z"
)
_TEMPO_LEGACY = r"(?:\d+|\d{2}:\d{2}:\d{2}\.\d{3})"
_LEGACY_EVENTO = re.compile(
    rf"\A(?P<tempo>{_TEMPO_LEGACY}) (?P<codice>"
    r"101|110|120|121|130|200|201|202|210)"
    r"(?: (?P<resto>.*))?\Z"
)
_LEGACY_EVENTO_STORICO = re.compile(
    rf"\A(?P<tempo>{_TEMPO_LEGACY}) (?P<codice>"
    r"101|110|120|121|130|200|201|202|210|901)"
    r"(?: (?P<resto>.*))?\Z"
)


def _normalizza_riga_storica(riga: str) -> str | None:
    """Adatta una variante documentata del journal r25013 al parser comune."""
    if not riga or riga.startswith("#"):
        return None
    if riga.startswith("--- 002 ") and " -- squadre:" in riga:
        return riga.split(" -- squadre:", 1)[0]
    if riga.startswith("--- 011 ") or riga.startswith("--- 012 "):
        if " definizione dei " in riga:
            return riga.split(" definizione dei ", 1)[0]
    if riga.startswith("--- 005 ") and not riga.endswith(" (--)"):
        return f"{riga} (--)"
    if not re.match(r"\A(?:\d+|\d{2}:\d{2}:\d{2}\.\d{3}) ", riga):
        return riga
    tempo, codice, resto = riga.split(" ", 2)
    if codice == "101":
        if not re.fullmatch(
            r"aggiorna punteggio esercizi(?:, orologio: \d+)?", resto
        ):
            raise ValueError("Aggiornamento storico 101 non valido")
        return f"{tempo} 101 aggiorna punteggio esercizi"
    if codice == "110":
        esito_corretto = "giu" + "sto"
        esito_errato = "sbagli" + "ato"
        corrispondenza = re.fullmatch(
            r"(\d+) (\d+) ([01])(?: (PROT:\d+))? "
            rf"squadra (\d+), (?:quesito|Problema) (\d+): "
            rf"({esito_corretto}|{esito_errato}|corretta|errata)",
            resto,
        )
        if corrispondenza is None:
            corrispondenza_base = re.fullmatch(
                r"(\d+) (\d+) ([01])(?: (PROT:\d+))?", resto
            )
            if corrispondenza_base is None:
                raise ValueError("Consegna storica non valida")
            squadra, problema, esito, protocollo = corrispondenza_base.groups()
            suffisso = f" {protocollo}" if protocollo is not None else ""
            return f"{tempo} 110 {squadra} {problema} {esito}{suffisso}"
        (
            squadra,
            problema,
            esito,
            protocollo,
            squadra_descrizione,
            problema_descrizione,
            descrizione,
        ) = corrispondenza.groups()
        if (squadra, problema) != (squadra_descrizione, problema_descrizione):
            raise ValueError("Descrizione della consegna storica incoerente")
        esiti_corretti = {esito_corretto, "corretta"}
        esiti_errati = {esito_errato, "errata"}
        esiti_attesi = esiti_corretti if esito == "1" else esiti_errati
        if descrizione not in esiti_attesi:
            raise ValueError("Esito della consegna storica incoerente")
        suffisso = f" {protocollo}" if protocollo is not None else ""
        parola = "corretta" if esito == "1" else "errata"
        return (
            f"{tempo} 110 {squadra} {problema} {esito}{suffisso} "
            f"squadra {squadra}, Problema {problema}: {parola}"
        )
    if codice == "120":
        corrispondenza = re.fullmatch(
            r"(\d+) (\d+)(?: (PROT:\d+))?(?: "
            r"squadra (\d+) sceglie (?:Problema )?(\d+) come jolly)?",
            resto,
        )
        if corrispondenza is None:
            raise ValueError("Scelta jolly storica non valida")
        (
            squadra,
            problema,
            protocollo,
            squadra_descrizione,
            problema_descrizione,
        ) = corrispondenza.groups()
        if squadra_descrizione is not None and (squadra, problema) != (
            squadra_descrizione,
            problema_descrizione,
        ):
            raise ValueError("Descrizione del jolly storico incoerente")
        suffisso = f" {protocollo}" if protocollo is not None else ""
        return (
            f"{tempo} 120 {squadra} {problema}{suffisso} "
            f"squadra {squadra} sceglie Problema {problema} come jolly"
        )
    if codice == "130":
        corrispondenza = re.fullmatch(
            r"(\d+) (-?\d+)(?: (PROT:\d+))?(?: squadra (\d+) bonus "
            r"(manuale|-?\d+)(?: motivazione: .*)?)?",
            resto,
        )
        if corrispondenza is None:
            raise ValueError("Bonus manuale storico non valido")
        squadra, punti, protocollo, squadra_descrizione, punti_descrizione = (
            corrispondenza.groups()
        )
        if squadra_descrizione is not None and squadra != squadra_descrizione:
            raise ValueError("Descrizione del bonus storico incoerente")
        if (
            punti_descrizione is not None
            and punti_descrizione != "manuale"
            and punti != punti_descrizione
        ):
            raise ValueError("Punti del bonus storico incoerenti")
        suffisso = f" {protocollo}" if protocollo is not None else ""
        return f"{tempo} 130 {squadra} {punti}{suffisso}"
    if codice == "121":
        if resto not in {"timeout jolly", "fine inserimenti jolly"}:
            raise ValueError("Chiusura jolly storica non valida")
        return f"{tempo} 121 fine inserimenti jolly"
    if codice == "210":
        if resto not in {"termine gara", "fine gara"}:
            raise ValueError("Termine storico non valido")
        return f"{tempo} 210 fine gara"
    if codice == "901":
        if (
            re.fullmatch(r"avanzamento estrapolato orologio: \d+", resto)
            is None
        ):
            raise ValueError("Aggiornamento storico 901 non valido")
        return f"{tempo} 901 aggiornamento timer secondario"
    return riga


def _righe_storiche(testo: str) -> tuple[list[str], tuple[str, ...]]:
    """Rimuove commenti e normalizza solo le varianti grammaticali storiche."""
    originali = tuple(testo.splitlines())
    righe = [
        normalizzata
        for riga in originali
        if (normalizzata := _normalizza_riga_storica(riga)) is not None
    ]
    return righe, originali


def _configurazione_legacy(
    riga: str,
) -> tuple[dict[str, object], tuple[int, int, int]]:
    """Parsa la configurazione compatta emessa dal legacy."""
    corrispondenza = _LEGACY_CONFIGURAZIONE.fullmatch(riga)
    if corrispondenza is None:
        raise ValueError("Configurazione legacy non valida")
    durata_minuti = int(corrispondenza["durata"])
    riduzione_minuti = int(corrispondenza["riduzione"] or 0)
    if riduzione_minuti > durata_minuti:
        raise ValueError("La riduzione legacy supera la durata")
    blocco_errati = int(corrispondenza["blocco_errati"] or 1)
    if blocco_errati != 1:
        raise ValueError("Il parametro storico k deve valere 1")
    configurazione: dict[str, object] = {
        "durata_secondi": durata_minuti * 60,
        "durata_crescita_secondi": (durata_minuti - riduzione_minuti) * 60,
        "durata_oscuramento_secondi": 0,
        "intervallo_incremento_punti_problema_secondi": 60,
        "incremento_punti_problema_per_intervallo": 1,
        "blocco_incremento_punti_problema_dopo_soluzioni_corrette": int(
            corrispondenza["blocco"]
        ),
        "incremento_punti_problema_per_risposta_errata": 2,
        (
            "blocco_incremento_punti_problema_per_risposta_errata_"
            "dopo_soluzioni_corrette"
        ): blocco_errati,
        "max_risposte_errate_per_squadra_per_incremento_punti_problema": (
            int(corrispondenza["limite"] or 1)
        ),
        "penalita_punti_squadra_per_risposta_errata": 10,
        "bonus_punti_per_ordine_risposte_corrette": [],
        "bonus_punti_per_soluzione_completa": [],
        "criteri_spareggio": ["punteggio_jolly", "punteggi_problemi"],
        "punti_iniziali_squadra": (
            int(corrispondenza["squadre"].split(":")[1])
            if ":" in corrispondenza["squadre"]
            else None
        ),
        "moltiplicatore_jolly": 2,
        "criterio_assegnazione_premi": None,
    }
    prefisso_squadre = corrispondenza["squadre"].split(":")[0]
    parti_squadre = prefisso_squadre.split("+")
    dichiarate = (
        int(parti_squadre[0]),
        int(parti_squadre[1]) if len(parti_squadre) == 2 else 0,
        int(corrispondenza["problemi"]),
    )
    return configurazione, dichiarate


def _lista_legacy(riga: str, codice: str) -> list[int]:
    """Parsa una lista numerica 011 o 012 con cardinalità esplicita."""
    corrispondenza = re.fullmatch(rf"--- {codice} (?P<corpo>.*)", riga)
    if corrispondenza is None:
        raise ValueError(f"Riga {codice} legacy non valida")
    parti = corrispondenza["corpo"].split()
    if not parti or not _intero(parti[0]):
        raise ValueError(f"Cardinalità della riga {codice} non valida")
    quantita = int(parti[0])
    valori = [int(valore) for valore in parti[1:]]
    if quantita < 0 or len(valori) != quantita:
        raise ValueError(f"Cardinalità della riga {codice} incoerente")
    return valori


def _definizione_legacy(
    riga: str, chiave_sorteggio: int
) -> tuple[str, dict[str, object]]:
    """Parsa una definizione 004 o 005 senza alterare il nome."""
    problema = re.fullmatch(r"--- 004 (\d+) (\d+) (\d+) (.*)", riga)
    if problema is not None:
        numero = int(problema[1])
        nome = problema[4]
        if not nome:
            raise ValueError("Nome del problema legacy vuoto")
        if problema[3] != "0000":
            raise ValueError(
                "La risposta ufficiale legacy deve essere il placeholder 0000"
            )
        return "problema", {
            "riferimento": _origine("problema", numero),
            "num": numero,
            "nome": nome,
            "risposta_corretta": int(problema[3]),
            "valore_iniziale": int(problema[2]),
            "sequenza_creazione": 0,
            "tempo_creazione": None,
        }
    squadra = re.fullmatch(r"--- 005 (\d+) ([01]) (.*)", riga)
    suffisso = " (--)"
    if squadra is None or not squadra[3].endswith(suffisso):
        raise ValueError("Definizione di squadra legacy non valida")
    nome = squadra[3][: -len(suffisso)]
    if not nome:
        raise ValueError("Nome della squadra legacy vuoto")
    numero = int(squadra[1])
    return "squadra", {
        "riferimento": _origine("squadra", numero),
        "chiave_sorteggio": chiave_sorteggio,
        "num": numero,
        "nome": nome,
        "ospite": squadra[2] == "1",
        "sequenza_creazione": 0,
        "tempo_creazione": None,
    }


def _protocollo_legacy(valore: str) -> int | None:
    """Restituisce un protocollo legacy opzionale."""
    if not valore.startswith("PROT:"):
        return None
    numero = valore[5:]
    if not numero.isdigit() or int(numero) < 1:
        raise ValueError("Protocollo legacy non valido")
    return int(numero)


def _tempo_legacy(valore: str, modalita_temporale: str) -> dt.timedelta:
    """Parsa un timestamp mersenne o un timestamp storico in secondi."""
    if modalita_temporale not in {"mersenne", "storica"}:
        raise ValueError("Modalità temporale legacy non supportata")
    if modalita_temporale == "storica" and valore.isdigit():
        return dt.timedelta(seconds=int(valore))
    tempo = _tempo(valore)
    if tempo is None:
        raise ValueError("Il legacy non rappresenta eventi senza tempo")
    if modalita_temporale == "storica":
        return dt.timedelta(seconds=int(tempo.total_seconds()))
    return tempo


def _evento_legacy(
    riga: str, modalita_temporale: str = "mersenne"
) -> EventoJournalLegacy:
    """Parsa una riga evento della grammatica legacy emessa."""
    regex = (
        _LEGACY_EVENTO_STORICO
        if modalita_temporale == "storica"
        else _LEGACY_EVENTO
    )
    corrispondenza = regex.fullmatch(riga)
    if corrispondenza is None:
        raise ValueError("Evento legacy non valido")
    tempo = _tempo_legacy(corrispondenza["tempo"], modalita_temporale)
    codice = corrispondenza["codice"]
    resto = corrispondenza["resto"] or ""
    testi_stato = {
        "121": "fine inserimenti jolly",
        "200": "inizio gara",
        "201": "sospensione gara",
        "202": "ripresa gara",
        "210": "fine gara",
    }
    if codice in testi_stato:
        if resto != testi_stato[codice]:
            raise ValueError("Testo dell'evento di stato legacy non valido")
        return EventoJournalLegacy(codice, tempo, testo=riga)
    if codice == "101":
        if resto != "aggiorna punteggio esercizi":
            raise ValueError("Testo dell'aggiornamento legacy non valido")
        return EventoJournalLegacy(codice, tempo, testo=riga)
    if codice == "901":
        if resto != "aggiornamento timer secondario":
            raise ValueError("Aggiornamento timer secondario non valido")
        return EventoJournalLegacy(codice, tempo, testo=riga)
    parti = resto.split()
    quantita = 3 if codice == "110" else 2
    if len(parti) < quantita or not all(_intero(x) for x in parti[:quantita]):
        raise ValueError("Payload operativo legacy non valido")
    squadra = int(parti[0])
    problema: int | None = None
    punti: int | None = None
    esito: int | None = None
    if codice == "110":
        problema = int(parti[1])
        esito = int(parti[2])
        if esito not in {0, 1}:
            raise ValueError("Esito della consegna legacy non valido")
    elif codice == "120":
        problema = int(parti[1])
    else:
        punti = int(parti[1])
    indice = quantita
    protocollo = None
    if indice < len(parti) and parti[indice].startswith("PROT:"):
        protocollo = _protocollo_legacy(parti[indice])
        indice += 1
    descrizione = " ".join(parti[indice:])
    attesa = {
        "110": f"squadra {squadra}, Problema {problema}: "
        f"{'corretta' if esito == 1 else 'errata'}",
        "120": f"squadra {squadra} sceglie Problema {problema} come jolly",
        "130": f"squadra {squadra} bonus manuale",
    }[codice]
    if descrizione and descrizione != attesa:
        raise ValueError("Descrizione dell'evento operativo legacy non valida")
    return EventoJournalLegacy(
        codice,
        tempo,
        squadra=squadra,
        problema=problema,
        punti=punti,
        esito=esito,
        protocollo=protocollo,
        testo=riga,
    )


def _normalizza_tempi_legacy(
    eventi: list[EventoJournalLegacy], modalita_temporale: str, strict: bool
) -> list[EventoJournalLegacy]:
    """Applica la modalità mersenne o l'offset storico al tempo di gara."""
    if modalita_temporale not in {"mersenne", "storica"}:
        raise ValueError("Modalità temporale legacy non supportata")
    if modalita_temporale == "mersenne":
        return eventi
    risultati: list[EventoJournalLegacy] = []
    offset = dt.timedelta()
    inizializzato = False
    ultimo_evento_strict = dt.timedelta()
    ultimo_tempo_disambiguato: dt.timedelta | None = dt.timedelta()
    ultimo_tempo_rappresentato: dt.timedelta | None = None
    occorrenze_stesso_tempo = 0
    famiglie_disambiguate = {"110", "120", "130"}
    stati_amministrativi = {"121", "200", "201", "202", "210"}
    for evento in eventi:
        if evento.codice == "101" and not inizializzato:
            offset = dt.timedelta(seconds=60) - evento.tempo
            inizializzato = True
        if strict and not inizializzato and evento.codice in {"110", "121"}:
            raise ValueError(
                "Il journal storico strict contiene operazioni prima "
                "del primo 101"
            )
        tempo = evento.tempo + offset if inizializzato else evento.tempo
        if strict and evento.codice in {"110", "121"}:
            if tempo < ultimo_evento_strict:
                raise ValueError("Gli eventi storici strict non sono ordinati")
        if evento.codice in famiglie_disambiguate:
            if tempo == ultimo_tempo_disambiguato:
                occorrenze_stesso_tempo += 1
                tempo += dt.timedelta(milliseconds=occorrenze_stesso_tempo)
            else:
                ultimo_tempo_disambiguato = evento.tempo + offset
                occorrenze_stesso_tempo = 0
            ultimo_evento_strict = evento.tempo + offset
        elif (
            tempo < (ultimo_tempo_rappresentato or tempo)
            and evento.codice in stati_amministrativi
            and tempo == ultimo_tempo_disambiguato
        ):
            tempo = typing.cast("dt.timedelta", ultimo_tempo_rappresentato)
        elif (
            ultimo_tempo_rappresentato is not None
            and tempo < ultimo_tempo_rappresentato
        ):
            raise ValueError(
                "La cronologia storica contiene una vera inversione temporale"
            )
        if (
            ultimo_tempo_rappresentato is None
            or tempo > ultimo_tempo_rappresentato
        ):
            ultimo_tempo_rappresentato = tempo
        risultati.append(
            dataclasses.replace(evento, tempo=tempo, timestamp=tempo)
        )
    return risultati


def _firma_documento_legacy(
    documento: mersenne_backend.io.json.DocumentoJsonBase,
) -> tuple[object, ...]:
    """Riduce un documento legacy all'equivalenza semantica rappresentabile."""
    squadre = tuple(
        sorted(
            (squadra.num, squadra.nome, squadra.ospite)
            for squadra in documento.squadre
        )
    )
    problemi = tuple(
        sorted(
            (
                problema.num,
                problema.nome,
                problema.valore_iniziale,
                problema.risposta_corretta,
            )
            for problema in documento.problemi
        )
    )
    configurazione = tuple(
        sorted(documento.gara.configurazione_iniziale.model_dump().items())
    )
    numeri_squadre = {
        squadra.riferimento: squadra.num for squadra in documento.squadre
    }
    numeri_problemi = {
        problema.riferimento: problema.num for problema in documento.problemi
    }
    eventi: list[tuple[object, ...]] = []
    for elemento in documento.cronologia:
        evento = elemento.evento
        if isinstance(evento, mersenne_backend.io.json.EventoAvanzamentoTempo):
            eventi.append(("101", evento.tempo_gara))
        elif isinstance(evento, mersenne_backend.io.json.EventoStato):
            eventi.append((evento.tipo, evento.tempo_gara))
        elif isinstance(evento, mersenne_backend.io.json.EventoConsegna):
            eventi.append(
                (
                    "110",
                    evento.tempo_gara,
                    numeri_squadre[evento.squadra],
                    numeri_problemi[evento.problema],
                    int(evento.corretta),
                )
            )
        elif isinstance(evento, mersenne_backend.io.json.EventoJolly):
            eventi.append(
                (
                    "120",
                    evento.tempo_gara,
                    numeri_squadre[evento.squadra],
                    numeri_problemi[evento.problema],
                )
            )
        elif isinstance(evento, mersenne_backend.io.json.EventoBonusManuale):
            eventi.append(
                (
                    "130",
                    evento.tempo_gara,
                    numeri_squadre[evento.squadra],
                    evento.punti,
                )
            )
    return (
        squadre,
        problemi,
        configurazione,
        (documento.punto_finale.sequenza, documento.punto_finale.tempo),
        tuple(eventi),
    )


def _firma_persistente_legacy(
    documento: mersenne_backend.io.json.DocumentoJsonBase,
) -> tuple[object, ...]:
    """Restituisce la firma legacy escludendo gli aggiornamenti virtuali."""
    firma = _firma_documento_legacy(documento)
    eventi_firma = typing.cast("tuple[tuple[object, ...], ...]", firma[4])
    eventi = tuple(evento for evento in eventi_firma if evento[0] != "101")
    return (*firma[:4], eventi)


def _firma_persistente_legacy_senza_punto_finale(
    documento: mersenne_backend.io.json.DocumentoJsonBase,
) -> tuple[object, ...]:
    """Restituisce la firma persistente senza il punto finale."""
    firma = _firma_persistente_legacy(documento)
    return (*firma[:3], firma[4])


def _perdita_punto_finale_storico_rappresentabile(
    analisi: AnalisiJournalLegacy,
    sorgente: mersenne_backend.io.json.DocumentoJsonBase,
    rigenerata: mersenne_backend.io.json.DocumentoJsonBase,
    documento_esportato: mersenne_backend.io.json.DocumentoJsonBase,
) -> bool:
    """Riconosce la sola perdita ammessa dei marcatori 101 oltre la crescita.

    Il punto finale ammissibile è l'ultimo istante effettivamente rappresentato
    dal documento JSON autorevole, non un qualunque punto precedente al punto
    storico. In questo modo i marcatori oltre la crescita possono spiegare la
    perdita della coda temporale storica, ma non una riduzione arbitraria del
    calendario nativo ancora rappresentabile.
    """
    if analisi.modalita_temporale != "storica":
        return False
    punto_sorgente = sorgente.punto_finale
    punto_rigenerato = rigenerata.punto_finale
    if (
        punto_sorgente.sequenza != punto_rigenerato.sequenza
        or punto_sorgente.tempo is None
        or punto_rigenerato.tempo is None
        or punto_sorgente.tempo <= punto_rigenerato.tempo
    ):
        return False
    crescita = dt.timedelta(
        seconds=int(
            sorgente.gara.configurazione_iniziale.durata_crescita_secondi
        )
    )
    if not any(
        evento.codice == "101" and evento.tempo > crescita
        for evento in analisi.eventi
    ):
        return False
    tempi_rappresentabili = [
        elemento.evento.punto.tempo
        for elemento in documento_esportato.cronologia
        if elemento.evento.punto.tempo is not None
    ]
    if not tempi_rappresentabili:
        return False
    if rigenerata.punto_finale.tempo != max(tempi_rappresentabili):
        return False
    return _firma_persistente_legacy_senza_punto_finale(
        sorgente
    ) == _firma_persistente_legacy_senza_punto_finale(rigenerata)


def _virtuali_documento_legacy(
    documento: mersenne_backend.io.json.DocumentoJsonBase,
) -> list[tuple[int | None, dt.timedelta]]:
    """Estrae i virtuali con la loro posizione persistente autorevole."""
    return [
        (evento.punto.sequenza, evento.tempo_gara)
        for elemento in documento.cronologia
        if isinstance(
            (evento := elemento.evento),
            mersenne_backend.io.json.EventoAvanzamentoTempo,
        )
    ]


def _virtuali_legacy_attesi(
    eventi: list[EventoJournalLegacy],
    durata_crescita: dt.timedelta,
    intervallo: dt.timedelta,
    tempo_finale: dt.timedelta | None,
) -> list[tuple[int, dt.timedelta]]:
    """Calcola il calendario legacy della configurazione rappresentata."""
    attesi: list[tuple[int, dt.timedelta]] = []
    precedente_tempo: dt.timedelta | None = None
    precedente_sequenza = 0

    def aggiungi(
        inizio: dt.timedelta | None, fine: dt.timedelta | None, sequenza: int
    ) -> None:
        if inizio is None or fine is None or fine <= inizio:
            return
        limite = min(fine, durata_crescita)
        if limite <= inizio:
            return
        quantita = (
            mersenne_backend.dominio.tempo.calcola_numero_incrementi_temporali(
                inizio, limite, intervallo
            )
        )
        primo = inizio // intervallo + 1
        for offset in range(quantita):
            attesi.append((sequenza, (primo + offset) * intervallo))

    for evento in eventi:
        if evento.codice == "101":
            continue
        if evento.codice == "901":
            continue
        aggiungi(precedente_tempo, evento.tempo, precedente_sequenza)
        precedente_tempo = evento.tempo
        precedente_sequenza += 1
    aggiungi(precedente_tempo, tempo_finale, precedente_sequenza)
    return attesi


def _verifica_virtuali_legacy(
    eventi: list[EventoJournalLegacy],
    configurazione: mersenne_backend.io.json.ConfigurazioneGara,
    tempo_finale: dt.timedelta | None,
    modalita_temporale: str = "mersenne",
) -> None:
    """Verifica virtuali presenti, ordine, duplicati e calendario."""
    presenti: list[tuple[int, dt.timedelta]] = []
    sequenza = 0
    for evento in eventi:
        if evento.codice == "101":
            if not (
                modalita_temporale == "storica"
                and evento.tempo
                > dt.timedelta(seconds=configurazione.durata_crescita_secondi)
            ):
                presenti.append((sequenza, evento.tempo))
        elif evento.codice == "901":
            continue
        else:
            sequenza += 1
    attesi = _virtuali_legacy_attesi(
        eventi,
        dt.timedelta(seconds=configurazione.durata_crescita_secondi),
        dt.timedelta(
            seconds=configurazione.intervallo_incremento_punti_problema_secondi
        ),
        tempo_finale,
    )
    indice = 0
    for firma in presenti:
        try:
            indice = attesi.index(firma, indice) + 1
        except ValueError as errore:
            raise ValueError(
                "Aggiornamento virtuale legacy assente o fuori calendario"
            ) from errore


def analizza_journal_legacy_completo(
    testo: str,
    nome_gara: str = "Gara importata dal journal legacy",
    riferimento_temporale: dt.datetime | None = None,
    modalita_temporale: str = "mersenne",
    strict: bool = False,
) -> AnalisiJournalLegacy:
    """Parsa e normalizza un journal legacy completo senza persisterlo."""
    if modalita_temporale not in {"mersenne", "storica"}:
        raise ValueError("Modalità temporale legacy non supportata")
    if modalita_temporale == "storica":
        righe, righe_originali = _righe_storiche(testo)
    else:
        righe = testo.splitlines()
        righe_originali = tuple(righe)
    if not righe or righe[-1] != "--- 999 fine simulatore":
        raise ValueError("Il journal legacy deve terminare con 999")
    if righe[0] != "--- 001 inizializzazione simulatore":
        raise ValueError("Intestazione legacy non valida")
    if len(righe) < 5:
        raise ValueError("Journal legacy privo del setup obbligatorio")
    configurazione, cardinalita = _configurazione_legacy(righe[1])
    bonus_ordine = _lista_legacy(righe[2], "011")
    superbonus = _lista_legacy(righe[3], "012")
    configurazione["bonus_punti_per_ordine_risposte_corrette"] = bonus_ordine
    configurazione["bonus_punti_per_soluzione_completa"] = superbonus
    configurazione_model = (
        mersenne_backend.io.json.ConfigurazioneGara.model_validate(
            configurazione
        )
    )
    problemi: list[dict[str, object]] = []
    squadre: list[dict[str, object]] = []
    indice = 4
    while indice < len(righe) - 1 and (
        righe[indice].startswith("--- 004 ")
        or righe[indice].startswith("--- 005 ")
    ):
        famiglia, definizione = _definizione_legacy(
            righe[indice], len(squadre) + 1
        )
        destinazione = problemi if famiglia == "problema" else squadre
        numero = int(typing.cast("int", definizione["num"]))
        if any(
            typing.cast("int", elemento["num"]) == numero
            for elemento in destinazione
        ):
            raise ValueError("Definizione legacy duplicata")
        destinazione.append(definizione)
        indice += 1
    ufficiali, ospiti, problemi_attesi = cardinalita
    if sum(not bool(squadra["ospite"]) for squadra in squadre) != ufficiali:
        raise ValueError("La cardinalità delle squadre ufficiali non coincide")
    if sum(bool(squadra["ospite"]) for squadra in squadre) != ospiti:
        raise ValueError("La cardinalità delle squadre ospiti non coincide")
    if len(problemi) != problemi_attesi:
        raise ValueError("La cardinalità dei problemi non coincide")
    if [typing.cast("int", x["num"]) for x in problemi] != list(
        range(1, len(problemi) + 1)
    ):
        raise ValueError("La numerazione legacy dei problemi non è contigua")
    if [typing.cast("int", x["num"]) for x in squadre] != list(
        range(1, len(squadre) + 1)
    ):
        raise ValueError("La numerazione legacy delle squadre non è contigua")
    eventi_grezzi = [
        _evento_legacy(righe[indice_evento], modalita_temporale)
        for indice_evento in range(indice, len(righe) - 1)
    ]
    eventi = _normalizza_tempi_legacy(eventi_grezzi, modalita_temporale, strict)
    ultimo_tempo: dt.timedelta | None = None
    sospensione: dt.timedelta | None = None
    avviata = False
    terminata = False
    protocolli: set[int] = set()
    for evento in eventi:
        if evento.protocollo is not None:
            if evento.protocollo in protocolli:
                raise ValueError("Il protocollo legacy è duplicato")
            protocolli.add(evento.protocollo)
        if terminata:
            raise ValueError("Il journal legacy contiene eventi dopo TERMINE")
        if evento.codice == "901":
            continue
        if ultimo_tempo is not None and evento.tempo < ultimo_tempo:
            raise ValueError(
                "Gli eventi legacy non sono ordinati temporalmente"
            )
        ultimo_tempo = evento.tempo
        if evento.codice == "200":
            if avviata or evento.tempo != dt.timedelta():
                raise ValueError("L'avvio legacy non è valido")
            avviata = True
        elif evento.codice == "201":
            if not avviata or sospensione is not None:
                raise ValueError("La sospensione legacy non è valida")
            sospensione = evento.tempo
        elif evento.codice == "202":
            if sospensione is None or evento.tempo != sospensione:
                raise ValueError(
                    "La ripresa legacy non coincide col congelamento"
                )
            sospensione = None
        elif evento.codice == "210":
            terminata = True
        elif sospensione is not None:
            if evento.tempo != sospensione:
                raise ValueError("Un evento legacy supera il tempo congelato")
    riferimento = riferimento_temporale or dt.datetime.now(dt.UTC)
    tempo_finale = ultimo_tempo
    numero_riprese = sum(evento.codice == "202" for evento in eventi)
    origine = (
        riferimento
        - (tempo_finale or dt.timedelta())
        - dt.timedelta(microseconds=numero_riprese)
    )
    offset_sospensioni = 0
    cronologia: list[mersenne_backend.io.json.CronologiaSorgente] = []
    sequenza = 0
    ultimo_persistente = 0
    riferimenti_squadre = {
        typing.cast("int", squadra["num"]): str(squadra["riferimento"])
        for squadra in squadre
    }
    riferimenti_problemi = {
        typing.cast("int", problema["num"]): str(problema["riferimento"])
        for problema in problemi
    }
    intervallo = dt.timedelta(
        seconds=int(
            configurazione_model.intervallo_incremento_punti_problema_secondi
        )
    )
    for evento in eventi:
        tempo = evento.tempo
        if evento.codice == "901":
            continue
        if evento.codice == "202":
            offset_sospensioni += 1
        timestamp = (
            origine
            + (evento.timestamp or tempo)
            + dt.timedelta(microseconds=offset_sospensioni)
        )
        if evento.codice == "101":
            if modalita_temporale == "storica" and tempo > dt.timedelta(
                seconds=configurazione_model.durata_crescita_secondi
            ):
                continue
            periodo = mersenne_backend.dominio.tempo.calcola_numero_incrementi_temporali(  # noqa: E501
                dt.timedelta(), tempo, intervallo
            )
            if periodo < 1:
                raise ValueError("Aggiornamento virtuale legacy non valido")
            virtuale = (
                mersenne_backend.io.json.EventoAvanzamentoTempo.model_validate(
                    {
                        "tipo": "avanzamento_tempo",
                        "persistente": False,
                        "sequenza": None,
                        "punto": {
                            "sequenza": ultimo_persistente,
                            "tempo": tempo,
                        },
                        "punto_richiesto": {
                            "sequenza": ultimo_persistente,
                            "tempo": tempo,
                        },
                        "operazione": "avanzamento_tempo",
                        "tempo_gara": tempo,
                        "periodo_incremento": periodo,
                    }
                )
            )
            cronologia.append(_cronologia(virtuale))
            continue
        sequenza += 1
        punto = {"sequenza": sequenza, "tempo": tempo}
        base = {
            "persistente": True,
            "sequenza": sequenza,
            "punto": punto,
            "tempo_registrazione": tempo,
        }
        if evento.codice in {"121", "200", "201", "202", "210"}:
            tipo = {
                "121": "fine_inserimento_jolly",
                "200": "avvio",
                "201": "sospensione",
                "202": "ripresa",
                "210": "termine",
            }[evento.codice]
            stato = mersenne_backend.io.json.EventoStato.model_validate(
                {
                    **base,
                    "tipo": tipo,
                    "stato": tipo,
                    "avvenuto_il": timestamp,
                    "creato_il": timestamp,
                    "tempo_gara": tempo,
                }
            )
            cronologia.append(_cronologia(stato))
            ultimo_persistente = sequenza
            continue
        squadra_numero = typing.cast("int", evento.squadra)
        if squadra_numero not in riferimenti_squadre:
            raise ValueError("L'evento legacy indica una squadra inesistente")
        problema_numero = typing.cast("int", evento.problema)
        if (
            evento.codice in {"110", "120"}
            and problema_numero not in riferimenti_problemi
        ):
            raise ValueError("L'evento legacy indica un problema inesistente")
        riferimento_evento = f"legacy:{evento.codice}:{sequenza}"
        if evento.codice == "110":
            sorgente = mersenne_backend.io.json.EventoConsegna.model_validate(
                {
                    **base,
                    "tipo": "consegna",
                    "riferimento": riferimento_evento,
                    "squadra": riferimenti_squadre[squadra_numero],
                    "problema": riferimenti_problemi[problema_numero],
                    "risposta_consegnata": 1 - typing.cast("int", evento.esito),
                    "tempo_gara": tempo,
                    "corretta": evento.esito == 1,
                    "consegnata_il": timestamp,
                }
            )
        elif evento.codice == "120":
            sorgente = mersenne_backend.io.json.EventoJolly.model_validate(
                {
                    **base,
                    "tipo": "jolly",
                    "riferimento": riferimento_evento,
                    "riferimento_evento_originale": riferimento_evento,
                    "squadra": riferimenti_squadre[squadra_numero],
                    "problema": riferimenti_problemi[problema_numero],
                    "tempo_gara": tempo,
                    "creato_il": timestamp,
                }
            )
        else:
            sorgente = (
                mersenne_backend.io.json.EventoBonusManuale.model_validate(
                    {
                        **base,
                        "tipo": "bonus_manuale",
                        "riferimento": riferimento_evento,
                        "riferimento_evento_originale": riferimento_evento,
                        "squadra": riferimenti_squadre[squadra_numero],
                        "punti": evento.punti,
                        "tempo_gara": tempo,
                        "creato_il": timestamp,
                    }
                )
            )
        cronologia.append(_cronologia(sorgente))
        ultimo_persistente = sequenza
    _verifica_virtuali_legacy(
        eventi, configurazione_model, ultimo_tempo, modalita_temporale
    )
    punto_finale = _punto(sequenza, tempo_finale)
    gara = mersenne_backend.io.json.GaraIniziale.model_validate(
        {
            "riferimento": "gara:legacy:1",
            "nome": nome_gara,
            "chiave_sorteggio": 1,
            "configurazione_iniziale": configurazione_model.model_dump(
                mode="python"
            ),
        }
    )
    documento = (
        mersenne_backend.io.json.DocumentoJsonSorgenteModello.model_validate(
            {
                "formato": "mersenne",
                "versione_formato": 1,
                "esportato_il": riferimento,
                "modalita": "completo",
                "punto_iniziale": None,
                "punto_finale": punto_finale,
                "gara": gara,
                "squadre": [
                    mersenne_backend.io.json.SquadraIniziale.model_validate(
                        squadra
                    )
                    for squadra in squadre
                ],
                "problemi": [
                    mersenne_backend.io.json.ProblemaIniziale.model_validate(
                        problema
                    )
                    for problema in problemi
                ],
                "cronologia": cronologia,
            }
        )
    )
    sorgente = mersenne_backend.io.json.DocumentoJsonSorgente(
        documento, righe_originali
    )
    return AnalisiJournalLegacy(
        sorgente, modalita_temporale, strict, tuple(eventi)
    )


async def importa_journal_legacy_completo(
    testo: str,
    utente_id: int,
    nome_gara: str = "Gara importata dal journal legacy",
    modalita_temporale: str = "mersenne",
    strict: bool = False,
) -> object:
    """Importa atomicamente un journal legacy completo."""
    analisi = analizza_journal_legacy_completo(
        testo, nome_gara, modalita_temporale=modalita_temporale, strict=strict
    )

    async def verifica_journal(
        gara: mersenne_backend.persistenza.gara.Gara,
        documento_esportato: (
            mersenne_backend.io.json.DocumentoJsonSorgenteModello
        ),
    ) -> None:
        riesportato = await mersenne_backend.io.esportazione_journal._esporta_journal_legacy_da_documento(  # noqa: E501
            gara.id, documento_esportato.model_dump(mode="json")
        )
        riesportata = analizza_journal_legacy_completo(
            riesportato,
            nome_gara,
            riferimento_temporale=documento_esportato.esportato_il,
            modalita_temporale="mersenne",
        )
        sorgente = analisi.documento.documento
        rigenerata = riesportata.documento.documento
        firme_uguali = _firma_persistente_legacy(
            sorgente
        ) == _firma_persistente_legacy(rigenerata)
        perdita_punto_ammessa = (
            not firme_uguali
            and _perdita_punto_finale_storico_rappresentabile(
                analisi, sorgente, rigenerata, documento_esportato
            )
        )
        if not firme_uguali and not perdita_punto_ammessa:
            raise ValueError(
                "Il round-trip legacy modifica dati rappresentabili"
            )
        virtuali_sorgente = _virtuali_documento_legacy(sorgente)
        virtuali_rigenerati = _virtuali_documento_legacy(rigenerata)
        indice = 0
        for firma in virtuali_sorgente:
            try:
                indice = virtuali_rigenerati.index(firma, indice) + 1
            except ValueError as errore:
                raise ValueError(
                    "Il round-trip legacy perde o sposta un virtuale"
                ) from errore
        virtuali_autorevoli = _virtuali_documento_legacy(documento_esportato)
        if virtuali_rigenerati != virtuali_autorevoli:
            raise ValueError(
                "Il round-trip legacy non conserva il calendario virtuale "
                "completo"
            )

    return await mersenne_backend.io.importazione_json.importa_json_completo(
        analisi.documento,
        utente_id,
        verifica_viste=False,
        verifica_in_transazione_sorgente=verifica_journal,
    )


def analizza_journal_legacy(
    testo: str,
    nome_gara: str = "Gara importata dal journal legacy",
    riferimento_temporale: dt.datetime | None = None,
    modalita_temporale: str = "mersenne",
    strict: bool = False,
) -> AnalisiJournalLegacy:
    """Alias esplicito per il parser legacy completo."""
    return analizza_journal_legacy_completo(
        testo, nome_gara, riferimento_temporale, modalita_temporale, strict
    )


async def importa_journal_legacy(
    testo: str,
    utente_id: int,
    nome_gara: str = "Gara importata dal journal legacy",
    modalita_temporale: str = "mersenne",
    strict: bool = False,
) -> object:
    """Alias esplicito per l'importatore legacy completo."""
    return await importa_journal_legacy_completo(
        testo, utente_id, nome_gara, modalita_temporale, strict
    )


def analizza_journal_esteso(
    testo: str,
    nome_gara: str = "Gara importata dal journal",
    riferimento_temporale: dt.datetime | None = None,
) -> (
    mersenne_backend.io.json.DocumentoJsonSorgente | AnalisiJournalIncrementale
):
    """Analizza un journal esteso completo senza persistere dati."""
    if not isinstance(testo, str):
        raise TypeError("Il journal deve essere testuale")
    righe = testo.splitlines()
    if any(not riga for riga in righe):
        raise ValueError("Il journal non può contenere righe vuote")
    return _Parser(righe, nome_gara, riferimento_temporale).parse()


def _firme_righe_journal(
    righe: tuple[str, ...], nome_gara: str
) -> tuple[list[str], list[tuple[int, dt.timedelta]]]:
    """Estrae righe persistenti e posizioni dei virtuali del journal."""
    analisi = analizza_journal_esteso("\n".join(righe), nome_gara)
    if not isinstance(analisi, mersenne_backend.io.json.DocumentoJsonSorgente):
        raise ValueError("Il round-trip richiede un journal completo")
    persistenti: list[str] = []
    virtuali: list[tuple[int, dt.timedelta]] = []
    posizione = 0
    for riga in righe[1:-1]:
        if riga.startswith("--- "):
            persistenti.append(riga)
            continue
        evento = _scomponi_riga_evento(riga)
        if evento.codice == "101":
            virtuali.append(
                (posizione, typing.cast("dt.timedelta", evento.tempo))
            )
        else:
            persistenti.append(riga)
            posizione += 1
    return persistenti, virtuali


def _verifica_roundtrip_journal(
    sorgente: mersenne_backend.io.json.DocumentoJsonSorgente,
    riesportato: str,
    nome_gara: str,
    documento_esportato: mersenne_backend.io.json.DocumentoJsonBase,
) -> None:
    """Verifica il frammento rappresentato dal journal nella transazione."""
    persistenti_sorgente, virtuali_sorgente = _firme_righe_journal(
        sorgente.righe_journal, nome_gara
    )
    righe_riesportate = tuple(riesportato.splitlines())
    if (
        not righe_riesportate
        or righe_riesportate[0] != (sorgente.righe_journal[0])
    ):
        raise ValueError("Il round-trip journal modifica l'intestazione")
    if righe_riesportate[-1] != sorgente.righe_journal[-1]:
        raise ValueError("Il round-trip journal modifica la chiusura")
    persistenti_riesportate, virtuali_riesportate = _firme_righe_journal(
        righe_riesportate, nome_gara
    )
    if persistenti_sorgente != persistenti_riesportate:
        raise ValueError(
            "Il round-trip journal modifica la cronologia persistente"
        )
    indice_virtuale = 0
    for firma in virtuali_sorgente:
        try:
            indice_trovato = virtuali_riesportate.index(firma, indice_virtuale)
        except ValueError as errore:
            raise ValueError(
                "Il round-trip journal perde o sposta un aggiornamento virtuale"
            ) from errore
        indice_virtuale = indice_trovato + 1
    virtuali_autorevoli: list[tuple[int | None, dt.timedelta]] = []
    for elemento in documento_esportato.cronologia:
        evento = elemento.evento
        if not isinstance(
            evento, mersenne_backend.io.json.EventoAvanzamentoTempo
        ):
            continue
        if evento.periodo_incremento < 1:
            raise ValueError("Il periodo virtuale riesportato non è valido")
        if evento.tempo_gara != evento.punto.tempo:
            raise ValueError("Il virtuale riesportato ha un tempo incoerente")
        virtuali_autorevoli.append((evento.punto.sequenza, evento.tempo_gara))
    for posizione, tempo in virtuali_sorgente:
        firma = (posizione, tempo)
        if firma not in virtuali_autorevoli:
            raise ValueError(
                "Il virtuale del journal non coincide con il calendario"
            )
    if virtuali_riesportate != virtuali_autorevoli:
        raise ValueError(
            "Il round-trip journal non conserva il calendario virtuale completo"
        )


async def importa_journal_esteso_completo(
    testo: str, utente_id: int, nome_gara: str = "Gara importata dal journal"
) -> object:
    """Importa un journal esteso completo in una nuova gara."""
    documento = analizza_journal_esteso(testo, nome_gara)
    if not isinstance(
        documento, mersenne_backend.io.json.DocumentoJsonSorgente
    ):
        raise ValueError("L'importatore completo richiede un journal completo")

    async def verifica_journal(
        gara: mersenne_backend.persistenza.gara.Gara,
        documento_esportato: (
            mersenne_backend.io.json.DocumentoJsonSorgenteModello
        ),
    ) -> None:
        del gara
        riesportato = mersenne_backend.io.esportazione_journal._esporta_journal_esteso_da_documento(  # noqa: E501
            documento_esportato.model_dump(mode="json")
        )
        _verifica_roundtrip_journal(
            documento, riesportato, nome_gara, documento_esportato
        )

    gara = await mersenne_backend.io.importazione_json.importa_json_completo(
        documento,
        utente_id,
        verifica_viste=False,
        verifica_in_transazione_sorgente=verifica_journal,
    )
    return gara
