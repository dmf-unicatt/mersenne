# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test dell'importazione completa del JSON nativo."""

import copy
import datetime as dt
import json
import pathlib
import typing
import unittest.mock

import pydantic
import pytest

if typing.TYPE_CHECKING:
    import tortoise.backends.base.client

import mersenne_backend.dominio.punto_gara
import mersenne_backend.io.esportazione_json
import mersenne_backend.io.importazione_json
import mersenne_backend.io.json
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.jolly
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente


def documento_canonico() -> dict[str, object]:
    """Estrae il documento completo approvato dall'inventario."""
    percorso = (
        pathlib.Path(__file__).parents[4]
        / "docs"
        / "inventario-funzionalita-migrazione.md"
    )
    testo = percorso.read_text(encoding="utf-8")
    marcatore = "Esempio canonico completo:"
    inizio = testo.index("```json", testo.index(marcatore)) + len("```json")
    fine = testo.index("```", inizio)
    return typing.cast("dict[str, object]", json.loads(testo[inizio:fine]))


def documento_canonico_prefisso(ultima_sequenza: int) -> dict[str, object]:
    """Restituisce un prefisso coerente del documento canonico."""
    documento = copy.deepcopy(documento_canonico())
    cronologia = typing.cast("list[dict[str, object]]", documento["cronologia"])
    prefisso: list[dict[str, object]] = []
    for elemento in cronologia:
        evento = typing.cast("dict[str, object]", elemento["evento"])
        sequenza_evento = typing.cast("int | None", evento.get("sequenza"))
        punto = typing.cast("dict[str, object]", evento["punto"])
        sequenza_punto = typing.cast("int", punto["sequenza"])
        sequenza = (
            sequenza_punto if sequenza_evento is None else sequenza_evento
        )
        if sequenza <= ultima_sequenza:
            prefisso.append(elemento)
    documento["cronologia"] = prefisso
    assert prefisso
    ultimo_evento = typing.cast("dict[str, object]", prefisso[-1]["evento"])
    documento["punto_finale"] = copy.deepcopy(ultimo_evento["punto"])
    return documento


def documento_sorgente(
    documento: dict[str, object],
) -> mersenne_backend.io.json.DocumentoJsonSorgenteModello:
    """Valida un documento sorgente privo delle viste derivate."""
    sorgente = copy.deepcopy(documento)
    cronologia = typing.cast("list[dict[str, object]]", sorgente["cronologia"])
    sorgente["cronologia"] = [
        {"evento": elemento["evento"]} for elemento in cronologia
    ]
    return mersenne_backend.io.json.DocumentoJsonSorgenteModello.model_validate(
        sorgente
    )


def persistenti(documento: dict[str, object]) -> list[dict[str, object]]:
    """Restituisce gli elementi persistenti della cronologia."""
    cronologia = typing.cast("list[dict[str, object]]", documento["cronologia"])
    return [
        elemento
        for elemento in cronologia
        if typing.cast("dict[str, object]", elemento["evento"])["persistente"]
    ]


def senza_metadati(documento: dict[str, object]) -> dict[str, object]:
    """Rimuove timestamp e identità rigenerate dal confronto semantico."""
    modello = mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
        documento
    )
    risultato = modello.model_dump(mode="json")
    risultato.pop("esportato_il", None)
    typing.cast("dict[str, object]", risultato["gara"])["riferimento"] = (
        "gara:origine"
    )
    viste = mersenne_backend.io.json.ricostruisci_viste(modello.cronologia)
    risultato["cronologia"] = [
        {
            "evento": elemento.evento.model_dump(mode="json"),
            **vista.model_dump(mode="json"),
        }
        for elemento, vista in zip(modello.cronologia, viste, strict=True)
        if elemento.evento.persistente
    ]
    typing.cast("dict[str, object]", risultato["gara"]).pop("identita", None)
    typing.cast("dict[str, object]", risultato["gara"]).pop(
        "esecuzione_id", None
    )
    typing.cast("dict[str, object]", risultato["gara"]).pop(
        "linea_autorita_id", None
    )
    for nome in ("squadre", "problemi"):
        for definizione in typing.cast(
            "list[dict[str, object]]", risultato[nome]
        ):
            definizione.pop("identita", None)
    for elemento in typing.cast(
        "list[dict[str, object]]", risultato["cronologia"]
    ):
        evento = typing.cast("dict[str, object]", elemento["evento"])
        evento.pop("esecuzione_id", None)
        evento.pop("linea_autorita_id", None)
    return risultato


def cronologia_espansa(documento: dict[str, object]) -> list[dict[str, object]]:
    """Espande i delta per confrontare il risultato semantico completo."""
    modello = mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
        documento
    )
    viste = mersenne_backend.io.json.ricostruisci_viste(modello.cronologia)
    return [
        {
            "evento": {
                chiave: valore
                for chiave, valore in elemento.evento.model_dump(
                    mode="json"
                ).items()
                if chiave not in {"esecuzione_id", "linea_autorita_id"}
            },
            **vista.model_dump(mode="json"),
        }
        for elemento, vista in zip(modello.cronologia, viste, strict=True)
        if elemento.evento.persistente
    ]


async def verifica_assenza_record_gara(nome: str) -> None:
    """Verifica che un'importazione fallita non lasci record della gara."""
    assert not await mersenne_backend.persistenza.gara.Gara.filter(
        nome=nome
    ).exists()
    modelli = (
        mersenne_backend.persistenza.squadra.Squadra,
        mersenne_backend.persistenza.problema.Problema,
        mersenne_backend.persistenza.tempo.StatoGara,
        mersenne_backend.persistenza.consegna.Consegna,
        mersenne_backend.persistenza.consegna.RevisioneConsegna,
        mersenne_backend.persistenza.jolly.Jolly,
        mersenne_backend.persistenza.jolly.RevisioneJolly,
        mersenne_backend.persistenza.bonus_manuale.BonusManuale,
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale,
        mersenne_backend.persistenza.gara.RevisioneGara,
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema,
        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema,
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra,
        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra,
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara,
    )
    for modello in modelli:
        assert await modello.all().count() == 0


def evento_per_sequenza(
    documento: dict[str, object], sequenza: int
) -> dict[str, object]:
    """Restituisce l'evento persistente indicato dalla sequenza."""
    for elemento in typing.cast(
        "list[dict[str, object]]", documento["cronologia"]
    ):
        evento = typing.cast("dict[str, object]", elemento["evento"])
        if evento.get("sequenza") == sequenza:
            return evento
    raise AssertionError(f"Evento {sequenza} non trovato")


def evento_per_tipo(
    documento: dict[str, object],
    tipo: str,
    *,
    sequenza: int | None = None,
    riferimento_originario: str | None = None,
    operazione: str | None = None,
) -> dict[str, object]:
    """Seleziona un evento per tipo e proprietà semantiche senza ambiguità."""
    candidati = []
    for elemento in typing.cast(
        "list[dict[str, object]]", documento["cronologia"]
    ):
        evento = typing.cast("dict[str, object]", elemento["evento"])
        if (
            evento.get("tipo") == tipo
            and (sequenza is None or evento.get("sequenza") == sequenza)
            and (
                riferimento_originario is None
                or evento.get("riferimento_evento_originale")
                == riferimento_originario
            )
            and (operazione is None or evento.get("operazione") == operazione)
        ):
            candidati.append(evento)
    assert len(candidati) == 1, (
        tipo,
        sequenza,
        riferimento_originario,
        operazione,
    )
    return candidati[0]


def rinomina_riferimenti(
    valore: object, sostituzioni: dict[str, str]
) -> object:
    """Rinomina ricorsivamente soltanto i riferimenti logici del documento."""
    if isinstance(valore, dict):
        return {
            sostituzioni.get(str(chiave), str(chiave)): rinomina_riferimenti(
                elemento, sostituzioni
            )
            for chiave, elemento in valore.items()
        }
    if isinstance(valore, list):
        return [
            rinomina_riferimenti(elemento, sostituzioni) for elemento in valore
        ]
    if isinstance(valore, str):
        return sostituzioni.get(valore, valore)
    return valore


def test_utilita_importazione_rifiutano_tempi_e_protocolli_non_validi() -> None:
    """Le utilità interne mantengono errori espliciti sui dati non validi."""
    with pytest.raises(ValueError, match="precisione al millisecondo"):
        mersenne_backend.io.importazione_json._millisecondi(
            dt.timedelta(microseconds=1001)
        )
    assert (
        mersenne_backend.io.importazione_json._millisecondi(
            dt.timedelta(milliseconds=1001)
        )
        == 1001
    )
    with pytest.raises(ValueError, match="protocollo PROT"):
        mersenne_backend.io.importazione_json._protocollo("DEF:1")
    with pytest.raises(ValueError, match="non è numerico"):
        mersenne_backend.io.importazione_json._protocollo("PROT:abc")


