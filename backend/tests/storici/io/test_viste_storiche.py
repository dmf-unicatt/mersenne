# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Confronta le viste storiche gold con quelle ricalcolate dal backend."""

import copy
import pathlib
import typing

import oracoli_gare_storiche
import pytest
import tortoise.transactions

import mersenne_backend.io.esportazione_json
import mersenne_backend.io.importazione_json
import mersenne_backend.io.json

_PERCORSO_DATI = pathlib.Path(__file__).parents[1] / "data"
type _ChiavePunto = tuple[object, ...]
type _PuntoVista = tuple[_ChiavePunto, dict[str, object]]


def _chiave_punto(evento: mersenne_backend.io.json.Evento) -> _ChiavePunto:
    punto_richiesto = (
        evento.punto_richiesto
        if isinstance(evento, mersenne_backend.io.json.EventoAvanzamentoTempo)
        else None
    )
    return (
        evento.punto.tempo,
        evento.punto.sequenza,
        evento.tipo,
        None if punto_richiesto is None else punto_richiesto.tempo,
        None if punto_richiesto is None else punto_richiesto.sequenza,
    )


def _punti(
    documento: mersenne_backend.io.json.DocumentoJsonNativo,
) -> list[_PuntoVista]:
    viste = mersenne_backend.io.json.ricostruisci_viste(documento.cronologia)
    return [
        (
            _chiave_punto(elemento.evento),
            typing.cast("dict[str, object]", vista.model_dump(mode="json")),
        )
        for elemento, vista in zip(documento.cronologia, viste, strict=True)
    ]


def _valore_breve(valore: object) -> str:
    rappresentazione = repr(valore)
    return (
        rappresentazione
        if len(rappresentazione) <= 160
        else f"{rappresentazione[:157]}..."
    )


def _prima_differenza(
    atteso: object, effettivo: object, percorso: str = "viste"
) -> tuple[str, object, object] | None:
    if type(atteso) is not type(effettivo):
        return percorso, type(atteso).__name__, type(effettivo).__name__
    if isinstance(atteso, dict) and isinstance(effettivo, dict):
        for campo in sorted(set(atteso) | set(effettivo)):
            percorso_campo = f"{percorso}.{campo}"
            if campo not in atteso:
                return percorso_campo, "assente", effettivo[campo]
            if campo not in effettivo:
                return percorso_campo, atteso[campo], "assente"
            differenza = _prima_differenza(
                atteso[campo], effettivo[campo], percorso_campo
            )
            if differenza is not None:
                return differenza
        return None
    if isinstance(atteso, list) and isinstance(effettivo, list):
        for indice, (valore_atteso, valore_effettivo) in enumerate(
            zip(atteso, effettivo, strict=False)
        ):
            differenza = _prima_differenza(
                valore_atteso, valore_effettivo, f"{percorso}[{indice}]"
            )
            if differenza is not None:
                return differenza
        if len(atteso) != len(effettivo):
            return f"{percorso}.lunghezza", len(atteso), len(effettivo)
        return None
    if atteso != effettivo:
        return percorso, atteso, effettivo
    return None


