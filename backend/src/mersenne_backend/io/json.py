# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Schema logico e validazioni locali del JSON nativo di mersenne."""

import datetime as dt
import itertools
import re
import typing
import uuid

import pydantic

import mersenne_backend.dominio.gara

_FORMATO_TEMPO = re.compile(
    r"\A(?P<ore>\d{2}):(?P<minuti>\d{2}):(?P<secondi>\d{2})\.(?P<millisecondi>\d{3})\Z"
)
_FORMATO_PROTOCOLLO = re.compile(r"\A(?:DEF|PROT):(?P<numero>[1-9]\d*)\Z")
_CHIAVE_SORTEGGIO_MASSIMA = 2_147_483_647


def _parse_tempo(valore: object) -> dt.timedelta:
    if isinstance(valore, dt.timedelta):
        tempo = valore
    elif isinstance(valore, str):
        corrispondenza = _FORMATO_TEMPO.fullmatch(valore)
        if corrispondenza is None:
            raise ValueError("Il tempo deve avere formato HH:MM:SS.mmm")
        minuti = int(corrispondenza["minuti"])
        secondi = int(corrispondenza["secondi"])
        if minuti > 59 or secondi > 59:
            raise ValueError("Minuti e secondi devono essere inferiori a 60")
        tempo = dt.timedelta(
            hours=int(corrispondenza["ore"]),
            minutes=minuti,
            seconds=secondi,
            milliseconds=int(corrispondenza["millisecondi"]),
        )
    else:
        raise ValueError("Il tempo deve avere formato HH:MM:SS.mmm")
    if tempo < dt.timedelta() or tempo >= dt.timedelta(hours=100):
        raise ValueError(
            "Il tempo deve essere non negativo e avere due cifre per le ore"
        )
    if tempo.microseconds % 1000 != 0:
        raise ValueError("Il tempo deve avere precisione al millisecondo")
    return tempo


def _serializza_tempo(valore: dt.timedelta) -> str:
    valore = _parse_tempo(valore)
    millisecondi = valore // dt.timedelta(milliseconds=1)
    ore, resto = divmod(millisecondi, 3_600_000)
    minuti, resto = divmod(resto, 60_000)
    secondi, millisecondi = divmod(resto, 1_000)
    return f"{ore:02d}:{minuti:02d}:{secondi:02d}.{millisecondi:03d}"


TempoGara = typing.Annotated[
    dt.timedelta,
    pydantic.BeforeValidator(_parse_tempo),
    pydantic.PlainSerializer(_serializza_tempo, return_type=str),
]
TempoGaraOpzionale = typing.Annotated[
    dt.timedelta | None,
    pydantic.BeforeValidator(
        lambda valore: None if valore is None else _parse_tempo(valore)
    ),
    pydantic.PlainSerializer(
        lambda valore: None if valore is None else _serializza_tempo(valore),
        return_type=str | None,
    ),
]


def _parse_timestamp(valore: object) -> dt.datetime:
    if isinstance(valore, dt.datetime):
        timestamp = valore
    elif isinstance(valore, str):
        try:
            timestamp = dt.datetime.fromisoformat(valore.replace("Z", "+00:00"))
        except (TypeError, ValueError) as errore:
            raise ValueError("Timestamp assoluto non valido") from errore
    else:
        raise ValueError("Timestamp assoluto non valido")
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("Il timestamp assoluto deve contenere il fuso orario")
    return timestamp


def _serializza_timestamp(valore: dt.datetime) -> str:
    valore = _parse_timestamp(valore)
    return valore.isoformat().replace("+00:00", "Z")


Timestamp = typing.Annotated[
    dt.datetime,
    pydantic.BeforeValidator(_parse_timestamp),
    pydantic.PlainSerializer(_serializza_timestamp, return_type=str),
]


def _parse_uuid_condivisibile(valore: object) -> uuid.UUID:
    """Accetta UUID tipizzati o la loro forma testuale JSON canonica."""
    if isinstance(valore, uuid.UUID):
        return valore
    if isinstance(valore, str):
        try:
            return uuid.UUID(valore)
        except ValueError as errore:
            raise ValueError(
                "L'identità condivisibile non è un UUID"
            ) from errore
    raise ValueError("L'identità condivisibile non è un UUID")


IdentitaCondivisibile = typing.Annotated[
    uuid.UUID, pydantic.BeforeValidator(_parse_uuid_condivisibile)
]


def _verifica_dati_senza_identificativi_fisici(valore: object) -> None:
    """Rifiuta identificativi ORM e credenziali nei dizionari liberi."""
    if isinstance(valore, dict):
        for chiave, contenuto in valore.items():
            if (
                chiave == "id"
                or (
                    chiave.endswith("_id")
                    and chiave not in {"esecuzione_id", "linea_autorita_id"}
                )
                or chiave in {"autore", "password", "token"}
            ):
                raise ValueError(
                    "Il documento non può contenere identificativi fisici "
                    "o credenziali"
                )
            _verifica_dati_senza_identificativi_fisici(contenuto)
    elif isinstance(valore, list):
        for contenuto in valore:
            _verifica_dati_senza_identificativi_fisici(contenuto)


class ModelloJson(pydantic.BaseModel):
    """Base comune: il documento non accetta campi non specificati."""

    model_config = pydantic.ConfigDict(extra="forbid", strict=True)


class PuntoRisposta(ModelloJson):
    """Punto risolto o delimitatore parziale di un incrementale."""

    sequenza: int | None
    tempo: TempoGaraOpzionale

    @pydantic.model_validator(mode="after")
    def verifica_sequenza(self) -> typing.Self:
        """Verifica che il punto non abbia una sequenza negativa."""
        if self.sequenza is not None and self.sequenza < 0:
            raise ValueError("La sequenza del punto non può essere negativa")
        return self


def _verifica_booleano_stretto(valore: object) -> object:
    """Rifiuta interi e stringhe nei campi booleani letterali."""
    if type(valore) is not bool:
        raise ValueError("Il valore deve essere booleano")
    return valore


def _verifica_versione_stretta(valore: object) -> object:
    """Accetta esclusivamente la versione di formato supportata."""
    if type(valore) is not int or valore != 1:
        raise ValueError("Versione del formato non supportata")
    return valore


class ConfigurazioneGara(ModelloJson):
    """Configurazione completa, iniziale o risultante, della gara."""

    durata_secondi: int = pydantic.Field(ge=0)
    durata_crescita_secondi: int = pydantic.Field(ge=0)
    durata_oscuramento_secondi: int = pydantic.Field(ge=0)
    intervallo_incremento_punti_problema_secondi: int = pydantic.Field(gt=0)
    incremento_punti_problema_per_intervallo: int = pydantic.Field(ge=0)
    blocco_incremento_punti_problema_dopo_soluzioni_corrette: int | None = (
        pydantic.Field(ge=1)
    )
    incremento_punti_problema_per_risposta_errata: int = pydantic.Field(ge=0)
    blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette: (  # noqa: E501
        int | None
    ) = pydantic.Field(ge=0)
    max_risposte_errate_per_squadra_per_incremento_punti_problema: (
        int | None
    ) = pydantic.Field(ge=0)
    penalita_punti_squadra_per_risposta_errata: int = pydantic.Field(ge=0)
    bonus_punti_per_ordine_risposte_corrette: list[int]
    bonus_punti_per_soluzione_completa: list[int]
    criteri_spareggio: list[str]
    punti_iniziali_squadra: int | None = pydantic.Field(ge=0)
    moltiplicatore_jolly: int = pydantic.Field(ge=1)
    criterio_assegnazione_premi: str | None

    @pydantic.model_validator(mode="after")
    def verifica_durata(self) -> typing.Self:
        """Verifica la relazione fra durata totale e crescita."""
        try:
            mersenne_backend_gara = mersenne_backend.dominio.gara.Gara(
                durata_secondi=self.durata_secondi,
                durata_crescita_secondi=self.durata_crescita_secondi,
                durata_oscuramento_secondi=self.durata_oscuramento_secondi,
                intervallo_incremento_punti_problema_secondi=(
                    self.intervallo_incremento_punti_problema_secondi
                ),
                incremento_punti_problema_per_intervallo=(
                    self.incremento_punti_problema_per_intervallo
                ),
                blocco_incremento_punti_problema_dopo_soluzioni_corrette=(
                    self.blocco_incremento_punti_problema_dopo_soluzioni_corrette
                ),
                incremento_punti_problema_per_risposta_errata=(
                    self.incremento_punti_problema_per_risposta_errata
                ),
                blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=(
                    self.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
                ),
                max_risposte_errate_per_squadra_per_incremento_punti_problema=(
                    self.max_risposte_errate_per_squadra_per_incremento_punti_problema
                ),
                penalita_punti_squadra_per_risposta_errata=(
                    self.penalita_punti_squadra_per_risposta_errata
                ),
                bonus_punti_per_ordine_risposte_corrette=(
                    tuple(self.bonus_punti_per_ordine_risposte_corrette)
                ),
                bonus_punti_per_soluzione_completa=(
                    tuple(self.bonus_punti_per_soluzione_completa)
                ),
                criteri_spareggio=tuple(self.criteri_spareggio),
                punti_iniziali_squadra=self.punti_iniziali_squadra,
                moltiplicatore_jolly=self.moltiplicatore_jolly,
                criterio_assegnazione_premi=self.criterio_assegnazione_premi,
            )
        except ValueError as errore:
            raise ValueError(str(errore)) from errore
        del mersenne_backend_gara
        return self


class GaraIniziale(ModelloJson):
    """Configurazione iniziale e riferimento logico della gara."""

    riferimento: str = pydantic.Field(min_length=1)
    identita: IdentitaCondivisibile
    esecuzione_id: IdentitaCondivisibile
    linea_autorita_id: IdentitaCondivisibile
    nome: str = pydantic.Field(min_length=1)
    chiave_sorteggio: int = pydantic.Field(gt=0, le=_CHIAVE_SORTEGGIO_MASSIMA)
    configurazione_iniziale: ConfigurazioneGara


class SquadraIniziale(ModelloJson):
    """Definizione originaria di una squadra."""

    riferimento: str = pydantic.Field(min_length=1)
    identita: IdentitaCondivisibile
    chiave_sorteggio: int = pydantic.Field(gt=0, le=_CHIAVE_SORTEGGIO_MASSIMA)
    num: int = pydantic.Field(ge=1)
    nome: str = pydantic.Field(min_length=1)
    ospite: bool
    sequenza_creazione: int = pydantic.Field(ge=0)
    tempo_creazione: TempoGaraOpzionale


class ProblemaIniziale(ModelloJson):
    """Definizione originaria di un problema."""

    riferimento: str = pydantic.Field(min_length=1)
    identita: IdentitaCondivisibile
    num: int = pydantic.Field(ge=1)
    nome: str = pydantic.Field(min_length=1)
    risposta_corretta: int = pydantic.Field(ge=0, le=9999)
    valore_iniziale: int = pydantic.Field(ge=0)
    sequenza_creazione: int = pydantic.Field(ge=0)
    tempo_creazione: TempoGaraOpzionale


class SnapshotConsegna(ModelloJson):
    """Snapshot completo di una consegna."""

    riferimento: str
    squadra: str
    problema: str
    risposta_consegnata: int | None = pydantic.Field(ge=0, le=9999)
    tempo_gara: TempoGara
    corretta: bool
    avvenuto_il: Timestamp
    attiva: bool


class SnapshotJolly(ModelloJson):
    """Snapshot completo di un jolly."""

    riferimento: str
    squadra: str
    problema: str
    tempo_gara: TempoGara
    avvenuto_il: Timestamp
    attiva: bool


class SnapshotBonusManuale(ModelloJson):
    """Snapshot completo di un bonus manuale."""

    riferimento: str
    squadra: str
    punti: int
    tempo_gara: TempoGara
    avvenuto_il: Timestamp
    attiva: bool


class SnapshotProblema(ModelloJson):
    """Snapshot completo di un problema."""

    riferimento: str
    num_originario: int = pydantic.Field(ge=1)
    num: int = pydantic.Field(ge=1)
    nome: str = pydantic.Field(min_length=1)
    risposta_corretta: int = pydantic.Field(ge=0, le=9999)
    valore_iniziale: int = pydantic.Field(ge=0)


