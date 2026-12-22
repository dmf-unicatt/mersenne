# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Test dello schema logico JSON nativo."""

import copy
import datetime as dt
import json
import pathlib
import types
import typing

import pydantic
import pytest

import mersenne_backend.io.json


def configurazione() -> dict[str, object]:
    """Restituisce una configurazione completa con valori nulli."""
    return {
        "durata_secondi": 300,
        "durata_crescita_secondi": 240,
        "durata_oscuramento_secondi": 0,
        "intervallo_incremento_punti_problema_secondi": 30,
        "incremento_punti_problema_per_intervallo": 2,
        "blocco_incremento_punti_problema_dopo_soluzioni_corrette": 2,
        "incremento_punti_problema_per_risposta_errata": 3,
        (
            "blocco_incremento_punti_problema_per_risposta_errata_"
            "dopo_soluzioni_corrette"
        ): 1,
        "max_risposte_errate_per_squadra_per_incremento_punti_problema": 1,
        "penalita_punti_squadra_per_risposta_errata": 10,
        "bonus_punti_per_ordine_risposte_corrette": [20, 15, 10],
        "bonus_punti_per_soluzione_completa": [50, 40],
        "criteri_spareggio": ["punteggio_jolly", "numero_squadra"],
        "punti_iniziali_squadra": None,
        "moltiplicatore_jolly": 2,
        "criterio_assegnazione_premi": None,
    }


def viste() -> dict[str, list[dict[str, object]]]:
    """Restituisce quattro viste complete, con i campi annidati."""
    return {
        "classifica_squadre": [
            {
                "posizione": 1,
                "squadra": "squadra:origine:1",
                "punti_iniziali": 20,
                "punti_problemi": 22,
                "penalita_punti_per_risposte_errate": -10,
                "bonus_punti_per_ordine_risposte_corrette": 20,
                "bonus_punti_per_soluzione_completa": 0,
                "bonus_manuali": 5,
                "punteggio_totale": 57,
                "premio_assegnato": False,
                "premio_problema": None,
                "punteggio_premio": None,
            }
        ],
        "stato_problemi": [
            {
                "problema": "problema:origine:1",
                "squadra": "squadra:origine:1",
                "risolto": True,
                "risposte_errate": 1,
                "ha_jolly": True,
                "jolly_utilizzato": True,
            }
        ],
        "contatori_problemi": [
            {
                "problema": "problema:origine:1",
                "valore_iniziale": 20,
                "risposte_corrette": 1,
                "risposte_errate": 1,
                "incremento_punti_per_risposte_errate": 3,
                "crescita_punti_per_tempo": 2,
                "per_squadra": {
                    "squadra:origine:1": {
                        "risposte_corrette": 1,
                        "risposte_errate": 1,
                        "punti_problema": 22,
                        "penalita_punti_per_risposte_errate": -10,
                        "sequenza_prima_risposta_corretta": 4,
                        "bonus_punti_per_ordine_risposte_corrette": 20,
                        "ha_jolly": True,
                        "jolly_utilizzato": True,
                        "punteggio_per_premio": None,
                    }
                },
            }
        ],
        "punteggi_problemi": [
            {
                "problema": "problema:origine:1",
                "num": 1,
                "nome": "Problema 1",
                "valore_problema": 22,
                "bonus_punti_per_ordine_risposte_corrette": 20,
                "bloccato": False,
            }
        ],
    }


def documento(
    eventi: list[dict[str, object]], **extra: object
) -> dict[str, object]:
    """Costruisce un documento minimo con la struttura normativa."""
    punti = [
        typing.cast("dict[str, object]", evento.get("punto", {}))
        for evento in eventi
    ]
    punto_finale = max(
        punti,
        key=lambda punto: (
            punto.get("sequenza") is not None,
            punto.get("sequenza") or -1,
            punto.get("tempo") or "",
        ),
        default={"sequenza": None, "tempo": None},
    )
    for evento in eventi:
        if evento.get("persistente", True):
            evento.setdefault(
                "esecuzione_id", "00000000-0000-4000-8000-000000000001"
            )
            evento.setdefault(
                "linea_autorita_id", "00000000-0000-4000-8000-000000000002"
            )
    risultato: dict[str, object] = {
        "formato": "mersenne",
        "versione_formato": 1,
        "esportato_il": "2030-01-01T00:00:00Z",
        "modalita": "completo",
        "punto_finale": punto_finale,
        "gara": {
            "riferimento": "gara:1",
            "identita": "00000000-0000-4000-8000-000000000003",
            "esecuzione_id": "00000000-0000-4000-8000-000000000001",
            "linea_autorita_id": "00000000-0000-4000-8000-000000000002",
            "chiave_sorteggio": 101,
            "nome": "Gara",
            "configurazione_iniziale": configurazione(),
        },
        "squadre": [
            {
                "riferimento": "squadra:origine:1",
                "identita": "00000000-0000-4000-8000-000000000004",
                "chiave_sorteggio": 11,
                "num": 1,
                "nome": "Squadra",
                "ospite": False,
                "sequenza_creazione": 0,
                "tempo_creazione": None,
            }
        ],
        "problemi": [
            {
                "riferimento": "problema:origine:1",
                "identita": "00000000-0000-4000-8000-000000000005",
                "num": 1,
                "nome": "Problema",
                "risposta_corretta": 42,
                "valore_iniziale": 20,
                "sequenza_creazione": 0,
                "tempo_creazione": None,
            }
        ],
        "cronologia": [
            (
                {"evento": evento, "viste": viste()}
                if indice == 0
                else {"evento": evento, "variazioni_viste": {}}
            )
            for indice, evento in enumerate(eventi)
        ],
    }
    risultato.update(extra)
    return risultato


def evento_stato(sequenza: int = 1) -> dict[str, object]:
    """Costruisce un evento persistente di stato."""
    tempo = "00:00:00.000"
    return {
        "tipo": "avvio",
        "persistente": True,
        "esecuzione_id": "00000000-0000-4000-8000-000000000001",
        "linea_autorita_id": "00000000-0000-4000-8000-000000000002",
        "sequenza": sequenza,
        "punto": {"sequenza": sequenza, "tempo": tempo},
        "tempo_registrazione": tempo,
        "avvenuto_il": "2030-01-01T00:00:00Z",
        "stato": "avvio",
        "tempo_gara": tempo,
    }


def documenti_canonici() -> tuple[dict[str, object], dict[str, object]]:
    """Estrae gli esempi canonici completi dall'inventario approvato."""
    percorso = (
        pathlib.Path(__file__).parents[4]
        / "docs"
        / ("inventario-funzionalita-migrazione.md")
    )
    testo = percorso.read_text(encoding="utf-8")
    marcatori = (
        "Esempio canonico completo:",
        "Esempio concreto di export incrementale",
    )
    documenti: list[dict[str, object]] = []
    for marcatore in marcatori:
        inizio = testo.index("```json", testo.index(marcatore)) + len("```json")
        fine = testo.index("```", inizio)
        documenti.append(json.loads(testo[inizio:fine]))
    return typing.cast(
        "tuple[dict[str, object], dict[str, object]]", tuple(documenti)
    )


def evento_canonico(
    documento: dict[str, object],
    *,
    tipo: str,
    sequenza: int | None = None,
    riferimento: str | None = None,
    riferimento_originario: str | None = None,
    operazione: str | None = None,
    periodo_incremento: int | None = None,
) -> tuple[int, dict[str, typing.Any]]:
    """Seleziona un evento canonico tramite criteri semantici univoci."""
    cronologia = typing.cast(
        "list[dict[str, typing.Any]]", documento["cronologia"]
    )
    candidati = []
    for indice, elemento in enumerate(cronologia):
        evento = elemento["evento"]
        if (
            evento.get("tipo") == tipo
            and (sequenza is None or evento.get("sequenza") == sequenza)
            and (
                riferimento is None or evento.get("riferimento") == riferimento
            )
            and (
                riferimento_originario is None
                or evento.get("riferimento_evento_originale")
                == riferimento_originario
            )
            and (operazione is None or evento.get("operazione") == operazione)
            and (
                periodo_incremento is None
                or evento.get("periodo_incremento") == periodo_incremento
            )
        ):
            candidati.append((indice, evento))
    assert len(candidati) == 1, (
        tipo,
        sequenza,
        riferimento,
        operazione,
        periodo_incremento,
    )
    return candidati[0]


def con_snapshot(
    documento: dict[str, object], indice: int
) -> dict[str, object]:
    """Promuove un elemento canonico al primo snapshot di un incrementale."""
    modello = mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
        documento
    )
    cronologia = typing.cast("list[dict[str, object]]", documento["cronologia"])
    elemento = copy.deepcopy(cronologia[indice])
    elemento.pop("variazioni_viste", None)
    elemento["viste"] = list(
        mersenne_backend.io.json.ricostruisci_viste(modello.cronologia)
    )[indice].model_dump(mode="json")
    return elemento


def test_valida_documento_completo_con_configurazione_completa() -> None:
    """La struttura completa conserva configurazione, punti e viste."""
    risultato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(documento([evento_stato()]))
    )

    assert isinstance(risultato, mersenne_backend.io.json.DocumentoJsonNativo)
    assert risultato.gara.configurazione_iniziale.punti_iniziali_squadra is None
    assert risultato.cronologia[0].viste is not None
    assert (
        risultato.cronologia[0].viste.classifica_squadre[0].bonus_manuali == 5
    )


def test_esempi_canonici_completo_e_incrementale_sono_validi_e_stabili() -> (
    None
):
    """Gli esempi approvati sono validi e non cambiano in serializzazione."""
    completo, incrementale = documenti_canonici()
    modello_completo = (
        mersenne_backend.io.json.DocumentoJsonNativo.model_validate(completo)
    )
    modello_incrementale = (
        mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
            incrementale
        )
    )

    assert modello_completo.model_dump(mode="json") == completo
    assert modello_incrementale.model_dump(mode="json") == incrementale
    assert modello_completo.modalita == "completo"
    assert modello_incrementale.modalita == "incrementale"


@pytest.mark.parametrize("valore", ["non-un-uuid", 17])
def test_identita_condivisibile_rifiuta_forme_non_uuid(valore: object) -> None:
    """Le identità condivisibili accettano solo UUID validi."""
    completo, _ = documenti_canonici()
    gara = typing.cast("dict[str, object]", completo["gara"])
    gara["identita"] = valore
    with pytest.raises(pydantic.ValidationError, match="non è un UUID"):
        mersenne_backend.io.json.DocumentoJsonNativo.model_validate(completo)


def test_identita_risorse_univoche_nel_solo_ambito_tipo_gara() -> None:
    """Team e problemi condividono UUID soltanto entro il proprio ambito."""
    completo, _ = documenti_canonici()
    squadre = typing.cast("list[dict[str, object]]", completo["squadre"])
    problemi = typing.cast("list[dict[str, object]]", completo["problemi"])
    squadre[0]["identita"] = problemi[0]["identita"]
    mersenne_backend.io.json.DocumentoJsonNativo.model_validate(completo)

    seconda_squadra = copy.deepcopy(squadre[0])
    seconda_squadra.update(
        riferimento="squadra:origine:2",
        num=2,
        chiave_sorteggio=12,
        identita=squadre[0]["identita"],
    )
    squadre.append(seconda_squadra)
    with pytest.raises(
        pydantic.ValidationError, match="identità delle squadre"
    ):
        mersenne_backend.io.json.DocumentoJsonNativo.model_validate(completo)


def test_coordinate_canoniche_persistenti_devono_essere_complete() -> None:
    """Un evento persistente non può avere una sola coordinata canonica."""
    completo, _ = documenti_canonici()
    cronologia = typing.cast("list[dict[str, object]]", completo["cronologia"])
    evento = next(
        typing.cast("dict[str, object]", elemento["evento"])
        for elemento in cronologia
        if typing.cast("dict[str, object]", elemento["evento"])["persistente"]
    )
    evento.pop("linea_autorita_id")
    with pytest.raises(pydantic.ValidationError, match="linea_autorita_id"):
        mersenne_backend.io.json.DocumentoJsonNativo.model_validate(completo)


def test_documento_ammette_jolly_dopo_un_eliminazione() -> None:
    """La validazione libera la squadra dopo l'eliminazione effettiva."""
    documento, _ = documenti_canonici()
    cronologia = typing.cast("list[dict[str, object]]", documento["cronologia"])
    duplicato = next(
        copy.deepcopy(elemento)
        for elemento in cronologia
        if typing.cast("dict[str, object]", elemento["evento"])["tipo"]
        == "jolly"
    )
    duplicato.pop("viste", None)
    duplicato["variazioni_viste"] = {}
    punto_finale = typing.cast("dict[str, object]", documento["punto_finale"])
    evento = typing.cast("dict[str, object]", duplicato["evento"])
    sequenza = typing.cast("int", punto_finale["sequenza"]) + 1
    evento["riferimento"] = "jolly:PROT:999"
    evento["riferimento_evento_originale"] = "jolly:PROT:999"
    evento["sequenza"] = sequenza
    evento["tempo_gara"] = punto_finale["tempo"]
    evento["tempo_registrazione"] = punto_finale["tempo"]
    evento["punto"] = {"sequenza": sequenza, "tempo": punto_finale["tempo"]}
    punto_finale["sequenza"] = sequenza
    cronologia.append(duplicato)
    mersenne_backend.io.json.DocumentoJsonNativo.model_validate(documento)
    sorgente = copy.deepcopy(documento)
    sorgente["cronologia"] = [
        {"evento": elemento["evento"]}
        for elemento in typing.cast(
            "list[dict[str, object]]", sorgente["cronologia"]
        )
    ]
    mersenne_backend.io.json.DocumentoJsonSorgenteModello.model_validate(
        sorgente
    )


def test_modello_sorgente_esclude_le_viste_derivate() -> None:
    """Il livello sorgente non usa liste vuote come viste non calcolate."""
    completo, _ = documenti_canonici()
    completo_sorgente = copy.deepcopy(completo)
    completo_sorgente["cronologia"] = [
        {"evento": elemento["evento"]}
        for elemento in typing.cast(
            "list[dict[str, object]]", completo_sorgente["cronologia"]
        )
    ]
    sorgente = (
        mersenne_backend.io.json.DocumentoJsonSorgenteModello.model_validate(
            completo_sorgente
        )
    )
    assert not isinstance(
        sorgente, mersenne_backend.io.json.DocumentoJsonNativo
    )
    assert all(
        not hasattr(elemento, "classifica_squadre")
        for elemento in sorgente.cronologia
    )
    cronologia = typing.cast(
        "list[dict[str, object]]",
        sorgente.model_dump(mode="python")["cronologia"],
    )
    assert all("classifica_squadre" not in elemento for elemento in cronologia)
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.io.json.DocumentoJsonSorgenteModello.model_validate(
            completo
        )
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.io.json.DocumentoJsonNativo.model_validate(sorgente)


def test_conversione_da_arricchito_isola_gli_eventi_mutabili() -> None:
    """La conversione sorgente non condivide gli eventi con l'arricchito."""
    completo, _ = documenti_canonici()
    arricchito = mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
        completo
    )
    sorgente = mersenne_backend.io.json.DocumentoJsonSorgente(
        arricchito
    ).documento

    evento_sorgente = typing.cast(
        "mersenne_backend.io.json.EventoStato", sorgente.cronologia[0].evento
    )
    evento_arricchito = typing.cast(
        "mersenne_backend.io.json.EventoStato", arricchito.cronologia[0].evento
    )
    assert evento_sorgente is not evento_arricchito
    evento_sorgente.sequenza = (evento_sorgente.sequenza or 0) + 1
    assert evento_sorgente.sequenza != evento_arricchito.sequenza