def _confronta_punti(
    gara: str, attesi: list[_PuntoVista], effettivi: list[_PuntoVista]
) -> None:
    chiavi_attese = [chiave for chiave, _ in attesi]
    chiavi_effettive = [chiave for chiave, _ in effettivi]
    if len(set(chiavi_attese)) != len(chiavi_attese):
        raise AssertionError(f"{gara}: punto duplicato nell'oracolo")
    if len(set(chiavi_effettive)) != len(chiavi_effettive):
        raise AssertionError(f"{gara}: punto duplicato nel calcolo")
    insieme_atteso = set(chiavi_attese)
    insieme_effettivo = set(chiavi_effettive)
    mancante = next(
        (chiave for chiave in chiavi_attese if chiave not in insieme_effettivo),
        None,
    )
    if mancante is not None:
        raise AssertionError(
            f"{gara}: punto mancante nel calcolo; punto={mancante!r}"
        )
    aggiunto = next(
        (chiave for chiave in chiavi_effettive if chiave not in insieme_atteso),
        None,
    )
    if aggiunto is not None:
        raise AssertionError(
            f"{gara}: punto aggiuntivo nel calcolo; punto={aggiunto!r}"
        )
    if chiavi_attese != chiavi_effettive:
        indice = next(
            posizione
            for posizione, (chiave_attesa, chiave_effettiva) in enumerate(
                zip(chiavi_attese, chiavi_effettive, strict=True)
            )
            if chiave_attesa != chiave_effettiva
        )
        raise AssertionError(
            f"{gara}: ordine dei punti differente all'indice {indice}; "
            f"oracolo={chiavi_attese[indice]!r}; "
            f"calcolo={chiavi_effettive[indice]!r}"
        )
    for (chiave, vista_attesa), (_, vista_effettiva) in zip(
        attesi, effettivi, strict=True
    ):
        differenza = _prima_differenza(vista_attesa, vista_effettiva)
        if differenza is not None:
            campo, valore_atteso, valore_effettivo = differenza
            raise AssertionError(
                f"{gara}: vista divergente; punto={chiave!r}; campo={campo}; "
                f"atteso={_valore_breve(valore_atteso)}; "
                f"effettivo={_valore_breve(valore_effettivo)}"
            )


def _vista_sintetica(
    *,
    punteggio: int = 5,
    penalita: int = 0,
    ha_jolly: bool = False,
    jolly_utilizzato: bool = False,
    premio: bool = False,
    riferimento: str = "T1",
    posizione: int = 1,
) -> dict[str, object]:
    return {
        "classifica_squadre": [
            {
                "squadra": riferimento,
                "posizione": posizione,
                "punteggio_totale": punteggio,
                "premio_assegnato": premio,
            }
        ],
        "stato_problemi": [
            {
                "problema": "P1",
                "squadra": riferimento,
                "risolto": False,
                "risposte_errate": 0,
                "ha_jolly": ha_jolly,
                "jolly_utilizzato": jolly_utilizzato,
            }
        ],
        "contatori_problemi": [
            {
                "problema": "P1",
                "per_squadra": {
                    riferimento: {
                        "punti_problema": punteggio,
                        "penalita_punti_per_risposte_errate": penalita,
                        "ha_jolly": ha_jolly,
                        "jolly_utilizzato": jolly_utilizzato,
                    }
                },
            }
        ],
        "punteggi_problemi": [{"problema": "P1", "punteggio": punteggio}],
    }


def _righe_vista(
    vista: dict[str, object], sezione: str
) -> list[dict[str, object]]:
    return typing.cast("list[dict[str, object]]", vista[sezione])


def _punto_sintetico(tempo: str, sequenza: int, tipo: str) -> _ChiavePunto:
    return tempo, sequenza, tipo, None, None


def _confronto_sintetico(
    attesi: list[_PuntoVista], effettivi: list[_PuntoVista]
) -> None:
    _confronta_punti("gara sintetica", attesi, effettivi)


@pytest.mark.parametrize(
    "sezione,campo,valore",
    (
        ("classifica_squadre", "punteggio_totale", 4),
        ("contatori_problemi", "penalita_punti_per_risposte_errate", -1),
        ("stato_problemi", "ha_jolly", True),
        ("stato_problemi", "jolly_utilizzato", True),
        ("classifica_squadre", "posizione", 2),
        ("classifica_squadre", "premio_assegnato", True),
        ("classifica_squadre", "squadra", "T2"),
    ),
)
def test_comparatore_rileva_differenze_nelle_viste(
    sezione: str, campo: str, valore: object
) -> None:
    """Confronta esattamente valori, stati, posizioni e riferimenti."""
    punto = _punto_sintetico("00:00:10", 1, "consegna")
    attesa = _vista_sintetica()
    effettiva = copy.deepcopy(attesa)
    if sezione == "contatori_problemi":
        riga = _righe_vista(effettiva, sezione)[0]
        per_squadra = typing.cast(
            "dict[str, dict[str, object]]", riga["per_squadra"]
        )
        per_squadra["T1"][campo] = valore
    else:
        _righe_vista(effettiva, sezione)[0][campo] = valore
    with pytest.raises(AssertionError, match=campo):
        _confronto_sintetico([(punto, attesa)], [(punto, effettiva)])