class SnapshotSquadra(ModelloJson):
    """Snapshot completo di una squadra."""

    riferimento: str
    num_originario: int = pydantic.Field(ge=1)
    num: int = pydantic.Field(ge=1)
    nome: str = pydantic.Field(min_length=1)
    ospite: bool


class EventoBase(ModelloJson):
    """Campi comuni agli eventi persistenti."""

    persistente: typing.Literal[True] = True
    sequenza: int = pydantic.Field(ge=1)
    esecuzione_id: IdentitaCondivisibile
    linea_autorita_id: IdentitaCondivisibile
    avvenuto_il: Timestamp
    punto: PuntoRisposta
    tempo_registrazione: TempoGaraOpzionale

    _persistente_stretto = pydantic.field_validator(
        "persistente", mode="before"
    )(_verifica_booleano_stretto)


class EventoStato(EventoBase):
    """Evento persistente di stato della gara."""

    tipo: typing.Literal[
        "avvio", "sospensione", "ripresa", "termine", "fine_inserimento_jolly"
    ]
    stato: str
    tempo_gara: TempoGaraOpzionale


class EventoAvanzamentoTempo(ModelloJson):
    """Aggiornamento virtuale non persistente della crescita temporale."""

    tipo: typing.Literal["avanzamento_tempo"]
    persistente: typing.Literal[False] = False
    sequenza: None = None
    punto: PuntoRisposta
    punto_richiesto: PuntoRisposta
    operazione: typing.Literal["avanzamento_tempo"]
    tempo_gara: TempoGara
    periodo_incremento: int = pydantic.Field(ge=1)

    _persistente_stretto = pydantic.field_validator(
        "persistente", mode="before"
    )(_verifica_booleano_stretto)


class EventoConsegna(EventoBase):
    """Evento originario di consegna."""

    tipo: typing.Literal["consegna"]
    riferimento: str
    squadra: str
    problema: str
    risposta_consegnata: int | None = pydantic.Field(ge=0, le=9999)
    tempo_gara: TempoGara
    corretta: bool


class EventoJolly(EventoBase):
    """Evento originario di scelta di un jolly."""

    tipo: typing.Literal["jolly"]
    riferimento: str
    riferimento_evento_originale: str
    squadra: str
    problema: str
    tempo_gara: TempoGara


class EventoBonusManuale(EventoBase):
    """Evento originario di bonus manuale."""

    tipo: typing.Literal["bonus_manuale"]
    riferimento: str
    riferimento_evento_originale: str
    squadra: str
    punti: int
    tempo_gara: TempoGara


class EventoRevisioneOperativa(EventoBase):
    """Campi comuni alle revisioni operative e alle eliminazioni."""

    riferimento: str
    riferimento_evento_originale: str
    riferimento_revisione_precedente: str | None
    operazione: typing.Literal["MODIFICA", "ELIMINAZIONE"]
    campi_modificati: dict[str, object]


class EventoRevisioneConsegna(EventoRevisioneOperativa):
    """Revisione o eliminazione di una consegna."""

    tipo: typing.Literal["revisione_consegna", "eliminazione_consegna"]
    snapshot: SnapshotConsegna
    tempo_gara: TempoGara
    corretta: bool


class EventoRevisioneJolly(EventoRevisioneOperativa):
    """Revisione o eliminazione di un jolly."""

    tipo: typing.Literal["revisione_jolly", "eliminazione_jolly"]
    snapshot: SnapshotJolly
    tempo_gara: TempoGara


class EventoRevisioneBonusManuale(EventoRevisioneOperativa):
    """Revisione o eliminazione di un bonus manuale."""

    tipo: typing.Literal[
        "revisione_bonus_manuale", "eliminazione_bonus_manuale"
    ]
    snapshot: SnapshotBonusManuale
    tempo_gara: TempoGara


class EventoRevisioneGara(EventoBase):
    """Revisione della configurazione della gara."""

    tipo: typing.Literal[
        "revisione_gara", "revisione_bonus_ordine", "revisione_superbonus"
    ]
    riferimento: str
    riferimento_revisione_precedente: str | None
    operazione: typing.Literal["MODIFICA"]
    campi_modificati: dict[str, object]
    snapshot: ConfigurazioneGara


class EventoRevisioneProblema(EventoBase):
    """Revisione o eliminazione unaria di un problema."""

    tipo: typing.Literal["revisione_problema", "eliminazione_problema"]
    riferimento: str
    problema: str
    riferimento_evento_originale: str
    predecessore: str
    operazione: typing.Literal["MODIFICA", "ELIMINAZIONE"]
    campi_modificati: dict[str, object]
    snapshot: SnapshotProblema


class EventoRevisioneSquadra(EventoBase):
    """Revisione o eliminazione unaria di una squadra."""

    tipo: typing.Literal["revisione_squadra", "eliminazione_squadra"]
    riferimento: str
    squadra: str
    riferimento_evento_originale: str
    predecessore: str
    operazione: typing.Literal["MODIFICA", "ELIMINAZIONE"]
    campi_modificati: dict[str, object]
    snapshot: SnapshotSquadra


class ElementoRevisioneProblema(ModelloJson):
    """Elemento di una revisione multiaria di problemi."""

    riferimento: str
    problema: str
    predecessore: str
    riferimento_evento_originale: str
    campi_modificati: dict[str, object]
    snapshot: SnapshotProblema


class EventoRevisioneMultiariaProblemi(EventoBase):
    """Revisione atomica di più problemi."""

    tipo: typing.Literal["revisione_multiaria_problemi"]
    riferimento: str
    operazione: typing.Literal["MODIFICA"]
    elementi: list[ElementoRevisioneProblema] = pydantic.Field(min_length=2)

    @pydantic.field_validator("elementi")
    @classmethod
    def verifica_risorse_distinte(
        cls, valore: list[ElementoRevisioneProblema]
    ) -> list[ElementoRevisioneProblema]:
        """Rifiuta due elementi riferiti allo stesso problema."""
        if len({elemento.problema for elemento in valore}) != len(valore):
            raise ValueError("Una revisione multiaria ripete un problema")
        return valore


class ElementoRevisioneSquadra(ModelloJson):
    """Elemento di una revisione multiaria di squadre."""

    riferimento: str
    squadra: str
    predecessore: str
    riferimento_evento_originale: str
    campi_modificati: dict[str, object]
    snapshot: SnapshotSquadra


class EventoRevisioneMultiariaSquadre(EventoBase):
    """Revisione atomica di più squadre."""

    tipo: typing.Literal["revisione_multiaria_squadre"]
    riferimento: str
    operazione: typing.Literal["MODIFICA"]
    elementi: list[ElementoRevisioneSquadra] = pydantic.Field(min_length=2)

    @pydantic.field_validator("elementi")
    @classmethod
    def verifica_risorse_distinte(
        cls, valore: list[ElementoRevisioneSquadra]
    ) -> list[ElementoRevisioneSquadra]:
        """Rifiuta due elementi riferiti alla stessa squadra."""
        if len({elemento.squadra for elemento in valore}) != len(valore):
            raise ValueError("Una revisione multiaria ripete una squadra")
        return valore


Evento = typing.Annotated[
    EventoAvanzamentoTempo
    | EventoStato
    | EventoConsegna
    | EventoJolly
    | EventoBonusManuale
    | EventoRevisioneConsegna
    | EventoRevisioneJolly
    | EventoRevisioneBonusManuale
    | EventoRevisioneGara
    | EventoRevisioneProblema
    | EventoRevisioneSquadra
    | EventoRevisioneMultiariaProblemi
    | EventoRevisioneMultiariaSquadre,
    pydantic.Field(discriminator="tipo"),
]


def _numero_predecessore(predecessore: str) -> int | None:
    """Estrae il numero soltanto dalla grammatica del predecessore."""
    corrispondenza = _FORMATO_PROTOCOLLO.fullmatch(predecessore)
    if corrispondenza is None:
        raise ValueError("Predecessore non valido")
    if predecessore.startswith("DEF:"):
        return None
    return int(corrispondenza["numero"])


def _valore_serializzato(valore: object) -> object:
    """Confronta i valori di campi modificati nella forma JSON approvata."""
    if isinstance(valore, dt.timedelta):
        return _serializza_tempo(valore)
    if isinstance(valore, dt.datetime):
        return _serializza_timestamp(valore)
    return valore


def _verifica_campi_modificati(
    campi: dict[str, object],
    snapshot: dict[str, object],
    tipi: dict[str, str],
    operazione: str,
) -> None:
    """Verifica nomi, tipi e valori dei campi modificati dichiarati."""
    if operazione == "ELIMINAZIONE":
        if campi:
            raise ValueError(
                "Un'eliminazione non può dichiarare campi modificati"
            )
        return
    for campo, valore in campi.items():
        tipo = tipi.get(campo)
        if tipo is None:
            raise ValueError(f"Campo non modificabile: {campo}")
        if tipo == "tempo":
            valore_normalizzato = _parse_tempo(valore)
        elif tipo == "int":
            if type(valore) is not int:
                raise ValueError(f"Il campo {campo} deve essere un intero")
            valore_normalizzato = valore
        elif tipo == "int_nullable":
            if valore is not None and type(valore) is not int:
                raise ValueError(
                    f"Il campo {campo} deve essere un intero o null"
                )
            valore_normalizzato = valore
        elif tipo == "bool":
            if type(valore) is not bool:
                raise ValueError(f"Il campo {campo} deve essere booleano")
            valore_normalizzato = valore
        elif tipo == "str":
            if type(valore) is not str:
                raise ValueError(f"Il campo {campo} deve essere una stringa")
            valore_normalizzato = valore
        elif tipo == "str_nullable":
            if valore is not None and type(valore) is not str:
                raise ValueError(
                    f"Il campo {campo} deve essere una stringa o null"
                )
            valore_normalizzato = valore
        elif tipo == "lista_int":
            if not isinstance(valore, list) or any(
                type(elemento) is not int for elemento in valore
            ):
                raise ValueError(
                    f"Il campo {campo} deve essere una lista di interi"
                )
            valore_normalizzato = valore
        elif tipo == "lista_str":
            if not isinstance(valore, list) or any(
                type(elemento) is not str for elemento in valore
            ):
                raise ValueError(
                    f"Il campo {campo} deve essere una lista di stringhe"
                )
            valore_normalizzato = valore
        else:
            raise ValueError(f"Tipo di campo non supportato: {campo}")
        previsto = snapshot.get(campo)
        if _valore_serializzato(valore_normalizzato) != _valore_serializzato(
            previsto
        ):
            raise ValueError(
                f"Il campo modificato {campo} non coincide con lo snapshot"
            )


_TIPI_CONFIGURAZIONE = {
    "durata_secondi": "int",
    "durata_crescita_secondi": "int",
    "durata_oscuramento_secondi": "int",
    "intervallo_incremento_punti_problema_secondi": "int",
    "incremento_punti_problema_per_intervallo": "int",
    "blocco_incremento_punti_problema_dopo_soluzioni_corrette": "int_nullable",
    "incremento_punti_problema_per_risposta_errata": "int",
    (
        "blocco_incremento_punti_problema_per_risposta_errata_"
        "dopo_soluzioni_corrette"
    ): "int_nullable",
    (
        "max_risposte_errate_per_squadra_per_incremento_punti_problema"
    ): "int_nullable",
    "penalita_punti_squadra_per_risposta_errata": "int",
    "bonus_punti_per_ordine_risposte_corrette": "lista_int",
    "bonus_punti_per_soluzione_completa": "lista_int",
    "criteri_spareggio": "lista_str",
    "punti_iniziali_squadra": "int_nullable",
    "moltiplicatore_jolly": "int",
    "criterio_assegnazione_premi": "str_nullable",
}
_TIPI_PROBLEMA = {
    "num": "int",
    "nome": "str",
    "risposta_corretta": "int",
    "valore_iniziale": "int",
}
_TIPI_SQUADRA = {"num": "int", "nome": "str", "ospite": "bool"}
_TIPI_CONSEGNA = {
    "squadra": "str",
    "problema": "str",
    "risposta_consegnata": "int_nullable",
    "tempo_gara": "tempo",
}
_TIPI_JOLLY = {"squadra": "str", "problema": "str", "tempo_gara": "tempo"}
_TIPI_BONUS = {"squadra": "str", "punti": "int", "tempo_gara": "tempo"}


