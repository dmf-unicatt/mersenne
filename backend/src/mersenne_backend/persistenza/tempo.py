# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Stati temporali persistenti di una gara."""

import datetime as dt
import enum
import typing

import tortoise.backends.base.client
import tortoise.fields
import tortoise.models

import mersenne_backend.dominio.punto_gara
import mersenne_backend.dominio.tempo
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.punto_gara
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra


class TipoStatoGara(enum.StrEnum):
    """Transizione temporale registrata per una gara."""

    AVVIO = "avvio"
    SOSPENSIONE = "sospensione"
    RIPRESA = "ripresa"
    TERMINE = "termine"
    FINE_INSERIMENTO_JOLLY = "fine_inserimento_jolly"


class StatoGara(tortoise.models.Model):
    """Stato immutabile nella cronologia temporale della gara."""

    id = tortoise.fields.IntField(primary_key=True)
    gara = tortoise.fields.ForeignKeyField(
        "modelli.Gara",
        related_name="stati",
        on_delete=tortoise.fields.OnDelete.CASCADE,
    )
    amministratore = tortoise.fields.ForeignKeyField(
        "modelli.Utente",
        related_name="stati_gara_amministrati",
        null=True,
        on_delete=tortoise.fields.OnDelete.RESTRICT,
    )
    tipo = tortoise.fields.CharEnumField(TipoStatoGara, max_length=32)
    avvenuto_il = tortoise.fields.DatetimeField()
    sequenza = tortoise.fields.IntField()
    creato_il = tortoise.fields.DatetimeField(auto_now_add=True)

    class Meta(tortoise.models.Model.Meta):
        """Vincoli della cronologia degli stati della gara."""

        unique_together = (("gara", "sequenza"),)


# Unica sorgente delle famiglie persistenti che partecipano alla cronologia
# temporale.  Deve essere condivisa da tutte le risoluzioni dei punti.
_MODELLI_TIMESTAMP = (
    (mersenne_backend.persistenza.bonus_manuale.BonusManuale, "creato_il"),
    (
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale,
        "creata_il",
    ),
    (mersenne_backend.persistenza.consegna.Consegna, "consegnata_il"),
    (mersenne_backend.persistenza.consegna.RevisioneConsegna, "creata_il"),
    (mersenne_backend.persistenza.gara.RevisioneGara, "creata_il"),
    (mersenne_backend.persistenza.jolly.Jolly, "creato_il"),
    (mersenne_backend.persistenza.jolly.RevisioneJolly, "creata_il"),
    (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema,
        "creata_il",
    ),
    (
        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema,
        "creata_il",
    ),
    (mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra, "creata_il"),
    (
        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra,
        "creata_il",
    ),
    (StatoGara, "avvenuto_il"),
)


def _verifica_sequenza_non_negativa(sequenza: int) -> None:
    """Rifiuta coordinate di cronologia impossibili."""
    if sequenza < 0:
        raise ValueError("La sequenza del punto non può essere negativa")


async def cronologia_dominio(
    gara_id: int,
    limite_sequenza: int | None = None,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
) -> mersenne_backend.dominio.tempo.CronologiaGara:
    """Ricostruisce la cronologia temporale immutabile della gara."""
    query_stati = StatoGara.filter(gara_id=gara_id).order_by("sequenza")
    if connessione is not None:
        query_stati = query_stati.using_db(connessione)
    stati = await query_stati
    if limite_sequenza is not None:
        stati = [stato for stato in stati if stato.sequenza <= limite_sequenza]
    return cronologia_dominio_da_stati(stati)


def cronologia_dominio_da_stati(
    stati: typing.Iterable[StatoGara],
) -> mersenne_backend.dominio.tempo.CronologiaGara:
    """Costruisce la cronologia a partire da stati già acquisiti."""
    inizio = None
    sospensioni: list[mersenne_backend.dominio.tempo.SospensioneGara] = []
    terminata = False
    for stato in stati:
        if stato.tipo is TipoStatoGara.AVVIO:
            inizio = stato.avvenuto_il
        elif stato.tipo is TipoStatoGara.SOSPENSIONE:
            sospensioni.append(
                mersenne_backend.dominio.tempo.SospensioneGara(
                    inizio=stato.avvenuto_il, fine=None
                )
            )
        elif stato.tipo is TipoStatoGara.RIPRESA:
            if not sospensioni or sospensioni[-1].fine is not None:
                raise ValueError("La ripresa non corrisponde a una sospensione")
            sospensione = sospensioni[-1]
            sospensioni[-1] = mersenne_backend.dominio.tempo.SospensioneGara(
                inizio=sospensione.inizio, fine=stato.avvenuto_il
            )
        elif stato.tipo is TipoStatoGara.TERMINE:
            terminata = True
    return mersenne_backend.dominio.tempo.CronologiaGara(
        inizio=inizio, sospensioni=tuple(sospensioni), terminata=terminata
    )


