# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Parsing e importazione del journal.

Le viste derivate vengono ricalcolate dopo l'importazione.
"""

import dataclasses
import datetime as dt
import re
import typing
import uuid

import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.tempo
import mersenne_backend.io.esportazione_journal
import mersenne_backend.io.importazione_json
import mersenne_backend.io.json
import mersenne_backend.persistenza.gara

_CONFIGURAZIONE_JOURNAL = re.compile(
    r"\A--- 002 "
    r"(?P<squadre>\d+(?:\+\d+)?(?::\d+)?) "
    r"(?P<problemi>\d+):(?P<valore>\d+) "
    r"(?P<blocco>\d+)(?:\.(?P<limite>\d+))?(?:;(?P<blocco_errati>\d+))? "
    r"(?P<durata>\d+)(?:-(?P<riduzione>\d+))?\Z"
)

_TEMPO_JOURNAL = r"\d{2}:\d{2}:\d{2}\.\d{3}"

_EVENTO_JOURNAL = re.compile(
    rf"\A(?P<tempo>{_TEMPO_JOURNAL}) (?P<codice>"
    r"101|110|120|121|130|200|201|202|210|901)"
    r"(?: (?P<resto>.*))?\Z"
)


@dataclasses.dataclass(frozen=True)
class EventoJournal:
    """Evento sintattico del journal già normalizzato."""

    codice: str
    tempo: dt.timedelta
    squadra: int | None = None
    problema: int | None = None
    punti: int | None = None
    esito: int | None = None
    protocollo: int | None = None
    testo: str = ""
    timestamp: dt.timedelta | None = None


class AnalisiJournal:
    """Documento sorgente ricostruito da un journal."""

    def __init__(
        self,
        documento: mersenne_backend.io.json.DocumentoJsonSorgente,
        eventi: tuple[EventoJournal, ...],
    ) -> None:
        """Conserva documento sorgente ed eventi journal analizzati."""
        self.documento = documento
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


def _origine(famiglia: str, numero: int) -> str:
    return f"{famiglia}:origine:{numero}"


def _cronologia(evento: object) -> mersenne_backend.io.json.CronologiaSorgente:
    return mersenne_backend.io.json.CronologiaSorgente.model_validate(
        {"evento": evento}
    )


def _intero(valore: str) -> bool:
    """Indica se il token è un intero con segno opzionale."""
    return re.fullmatch(r"-?\d+", valore) is not None


def _normalizza_riga(riga: str) -> str | None:
    """Adatta una variante documentata del journal al parser comune."""
    if not riga or riga.startswith("#"):
        return None
    if riga.startswith("--- 002 ") and " -- squadre:" in riga:
        return riga.split(" -- squadre:", 1)[0]
    if riga.startswith("--- 011 ") or riga.startswith("--- 012 "):
        if " definizione dei " in riga:
            return riga.split(" definizione dei ", 1)[0]
    if riga.startswith("--- 005 ") and not riga.endswith(" (--)"):
        return f"{riga} (--)"
    if not re.match(rf"\A{_TEMPO_JOURNAL} ", riga):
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
            resto != "aggiornamento timer secondario"
            and re.fullmatch(r"avanzamento estrapolato orologio: \d+", resto)
            is None
        ):
            raise ValueError("Aggiornamento storico 901 non valido")
        return f"{tempo} 901 aggiornamento timer secondario"
    return riga


def _righe(testo: str) -> tuple[list[str], tuple[str, ...]]:
    """Rimuove commenti e normalizza le varianti grammaticali journal."""
    originali = tuple(testo.splitlines())
    righe = [
        normalizzata
        for riga in originali
        if (normalizzata := _normalizza_riga(riga)) is not None
    ]
    return righe, originali


def _configurazione(
    riga: str,
) -> tuple[dict[str, object], tuple[int, int, int]]:
    """Parsa la configurazione compatta emessa dal journal."""
    corrispondenza = _CONFIGURAZIONE_JOURNAL.fullmatch(riga)
    if corrispondenza is None:
        raise ValueError("Configurazione journal non valida")
    durata_minuti = int(corrispondenza["durata"])
    riduzione_minuti = int(corrispondenza["riduzione"] or 0)
    if riduzione_minuti > durata_minuti:
        raise ValueError("La riduzione journal supera la durata")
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


def _lista(riga: str, codice: str) -> list[int]:
    """Parsa una lista numerica 011 o 012 con cardinalità esplicita."""
    corrispondenza = re.fullmatch(rf"--- {codice} (?P<corpo>.*)", riga)
    if corrispondenza is None:
        raise ValueError(f"Riga {codice} journal non valida")
    parti = corrispondenza["corpo"].split()
    if not parti or not _intero(parti[0]):
        raise ValueError(f"Cardinalità della riga {codice} non valida")
    quantita = int(parti[0])
    valori = [int(valore) for valore in parti[1:]]
    if quantita < 0 or len(valori) != quantita:
        raise ValueError(f"Cardinalità della riga {codice} incoerente")
    return valori


def _definizione(
    riga: str, chiave_sorteggio: int
) -> tuple[str, dict[str, object]]:
    """Parsa una definizione 004 o 005 senza alterare il nome."""
    problema = re.fullmatch(r"--- 004 (\d+) (\d+) (\d+) (.*)", riga)
    if problema is not None:
        numero = int(problema[1])
        nome = problema[4]
        if not nome:
            raise ValueError("Nome del problema journal vuoto")
        if problema[3] != "0000":
            raise ValueError(
                "La risposta ufficiale journal deve essere il placeholder 0000"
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
        raise ValueError("Definizione di squadra journal non valida")
    nome = squadra[3][: -len(suffisso)]
    if not nome:
        raise ValueError("Nome della squadra journal vuoto")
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


def _protocollo(valore: str) -> int | None:
    """Restituisce un protocollo journal opzionale."""
    if not valore.startswith("PROT:"):
        return None
    numero = valore[5:]
    if not numero.isdigit() or int(numero) < 1:
        raise ValueError("Protocollo journal non valido")
    return int(numero)


def _tempo_journal(valore: str) -> dt.timedelta:
    """Parsa un timestamp journal conservando i millisecondi rappresentati."""
    tempo = _tempo(valore)
    if tempo is None:
        raise ValueError("Il journal non rappresenta eventi senza tempo")
    return tempo


def _evento(riga: str) -> EventoJournal:
    """Parsa una riga evento della grammatica journal emessa."""
    corrispondenza = _EVENTO_JOURNAL.fullmatch(riga)
    if corrispondenza is None:
        raise ValueError("Evento journal non valido")
    tempo = _tempo_journal(corrispondenza["tempo"])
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
            raise ValueError("Testo dell'evento di stato journal non valido")
        return EventoJournal(codice, tempo, testo=riga)
    if codice == "101":
        if resto != "aggiorna punteggio esercizi":
            raise ValueError("Testo dell'aggiornamento journal non valido")
        return EventoJournal(codice, tempo, testo=riga)
    if codice == "901":
        if resto != "aggiornamento timer secondario":
            raise ValueError("Aggiornamento timer secondario non valido")
        return EventoJournal(codice, tempo, testo=riga)
    parti = resto.split()
    quantita = 3 if codice == "110" else 2
    if len(parti) < quantita or not all(_intero(x) for x in parti[:quantita]):
        raise ValueError("Payload operativo journal non valido")
    squadra = int(parti[0])
    problema: int | None = None
    punti: int | None = None
    esito: int | None = None
    if codice == "110":
        problema = int(parti[1])
        esito = int(parti[2])
        if esito not in {0, 1}:
            raise ValueError("Esito della consegna journal non valido")
    elif codice == "120":
        problema = int(parti[1])
    else:
        punti = int(parti[1])
    indice = quantita
    protocollo = None
    if indice < len(parti) and parti[indice].startswith("PROT:"):
        protocollo = _protocollo(parti[indice])
        indice += 1
    descrizione = " ".join(parti[indice:])
    attesa = {
        "110": f"squadra {squadra}, Problema {problema}: "
        f"{'corretta' if esito == 1 else 'errata'}",
        "120": f"squadra {squadra} sceglie Problema {problema} come jolly",
        "130": f"squadra {squadra} bonus manuale",
    }[codice]
    if descrizione and descrizione != attesa:
        raise ValueError("Descrizione dell'evento operativo journal non valida")
    return EventoJournal(
        codice,
        tempo,
        squadra=squadra,
        problema=problema,
        punti=punti,
        esito=esito,
        protocollo=protocollo,
        testo=riga,
    )


def _normalizza_tempi(eventi: list[EventoJournal]) -> list[EventoJournal]:
    """Verifica e conserva i timestamp journal senza trasformarli."""
    risultati: list[EventoJournal] = []
    ultimo_tempo_rappresentato: dt.timedelta | None = None
    for evento in eventi:
        if (
            ultimo_tempo_rappresentato is not None
            and evento.tempo < ultimo_tempo_rappresentato
        ):
            raise ValueError(
                "La cronologia journal contiene un'inversione temporale"
            )
        if (
            ultimo_tempo_rappresentato is None
            or evento.tempo > ultimo_tempo_rappresentato
        ):
            ultimo_tempo_rappresentato = evento.tempo
        risultati.append(dataclasses.replace(evento, timestamp=evento.tempo))
    return risultati


def _firma_documento(
    documento: mersenne_backend.io.json.DocumentoJsonBase,
) -> tuple[object, ...]:
    """Riduce un documento journal all'equivalenza semantica rappresentabile."""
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
        else:
            raise ValueError(
                f"Evento non rappresentabile nel journal: {evento.tipo}"
            )
    return (
        squadre,
        problemi,
        configurazione,
        (documento.punto_finale.sequenza, documento.punto_finale.tempo),
        tuple(eventi),
    )