def _verifica_evento_locale(evento: object) -> None:
    """Verifica le regole locali di tipo, operazione e snapshot."""
    if isinstance(evento, EventoStato):
        stati_attesi = {
            "avvio": "avvio",
            "sospensione": "sospensione",
            "ripresa": "ripresa",
            "termine": "termine",
            "fine_inserimento_jolly": "fine_inserimento_jolly",
        }
        if evento.stato != stati_attesi[evento.tipo]:
            raise ValueError("Lo stato non corrisponde al tipo dell'evento")
        if evento.tipo == "avvio" and (
            evento.punto.tempo != dt.timedelta()
            or evento.tempo_registrazione != dt.timedelta()
            or evento.tempo_gara != dt.timedelta()
        ):
            raise ValueError("L'avvio deve definire il tempo di gara zero")
    elif isinstance(evento, EventoAvanzamentoTempo):
        if evento.punto.tempo != evento.tempo_gara:
            raise ValueError(
                "Il punto dell'aggiornamento non coincide col tempo"
            )
    elif isinstance(evento, EventoRevisioneConsegna):
        eliminazione = evento.tipo == "eliminazione_consegna"
        if evento.operazione != (
            "ELIMINAZIONE" if eliminazione else "MODIFICA"
        ):
            raise ValueError(
                "Operazione incompatibile con la revisione di consegna"
            )
        if evento.snapshot.attiva is not (not eliminazione):
            raise ValueError(
                "Lo stato dello snapshot non coincide con l'operazione"
            )
        _verifica_campi_modificati(
            evento.campi_modificati,
            evento.snapshot.model_dump(mode="python"),
            _TIPI_CONSEGNA,
            evento.operazione,
        )
    elif isinstance(evento, EventoRevisioneJolly):
        eliminazione = evento.tipo == "eliminazione_jolly"
        if evento.operazione != (
            "ELIMINAZIONE" if eliminazione else "MODIFICA"
        ):
            raise ValueError(
                "Operazione incompatibile con la revisione di jolly"
            )
        if evento.snapshot.attiva is not (not eliminazione):
            raise ValueError(
                "Lo stato dello snapshot non coincide con l'operazione"
            )
        _verifica_campi_modificati(
            evento.campi_modificati,
            evento.snapshot.model_dump(mode="python"),
            _TIPI_JOLLY,
            evento.operazione,
        )
    elif isinstance(evento, EventoRevisioneBonusManuale):
        eliminazione = evento.tipo == "eliminazione_bonus_manuale"
        if evento.operazione != (
            "ELIMINAZIONE" if eliminazione else "MODIFICA"
        ):
            raise ValueError(
                "Operazione incompatibile con la revisione di bonus manuale"
            )
        if evento.snapshot.attiva is not (not eliminazione):
            raise ValueError(
                "Lo stato dello snapshot non coincide con l'operazione"
            )
        _verifica_campi_modificati(
            evento.campi_modificati,
            evento.snapshot.model_dump(mode="python"),
            _TIPI_BONUS,
            evento.operazione,
        )
    elif isinstance(evento, EventoRevisioneGara):
        if evento.operazione != "MODIFICA":
            raise ValueError("La revisione della gara deve essere una modifica")
        if evento.tipo == "revisione_bonus_ordine" and set(
            evento.campi_modificati
        ) != {"bonus_punti_per_ordine_risposte_corrette"}:
            raise ValueError("La revisione dei bonus d'ordine è specializzata")
        if evento.tipo == "revisione_superbonus" and set(
            evento.campi_modificati
        ) != {"bonus_punti_per_soluzione_completa"}:
            raise ValueError("La revisione del superbonus è specializzata")
        _verifica_campi_modificati(
            evento.campi_modificati,
            evento.snapshot.model_dump(mode="python"),
            _TIPI_CONFIGURAZIONE,
            evento.operazione,
        )
    elif isinstance(evento, EventoRevisioneProblema):
        eliminazione = evento.tipo == "eliminazione_problema"
        if evento.operazione != (
            "ELIMINAZIONE" if eliminazione else "MODIFICA"
        ):
            raise ValueError(
                "Operazione incompatibile con la revisione di problema"
            )
        _verifica_campi_modificati(
            evento.campi_modificati,
            evento.snapshot.model_dump(mode="python"),
            _TIPI_PROBLEMA,
            evento.operazione,
        )
    elif isinstance(evento, EventoRevisioneSquadra):
        eliminazione = evento.tipo == "eliminazione_squadra"
        if evento.operazione != (
            "ELIMINAZIONE" if eliminazione else "MODIFICA"
        ):
            raise ValueError(
                "Operazione incompatibile con la revisione di squadra"
            )
        _verifica_campi_modificati(
            evento.campi_modificati,
            evento.snapshot.model_dump(mode="python"),
            _TIPI_SQUADRA,
            evento.operazione,
        )
    elif isinstance(evento, EventoRevisioneMultiariaProblemi):
        if evento.operazione != "MODIFICA":
            raise ValueError(
                "Una revisione multiaria di problemi deve modificare"
            )
        for elemento in evento.elementi:
            _verifica_campi_modificati(
                elemento.campi_modificati,
                elemento.snapshot.model_dump(mode="python"),
                _TIPI_PROBLEMA,
                evento.operazione,
            )
    elif isinstance(evento, EventoRevisioneMultiariaSquadre):
        if evento.operazione != "MODIFICA":
            raise ValueError(
                "Una revisione multiaria di squadre deve modificare"
            )
        for elemento in evento.elementi:
            _verifica_campi_modificati(
                elemento.campi_modificati,
                elemento.snapshot.model_dump(mode="python"),
                _TIPI_SQUADRA,
                evento.operazione,
            )


def _confronta_punti(primo: PuntoRisposta, secondo: PuntoRisposta) -> int:
    """Confronta punti risolti con le coordinate disponibili."""
    if primo.sequenza is not None and secondo.sequenza is not None:
        if primo.sequenza != secondo.sequenza:
            return -1 if primo.sequenza < secondo.sequenza else 1
    if primo.tempo is None or secondo.tempo is None:
        return 0
    if primo.tempo == secondo.tempo:
        return 0
    return -1 if primo.tempo < secondo.tempo else 1


def _verifica_predecessore_locale(
    predecessore: str,
    sequenza: int,
    sequenze_precedenti: set[int],
    punto_iniziale: PuntoRisposta | None,
    consenti_definizione: bool,
    risorsa: object,
    sequenze_per_risorsa: dict[int, set[object]],
) -> None:
    """Verifica forma, ordine e base locale di un predecessore."""
    numero = _numero_predecessore(predecessore)
    if numero is None:
        if not consenti_definizione:
            raise ValueError("Una definizione non può essere predecessore qui")
        return
    if numero >= sequenza:
        raise ValueError("Il predecessore deve precedere la revisione")
    if numero in sequenze_precedenti:
        _verifica_predecessore_risorsa(numero, risorsa, sequenze_per_risorsa)
        return
    if (
        punto_iniziale is None
        or punto_iniziale.sequenza is None
        or numero > punto_iniziale.sequenza
    ):
        raise ValueError("Il predecessore non è presente nel documento")


def _verifica_predecessore_risorsa(
    numero: int, risorsa: object, sequenze_per_risorsa: dict[int, set[object]]
) -> None:
    """Verifica che una sequenza nota appartenga alla stessa risorsa."""
    if risorsa not in sequenze_per_risorsa[numero]:
        raise ValueError("Il predecessore appartiene a un'altra risorsa")


class ContatoriSquadra(ModelloJson):
    """Contributi aggregati di una squadra in un problema."""

    risposte_corrette: int
    risposte_errate: int
    punti_problema: int
    penalita_punti_per_risposte_errate: int
    sequenza_prima_risposta_corretta: int | None
    bonus_punti_per_ordine_risposte_corrette: int
    ha_jolly: bool | None
    jolly_utilizzato: bool
    punteggio_per_premio: int | None


class ClassificaSquadra(ModelloJson):
    """Riga completa della classifica delle squadre."""

    posizione: int = pydantic.Field(ge=1)
    squadra: str
    punti_iniziali: int
    punti_problemi: int
    penalita_punti_per_risposte_errate: int
    bonus_punti_per_ordine_risposte_corrette: int
    bonus_punti_per_soluzione_completa: int
    bonus_manuali: int
    punteggio_totale: int
    premio_assegnato: bool
    premio_problema: str | None
    punteggio_premio: int | None


class StatoProblema(ModelloJson):
    """Stato corrente di un problema in una vista."""

    problema: str
    squadra: str
    risolto: bool
    risposte_errate: int
    ha_jolly: bool | None
    jolly_utilizzato: bool


class ContatoriProblema(ModelloJson):
    """Contatori completi di un problema e delle squadre."""

    problema: str
    valore_iniziale: int
    risposte_corrette: int
    risposte_errate: int
    incremento_punti_per_risposte_errate: int
    crescita_punti_per_tempo: int
    per_squadra: dict[str, ContatoriSquadra]


class PunteggioProblema(ModelloJson):
    """Valore e stato di punteggio di un problema."""

    problema: str
    num: int
    nome: str
    valore_problema: int
    bonus_punti_per_ordine_risposte_corrette: int
    bloccato: bool


class Viste(ModelloJson):
    """Le quattro viste complete associate a un punto della cronologia."""

    classifica_squadre: list[ClassificaSquadra]
    stato_problemi: list[StatoProblema]
    contatori_problemi: list[ContatoriProblema]
    punteggi_problemi: list[PunteggioProblema]

    @pydantic.model_validator(mode="after")
    def verifica_identita(self) -> typing.Self:
        """Rifiuta identità duplicate già presenti nello snapshot."""
        _verifica_identita_snapshot(self)
        return self


class ModificaClassifica(ModelloJson):
    """Modifica parziale di una riga della classifica."""

    squadra: str
    posizione: int | None = None
    punti_iniziali: int | None = None
    punti_problemi: int | None = None
    penalita_punti_per_risposte_errate: int | None = None
    bonus_punti_per_ordine_risposte_corrette: int | None = None
    bonus_punti_per_soluzione_completa: int | None = None
    bonus_manuali: int | None = None
    punteggio_totale: int | None = None
    premio_assegnato: bool | None = None
    premio_problema: str | None = None
    punteggio_premio: int | None = None

    @pydantic.model_serializer(mode="wrap")
    def serializza(
        self, handler: typing.Callable[[typing.Self], object]
    ) -> object:
        """Serializza solo l'identità e i campi esplicitamente modificati."""
        risultato = typing.cast("dict[str, object]", handler(self))
        return {
            campo: valore
            for campo, valore in risultato.items()
            if campo == "squadra" or campo in self.model_fields_set
        }


class ModificaStato(ModelloJson):
    """Modifica parziale di una riga dello stato dei problemi."""

    problema: str
    squadra: str
    risolto: bool | None = None
    risposte_errate: int | None = None
    ha_jolly: bool | None = None
    jolly_utilizzato: bool | None = None

    @pydantic.model_serializer(mode="wrap")
    def serializza(
        self, handler: typing.Callable[[typing.Self], object]
    ) -> object:
        """Serializza solo l'identità e i campi esplicitamente modificati."""
        risultato = typing.cast("dict[str, object]", handler(self))
        return {
            campo: valore
            for campo, valore in risultato.items()
            if campo in {"problema", "squadra"}
            or campo in self.model_fields_set
        }


class ModificaContatori(ModelloJson):
    """Modifica parziale dei contatori di un problema."""

    problema: str
    valore_iniziale: int | None = None
    risposte_corrette: int | None = None
    risposte_errate: int | None = None
    incremento_punti_per_risposte_errate: int | None = None
    crescita_punti_per_tempo: int | None = None

    @pydantic.model_serializer(mode="wrap")
    def serializza(
        self, handler: typing.Callable[[typing.Self], object]
    ) -> object:
        """Serializza solo l'identità e i campi esplicitamente modificati."""
        risultato = typing.cast("dict[str, object]", handler(self))
        return {
            campo: valore
            for campo, valore in risultato.items()
            if campo == "problema" or campo in self.model_fields_set
        }