def test_utilita_importazione_normalizzano_premio_problema_nelle_viste() -> (
    None
):
    """La normalizzazione copre anche il problema eventualmente premiato."""
    vista = typing.cast(
        "dict[str, object]",
        {
            "classifica_squadre": [
                {
                    "squadra": "squadra:origine:1",
                    "premio_problema": "problema:origine:1",
                }
            ],
            "stato_problemi": [
                {
                    "problema": "problema:origine:1",
                    "squadra": "squadra:origine:1",
                }
            ],
            "contatori_problemi": [
                {
                    "problema": "problema:origine:1",
                    "per_squadra": {"squadra:origine:1": {}},
                }
            ],
            "punteggi_problemi": [{"problema": "problema:origine:1"}],
        },
    )
    risultato = mersenne_backend.io.importazione_json._normalizza_vista(
        vista,
        {"squadra:origine:1": "squadra-opaca"},
        {"problema:origine:1": "problema-opaco"},
    )
    classifica = typing.cast(
        "list[dict[str, object]]", risultato["classifica_squadre"]
    )
    contatori = typing.cast(
        "list[dict[str, object]]", risultato["contatori_problemi"]
    )
    assert classifica[0]["premio_problema"] == ("problema-opaco")
    assert contatori[0]["per_squadra"] == {"squadra-opaca": {}}


def test_utilita_importazione_rifiuta_cronologia_esportata_incompleta() -> None:
    """La verifica delle consegne rifiuta una sequenza persistente mancante."""
    importato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(documento_canonico())
    )
    esportato = importato.model_copy(
        update={"cronologia": list(importato.cronologia[1:])}
    )
    with pytest.raises(ValueError, match="cronologia esportata"):
        mersenne_backend.io.importazione_json._verifica_correttezza_consegne(
            importato, esportato
        )


def test_utilita_importazione_rifiuta_snapshot_di_consegna_incoerente() -> None:
    """La verifica separata controlla anche lo snapshot della revisione."""
    importato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(documento_canonico())
    )
    elemento = next(
        elemento
        for elemento in importato.cronologia
        if isinstance(
            elemento.evento, mersenne_backend.io.json.EventoRevisioneConsegna
        )
        and elemento.evento.riferimento_evento_originale == "consegna:PROT:4"
    )
    evento = typing.cast(
        "mersenne_backend.io.json.EventoRevisioneConsegna", elemento.evento
    )
    evento_alterato = evento.model_copy(
        update={
            "snapshot": evento.snapshot.model_copy(
                update={"corretta": not evento.snapshot.corretta}
            )
        }
    )
    cronologia = list(importato.cronologia)
    cronologia[cronologia.index(elemento)] = elemento.model_copy(
        update={"evento": evento_alterato}
    )
    esportato = importato.model_copy(update={"cronologia": cronologia})
    with pytest.raises(ValueError, match="snapshot"):
        mersenne_backend.io.importazione_json._verifica_correttezza_consegne(
            importato, esportato
        )


@pytest.mark.parametrize(
    "differenza", ["gara", "configurazione", "definizione"]
)
def test_utilita_importazione_verifica_dati_sorgente(differenza: str) -> None:
    """La verifica distingue nome, configurazione e definizioni originarie."""
    documento = mersenne_backend.io.json.valida_documento_json(
        json.dumps(documento_canonico())
    )
    if differenza == "gara":
        gara = documento.gara.model_copy(update={"nome": "Gara diversa"})
        alterato = documento.model_copy(update={"gara": gara})
    elif differenza == "configurazione":
        configurazione = documento.gara.configurazione_iniziale.model_copy(
            update={"durata_secondi": 301}
        )
        gara = documento.gara.model_copy(
            update={"configurazione_iniziale": configurazione}
        )
        alterato = documento.model_copy(update={"gara": gara})
    else:
        squadre = list(documento.squadre)
        squadre[0] = squadre[0].model_copy(update={"nome": "Squadra diversa"})
        alterato = documento.model_copy(update={"squadre": squadre})
    with pytest.raises(ValueError):
        mersenne_backend.io.importazione_json._verifica_dati_sorgente(
            documento, alterato
        )


def test_utilita_importazione_verifica_dati_sorgente_ignora_virtuali() -> None:
    """Gli aggiornamenti virtuali non fanno parte dei dati sorgente."""
    documento = mersenne_backend.io.json.valida_documento_json(
        json.dumps(documento_canonico())
    )
    mersenne_backend.io.importazione_json._verifica_dati_sorgente(
        documento, documento
    )


def test_utilita_importazione_verifica_punto_finale() -> None:
    """Il punto finale riesportato deve conservare entrambe le coordinate."""
    documento = mersenne_backend.io.json.valida_documento_json(
        json.dumps(documento_canonico())
    )
    punto = documento.punto_finale.model_copy(update={"tempo": "00:04:01.000"})
    alterato = documento.model_copy(update={"punto_finale": punto})
    with pytest.raises(ValueError, match="punto finale"):
        mersenne_backend.io.importazione_json._verifica_punto_finale(
            documento, alterato
        )


def test_utilita_importazione_bonus_preserva_assegnazione_invariante() -> None:
    """Un'assegnazione esplicita dei punti non equivale a ometterla."""
    documento = documento_canonico()
    evento = evento_per_tipo(
        documento,
        "revisione_bonus_manuale",
        riferimento_originario="bonus-manuale:PROT:12",
        operazione="MODIFICA",
    )
    evento["campi_modificati"] = {"tempo_gara": "00:02:16.000"}
    evento["tempo_gara"] = "00:02:16.000"
    typing.cast("dict[str, object]", evento["snapshot"])["punti"] = 5
    typing.cast("dict[str, object]", evento["snapshot"])["tempo_gara"] = (
        "00:02:16.000"
    )
    evento_successivo = evento_per_tipo(
        documento,
        "eliminazione_bonus_manuale",
        riferimento_originario="bonus-manuale:PROT:12",
        operazione="ELIMINAZIONE",
    )
    typing.cast("dict[str, object]", evento_successivo["snapshot"])["punti"] = 5
    typing.cast("dict[str, object]", evento_successivo["snapshot"])[
        "tempo_gara"
    ] = "00:02:16.000"
    evento_successivo["tempo_gara"] = "00:02:16.000"
    senza_assegnazione = mersenne_backend.io.json.valida_documento_json(
        json.dumps(documento)
    )
    documento_con_assegnazione = copy.deepcopy(documento)
    evento_con_assegnazione = evento_per_tipo(
        documento_con_assegnazione,
        "revisione_bonus_manuale",
        riferimento_originario="bonus-manuale:PROT:12",
        operazione="MODIFICA",
    )
    evento_con_assegnazione["campi_modificati"] = {
        "tempo_gara": "00:02:16.000",
        "punti": 5,
    }
    con_assegnazione = mersenne_backend.io.json.valida_documento_json(
        json.dumps(documento_con_assegnazione)
    )
    with pytest.raises(ValueError, match="eventi persistenti"):
        mersenne_backend.io.importazione_json._verifica_dati_sorgente(
            senza_assegnazione, con_assegnazione
        )


def test_utilita_importazione_normalizza_solo_riferimenti_logici() -> None:
    """Una stringa uguale a un riferimento resta un nome ordinario."""
    importato = documento_canonico()
    importato = typing.cast(
        "dict[str, object]",
        rinomina_riferimenti(
            importato,
            {
                "squadra:origine:1": "opaco",
                "squadra:origine:2": "squadra:origine:1",
                "opaco": "squadra:origine:2",
            },
        ),
    )
    evento_importato = evento_per_tipo(
        importato,
        "revisione_squadra",
        sequenza=21,
        riferimento_originario="opaco",
        operazione="MODIFICA",
    )
    typing.cast("dict[str, object]", evento_importato["campi_modificati"])[
        "nome"
    ] = "squadra:origine:1"
    typing.cast("dict[str, object]", evento_importato["snapshot"])["nome"] = (
        "squadra:origine:1"
    )
    esportato = documento_canonico()
    evento_esportato = evento_per_tipo(
        esportato,
        "revisione_squadra",
        sequenza=21,
        riferimento_originario="squadra:origine:1",
        operazione="MODIFICA",
    )
    typing.cast("dict[str, object]", evento_esportato["campi_modificati"])[
        "nome"
    ] = "squadra:origine:1"
    typing.cast("dict[str, object]", evento_esportato["snapshot"])["nome"] = (
        "squadra:origine:1"
    )
    modello_importato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(importato)
    )
    modello_esportato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(esportato)
    )
    mersenne_backend.io.importazione_json._verifica_dati_sorgente(
        modello_importato, modello_esportato
    )


def test_utilita_importazione_normalizza_riferimenti_scambiati_e_ordine() -> (
    None
):
    """Riferimenti e ordine delle definizioni possono cambiare localmente."""
    importato = documento_canonico()
    squadre = typing.cast("list[dict[str, object]]", importato["squadre"])
    problemi = typing.cast("list[dict[str, object]]", importato["problemi"])
    importato["squadre"] = list(reversed(squadre))
    importato["problemi"] = list(reversed(problemi))
    importato = typing.cast(
        "dict[str, object]",
        rinomina_riferimenti(
            importato,
            {
                "squadra:origine:1": "squadra:origine:2",
                "squadra:origine:2": "squadra:origine:1",
                "problema:origine:1": "problema:origine:2",
                "problema:origine:2": "problema:origine:1",
            },
        ),
    )
    modello_importato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(importato)
    )
    modello_esportato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(documento_canonico())
    )
    mersenne_backend.io.importazione_json._verifica_dati_sorgente(
        modello_importato, modello_esportato
    )