def test_comparatore_rileva_classifica_riordinata_in_parita() -> None:
    """L'ordine delle squadre e le posizioni restano confrontati esattamente."""
    punto = _punto_sintetico("00:00:10", 1, "consegna")
    attesa = _vista_sintetica()
    classifica = _righe_vista(attesa, "classifica_squadre")
    classifica.append(
        {
            "squadra": "T2",
            "posizione": 2,
            "punteggio_totale": 5,
            "premio_assegnato": False,
        }
    )
    effettiva = copy.deepcopy(attesa)
    classifica_effettiva = _righe_vista(effettiva, "classifica_squadre")
    classifica_effettiva.reverse()
    for posizione, riga in enumerate(classifica_effettiva, start=1):
        riga["posizione"] = posizione
    with pytest.raises(AssertionError, match="squadra"):
        _confronto_sintetico([(punto, attesa)], [(punto, effettiva)])


def test_comparatore_rileva_punto_mancante_o_aggiuntivo() -> None:
    """Rileva punti persistenti o virtuali mancanti e aggiunti."""
    inizio = _punto_sintetico("00:00:00", 0, "inizio")
    virtuale = ("00:00:05", 0, "avanzamento_tempo", "00:00:05", 0)
    termine = _punto_sintetico("00:00:10", 1, "termine")
    attesi = [
        (inizio, _vista_sintetica()),
        (virtuale, _vista_sintetica()),
        (termine, _vista_sintetica()),
    ]
    with pytest.raises(AssertionError, match="punto mancante"):
        _confronto_sintetico(attesi, [attesi[0], attesi[2]])
    extra = _punto_sintetico("00:00:07", 2, "bonus_manuale")
    with pytest.raises(AssertionError, match="punto aggiuntivo"):
        _confronto_sintetico(
            [attesi[0], attesi[2]],
            [attesi[0], (extra, _vista_sintetica()), attesi[2]],
        )


def test_comparatore_rileva_ordine_simultaneo_e_punto_duplicato() -> None:
    """Sequenza e tipo distinguono i punti allo stesso tempo."""
    primo = _punto_sintetico("00:00:10", 1, "consegna")
    secondo = _punto_sintetico("00:00:10", 2, "jolly")
    attesi = [(primo, _vista_sintetica()), (secondo, _vista_sintetica())]
    with pytest.raises(AssertionError, match="ordine dei punti"):
        _confronto_sintetico(attesi, list(reversed(copy.deepcopy(attesi))))
    with pytest.raises(AssertionError, match="punto duplicato"):
        _confronto_sintetico(attesi, [attesi[0], attesi[0]])


def test_comparatore_rileva_divergenza_intermedia_con_finale_uguale() -> None:
    """Confronta ogni punto anche se le classifiche finali coincidono."""
    punti = [
        _punto_sintetico("00:00:00", 0, "inizio"),
        _punto_sintetico("00:00:10", 1, "consegna"),
        _punto_sintetico("00:00:20", 2, "termine"),
    ]
    attesi = [(punto, _vista_sintetica()) for punto in punti]
    effettivi = copy.deepcopy(attesi)
    _righe_vista(effettivi[1][1], "classifica_squadre")[0][
        "punteggio_totale"
    ] = 4
    with pytest.raises(AssertionError, match="punteggio_totale"):
        _confronto_sintetico(attesi, effettivi)
    assert attesi[-1][1] == effettivi[-1][1]


class _AnnullaStatoPersistenteError(Exception):
    """Forza il rollback per isolare il primo ricalcolo persistente."""


async def _ricalcola_viste_dal_sorgente(
    sorgente: mersenne_backend.io.json.DocumentoJsonSorgente,
) -> list[_PuntoVista]:
    """Importa e riesporta una sorgente in uno stato ORM isolato."""
    gara_importata = (
        await mersenne_backend.io.importazione_json.importa_json_completo(
            sorgente, 1
        )
    )
    documento_effettivo = (
        await mersenne_backend.io.esportazione_json.esporta_json_completo(
            gara_importata.id,
            mersenne_backend.io.importazione_json._punto_da_documento(
                sorgente.documento.punto_finale
            ),
        )
    )
    return _punti(documento_effettivo)