class ModificaPunteggio(ModelloJson):
    """Modifica parziale di una riga dei punteggi."""

    problema: str
    num: int | None = None
    nome: str | None = None
    valore_problema: int | None = None
    bonus_punti_per_ordine_risposte_corrette: int | None = None
    bloccato: bool | None = None

    @pydantic.model_serializer(mode="wrap")
    def serializza(
        self, handler: typing.Callable[[typing.Self], object]
    ) -> object:
        """Serializza solo l'identità e i campi esplicitamente modificati."""
        risultato = typing.cast("dict[str, object]", handler(self))
        return {
            campo: valore
            for campo, valore in risultato.items()
            if campo == "problema" or campo in self.model_fields_set
        }


class VariazionePerSquadra(ModelloJson):
    """Aggiornamenti delle sotto-righe dei contatori."""

    aggiorna: dict[str, ContatoriSquadra] = pydantic.Field(default_factory=dict)
    rimuovi: list[str] = pydantic.Field(default_factory=list)

    @pydantic.model_validator(mode="after")
    def verifica_operazioni(self) -> typing.Self:
        """Rifiuta operazioni duplicate o incompatibili."""
        if len(self.rimuovi) != len(set(self.rimuovi)):
            raise ValueError(
                "La variazione per squadra rimuove una sotto-riga duplicata"
            )
        if set(self.aggiorna).intersection(self.rimuovi):
            raise ValueError(
                "La variazione per squadra aggiorna e rimuove la stessa "
                "sotto-riga"
            )
        return self

    @pydantic.model_serializer(mode="wrap")
    def serializza(
        self, handler: typing.Callable[[typing.Self], object]
    ) -> object:
        """Serializza soltanto le sotto-righe aggiornate."""
        risultato = typing.cast("dict[str, object]", handler(self))
        return {
            campo: valore
            for campo, valore in risultato.items()
            if valore not in (None, [], {})
        }


class VariazioneClassifica(ModelloJson):
    """Variazioni della classifica indicizzate dalla squadra."""

    aggiungi: list[ClassificaSquadra] = pydantic.Field(default_factory=list)
    modifica: list[ModificaClassifica] = pydantic.Field(default_factory=list)
    rimuovi: list[str] = pydantic.Field(default_factory=list)
    ordine: list[str] | None = None

    @pydantic.model_serializer(mode="wrap")
    def serializza(
        self, handler: typing.Callable[[typing.Self], object]
    ) -> object:
        """Serializza soltanto le operazioni non vuote."""
        risultato = typing.cast("dict[str, object]", handler(self))
        return {
            campo: valore
            for campo, valore in risultato.items()
            if valore not in (None, [])
        }


class VariazioneStato(ModelloJson):
    """Variazioni dello stato indicizzate da problema e squadra."""

    aggiungi: list[StatoProblema] = pydantic.Field(default_factory=list)
    modifica: list[ModificaStato] = pydantic.Field(default_factory=list)
    rimuovi: list[list[str]] = pydantic.Field(default_factory=list)
    ordine: list[list[str]] | None = None

    @pydantic.model_serializer(mode="wrap")
    def serializza(
        self, handler: typing.Callable[[typing.Self], object]
    ) -> object:
        """Serializza soltanto le operazioni non vuote."""
        risultato = typing.cast("dict[str, object]", handler(self))
        return {
            campo: valore
            for campo, valore in risultato.items()
            if valore not in (None, [])
        }


class VariazioneContatori(ModelloJson):
    """Variazioni dei contatori e delle sotto-righe per squadra."""

    aggiungi: list[ContatoriProblema] = pydantic.Field(default_factory=list)
    modifica: list[ModificaContatori] = pydantic.Field(default_factory=list)
    rimuovi: list[str] = pydantic.Field(default_factory=list)
    ordine: list[str] | None = None
    per_squadra: dict[str, VariazionePerSquadra] = pydantic.Field(
        default_factory=dict
    )

    @pydantic.model_serializer(mode="wrap")
    def serializza(
        self, handler: typing.Callable[[typing.Self], object]
    ) -> object:
        """Serializza soltanto le operazioni non vuote."""
        risultato = typing.cast("dict[str, object]", handler(self))
        return {
            campo: valore
            for campo, valore in risultato.items()
            if valore not in (None, [], {})
        }


class VariazionePunteggi(ModelloJson):
    """Variazioni dei punteggi indicizzate dal problema."""

    aggiungi: list[PunteggioProblema] = pydantic.Field(default_factory=list)
    modifica: list[ModificaPunteggio] = pydantic.Field(default_factory=list)
    rimuovi: list[str] = pydantic.Field(default_factory=list)
    ordine: list[str] | None = None

    @pydantic.model_serializer(mode="wrap")
    def serializza(
        self, handler: typing.Callable[[typing.Self], object]
    ) -> object:
        """Serializza soltanto le operazioni non vuote."""
        risultato = typing.cast("dict[str, object]", handler(self))
        return {
            campo: valore
            for campo, valore in risultato.items()
            if valore not in (None, [])
        }


class VariazioniViste(ModelloJson):
    """Variazioni tipizzate rispetto alle viste dell'elemento precedente."""

    classifica_squadre: VariazioneClassifica | None = None
    stato_problemi: VariazioneStato | None = None
    contatori_problemi: VariazioneContatori | None = None
    punteggi_problemi: VariazionePunteggi | None = None

    @pydantic.model_serializer(mode="wrap")
    def serializza(
        self, handler: typing.Callable[[typing.Self], object]
    ) -> object:
        """Serializza soltanto le variazioni di vista presenti."""
        risultato = typing.cast("dict[str, object]", handler(self))
        return {
            campo: valore
            for campo, valore in risultato.items()
            if valore is not None
        }


class Cronologia(ModelloJson):
    """Evento con snapshot iniziale o variazioni delle viste."""

    evento: Evento
    viste: Viste | None = None
    variazioni_viste: VariazioniViste | None = None

    @pydantic.model_validator(mode="after")
    def verifica_rappresentazione(self) -> typing.Self:
        """Richiede esattamente uno snapshot oppure un delta."""
        if (self.viste is None) == (self.variazioni_viste is None):
            raise ValueError(
                "Ogni elemento deve contenere esattamente uno snapshot o "
                "un insieme di variazioni"
            )
        return self

    @pydantic.model_serializer(mode="wrap")
    def serializza(
        self, handler: typing.Callable[[typing.Self], object]
    ) -> object:
        """Omette il ramo di rappresentazione non utilizzato."""
        risultato = typing.cast("dict[str, object]", handler(self))
        return {
            campo: valore
            for campo, valore in risultato.items()
            if valore is not None
        }


class CronologiaSorgente(ModelloJson):
    """Evento del livello sorgente, privo delle viste derivate."""

    evento: Evento


def _verifica_unicita_jolly_nella_cronologia(
    cronologia: typing.Sequence[Cronologia | CronologiaSorgente], completo: bool
) -> None:
    """Verifica l'unicità dei jolly effettivi lungo la cronologia."""
    squadra_per_jolly: dict[str, str | None] = {}
    for elemento in cronologia:
        evento = elemento.evento
        if isinstance(evento, EventoJolly):
            if evento.riferimento in squadra_per_jolly:
                raise ValueError("Il jolly originario è duplicato")
            if any(
                evento.squadra == squadra
                for squadra in squadra_per_jolly.values()
                if squadra is not None
            ):
                raise ValueError(
                    "Una squadra non può avere più di un jolly effettivo"
                )
            squadra_per_jolly[evento.riferimento] = evento.squadra
            continue
        if not isinstance(evento, EventoRevisioneJolly):
            continue
        riferimento = evento.riferimento_evento_originale
        if riferimento not in squadra_per_jolly:
            if completo:
                raise ValueError(
                    "La revisione di jolly precede il jolly originario"
                )
        squadra = (
            None
            if evento.operazione == "ELIMINAZIONE" or not evento.snapshot.attiva
            else evento.snapshot.squadra
        )
        if any(
            squadra == altra_squadra
            for altro, altra_squadra in squadra_per_jolly.items()
            if (
                altro != riferimento
                and squadra is not None
                and altra_squadra is not None
            )
        ):
            raise ValueError(
                "Una squadra non può avere più di un jolly effettivo"
            )
        squadra_per_jolly[riferimento] = squadra


type VariazioneLista = (
    VariazioneClassifica
    | VariazioneStato
    | VariazioneContatori
    | VariazionePunteggi
)
type RigaConProblema = (
    ContatoriProblema
    | ModificaContatori
    | PunteggioProblema
    | ModificaPunteggio
)


def _identita_classifica(riga: ModelloJson) -> object:
    return typing.cast("ClassificaSquadra | ModificaClassifica", riga).squadra


def _identita_stato(riga: ModelloJson) -> object:
    valore = typing.cast("StatoProblema | ModificaStato", riga)
    return valore.problema, valore.squadra


def _identita_problema(riga: ModelloJson) -> object:
    return typing.cast("RigaConProblema", riga).problema


def _verifica_identita_uniche(
    identita: typing.Iterable[object], descrizione: str
) -> set[object]:
    """Verifica che una collezione di identità non contenga duplicati."""
    valori = list(identita)
    risultato = set(valori)
    if len(risultato) != len(valori):
        raise ValueError(f"{descrizione} contiene identità duplicate")
    return risultato


def _verifica_identita_snapshot(viste: Viste) -> None:
    """Verifica le identità delle righe di uno snapshot completo."""
    _verifica_identita_uniche(
        (_identita_classifica(riga) for riga in viste.classifica_squadre),
        "La classifica dello snapshot",
    )
    _verifica_identita_uniche(
        (_identita_stato(riga) for riga in viste.stato_problemi),
        "Lo stato dello snapshot",
    )
    _verifica_identita_uniche(
        (_identita_problema(riga) for riga in viste.contatori_problemi),
        "I contatori dello snapshot",
    )
    _verifica_identita_uniche(
        (_identita_problema(riga) for riga in viste.punteggi_problemi),
        "I punteggi dello snapshot",
    )


def _dati_modificati(
    precedente: ModelloJson,
    corrente: ModelloJson,
    campi_identita: set[str],
    campi_esclusi: set[str] | None = None,
) -> dict[str, object]:
    esclusi = set() if campi_esclusi is None else campi_esclusi
    dati_precedenti = precedente.model_dump(mode="python")
    dati_correnti = corrente.model_dump(mode="python")
    return {
        campo: valore
        for campo, valore in dati_correnti.items()
        if (
            campo not in campi_identita
            and campo not in esclusi
            and valore != dati_precedenti[campo]
        )
    }


def _variazione_lista[RigaJson: ModelloJson](
    precedente: typing.Sequence[RigaJson],
    corrente: typing.Sequence[RigaJson],
    identita: typing.Callable[[RigaJson], object],
    modello_modifica: type[ModelloJson],
    modello_variazione: type[ModelloJson],
) -> ModelloJson:
    vecchie = {identita(riga): riga for riga in precedente}
    nuove = {identita(riga): riga for riga in corrente}
    aggiunte = [
        riga.model_dump(mode="python")
        for riga in corrente
        if identita(riga) not in vecchie
    ]
    modifiche: list[dict[str, object]] = []
    for riga in corrente:
        chiave = identita(riga)
        if chiave in vecchie:
            differenze = _dati_modificati(
                vecchie[chiave],
                riga,
                {"problema", "squadra"}
                if modello_modifica is ModificaStato
                else {"squadra"}
                if modello_modifica is ModificaClassifica
                else {"problema"},
                {"per_squadra"}
                if modello_modifica is ModificaContatori
                else set(),
            )
            if differenze:
                if modello_modifica is ModificaStato:
                    chiavi = {
                        "problema": typing.cast("tuple[str, str]", chiave)[0],
                        "squadra": typing.cast("tuple[str, str]", chiave)[1],
                    }
                elif modello_modifica is ModificaClassifica:
                    chiavi = {"squadra": typing.cast("str", chiave)}
                else:
                    chiavi = {"problema": typing.cast("str", chiave)}
                modifiche.append({**chiavi, **differenze})
    rimosse: list[object] = [
        identita(riga) for riga in precedente if identita(riga) not in nuove
    ]
    ordine_precedente = [identita(riga) for riga in precedente]
    ordine_corrente = [identita(riga) for riga in corrente]
    ordine: list[object] | None = None
    if ordine_precedente != ordine_corrente:
        ordine = list(ordine_corrente)
    if modello_modifica is ModificaStato:
        rimosse = [
            list(typing.cast("tuple[str, str]", chiave)) for chiave in rimosse
        ]
        ordine = (
            [list(typing.cast("tuple[str, str]", chiave)) for chiave in ordine]
            if ordine is not None
            else None
        )
    return modello_variazione.model_validate(
        {
            "aggiungi": aggiunte,
            "modifica": [
                modello_modifica.model_validate(dati) for dati in modifiche
            ],
            "rimuovi": rimosse,
            "ordine": ordine,
        }
    )