async def istante_a_sequenza(
    gara_id: int,
    limite_sequenza: int,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
) -> dt.datetime | None:
    """Restituisce l'istante dell'ultimo evento entro una sequenza."""
    record_timestamp: list[dt.datetime] = []
    for modello, campo_timestamp in _MODELLI_TIMESTAMP:
        query = modello.filter(
            gara_id=gara_id, sequenza__lte=limite_sequenza
        ).order_by(f"-{campo_timestamp}")
        if connessione is not None:
            query = query.using_db(connessione)
        record = await query.first()
        if record is not None:
            record_timestamp.append(record.__dict__[campo_timestamp])
    return max(record_timestamp) if record_timestamp else None


async def risolvi_punto_gara(
    gara_id: int,
    punto_gara: mersenne_backend.dominio.punto_gara.PuntoGara | None,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
) -> mersenne_backend.persistenza.punto_gara.PuntoGara:
    """Risolve un punto di proiezione senza accettare limiti indipendenti."""
    if punto_gara is None or (
        punto_gara.sequenza is None and punto_gara.tempo is None
    ):
        istante = dt.datetime.now(dt.UTC)
        cronologia = await cronologia_dominio(gara_id, connessione=connessione)
        return mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=None,
            tempo=mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
                cronologia, istante
            ),
        )
    if punto_gara.sequenza is not None:
        _verifica_sequenza_non_negativa(punto_gara.sequenza)
        sequenza = await (
            mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get_or_none(
                gara_id=gara_id
            )
        )
        if connessione is not None:
            sequenza = await (
                mersenne_backend.persistenza.sequenza_gara.SequenzaGara.filter(
                    gara_id=gara_id
                )
                .using_db(connessione)
                .first()
            )
        ultima = 0 if sequenza is None else sequenza.ultima
        if sequenza is None:
            ultime_sequenze: list[int] = []
            for modello, _campo_timestamp in _MODELLI_TIMESTAMP:
                query = modello.filter(gara_id=gara_id)
                if connessione is not None:
                    query = query.using_db(connessione)
                valori = await query.order_by("-sequenza").values_list(
                    "sequenza", flat=True
                )
                if valori:
                    ultime_sequenze.append(typing.cast("int", valori[0]))
            ultima = max(ultime_sequenze, default=0)
        if punto_gara.sequenza > ultima:
            raise ValueError("La sequenza del punto non è stata raggiunta")
        istante = await istante_a_sequenza(
            gara_id, punto_gara.sequenza, connessione=connessione
        )
        cronologia = await cronologia_dominio(
            gara_id,
            limite_sequenza=punto_gara.sequenza,
            connessione=connessione,
        )
        tempo_calcolato = (
            None
            if istante is None
            else mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
                cronologia, istante
            )
        )
        if punto_gara.tempo is not None:
            tempo_richiesto = punto_gara.tempo
            if (
                tempo_calcolato is not None
                and tempo_richiesto < tempo_calcolato
            ):
                raise ValueError(
                    "Sequenza e tempo del punto di gara non sono coerenti"
                )
            if tempo_calcolato is None:
                raise ValueError("Una gara non iniziata non ha tempo di gara")
            else:
                istante_richiesto = mersenne_backend.dominio.tempo.calcola_istante_da_tempo_di_gara(  # noqa: E501
                    cronologia, tempo_richiesto
                )
                timestamp_successivo = await _timestamp_successivo(
                    gara_id, punto_gara.sequenza, istante_richiesto, connessione
                )
                if timestamp_successivo:
                    raise ValueError(
                        "Il tempo del punto raggiunge una sequenza successiva"
                    )
                tempo_risolto = (
                    mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
                        cronologia, istante_richiesto
                    )
                )
                if tempo_risolto != tempo_richiesto:
                    raise ValueError(
                        "Il tempo del punto non è rappresentabile "
                        "dalla cronologia"
                    )
                tempo_calcolato = tempo_richiesto
        return mersenne_backend.persistenza.punto_gara.PuntoGara(
            sequenza=punto_gara.sequenza, tempo=tempo_calcolato
        )
    cronologia = await cronologia_dominio(gara_id, connessione=connessione)
    tempo = punto_gara.tempo
    if tempo is None:  # pragma: no cover
        raise RuntimeError(
            "Il punto di gara senza sequenza deve avere un tempo"
        )
    istante = mersenne_backend.dominio.tempo.calcola_istante_da_tempo_di_gara(
        cronologia, tempo
    )
    tempo_autorevole = mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        cronologia, istante
    )
    if tempo_autorevole != tempo:
        raise ValueError(
            "Il tempo del punto non è rappresentabile dalla cronologia"
        )
    sequenze: list[int] = []
    for modello, campo_timestamp in _MODELLI_TIMESTAMP:
        query = modello.filter(
            gara_id=gara_id, **{f"{campo_timestamp}__lte": istante}
        ).order_by("-sequenza")
        if connessione is not None:
            query = query.using_db(connessione)
        sequenze_modello = await query.values_list("sequenza", flat=True)
        sequenza = (
            typing.cast("int", sequenze_modello[0])
            if sequenze_modello
            else None
        )
        if sequenza is not None:
            sequenze.append(sequenza)
    return mersenne_backend.persistenza.punto_gara.PuntoGara(
        sequenza=max(sequenze) if sequenze else 0, tempo=tempo_autorevole
    )