def test_utilita_importazione_normalizza_riferimenti_elementi_multiarî() -> (
    None
):
    """Gli elementi multiarî usano una mappa locale non invasiva."""
    importato = documento_canonico()
    evento = evento_per_tipo(importato, "revisione_multiaria_problemi")
    elementi = typing.cast("list[dict[str, object]]", evento["elementi"])
    elementi[0]["riferimento"] = "elemento-problema-opaco"
    modello_importato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(importato)
    )
    modello_esportato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(documento_canonico())
    )
    mersenne_backend.io.importazione_json._verifica_dati_sorgente(
        modello_importato, modello_esportato
    )


def test_utilita_importazione_confronta_revisioni_semanticamente() -> None:
    """Un'assegnazione al valore precedente non è una differenza sorgente."""
    importato = documento_canonico()
    evento = evento_per_tipo(
        importato,
        "revisione_jolly",
        riferimento_originario="jolly:PROT:7",
        operazione="MODIFICA",
    )
    typing.cast("dict[str, object]", evento["campi_modificati"])[
        "tempo_gara"
    ] = "00:01:50.000"
    modello_importato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(importato)
    )
    modello_esportato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(documento_canonico())
    )
    mersenne_backend.io.importazione_json._verifica_dati_sorgente(
        modello_importato, modello_esportato
    )


def test_utilita_importazione_rifiuta_cronologie_differenti() -> None:
    """Rifiuta cronologie di documenti validi ma semanticamente differenti."""
    importato_corto = documento_sorgente(documento_canonico_prefisso(9))
    esportato_lungo = documento_sorgente(documento_canonico_prefisso(10))
    with pytest.raises(ValueError, match="eventi persistenti"):
        mersenne_backend.io.importazione_json._verifica_dati_sorgente(
            importato_corto, esportato_lungo
        )
    with pytest.raises(ValueError, match="eventi persistenti"):
        mersenne_backend.io.importazione_json._verifica_dati_sorgente(
            esportato_lungo, importato_corto
        )

    documento_consegna = documento_canonico_prefisso(4)
    documento_stato = documento_canonico_prefisso(4)
    evento_consegna = evento_per_sequenza(documento_consegna, 4)
    evento_stato = copy.deepcopy(
        evento_per_tipo(documento_canonico(), "sospensione")
    )
    evento_stato.update(
        {
            "sequenza": 4,
            "punto": copy.deepcopy(evento_consegna["punto"]),
            "tempo_registrazione": evento_consegna["tempo_registrazione"],
            "tempo_gara": evento_consegna["tempo_gara"],
        }
    )
    for elemento in typing.cast(
        "list[dict[str, object]]", documento_stato["cronologia"]
    ):
        if evento_per_sequenza(documento_stato, 4) is elemento["evento"]:
            elemento["evento"] = evento_stato
            break
    modello_consegna = documento_sorgente(documento_consegna)
    modello_stato = documento_sorgente(documento_stato)
    with pytest.raises(ValueError, match="famiglie differenti"):
        mersenne_backend.io.importazione_json._verifica_dati_sorgente(
            modello_stato, modello_consegna
        )
    with pytest.raises(ValueError, match="eventi persistenti riesportati"):
        mersenne_backend.io.importazione_json._verifica_dati_sorgente(
            modello_consegna, modello_stato
        )

    importato = documento_canonico_prefisso(9)
    modello_esportato = documento_sorgente(documento_canonico_prefisso(9))
    evento_bonus = copy.deepcopy(
        evento_per_tipo(documento_canonico(), "bonus_manuale")
    )
    evento_bonus.update(
        {
            "sequenza": 4,
            "punto": {"sequenza": 4, "tempo": "00:01:10.000"},
            "tempo_registrazione": "00:01:10.000",
            "avvenuto_il": "2030-01-01T00:01:40Z",
            "riferimento": "bonus-manuale:PROT:4",
            "riferimento_evento_originale": "bonus-manuale:PROT:4",
            "tempo_gara": "00:01:10.000",
        }
    )
    for elemento in typing.cast(
        "list[dict[str, object]]", importato["cronologia"]
    ):
        if (
            typing.cast("dict[str, object]", elemento["evento"]).get("sequenza")
            == 4
        ):
            elemento["evento"] = evento_bonus
            break
    with pytest.raises(ValueError, match="famiglie differenti"):
        mersenne_backend.io.importazione_json._verifica_dati_sorgente(
            documento_sorgente(importato), modello_esportato
        )


def test_utilita_importazione_rifiuta_famiglie_multiarie_differenti() -> None:
    """Rifiuta revisioni multiarie di famiglie diverse alla stessa sequenza."""
    documento_problemi = documento_canonico_prefisso(25)
    documento_squadre = documento_canonico_prefisso(25)
    evento_problemi = evento_per_tipo(
        documento_problemi, "revisione_multiaria_problemi", sequenza=25
    )
    evento_squadre = copy.deepcopy(
        evento_per_tipo(
            documento_canonico(), "revisione_multiaria_squadre", sequenza=27
        )
    )
    evento_squadre.update(
        {
            "sequenza": evento_problemi["sequenza"],
            "punto": copy.deepcopy(evento_problemi["punto"]),
            "tempo_registrazione": evento_problemi["tempo_registrazione"],
            "avvenuto_il": evento_problemi["avvenuto_il"],
            "riferimento": "revisione-multiaria-squadre:PROT:25",
        }
    )
    for elemento in typing.cast(
        "list[dict[str, object]]", documento_squadre["cronologia"]
    ):
        if (
            typing.cast("dict[str, object]", elemento["evento"]).get("sequenza")
            == 25
        ):
            elemento["evento"] = evento_squadre
            break

    modello_problemi = documento_sorgente(documento_problemi)
    modello_squadre = documento_sorgente(documento_squadre)
    with pytest.raises(ValueError, match="famiglie differenti"):
        mersenne_backend.io.importazione_json._verifica_dati_sorgente(
            modello_problemi, modello_squadre
        )
    with pytest.raises(ValueError, match="famiglie differenti"):
        mersenne_backend.io.importazione_json._verifica_dati_sorgente(
            modello_squadre, modello_problemi
        )


def test_utilita_importazione_rifiuta_elementi_multiarî_differenti() -> None:
    """Rifiuta revisioni multiarie valide ma riferite a risorse differenti."""
    importato = documento_canonico_prefisso(27)
    evento = evento_per_tipo(
        importato, "revisione_multiaria_squadre", sequenza=27
    )
    elemento = typing.cast("list[dict[str, object]]", evento["elementi"])[1]
    elemento.update(
        {
            "riferimento": "squadra:origine:3",
            "squadra": "squadra:origine:3",
            "predecessore": "DEF:3",
            "riferimento_evento_originale": "squadra:origine:3",
            "campi_modificati": {},
            "snapshot": {
                "riferimento": "squadra:origine:3",
                "num_originario": 3,
                "num": 3,
                "nome": "Squadra Ospite",
                "ospite": True,
            },
        }
    )
    with pytest.raises(ValueError, match=r"elementi.*non coincidono"):
        mersenne_backend.io.importazione_json._verifica_dati_sorgente(
            documento_sorgente(importato),
            documento_sorgente(documento_canonico_prefisso(27)),
        )


def test_utilita_importazione_conserva_tempo_consegna() -> None:
    """Una modifica esplicita invariata della consegna resta significativa."""
    importato = documento_canonico()
    evento = evento_per_tipo(
        importato,
        "revisione_consegna",
        sequenza=13,
        riferimento_originario="consegna:PROT:4",
        operazione="MODIFICA",
    )
    campi = typing.cast("dict[str, object]", evento["campi_modificati"])
    campi.pop("tempo_gara")
    modello_importato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(importato)
    )
    modello_esportato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(documento_canonico())
    )
    with pytest.raises(ValueError, match="eventi persistenti"):
        mersenne_backend.io.importazione_json._verifica_dati_sorgente(
            modello_importato, modello_esportato
        )


@pytest.mark.anyio
async def test_importa_snapshot_con_timestamp_equivalente_in_utc(
    database: None,
) -> None:
    """Un timestamp equivalente con fuso diverso non altera il reimport."""
    del database
    documento = documento_canonico()
    evento = evento_per_tipo(
        documento,
        "revisione_consegna",
        sequenza=13,
        riferimento_originario="consegna:PROT:4",
        operazione="MODIFICA",
    )
    snapshot = typing.cast("dict[str, object]", evento["snapshot"])
    snapshot["avvenuto_il"] = "2030-01-01T01:01:40+01:00"
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-timestamp-equivalente",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    await mersenne_backend.io.importazione_json.importa_json_completo(
        documento, amministratore.id
    )