def _variazione_contatori(
    precedente: list[ContatoriProblema], corrente: list[ContatoriProblema]
) -> VariazioneContatori:
    base = typing.cast(
        "VariazioneContatori",
        _variazione_lista(
            precedente,
            corrente,
            _identita_problema,
            ModificaContatori,
            VariazioneContatori,
        ),
    )
    vecchie = {riga.problema: riga for riga in precedente}
    variazioni_squadre: dict[str, VariazionePerSquadra] = {}
    for riga in corrente:
        precedente_riga = vecchie.get(riga.problema)
        if precedente_riga is None:
            continue
        vecchie_squadre = precedente_riga.per_squadra
        nuove_squadre = riga.per_squadra
        variazione = VariazionePerSquadra(
            aggiorna={
                riferimento: dati
                for riferimento, dati in nuove_squadre.items()
                if riferimento not in vecchie_squadre
                or dati != vecchie_squadre[riferimento]
            },
            rimuovi=[
                riferimento
                for riferimento in vecchie_squadre
                if riferimento not in nuove_squadre
            ],
        )
        if variazione.aggiorna or variazione.rimuovi:
            variazioni_squadre[riga.problema] = variazione
    base.per_squadra = variazioni_squadre
    return base


def calcola_variazioni(precedente: Viste, corrente: Viste) -> VariazioniViste:
    """Costruisce variazioni tipizzate confrontando due viste complete."""
    classifica = typing.cast(
        "VariazioneClassifica",
        _variazione_lista(
            precedente.classifica_squadre,
            corrente.classifica_squadre,
            _identita_classifica,
            ModificaClassifica,
            VariazioneClassifica,
        ),
    )
    stato = typing.cast(
        "VariazioneStato",
        _variazione_lista(
            precedente.stato_problemi,
            corrente.stato_problemi,
            _identita_stato,
            ModificaStato,
            VariazioneStato,
        ),
    )
    punteggi = typing.cast(
        "VariazionePunteggi",
        _variazione_lista(
            precedente.punteggi_problemi,
            corrente.punteggi_problemi,
            _identita_problema,
            ModificaPunteggio,
            VariazionePunteggi,
        ),
    )
    contatori = _variazione_contatori(
        precedente.contatori_problemi, corrente.contatori_problemi
    )

    def vuota(variazione: ModelloJson) -> bool:
        return (
            all(
                not valore
                for nome in ("aggiungi", "modifica", "rimuovi", "per_squadra")
                if (valore := getattr(variazione, nome, None)) is not None
            )
            and getattr(variazione, "ordine", None) is None
        )

    return VariazioniViste(
        classifica_squadre=None if vuota(classifica) else classifica,
        stato_problemi=None if vuota(stato) else stato,
        contatori_problemi=None if vuota(contatori) else contatori,
        punteggi_problemi=None if vuota(punteggi) else punteggi,
    )


def _applica_lista[RigaJson: ModelloJson](
    precedente: typing.Sequence[RigaJson],
    variazione: VariazioneLista,
    identita: typing.Callable[[ModelloJson], object],
    modello_riga: type[RigaJson],
) -> list[RigaJson]:
    if (
        not variazione.aggiungi
        and not variazione.modifica
        and not variazione.rimuovi
        and variazione.ordine is None
    ):
        return list(precedente)
    identita_precedenti = [identita(riga) for riga in precedente]
    chiavi_precedenti = _verifica_identita_uniche(
        identita_precedenti, "La vista precedente"
    )
    dati: dict[object, RigaJson] = {identita(riga): riga for riga in precedente}
    aggiunte = typing.cast("list[ModelloJson]", variazione.aggiungi)
    modifiche = typing.cast("list[ModelloJson]", variazione.modifica)
    rimosse = typing.cast("list[object]", variazione.rimuovi)
    ordine = typing.cast("list[object] | None", variazione.ordine)
    chiavi_aggiunte = _verifica_identita_uniche(
        (identita(riga) for riga in aggiunte), "Le aggiunte della variazione"
    )
    chiavi_modificate = _verifica_identita_uniche(
        (identita(riga) for riga in modifiche), "Le modifiche della variazione"
    )
    chiavi_rimosse_lista = [
        tuple(chiave) if isinstance(chiave, list) else chiave
        for chiave in rimosse
    ]
    chiavi_rimosse = _verifica_identita_uniche(
        chiavi_rimosse_lista, "Le rimozioni della variazione"
    )
    if chiavi_aggiunte.intersection(chiavi_modificate | chiavi_rimosse):
        raise ValueError(
            "La variazione combina operazioni incompatibili sulla stessa riga"
        )
    if chiavi_modificate.intersection(chiavi_rimosse):
        raise ValueError("La variazione modifica e rimuove la stessa riga")
    for riga in aggiunte:
        chiave = identita(riga)
        if chiave in dati:
            raise ValueError("La variazione aggiunge una riga già presente")
        dati[chiave] = modello_riga.model_validate(
            riga.model_dump(mode="python")
        )
    for riga in modifiche:
        chiave = identita(riga)
        if chiave not in chiavi_precedenti:
            raise ValueError("La variazione modifica una riga inesistente")
        aggiornamento = riga.model_dump(mode="python", exclude_unset=True)
        aggiornamento.pop("squadra", None)
        aggiornamento.pop("problema", None)
        dati[chiave] = modello_riga.model_validate(
            {**dati[chiave].model_dump(mode="python"), **aggiornamento}
        )
    for chiave in chiavi_rimosse:
        if chiave not in dati:
            raise ValueError("La variazione rimuove una riga inesistente")
        del dati[chiave]
    if ordine is None:
        ordine = [
            identita(riga)
            for riga in precedente
            if identita(riga) not in chiavi_rimosse
        ]
        ordine.extend(identita(riga) for riga in aggiunte)
    ordine_normalizzato = [
        tuple(chiave) if isinstance(chiave, list) else chiave
        for chiave in ordine
    ]
    _verifica_identita_uniche(ordine_normalizzato, "L'ordine della variazione")
    if set(ordine_normalizzato) != set(dati):
        raise ValueError("L'ordine della variazione non coincide con le righe")
    return [dati[chiave] for chiave in ordine_normalizzato]


def _applica_contatori(
    precedente: Viste, variazione: VariazioneContatori
) -> list[ContatoriProblema]:
    if (
        not variazione.aggiungi
        and not variazione.modifica
        and not variazione.rimuovi
        and variazione.ordine is None
        and not variazione.per_squadra
    ):
        return list(precedente.contatori_problemi)
    righe = _applica_lista(
        precedente.contatori_problemi,
        variazione,
        _identita_problema,
        ContatoriProblema,
    )
    variazioni = variazione.per_squadra
    problemi_risultanti = {riga.problema for riga in righe}
    problemi_variati = set(variazioni)
    if not problemi_variati.issubset(problemi_risultanti):
        raise ValueError(
            "La variazione per squadra indica un problema inesistente"
        )
    risultato: list[ContatoriProblema] = []
    for riga in righe:
        cambiamento = variazioni.get(riga.problema)
        if cambiamento is None:
            risultato.append(riga)
            continue
        per_squadra = dict(riga.per_squadra)
        for riferimento, dati in cambiamento.aggiorna.items():
            per_squadra[riferimento] = ContatoriSquadra.model_validate(
                dati.model_dump(mode="python")
            )
        for riferimento in cambiamento.rimuovi:
            if riferimento not in per_squadra:
                raise ValueError(
                    "La variazione rimuove una squadra inesistente"
                )
            del per_squadra[riferimento]
        risultato.append(
            ContatoriProblema.model_validate(
                {**riga.model_dump(mode="python"), "per_squadra": per_squadra}
            )
        )
    return risultato


def applica_variazioni(precedente: Viste, variazioni: VariazioniViste) -> Viste:
    """Applica variazioni, riusando le righe immutate e validando le nuove."""
    return Viste(
        classifica_squadre=(
            precedente.classifica_squadre
            if variazioni.classifica_squadre is None
            else _applica_lista(
                precedente.classifica_squadre,
                variazioni.classifica_squadre,
                _identita_classifica,
                ClassificaSquadra,
            )
        ),
        stato_problemi=(
            precedente.stato_problemi
            if variazioni.stato_problemi is None
            else _applica_lista(
                precedente.stato_problemi,
                variazioni.stato_problemi,
                _identita_stato,
                StatoProblema,
            )
        ),
        contatori_problemi=(
            precedente.contatori_problemi
            if variazioni.contatori_problemi is None
            else _applica_contatori(precedente, variazioni.contatori_problemi)
        ),
        punteggi_problemi=(
            precedente.punteggi_problemi
            if variazioni.punteggi_problemi is None
            else _applica_lista(
                precedente.punteggi_problemi,
                variazioni.punteggi_problemi,
                _identita_problema,
                PunteggioProblema,
            )
        ),
    )


def ricostruisci_viste(
    cronologia: typing.Iterable[Cronologia],
) -> typing.Iterator[Viste]:
    """Ricostruisce progressivamente le viste della cronologia."""
    iteratore = iter(cronologia)
    try:
        primo = next(iteratore)
    except StopIteration:
        return
    if primo.viste is None:
        raise ValueError("La cronologia deve iniziare con uno snapshot")
    precedente = primo.viste
    yield precedente
    for elemento in iteratore:
        if elemento.variazioni_viste is None:
            raise ValueError("Gli elementi successivi devono essere delta")
        precedente = applica_variazioni(precedente, elemento.variazioni_viste)
        yield precedente


def _verifica_riferimenti_viste(
    viste: Viste, riferimenti_squadre: set[str], riferimenti_problemi: set[str]
) -> None:
    """Verifica i riferimenti locali delle quattro viste derivate."""
    for riga in viste.classifica_squadre:
        if riga.squadra not in riferimenti_squadre:
            raise ValueError("La classifica indica una squadra inesistente")
        if (
            riga.premio_problema is not None
            and riga.premio_problema not in riferimenti_problemi
        ):
            raise ValueError("La classifica indica un problema inesistente")
    for riga in viste.stato_problemi:
        if (
            riga.problema not in riferimenti_problemi
            or riga.squadra not in riferimenti_squadre
        ):
            raise ValueError(
                "Lo stato dei problemi indica riferimenti inesistenti"
            )
    for riga in viste.contatori_problemi:
        if riga.problema not in riferimenti_problemi:
            raise ValueError("I contatori indicano un problema inesistente")
        if any(
            squadra not in riferimenti_squadre for squadra in riga.per_squadra
        ):
            raise ValueError("I contatori indicano una squadra inesistente")
    for riga in viste.punteggi_problemi:
        if riga.problema not in riferimenti_problemi:
            raise ValueError("I punteggi indicano un problema inesistente")


def _riferimenti_usati_da_evento(evento: object) -> set[str]:
    """Restituisce le risorse usate direttamente da un evento persistente."""
    if isinstance(evento, (EventoConsegna, EventoJolly)):
        return {evento.squadra, evento.problema}
    if isinstance(evento, EventoBonusManuale):
        return {evento.squadra}
    if isinstance(evento, (EventoRevisioneConsegna, EventoRevisioneJolly)):
        return {evento.snapshot.squadra, evento.snapshot.problema}
    if isinstance(evento, EventoRevisioneBonusManuale):
        return {evento.snapshot.squadra}
    if isinstance(evento, EventoRevisioneProblema):
        return {evento.problema}
    if isinstance(evento, EventoRevisioneSquadra):
        return {evento.squadra}
    if isinstance(evento, EventoRevisioneMultiariaProblemi):
        return {elemento.problema for elemento in evento.elementi}
    if isinstance(evento, EventoRevisioneMultiariaSquadre):
        return {elemento.squadra for elemento in evento.elementi}
    return set()