@pytest.mark.parametrize("indice", [0, 1])
def test_conversione_sorgente_conserva_tutti_i_dati_non_derivati(
    indice: int,
) -> None:
    """La conversione completa e incrementale elimina soltanto le viste."""
    completo, incrementale = documenti_canonici()
    dati = (completo, incrementale)[indice]
    arricchito = mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
        dati
    )
    sorgente = mersenne_backend.io.json.DocumentoJsonSorgente(
        arricchito
    ).documento

    atteso = copy.deepcopy(dati)
    atteso["cronologia"] = [
        {"evento": elemento["evento"]}
        for elemento in typing.cast(
            "list[dict[str, object]]", atteso["cronologia"]
        )
    ]
    assert sorgente.model_dump(mode="json") == atteso
    tipi = [elemento.evento.tipo for elemento in sorgente.cronologia]
    assert "avanzamento_tempo" in tipi
    if indice == 0:
        assert "revisione_consegna" in tipi
        assert "revisione_gara" in tipi


def test_riferimento_logico_gara_non_collide_con_la_catena_interna() -> None:
    """Il riferimento opaco ``gara`` resta disponibile alle risorse."""
    completo, _ = documenti_canonici()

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

    documento = typing.cast(
        "dict[str, object]", rinomina(copy.deepcopy(completo))
    )
    validato = mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
        documento
    )
    assert validato.squadre[0].riferimento == "gara"


def test_documento_completo_vuoto_non_raggiunge_punti_non_rappresentabili() -> (
    None
):
    """Una gara vuota distingue sequenza nulla e tempo zero senza avvio."""
    dati = documento([])
    dati["punto_finale"] = {"sequenza": 27, "tempo": None}
    with pytest.raises(pydantic.ValidationError, match="senza eventi"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(dati))

    dati = documento([])
    dati["punto_finale"] = {"sequenza": 0, "tempo": "00:00:00.000"}
    with pytest.raises(pydantic.ValidationError, match="tempo zero"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(dati))

    dati = documento([])
    dati["punto_finale"] = {"sequenza": None, "tempo": "00:00:00.000"}
    with pytest.raises(pydantic.ValidationError, match="sequenza del punto"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(dati))

    dati = documento([])
    with pytest.raises(
        pydantic.ValidationError, match=r"sequenza.*punto finale"
    ):
        mersenne_backend.io.json.valida_documento_json(json.dumps(dati))


def test_documento_canonico_rifiuta_metadati_di_creazione_incoerenti() -> None:
    """I metadati delle definizioni rispettano la cronologia rappresentata."""
    completo, _ = documenti_canonici()
    completo = typing.cast("dict[str, typing.Any]", completo)

    def rifiuta(sequenza: int, tempo: str | None) -> None:
        dati = copy.deepcopy(completo)
        squadra = typing.cast("list[dict[str, typing.Any]]", dati["squadre"])[0]
        squadra["sequenza_creazione"] = sequenza
        squadra["tempo_creazione"] = tempo
        with pytest.raises(pydantic.ValidationError):
            mersenne_backend.io.json.valida_documento_json(json.dumps(dati))

    rifiuta(999, "00:00:00.000")
    rifiuta(0, "00:00:05.000")
    rifiuta(26, "00:03:50.000")
    rifiuta(27, "00:10:00.000")
    rifiuta(8, None)


def test_metadati_creazione_verificano_tempo_e_sequenza_locali() -> None:
    """I metadati non possono riferirsi a uno stato temporale incoerente."""
    completo, _ = documenti_canonici()
    mersenne_backend.io.json.valida_documento_json(json.dumps(completo))

    creazione_dopo_punto_finale = typing.cast(
        "dict[str, typing.Any]", copy.deepcopy(completo)
    )
    creazione_dopo_punto_finale["squadre"][0].update(
        {"sequenza_creazione": 29, "tempo_creazione": "00:04:01.000"}
    )
    with pytest.raises(pydantic.ValidationError, match="segue il punto finale"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(creazione_dopo_punto_finale)
        )

    creazione_dopo_utilizzo = typing.cast(
        "dict[str, typing.Any]", copy.deepcopy(completo)
    )
    squadra = creazione_dopo_utilizzo["squadre"][0]
    consegna = evento_canonico(
        creazione_dopo_utilizzo, tipo="consegna", sequenza=4
    )[1]
    assert consegna["squadra"] == squadra["riferimento"]
    squadra.update({"sequenza_creazione": 4, "tempo_creazione": "00:01:10.000"})
    with pytest.raises(
        pydantic.ValidationError,
        match="è successiva a un evento che la utilizza",
    ):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(creazione_dopo_utilizzo)
        )

    senza_secondo_evento = typing.cast(
        "dict[str, typing.Any]", copy.deepcopy(completo)
    )
    senza_secondo_evento["cronologia"] = [
        elemento
        for elemento in senza_secondo_evento["cronologia"]
        if elemento["evento"].get("sequenza") != 2
    ]
    senza_secondo_evento["squadre"][0]["sequenza_creazione"] = 2
    senza_secondo_evento["squadre"][0]["tempo_creazione"] = None
    with pytest.raises(pydantic.ValidationError, match="non appartiene"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(senza_secondo_evento)
        )

    pre_avvio = typing.cast(
        "dict[str, typing.Any]", documento([evento_stato()])
    )
    pre_avvio["cronologia"][0]["evento"].update(
        {"tipo": "sospensione", "stato": "sospensione"}
    )
    pre_avvio["squadre"][0]["sequenza_creazione"] = 1
    pre_avvio["squadre"][0]["tempo_creazione"] = "00:00:00.000"
    with pytest.raises(pydantic.ValidationError, match="prima dell'avvio"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(pre_avvio))

    tempo_precedente = typing.cast(
        "dict[str, typing.Any]", documento([evento_stato(), evento_stato(2)])
    )
    tempo_precedente["cronologia"][1]["evento"].update(
        {
            "tipo": "sospensione",
            "stato": "sospensione",
            "punto": {"sequenza": 2, "tempo": "00:00:10.000"},
            "tempo_registrazione": "00:00:10.000",
            "tempo_gara": "00:00:10.000",
        }
    )
    tempo_precedente["squadre"][0]["sequenza_creazione"] = 2
    tempo_precedente["squadre"][0]["tempo_creazione"] = "00:00:05.000"
    with pytest.raises(pydantic.ValidationError, match="precede"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(tempo_precedente)
        )

    sospensione = typing.cast(
        "dict[str, typing.Any]", documento([evento_stato()])
    )
    sospensione["cronologia"][0]["evento"].update(
        {"tipo": "sospensione", "stato": "sospensione"}
    )
    with pytest.raises(pydantic.ValidationError, match="prima dell'avvio"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(sospensione))

    sospensione = evento_stato(2)
    sospensione.update(
        {
            "tipo": "sospensione",
            "stato": "sospensione",
            "punto": {"sequenza": 2, "tempo": "00:00:20.000"},
            "tempo_registrazione": "00:00:20.000",
            "avvenuto_il": "2030-01-01T00:00:20Z",
            "tempo_gara": "00:00:20.000",
        }
    )
    ripresa = evento_stato(3)
    ripresa.update(
        {
            "tipo": "ripresa",
            "stato": "ripresa",
            "punto": {"sequenza": 3, "tempo": "00:00:20.000"},
            "tempo_registrazione": "00:00:20.000",
            "avvenuto_il": "2030-01-01T00:00:21Z",
            "tempo_gara": "00:00:20.000",
        }
    )
    creazione_in_sospensione = typing.cast(
        "dict[str, typing.Any]",
        documento([evento_stato(), sospensione, ripresa]),
    )
    creazione_in_sospensione["squadre"][0]["sequenza_creazione"] = 2
    creazione_in_sospensione["squadre"][0]["tempo_creazione"] = "00:00:20.000"
    mersenne_backend.io.json.valida_documento_json(
        json.dumps(creazione_in_sospensione)
    )

    completo, _ = documenti_canonici()
    for sequenza, tempo in (
        (1, "00:01:09.000"),
        (2, "00:00:25.000"),
        (3, "00:01:20.000"),
    ):
        dati = typing.cast("dict[str, typing.Any]", copy.deepcopy(completo))
        dati["squadre"][0]["sequenza_creazione"] = sequenza
        dati["squadre"][0]["tempo_creazione"] = tempo
        with pytest.raises(
            pydantic.ValidationError, match="supera la cronologia successiva"
        ):
            mersenne_backend.io.json.valida_documento_json(json.dumps(dati))

    _, incrementale = documenti_canonici()
    for sequenza, tempo in (
        (999, "00:00:00.000"),
        (10, "00:02:11.000"),
        (10, "00:02:00.000"),
        (9, "00:01:56.000"),
        (11, "00:02:10.000"),
    ):
        dati = typing.cast("dict[str, typing.Any]", copy.deepcopy(incrementale))
        dati["squadre"][0]["sequenza_creazione"] = sequenza
        dati["squadre"][0]["tempo_creazione"] = tempo
        with pytest.raises(pydantic.ValidationError):
            mersenne_backend.io.json.valida_documento_json(json.dumps(dati))

    dati = typing.cast("dict[str, typing.Any]", copy.deepcopy(incrementale))
    dati["squadre"][0]["sequenza_creazione"] = 10
    dati["squadre"][0]["tempo_creazione"] = "00:01:54.000"
    mersenne_backend.io.json.valida_documento_json(json.dumps(dati))


def test_documenti_canonici_rifiutano_incoerenze_locali() -> None:
    """Ogni modifica negativa parte da un documento canonico valido."""
    completo, _ = documenti_canonici()
    completo = typing.cast("dict[str, typing.Any]", completo)
    mersenne_backend.io.json.valida_documento_json(json.dumps(completo))

    def evento(
        dati: dict[str, typing.Any],
        tipo: str,
        sequenza: int | None = None,
        *,
        periodo_incremento: int | None = None,
    ) -> dict[str, typing.Any]:
        return evento_canonico(
            dati,
            tipo=tipo,
            sequenza=sequenza,
            periodo_incremento=periodo_incremento,
        )[1]

    def rifiuta(
        modifica: typing.Callable[[dict[str, typing.Any]], None],
    ) -> None:
        dati = copy.deepcopy(completo)
        modifica(dati)
        with pytest.raises(pydantic.ValidationError):
            mersenne_backend.io.json.valida_documento_json(json.dumps(dati))

    rifiuta(lambda dati: dati.__setitem__("versione_formato", 999))

    def chiave_variazioni_obsoleta(dati: dict[str, typing.Any]) -> None:
        elemento = dati["cronologia"][1]
        elemento["variazioni"] = elemento.pop("variazioni_viste")

    rifiuta(chiave_variazioni_obsoleta)
    rifiuta(
        lambda dati: evento(dati, "avvio")["punto"].__setitem__(
            "tempo", "00:99:99.12345"
        )
    )
    rifiuta(
        lambda dati: evento(dati, "avvio").__setitem__(
            "tempo_registrazione", -1
        )
    )
    rifiuta(
        lambda dati: evento(dati, "avvio").__setitem__(
            "avvenuto_il", "2030-01-01"
        )
    )
    rifiuta(lambda dati: evento(dati, "avvio").__setitem__("avvenuto_il", 1))
    rifiuta(
        lambda dati: evento(dati, "consegna", 4).__setitem__(
            "risposta_consegnata", 10000
        )
    )
    rifiuta(
        lambda dati: evento(dati, "consegna", 4).__setitem__(
            "risposta_consegnata", "9999"
        )
    )
    rifiuta(
        lambda dati: dati["gara"]["configurazione_iniziale"].pop(
            "durata_secondi"
        )
    )
    rifiuta(
        lambda dati: dati["gara"]["configurazione_iniziale"].__setitem__(
            "criteri_spareggio", ["pippo"]
        )
    )
    rifiuta(lambda dati: dati["punto_finale"].__setitem__("sequenza", 1))
    rifiuta(
        lambda dati: dati["punto_finale"].update(
            {"sequenza": None, "tempo": None}
        )
    )
    rifiuta(
        lambda dati: evento(dati, "avanzamento_tempo", periodo_incremento=4)[
            "punto"
        ].__setitem__("sequenza", 999)
    )

    def rimuovi_consegna(dati: dict[str, typing.Any]) -> None:
        indice, _ = evento_canonico(dati, tipo="consegna", sequenza=5)
        dati["cronologia"].pop(indice)

    rifiuta(rimuovi_consegna)
    rifiuta(
        lambda dati: evento(dati, "avanzamento_tempo", periodo_incremento=4)[
            "punto"
        ].update({"sequenza": 9, "tempo": "00:02:00.000"})
    )
    rifiuta(
        lambda dati: dati["cronologia"][0]["evento"].__setitem__(
            "tempo_registrazione", "00:00:01.000"
        )
    )

    def termine_fuori_ordine(dati: dict[str, typing.Any]) -> None:
        evento_termine = evento(dati, "termine", 29)
        evento_termine["punto"]["tempo"] = "00:00:10.000"
        evento_termine["tempo_registrazione"] = "00:00:10.000"
        dati["punto_finale"]["tempo"] = "00:00:10.000"

    rifiuta(termine_fuori_ordine)
    rifiuta(
        lambda dati: evento(dati, "consegna", 4).__setitem__(
            "squadra", "problema:origine:1"
        )
    )
    rifiuta(
        lambda dati: dati["squadre"][1].__setitem__(
            "num", dati["squadre"][0]["num"]
        )
    )
    rifiuta(
        lambda dati: evento(dati, "revisione_consegna", 13).__setitem__(
            "riferimento_revisione_precedente", "PROT:999"
        )
    )
    rifiuta(
        lambda dati: evento(dati, "revisione_bonus_manuale", 18).__setitem__(
            "predecessore", "DEF:abc"
        )
    )
    rifiuta(
        lambda dati: evento(dati, "revisione_multiaria_problemi", 25)[
            "elementi"
        ][0].__setitem__("predecessore", "nonsense")
    )
    rifiuta(
        lambda dati: evento(dati, "revisione_consegna", 13).update(
            {"tipo": "revisione_consegna", "operazione": "ELIMINAZIONE"}
        )
    )
    rifiuta(lambda dati: evento(dati, "avvio").__setitem__("stato", "pippo"))
    rifiuta(
        lambda dati: evento(dati, "revisione_consegna", 13).__setitem__(
            "campi_modificati", {"pippo": 1}
        )
    )
    rifiuta(
        lambda dati: evento(dati, "revisione_consegna", 13).__setitem__(
            "campi_modificati", {"risposta_consegnata": 9999}
        )
    )
    rifiuta(
        lambda dati: evento(dati, "revisione_consegna", 14).__setitem__(
            "riferimento_revisione_precedente", "PROT:4"
        )
    )
    rifiuta(
        lambda dati: evento(dati, "revisione_consegna", 14).__setitem__(
            "riferimento_revisione_precedente", None
        )
    )
    rifiuta(
        lambda dati: evento(dati, "revisione_multiaria_problemi", 25)[
            "elementi"
        ][0].__setitem__("predecessore", "DEF:1")
    )
    rifiuta(
        lambda dati: evento(dati, "revisione_gara", 22).__setitem__(
            "riferimento_revisione_precedente", "PROT:20"
        )
    )
    rifiuta(lambda dati: evento(dati, "avvio").__setitem__("persistente", 1))
    rifiuta(lambda dati: dati.__setitem__("versione_formato", True))
    rifiuta(
        lambda dati: evento(dati, "revisione_consegna", 13).__setitem__(
            "tempo_gara", "00:11:01.000"
        )
    )
    rifiuta(
        lambda dati: evento(dati, "revisione_consegna", 13).__setitem__(
            "corretta", not evento(dati, "revisione_consegna", 13)["corretta"]
        )
    )
    rifiuta(
        lambda dati: (
            dati["cronologia"][0]["viste"]["classifica_squadre"]
            .__getitem__(0)
            .__setitem__("squadra", "problema:origine:1")
        )
    )
    rifiuta(
        lambda dati: (
            dati["cronologia"][0]["viste"]["classifica_squadre"]
            .__getitem__(0)
            .__setitem__("premio_problema", "squadra:origine:1")
        )
    )
    rifiuta(
        lambda dati: (
            dati["cronologia"][0]["viste"]["stato_problemi"]
            .__getitem__(0)
            .__setitem__("squadra", "problema:origine:1")
        )
    )
    rifiuta(
        lambda dati: (
            dati["cronologia"][0]["viste"]["contatori_problemi"]
            .__getitem__(0)["per_squadra"]
            .__setitem__("problema:origine:1", {})
        )
    )
    rifiuta(
        lambda dati: dati["cronologia"][0]["viste"]["contatori_problemi"][
            0
        ].__setitem__("problema", "problema:inesistente")
    )
    rifiuta(
        lambda dati: (
            dati["cronologia"][0]["viste"]["punteggi_problemi"]
            .__getitem__(0)
            .__setitem__("problema", "squadra:origine:1")
        )
    )

    def aggiungi_revisione_dopo_eliminazione(
        dati: dict[str, typing.Any],
    ) -> None:
        indice, _ = evento_canonico(
            dati,
            tipo="revisione_consegna",
            sequenza=14,
            riferimento_originario="consegna:PROT:4",
        )
        revisione = copy.deepcopy(dati["cronologia"][indice])
        evento = revisione["evento"]
        evento.update(
            {
                "sequenza": 28,
                "punto": {"sequenza": 28, "tempo": "00:04:10.000"},
                "tempo_registrazione": "00:04:10.000",
                "avvenuto_il": "2030-01-01T00:04:10Z",
                "riferimento": "revisione-consegna:PROT:28",
                "riferimento_revisione_precedente": "PROT:14",
            }
        )
        dati["cronologia"].append(revisione)
        dati["punto_finale"] = {"sequenza": 28, "tempo": "00:04:10.000"}

    rifiuta(aggiungi_revisione_dopo_eliminazione)

    def evento_originario_mancante(dati: dict[str, typing.Any]) -> None:
        dettaglio = evento(dati, "revisione_consegna", 13)
        dettaglio["riferimento_evento_originale"] = "consegna:inesistente"
        dettaglio["snapshot"]["riferimento"] = "consegna:inesistente"

    rifiuta(evento_originario_mancante)

    def famiglia_originaria_errata(dati: dict[str, typing.Any]) -> None:
        for sequenza in (13, 14, 15):
            tipo = (
                "eliminazione_consegna"
                if sequenza == 15
                else "revisione_consegna"
            )
            dettaglio = evento(dati, tipo, sequenza)
            dettaglio["riferimento_evento_originale"] = "jolly:PROT:7"
            dettaglio["snapshot"]["riferimento"] = "jolly:PROT:7"
        evento(dati, "revisione_consegna", 13)[
            "riferimento_revisione_precedente"
        ] = "PROT:7"

    rifiuta(famiglia_originaria_errata)

    def origine_non_precedente(dati: dict[str, typing.Any]) -> None:
        dettaglio = evento(dati, "revisione_consegna", 13)
        dettaglio["riferimento_evento_originale"] = "consegna:PROT:9"
        dettaglio["snapshot"]["riferimento"] = "consegna:PROT:9"
        dettaglio["riferimento_revisione_precedente"] = "PROT:9"

    rifiuta(origine_non_precedente)

    rifiuta(
        lambda dati: evento(dati, "revisione_jolly", 16).__setitem__(
            "tempo_gara", "00:01:51.000"
        )
    )

    completo, _ = documenti_canonici()
    incrementale = copy.deepcopy(completo)
    incrementale["modalita"] = "incrementale"
    incrementale["cronologia"] = []
    incrementale["punto_iniziale"] = {"sequenza": 30, "tempo": "00:04:10.000"}
    incrementale["punto_finale"] = {"sequenza": 29, "tempo": "00:04:00.000"}
    with pytest.raises(pydantic.ValidationError, match=r"iniziale|finale"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(incrementale))