@pytest.mark.anyio
async def test_importa_gara_assegna_inseritori_attivi_a_gara_e_squadre(
    database: None,
) -> None:
    """L'importazione iniziale assegna inseritori attivi a tutte le risorse."""
    del database
    inseritore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-json-iniziale",
        hash_password="hash sintetico",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
    )
    giuria = (
        await mersenne_backend.persistenza.utente.sincronizza_account_giuria(
            1, "password-giuria-sintetica"
        )
    )[0]
    tecnico = await mersenne_backend.persistenza.utente.crea_account_tecnico()
    inattivo = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-json-inattivo",
        hash_password="hash sintetico inattivo",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
        attivo=False,
    )
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="admin",
        hash_password="hash sintetico amministratore",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
        gestione=mersenne_backend.persistenza.utente.GestioneAccount.CONFIGURAZIONE,
    )

    gara = await mersenne_backend.io.importazione_json.importa_json_completo(
        documento_canonico(), amministratore.id
    )

    gara_persistita = await mersenne_backend.persistenza.gara.Gara.get(
        id=gara.id
    ).prefetch_related("inseritori")
    assert {utente.id for utente in gara_persistita.inseritori} == {
        inseritore.id,
        giuria.id,
    }
    squadre = await mersenne_backend.persistenza.squadra.Squadra.filter(
        gara_id=gara.id
    ).prefetch_related("inseritori")
    assert len(squadre) == 3
    assert all(
        {utente.id for utente in squadra.inseritori}
        == {inseritore.id, giuria.id}
        for squadra in squadre
    )
    assert all(
        utente.id not in {inattivo.id, amministratore.id}
        for squadra in squadre
        for utente in squadra.inseritori
    )
    assert all(
        utente.id != tecnico.id
        for squadra in squadre
        for utente in squadra.inseritori
    )


def test_utilita_importazione_normalizza_riferimenti_multiarî_squadre() -> None:
    """Gli elementi multiarî delle squadre hanno una mappa locale."""
    importato = documento_canonico()
    evento = evento_per_tipo(importato, "revisione_multiaria_squadre")
    elementi = typing.cast("list[dict[str, object]]", evento["elementi"])
    elementi[0]["riferimento"] = "elemento-squadra-opaco"
    modello_importato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(importato)
    )
    modello_esportato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(documento_canonico())
    )
    mersenne_backend.io.importazione_json._verifica_dati_sorgente(
        modello_importato, modello_esportato
    )


@pytest.mark.anyio
async def test_importa_riferimento_opaque_elemento_multiaria_squadre(
    database: None,
) -> None:
    """Un riferimento opaco di elemento non altera la risorsa della squadra."""
    del database
    documento = documento_canonico()
    evento = evento_per_tipo(documento, "revisione_multiaria_squadre")
    elementi = typing.cast("list[dict[str, object]]", evento["elementi"])
    elementi[0]["riferimento"] = "elemento-squadra-opaco"
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-elemento-squadra-opaco",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    gara = await mersenne_backend.io.importazione_json.importa_json_completo(
        documento, amministratore.id, verifica_viste=True
    )
    assert (
        await mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=gara.id
        ).count()
        == 3
    )


def test_utilita_importazione_copre_rami_difensivi_dei_predecessori() -> None:
    """Gestisce elementi non strutturati e predecessori non risolvibili."""
    documento = mersenne_backend.io.json.valida_documento_json(
        json.dumps(documento_canonico())
    )
    documento_non_valido = documento_canonico()
    evento_multiario = evento_per_tipo(
        documento_non_valido, "revisione_multiaria_problemi"
    )
    evento_multiario["elementi"] = [1]
    with pytest.raises(pydantic.ValidationError, match="elementi"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento_non_valido)
        )

    evento_originario = evento_per_sequenza(documento_canonico(), 4)
    riferimento = typing.cast("str", evento_originario["riferimento"])
    assert (
        mersenne_backend.io.importazione_json._snapshot_precedente(
            documento, {"riferimento_evento_originale": riferimento}
        )
        is not None
    )
    assert (
        mersenne_backend.io.importazione_json._snapshot_precedente(
            documento, {"riferimento_evento_originale": "evento-inesistente"}
        )
        is None
    )
    assert (
        mersenne_backend.io.importazione_json._snapshot_precedente(
            documento, {"predecessore": "PROT:999"}
        )
        is None
    )
    assert (
        mersenne_backend.io.importazione_json._snapshot_precedente(
            documento, {"predecessore": "DEF:abc"}
        )
        is None
    )
    assert (
        mersenne_backend.io.importazione_json._snapshot_precedente(
            documento,
            {"predecessore": "DEF:1", "problema": "problema:origine:1"},
        )
        is not None
    )
    assert (
        mersenne_backend.io.importazione_json._snapshot_precedente(
            documento,
            {"predecessore": "DEF:999", "problema": "problema:origine:1"},
        )
        is None
    )
    assert (
        mersenne_backend.io.importazione_json._snapshot_precedente(
            documento,
            {"predecessore": "PROT:25", "problema": "problema:origine:1"},
        )
        is not None
    )
    assert (
        mersenne_backend.io.importazione_json._snapshot_precedente(
            documento, {"predecessore": "PROT:1", "problema": "ignoto"}
        )
        is not None
    )
    assert (
        mersenne_backend.io.importazione_json._snapshot_precedente(
            documento, {"tipo": "revisione_gara"}
        )
        is not None
    )
    assert (
        mersenne_backend.io.importazione_json._snapshot_precedente(
            documento, {"tipo": "evento_ignoto"}
        )
        is None
    )
    evento = typing.cast(
        "dict[str, object]",
        {"predecessore": "DEF:abc", "campi_modificati": {"nome": "x"}},
    )
    mersenne_backend.io.importazione_json._rimuovi_modifiche_invarianti(
        evento, documento
    )
    assert evento["campi_modificati"] == {"nome": "x"}
    evento["tipo"] = "revisione_jolly"
    evento["campi_modificati"] = None
    mersenne_backend.io.importazione_json._rimuovi_modifiche_invarianti(
        evento, documento
    )
    evento["campi_modificati"] = {"tempo_gara": "00:00:00.000"}
    mersenne_backend.io.importazione_json._rimuovi_modifiche_invarianti(
        evento, documento
    )


def test_utilita_importazione_rifiuta_lunghezza_eventi_differente() -> None:
    """Rifiuta la consegna esportata assente dalla mappa importata."""
    importato = documento_sorgente(documento_canonico_prefisso(10))
    esportato = documento_sorgente(documento_canonico_prefisso(11))
    with pytest.raises(
        ValueError,
        match="Le cronologie non contengono gli stessi eventi persistenti",
    ):
        mersenne_backend.io.importazione_json._verifica_dati_sorgente(
            importato, esportato
        )
    with pytest.raises(
        ValueError, match="Gli eventi persistenti riesportati non coincidono"
    ):
        mersenne_backend.io.importazione_json._verifica_dati_sorgente(
            esportato, importato
        )


@pytest.mark.parametrize(
    "timestamp", ["2030-01-01T01:00:20+01:00", "2030-01-01T00:00:21Z"]
)
def test_utilita_importazione_normalizza_timestamp_assoluti(
    timestamp: str,
) -> None:
    """Normalizza in UTC solo timestamp uguali o rifiuta quelli diversi."""
    importato = documento_canonico()
    evento = evento_per_sequenza(importato, 2)
    evento["avvenuto_il"] = timestamp
    modello_importato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(importato)
    )
    modello_esportato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(documento_canonico())
    )
    if timestamp.endswith("+01:00"):
        mersenne_backend.io.importazione_json._verifica_dati_sorgente(
            modello_importato, modello_esportato
        )
    else:
        with pytest.raises(ValueError, match="eventi persistenti"):
            mersenne_backend.io.importazione_json._verifica_dati_sorgente(
                modello_importato, modello_esportato
            )


@pytest.mark.anyio
async def test_importa_accetta_stringa_e_modello_e_rifiuta_precondizioni(
    database: None,
) -> None:
    """L'ingresso supporta entrambe le forme serializzate e il modello."""
    del database
    documento = documento_canonico()
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-formati",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    serializzato = json.dumps(documento)
    gara_da_stringa = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            serializzato, amministratore.id
        )
    )
    modello = mersenne_backend.io.json.valida_documento_json(serializzato)
    gara_da_modello = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            modello, amministratore.id
        )
    )
    assert gara_da_stringa.id != gara_da_modello.id
    with pytest.raises(ValueError, match="incrementale"):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            modello.model_copy(update={"modalita": "incrementale"}),
            amministratore.id,
        )
    documento_incrementale = documento_canonico()
    documento_incrementale["modalita"] = "incrementale"
    documento_incrementale["punto_iniziale"] = {"sequenza": 0, "tempo": None}
    with pytest.raises(ValueError, match="documento completo"):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento_incrementale, amministratore.id
        )
    with pytest.raises(ValueError, match="utente importatore"):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            modello, -1
        )


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("sequenza", "modifiche", "messaggio"),
    (
        (2, {"tipo": "ripresa", "stato": "ripresa"}, "ripresa non corrisponde"),
        (
            3,
            {"avvenuto_il": "2030-01-01T00:00:20Z"},
            "sospensione deve iniziare",
        ),
    ),
)
async def test_importa_rifiuta_cronologia_incompatibile_con_il_dominio(
    database: None, sequenza: int, modifiche: dict[str, object], messaggio: str
) -> None:
    """Rifiuta cronologie formalmente valide ma non proiettabili."""
    del database
    documento = documento_canonico()
    evento = evento_per_sequenza(documento, sequenza)
    evento.update(modifiche)
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente=f"importatore-cronologia-{sequenza}",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    with pytest.raises(ValueError, match=messaggio):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento, amministratore.id, verifica_viste=False
        )
    await verifica_assenza_record_gara("Gara canonica")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("sequenza", "campo", "valore"),
    (
        (13, "tempo_gara", "00:01:51.000"),
        (18, "punti", 8),
        (20, "risposta_corretta", 9999),
        (13, "avvenuto_il", "2030-01-01T01:01:41+01:00"),
    ),
)
async def test_importa_rifiuta_snapshot_incompatibile_con_la_catena(
    database: None, sequenza: int, campo: str, valore: object
) -> None:
    """Non usa snapshot modificati come dati sorgente impliciti."""
    del database
    documento = documento_canonico()
    evento = evento_per_sequenza(documento, sequenza)
    snapshot = typing.cast("dict[str, object]", evento["snapshot"])
    snapshot[campo] = valore
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente=f"importatore-snapshot-{sequenza}",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    with pytest.raises(ValueError, match="snapshot"):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento, amministratore.id
        )
    await verifica_assenza_record_gara("Gara canonica")