def _tempo_sospensione_aperta(
    persistenti: typing.Sequence[Evento], sequenza: int
) -> dt.timedelta | None:
    """Restituisce il tempo congelato da una sospensione aperta."""
    tempo_congelato: dt.timedelta | None = None
    sospensione_aperta = False
    for evento in persistenti:
        if (
            evento.sequenza is None
            or evento.sequenza > sequenza
            or not isinstance(evento, EventoStato)
        ):
            continue
        if evento.tipo == "sospensione":
            tempo_congelato = evento.tempo_gara
            sospensione_aperta = True
        elif evento.tipo == "ripresa":
            sospensione_aperta = False
            tempo_congelato = None
    return tempo_congelato if sospensione_aperta else None


def _verifica_tempo_sospensione(
    persistenti: typing.Sequence[Evento],
    sequenza: int,
    tempo: dt.timedelta | None,
    descrizione: str,
) -> None:
    """Verifica il tempo di un punto durante una sospensione aperta."""
    tempo_congelato = _tempo_sospensione_aperta(persistenti, sequenza)
    if tempo_congelato is not None and tempo != tempo_congelato:
        raise ValueError(
            f"Il tempo di {descrizione} non coincide con la sospensione aperta"
        )


def _verifica_metadati_creazione_completi(
    documento: object, persistenti: typing.Sequence[Evento]
) -> None:
    """Verifica la coerenza locale dei punti di creazione originari."""
    documento = typing.cast("DocumentoJsonBase", documento)
    per_sequenza = {
        evento.sequenza: evento
        for evento in persistenti
        if evento.sequenza is not None
    }
    ultima_sequenza = max(per_sequenza, default=0)
    avvii = [
        evento.sequenza
        for evento in persistenti
        if isinstance(evento, EventoStato) and evento.tipo == "avvio"
    ]
    usi: dict[str, list[int]] = {}
    for evento in persistenti:
        sequenza_evento = typing.cast("int", evento.sequenza)
        for riferimento in _riferimenti_usati_da_evento(evento):
            usi.setdefault(riferimento, []).append(sequenza_evento)
    tempo_finale = documento.punto_finale.tempo
    for definizione in [*documento.squadre, *documento.problemi]:
        sequenza = definizione.sequenza_creazione
        tempo = definizione.tempo_creazione
        if sequenza > ultima_sequenza:
            raise ValueError(
                f"La creazione di {definizione.riferimento} "
                "supera la cronologia rappresentata"
            )
        evento_creazione = per_sequenza.get(sequenza)
        if sequenza == 0:
            if tempo is not None:
                raise ValueError(
                    f"La creazione di {definizione.riferimento} "
                    "non può avere un tempo prima dell'avvio"
                )
        elif evento_creazione is None:
            raise ValueError(
                f"La sequenza di creazione di {definizione.riferimento} "
                "non appartiene alla cronologia"
            )
        elif tempo is None:
            if any(sequenza_avvio <= sequenza for sequenza_avvio in avvii):
                raise ValueError(
                    f"La creazione di {definizione.riferimento} "
                    "deve avere un tempo dopo l'avvio"
                )
        else:
            if not any(sequenza_avvio <= sequenza for sequenza_avvio in avvii):
                raise ValueError(
                    f"La creazione di {definizione.riferimento} "
                    "ha un tempo definito prima dell'avvio"
                )
            tempo_registrazione = typing.cast(
                "EventoBase", evento_creazione
            ).tempo_registrazione
            if tempo_registrazione is not None and tempo < tempo_registrazione:
                raise ValueError(
                    f"Il tempo di creazione di {definizione.riferimento} "
                    "precede la cronologia"
                )
            tempi_successivi = [
                evento.tempo_registrazione
                for evento in persistenti
                if isinstance(evento, EventoBase)
                and evento.sequenza is not None
                and evento.sequenza > sequenza
                and evento.tempo_registrazione is not None
            ]
            tempo_successivo = min(tempi_successivi, default=None)
            if tempo_successivo is not None and tempo > tempo_successivo:
                raise ValueError(
                    f"Il tempo di creazione di {definizione.riferimento} "
                    "supera la cronologia successiva"
                )
            _verifica_tempo_sospensione(
                persistenti,
                sequenza,
                tempo,
                f"creazione di {definizione.riferimento}",
            )
        if (
            tempo is not None
            and tempo_finale is not None
            and tempo > tempo_finale
        ):
            raise ValueError(
                f"La creazione di {definizione.riferimento} "
                "segue il punto finale"
            )
        if any(
            sequenza_evento <= sequenza
            for sequenza_evento in usi.get(definizione.riferimento, [])
        ):
            raise ValueError(
                f"La creazione di {definizione.riferimento} "
                "è successiva a un evento che la utilizza"
            )


def _verifica_metadati_creazione_incrementali(documento: object) -> None:
    """Verifica i limiti dei metadati disponibili nel delta."""
    documento = typing.cast("DocumentoJsonBase", documento)
    punto_iniziale = typing.cast("PuntoRisposta", documento.punto_iniziale)
    sequenza_x = punto_iniziale.sequenza
    tempo_x = punto_iniziale.tempo
    sequenza_y = documento.punto_finale.sequenza
    tempo_y = documento.punto_finale.tempo
    for definizione in [*documento.squadre, *documento.problemi]:
        sequenza = definizione.sequenza_creazione
        tempo = definizione.tempo_creazione
        if sequenza == 0 and tempo is not None:
            raise ValueError(
                f"La creazione di {definizione.riferimento} "
                "con sequenza zero deve avere tempo nullo"
            )
        if sequenza_y is not None and sequenza > sequenza_y:
            raise ValueError(
                f"La creazione di {definizione.riferimento} "
                "supera il punto finale dell'incrementale"
            )
        if tempo is not None and tempo_y is not None and tempo > tempo_y:
            raise ValueError(
                f"La creazione di {definizione.riferimento} "
                "supera il tempo finale dell'incrementale"
            )
        if sequenza_x is None:
            continue
        if sequenza > sequenza_x:
            raise ValueError(
                f"La creazione di {definizione.riferimento} "
                "è successiva al punto X"
            )
        if sequenza < sequenza_x:
            if tempo is not None and tempo_x is not None and tempo > tempo_x:
                raise ValueError(
                    f"La creazione di {definizione.riferimento} "
                    "è temporalmente successiva al punto X"
                )
            continue
        if (
            sequenza_x == 0
            and tempo is None
            and tempo_x in {None, dt.timedelta()}
        ):
            continue
        if tempo is None or tempo_x is None or tempo >= tempo_x:
            raise ValueError(
                f"La creazione di {definizione.riferimento} "
                "è ambigua rispetto al punto X"
            )