def test_incrementale_ammette_la_prima_revisione_gara_locale() -> None:
    """La prima revisione della gara può iniziare la catena locale."""
    completo, _ = documenti_canonici()
    completo = typing.cast("dict[str, typing.Any]", completo)
    incrementale = copy.deepcopy(completo)
    incrementale["modalita"] = "incrementale"
    indice, _ = evento_canonico(completo, tipo="revisione_gara", sequenza=22)
    incrementale["punto_iniziale"] = {"sequenza": 21, "tempo": "00:03:15.000"}
    incrementale["punto_finale"] = {"sequenza": 22, "tempo": "00:03:20.000"}
    incrementale["cronologia"] = [con_snapshot(completo, indice)]
    cronologia = typing.cast(
        "list[dict[str, typing.Any]]", incrementale["cronologia"]
    )
    cronologia[0]["evento"]["riferimento_revisione_precedente"] = None

    risultato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(incrementale)
    )
    assert risultato.cronologia[0].evento.sequenza == 22
    evento = typing.cast(
        "mersenne_backend.io.json.EventoRevisioneGara",
        risultato.cronologia[0].evento,
    )
    assert evento.riferimento_revisione_precedente is None


def test_documento_completo_vuoto_non_raggiunge_una_sequenza() -> None:
    """Una cronologia vuota non può dichiarare eventi inesistenti."""
    dati = documento([])
    dati["punto_finale"] = {"sequenza": 10**9, "tempo": None}

    with pytest.raises(pydantic.ValidationError, match="sequenza"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(dati))


def test_punti_iniziale_finale_e_virtuali_rispettano_l_ordine_temporale() -> (
    None
):
    """I punti dell'intervallo sono monotoni anche a sequenze diverse."""
    completo, _ = documenti_canonici()
    completo = typing.cast("dict[str, typing.Any]", completo)
    incrementale = copy.deepcopy(completo)
    incrementale["modalita"] = "incrementale"
    incrementale["punto_iniziale"] = {"sequenza": 8, "tempo": "00:03:00.000"}
    incrementale["punto_finale"] = {"sequenza": 9, "tempo": "00:02:10.000"}
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.io.json.valida_documento_json(json.dumps(incrementale))

    incrementale = copy.deepcopy(completo)
    incrementale["modalita"] = "incrementale"
    indice_virtuale, _ = evento_canonico(
        completo, tipo="avanzamento_tempo", periodo_incremento=4
    )
    indice_consegna, _ = evento_canonico(completo, tipo="consegna", sequenza=11)
    incrementale["punto_iniziale"] = {"sequenza": 10, "tempo": "00:01:55.000"}
    incrementale["punto_finale"] = {"sequenza": 11, "tempo": "00:02:10.000"}
    incrementale["cronologia"] = [
        con_snapshot(completo, indice_virtuale),
        copy.deepcopy(completo["cronologia"][indice_consegna]),
    ]
    cronologia = typing.cast(
        "list[dict[str, typing.Any]]", incrementale["cronologia"]
    )
    virtuale = cronologia[0]
    virtuale["evento"]["punto"]["tempo"] = "00:02:00.000"
    virtuale["evento"]["punto_richiesto"]["tempo"] = "00:02:00.000"
    consegna = cronologia[1]
    consegna["evento"]["punto"]["tempo"] = "00:01:56.000"
    consegna["evento"]["tempo_registrazione"] = "00:01:56.000"
    with pytest.raises(pydantic.ValidationError, match="tempi"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(incrementale))


def test_catene_lineari_ammettono_base_incrementale_e_riferimenti_opachi() -> (
    None
):
    """Le teste seguono i predecessori senza analizzare i riferimenti."""
    completo, _ = documenti_canonici()
    completo = typing.cast("dict[str, typing.Any]", completo)
    riferimenti_opachi = "evento-originario-opaco"
    _indice_consegna, evento_consegna = evento_canonico(
        completo, tipo="consegna", sequenza=4
    )
    evento_consegna["riferimento"] = riferimenti_opachi
    indici_revisioni = []
    for sequenza in (13, 14, 15):
        indice, evento = evento_canonico(
            completo,
            tipo=(
                "eliminazione_consegna"
                if sequenza == 15
                else "revisione_consegna"
            ),
            sequenza=sequenza,
            riferimento_originario="consegna:PROT:4",
        )
        indici_revisioni.append(indice)
        evento["riferimento_evento_originale"] = riferimenti_opachi
        evento["snapshot"]["riferimento"] = riferimenti_opachi

    assert (
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(completo)
        ).modalita
        == "completo"
    )

    incrementale = copy.deepcopy(completo)
    incrementale["modalita"] = "incrementale"
    indice_prima_revisione = indici_revisioni[0]
    indice_seconda_revisione = indici_revisioni[1]
    evento_prima_revisione = completo["cronologia"][indice_prima_revisione][
        "evento"
    ]
    evento_seconda_revisione = completo["cronologia"][indice_seconda_revisione][
        "evento"
    ]
    incrementale["punto_iniziale"] = {"sequenza": 12, "tempo": "00:02:15.000"}
    incrementale["punto_finale"] = copy.deepcopy(
        evento_seconda_revisione["punto"]
    )
    incrementale["cronologia"] = [
        con_snapshot(completo, indice_prima_revisione),
        copy.deepcopy(completo["cronologia"][indice_seconda_revisione]),
    ]
    risultato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(incrementale)
    )
    assert risultato.punto_iniziale is not None
    assert risultato.punto_iniziale.sequenza == 12
    assert risultato.punto_finale.sequenza == 14
    evento_prima_revisione_validato = risultato.cronologia[0].evento
    assert isinstance(
        evento_prima_revisione_validato,
        mersenne_backend.io.json.EventoRevisioneConsegna,
    )
    assert (
        evento_prima_revisione_validato.riferimento
        == evento_prima_revisione["riferimento"]
    )


def test_incrementale_solo_temporale_conserva_la_sequenza_di_base() -> None:
    """Un intervallo senza eventi persistenti può avanzare nel tempo."""
    _, incrementale = documenti_canonici()
    incrementale = typing.cast("dict[str, typing.Any]", incrementale)
    virtuale = copy.deepcopy(incrementale["cronologia"][0])
    virtuale["evento"]["punto"]["tempo"] = "00:02:00.000"
    virtuale["evento"]["punto_richiesto"]["tempo"] = "00:02:00.000"
    virtuale["evento"]["tempo_gara"] = "00:02:00.000"
    incrementale["cronologia"] = [virtuale]
    incrementale["punto_iniziale"] = {"sequenza": 10, "tempo": "00:01:55.000"}
    incrementale["punto_finale"] = {"sequenza": 10, "tempo": "00:02:10.000"}

    risultato = mersenne_backend.io.json.valida_documento_json(
        json.dumps(incrementale)
    )
    assert risultato.punto_iniziale is not None
    assert risultato.punto_iniziale.sequenza == risultato.punto_finale.sequenza

    _, incrementale_con_evento = documenti_canonici()
    incrementale_con_evento = typing.cast(
        "dict[str, typing.Any]", incrementale_con_evento
    )
    incrementale_con_evento["cronologia"].pop()
    with pytest.raises(pydantic.ValidationError, match="intervallo"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(incrementale_con_evento)
        )


def test_modalita_incrementale_richiede_punto_iniziale() -> None:
    """Un incrementale espone entrambi i punti risolti."""
    dati = documento(
        [evento_stato()],
        modalita="incrementale",
        punto_iniziale={"sequenza": 0, "tempo": "00:00:00.000"},
    )

    assert mersenne_backend.io.json.valida_documento_json(
        json.dumps(dati)
    ).punto_iniziale
    dati["punto_iniziale"] = {"sequenza": None, "tempo": None}
    dati["punto_finale"] = {"sequenza": None, "tempo": None}
    dati["cronologia"] = []
    assert mersenne_backend.io.json.valida_documento_json(
        json.dumps(dati)
    ).punto_iniziale

    dati.pop("punto_iniziale")
    with pytest.raises(pydantic.ValidationError, match="punto_iniziale"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(dati))


def test_documento_completo_rifiuta_punto_iniziale() -> None:
    """Un completo non può contenere il delimitatore X."""
    dati = documento(
        [evento_stato()],
        punto_iniziale={"sequenza": 0, "tempo": "00:00:00.000"},
    )

    with pytest.raises(pydantic.ValidationError, match="punto_iniziale"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(dati))


def test_sequenze_persistenti_coerenti_con_il_punto() -> None:
    """Le sequenze persistenti sono coerenti con il punto."""
    primo = evento_stato(1)
    secondo = evento_stato(2)
    secondo["punto"] = {"sequenza": 1, "tempo": "00:00:00.000"}

    with pytest.raises(pydantic.ValidationError, match="punto"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento([primo, secondo]))
        )

    secondo["punto"] = {"sequenza": 2, "tempo": "00:00:00.000"}
    secondo["sequenza"] = 1
    with pytest.raises(pydantic.ValidationError, match=r"uniche|ordinate"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento([primo, secondo]))
        )


def test_evento_virtuale_non_consuma_sequenza() -> None:
    """Gli aggiornamenti temporali hanno sequenza nulla."""
    virtuale: dict[str, object] = {
        "tipo": "avanzamento_tempo",
        "persistente": False,
        "sequenza": None,
        "punto": {"sequenza": 1, "tempo": "00:00:30.000"},
        "punto_richiesto": {"sequenza": 1, "tempo": "00:00:30.000"},
        "operazione": "avanzamento_tempo",
        "tempo_gara": "00:00:30.000",
        "periodo_incremento": 1,
    }
    assert (
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento([evento_stato(), virtuale]))
        )
        .cronologia[1]
        .evento.persistente
        is False
    )


def test_revisioni_strutturali_unarie_e_multiarie() -> None:
    """Predecessori e snapshot delle revisioni strutturali sono tipizzati."""
    snapshot = {
        "riferimento": "problema:origine:1",
        "num_originario": 1,
        "num": 2,
        "nome": "Problema",
        "risposta_corretta": 42,
        "valore_iniziale": 20,
    }
    unaria = {
        "tipo": "revisione_problema",
        "persistente": True,
        "esecuzione_id": "00000000-0000-4000-8000-000000000001",
        "linea_autorita_id": "00000000-0000-4000-8000-000000000002",
        "sequenza": 1,
        "punto": {"sequenza": 1, "tempo": "00:00:00.000"},
        "tempo_registrazione": "00:00:00.000",
        "avvenuto_il": "2030-01-01T00:00:00Z",
        "riferimento": "revisione-problema:PROT:1",
        "problema": "problema:origine:1",
        "riferimento_evento_originale": "problema:origine:1",
        "predecessore": "DEF:1",
        "operazione": "MODIFICA",
        "campi_modificati": {"num": 2},
        "snapshot": snapshot,
    }
    evento = mersenne_backend.io.json.EventoRevisioneProblema.model_validate(
        unaria
    )
    assert evento.predecessore == "DEF:1"

    elemento = {
        "riferimento": "problema:origine:1",
        "problema": "problema:origine:1",
        "predecessore": "PROT:1",
        "riferimento_evento_originale": "problema:origine:1",
        "campi_modificati": {"num": 3},
        "snapshot": {**snapshot, "num": 3},
    }
    multiaria = {
        "persistente": True,
        "esecuzione_id": "00000000-0000-4000-8000-000000000001",
        "linea_autorita_id": "00000000-0000-4000-8000-000000000002",
        "sequenza": 2,
        "punto": {"sequenza": 2, "tempo": "00:00:01.000"},
        "tempo_registrazione": "00:00:01.000",
        "tipo": "revisione_multiaria_problemi",
        "riferimento": "revisione-multiaria-problemi:PROT:2",
        "avvenuto_il": "2030-01-01T00:00:01Z",
        "operazione": "MODIFICA",
        "elementi": [
            elemento,
            {
                **elemento,
                "problema": "problema:origine:2",
                "riferimento": "problema:origine:2",
                "riferimento_evento_originale": "problema:origine:2",
                "predecessore": "DEF:2",
            },
        ],
    }
    assert (
        len(
            mersenne_backend.io.json.EventoRevisioneMultiariaProblemi.model_validate(
                multiaria
            ).elementi
        )
        == 2
    )

    squadra = {
        "riferimento": "squadra:origine:1",
        "squadra": "squadra:origine:1",
        "predecessore": "PROT:1",
        "riferimento_evento_originale": "squadra:origine:1",
        "campi_modificati": {"num": 2},
        "snapshot": {
            "riferimento": "squadra:origine:1",
            "num_originario": 1,
            "num": 2,
            "nome": "Squadra",
            "ospite": False,
        },
    }
    squadra_evento = {
        chiave: valore
        for chiave, valore in unaria.items()
        if chiave != "problema"
    }
    squadra_evento.update(
        {
            "tipo": "revisione_squadra",
            "riferimento": "revisione-squadra:PROT:3",
            "squadra": "squadra:origine:1",
            "snapshot": squadra["snapshot"],
        }
    )
    assert mersenne_backend.io.json.EventoRevisioneSquadra.model_validate(
        squadra_evento
    ).squadra == ("squadra:origine:1")
    multi_squadra = {
        **multiaria,
        "tipo": "revisione_multiaria_squadre",
        "riferimento": "revisione-multiaria-squadre:PROT:4",
        "elementi": [
            squadra,
            {
                **squadra,
                "squadra": "squadra:origine:2",
                "riferimento": "squadra:origine:2",
                "riferimento_evento_originale": "squadra:origine:2",
                "predecessore": "DEF:2",
            },
        ],
    }
    assert (
        len(
            mersenne_backend.io.json.EventoRevisioneMultiariaSquadre.model_validate(
                multi_squadra
            ).elementi
        )
        == 2
    )