def _firma_persistente(
    documento: mersenne_backend.io.json.DocumentoJsonBase,
) -> tuple[object, ...]:
    """Restituisce la firma journal escludendo gli aggiornamenti virtuali."""
    firma = _firma_documento(documento)
    eventi_firma = typing.cast("tuple[tuple[object, ...], ...]", firma[4])
    eventi = tuple(evento for evento in eventi_firma if evento[0] != "101")
    return (*firma[:4], eventi)


def _firma_persistente_senza_punto_finale(
    documento: mersenne_backend.io.json.DocumentoJsonBase,
) -> tuple[object, ...]:
    """Restituisce la firma persistente senza il punto finale."""
    firma = _firma_persistente(documento)
    return (*firma[:3], firma[4])


def _perdita_punto_finale_rappresentabile(
    analisi: AnalisiJournal,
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
    return _firma_persistente_senza_punto_finale(
        sorgente
    ) == _firma_persistente_senza_punto_finale(rigenerata)


def _virtuali_documento(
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


def _virtuali_attesi(
    eventi: list[EventoJournal],
    durata_crescita: dt.timedelta,
    intervallo: dt.timedelta,
    tempo_finale: dt.timedelta | None,
) -> list[tuple[int, dt.timedelta]]:
    """Calcola il calendario journal della configurazione rappresentata."""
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


def _verifica_virtuali(
    eventi: list[EventoJournal],
    configurazione: mersenne_backend.io.json.ConfigurazioneGara,
    tempo_finale: dt.timedelta | None,
) -> None:
    """Verifica virtuali presenti, ordine, duplicati e calendario."""
    presenti: list[tuple[int, dt.timedelta]] = []
    sequenza = 0
    for evento in eventi:
        if evento.codice == "101":
            if evento.tempo <= dt.timedelta(
                seconds=configurazione.durata_crescita_secondi
            ):
                presenti.append((sequenza, evento.tempo))
        elif evento.codice == "901":
            continue
        else:
            sequenza += 1
    attesi = _virtuali_attesi(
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
                "Aggiornamento virtuale journal assente o fuori calendario"
            ) from errore


def analizza_journal(
    testo: str,
    nome_gara: str = "Gara importata dal journal",
    riferimento_temporale: dt.datetime | None = None,
) -> AnalisiJournal:
    """Parsa e normalizza un journal senza persisterlo."""
    righe, righe_originali = _righe(testo)
    if not righe or righe[-1] != "--- 999 fine simulatore":
        raise ValueError("Il journal deve terminare con 999")
    if righe[0] != "--- 001 inizializzazione simulatore":
        raise ValueError("Intestazione journal non valida")
    if len(righe) < 5:
        raise ValueError("Journal privo del setup obbligatorio")
    configurazione, cardinalita = _configurazione(righe[1])
    bonus_ordine = _lista(righe[2], "011")
    superbonus = _lista(righe[3], "012")
    configurazione["bonus_punti_per_ordine_risposte_corrette"] = bonus_ordine
    configurazione["bonus_punti_per_soluzione_completa"] = superbonus
    configurazione_model = (
        mersenne_backend.io.json.ConfigurazioneGara.model_validate(
            configurazione
        )
    )
    identita_gara = uuid.uuid4()
    esecuzione_id = uuid.uuid5(identita_gara, "esecuzione:1")
    linea_autorita_id = uuid.uuid5(identita_gara, "linea-autorita:1")
    problemi: list[dict[str, object]] = []
    squadre: list[dict[str, object]] = []
    indice = 4
    while indice < len(righe) - 1 and (
        righe[indice].startswith("--- 004 ")
        or righe[indice].startswith("--- 005 ")
    ):
        famiglia, definizione = _definizione(righe[indice], len(squadre) + 1)
        destinazione = problemi if famiglia == "problema" else squadre
        numero = int(typing.cast("int", definizione["num"]))
        if any(
            typing.cast("int", elemento["num"]) == numero
            for elemento in destinazione
        ):
            raise ValueError("Definizione journal duplicata")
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
        raise ValueError("La numerazione journal dei problemi non è contigua")
    if [typing.cast("int", x["num"]) for x in squadre] != list(
        range(1, len(squadre) + 1)
    ):
        raise ValueError("La numerazione journal delle squadre non è contigua")
    eventi_grezzi = [
        _evento(righe[indice_evento])
        for indice_evento in range(indice, len(righe) - 1)
    ]
    eventi = _normalizza_tempi(eventi_grezzi)
    ultimo_tempo: dt.timedelta | None = None
    sospensione: dt.timedelta | None = None
    avviata = False
    terminata = False
    protocolli: set[int] = set()
    for evento in eventi:
        if evento.protocollo is not None:
            if evento.protocollo in protocolli:
                raise ValueError("Il protocollo journal è duplicato")
            protocolli.add(evento.protocollo)
        if terminata:
            raise ValueError("Il journal contiene eventi dopo TERMINE")
        if evento.codice == "901":
            continue
        ultimo_tempo = evento.tempo
        if evento.codice == "200":
            if avviata or evento.tempo != dt.timedelta():
                raise ValueError("L'avvio journal non è valido")
            avviata = True
        elif evento.codice == "201":
            if not avviata or sospensione is not None:
                raise ValueError("La sospensione journal non è valida")
            sospensione = evento.tempo
        elif evento.codice == "202":
            if sospensione is None or evento.tempo != sospensione:
                raise ValueError(
                    "La ripresa journal non coincide col congelamento"
                )
            sospensione = None
        elif evento.codice == "210":
            terminata = True
        elif sospensione is not None:
            if evento.tempo != sospensione:
                raise ValueError("Un evento journal supera il tempo congelato")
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
            if tempo > dt.timedelta(
                seconds=configurazione_model.durata_crescita_secondi
            ):
                continue
            periodo = mersenne_backend.dominio.tempo.calcola_numero_incrementi_temporali(  # noqa: E501
                dt.timedelta(), tempo, intervallo
            )
            if periodo < 1:
                raise ValueError("Aggiornamento virtuale journal non valido")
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
            "esecuzione_id": esecuzione_id,
            "linea_autorita_id": linea_autorita_id,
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
                    "tempo_gara": tempo,
                }
            )
            cronologia.append(_cronologia(stato))
            ultimo_persistente = sequenza
            continue
        squadra_numero = typing.cast("int", evento.squadra)
        if squadra_numero not in riferimenti_squadre:
            raise ValueError("L'evento journal indica una squadra inesistente")
        problema_numero = typing.cast("int", evento.problema)
        if (
            evento.codice in {"110", "120"}
            and problema_numero not in riferimenti_problemi
        ):
            raise ValueError("L'evento journal indica un problema inesistente")
        riferimento_evento = f"journal:{evento.codice}:{sequenza}"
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
                    "avvenuto_il": timestamp,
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
                    "avvenuto_il": timestamp,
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
                        "avvenuto_il": timestamp,
                    }
                )
            )
        cronologia.append(_cronologia(sorgente))
        ultimo_persistente = sequenza
    _verifica_virtuali(eventi, configurazione_model, ultimo_tempo)
    punto_finale = _punto(sequenza, tempo_finale)
    gara = mersenne_backend.io.json.GaraIniziale.model_validate(
        {
            "riferimento": "gara:journal:1",
            "identita": identita_gara,
            "esecuzione_id": esecuzione_id,
            "linea_autorita_id": linea_autorita_id,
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
                        {
                            **squadra,
                            "identita": uuid.uuid5(
                                identita_gara,
                                f"squadra:{squadra['riferimento']}",
                            ),
                        }
                    )
                    for squadra in squadre
                ],
                "problemi": [
                    mersenne_backend.io.json.ProblemaIniziale.model_validate(
                        {
                            **problema,
                            "identita": uuid.uuid5(
                                identita_gara,
                                f"problema:{problema['riferimento']}",
                            ),
                        }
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
    return AnalisiJournal(sorgente, tuple(eventi))


async def importa_journal(
    testo: str, utente_id: int, nome_gara: str = "Gara importata dal journal"
) -> mersenne_backend.persistenza.gara.Gara:
    """Importa atomicamente un journal."""
    analisi = analizza_journal(testo, nome_gara)

    async def verifica_journal(
        gara: mersenne_backend.persistenza.gara.Gara,
        documento_esportato: (
            mersenne_backend.io.json.DocumentoJsonSorgenteModello
        ),
    ) -> None:
        riesportato = await mersenne_backend.io.esportazione_journal._esporta_journal_da_documento(  # noqa: E501
            gara.id, documento_esportato.model_dump(mode="json")
        )
        riesportata = analizza_journal(
            riesportato,
            nome_gara,
            riferimento_temporale=documento_esportato.esportato_il,
        )
        sorgente = analisi.documento.documento
        rigenerata = riesportata.documento.documento
        firme_uguali = _firma_persistente(sorgente) == _firma_persistente(
            rigenerata
        )
        perdita_punto_ammessa = (
            not firme_uguali
            and _perdita_punto_finale_rappresentabile(
                analisi, sorgente, rigenerata, documento_esportato
            )
        )
        if not firme_uguali and not perdita_punto_ammessa:
            raise ValueError(
                "Il round-trip journal modifica dati rappresentabili"
            )
        virtuali_sorgente = _virtuali_documento(sorgente)
        virtuali_rigenerati = _virtuali_documento(rigenerata)
        indice = 0
        for firma in virtuali_sorgente:
            try:
                indice = virtuali_rigenerati.index(firma, indice) + 1
            except ValueError as errore:
                raise ValueError(
                    "Il round-trip journal perde o sposta un virtuale"
                ) from errore
        virtuali_autorevoli = _virtuali_documento(documento_esportato)
        if virtuali_rigenerati != virtuali_autorevoli:
            raise ValueError(
                "Il round-trip journal non conserva il calendario virtuale "
                "completo"
            )

    return await mersenne_backend.io.importazione_json.importa_json_completo(
        analisi.documento,
        utente_id,
        verifica_viste=False,
        verifica_in_transazione_sorgente=verifica_journal,
    )