@pytest.mark.anyio
async def test_comparatore_gold_alterato_non_modifica_input_ne_calcolo(
    database: None, amministratore_preparato: None
) -> None:
    """Due importazioni persistenti provano l'indipendenza dalle viste gold."""
    del database, amministratore_preparato
    gara_relativa = "2026/DreaMsfida"
    documento_gold = mersenne_backend.io.json.valida_documento_json(
        (_PERCORSO_DATI / f"{gara_relativa}.arricchito.json").read_bytes()
    )
    documento_alterato = documento_gold.model_copy(deep=True)
    viste_iniziali = documento_alterato.cronologia[0].viste
    if viste_iniziali is None or not viste_iniziali.classifica_squadre:
        raise AssertionError("Il gold deve avere una classifica iniziale")
    riga_alterata = viste_iniziali.classifica_squadre[0]
    punteggio_gold = riga_alterata.punteggio_totale
    riga_alterata.punteggio_totale += 1

    sorgente_originale = mersenne_backend.io.json.DocumentoJsonSorgente(
        documento_gold
    )
    sorgente_alterata = mersenne_backend.io.json.DocumentoJsonSorgente(
        documento_alterato
    )
    assert sorgente_originale.documento.model_dump(mode="json") == (
        sorgente_alterata.documento.model_dump(mode="json")
    )
    assert riga_alterata.punteggio_totale == punteggio_gold + 1

    risultato_originale: list[_PuntoVista] | None = None
    with pytest.raises(_AnnullaStatoPersistenteError):
        async with tortoise.transactions.in_transaction():
            risultato_originale = await _ricalcola_viste_dal_sorgente(
                sorgente_originale
            )
            raise _AnnullaStatoPersistenteError
    if risultato_originale is None:
        raise AssertionError("Il primo ricalcolo non è stato completato")

    risultato_alterato = await _ricalcola_viste_dal_sorgente(sorgente_alterata)
    _confronta_punti(gara_relativa, risultato_originale, risultato_alterato)
    _confronta_punti(gara_relativa, _punti(documento_gold), risultato_originale)
    with pytest.raises(AssertionError) as differenza_gold_alterato:
        _confronta_punti(
            gara_relativa, _punti(documento_alterato), risultato_alterato
        )
    messaggio_differenza = str(differenza_gold_alterato.value)
    assert "punto=" in messaggio_differenza
    assert "campo=viste.classifica_squadre[0].punteggio_totale" in (
        messaggio_differenza
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "gara_relativa,nome_gara_atteso",
    oracoli_gare_storiche.GARE_STORICHE,
    ids=[gara for gara, _ in oracoli_gare_storiche.GARE_STORICHE],
)
async def test_viste_storiche_ricalcolate_dal_sorgente(
    database: None,
    amministratore_preparato: None,
    gara_relativa: str,
    nome_gara_atteso: str,
) -> None:
    """Confronta esattamente tutte le viste ricalcolate in ogni punto."""
    del database, amministratore_preparato
    percorso = _PERCORSO_DATI / f"{gara_relativa}.arricchito.json"
    documento_gold = mersenne_backend.io.json.valida_documento_json(
        percorso.read_bytes()
    )
    assert documento_gold.formato == "mersenne"
    assert documento_gold.versione_formato == 1
    assert documento_gold.modalita == "completo"
    assert documento_gold.gara.nome == nome_gara_atteso
    assert documento_gold.cronologia
    assert documento_gold.cronologia[0].viste is not None
    assert all(
        elemento.variazioni_viste is not None
        for elemento in documento_gold.cronologia[1:]
    )
    sorgente = mersenne_backend.io.json.DocumentoJsonSorgente(documento_gold)
    viste_effettive = await _ricalcola_viste_dal_sorgente(sorgente)
    _confronta_punti(gara_relativa, _punti(documento_gold), viste_effettive)