def test_rifiuta_predecessore_non_corrente_dopo_revisioni_valide() -> None:
    """Una revisione non può ripartire da una testa già superata."""
    revisione_iniziale: dict[str, object] = {
        "tipo": "revisione_problema",
        "persistente": True,
        "esecuzione_id": "00000000-0000-4000-8000-000000000001",
        "linea_autorita_id": "00000000-0000-4000-8000-000000000002",
        "sequenza": 2,
        "punto": {"sequenza": 2, "tempo": "00:00:01.000"},
        "tempo_registrazione": "00:00:01.000",
        "avvenuto_il": "2030-01-01T00:00:01Z",
        "riferimento": "revisione-problema:PROT:2",
        "problema": "problema:origine:1",
        "riferimento_evento_originale": "problema:origine:1",
        "predecessore": "DEF:1",
        "operazione": "MODIFICA",
        "campi_modificati": {"num": 2},
        "snapshot": {
            "riferimento": "problema:origine:1",
            "num_originario": 1,
            "num": 2,
            "nome": "Problema",
            "risposta_corretta": 42,
            "valore_iniziale": 20,
        },
    }
    revisione_obsoleta: dict[str, object] = {
        **revisione_iniziale,
        "sequenza": 3,
        "punto": {"sequenza": 3, "tempo": "00:00:02.000"},
        "tempo_registrazione": "00:00:02.000",
        "avvenuto_il": "2030-01-01T00:00:02Z",
        "riferimento": "revisione-problema:PROT:3",
        "campi_modificati": {"num": 3},
        "snapshot": {
            **typing.cast("dict[str, object]", revisione_iniziale["snapshot"]),
            "num": 3,
        },
    }
    with pytest.raises(
        ValueError, match="Il predecessore iniziale non è la testa valida"
    ):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(
                documento(
                    [evento_stato(), revisione_iniziale, revisione_obsoleta]
                )
            )
        )


@pytest.mark.parametrize(
    ("modalita", "punto_iniziale"),
    [("completo", None), ("incrementale", {"sequenza": 0, "tempo": None})],
    ids=("completo", "incrementale"),
)
def test_rifiuta_predecessore_def_con_cifre_unicode_non_canoniche(
    modalita: typing.Literal["completo", "incrementale"],
    punto_iniziale: dict[str, object] | None,
) -> None:
    """Una cifra Unicode non deve alterare la forma canonica DEF:n."""
    revisione: dict[str, object] = {
        "tipo": "revisione_problema",
        "persistente": True,
        "esecuzione_id": "00000000-0000-4000-8000-000000000001",
        "linea_autorita_id": "00000000-0000-4000-8000-000000000002",
        "sequenza": 2,
        "punto": {"sequenza": 2, "tempo": "00:00:01.000"},
        "tempo_registrazione": "00:00:01.000",
        "avvenuto_il": "2030-01-01T00:00:01Z",
        "riferimento": "revisione-problema:PROT:2",
        "problema": "problema:origine:1",
        "riferimento_evento_originale": "problema:origine:1",
        "predecessore": "DEF:11",
        "operazione": "MODIFICA",
        "campi_modificati": {"nome": "Problema aggiornato"},
        "snapshot": {
            "riferimento": "problema:origine:1",
            "num_originario": 11,
            "num": 11,
            "nome": "Problema aggiornato",
            "risposta_corretta": 42,
            "valore_iniziale": 20,
        },
    }
    if punto_iniziale is None:
        dati = documento([evento_stato(), revisione], modalita=modalita)
    else:
        dati = documento(
            [evento_stato(), revisione],
            modalita=modalita,
            punto_iniziale=punto_iniziale,
        )
    problemi = typing.cast("list[dict[str, object]]", dati["problemi"])
    problemi[0]["num"] = 11
    cronologia = typing.cast("list[dict[str, object]]", dati["cronologia"])
    viste_iniziali = typing.cast("dict[str, object]", cronologia[0]["viste"])
    punteggi_problemi = typing.cast(
        "list[dict[str, object]]", viste_iniziali["punteggi_problemi"]
    )
    punteggi_problemi[0]["num"] = 11

    mersenne_backend.io.json.valida_documento_json(json.dumps(dati))

    revisione["predecessore"] = "DEF:1\u0661"
    with pytest.raises(
        pydantic.ValidationError,
        match="Il predecessore iniziale non è la testa valida",
    ):
        mersenne_backend.io.json.valida_documento_json(json.dumps(dati))


def test_operazioni_e_snapshot_distinguono_modifica_ed_eliminazione() -> None:
    """Le revisioni espongono operazione, campi modificati e snapshot."""
    dati = {
        "tipo": "revisione_problema",
        "persistente": True,
        "esecuzione_id": "00000000-0000-4000-8000-000000000001",
        "linea_autorita_id": "00000000-0000-4000-8000-000000000002",
        "sequenza": 1,
        "punto": {"sequenza": 1, "tempo": "00:00:00.000"},
        "tempo_registrazione": "00:00:00.000",
        "avvenuto_il": "2030-01-01T00:00:00Z",
        "riferimento": "revisione-problema:PROT:1",
        "problema": "problema:origine:1",
        "riferimento_evento_originale": "problema:origine:1",
        "predecessore": "DEF:1",
        "operazione": "ELIMINAZIONE",
        "campi_modificati": {},
        "snapshot": {
            "riferimento": "problema:origine:1",
            "num_originario": 1,
            "num": 1,
            "nome": "Problema",
            "risposta_corretta": 42,
            "valore_iniziale": 20,
        },
    }
    assert (
        mersenne_backend.io.json.EventoRevisioneProblema.model_validate(
            {**dati, "tipo": "eliminazione_problema"}
        ).operazione
        == "ELIMINAZIONE"
    )


def test_validatori_rifiutano_tempi_durata_catene_e_ordine_invalidi() -> None:
    """I validatori coprono i casi locali non rappresentabili."""
    assert (
        mersenne_backend.io.json.PuntoRisposta.model_validate(
            {"sequenza": None, "tempo": dt.timedelta()}
        ).tempo
        == dt.timedelta()
    )
    with pytest.raises(pydantic.ValidationError, match="formato"):
        mersenne_backend.io.json.PuntoRisposta.model_validate(
            {"sequenza": 1, "tempo": "non-un-tempo"}
        )
    with pytest.raises(pydantic.ValidationError, match="negativa"):
        mersenne_backend.io.json.PuntoRisposta.model_validate(
            {"sequenza": -1, "tempo": "00:00:00.000"}
        )

    configurazione_non_valida = configurazione()
    configurazione_non_valida["durata_crescita_secondi"] = 301
    with pytest.raises(pydantic.ValidationError, match="crescita"):
        mersenne_backend.io.json.ConfigurazioneGara.model_validate(
            configurazione_non_valida
        )

    stato = evento_stato()
    stato["avvenuto_il"] = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)
    assert isinstance(
        mersenne_backend.io.json.EventoStato.model_validate(stato).avvenuto_il,
        dt.datetime,
    )
    stato["avvenuto_il"] = "non-un-timestamp"
    with pytest.raises(pydantic.ValidationError, match="Timestamp"):
        mersenne_backend.io.json.EventoStato.model_validate(stato)

    snapshot_problema = {
        "riferimento": "problema:origine:1",
        "num_originario": 1,
        "num": 1,
        "nome": "Problema",
        "risposta_corretta": 42,
        "valore_iniziale": 20,
    }
    elemento_problema = {
        "riferimento": "problema:origine:1",
        "problema": "problema:origine:1",
        "predecessore": "DEF:1",
        "riferimento_evento_originale": "problema:origine:1",
        "campi_modificati": {},
        "snapshot": snapshot_problema,
    }
    multiaria_problemi = {
        "tipo": "revisione_multiaria_problemi",
        "persistente": True,
        "esecuzione_id": "00000000-0000-4000-8000-000000000001",
        "linea_autorita_id": "00000000-0000-4000-8000-000000000002",
        "sequenza": 1,
        "punto": {"sequenza": 1, "tempo": "00:00:00.000"},
        "tempo_registrazione": "00:00:00.000",
        "riferimento": "revisione-multiaria-problemi:PROT:1",
        "avvenuto_il": "2030-01-01T00:00:00Z",
        "operazione": "MODIFICA",
        "elementi": [elemento_problema, elemento_problema],
    }
    with pytest.raises(pydantic.ValidationError, match="ripete un problema"):
        mersenne_backend.io.json.EventoRevisioneMultiariaProblemi.model_validate(
            multiaria_problemi
        )

    snapshot_squadra = {
        "riferimento": "squadra:origine:1",
        "num_originario": 1,
        "num": 1,
        "nome": "Squadra",
        "ospite": False,
    }
    elemento_squadra = {
        "riferimento": "squadra:origine:1",
        "squadra": "squadra:origine:1",
        "predecessore": "DEF:1",
        "riferimento_evento_originale": "squadra:origine:1",
        "campi_modificati": {},
        "snapshot": snapshot_squadra,
    }
    multiaria_squadre = {
        "tipo": "revisione_multiaria_squadre",
        "persistente": True,
        "esecuzione_id": "00000000-0000-4000-8000-000000000001",
        "linea_autorita_id": "00000000-0000-4000-8000-000000000002",
        "sequenza": 1,
        "punto": {"sequenza": 1, "tempo": "00:00:00.000"},
        "tempo_registrazione": "00:00:00.000",
        "riferimento": "revisione-multiaria-squadre:PROT:1",
        "avvenuto_il": "2030-01-01T00:00:00Z",
        "operazione": "MODIFICA",
        "elementi": [elemento_squadra, elemento_squadra],
    }
    with pytest.raises(pydantic.ValidationError, match="ripete una squadra"):
        mersenne_backend.io.json.EventoRevisioneMultiariaSquadre.model_validate(
            multiaria_squadre
        )

    revisione = {
        "tipo": "revisione_problema",
        "persistente": True,
        "esecuzione_id": "00000000-0000-4000-8000-000000000001",
        "linea_autorita_id": "00000000-0000-4000-8000-000000000002",
        "sequenza": 1,
        "punto": {"sequenza": 1, "tempo": "00:00:00.000"},
        "tempo_registrazione": "00:00:00.000",
        "riferimento": "revisione-problema:PROT:1",
        "problema": "problema:origine:1",
        "riferimento_evento_originale": "problema:origine:1",
        "predecessore": "DEF:1",
        "avvenuto_il": "2030-01-01T00:00:00Z",
        "operazione": "MODIFICA",
        "campi_modificati": {},
        "snapshot": snapshot_problema,
    }
    con_predecessore_non_valido = documento(
        [{**revisione, "predecessore": "RISORSA:1"}]
    )
    with pytest.raises(pydantic.ValidationError, match="Predecessore"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(con_predecessore_non_valido)
        )

    con_riferimento_duplicato = documento(
        [
            revisione,
            {
                **revisione,
                "sequenza": 2,
                "punto": {"sequenza": 2, "tempo": "00:00:01.000"},
                "tempo_registrazione": "00:00:01.000",
            },
        ]
    )
    with pytest.raises(pydantic.ValidationError, match="riferimenti logici"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(con_riferimento_duplicato)
        )

    eventi_inversi: list[dict[str, object]] = [
        {
            **revisione,
            "sequenza": 2,
            "punto": {"sequenza": 2, "tempo": "00:00:01.000"},
        },
        {
            **revisione,
            "sequenza": 1,
            "punto": {"sequenza": 1, "tempo": "00:00:00.000"},
            "riferimento": "revisione-problema:PROT:2",
        },
    ]
    con_ordine_inverso = documento(eventi_inversi)
    with pytest.raises(pydantic.ValidationError, match="ordinate"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(con_ordine_inverso)
        )


def test_campi_sconosciuti_e_riferimenti_duplicati_sono_rifiutati() -> None:
    """Lo schema non accetta dati ORM o campi estranei."""
    dati = documento([evento_stato()])
    typing.cast("dict[str, object]", dati["gara"])["id"] = 1
    with pytest.raises(pydantic.ValidationError, match="extra"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(dati))

    dati = documento([evento_stato()])
    typing.cast("list[dict[str, object]]", dati["squadre"]).append(
        {
            "riferimento": "squadra:origine:1",
            "identita": "00000000-0000-4000-8000-000000000006",
            "chiave_sorteggio": 12,
            "num": 2,
            "nome": "Duplicata",
            "ospite": False,
            "sequenza_creazione": 0,
            "tempo_creazione": None,
        }
    )
    with pytest.raises(pydantic.ValidationError, match="riferimenti"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(dati))


def test_chiavi_sorteggio_delle_squadre_devono_essere_uniche() -> None:
    """Le chiavi funzionali non possono identificare due squadre della gara."""
    dati = documento([evento_stato()])
    typing.cast("list[dict[str, object]]", dati["squadre"]).append(
        {
            "riferimento": "squadra:origine:2",
            "identita": "00000000-0000-4000-8000-000000000006",
            "chiave_sorteggio": 11,
            "num": 2,
            "nome": "Seconda squadra",
            "ospite": False,
            "sequenza_creazione": 0,
            "tempo_creazione": None,
        }
    )
    with pytest.raises(pydantic.ValidationError, match="chiavi di sorteggio"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(dati))


def test_chiavi_sorteggio_non_accettano_id_orm_o_valori_non_positivi() -> None:
    """Le chiavi sono interi positivi appartenenti al formato di scambio."""
    dati = documento([evento_stato()])
    typing.cast("dict[str, object]", dati["gara"])["chiave_sorteggio"] = 0
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.io.json.valida_documento_json(json.dumps(dati))

    evento: dict[str, object] = {
        "tipo": "revisione_problema",
        "persistente": True,
        "esecuzione_id": "00000000-0000-4000-8000-000000000001",
        "linea_autorita_id": "00000000-0000-4000-8000-000000000002",
        "sequenza": 1,
        "punto": {"sequenza": 1, "tempo": "00:00:00.000"},
        "tempo_registrazione": "00:00:00.000",
        "riferimento": "revisione-problema:PROT:1",
        "problema": "problema:origine:1",
        "riferimento_evento_originale": "problema:origine:1",
        "predecessore": "DEF:1",
        "avvenuto_il": "2030-01-01T00:00:00Z",
        "operazione": "MODIFICA",
        "campi_modificati": {"utente_id": 4},
        "snapshot": {
            "riferimento": "problema:origine:1",
            "num_originario": 1,
            "num": 1,
            "nome": "Problema",
            "risposta_corretta": 42,
            "valore_iniziale": 20,
        },
    }
    dati = documento([evento])
    with pytest.raises(pydantic.ValidationError, match="identificativi"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(dati))