@pytest.mark.anyio
@pytest.mark.parametrize("verifica_viste", [False, True])
@pytest.mark.parametrize("caso", ["consegna", "stati"])
async def test_importa_rifiuta_tempi_sorgente_alterati(
    database: None, verifica_viste: bool, caso: str
) -> None:
    """Rifiuta tempi dichiarati diversi da quelli ricostruiti."""
    del database
    documento = documento_canonico()
    if caso == "consegna":
        evento = evento_per_sequenza(documento, 4)
        punto = typing.cast("dict[str, object]", evento["punto"])
        punto["tempo"] = "00:01:11.000"
        evento["tempo_registrazione"] = "00:01:11.000"
    else:
        for sequenza in (2, 3):
            evento = evento_per_sequenza(documento, sequenza)
            punto = typing.cast("dict[str, object]", evento["punto"])
            punto["tempo"] = "00:00:21.000"
            evento["tempo_registrazione"] = "00:00:21.000"
            evento["tempo_gara"] = "00:00:21.000"
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente=f"importatore-tempi-{caso}-{verifica_viste}",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    with pytest.raises(ValueError, match="eventi persistenti"):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento, amministratore.id, verifica_viste=verifica_viste
        )
    await verifica_assenza_record_gara("Gara canonica")


@pytest.mark.anyio
async def test_importa_non_usa_la_correttezza_dichiarata_per_il_replay(
    database: None,
) -> None:
    """La correttezza esportata viene verificata, non usata come sorgente."""
    del database
    documento = documento_canonico()
    evento = evento_per_sequenza(documento, 4)
    evento["corretta"] = not bool(evento["corretta"])
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-correttezza",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    gara = await mersenne_backend.io.importazione_json.importa_json_completo(
        documento, amministratore.id, verifica_viste=False
    )
    esportato = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=29, tempo=None
            ),
        )
    ).model_dump(mode="json")
    assert evento_per_sequenza(esportato, 4)["corretta"] != evento["corretta"]
    with pytest.raises(ValueError, match="correttezza"):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento, amministratore.id, verifica_viste=True
        )


@pytest.mark.anyio
async def test_importa_documento_sorgente_rifiuta_verifica_delle_viste(
    database: None,
) -> None:
    """Un documento sorgente non può essere usato per verificare le viste."""
    del database
    documento = mersenne_backend.io.json.DocumentoJsonSorgente(
        mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
            documento_canonico()
        )
    )
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-sorgente-viste",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    with pytest.raises(ValueError, match="documento sorgente"):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento, amministratore.id, verifica_viste=True
        )


@pytest.mark.anyio
async def test_importa_documento_sorgente_rivalida_il_contenuto_mutato(
    database: None,
) -> None:
    """Il contenitore sorgente non bypassa la validazione al confine."""
    del database
    documento = mersenne_backend.io.json.DocumentoJsonSorgente(
        mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
            documento_canonico()
        )
    )
    documento.documento.punto_finale.sequenza = None
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-sorgente-mutato",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    with pytest.raises(pydantic.ValidationError):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento, amministratore.id
        )


@pytest.mark.anyio
async def test_importa_callback_sorgente_riusa_il_documento_dopo_le_viste(
    database: None,
) -> None:
    """Il callback sorgente riceve la ricostruzione senza viste."""
    del database
    documento = documento_canonico()
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-callback-sorgente",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    ricevuti: list[mersenne_backend.io.json.DocumentoJsonSorgenteModello] = []
    ordine_callback: list[str] = []

    async def callback(
        gara: mersenne_backend.persistenza.gara.Gara,
        sorgente: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        del gara
        ricevuti.append(sorgente)
        ordine_callback.append("sorgente")

    async def callback_arricchito(
        gara: mersenne_backend.persistenza.gara.Gara,
        arricchito: mersenne_backend.io.json.DocumentoJsonNativo,
    ) -> None:
        del gara
        assert isinstance(
            arricchito, mersenne_backend.io.json.DocumentoJsonNativo
        )
        assert arricchito.cronologia[0].viste is not None
        assert any(
            elemento.variazioni_viste is not None
            for elemento in arricchito.cronologia
        )
        ordine_callback.append("arricchito")

    with (
        unittest.mock.patch.object(
            mersenne_backend.io.esportazione_json,
            "esporta_json_completo",
            new=unittest.mock.AsyncMock(
                wraps=mersenne_backend.io.esportazione_json.esporta_json_completo
            ),
        ) as esportazioni,
        unittest.mock.patch.object(
            mersenne_backend.io.esportazione_json,
            "_costruisci_documento",
            new=unittest.mock.AsyncMock(
                wraps=mersenne_backend.io.esportazione_json._costruisci_documento
            ),
        ) as ricostruzioni,
    ):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento,
            amministratore.id,
            verifica_viste=True,
            verifica_in_transazione=callback_arricchito,
            verifica_in_transazione_sorgente=callback,
        )
    assert esportazioni.call_count == 1
    assert ricostruzioni.call_count == 1
    assert len(ricevuti) == 1
    assert isinstance(
        ricevuti[0], mersenne_backend.io.json.DocumentoJsonSorgenteModello
    )
    assert all(
        isinstance(elemento, mersenne_backend.io.json.CronologiaSorgente)
        and set(elemento.model_dump(mode="python")) == {"evento"}
        for elemento in ricevuti[0].cronologia
    )
    assert ordine_callback == ["sorgente", "arricchito"]


@pytest.mark.anyio
async def test_importa_callback_sorgente_senza_verifica_arricchita(
    database: None,
) -> None:
    """Il callback sorgente usa l'esportazione senza viste quando basta."""
    del database
    documento = documento_canonico()
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-callback-sorgente-semplice",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    ricevuti: list[mersenne_backend.io.json.DocumentoJsonSorgenteModello] = []

    async def callback(
        gara: mersenne_backend.persistenza.gara.Gara,
        sorgente: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        del gara
        ricevuti.append(sorgente)

    with (
        unittest.mock.patch.object(
            mersenne_backend.io.esportazione_json,
            "_esporta_json_sorgente_completo",
            new=unittest.mock.AsyncMock(
                wraps=mersenne_backend.io.esportazione_json._esporta_json_sorgente_completo
            ),
        ) as esportazioni_sorgente,
        unittest.mock.patch.object(
            mersenne_backend.io.esportazione_json,
            "esporta_json_completo",
            new=unittest.mock.AsyncMock(
                wraps=mersenne_backend.io.esportazione_json.esporta_json_completo
            ),
        ) as esportazioni_arricchite,
    ):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento,
            amministratore.id,
            verifica_in_transazione_sorgente=callback,
        )

    assert esportazioni_sorgente.await_count == 1
    assert esportazioni_arricchite.await_count == 0
    assert len(ricevuti) == 1
    assert isinstance(
        ricevuti[0], mersenne_backend.io.json.DocumentoJsonSorgenteModello
    )
    assert ricevuti[0].cronologia
    assert all(
        isinstance(elemento, mersenne_backend.io.json.CronologiaSorgente)
        and set(elemento.model_dump(mode="python")) == {"evento"}
        for elemento in ricevuti[0].cronologia
    )


@pytest.mark.anyio
async def test_importa_callback_sorgente_fallito_annulla_la_transazione(
    database: None,
) -> None:
    """Un errore del callback sorgente annulla l'intera importazione."""
    del database
    documento = documento_canonico()
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-callback-sorgente-fallito",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )

    async def callback(
        gara: mersenne_backend.persistenza.gara.Gara,
        sorgente: mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ) -> None:
        del gara, sorgente
        raise ValueError("errore callback sorgente")

    with pytest.raises(ValueError, match="callback sorgente"):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento,
            amministratore.id,
            verifica_in_transazione_sorgente=callback,
        )

    await verifica_assenza_record_gara("Gara canonica")


@pytest.mark.anyio
async def test_importa_callback_arricchito_riceve_documento_arricchito(
    database: None,
) -> None:
    """Il callback generico continua a ricevere il documento arricchito."""
    del database
    documento = documento_canonico()
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-callback-arricchito",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )

    async def callback(
        gara: mersenne_backend.persistenza.gara.Gara,
        arricchito: mersenne_backend.io.json.DocumentoJsonNativo,
    ) -> None:
        del gara
        assert isinstance(
            arricchito, mersenne_backend.io.json.DocumentoJsonNativo
        )
        assert arricchito.cronologia[0].viste is not None
        assert any(
            elemento.variazioni_viste is not None
            for elemento in arricchito.cronologia
        )

    await mersenne_backend.io.importazione_json.importa_json_completo(
        documento,
        amministratore.id,
        verifica_viste=False,
        verifica_in_transazione=callback,
    )