class DocumentoJsonBase[TipoCronologia: (Cronologia, CronologiaSorgente)](
    ModelloJson
):
    """Campi e invarianti condivisi dai due livelli JSON interni."""

    formato: typing.Literal["mersenne"]
    versione_formato: typing.Literal[1]
    esportato_il: Timestamp
    modalita: typing.Literal["completo", "incrementale"]
    punto_iniziale: PuntoRisposta | None = None
    punto_finale: PuntoRisposta
    gara: GaraIniziale
    squadre: list[SquadraIniziale]
    problemi: list[ProblemaIniziale]
    cronologia: list[TipoCronologia]

    _versione_stretta = pydantic.field_validator(
        "versione_formato", mode="before"
    )(_verifica_versione_stretta)

    @pydantic.model_validator(mode="after")
    def verifica_documento(self) -> typing.Self:
        """Verifica le invarianti strutturali del documento."""
        _verifica_dati_senza_identificativi_fisici(self.model_dump())
        _verifica_identita_uniche(
            (squadra.identita for squadra in self.squadre),
            "Le identità delle squadre nella gara",
        )
        _verifica_identita_uniche(
            (problema.identita for problema in self.problemi),
            "Le identità dei problemi nella gara",
        )
        if self.modalita == "incrementale" and self.punto_iniziale is None:
            raise ValueError(
                "Un documento incrementale deve contenere punto_iniziale"
            )
        if self.modalita == "completo" and self.punto_iniziale is not None:
            raise ValueError(
                "Un documento completo non deve contenere punto_iniziale"
            )
        if self.modalita == "completo" and self.punto_finale.sequenza is None:
            raise ValueError(
                "Un documento completo deve contenere la sequenza del "
                "punto finale risolto"
            )
        riferimenti_squadre = {risorsa.riferimento for risorsa in self.squadre}
        riferimenti_problemi = {
            risorsa.riferimento for risorsa in self.problemi
        }
        if len(riferimenti_squadre) != len(self.squadre):
            raise ValueError(
                "I riferimenti logici delle squadre non sono unici"
            )
        if len(riferimenti_problemi) != len(self.problemi):
            raise ValueError("I riferimenti logici dei problemi non sono unici")
        numeri_squadre = [risorsa.num for risorsa in self.squadre]
        numeri_problemi = [risorsa.num for risorsa in self.problemi]
        chiavi_squadre = [risorsa.chiave_sorteggio for risorsa in self.squadre]
        if len(chiavi_squadre) != len(set(chiavi_squadre)):
            raise ValueError(
                "Le chiavi di sorteggio delle squadre non sono uniche"
            )
        if len(numeri_squadre) != len(set(numeri_squadre)):
            raise ValueError("I numeri originari delle squadre non sono unici")
        if len(numeri_problemi) != len(set(numeri_problemi)):
            raise ValueError("I numeri originari dei problemi non sono unici")
        riferimenti = [*riferimenti_squadre, *riferimenti_problemi]
        if len(riferimenti) != len(set(riferimenti)):
            raise ValueError(
                "I riferimenti logici delle risorse non sono unici"
            )

        persistenti = [
            elemento.evento
            for elemento in self.cronologia
            if elemento.evento.persistente
        ]
        riferimenti_eventi_originari = {
            evento.riferimento
            for evento in persistenti
            if isinstance(
                evento, (EventoConsegna, EventoJolly, EventoBonusManuale)
            )
        }
        sequenze = [evento.sequenza for evento in persistenti]
        if len(sequenze) != len(set(sequenze)):
            raise ValueError("Le sequenze persistenti non sono uniche")
        if sequenze != sorted(sequenze):
            raise ValueError("Le sequenze persistenti non sono ordinate")
        if persistenti and self.punto_finale.sequenza != sequenze[-1]:
            raise ValueError(
                "Il punto finale non coincide con l'ultima sequenza persistente"
            )
        if not persistenti and self.modalita == "completo":
            if self.punto_finale.sequenza not in (None, 0):
                raise ValueError(
                    "Un documento completo senza eventi persistenti non "
                    "può raggiungere una sequenza positiva"
                )
            if (
                self.punto_finale.sequenza == 0
                and self.punto_finale.tempo is not None
            ):
                raise ValueError(
                    "Il tempo zero richiede un evento di avvio persistito"
                )
        if self.modalita == "completo":
            _verifica_metadati_creazione_completi(self, persistenti)
        else:
            _verifica_metadati_creazione_incrementali(self)
        if (
            self.punto_iniziale is not None
            and _confronta_punti(self.punto_iniziale, self.punto_finale) > 0
        ):
            raise ValueError("Il punto iniziale non può seguire quello finale")
        ultimo_punto: PuntoRisposta | None = None
        sequenze_precedenti: set[int] = set()
        sequenze_per_risorsa: dict[int, set[object]] = {}
        catena_gara = object()
        for elemento in self.cronologia:
            evento = elemento.evento
            _verifica_evento_locale(evento)
            if isinstance(evento, EventoConsegna):
                if (
                    evento.squadra not in riferimenti_squadre
                    or evento.problema not in riferimenti_problemi
                ):
                    raise ValueError(
                        "La consegna indica una squadra o un problema "
                        "inesistente"
                    )
            elif isinstance(evento, EventoJolly):
                if (
                    evento.squadra not in riferimenti_squadre
                    or evento.problema not in riferimenti_problemi
                    or evento.riferimento_evento_originale != evento.riferimento
                ):
                    raise ValueError("Il jolly indica riferimenti incoerenti")
            elif isinstance(evento, EventoBonusManuale):
                if (
                    evento.squadra not in riferimenti_squadre
                    or evento.riferimento_evento_originale != evento.riferimento
                ):
                    raise ValueError(
                        "Il bonus manuale indica riferimenti incoerenti"
                    )
            elif isinstance(evento, EventoRevisioneConsegna):
                if (
                    (
                        self.modalita == "completo"
                        and evento.riferimento_evento_originale
                        not in riferimenti_eventi_originari
                    )
                    or evento.snapshot.riferimento
                    != evento.riferimento_evento_originale
                    or evento.snapshot.squadra not in riferimenti_squadre
                    or evento.snapshot.problema not in riferimenti_problemi
                ):
                    raise ValueError("La revisione di consegna è incoerente")
            elif isinstance(evento, EventoRevisioneJolly):
                if (
                    (
                        self.modalita == "completo"
                        and evento.riferimento_evento_originale
                        not in riferimenti_eventi_originari
                    )
                    or evento.snapshot.riferimento
                    != evento.riferimento_evento_originale
                    or evento.snapshot.squadra not in riferimenti_squadre
                    or evento.snapshot.problema not in riferimenti_problemi
                ):
                    raise ValueError("La revisione di jolly è incoerente")
            elif isinstance(evento, EventoRevisioneBonusManuale):
                if (
                    (
                        self.modalita == "completo"
                        and evento.riferimento_evento_originale
                        not in riferimenti_eventi_originari
                    )
                    or evento.snapshot.riferimento
                    != evento.riferimento_evento_originale
                    or evento.snapshot.squadra not in riferimenti_squadre
                ):
                    raise ValueError(
                        "La revisione di bonus manuale è incoerente"
                    )
            if (
                ultimo_punto is not None
                and _confronta_punti(ultimo_punto, evento.punto) > 0
            ):
                raise ValueError(
                    "Gli elementi della cronologia non sono ordinati"
                )
            ultimo_punto = evento.punto
            if evento.persistente:
                if evento.punto.tempo != evento.tempo_registrazione:
                    raise ValueError(
                        "Il punto non coincide col tempo di registrazione"
                    )
                if isinstance(evento, EventoStato) and (
                    evento.tempo_gara != evento.punto.tempo
                ):
                    raise ValueError(
                        "Lo stato non coincide col punto di registrazione"
                    )
            else:
                if evento.sequenza is not None:
                    raise ValueError(
                        "Un evento virtuale non può consumare sequenza"
                    )
                if evento.punto.sequenza is not None and (
                    (self.modalita == "completo" and not persistenti)
                    or (persistenti and evento.punto.sequenza > max(sequenze))
                    or (
                        not persistenti
                        and self.punto_finale.sequenza is not None
                        and evento.punto.sequenza > self.punto_finale.sequenza
                    )
                ):
                    raise ValueError(
                        "Un aggiornamento virtuale supera il punto persistente"
                    )
                if (
                    self.punto_iniziale is not None
                    and _confronta_punti(evento.punto, self.punto_iniziale) <= 0
                ):
                    raise ValueError(
                        "L'evento virtuale è fuori dall'intervallo"
                    )
            if self.modalita == "incrementale":
                if _confronta_punti(evento.punto, self.punto_finale) > 0:
                    raise ValueError("L'evento è oltre il punto finale")
                if (
                    self.punto_iniziale is not None
                    and _confronta_punti(evento.punto, self.punto_iniziale) <= 0
                ):
                    raise ValueError(
                        "L'evento è fuori dall'intervallo incrementale"
                    )
            if isinstance(evento, EventoRevisioneProblema):
                _verifica_predecessore_locale(
                    evento.predecessore,
                    evento.sequenza,
                    sequenze_precedenti,
                    self.punto_iniziale,
                    True,
                    evento.problema,
                    sequenze_per_risorsa,
                )
                if evento.problema not in riferimenti_problemi:
                    raise ValueError(
                        "La revisione indica un problema inesistente"
                    )
                problema = next(
                    risorsa
                    for risorsa in self.problemi
                    if risorsa.riferimento == evento.problema
                )
                if (
                    evento.riferimento_evento_originale != evento.problema
                    or evento.snapshot.riferimento != evento.problema
                    or evento.snapshot.num_originario != problema.num
                ):
                    raise ValueError("Lo snapshot non corrisponde al problema")
                if (
                    evento.predecessore.startswith("DEF:")
                    and int(evento.predecessore[4:]) != problema.num
                ):
                    raise ValueError(
                        "La definizione non corrisponde al problema"
                    )
            elif isinstance(evento, EventoRevisioneSquadra):
                _verifica_predecessore_locale(
                    evento.predecessore,
                    evento.sequenza,
                    sequenze_precedenti,
                    self.punto_iniziale,
                    True,
                    evento.squadra,
                    sequenze_per_risorsa,
                )
                if evento.squadra not in riferimenti_squadre:
                    raise ValueError(
                        "La revisione indica una squadra inesistente"
                    )
                squadra = next(
                    risorsa
                    for risorsa in self.squadre
                    if risorsa.riferimento == evento.squadra
                )
                if (
                    evento.riferimento_evento_originale != evento.squadra
                    or evento.snapshot.riferimento != evento.squadra
                    or evento.snapshot.num_originario != squadra.num
                ):
                    raise ValueError("Lo snapshot non corrisponde alla squadra")
                if (
                    evento.predecessore.startswith("DEF:")
                    and int(evento.predecessore[4:]) != squadra.num
                ):
                    raise ValueError(
                        "La definizione non corrisponde alla squadra"
                    )
            elif isinstance(evento, EventoRevisioneMultiariaProblemi):
                for elemento_multiario in evento.elementi:
                    _verifica_predecessore_locale(
                        elemento_multiario.predecessore,
                        evento.sequenza,
                        sequenze_precedenti,
                        self.punto_iniziale,
                        True,
                        elemento_multiario.problema,
                        sequenze_per_risorsa,
                    )
                    if elemento_multiario.problema not in riferimenti_problemi:
                        raise ValueError(
                            "La revisione indica un problema inesistente"
                        )
                    problema = next(
                        risorsa
                        for risorsa in self.problemi
                        if risorsa.riferimento == elemento_multiario.problema
                    )
                    if (
                        elemento_multiario.riferimento_evento_originale
                        != elemento_multiario.problema
                        or elemento_multiario.snapshot.riferimento
                        != elemento_multiario.problema
                        or elemento_multiario.snapshot.num_originario
                        != problema.num
                    ):
                        raise ValueError(
                            "Lo snapshot multiario non corrisponde"
                        )
                    if (
                        elemento_multiario.predecessore.startswith("DEF:")
                        and int(elemento_multiario.predecessore[4:])
                        != problema.num
                    ):
                        raise ValueError(
                            "La definizione non corrisponde al problema"
                        )
            elif isinstance(evento, EventoRevisioneMultiariaSquadre):
                for elemento_multiario in evento.elementi:
                    _verifica_predecessore_locale(
                        elemento_multiario.predecessore,
                        evento.sequenza,
                        sequenze_precedenti,
                        self.punto_iniziale,
                        True,
                        elemento_multiario.squadra,
                        sequenze_per_risorsa,
                    )
                    if elemento_multiario.squadra not in riferimenti_squadre:
                        raise ValueError(
                            "La revisione indica una squadra inesistente"
                        )
                    squadra = next(
                        risorsa
                        for risorsa in self.squadre
                        if risorsa.riferimento == elemento_multiario.squadra
                    )
                    if (
                        elemento_multiario.riferimento_evento_originale
                        != elemento_multiario.squadra
                        or elemento_multiario.snapshot.riferimento
                        != elemento_multiario.squadra
                        or elemento_multiario.snapshot.num_originario
                        != squadra.num
                    ):
                        raise ValueError(
                            "Lo snapshot multiario non corrisponde"
                        )
                    if (
                        elemento_multiario.predecessore.startswith("DEF:")
                        and int(elemento_multiario.predecessore[4:])
                        != squadra.num
                    ):
                        raise ValueError(
                            "La definizione non corrisponde alla squadra"
                        )
            elif isinstance(evento, EventoRevisioneOperativa):
                if evento.riferimento_evento_originale == "":
                    raise ValueError(
                        "Il riferimento dell'evento originario è vuoto"
                    )
                if evento.riferimento_revisione_precedente is not None:
                    _verifica_predecessore_locale(
                        evento.riferimento_revisione_precedente,
                        evento.sequenza,
                        sequenze_precedenti,
                        self.punto_iniziale,
                        False,
                        evento.riferimento_evento_originale,
                        sequenze_per_risorsa,
                    )
            elif isinstance(evento, EventoRevisioneGara):
                if evento.riferimento_revisione_precedente is not None:
                    _verifica_predecessore_locale(
                        evento.riferimento_revisione_precedente,
                        evento.sequenza,
                        sequenze_precedenti,
                        self.punto_iniziale,
                        False,
                        catena_gara,
                        sequenze_per_risorsa,
                    )
            if evento.persistente:
                sequenze_precedenti.add(evento.sequenza)
                risorse: set[object]
                if isinstance(
                    evento, (EventoConsegna, EventoJolly, EventoBonusManuale)
                ):
                    risorse = {evento.riferimento}
                elif isinstance(evento, EventoRevisioneOperativa):
                    risorse = {evento.riferimento_evento_originale}
                elif isinstance(evento, EventoRevisioneProblema):
                    risorse = {evento.problema}
                elif isinstance(evento, EventoRevisioneSquadra):
                    risorse = {evento.squadra}
                elif isinstance(evento, EventoRevisioneMultiariaProblemi):
                    risorse = {
                        elemento.problema for elemento in evento.elementi
                    }
                elif isinstance(evento, EventoRevisioneMultiariaSquadre):
                    risorse = {elemento.squadra for elemento in evento.elementi}
                elif isinstance(evento, EventoRevisioneGara):
                    risorse = {catena_gara}
                else:
                    risorse = set()
                sequenze_per_risorsa[evento.sequenza] = risorse
            if evento.persistente and evento.punto.sequenza != evento.sequenza:
                raise ValueError(
                    "Il punto dell'evento non coincide con la sua sequenza"
                )

        _verifica_unicita_jolly_nella_cronologia(
            self.cronologia, self.modalita == "completo"
        )

        riferimenti_eventi = [
            evento.riferimento
            for evento in persistenti
            if hasattr(evento, "riferimento")
        ]
        if len(riferimenti_eventi) != len(set(riferimenti_eventi)):
            raise ValueError("I riferimenti logici degli eventi non sono unici")

        if (
            persistenti
            and ultimo_punto is not None
            and ultimo_punto.tempo is not None
            and self.punto_finale.tempo is None
        ):
            raise ValueError("Il punto finale deve contenere il tempo risolto")
        if (
            self.modalita == "incrementale"
            and self.punto_iniziale is not None
            and self.punto_iniziale.tempo is not None
            and self.punto_finale.tempo is None
        ):
            raise ValueError("Il punto finale deve contenere il tempo risolto")
        if (
            persistenti
            and ultimo_punto is not None
            and _confronta_punti(ultimo_punto, self.punto_finale) > 0
        ):
            raise ValueError("Il punto finale precede la cronologia")
        if (
            self.modalita == "completo"
            and self.punto_finale.tempo is not None
            and not any(
                isinstance(evento, EventoStato) and evento.tipo == "avvio"
                for evento in persistenti
            )
        ):
            raise ValueError(
                "Il punto finale non può avere un tempo prima dell'avvio"
            )
        return self

    @pydantic.model_validator(mode="after")
    def verifica_linearita_e_completezza(self) -> typing.Self:
        """Verifica teste, terminalità e coordinate locali delle catene."""
        punto_iniziale = self.punto_iniziale
        persistenti = [
            elemento.evento
            for elemento in self.cronologia
            if elemento.evento.persistente
        ]
        sequenze = [evento.sequenza for evento in persistenti]
        if self.modalita == "completo" and persistenti:
            if sequenze[0] != 1 or any(
                secondo != primo + 1
                for primo, secondo in itertools.pairwise(sequenze)
            ):
                raise ValueError("Le sequenze persistenti non sono consecutive")
        if self.modalita == "incrementale":
            punto_iniziale_risolto = typing.cast(
                "PuntoRisposta", punto_iniziale
            )
            iniziale = punto_iniziale_risolto.sequenza
            finale = self.punto_finale.sequenza
            if iniziale is not None and finale is not None:
                differenza = finale - iniziale
                consecutivo = (
                    differenza >= 0
                    and len(sequenze) == differenza
                    and (
                        not sequenze
                        or (
                            sequenze[0] == iniziale + 1
                            and sequenze[-1] == finale
                            and all(
                                secondo == primo + 1
                                for primo, secondo in itertools.pairwise(
                                    sequenze
                                )
                            )
                        )
                    )
                )
                if not consecutivo:
                    raise ValueError(
                        "Le sequenze persistenti non coprono l'intervallo"
                    )

        origini: dict[str, tuple[str, int]] = {}
        for evento in persistenti:
            if isinstance(evento, EventoConsegna):
                origini[evento.riferimento] = ("consegna", evento.sequenza)
            elif isinstance(evento, EventoJolly):
                origini[evento.riferimento] = ("jolly", evento.sequenza)
            elif isinstance(evento, EventoBonusManuale):
                origini[evento.riferimento] = ("bonus_manuale", evento.sequenza)

        catena_gara = object()
        teste: dict[object, str | None] = {
            risorsa.riferimento: f"DEF:{risorsa.num}"
            for risorsa in [*self.problemi, *self.squadre]
        }
        teste[catena_gara] = None
        viste: set[object] = set()
        terminali: set[object] = set()
        sequenze_precedenti: set[int] = set()
        risorse_per_sequenza: dict[int, set[object]] = {}
        ultima_registrazione: dt.timedelta | None = None
        tempo_definito = (
            punto_iniziale is not None and punto_iniziale.tempo is not None
        )
        ultimo_tempo_punto: dt.timedelta | None = (
            punto_iniziale.tempo if punto_iniziale is not None else None
        )
        ultima_sequenza_persistente = (
            punto_iniziale.sequenza if punto_iniziale is not None else None
        )

        def verifica_testa(risorsa: object, predecessore: str | None) -> None:
            def rifiuta_testa() -> typing.NoReturn:
                raise ValueError(
                    "Il predecessore iniziale non è la testa valida"
                )

            if risorsa in terminali:
                raise ValueError("La catena ha già una eliminazione terminale")
            prima_revisione_locale = risorsa not in viste
            testa = teste.get(risorsa)
            if not prima_revisione_locale:
                if predecessore != testa:
                    rifiuta_testa()
                return
            if testa is None and predecessore is None:
                return
            if predecessore == testa:
                return
            if self.modalita == "incrementale" and predecessore is not None:
                numero = _numero_predecessore(predecessore)
                if (
                    numero is not None
                    and punto_iniziale is not None
                    and punto_iniziale.sequenza is not None
                    and numero <= punto_iniziale.sequenza
                ):
                    return
            rifiuta_testa()

        def registra(sequenza: int, risorse: set[object]) -> None:
            sequenze_precedenti.add(sequenza)
            risorse_per_sequenza[sequenza] = set(risorse)
            for risorsa in risorse:
                teste[risorsa] = f"PROT:{sequenza}"
                viste.add(risorsa)

        if self.cronologia and isinstance(self.cronologia[0], Cronologia):
            for viste_complete in ricostruisci_viste(
                typing.cast("list[Cronologia]", self.cronologia)
            ):
                _verifica_riferimenti_viste(
                    viste_complete,
                    {risorsa.riferimento for risorsa in self.squadre},
                    {risorsa.riferimento for risorsa in self.problemi},
                )
        for _indice, elemento in enumerate(self.cronologia):
            evento = elemento.evento
            if evento.persistente:
                if evento.tempo_registrazione is not None:
                    if (
                        ultima_registrazione is not None
                        and evento.tempo_registrazione < ultima_registrazione
                    ):
                        raise ValueError(
                            "I tempi di registrazione non sono ordinati"
                        )
                    ultima_registrazione = evento.tempo_registrazione
                ultima_sequenza_persistente = evento.sequenza

            if (
                evento.punto.tempo is not None
                and ultimo_tempo_punto is not None
                and evento.punto.tempo < ultimo_tempo_punto
            ):
                raise ValueError("I tempi dei punti non sono ordinati")
            if evento.punto.tempo is None and tempo_definito:
                raise ValueError(
                    "Un tempo di gara definito non può tornare nullo"
                )
            if evento.punto.tempo is not None:
                ultimo_tempo_punto = evento.punto.tempo
                tempo_definito = True

            if not evento.persistente:
                if evento.punto.sequenza != ultima_sequenza_persistente:
                    raise ValueError(
                        "L'aggiornamento virtuale non coincide con l'ultima "
                        "sequenza persistente"
                    )
                continue

            risorse_evento: set[object] = set()
            if isinstance(
                evento, (EventoConsegna, EventoJolly, EventoBonusManuale)
            ):
                risorse_evento = {evento.riferimento}
            elif isinstance(evento, EventoRevisioneOperativa):
                origine = origini.get(evento.riferimento_evento_originale)
                if origine is not None:
                    famiglia, _sequenza_origine = origine
                    if isinstance(evento, EventoRevisioneConsegna):
                        famiglia_attesa = "consegna"
                    elif isinstance(evento, EventoRevisioneJolly):
                        famiglia_attesa = "jolly"
                    else:
                        famiglia_attesa = "bonus_manuale"
                    if famiglia != famiglia_attesa:
                        raise ValueError(
                            "L'evento originario non appartiene alla revisione"
                        )
                if isinstance(evento, EventoRevisioneConsegna) and (
                    evento.tempo_gara != evento.snapshot.tempo_gara
                    or evento.corretta != evento.snapshot.corretta
                ):
                    raise ValueError(
                        "La revisione di consegna non coincide con lo snapshot"
                    )
                if (
                    isinstance(
                        evento,
                        (EventoRevisioneJolly, EventoRevisioneBonusManuale),
                    )
                    and evento.tempo_gara != evento.snapshot.tempo_gara
                ):
                    raise ValueError(
                        "La revisione operativa non coincide con lo snapshot"
                    )
                predecessore = evento.riferimento_revisione_precedente
                if predecessore is None:
                    raise ValueError(
                        "Una revisione operativa deve avere predecessore"
                    )
                _verifica_predecessore_locale(
                    predecessore,
                    evento.sequenza,
                    sequenze_precedenti,
                    punto_iniziale,
                    False,
                    evento.riferimento_evento_originale,
                    risorse_per_sequenza,
                )
                verifica_testa(
                    evento.riferimento_evento_originale, predecessore
                )
                risorse_evento = {evento.riferimento_evento_originale}
                if evento.operazione == "ELIMINAZIONE":
                    terminali.update(risorse_evento)
            elif isinstance(evento, EventoRevisioneGara):
                predecessore = evento.riferimento_revisione_precedente
                if predecessore is not None:
                    _verifica_predecessore_locale(
                        predecessore,
                        evento.sequenza,
                        sequenze_precedenti,
                        punto_iniziale,
                        False,
                        catena_gara,
                        risorse_per_sequenza,
                    )
                verifica_testa(catena_gara, predecessore)
                risorse_evento = {catena_gara}
            elif isinstance(evento, EventoRevisioneProblema):
                _verifica_predecessore_locale(
                    evento.predecessore,
                    evento.sequenza,
                    sequenze_precedenti,
                    punto_iniziale,
                    True,
                    evento.problema,
                    risorse_per_sequenza,
                )
                verifica_testa(evento.problema, evento.predecessore)
                risorse_evento = {evento.problema}
                if evento.operazione == "ELIMINAZIONE":
                    terminali.update(risorse_evento)
            elif isinstance(evento, EventoRevisioneSquadra):
                _verifica_predecessore_locale(
                    evento.predecessore,
                    evento.sequenza,
                    sequenze_precedenti,
                    punto_iniziale,
                    True,
                    evento.squadra,
                    risorse_per_sequenza,
                )
                verifica_testa(evento.squadra, evento.predecessore)
                risorse_evento = {evento.squadra}
                if evento.operazione == "ELIMINAZIONE":
                    terminali.update(risorse_evento)
            elif isinstance(evento, EventoRevisioneMultiariaProblemi):
                risorse_evento = {
                    elemento_multiario.problema
                    for elemento_multiario in evento.elementi
                }
                for elemento_multiario in evento.elementi:
                    _verifica_predecessore_locale(
                        elemento_multiario.predecessore,
                        evento.sequenza,
                        sequenze_precedenti,
                        punto_iniziale,
                        True,
                        elemento_multiario.problema,
                        risorse_per_sequenza,
                    )
                for elemento_multiario in evento.elementi:
                    verifica_testa(
                        elemento_multiario.problema,
                        elemento_multiario.predecessore,
                    )
            elif isinstance(evento, EventoRevisioneMultiariaSquadre):
                risorse_evento = {
                    elemento_multiario.squadra
                    for elemento_multiario in evento.elementi
                }
                for elemento_multiario in evento.elementi:
                    _verifica_predecessore_locale(
                        elemento_multiario.predecessore,
                        evento.sequenza,
                        sequenze_precedenti,
                        punto_iniziale,
                        True,
                        elemento_multiario.squadra,
                        risorse_per_sequenza,
                    )
                for elemento_multiario in evento.elementi:
                    verifica_testa(
                        elemento_multiario.squadra,
                        elemento_multiario.predecessore,
                    )
            if isinstance(
                evento, (EventoConsegna, EventoJolly, EventoBonusManuale)
            ):
                registra(evento.sequenza, risorse_evento)
            elif isinstance(evento, EventoStato):
                registra(evento.sequenza, set())
            else:
                registra(evento.sequenza, risorse_evento)
        if self.punto_finale.sequenza is not None:
            _verifica_tempo_sospensione(
                persistenti,
                self.punto_finale.sequenza,
                self.punto_finale.tempo,
                "punto finale",
            )
        return self

    @pydantic.model_serializer(mode="wrap")
    def serializza_documento(
        self, handler: typing.Callable[[typing.Self], object]
    ) -> object:
        """Omette il punto iniziale nullo nei documenti completi."""
        risultato = typing.cast("dict[str, object]", handler(self))
        if self.modalita == "completo":
            risultato.pop("punto_iniziale", None)
        return risultato