def test_parseri_temporali_e_campi_modificati_rifiutano_tipi_invalidi() -> None:
    """I parser locali rifiutano intervalli, precisioni e tipi non ammessi."""
    with pytest.raises(ValueError, match="inferiori"):
        mersenne_backend.io.json._parse_tempo("00:60:00.000")
    with pytest.raises(ValueError, match="non negativo"):
        mersenne_backend.io.json._parse_tempo(dt.timedelta(hours=100))
    with pytest.raises(ValueError, match="precisione"):
        mersenne_backend.io.json._parse_tempo(dt.timedelta(microseconds=1))
    assert (
        mersenne_backend.io.json._valore_serializzato(
            dt.datetime(2030, 1, 1, tzinfo=dt.UTC)
        )
        == "2030-01-01T00:00:00Z"
    )

    casi: list[
        tuple[dict[str, object], dict[str, object], dict[str, str], str, str]
    ] = [
        ({"campo": 1}, {}, {}, "ELIMINAZIONE", "campi modificati"),
        (
            {"campo": "1"},
            {"campo": "1"},
            {"campo": "int"},
            "MODIFICA",
            "intero",
        ),
        (
            {"campo": "1"},
            {"campo": "1"},
            {"campo": "int_nullable"},
            "MODIFICA",
            "intero o null",
        ),
        ({"campo": 1}, {"campo": 1}, {"campo": "bool"}, "MODIFICA", "booleano"),
        ({"campo": 1}, {"campo": 1}, {"campo": "str"}, "MODIFICA", "stringa"),
        (
            {"campo": 1},
            {"campo": 1},
            {"campo": "str_nullable"},
            "MODIFICA",
            "stringa o null",
        ),
        (
            {"campo": [1, "2"]},
            {"campo": [1, "2"]},
            {"campo": "lista_int"},
            "MODIFICA",
            "lista di interi",
        ),
        (
            {"campo": ["1", 2]},
            {"campo": ["1", 2]},
            {"campo": "lista_str"},
            "MODIFICA",
            "lista di stringhe",
        ),
        (
            {"campo": 1},
            {"campo": 1},
            {"campo": "non_supportato"},
            "MODIFICA",
            "Tipo di campo",
        ),
    ]
    for campi, snapshot, tipi, operazione, messaggio in casi:
        with pytest.raises(ValueError, match=messaggio):
            mersenne_backend.io.json._verifica_campi_modificati(
                campi, snapshot, tipi, operazione
            )
    mersenne_backend.io.json._verifica_campi_modificati(
        {"campo": True}, {"campo": True}, {"campo": "bool"}, "MODIFICA"
    )
    mersenne_backend.io.json._verifica_campi_modificati(
        {"campo": None}, {"campo": None}, {"campo": "str_nullable"}, "MODIFICA"
    )
    mersenne_backend.io.json._verifica_campi_modificati(
        {"campo": ["uno"]},
        {"campo": ["uno"]},
        {"campo": "lista_str"},
        "MODIFICA",
    )


def test_tempo_nullo_non_riappare_dopo_che_e_stato_definito() -> None:
    """Dopo l'avvio, gli eventi non possono tornare senza tempo di gara."""
    completo, _ = documenti_canonici()
    completo = typing.cast("dict[str, typing.Any]", completo)

    consegna = next(
        elemento["evento"]
        for elemento in completo["cronologia"]
        if elemento["evento"]["tipo"] == "consegna"
    )
    consegna["punto"]["tempo"] = None
    consegna["tempo_registrazione"] = None
    with pytest.raises(pydantic.ValidationError, match="tornare nullo"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(completo))


def test_avvio_richiede_il_tempo_zero() -> None:
    """L'avvio non può avere coordinate nulle o diverse da zero."""
    completo, _ = documenti_canonici()
    completo = typing.cast("dict[str, typing.Any]", completo)
    avvio = next(
        elemento["evento"]
        for elemento in completo["cronologia"]
        if elemento["evento"]["tipo"] == "avvio"
    )
    avvio["punto"]["tempo"] = None
    avvio["tempo_registrazione"] = None
    avvio["tempo_gara"] = None
    with pytest.raises(pydantic.ValidationError, match="tempo di gara zero"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(completo))

    completo, _ = documenti_canonici()
    completo = typing.cast("dict[str, typing.Any]", completo)
    avvio = next(
        elemento["evento"]
        for elemento in completo["cronologia"]
        if elemento["evento"]["tipo"] == "avvio"
    )
    avvio["punto"]["tempo"] = "00:00:01.000"
    avvio["tempo_registrazione"] = "00:00:01.000"
    avvio["tempo_gara"] = "00:00:01.000"
    with pytest.raises(pydantic.ValidationError, match="tempo di gara zero"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(completo))


def test_incrementale_con_tempo_iniziale_non_puo_terminare_nullo() -> None:
    """Un intervallo temporale risolto conserva il tempo anche senza eventi."""
    _, incrementale = documenti_canonici()
    incrementale = typing.cast("dict[str, typing.Any]", incrementale)
    incrementale["cronologia"] = []
    incrementale["punto_iniziale"] = {"sequenza": 8, "tempo": "00:01:55.000"}
    incrementale["punto_finale"] = {"sequenza": 8, "tempo": None}
    with pytest.raises(pydantic.ValidationError, match="tempo risolto"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(incrementale))

    completo, _ = documenti_canonici()
    completo = typing.cast("dict[str, typing.Any]", completo)
    sospensione = next(
        elemento["evento"]
        for elemento in completo["cronologia"]
        if elemento["evento"]["tipo"] == "sospensione"
    )
    sospensione["punto"]["tempo"] = None
    sospensione["tempo_registrazione"] = None
    sospensione["tempo_gara"] = None
    with pytest.raises(pydantic.ValidationError, match="tornare nullo"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(completo))


@pytest.mark.parametrize("indice_definizione", ["squadre", "problemi"])
def test_incrementale_rifiuta_tempo_con_sequenza_creazione_zero(
    indice_definizione: str,
) -> None:
    """La sequenza zero rappresenta sempre una creazione pre-avvio."""
    _, incrementale = documenti_canonici()
    incrementale = typing.cast("dict[str, typing.Any]", incrementale)
    incrementale["modalita"] = "incrementale"
    incrementale["punto_iniziale"] = {"sequenza": 10, "tempo": "00:02:00.000"}
    incrementale["punto_finale"] = {"sequenza": 11, "tempo": "00:02:10.000"}
    incrementale[indice_definizione][0]["sequenza_creazione"] = 0
    incrementale[indice_definizione][0]["tempo_creazione"] = "00:00:05.000"

    with pytest.raises(pydantic.ValidationError, match="sequenza zero"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(incrementale))


def test_completo_ammette_creazione_al_tempo_congelato() -> None:
    """Una creazione durante una sospensione usa il tempo congelato."""
    completo, _ = documenti_canonici()
    completo = typing.cast("dict[str, typing.Any]", completo)
    completo["cronologia"] = copy.deepcopy(completo["cronologia"][:2])
    completo["punto_finale"] = {"sequenza": 2, "tempo": "00:00:20.000"}
    completo["squadre"][0]["sequenza_creazione"] = 2
    completo["squadre"][0]["tempo_creazione"] = "00:00:20.000"

    assert mersenne_backend.io.json.valida_documento_json(
        json.dumps(completo)
    ).punto_finale.tempo


@pytest.mark.parametrize(
    "tempo_creazione, tempo_finale",
    [("00:00:25.000", "00:00:20.000"), ("00:00:20.000", "00:00:25.000")],
)
def test_completo_rifiuta_tempo_non_congelato_durante_sospensione(
    tempo_creazione: str, tempo_finale: str
) -> None:
    """Creazione e punto finale rispettano una sospensione aperta."""
    completo, _ = documenti_canonici()
    completo = typing.cast("dict[str, typing.Any]", completo)
    completo["cronologia"] = copy.deepcopy(completo["cronologia"][:2])
    completo["punto_finale"] = {"sequenza": 2, "tempo": tempo_finale}
    completo["squadre"][0]["sequenza_creazione"] = 2
    completo["squadre"][0]["tempo_creazione"] = tempo_creazione

    with pytest.raises(pydantic.ValidationError, match="sospensione aperta"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(completo))


def test_validatori_eventi_e_predecessori_coprono_i_rami_locali() -> None:
    """Le regole locali distinguono operazioni, snapshot e predecessori."""
    punto = mersenne_backend.io.json.PuntoRisposta.model_construct(
        sequenza=1, tempo=dt.timedelta(seconds=1)
    )
    virtuale = mersenne_backend.io.json.EventoAvanzamentoTempo.model_construct(
        punto=punto, tempo_gara=dt.timedelta(seconds=2)
    )
    with pytest.raises(ValueError, match="punto"):
        mersenne_backend.io.json._verifica_evento_locale(virtuale)

    snapshot_consegna = (
        mersenne_backend.io.json.SnapshotConsegna.model_construct(attiva=False)
    )
    with pytest.raises(ValueError, match="snapshot"):
        mersenne_backend.io.json._verifica_evento_locale(
            mersenne_backend.io.json.EventoRevisioneConsegna.model_construct(
                tipo="revisione_consegna",
                operazione="MODIFICA",
                snapshot=snapshot_consegna,
                campi_modificati={},
            )
        )
    with pytest.raises(ValueError, match="Operazione"):
        mersenne_backend.io.json._verifica_evento_locale(
            mersenne_backend.io.json.EventoRevisioneConsegna.model_construct(
                tipo="revisione_consegna",
                operazione="ELIMINAZIONE",
                snapshot=mersenne_backend.io.json.SnapshotConsegna.model_construct(
                    attiva=True
                ),
                campi_modificati={},
            )
        )

    for classe, tipo, snapshot in (
        (
            mersenne_backend.io.json.EventoRevisioneJolly,
            "revisione_jolly",
            mersenne_backend.io.json.SnapshotJolly.model_construct(
                attiva=False
            ),
        ),
        (
            mersenne_backend.io.json.EventoRevisioneBonusManuale,
            "revisione_bonus_manuale",
            mersenne_backend.io.json.SnapshotBonusManuale.model_construct(
                attiva=False
            ),
        ),
    ):
        with pytest.raises(ValueError, match="snapshot"):
            mersenne_backend.io.json._verifica_evento_locale(
                classe.model_construct(
                    tipo=tipo,
                    operazione="MODIFICA",
                    snapshot=snapshot,
                    campi_modificati={},
                )
            )
        with pytest.raises(ValueError, match="Operazione"):
            mersenne_backend.io.json._verifica_evento_locale(
                classe.model_construct(
                    tipo=tipo,
                    operazione="ELIMINAZIONE",
                    snapshot=type(snapshot).model_construct(attiva=True),
                    campi_modificati={},
                )
            )

    config = mersenne_backend.io.json.ConfigurazioneGara.model_construct()
    with pytest.raises(ValueError, match="deve essere una modifica"):
        mersenne_backend.io.json._verifica_evento_locale(
            mersenne_backend.io.json.EventoRevisioneGara.model_construct(
                tipo="revisione_gara",
                operazione="ELIMINAZIONE",
                campi_modificati={},
                snapshot=config,
            )
        )
    with pytest.raises(ValueError, match="specializzata"):
        mersenne_backend.io.json._verifica_evento_locale(
            mersenne_backend.io.json.EventoRevisioneGara.model_construct(
                tipo="revisione_bonus_ordine",
                operazione="MODIFICA",
                campi_modificati={"durata_secondi": 1},
                snapshot=config,
            )
        )
    with pytest.raises(ValueError, match="specializzata"):
        mersenne_backend.io.json._verifica_evento_locale(
            mersenne_backend.io.json.EventoRevisioneGara.model_construct(
                tipo="revisione_superbonus",
                operazione="MODIFICA",
                campi_modificati={"durata_secondi": 1},
                snapshot=config,
            )
        )

    for classe, messaggio in (
        (mersenne_backend.io.json.EventoRevisioneProblema, "problema"),
        (mersenne_backend.io.json.EventoRevisioneSquadra, "squadra"),
        (
            mersenne_backend.io.json.EventoRevisioneMultiariaProblemi,
            "multiaria di problemi",
        ),
        (
            mersenne_backend.io.json.EventoRevisioneMultiariaSquadre,
            "multiaria di squadre",
        ),
    ):
        with pytest.raises(ValueError, match=messaggio):
            mersenne_backend.io.json._verifica_evento_locale(
                classe.model_construct(
                    tipo="revisione_problema"
                    if classe
                    is mersenne_backend.io.json.EventoRevisioneProblema
                    else "revisione_squadra"
                    if classe is mersenne_backend.io.json.EventoRevisioneSquadra
                    else "revisione_multiaria_problemi"
                    if classe
                    is mersenne_backend.io.json.EventoRevisioneMultiariaProblemi
                    else "revisione_multiaria_squadre",
                    operazione="ELIMINAZIONE",
                )
            )

    with pytest.raises(ValueError, match="predecessore"):
        mersenne_backend.io.json._verifica_predecessore_locale(
            "DEF:1", 2, set(), None, False, "squadra:origine:1", {}
        )
    with pytest.raises(ValueError, match="presente"):
        mersenne_backend.io.json._verifica_predecessore_locale(
            "PROT:1", 2, set(), None, True, "squadra:origine:1", {}
        )
    with pytest.raises(ValueError, match="altra risorsa"):
        mersenne_backend.io.json._verifica_predecessore_risorsa(
            1, "squadra:origine:2", {1: {"squadra:origine:1"}}
        )
    assert (
        mersenne_backend.io.json._confronta_punti(
            mersenne_backend.io.json.PuntoRisposta.model_construct(
                sequenza=None, tempo=None
            ),
            mersenne_backend.io.json.PuntoRisposta.model_construct(
                sequenza=None, tempo=None
            ),
        )
        == 0
    )