@pytest.mark.anyio
async def test_importa_riferimenti_logici_opachi_e_verifica_viste(
    database: None,
) -> None:
    """I riferimenti opachi restano equivalenti nelle viste ricalcolate."""
    del database
    documento = documento_canonico()
    sostituzioni = {
        "squadra:origine:1": "squadra-alfa-opaca",
        "squadra:origine:2": "squadra-beta-opaca",
        "squadra:origine:3": "squadra-ospite-opaca",
        "problema:origine:1": "problema-uno-opaco",
        "problema:origine:2": "problema-due-opaco",
    }
    documento = typing.cast(
        "dict[str, object]", rinomina_riferimenti(documento, sostituzioni)
    )
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-riferimenti-opachi",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    gara = await mersenne_backend.io.importazione_json.importa_json_completo(
        documento, amministratore.id, verifica_viste=True
    )
    assert (
        await mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=gara.id
        ).count()
        == 3
    )
    assert (
        await mersenne_backend.persistenza.problema.Problema.filter(
            gara_id=gara.id
        ).count()
        == 2
    )


@pytest.mark.anyio
async def test_importa_rivalida_un_modello_pydantic_modificato(
    database: None,
) -> None:
    """Non accetta un modello alterato dopo la validazione iniziale."""
    del database
    modello = mersenne_backend.io.json.valida_documento_json(
        json.dumps(documento_canonico())
    )
    alterato = modello.model_copy(
        update={
            "punto_finale": modello.punto_finale.model_copy(
                update={"sequenza": 1}
            )
        }
    )
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-modello-alterato",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    with pytest.raises(ValueError):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            alterato, amministratore.id
        )
    assert not await mersenne_backend.persistenza.gara.Gara.exists(
        nome="Gara canonica"
    )


@pytest.mark.anyio
async def test_importa_documento_canonico_e_riesporta(database: None) -> None:
    """Ricostruisce il documento canonico senza usare le viste come sorgente."""
    del database
    documento = documento_canonico()
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-canonico",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )

    gara = await mersenne_backend.io.importazione_json.importa_json_completo(
        documento, amministratore.id, verifica_viste=True
    )
    esportato = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=typing.cast(
                    "int | None",
                    typing.cast("dict[str, object]", documento["punto_finale"])[
                        "sequenza"
                    ],
                ),
                tempo=None,
            ),
        )
    )
    canonico = mersenne_backend.io.json.valida_documento_json(
        json.dumps(documento)
    ).model_dump(mode="json")
    ottenuto = esportato.model_dump(mode="json")

    assert senza_metadati(ottenuto) == senza_metadati(canonico)
    gara_persistita = await mersenne_backend.persistenza.gara.Gara.get(
        id=gara.id
    )
    assert (
        gara_persistita.chiave_sorteggio == canonico["gara"]["chiave_sorteggio"]
    )
    squadre_persistite = await (
        mersenne_backend.persistenza.squadra.Squadra.filter(
            gara_id=gara.id
        ).order_by("num")
    )
    assert [squadra.chiave_sorteggio for squadra in squadre_persistite] == [
        definizione["chiave_sorteggio"]
        for definizione in sorted(
            typing.cast("list[dict[str, object]]", documento["squadre"]),
            key=lambda elemento: typing.cast("int", elemento["num"]),
        )
    ]
    assert len(persistenti(canonico)) == 29
    assert any(
        not elemento.evento.persistente for elemento in esportato.cronologia
    )
    tipi_stato = await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara.id
    ).values_list("tipo", flat=True)
    assert "avanzamento_tempo" not in tipi_stato
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara.id
        ).values_list("ultima", flat=True)
        == 29
    )
    assert (
        await mersenne_backend.persistenza.tempo.StatoGara.filter(
            gara_id=gara.id
        ).count()
        == 5
    )
    assert (
        await mersenne_backend.persistenza.consegna.Consegna.filter(
            gara_id=gara.id
        ).count()
        == 4
    )
    assert (
        await mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
            gara_id=gara.id
        ).count()
        == 3
    )
    assert (
        await mersenne_backend.persistenza.jolly.RevisioneJolly.filter(
            gara_id=gara.id
        ).count()
        == 2
    )
    assert (
        await (mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale)
        .filter(gara_id=gara.id)
        .count()
        == 2
    )
    assert (
        await (mersenne_backend.persistenza.problema.RevisioneMultiariaProblema)
        .filter(gara_id=gara.id)
        .count()
        == 1
    )
    assert (
        await (mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra)
        .filter(gara_id=gara.id)
        .count()
        == 1
    )

    autore = await mersenne_backend.persistenza.consegna.Consegna.filter(
        gara_id=gara.id
    ).first()
    assert autore is not None
    assert autore.__dict__["inseritore_id"] == amministratore.id
    assert (
        await mersenne_backend.persistenza.tempo.StatoGara.filter(
            gara_id=gara.id, amministratore_id=amministratore.id
        ).count()
        == 5
    )
    assert set(
        await mersenne_backend.persistenza.consegna.Consegna.filter(
            gara_id=gara.id
        ).values_list("inseritore_id", flat=True)
    ) == {amministratore.id}
    assert set(
        await mersenne_backend.persistenza.consegna.RevisioneConsegna.filter(
            gara_id=gara.id
        ).values_list("inseritore_id", flat=True)
    ) == {amministratore.id}
    assert set(
        await mersenne_backend.persistenza.jolly.Jolly.filter(
            gara_id=gara.id
        ).values_list("inseritore_id", flat=True)
    ) == {amministratore.id}
    assert set(
        await mersenne_backend.persistenza.jolly.RevisioneJolly.filter(
            gara_id=gara.id
        ).values_list("inseritore_id", flat=True)
    ) == {amministratore.id}
    assert set(
        await mersenne_backend.persistenza.bonus_manuale.BonusManuale.filter(
            gara_id=gara.id
        ).values_list("inseritore_id", flat=True)
    ) == {amministratore.id}
    assert set(
        await (mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale)
        .filter(gara_id=gara.id)
        .values_list("inseritore_id", flat=True)
    ) == {amministratore.id}
    assert set(
        await mersenne_backend.persistenza.gara.RevisioneGara.filter(
            gara_id=gara.id
        ).values_list("inseritore_id", flat=True)
    ) == {amministratore.id}
    assert set(
        await (mersenne_backend.persistenza.problema.RevisioneUnariaProblema)
        .filter(gara_id=gara.id)
        .values_list("inseritore_id", flat=True)
    ) == {amministratore.id}
    assert set(
        await (mersenne_backend.persistenza.problema.RevisioneMultiariaProblema)
        .filter(gara_id=gara.id)
        .values_list("inseritore_id", flat=True)
    ) == {amministratore.id}
    assert set(
        await (mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra)
        .filter(gara_id=gara.id)
        .values_list("amministratore_id", flat=True)
    ) == {amministratore.id}
    assert set(
        await (mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra)
        .filter(gara_id=gara.id)
        .values_list("amministratore_id", flat=True)
    ) == {amministratore.id}


@pytest.mark.anyio
async def test_importa_e_riesporta_riferimento_logico_gara(
    database: None,
) -> None:
    """Un riferimento di risorsa uguale a ``gara`` attraversa il round-trip."""
    del database
    documento = documento_canonico()

    def rinomina(valore: object) -> object:
        if isinstance(valore, str):
            return "gara" if valore == "squadra:origine:1" else valore
        if isinstance(valore, list):
            return [rinomina(elemento) for elemento in valore]
        if isinstance(valore, dict):
            return {
                ("gara" if chiave == "squadra:origine:1" else chiave): rinomina(
                    elemento
                )
                for chiave, elemento in valore.items()
            }
        return valore

    documento = typing.cast("dict[str, object]", rinomina(documento))
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-riferimento-gara",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    gara = await mersenne_backend.io.importazione_json.importa_json_completo(
        documento, amministratore.id, verifica_viste=False
    )
    punto_finale = typing.cast("dict[str, object]", documento["punto_finale"])
    esportato = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=typing.cast("int", punto_finale["sequenza"]),
                tempo=None,
            ),
        )
    )
    assert len(esportato.squadre) == len(
        typing.cast("list[object]", documento["squadre"])
    )
    assert len(esportato.problemi) == len(
        typing.cast("list[object]", documento["problemi"])
    )
    cronologia_sorgente = typing.cast(
        "list[dict[str, object]]", documento["cronologia"]
    )
    persistenti_sorgente = [
        elemento
        for elemento in cronologia_sorgente
        if typing.cast("dict[str, object]", elemento["evento"])["persistente"]
    ]
    assert len(persistenti_sorgente) == sum(
        elemento.evento.persistente for elemento in esportato.cronologia
    )