async def punto_creazione(
    gara_id: int, connessione: tortoise.backends.base.client.BaseDBAsyncClient
) -> tuple[int, dt.timedelta | None]:
    """Restituisce il punto autorevole prima di una creazione strutturale."""
    sequenza = await (
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.filter(
            gara_id=gara_id
        )
        .using_db(connessione)
        .first()
    )
    cronologia = await cronologia_dominio(gara_id, connessione=connessione)
    tempo = mersenne_backend.dominio.tempo.calcola_tempo_di_gara(
        cronologia, dt.datetime.now(dt.UTC)
    )
    return (
        0 if sequenza is None else sequenza.ultima,
        _normalizza_tempo_scambio(tempo),
    )


async def _timestamp_successivo(
    gara_id: int,
    sequenza: int,
    istante: dt.datetime,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None,
) -> bool:
    """Indica se un punto temporale raggiunge un evento successivo."""
    for modello, campo_timestamp in _MODELLI_TIMESTAMP:
        query = modello.filter(
            gara_id=gara_id,
            sequenza__gt=sequenza,
            **{f"{campo_timestamp}__lt": istante},
        )
        if connessione is not None:
            query = query.using_db(connessione)
        if await query.exists():
            return True
    return False


def _normalizza_tempo_scambio(
    valore: dt.timedelta | None,
) -> dt.timedelta | None:
    """Riduce un tempo al millisecondo senza passare da float."""
    if valore is None:
        return None
    return dt.timedelta(milliseconds=valore // dt.timedelta(milliseconds=1))


async def risolvi_punto_scambio(
    gara_id: int,
    punto_gara: mersenne_backend.dominio.punto_gara.PuntoGara,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
) -> mersenne_backend.persistenza.punto_gara.PuntoGara:
    """Risolve un punto nella precisione del formato JSON.

    Il resolver generale conserva la precisione del dominio. Questa facciata
    condivisa consente invece di riutilizzare i punti serializzati al
    millisecondo senza introdurre fallback distinti nell'I/O.
    """
    tempo = _normalizza_tempo_scambio(punto_gara.tempo)
    punto_normalizzato = mersenne_backend.dominio.punto_gara.PuntoGara(
        sequenza=punto_gara.sequenza, tempo=tempo
    )
    try:
        risolto = await risolvi_punto_gara(
            gara_id, punto_normalizzato, connessione=connessione
        )
    except ValueError as errore:
        if punto_normalizzato.sequenza is None or tempo is None:
            raise
        per_sequenza = await risolvi_punto_gara(
            gara_id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=punto_normalizzato.sequenza, tempo=None
            ),
            connessione=connessione,
        )
        if _normalizza_tempo_scambio(per_sequenza.tempo) != tempo:
            raise errore
        risolto = per_sequenza
    return mersenne_backend.persistenza.punto_gara.PuntoGara(
        sequenza=risolto.sequenza,
        tempo=_normalizza_tempo_scambio(risolto.tempo),
    )


async def risolvi_punto_corrente(
    gara_id: int,
) -> mersenne_backend.persistenza.punto_gara.PuntoGara:
    """Restituisce insieme sequenza e tempo effettivi correnti."""
    punto_tempo = await risolvi_punto_gara(gara_id, None)
    sequenza = await (
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get_or_none(
            gara_id=gara_id
        )
    )
    return mersenne_backend.persistenza.punto_gara.PuntoGara(
        sequenza=0 if sequenza is None else sequenza.ultima,
        tempo=punto_tempo.tempo,
    )


async def gara_iniziata(
    gara_id: int,
    limite_sequenza: int | None = None,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
) -> bool:
    """Indica se la gara è iniziata nella cronologia considerata."""
    cronologia = await cronologia_dominio(gara_id, limite_sequenza, connessione)
    return cronologia.inizio is not None


async def gara_sospesa(
    gara_id: int,
    limite_sequenza: int | None = None,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
) -> bool:
    """Indica se la gara è sospesa nella cronologia considerata."""
    cronologia = await cronologia_dominio(gara_id, limite_sequenza, connessione)
    return (
        bool(cronologia.sospensioni) and cronologia.sospensioni[-1].fine is None
    )


async def gara_terminata(
    gara_id: int,
    limite_sequenza: int | None = None,
    connessione: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
) -> bool:
    """Indica se la gara è terminata nella cronologia considerata."""
    cronologia = await cronologia_dominio(gara_id, limite_sequenza, connessione)
    return cronologia.terminata