def test_documento_verifica_rami_di_riferimenti_e_punti() -> None:
    """Il documento rifiuta riferimenti, intervalli e punti incoerenti."""
    completo, _ = documenti_canonici()
    completo = typing.cast("dict[str, typing.Any]", completo)

    def rifiuta(
        modifica: typing.Callable[[dict[str, typing.Any]], None],
    ) -> None:
        dati = copy.deepcopy(completo)
        modifica(dati)
        with pytest.raises(pydantic.ValidationError):
            mersenne_backend.io.json.valida_documento_json(json.dumps(dati))

    rifiuta(
        lambda dati: dati["problemi"][1].__setitem__(
            "riferimento", dati["problemi"][0]["riferimento"]
        )
    )
    rifiuta(
        lambda dati: dati["problemi"][1].__setitem__(
            "num", dati["problemi"][0]["num"]
        )
    )
    rifiuta(
        lambda dati: dati["squadre"][0].__setitem__(
            "riferimento", dati["problemi"][0]["riferimento"]
        )
    )
    rifiuta(
        lambda dati: evento_canonico(dati, tipo="jolly", sequenza=7)[
            1
        ].__setitem__("riferimento_evento_originale", "jolly:inesistente")
    )

    def bonus_con_riferimento_originario_incoerente(
        dati: dict[str, typing.Any],
    ) -> None:
        bonus = evento_canonico(dati, tipo="bonus_manuale", sequenza=12)[1]
        assert bonus["riferimento"] == "bonus-manuale:PROT:12"
        bonus["riferimento_evento_originale"] = "bonus:inesistente"

    dati = copy.deepcopy(completo)
    bonus_con_riferimento_originario_incoerente(dati)
    with pytest.raises(
        pydantic.ValidationError,
        match="Il bonus manuale indica riferimenti incoerenti",
    ):
        mersenne_backend.io.json.valida_documento_json(json.dumps(dati))
    rifiuta(
        lambda dati: evento_canonico(
            dati, tipo="revisione_consegna", sequenza=13
        )[1]["snapshot"].__setitem__("riferimento", "consegna:altra")
    )
    rifiuta(
        lambda dati: evento_canonico(dati, tipo="revisione_jolly", sequenza=16)[
            1
        ]["snapshot"].__setitem__("riferimento", "jolly:altra")
    )
    rifiuta(
        lambda dati: evento_canonico(
            dati, tipo="revisione_bonus_manuale", sequenza=18
        )[1]["snapshot"].__setitem__("riferimento", "bonus:altra")
    )
    rifiuta(
        lambda dati: dati["cronologia"][1]["evento"]["punto"].__setitem__(
            "tempo", "00:00:00.000"
        )
    )
    rifiuta(
        lambda dati: evento_canonico(
            dati, tipo="avanzamento_tempo", periodo_incremento=4
        )[1].__setitem__("sequenza", 8)
    )

    incrementale = copy.deepcopy(completo)
    incrementale.update(
        {
            "modalita": "incrementale",
            "punto_iniziale": {"sequenza": 0, "tempo": "00:00:00.000"},
        }
    )
    evento = evento_canonico(
        incrementale, tipo="revisione_consegna", sequenza=13
    )[1]
    evento["riferimento_evento_originale"] = ""
    evento["snapshot"]["riferimento"] = ""
    with pytest.raises(pydantic.ValidationError, match="vuoto"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(incrementale))

    documento_iniziale = documento(
        [evento_stato()],
        modalita="incrementale",
        punto_iniziale={"sequenza": 2, "tempo": "00:00:02.000"},
        punto_finale={"sequenza": 1, "tempo": "00:00:01.000"},
    )
    with pytest.raises(pydantic.ValidationError, match="iniziale"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento_iniziale)
        )

    virtuale: dict[str, object] = {
        "tipo": "avanzamento_tempo",
        "persistente": False,
        "sequenza": None,
        "punto": {"sequenza": 1, "tempo": "00:00:01.000"},
        "punto_richiesto": {"sequenza": 1, "tempo": "00:00:01.000"},
        "operazione": "avanzamento_tempo",
        "tempo_gara": "00:00:01.000",
        "periodo_incremento": 1,
    }
    outside_initial = documento(
        [evento_stato(), virtuale],
        modalita="incrementale",
        punto_iniziale={"sequenza": 1, "tempo": "00:00:01.000"},
    )
    with pytest.raises(pydantic.ValidationError, match="intervallo"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(outside_initial)
        )

    beyond_final = documento(
        [
            evento_stato(1),
            {
                **evento_stato(2),
                "tipo": "sospensione",
                "stato": "sospensione",
                "tempo_registrazione": "00:00:02.000",
                "punto": {"sequenza": 2, "tempo": "00:00:02.000"},
                "tempo_gara": "00:00:02.000",
            },
        ],
        modalita="incrementale",
        punto_iniziale={"sequenza": 0, "tempo": "00:00:00.000"},
        punto_finale={"sequenza": 2, "tempo": "00:00:01.000"},
    )
    with pytest.raises(pydantic.ValidationError, match="finale"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(beyond_final))

    no_persistenti = typing.cast(
        "dict[str, typing.Any]",
        documento(
            [copy.deepcopy(virtuale)],
            modalita="incrementale",
            punto_iniziale={"sequenza": 0, "tempo": "00:00:00.000"},
            punto_finale={"sequenza": 1, "tempo": "00:00:01.000"},
        ),
    )
    no_persistenti["cronologia"][0]["evento"]["punto"]["sequenza"] = 2
    no_persistenti["cronologia"][0]["evento"]["punto_richiesto"]["sequenza"] = 2
    with pytest.raises(pydantic.ValidationError, match="persistente"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(no_persistenti)
        )

    punto_finale_mancante = documento([evento_stato()])
    punto_finale_mancante["punto_finale"] = {"sequenza": 1, "tempo": None}
    with pytest.raises(pydantic.ValidationError, match="tempo risolto"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(punto_finale_mancante)
        )

    documento_virtuale_finale = documento(
        [evento_stato(), copy.deepcopy(virtuale)]
    )
    documento_virtuale_finale["punto_finale"] = {
        "sequenza": 1,
        "tempo": "00:00:00.000",
    }
    with pytest.raises(pydantic.ValidationError, match="precede"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento_virtuale_finale)
        )

    evento_problema = copy.deepcopy(
        evento_canonico(completo, tipo="revisione_problema", sequenza=20)[1]
    )
    evento_problema.update(
        {
            "sequenza": 1,
            "punto": {"sequenza": 1, "tempo": "00:00:00.000"},
            "tempo_registrazione": "00:00:00.000",
            "riferimento": "revisione-problema:PROT:1",
            "predecessore": "DEF:1",
        }
    )
    evento_problema["problema"] = "problema:inesistente"
    evento_problema["riferimento_evento_originale"] = "problema:inesistente"
    evento_problema["snapshot"]["riferimento"] = "problema:inesistente"
    with pytest.raises(pydantic.ValidationError, match="problema inesistente"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento([evento_problema]))
        )

    evento_problema = copy.deepcopy(
        evento_canonico(completo, tipo="revisione_problema", sequenza=20)[1]
    )
    evento_problema.update(
        {
            "sequenza": 1,
            "punto": {"sequenza": 1, "tempo": "00:00:00.000"},
            "tempo_registrazione": "00:00:00.000",
            "riferimento": "revisione-problema:PROT:1",
            "predecessore": "DEF:1",
        }
    )
    evento_problema["snapshot"]["riferimento"] = "problema:altra"
    with pytest.raises(pydantic.ValidationError, match="snapshot"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento([evento_problema]))
        )

    evento_problema["snapshot"]["riferimento"] = "problema:origine:1"
    evento_problema["predecessore"] = "DEF:999"
    with pytest.raises(pydantic.ValidationError, match="definizione"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento([evento_problema]))
        )

    evento_squadra = copy.deepcopy(
        evento_canonico(completo, tipo="revisione_squadra", sequenza=21)[1]
    )
    evento_squadra.update(
        {
            "sequenza": 1,
            "punto": {"sequenza": 1, "tempo": "00:00:00.000"},
            "tempo_registrazione": "00:00:00.000",
            "riferimento": "revisione-squadra:PROT:1",
            "predecessore": "DEF:1",
        }
    )
    evento_squadra["squadra"] = "squadra:inesistente"
    evento_squadra["riferimento_evento_originale"] = "squadra:inesistente"
    evento_squadra["snapshot"]["riferimento"] = "squadra:inesistente"
    with pytest.raises(pydantic.ValidationError, match="squadra inesistente"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento([evento_squadra]))
        )

    evento_squadra = copy.deepcopy(
        evento_canonico(completo, tipo="revisione_squadra", sequenza=21)[1]
    )
    evento_squadra.update(
        {
            "sequenza": 1,
            "punto": {"sequenza": 1, "tempo": "00:00:00.000"},
            "tempo_registrazione": "00:00:00.000",
            "riferimento": "revisione-squadra:PROT:1",
            "predecessore": "DEF:1",
        }
    )
    evento_squadra["snapshot"]["riferimento"] = "squadra:altra"
    with pytest.raises(pydantic.ValidationError, match="snapshot"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento([evento_squadra]))
        )

    evento_squadra["snapshot"]["riferimento"] = "squadra:origine:1"
    evento_squadra["predecessore"] = "DEF:999"
    with pytest.raises(pydantic.ValidationError, match="definizione"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento([evento_squadra]))
        )

    evento_multi_problema = copy.deepcopy(
        evento_canonico(
            completo, tipo="revisione_multiaria_problemi", sequenza=25
        )[1]
    )
    evento_multi_problema.update(
        {
            "sequenza": 1,
            "punto": {"sequenza": 1, "tempo": "00:00:00.000"},
            "tempo_registrazione": "00:00:00.000",
            "riferimento": "revisione-multiaria-problemi:PROT:1",
        }
    )
    evento_multi_problema["elementi"][0]["predecessore"] = "DEF:1"
    evento_multi_problema["elementi"][1]["predecessore"] = "DEF:2"
    evento_multi_problema["elementi"][0]["problema"] = "problema:inesistente"
    evento_multi_problema["elementi"][0]["riferimento_evento_originale"] = (
        "problema:inesistente"
    )
    evento_multi_problema["elementi"][0]["snapshot"]["riferimento"] = (
        "problema:inesistente"
    )
    with pytest.raises(pydantic.ValidationError, match="problema inesistente"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento([evento_multi_problema]))
        )

    evento_multi_problema = copy.deepcopy(
        evento_canonico(
            completo, tipo="revisione_multiaria_problemi", sequenza=25
        )[1]
    )
    evento_multi_problema.update(
        {
            "sequenza": 1,
            "punto": {"sequenza": 1, "tempo": "00:00:00.000"},
            "tempo_registrazione": "00:00:00.000",
            "riferimento": "revisione-multiaria-problemi:PROT:1",
        }
    )
    evento_multi_problema["elementi"][0]["predecessore"] = "DEF:1"
    evento_multi_problema["elementi"][1]["predecessore"] = "DEF:2"
    evento_multi_problema["elementi"][0]["snapshot"]["riferimento"] = (
        "problema:altra"
    )
    with pytest.raises(pydantic.ValidationError, match="multiario"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento([evento_multi_problema]))
        )

    evento_multi_problema["elementi"][0]["snapshot"]["riferimento"] = (
        "problema:origine:1"
    )
    evento_multi_problema["elementi"][0]["predecessore"] = "DEF:999"
    with pytest.raises(pydantic.ValidationError, match="definizione"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento([evento_multi_problema]))
        )

    evento_multi_squadra = copy.deepcopy(
        evento_canonico(
            completo, tipo="revisione_multiaria_squadre", sequenza=27
        )[1]
    )
    evento_multi_squadra.update(
        {
            "sequenza": 1,
            "punto": {"sequenza": 1, "tempo": "00:00:00.000"},
            "tempo_registrazione": "00:00:00.000",
            "riferimento": "revisione-multiaria-squadre:PROT:1",
        }
    )
    evento_multi_squadra["elementi"][0]["predecessore"] = "DEF:1"
    evento_multi_squadra["elementi"][1]["predecessore"] = "DEF:2"
    evento_multi_squadra["elementi"][0]["squadra"] = "squadra:inesistente"
    evento_multi_squadra["elementi"][0]["riferimento_evento_originale"] = (
        "squadra:inesistente"
    )
    evento_multi_squadra["elementi"][0]["snapshot"]["riferimento"] = (
        "squadra:inesistente"
    )
    with pytest.raises(pydantic.ValidationError, match="squadra inesistente"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento([evento_multi_squadra]))
        )

    evento_multi_squadra = copy.deepcopy(
        evento_canonico(
            completo, tipo="revisione_multiaria_squadre", sequenza=27
        )[1]
    )
    evento_multi_squadra.update(
        {
            "sequenza": 1,
            "punto": {"sequenza": 1, "tempo": "00:00:00.000"},
            "tempo_registrazione": "00:00:00.000",
            "riferimento": "revisione-multiaria-squadre:PROT:1",
        }
    )
    evento_multi_squadra["elementi"][0]["predecessore"] = "DEF:1"
    evento_multi_squadra["elementi"][1]["predecessore"] = "DEF:2"
    evento_multi_squadra["elementi"][0]["snapshot"]["riferimento"] = (
        "squadra:altra"
    )
    with pytest.raises(pydantic.ValidationError, match="multiario"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento([evento_multi_squadra]))
        )

    evento_multi_squadra["elementi"][0]["snapshot"]["riferimento"] = (
        "squadra:origine:1"
    )
    evento_multi_squadra["elementi"][0]["predecessore"] = "DEF:999"
    with pytest.raises(pydantic.ValidationError, match="definizione"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(documento([evento_multi_squadra]))
        )

    evento_revisione = copy.deepcopy(
        evento_canonico(completo, tipo="revisione_consegna", sequenza=13)[1]
    )
    evento_revisione.update(
        {
            "sequenza": 1,
            "punto": {"sequenza": 1, "tempo": "00:00:00.000"},
            "tempo_registrazione": "00:00:00.000",
            "riferimento": "revisione-consegna:PROT:1",
            "riferimento_evento_originale": "",
            "riferimento_revisione_precedente": None,
        }
    )
    evento_revisione["snapshot"]["riferimento"] = ""
    incrementale_minimo = documento(
        [evento_revisione],
        modalita="incrementale",
        punto_iniziale={"sequenza": 0, "tempo": "00:00:00.000"},
    )
    with pytest.raises(pydantic.ValidationError, match="vuoto"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(incrementale_minimo)
        )

    fuori_ordine = typing.cast(
        "dict[str, typing.Any]", documento([evento_stato(1), evento_stato(2)])
    )
    fuori_ordine["cronologia"][0]["evento"].update(
        {"tipo": "sospensione", "stato": "sospensione"}
    )
    fuori_ordine["cronologia"][0]["evento"]["punto"] = {
        "sequenza": 1,
        "tempo": "00:00:01.000",
    }
    fuori_ordine["cronologia"][0]["evento"]["tempo_registrazione"] = (
        "00:00:01.000"
    )
    fuori_ordine["cronologia"][0]["evento"]["tempo_gara"] = "00:00:01.000"
    fuori_ordine["cronologia"][1]["evento"]["punto"] = {
        "sequenza": 1,
        "tempo": "00:00:00.000",
    }
    with pytest.raises(pydantic.ValidationError, match="ordinati"):
        mersenne_backend.io.json.valida_documento_json(json.dumps(fuori_ordine))

    fuori_ordine_registrazione = typing.cast(
        "dict[str, typing.Any]", documento([evento_stato(1), evento_stato(2)])
    )
    fuori_ordine_registrazione["cronologia"][0]["evento"].update(
        {"tipo": "sospensione", "stato": "sospensione"}
    )
    fuori_ordine_registrazione["cronologia"][0]["evento"][
        "tempo_registrazione"
    ] = "00:00:01.000"
    fuori_ordine_registrazione["cronologia"][0]["evento"]["punto"] = {
        "sequenza": 1,
        "tempo": "00:00:01.000",
    }
    fuori_ordine_registrazione["cronologia"][0]["evento"]["tempo_gara"] = (
        "00:00:01.000"
    )
    with pytest.raises(pydantic.ValidationError, match="registrazione"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(fuori_ordine_registrazione)
        )

    con_punto_incoerente = typing.cast(
        "dict[str, typing.Any]", documento([evento_stato(1), evento_stato(2)])
    )
    con_punto_incoerente["punto_finale"] = {
        "sequenza": 2,
        "tempo": "00:00:00.000",
    }
    con_punto_incoerente["cronologia"][1]["evento"]["punto"] = {
        "sequenza": 1,
        "tempo": "00:00:00.000",
    }
    with pytest.raises(pydantic.ValidationError, match="sequenza"):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(con_punto_incoerente)
        )

    con_riferimento_stato = (
        mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
            documento([evento_stato()])
        )
    )
    con_riferimento_stato.cronologia[0].evento.__dict__["riferimento"] = (
        "stato:PROT:1"
    )
    verifica_documento = typing.cast(
        "typing.Any", con_riferimento_stato.verifica_documento
    )
    assert verifica_documento() is con_riferimento_stato

    punto_virtuale = mersenne_backend.io.json.PuntoRisposta.model_construct(
        sequenza=1, tempo=dt.timedelta(seconds=1)
    )
    evento_virtuale = (
        mersenne_backend.io.json.EventoAvanzamentoTempo.model_construct(
            sequenza=1, punto=punto_virtuale, tempo_gara=dt.timedelta(seconds=1)
        )
    )
    documento_fittizio = types.SimpleNamespace(
        model_dump=lambda: {},
        modalita="incrementale",
        punto_iniziale=punto_virtuale,
        punto_finale=punto_virtuale,
        gara=types.SimpleNamespace(identita=None),
        squadre=[],
        problemi=[],
        cronologia=[types.SimpleNamespace(evento=evento_virtuale)],
    )
    verifica_documento = typing.cast(
        "typing.Any",
        mersenne_backend.io.json.DocumentoJsonNativo.verifica_documento,
    )
    with pytest.raises(ValueError, match="consumare sequenza"):
        verifica_documento(documento_fittizio)

    evento_virtuale.__dict__["sequenza"] = None
    with pytest.raises(ValueError, match="fuori dall'intervallo"):
        verifica_documento(documento_fittizio)

    completo, _ = documenti_canonici()
    punto_virtuale_incoerente = typing.cast(
        "dict[str, typing.Any]", copy.deepcopy(completo)
    )
    punto_virtuale_incoerente["punto_finale"]["sequenza"] = 28
    with pytest.raises(
        pydantic.ValidationError, match="ultima sequenza persistente"
    ):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(punto_virtuale_incoerente)
        )

    sequenza_virtuale_incoerente = typing.cast(
        "dict[str, typing.Any]", copy.deepcopy(completo)
    )
    evento_virtuale_incoerente = evento_canonico(
        sequenza_virtuale_incoerente,
        tipo="avanzamento_tempo",
        periodo_incremento=4,
    )[1]
    assert evento_virtuale_incoerente["persistente"] is False
    assert evento_virtuale_incoerente["sequenza"] is None
    for punto in (
        evento_virtuale_incoerente["punto"],
        evento_virtuale_incoerente["punto_richiesto"],
    ):
        punto["sequenza"] = 11
    with pytest.raises(
        pydantic.ValidationError,
        match=(
            "L'aggiornamento virtuale non coincide con l'ultima "
            "sequenza persistente"
        ),
    ):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(sequenza_virtuale_incoerente)
        )