@pytest.mark.anyio
async def test_importa_bonus_con_solo_tempo_non_assegna_punti_dallo_snapshot(
    database: None,
) -> None:
    """Un campo assente resta nullo anche se lo snapshot contiene il valore."""
    del database
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-bonus-parziale",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    documento = documento_canonico()
    evento_16 = evento_per_sequenza(documento, 18)
    evento_17 = evento_per_sequenza(documento, 19)
    evento_16["campi_modificati"] = {"tempo_gara": "00:02:16.000"}
    evento_16["tempo_gara"] = "00:02:16.000"
    evento_16_snapshot = typing.cast("dict[str, object]", evento_16["snapshot"])
    evento_16_snapshot["punti"] = 5
    evento_16_snapshot["tempo_gara"] = "00:02:16.000"
    evento_17_snapshot = typing.cast("dict[str, object]", evento_17["snapshot"])
    evento_17_snapshot["punti"] = 5
    evento_17_snapshot["tempo_gara"] = "00:02:16.000"
    evento_17["tempo_gara"] = "00:02:16.000"

    importata = await (
        mersenne_backend.io.importazione_json.importa_json_completo(
            json.dumps(documento), amministratore.id, verifica_viste=False
        )
    )
    revisione = await (
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale.get(
            gara_id=importata.id, sequenza=18
        )
    )
    assert revisione.punti is None
    assert revisione.tempo_gara_millisecondi == 136_000
    riesportata = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            importata.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=19, tempo=None
            ),
        )
    ).model_dump(mode="json")
    evento_riesportato = evento_per_sequenza(riesportata, 18)
    assert evento_riesportato["campi_modificati"] == {
        "tempo_gara": "00:02:16.000"
    }
    assert (
        typing.cast("dict[str, object]", evento_riesportato["snapshot"])[
            "punti"
        ]
        == 5
    )


@pytest.mark.anyio
async def test_importa_e_riesporta_tempo_non_multiplo_del_secondo(
    database: None,
) -> None:
    """Conserva esattamente tempi di gara con millisecondi non nulli."""
    del database
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-millisecondi",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    istante = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara millisecondi"
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara_id=gara.id,
        num=1,
        nome="Problema millisecondi",
        risposta_corretta=42,
    )
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara_id=gara.id, num=1, nome="Squadra millisecondi"
    )
    await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
        gara_id=gara.id,
        amministratore_id=amministratore.id,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=istante,
        sequenza=1,
    )
    await mersenne_backend.persistenza.consegna.Consegna.crea_importato(
        gara_id=gara.id,
        squadra_id=squadra.id,
        problema_id=problema.id,
        inseritore_id=amministratore.id,
        risposta_consegnata=42,
        sequenza=2,
        tempo_gara_millisecondi=1001,
        avvenuto_il=istante + dt.timedelta(milliseconds=1001),
    )
    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=2, tempo=None
            ),
        )
    )
    importata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento.model_dump_json(), amministratore.id, verifica_viste=True
        )
    )
    riesportata = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            importata.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=2, tempo=None
            ),
        )
    ).model_dump(mode="json")
    evento = evento_per_sequenza(riesportata, 2)
    assert evento["tempo_gara"] == "00:00:01.001"
    assert (
        await mersenne_backend.persistenza.consegna.Consegna.get(
            gara_id=importata.id
        ).values_list("tempo_gara_millisecondi", flat=True)
        == 1001
    )


@pytest.mark.anyio
async def test_importa_e_riesporta_gara_vuota_con_id_fisici_differenti(
    database: None,
) -> None:
    """Una gara vuota mantiene le definizioni e non i suoi ID fisici."""
    del database
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-vuoto",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    gara_originaria = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara vuota"
    )
    problema_originario = (
        await mersenne_backend.persistenza.problema.Problema.create(
            gara_id=gara_originaria.id,
            num=1,
            nome="Problema vuoto",
            risposta_corretta=42,
        )
    )
    squadra_originaria = (
        await mersenne_backend.persistenza.squadra.Squadra.create(
            gara_id=gara_originaria.id, num=1, nome="Squadra vuota"
        )
    )
    esportato = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara_originaria.id
        )
    )
    importata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            esportato.model_dump(mode="json"),
            amministratore.id,
            verifica_viste=True,
        )
    )
    assert importata.id != gara_originaria.id
    squadra_importata = await mersenne_backend.persistenza.squadra.Squadra.get(
        gara_id=importata.id
    )
    problema_importato = (
        await mersenne_backend.persistenza.problema.Problema.get(
            gara_id=importata.id
        )
    )
    assert squadra_importata.id != squadra_originaria.id
    assert problema_importato.id != problema_originario.id
    assert not await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=importata.id
    ).exists()
    riesportata = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            importata.id
        )
    ).model_dump(mode="json")
    assert senza_metadati(riesportata) == senza_metadati(
        esportato.model_dump(mode="json")
    )


@pytest.mark.anyio
async def test_importa_gara_non_avviata_con_revisione_strutturale(
    database: None,
) -> None:
    """Importa una revisione strutturale registrata prima dell'avvio."""
    del database
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-pre-avvio",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara pre-avvio"
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara_id=gara.id, num=1, nome="Problema originario", risposta_corretta=42
    )
    await mersenne_backend.persistenza.squadra.Squadra.create(
        gara_id=gara.id, num=1, nome="Squadra"
    )
    istante = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)
    await (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema.crea_importato
    )(
        gara_id=gara.id,
        problema_id=problema.id,
        inseritore_id=amministratore.id,
        nome="Problema revisionato",
        sequenza=1,
        revisione_precedente_tipo=None,
        revisione_precedente_id=None,
        avvenuto_il=istante,
    )
    documento = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=None
            ),
        )
    )
    importata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento.model_dump(mode="json"),
            amministratore.id,
            verifica_viste=True,
        )
    )
    assert importata.id != gara.id
    revisione = await (
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema.filter(
            gara_id=importata.id
        ).get()
    )
    assert revisione.nome == "Problema revisionato"
    assert revisione.avvenuto_il == istante
    riesportato = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            importata.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=1, tempo=None
            ),
        )
    ).model_dump(mode="json")
    assert senza_metadati(riesportato) == senza_metadati(
        documento.model_dump(mode="json")
    )


@pytest.mark.anyio
async def test_importazione_fallita_annulla_i_record_creati(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un errore finale annulla anche le assegnazioni già persistite."""
    del database
    documento = documento_canonico()
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-rollback",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    inseritore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore-importazione-annullata",
        hash_password="hash sintetico",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.INSERITORE,
    )

    async def fallisci(*args: object, **kwargs: object) -> typing.NoReturn:
        del args, kwargs
        raise ValueError("errore di verifica simulato")

    with monkeypatch.context() as contesto:
        contesto.setattr(
            mersenne_backend.persistenza.sequenza_gara.SequenzaGara,
            "create",
            fallisci,
        )
        with pytest.raises(ValueError, match="verifica simulato"):
            await mersenne_backend.io.importazione_json.importa_json_completo(
                documento, amministratore.id
            )
    await verifica_assenza_record_gara("Gara canonica")
    assert await mersenne_backend.persistenza.utente.Utente.filter(
        id=inseritore.id
    ).exists()


@pytest.mark.anyio
async def test_importazione_rifiuta_contatore_divergente_e_annulla(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Il contatore importato deve coincidere con gli eventi persistiti."""
    del database
    documento = documento_canonico()
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-contatore", hash_password="hash"
    )
    recupera_contatore = (
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get
    )

    async def recupera_contatore_divergente(
        cls: type[mersenne_backend.persistenza.sequenza_gara.SequenzaGara],
        *,
        gara_id: int,
        using_db: tortoise.backends.base.client.BaseDBAsyncClient | None = None,
    ) -> mersenne_backend.persistenza.sequenza_gara.SequenzaGara:
        del cls
        contatore = await recupera_contatore(gara_id=gara_id, using_db=using_db)
        contatore.ultima += 1
        return contatore

    monkeypatch.setattr(
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara,
        "get",
        classmethod(recupera_contatore_divergente),
    )
    with pytest.raises(RuntimeError, match="contatore non coincide"):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento, amministratore.id
        )
    await verifica_assenza_record_gara("Gara canonica")


@pytest.mark.anyio
async def test_importazione_rifiuta_vista_incoerente_e_annulla(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una discrepanza derivata annulla l'importazione già avviata."""
    del database
    documento = documento_canonico()
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-viste",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    mock = unittest.mock.AsyncMock(
        wraps=mersenne_backend.io.esportazione_json.esporta_json_completo
    )

    async def esporta_incoerente(
        gara_id: int,
        punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara
        | None = None,
    ) -> mersenne_backend.io.json.DocumentoJsonNativo:
        risultato = await mock._mock_wraps(gara_id, punto_finale)
        elemento = risultato.cronologia[0]
        viste = next(
            mersenne_backend.io.json.ricostruisci_viste(risultato.cronologia)
        )
        classifica = list(viste.classifica_squadre)
        classifica[0] = classifica[0].model_copy(
            update={"punteggio_totale": classifica[0].punteggio_totale + 1}
        )
        cronologia = list(risultato.cronologia)
        cronologia[0] = elemento.model_copy(
            update={
                "viste": viste.model_copy(
                    update={"classifica_squadre": classifica}
                ),
                "variazioni_viste": None,
            }
        )
        return mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
            risultato.model_copy(update={"cronologia": cronologia}).model_dump(
                mode="python"
            )
        )

    mock.side_effect = esporta_incoerente
    monkeypatch.setattr(
        mersenne_backend.io.esportazione_json, "esporta_json_completo", mock
    )
    with pytest.raises(ValueError, match="vista importata"):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento, amministratore.id, verifica_viste=True
        )
    await verifica_assenza_record_gara("Gara canonica")