class DocumentoJsonNativo(DocumentoJsonBase[Cronologia]):
    """Documento JSON arricchito completo o incrementale, senza dati ORM."""


class DocumentoJsonSorgenteModello(DocumentoJsonBase[CronologiaSorgente]):
    """Documento interno con dati sorgente e cronologia senza viste."""


def _documento_sorgente_da_arricchito(
    documento: DocumentoJsonNativo,
) -> DocumentoJsonSorgenteModello:
    """Rimuove le viste da un documento già ricostruito e lo rivalida."""
    dati = documento.model_dump(mode="python")
    dati["cronologia"] = [
        {"evento": elemento.evento.model_dump(mode="python")}
        for elemento in documento.cronologia
    ]
    return DocumentoJsonSorgenteModello.model_validate(dati)


class DocumentoJsonSorgente:
    """Contenitore interno di dati sorgente già validati.

    Il journal non trasporta le viste. L'importatore condiviso riceve quindi
    una rappresentazione tipizzata priva delle viste derivate e ricalcola le
    proiezioni dal backend.
    """

    def __init__(
        self,
        documento: DocumentoJsonNativo | DocumentoJsonSorgenteModello,
        righe_journal: tuple[str, ...] = (),
        virtuali_journal: tuple[object, ...] = (),
    ) -> None:
        """Conserva il documento sorgente e i dati testuali del journal."""
        if isinstance(documento, DocumentoJsonSorgenteModello):
            self.documento = DocumentoJsonSorgenteModello.model_validate(
                documento.model_dump(mode="python")
            )
        else:
            self.documento = _documento_sorgente_da_arricchito(documento)
        self.righe_journal = righe_journal
        self.virtuali_journal = virtuali_journal


def valida_documento_json(valore: str | bytes) -> DocumentoJsonNativo:
    """Valida e restituisce un documento JSON nativo."""
    return DocumentoJsonNativo.model_validate_json(valore)