def test_variazioni_round_trip_serializzato() -> None:
    """Le variazioni conservano null espliciti e sotto-righe annidate."""
    precedente = mersenne_backend.io.json.Viste.model_validate(viste())
    dati_correnti = copy.deepcopy(viste())
    classifica = dati_correnti["classifica_squadre"][0]
    classifica["punteggio_totale"] = 60
    classifica["premio_problema"] = "problema:origine:1"
    contatore = dati_correnti["contatori_problemi"][0]
    per_squadra = typing.cast(
        "dict[str, dict[str, object]]", contatore["per_squadra"]
    )
    per_squadra["squadra:origine:1"]["punti_problema"] = 30
    per_squadra["squadra:origine:2"] = copy.deepcopy(
        per_squadra["squadra:origine:1"]
    )
    nuovo_contatore = copy.deepcopy(contatore)
    nuovo_contatore["problema"] = "problema:origine:2"
    dati_correnti["contatori_problemi"].append(nuovo_contatore)
    corrente = mersenne_backend.io.json.Viste.model_validate(dati_correnti)

    variazioni = mersenne_backend.io.json.calcola_variazioni(
        precedente, corrente
    )
    serializzate = json.loads(variazioni.model_dump_json())
    assert serializzate["classifica_squadre"]["modifica"][0] == {
        "squadra": "squadra:origine:1",
        "punteggio_totale": 60,
        "premio_problema": "problema:origine:1",
    }
    nullable = mersenne_backend.io.json.ModificaClassifica(
        squadra="squadra:origine:1", premio_problema=None
    )
    assert nullable.model_dump(mode="json") == {
        "squadra": "squadra:origine:1",
        "premio_problema": None,
    }
    assert serializzate["contatori_problemi"]["per_squadra"][
        "problema:origine:1"
    ]["aggiorna"]["squadra:origine:2"]
    ricostruita = mersenne_backend.io.json.applica_variazioni(
        precedente,
        mersenne_backend.io.json.VariazioniViste.model_validate(serializzate),
    )
    assert ricostruita.model_dump(mode="json") == corrente.model_dump(
        mode="json"
    )


def test_variazioni_gestiscono_aggiunte_rimozioni_e_ordine() -> None:
    """Le identità logiche guidano aggiunta, rimozione e riordinamento."""
    precedente_dati = viste()
    riga = precedente_dati["classifica_squadre"][0]
    precedente = mersenne_backend.io.json.Viste.model_validate(precedente_dati)
    corrente_dati = copy.deepcopy(precedente_dati)
    corrente_dati["classifica_squadre"] = [
        {**riga, "squadra": "squadra:origine:2", "posizione": 1}
    ]
    corrente = mersenne_backend.io.json.Viste.model_validate(corrente_dati)
    variazioni = mersenne_backend.io.json.calcola_variazioni(
        precedente, corrente
    )
    assert variazioni.classifica_squadre is not None
    assert variazioni.classifica_squadre.rimuovi == ["squadra:origine:1"]
    assert [
        riga.squadra for riga in variazioni.classifica_squadre.aggiungi
    ] == ["squadra:origine:2"]
    assert (
        mersenne_backend.io.json.applica_variazioni(precedente, variazioni)
        == corrente
    )


def test_rifiuta_cronologie_e_variazioni_invalide() -> None:
    """Le cronologie e le operazioni sulle viste non valide sono rifiutate."""
    evento = mersenne_backend.io.json.EventoStato.model_validate(evento_stato())
    con_delta_iniziale = mersenne_backend.io.json.Cronologia(
        evento=evento,
        variazioni_viste=mersenne_backend.io.json.VariazioniViste(),
    )
    with pytest.raises(ValueError, match="iniziare con uno snapshot"):
        list(mersenne_backend.io.json.ricostruisci_viste([con_delta_iniziale]))

    snapshot_iniziale = mersenne_backend.io.json.Cronologia(
        evento=evento,
        viste=mersenne_backend.io.json.Viste.model_validate(viste()),
    )
    elemento_successivo_senza_delta = mersenne_backend.io.json.Cronologia(
        evento=mersenne_backend.io.json.EventoStato.model_validate(
            evento_stato(2)
        ),
        viste=mersenne_backend.io.json.Viste.model_validate(viste()),
    )
    with pytest.raises(
        ValueError, match="Gli elementi successivi devono essere delta"
    ):
        list(
            mersenne_backend.io.json.ricostruisci_viste(
                [snapshot_iniziale, elemento_successivo_senza_delta]
            )
        )

    precedente = mersenne_backend.io.json.Viste.model_validate(viste())
    modifica_inesistente = mersenne_backend.io.json.VariazioniViste(
        classifica_squadre=mersenne_backend.io.json.VariazioneClassifica(
            modifica=[
                mersenne_backend.io.json.ModificaClassifica(
                    squadra="squadra:origine:999", punteggio_totale=1
                )
            ]
        )
    )
    with pytest.raises(ValueError, match="modifica una riga inesistente"):
        mersenne_backend.io.json.applica_variazioni(
            precedente, modifica_inesistente
        )

    ordine_invalido = mersenne_backend.io.json.VariazioniViste(
        classifica_squadre=mersenne_backend.io.json.VariazioneClassifica(
            ordine=["squadra:origine:999"]
        )
    )
    with pytest.raises(ValueError, match="ordine"):
        mersenne_backend.io.json.applica_variazioni(precedente, ordine_invalido)

    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.io.json.valida_documento_json(
            json.dumps(
                documento(
                    [evento_stato()],
                    cronologia=[
                        {
                            "evento": evento_stato(),
                            "viste": viste(),
                            "variazioni_viste": {},
                        }
                    ],
                )
            )
        )


def test_variazioni_rifiutano_righe_e_sottorighe_inesistenti() -> None:
    """Le variazioni rifiutano aggiunte, rimozioni e riferimenti inesistenti."""
    evento = mersenne_backend.io.json.EventoStato.model_validate(evento_stato())
    delta = mersenne_backend.io.json.Cronologia(
        evento=evento,
        variazioni_viste=mersenne_backend.io.json.VariazioniViste(),
    )
    assert not hasattr(delta, "viste_complete")
    snapshot = mersenne_backend.io.json.Cronologia(
        evento=evento,
        viste=mersenne_backend.io.json.Viste.model_validate(viste()),
    )
    assert snapshot.viste is not None

    precedente = mersenne_backend.io.json.Viste.model_validate(viste())
    riga = precedente.classifica_squadre[0]
    aggiunta_duplicata = mersenne_backend.io.json.VariazioniViste(
        classifica_squadre=mersenne_backend.io.json.VariazioneClassifica(
            aggiungi=[riga]
        )
    )
    with pytest.raises(ValueError, match="già presente"):
        mersenne_backend.io.json.applica_variazioni(
            precedente, aggiunta_duplicata
        )

    rimozione_inesistente = mersenne_backend.io.json.VariazioniViste(
        classifica_squadre=mersenne_backend.io.json.VariazioneClassifica(
            rimuovi=["squadra:origine:999"]
        )
    )
    with pytest.raises(ValueError, match="rimuove una riga inesistente"):
        mersenne_backend.io.json.applica_variazioni(
            precedente, rimozione_inesistente
        )

    squadra_inesistente = mersenne_backend.io.json.VariazioniViste(
        contatori_problemi=mersenne_backend.io.json.VariazioneContatori(
            per_squadra={
                "problema:origine:1": (
                    mersenne_backend.io.json.VariazionePerSquadra(
                        rimuovi=["squadra:origine:999"]
                    )
                )
            }
        )
    )
    with pytest.raises(ValueError, match="squadra inesistente"):
        mersenne_backend.io.json.applica_variazioni(
            precedente, squadra_inesistente
        )


def test_variazioni_rifiutano_operazioni_duplicate_e_incompatibili() -> None:
    """Le operazioni sulle viste hanno identità e combinazioni non ambigue."""
    precedente = mersenne_backend.io.json.Viste.model_validate(viste())
    riga = precedente.classifica_squadre[0]
    modifica = mersenne_backend.io.json.ModificaClassifica(
        squadra=riga.squadra, punteggio_totale=1
    )

    duplicato_snapshot = copy.deepcopy(viste())
    duplicato_snapshot["classifica_squadre"].append(
        copy.deepcopy(duplicato_snapshot["classifica_squadre"][0])
    )
    with pytest.raises(pydantic.ValidationError, match="identità duplicate"):
        mersenne_backend.io.json.Viste.model_validate(duplicato_snapshot)

    casi = (
        (
            mersenne_backend.io.json.VariazioneClassifica(
                ordine=[riga.squadra, riga.squadra]
            ),
            "ordine.*identità duplicate",
        ),
        (
            mersenne_backend.io.json.VariazioneClassifica(
                rimuovi=[riga.squadra, riga.squadra]
            ),
            "rimozioni.*identità duplicate",
        ),
        (
            mersenne_backend.io.json.VariazioneClassifica(
                modifica=[modifica, modifica]
            ),
            "modifiche.*identità duplicate",
        ),
        (
            mersenne_backend.io.json.VariazioneClassifica(
                modifica=[modifica], rimuovi=[riga.squadra]
            ),
            "modifica e rimuove",
        ),
    )
    for variazione, messaggio in casi:
        with pytest.raises(ValueError, match=messaggio):
            mersenne_backend.io.json.applica_variazioni(
                precedente,
                mersenne_backend.io.json.VariazioniViste(
                    classifica_squadre=variazione
                ),
            )

    aggiunta_e_rimozione = riga.model_copy(
        update={"squadra": "squadra:origine:2"}
    )
    with pytest.raises(ValueError, match="operazioni incompatibili"):
        mersenne_backend.io.json.applica_variazioni(
            precedente,
            mersenne_backend.io.json.VariazioniViste(
                classifica_squadre=mersenne_backend.io.json.VariazioneClassifica(
                    aggiungi=[aggiunta_e_rimozione],
                    rimuovi=["squadra:origine:2"],
                )
            ),
        )

    problema_inesistente = mersenne_backend.io.json.VariazioniViste(
        contatori_problemi=mersenne_backend.io.json.VariazioneContatori(
            per_squadra={
                "problema:origine:999": (
                    mersenne_backend.io.json.VariazionePerSquadra(
                        aggiorna={
                            "squadra:origine:1": precedente.contatori_problemi[
                                0
                            ].per_squadra["squadra:origine:1"]
                        }
                    )
                )
            }
        )
    )
    with pytest.raises(ValueError, match="problema inesistente"):
        mersenne_backend.io.json.applica_variazioni(
            precedente, problema_inesistente
        )

    with pytest.raises(pydantic.ValidationError, match="aggiorna e rimuove"):
        mersenne_backend.io.json.VariazionePerSquadra(
            aggiorna={
                "squadra:origine:1": precedente.contatori_problemi[
                    0
                ].per_squadra["squadra:origine:1"]
            },
            rimuovi=["squadra:origine:1"],
        )
    with pytest.raises(pydantic.ValidationError, match="sotto-riga duplicata"):
        mersenne_backend.io.json.VariazionePerSquadra(
            rimuovi=["squadra:origine:1", "squadra:origine:1"]
        )


def test_variazioni_rifiutano_aggiunte_duplicate_di_nuove_identita() -> None:
    """Le aggiunte duplicate sono rifiutate anche per identità nuove."""
    precedente = mersenne_backend.io.json.Viste.model_validate(viste())
    nuova_classifica = type(precedente.classifica_squadre[0]).model_validate(
        {
            **precedente.classifica_squadre[0].model_dump(mode="python"),
            "squadra": "squadra:nuova",
        }
    )
    nuovo_stato = type(precedente.stato_problemi[0]).model_validate(
        {
            **precedente.stato_problemi[0].model_dump(mode="python"),
            "problema": "problema:nuovo",
            "squadra": "squadra:nuova",
        }
    )
    nuovi_contatori = type(precedente.contatori_problemi[0]).model_validate(
        {
            **precedente.contatori_problemi[0].model_dump(mode="python"),
            "problema": "problema:nuovo",
        }
    )
    nuovo_punteggio = type(precedente.punteggi_problemi[0]).model_validate(
        {
            **precedente.punteggi_problemi[0].model_dump(mode="python"),
            "problema": "problema:nuovo",
        }
    )
    casi = (
        (
            "classifica_squadre",
            mersenne_backend.io.json.VariazioniViste(
                classifica_squadre=mersenne_backend.io.json.VariazioneClassifica(
                    aggiungi=[nuova_classifica, nuova_classifica]
                )
            ),
        ),
        (
            "stato_problemi",
            mersenne_backend.io.json.VariazioniViste(
                stato_problemi=mersenne_backend.io.json.VariazioneStato(
                    aggiungi=[nuovo_stato, nuovo_stato]
                )
            ),
        ),
        (
            "contatori_problemi",
            mersenne_backend.io.json.VariazioniViste(
                contatori_problemi=mersenne_backend.io.json.VariazioneContatori(
                    aggiungi=[nuovi_contatori, nuovi_contatori]
                )
            ),
        ),
        (
            "punteggi_problemi",
            mersenne_backend.io.json.VariazioniViste(
                punteggi_problemi=mersenne_backend.io.json.VariazionePunteggi(
                    aggiungi=[nuovo_punteggio, nuovo_punteggio]
                )
            ),
        ),
    )
    for _nome, variazioni in casi:
        with pytest.raises(ValueError, match="identità duplicate"):
            mersenne_backend.io.json.applica_variazioni(precedente, variazioni)


def test_applicazione_variazioni_preserva_lo_stato_precedente() -> None:
    """Il riuso non altera snapshot e sotto-righe precedenti."""
    precedente = mersenne_backend.io.json.Viste.model_validate(viste())
    snapshot_precedente = precedente.model_dump(mode="json")
    contatore = precedente.contatori_problemi[0]
    squadra = "squadra:origine:1"
    dati_precedenti = contatore.per_squadra[squadra]
    dati_nuovi = type(dati_precedenti).model_validate(
        {
            **dati_precedenti.model_dump(mode="python"),
            "risposte_corrette": dati_precedenti.risposte_corrette + 1,
        }
    )
    variazioni = mersenne_backend.io.json.VariazioniViste(
        contatori_problemi=mersenne_backend.io.json.VariazioneContatori(
            per_squadra={
                contatore.problema: (
                    mersenne_backend.io.json.VariazionePerSquadra(
                        aggiorna={squadra: dati_nuovi}
                    )
                )
            }
        )
    )

    risultato = mersenne_backend.io.json.applica_variazioni(
        precedente, variazioni
    )

    assert risultato.contatori_problemi[0].per_squadra[squadra] == dati_nuovi
    assert (
        precedente.contatori_problemi[0].per_squadra[squadra] == dati_precedenti
    )
    assert precedente.model_dump(mode="json") == snapshot_precedente
    senza_variazioni = mersenne_backend.io.json.applica_variazioni(
        precedente,
        mersenne_backend.io.json.VariazioniViste(
            classifica_squadre=mersenne_backend.io.json.VariazioneClassifica()
        ),
    )
    assert (
        senza_variazioni.classifica_squadre[0]
        is precedente.classifica_squadre[0]
    )
    senza_contatori = mersenne_backend.io.json.applica_variazioni(
        precedente,
        mersenne_backend.io.json.VariazioniViste(
            contatori_problemi=mersenne_backend.io.json.VariazioneContatori()
        ),
    )
    assert (
        senza_contatori.contatori_problemi[0]
        is precedente.contatori_problemi[0]
    )