@pytest.mark.anyio
async def test_importazione_rifiuta_vista_documentale_alterata(
    database: None,
) -> None:
    """Le viste alterate sono rifiutate senza diventare dati sorgente."""
    del database
    documento = documento_canonico()
    cronologia = typing.cast("list[dict[str, object]]", documento["cronologia"])
    elemento = cronologia[0]
    viste = typing.cast("dict[str, object]", elemento["viste"])
    classifica = typing.cast(
        "list[dict[str, object]]", viste["classifica_squadre"]
    )
    classifica[0]["punteggio_totale"] = (
        typing.cast("int", classifica[0]["punteggio_totale"]) + 1
    )
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-vista-documentale",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    importata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento, amministratore.id, verifica_viste=False
        )
    )
    esportata = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            importata.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=4, tempo=None
            ),
        )
    )
    voce_esportata = esportata.model_dump(mode="json")["cronologia"][0]
    assert (
        voce_esportata["viste"]["classifica_squadre"][0]["punteggio_totale"]
        != (classifica[0]["punteggio_totale"])
    )
    modelli = (
        mersenne_backend.persistenza.gara.Gara,
        mersenne_backend.persistenza.squadra.Squadra,
        mersenne_backend.persistenza.problema.Problema,
        mersenne_backend.persistenza.consegna.Consegna,
        mersenne_backend.persistenza.jolly.Jolly,
        mersenne_backend.persistenza.bonus_manuale.BonusManuale,
    )
    conteggi_prima = {
        modello: await modello.all().count() for modello in modelli
    }
    with pytest.raises(ValueError, match="vista importata"):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento, amministratore.id, verifica_viste=True
        )
    conteggi_dopo = {
        modello: await modello.all().count() for modello in modelli
    }
    assert conteggi_dopo == conteggi_prima
    assert (
        await mersenne_backend.persistenza.gara.Gara.filter(
            nome="Gara canonica"
        ).count()
        == 1
    )
    gara_preservata = await mersenne_backend.persistenza.gara.Gara.filter(
        nome="Gara canonica"
    ).first()
    assert gara_preservata is not None
    assert gara_preservata.id == importata.id


@pytest.mark.anyio
async def test_importazione_rifiuta_cronologia_esportata_incompleta(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una cronologia derivata incompleta annulla l'importazione."""
    del database
    documento = documento_canonico()
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-cronologia",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    mock = unittest.mock.AsyncMock(
        wraps=mersenne_backend.io.esportazione_json.esporta_json_completo
    )

    async def esporta_incompleta(
        gara_id: int,
        punto_finale: mersenne_backend.dominio.punto_gara.PuntoGara
        | None = None,
    ) -> mersenne_backend.io.json.DocumentoJsonNativo:
        risultato = await mock._mock_wraps(gara_id, punto_finale)
        return risultato.model_copy(
            update={"cronologia": list(risultato.cronologia[1:])}
        )

    mock.side_effect = esporta_incompleta
    monkeypatch.setattr(
        mersenne_backend.io.esportazione_json, "esporta_json_completo", mock
    )
    with pytest.raises(ValueError, match="eventi persistenti"):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento, amministratore.id, verifica_viste=True
        )
    assert not await mersenne_backend.persistenza.gara.Gara.exists(
        nome="Gara canonica"
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "alterazione", ("periodo", "campo", "vista", "duplicato")
)
async def test_importazione_verifica_virtuali_presenti(
    database: None, alterazione: str
) -> None:
    """I virtuali presenti devono coincidere con quelli rigenerabili."""
    del database
    documento = documento_canonico()
    documento_valido = copy.deepcopy(documento)
    cronologia = typing.cast("list[dict[str, object]]", documento["cronologia"])
    indice = next(
        indice
        for indice, elemento in enumerate(cronologia)
        if not typing.cast("dict[str, object]", elemento["evento"])[
            "persistente"
        ]
    )
    virtuale = cronologia[indice]
    evento = typing.cast("dict[str, object]", virtuale["evento"])
    if alterazione == "periodo":
        evento["periodo_incremento"] = 999
    elif alterazione == "campo":
        punto_richiesto = typing.cast(
            "dict[str, object]", evento["punto_richiesto"]
        )
        punto_richiesto["tempo"] = "00:02:01.000"
    elif alterazione == "vista":
        variazioni = typing.cast(
            "dict[str, object]", virtuale["variazioni_viste"]
        )
        classifica = typing.cast(
            "dict[str, object]", variazioni["classifica_squadre"]
        )
        modifica = typing.cast(
            "list[dict[str, object]]", classifica["modifica"]
        )
        modifica[0]["punteggio_totale"] = (
            typing.cast("int", modifica[0]["punteggio_totale"]) + 1
        )
    else:
        cronologia.insert(indice + 1, copy.deepcopy(virtuale))
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente=f"importatore-virtuale-{alterazione}",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    importata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento_valido, amministratore.id, verifica_viste=True
        )
    )
    modelli = (
        mersenne_backend.persistenza.gara.Gara,
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara,
        mersenne_backend.persistenza.squadra.Squadra,
        mersenne_backend.persistenza.problema.Problema,
        mersenne_backend.persistenza.tempo.StatoGara,
        mersenne_backend.persistenza.consegna.Consegna,
        mersenne_backend.persistenza.consegna.RevisioneConsegna,
        mersenne_backend.persistenza.jolly.Jolly,
        mersenne_backend.persistenza.jolly.RevisioneJolly,
        mersenne_backend.persistenza.bonus_manuale.BonusManuale,
        mersenne_backend.persistenza.bonus_manuale.RevisioneBonusManuale,
        mersenne_backend.persistenza.gara.RevisioneGara,
        mersenne_backend.persistenza.problema.RevisioneUnariaProblema,
        mersenne_backend.persistenza.problema.RevisioneMultiariaProblema,
        mersenne_backend.persistenza.squadra.RevisioneUnariaSquadra,
        mersenne_backend.persistenza.squadra.RevisioneMultiariaSquadra,
    )
    conteggi_prima = {
        modello: await modello.all().count() for modello in modelli
    }
    with pytest.raises(
        ValueError, match=r"aggiornamento virtuale|vista virtuale"
    ):
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento, amministratore.id, verifica_viste=True
        )
    assert {
        modello: await modello.all().count() for modello in modelli
    } == conteggi_prima
    assert await mersenne_backend.persistenza.gara.Gara.exists(id=importata.id)


@pytest.mark.anyio
async def test_reimport_virtuale_alterato_senza_verifica_non_influenza_replay(
    database: None,
) -> None:
    """Un virtuale alterato non diventa sorgente senza verifica viste."""
    del database
    documento_originale = documento_canonico()
    documento = copy.deepcopy(documento_originale)
    cronologia = typing.cast("list[dict[str, object]]", documento["cronologia"])
    virtuale = next(
        elemento
        for elemento in cronologia
        if not typing.cast("dict[str, object]", elemento["evento"])[
            "persistente"
        ]
    )
    evento = typing.cast("dict[str, object]", virtuale["evento"])
    evento["periodo_incremento"] = 999
    variazioni_virtuali = typing.cast(
        "dict[str, object]", virtuale["variazioni_viste"]
    )
    classifica_virtuale = typing.cast(
        "dict[str, object]", variazioni_virtuali["classifica_squadre"]
    )
    modifica_virtuale = typing.cast(
        "list[dict[str, object]]", classifica_virtuale["modifica"]
    )
    modifica_virtuale[0]["punteggio_totale"] = (
        typing.cast("int", modifica_virtuale[0]["punteggio_totale"]) + 1
    )
    amministratore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="importatore-virtuale-senza-verifica",
        hash_password="hash",
        ruolo=mersenne_backend.persistenza.utente.RuoloUtente.AMMINISTRATORE,
    )
    importata_originale = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento_originale, amministratore.id, verifica_viste=False
        )
    )
    importata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            documento, amministratore.id, verifica_viste=False
        )
    )
    riesportata = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            importata.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=29, tempo=dt.timedelta(minutes=4)
            ),
        )
    ).model_dump(mode="json")
    virtuali = [
        elemento
        for elemento in riesportata["cronologia"]
        if not typing.cast("dict[str, object]", elemento["evento"])[
            "persistente"
        ]
    ]
    assert all(
        typing.cast("dict[str, object]", elemento["evento"])[
            "periodo_incremento"
        ]
        != 999
        for elemento in virtuali
    )
    riesportata_originale = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            importata_originale.id,
            mersenne_backend.dominio.punto_gara.PuntoGara(
                sequenza=29, tempo=dt.timedelta(minutes=4)
            ),
        )
    ).model_dump(mode="json")
    riesportata["esportato_il"] = riesportata_originale["esportato_il"]
    assert senza_metadati(riesportata) == senza_metadati(riesportata_originale)
    assert cronologia_espansa(riesportata) == cronologia_espansa(
        documento_originale
    )