def test_verifica_riferimenti_delle_viste() -> None:
    """Le quattro viste rifiutano riferimenti a risorse sconosciute."""
    riferimenti_squadre = {"squadra:origine:1"}
    riferimenti_problemi = {"problema:origine:1"}

    def rifiuta(
        modifica: typing.Callable[[dict[str, typing.Any]], None],
    ) -> None:
        dati = copy.deepcopy(viste())
        modifica(dati)
        with pytest.raises(ValueError):
            mersenne_backend.io.json._verifica_riferimenti_viste(
                mersenne_backend.io.json.Viste.model_validate(dati),
                riferimenti_squadre,
                riferimenti_problemi,
            )

    rifiuta(
        lambda dati: dati["classifica_squadre"][0].__setitem__(
            "squadra", "squadra:origine:999"
        )
    )
    rifiuta(
        lambda dati: dati["classifica_squadre"][0].__setitem__(
            "premio_problema", "problema:origine:999"
        )
    )
    rifiuta(
        lambda dati: dati["stato_problemi"][0].__setitem__(
            "problema", "problema:origine:999"
        )
    )
    rifiuta(
        lambda dati: dati["contatori_problemi"][0].__setitem__(
            "problema", "problema:origine:999"
        )
    )
    rifiuta(
        lambda dati: dati["contatori_problemi"][0]["per_squadra"].__setitem__(
            "squadra:origine:999",
            dati["contatori_problemi"][0]["per_squadra"]["squadra:origine:1"],
        )
    )
    rifiuta(
        lambda dati: dati["punteggi_problemi"][0].__setitem__(
            "problema", "problema:origine:999"
        )
    )


def test_unicita_storica_dei_jolly_rifiuta_i_rami_di_errore() -> None:
    """La storia dei jolly rifiuta duplicati, origini mancanti e conflitti."""
    completo, _ = documenti_canonici()
    modello = mersenne_backend.io.json.DocumentoJsonNativo.model_validate(
        completo
    )
    indice_jolly, _ = evento_canonico(completo, tipo="jolly", sequenza=7)
    jolly = modello.cronologia[indice_jolly]
    indice_revisione, _ = evento_canonico(
        completo,
        tipo="revisione_jolly",
        riferimento_originario="jolly:PROT:7",
        operazione="MODIFICA",
    )
    revisione = modello.cronologia[indice_revisione]
    assert isinstance(
        revisione.evento, mersenne_backend.io.json.EventoRevisioneJolly
    )

    with pytest.raises(ValueError, match="originario è duplicato"):
        mersenne_backend.io.json._verifica_unicita_jolly_nella_cronologia(
            [jolly, jolly], completo=True
        )

    revisione_sconosciuta = (
        mersenne_backend.io.json.EventoRevisioneJolly.model_validate(
            revisione.evento.model_dump(mode="json")
            | {"riferimento_evento_originale": "jolly:PROT:inesistente"}
        )
    )
    elemento_sconosciuto = revisione.model_copy(
        update={"evento": revisione_sconosciuta}
    )
    with pytest.raises(ValueError, match="precede il jolly originario"):
        mersenne_backend.io.json._verifica_unicita_jolly_nella_cronologia(
            [elemento_sconosciuto], completo=True
        )

    secondo_jolly = mersenne_backend.io.json.EventoJolly.model_validate(
        jolly.evento.model_dump(mode="json")
        | {
            "riferimento": "jolly:PROT:8",
            "riferimento_evento_originale": "jolly:PROT:8",
            "squadra": "squadra:origine:2",
        }
    )
    elemento_secondo_jolly = jolly.model_copy(update={"evento": secondo_jolly})
    revisione_conflitto = (
        mersenne_backend.io.json.EventoRevisioneJolly.model_validate(
            revisione.evento.model_dump(mode="json")
            | {
                "snapshot": {
                    **revisione.evento.snapshot.model_dump(mode="json"),
                    "squadra": secondo_jolly.squadra,
                }
            }
        )
    )
    elemento_conflitto = revisione.model_copy(
        update={"evento": revisione_conflitto}
    )
    with pytest.raises(ValueError, match="più di un jolly"):
        mersenne_backend.io.json._verifica_unicita_jolly_nella_cronologia(
            [jolly, elemento_secondo_jolly, elemento_conflitto], completo=True
        )

    revisione_trasferimento = (
        mersenne_backend.io.json.EventoRevisioneJolly.model_validate(
            revisione.evento.model_dump(mode="json")
            | {
                "snapshot": {
                    **revisione.evento.snapshot.model_dump(mode="json"),
                    "squadra": "squadra:origine:2",
                }
            }
        )
    )
    elemento_trasferimento = revisione.model_copy(
        update={"evento": revisione_trasferimento}
    )
    jolly_successivo = mersenne_backend.io.json.EventoJolly.model_validate(
        jolly.evento.model_dump(mode="json")
        | {
            "riferimento": "jolly:PROT:29",
            "riferimento_evento_originale": "jolly:PROT:29",
            "squadra": "squadra:origine:1",
        }
    )
    elemento_jolly_successivo = jolly.model_copy(
        update={"evento": jolly_successivo}
    )
    mersenne_backend.io.json._verifica_unicita_jolly_nella_cronologia(
        [jolly, elemento_trasferimento, elemento_jolly_successivo],
        completo=True,
    )


def test_incrementali_verificano_jolly_esterni_all_intervallo() -> None:
    """Le revisioni esterne rendono verificabili i conflitti locali."""
    completo, _ = documenti_canonici()
    completo = typing.cast("dict[str, typing.Any]", completo)

    def revisione(
        sequenza: int,
        riferimento: str,
        squadra: str,
        predecessore: str,
        operazione: str = "MODIFICA",
    ) -> dict[str, typing.Any]:
        indice, _ = evento_canonico(
            completo, tipo="revisione_jolly", sequenza=16
        )
        evento = copy.deepcopy(completo["cronologia"][indice]["evento"])
        minuti, secondi = divmod(170 + (sequenza - 16) * 5, 60)
        tempo = f"00:{minuti:02d}:{secondi:02d}.000"
        evento.update(
            {
                "tipo": (
                    "eliminazione_jolly"
                    if operazione == "ELIMINAZIONE"
                    else "revisione_jolly"
                ),
                "sequenza": sequenza,
                "punto": {"sequenza": sequenza, "tempo": tempo},
                "tempo_registrazione": tempo,
                "avvenuto_il": f"2030-01-01T00:03:{sequenza:02d}Z",
                "riferimento": f"revisione-jolly:PROT:{sequenza}",
                "riferimento_evento_originale": riferimento,
                "riferimento_revisione_precedente": predecessore,
                "operazione": operazione,
                "campi_modificati": {},
                "snapshot": {
                    **evento["snapshot"],
                    "riferimento": riferimento,
                    "squadra": squadra,
                    "attiva": operazione != "ELIMINAZIONE",
                },
            }
        )
        return typing.cast("dict[str, typing.Any]", evento)

    def origine(
        sequenza: int, riferimento: str, squadra: str
    ) -> dict[str, typing.Any]:
        indice, _ = evento_canonico(completo, tipo="jolly", sequenza=7)
        evento = copy.deepcopy(completo["cronologia"][indice]["evento"])
        minuti, secondi = divmod(170 + (sequenza - 16) * 5, 60)
        tempo = f"00:{minuti:02d}:{secondi:02d}.000"
        evento.update(
            {
                "sequenza": sequenza,
                "punto": {"sequenza": sequenza, "tempo": tempo},
                "tempo_registrazione": tempo,
                "riferimento": riferimento,
                "riferimento_evento_originale": riferimento,
                "squadra": squadra,
                "avvenuto_il": f"2030-01-01T00:03:{sequenza:02d}Z",
                "tempo_gara": tempo,
            }
        )
        return typing.cast("dict[str, typing.Any]", evento)

    def documento(eventi: list[dict[str, typing.Any]]) -> dict[str, typing.Any]:
        indice, _ = evento_canonico(
            completo, tipo="eliminazione_consegna", sequenza=15
        )
        primo = con_snapshot(completo, indice)
        primo["evento"] = copy.deepcopy(eventi[0])
        cronologia: list[dict[str, typing.Any]] = [primo]
        cronologia.extend(
            {"evento": evento, "variazioni_viste": {}} for evento in eventi[1:]
        )
        risultato = copy.deepcopy(completo)
        risultato.update(
            {
                "modalita": "incrementale",
                "punto_iniziale": {"sequenza": 15, "tempo": "00:02:45.000"},
                "punto_finale": {
                    "sequenza": eventi[-1]["sequenza"],
                    "tempo": eventi[-1]["punto"]["tempo"],
                },
                "cronologia": cronologia,
            }
        )
        return risultato

    def valida(
        dati: dict[str, typing.Any],
        modello: type[mersenne_backend.io.json.DocumentoJsonNativo]
        | type[mersenne_backend.io.json.DocumentoJsonSorgenteModello],
    ) -> None:
        contenuto = copy.deepcopy(dati)
        if modello is mersenne_backend.io.json.DocumentoJsonSorgenteModello:
            contenuto["cronologia"] = [
                {"evento": elemento["evento"]}
                for elemento in contenuto["cronologia"]
            ]
        modello.model_validate_json(json.dumps(contenuto))

    jolly_esterno_b = revisione(
        16, "jolly:PROT:7", "squadra:origine:2", "PROT:7"
    )
    jolly_esterno_b_secondo = revisione(
        17, "jolly:PROT:8", "squadra:origine:2", "PROT:8"
    )
    jolly_esterno_b_late = revisione(
        17, "jolly:PROT:7", "squadra:origine:2", "PROT:7"
    )
    jolly_esterno_c = revisione(
        17, "jolly:PROT:7", "squadra:origine:3", "PROT:16"
    )
    eliminato = revisione(
        17, "jolly:PROT:7", "squadra:origine:2", "PROT:16", "ELIMINAZIONE"
    )
    nuovo_b_16 = origine(16, "jolly:PROT:30", "squadra:origine:2")
    nuovo_b_17 = origine(17, "jolly:PROT:30", "squadra:origine:2")
    nuovo_b_18 = origine(18, "jolly:PROT:30", "squadra:origine:2")

    rifiutati = (
        [jolly_esterno_b, jolly_esterno_b_secondo],
        [jolly_esterno_b, nuovo_b_17],
        [nuovo_b_16, jolly_esterno_b_late],
    )
    ammessi = (
        [jolly_esterno_b, eliminato, nuovo_b_18],
        [jolly_esterno_b, jolly_esterno_c, nuovo_b_18],
        [nuovo_b_16],
    )
    for eventi in rifiutati:
        dati = documento(list(eventi))
        for modello in (
            mersenne_backend.io.json.DocumentoJsonNativo,
            mersenne_backend.io.json.DocumentoJsonSorgenteModello,
        ):
            with pytest.raises(
                pydantic.ValidationError, match="più di un jolly"
            ):
                valida(dati, modello)
    for eventi in ammessi:
        dati = documento(list(eventi))
        valida(dati, mersenne_backend.io.json.DocumentoJsonNativo)
        valida(dati, mersenne_backend.io.json.DocumentoJsonSorgenteModello)


@pytest.mark.parametrize("problema_secondo", [1, 2])
def test_documenti_json_rifiutano_jolly_duplicati_per_squadra(
    problema_secondo: int,
) -> None:
    """Entrambi i modelli rifiutano ogni secondo jolly della squadra."""
    primo = {
        "tipo": "jolly",
        "persistente": True,
        "esecuzione_id": "00000000-0000-4000-8000-000000000001",
        "linea_autorita_id": "00000000-0000-4000-8000-000000000002",
        "sequenza": 2,
        "punto": {"sequenza": 2, "tempo": "00:00:10.000"},
        "tempo_registrazione": "00:00:10.000",
        "riferimento": "jolly:PROT:2",
        "riferimento_evento_originale": "jolly:PROT:2",
        "squadra": "squadra:origine:1",
        "problema": "problema:origine:1",
        "tempo_gara": "00:00:10.000",
        "avvenuto_il": "2030-01-01T00:00:10Z",
    }
    secondo = copy.deepcopy(primo)
    secondo.update(
        {
            "sequenza": 3,
            "punto": {"sequenza": 3, "tempo": "00:00:11.000"},
            "tempo_registrazione": "00:00:11.000",
            "riferimento": "jolly:PROT:3",
            "riferimento_evento_originale": "jolly:PROT:3",
            "problema": f"problema:origine:{problema_secondo}",
            "tempo_gara": "00:00:11.000",
            "avvenuto_il": "2030-01-01T00:00:11Z",
        }
    )
    dati = documento(
        typing.cast("list[dict[str, object]]", [evento_stato(), primo, secondo])
    )
    if problema_secondo == 2:
        problemi = typing.cast("list[dict[str, object]]", dati["problemi"])
        problemi.append(
            {
                "riferimento": "problema:origine:2",
                "identita": "00000000-0000-4000-8000-000000000007",
                "num": 2,
                "nome": "Problema 2",
                "risposta_corretta": 43,
                "valore_iniziale": 20,
                "sequenza_creazione": 0,
                "tempo_creazione": None,
            }
        )
    con_viste = copy.deepcopy(dati)
    senza_viste = copy.deepcopy(dati)
    senza_viste["cronologia"] = [
        {"evento": elemento["evento"]}
        for elemento in typing.cast(
            "list[dict[str, object]]", senza_viste["cronologia"]
        )
    ]
    for modello in (
        mersenne_backend.io.json.DocumentoJsonNativo,
        mersenne_backend.io.json.DocumentoJsonSorgenteModello,
    ):
        contenuto = (
            con_viste
            if modello is mersenne_backend.io.json.DocumentoJsonNativo
            else senza_viste
        )
        with pytest.raises(pydantic.ValidationError, match="più di un jolly"):
            modello.model_validate(contenuto)


def test_verifica_casi_limite_delle_revisioni() -> None:
    """Le revisioni mantengono catene e snapshot coerenti."""
    completo, _ = documenti_canonici()

    def rifiuta(
        modifica: typing.Callable[[dict[str, typing.Any]], None], messaggio: str
    ) -> None:
        dati = copy.deepcopy(typing.cast("dict[str, typing.Any]", completo))
        modifica(dati)
        with pytest.raises(pydantic.ValidationError, match=messaggio):
            mersenne_backend.io.json.valida_documento_json(json.dumps(dati))

    def eliminazione_seconda(dati: dict[str, typing.Any]) -> None:
        indice, _ = evento_canonico(
            dati,
            tipo="eliminazione_problema",
            sequenza=26,
            operazione="ELIMINAZIONE",
        )
        evento = copy.deepcopy(dati["cronologia"][indice]["evento"])
        evento.update(
            {
                "sequenza": 30,
                "punto": {"sequenza": 30, "tempo": "00:04:10.000"},
                "tempo_registrazione": "00:04:10.000",
                "avvenuto_il": "2030-01-01T00:04:10Z",
                "riferimento": "revisione-problema:PROT:30",
                "predecessore": "PROT:26",
            }
        )
        dati["cronologia"].append({"evento": evento, "variazioni_viste": {}})
        dati["punto_finale"] = {"sequenza": 30, "tempo": "00:04:10.000"}

    rifiuta(eliminazione_seconda, "eliminazione terminale")

    def famiglia_errata(dati: dict[str, typing.Any]) -> None:
        for sequenza in (13, 14, 15):
            tipo = (
                "eliminazione_consegna"
                if sequenza == 15
                else "revisione_consegna"
            )
            evento = evento_canonico(dati, tipo=tipo, sequenza=sequenza)[1]
            evento["riferimento_evento_originale"] = "jolly:PROT:7"
            evento["snapshot"]["riferimento"] = "jolly:PROT:7"
        evento_canonico(dati, tipo="revisione_consegna", sequenza=13)[1][
            "riferimento_revisione_precedente"
        ] = "PROT:7"

    rifiuta(famiglia_errata, "non appartiene alla revisione")
    rifiuta(
        lambda dati: evento_canonico(
            dati, tipo="revisione_consegna", sequenza=13
        )[1].__setitem__("tempo_gara", "00:02:31.000"),
        "non coincide con lo snapshot",
    )
    rifiuta(
        lambda dati: evento_canonico(
            dati, tipo="revisione_consegna", sequenza=14
        )[1].__setitem__("riferimento_revisione_precedente", None),
        "deve avere predecessore",
    )
