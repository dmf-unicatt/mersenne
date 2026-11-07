# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica la configurazione del dominio della gara."""

import datetime as dt

import pytest

import mersenne_backend.dominio.gara
import mersenne_backend.dominio.punteggio


def test_revisione_configurazione_indica_i_campi_modificati() -> None:
    """La revisione conserva i campi esplicitamente modificati."""
    revisione = mersenne_backend.dominio.gara.RevisioneGara(
        id=3,
        sequenza=8,
        revisione_precedente_id=2,
        campi_modificati=(
            "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette",
        ),
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=None,
    )

    assert revisione.campi_modificati == (
        "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette",
    )
    assert (
        revisione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
        is None
    )


def test_revisione_configurazione_rifiuta_campo_non_supportato() -> None:
    """Un campo sconosciuto non può entrare nella cronologia."""
    with pytest.raises(ValueError, match="non supportati"):
        mersenne_backend.dominio.gara.RevisioneGara(
            id=3,
            sequenza=8,
            revisione_precedente_id=None,
            campi_modificati=("campo_inesistente",),
        )


def test_revisione_configurazione_rifiuta_assenza_di_campi() -> None:
    """Una revisione senza campi non rappresenta una modifica."""
    with pytest.raises(ValueError, match="almeno un campo"):
        mersenne_backend.dominio.gara.RevisioneGara(
            id=3, sequenza=8, revisione_precedente_id=None, campi_modificati=()
        )


def test_revisioni_gara_accumulano_modifiche_sullo_stesso_parametro() -> None:
    """La revisione più recente dello stesso parametro prevale nella catena."""
    configurazione = mersenne_backend.dominio.gara.Gara()
    revisioni = (
        mersenne_backend.dominio.gara.RevisioneGara(
            id=2,
            sequenza=20,
            revisione_precedente_id=1,
            campi_modificati=(
                "blocco_incremento_punti_problema_dopo_soluzioni_corrette",
            ),
            blocco_incremento_punti_problema_dopo_soluzioni_corrette=None,
        ),
        mersenne_backend.dominio.gara.RevisioneGara(
            id=1,
            sequenza=10,
            revisione_precedente_id=None,
            campi_modificati=(
                "blocco_incremento_punti_problema_dopo_soluzioni_corrette",
            ),
            blocco_incremento_punti_problema_dopo_soluzioni_corrette=3,
        ),
    )

    risultato = mersenne_backend.dominio.gara.proietta_gara(
        configurazione, revisioni
    )

    assert (
        risultato.blocco_incremento_punti_problema_dopo_soluzioni_corrette
        is None
    )


def test_revisioni_gara_accumulano_modifiche_su_parametri_diversi() -> None:
    """Una revisione successiva conserva i campi modificati in precedenza."""
    configurazione = mersenne_backend.dominio.gara.Gara()
    revisioni = (
        mersenne_backend.dominio.gara.RevisioneGara(
            id=1,
            sequenza=10,
            revisione_precedente_id=None,
            campi_modificati=(
                "blocco_incremento_punti_problema_dopo_soluzioni_corrette",
            ),
            blocco_incremento_punti_problema_dopo_soluzioni_corrette=3,
        ),
        mersenne_backend.dominio.gara.RevisioneGara(
            id=2,
            sequenza=20,
            revisione_precedente_id=1,
            campi_modificati=("moltiplicatore_jolly",),
            moltiplicatore_jolly=3,
        ),
    )

    risultato = mersenne_backend.dominio.gara.proietta_gara(
        configurazione, revisioni
    )

    assert (
        risultato.blocco_incremento_punti_problema_dopo_soluzioni_corrette == 3
    )
    assert risultato.moltiplicatore_jolly == 3


def test_revisione_gara_non_collegabile_fallisce() -> None:
    """Una revisione non collegabile fallisce esplicitamente."""
    configurazione = mersenne_backend.dominio.gara.Gara()
    revisione = mersenne_backend.dominio.gara.RevisioneGara(
        id=2,
        sequenza=2,
        revisione_precedente_id=99,
        campi_modificati=("moltiplicatore_jolly",),
        moltiplicatore_jolly=3,
    )
    revisione_precedente = mersenne_backend.dominio.gara.RevisioneGara(
        id=1,
        sequenza=1,
        revisione_precedente_id=None,
        campi_modificati=("moltiplicatore_jolly",),
        moltiplicatore_jolly=2,
    )
    with pytest.raises(ValueError, match="catena"):
        mersenne_backend.dominio.gara.proietta_gara(configurazione, [revisione])
    with pytest.raises(ValueError, match="catena"):
        mersenne_backend.dominio.gara.proietta_gara(
            configurazione, [revisione_precedente, revisione]
        )


def test_proiezione_configurazione_revisiona_intervallo_e_incremento() -> None:
    """La revisione aggiorna periodo e punti di ogni evento temporale."""
    configurazione = mersenne_backend.dominio.gara.Gara()
    revisione = mersenne_backend.dominio.gara.RevisioneGara(
        id=1,
        sequenza=10,
        revisione_precedente_id=None,
        campi_modificati=(
            "intervallo_incremento_punti_problema_secondi",
            "incremento_punti_problema_per_intervallo",
        ),
        intervallo_incremento_punti_problema_secondi=11,
        incremento_punti_problema_per_intervallo=3,
    )

    risultato = mersenne_backend.dominio.gara.proietta_gara(
        configurazione, (revisione,)
    )

    assert (
        mersenne_backend.dominio.punteggio.calcola_incremento_temporale_problema(
            configurazione, dt.timedelta(seconds=33)
        )
        == 0
    )
    assert risultato.intervallo_incremento_punti_problema_secondi == 11
    assert risultato.incremento_punti_problema_per_intervallo == 3
    assert (
        mersenne_backend.dominio.punteggio.calcola_incremento_temporale_problema(
            risultato, dt.timedelta(seconds=33)
        )
        == 9
    )


def test_configurazione_predefinita_della_disfida() -> None:
    """La configurazione predefinita riflette il regolamento della Disfida."""
    configurazione = mersenne_backend.dominio.gara.Gara()

    assert configurazione.durata_secondi == 7200
    assert configurazione.durata_crescita_secondi == 6000
    assert configurazione.intervallo_incremento_punti_problema_secondi == 60
    assert configurazione.incremento_punti_problema_per_intervallo == 1
    assert (
        configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette
        == 2
    )
    assert (
        configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
        == 1
    )
    assert (
        configurazione.max_risposte_errate_per_squadra_per_incremento_punti_problema
        == 1
    )
    assert configurazione.criteri_spareggio == (
        "punteggio_jolly",
        "punteggi_problemi",
    )


def test_configurazione_rifiuta_criterio_di_spareggio_non_supportato() -> None:
    """Un criterio sconosciuto non può entrare nella configurazione."""
    with pytest.raises(ValueError, match="Criterio di spareggio"):
        mersenne_backend.dominio.gara.Gara(
            criteri_spareggio=("criterio_sconosciuto",)
        )


def test_criteri_spareggio_usano_il_default_se_assenti() -> None:
    """Un'assenza esplicita dei criteri usa il default della gara."""
    configurazione = mersenne_backend.dominio.gara.Gara(criteri_spareggio=None)

    assert configurazione.criteri_spareggio == (
        "punteggio_jolly",
        "punteggi_problemi",
    )


def test_configurazione_rifiuta_il_sorteggio_esplicito() -> None:
    """Il sorteggio finale non è un parametro configurabile."""
    with pytest.raises(ValueError, match="Criterio di spareggio"):
        mersenne_backend.dominio.gara.Gara(criteri_spareggio=("sorteggio",))


def test_configurazione_rifiuta_criteri_di_spareggio_ripetuti() -> None:
    """Ogni criterio di spareggio può comparire una sola volta."""
    with pytest.raises(ValueError, match="non possono ripetersi"):
        mersenne_backend.dominio.gara.Gara(
            criteri_spareggio=("numero_squadra", "numero_squadra")
        )


def test_configurazione_puo_cambiare() -> None:
    """I parametri possono essere modificati in casi eccezionali."""
    configurazione = mersenne_backend.dominio.gara.Gara()

    configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette = 3

    assert (
        configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette
        == 3
    )


def test_configurazione_ammette_blocco_temporale_illimitato() -> None:
    """Entrambe le derive possono non avere un limite."""
    configurazione = mersenne_backend.dominio.gara.Gara(
        blocco_incremento_punti_problema_dopo_soluzioni_corrette=None,
        blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=None,
    )

    assert (
        configurazione.blocco_incremento_punti_problema_dopo_soluzioni_corrette
        is None
    )
    assert (
        configurazione.blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette
        is None
    )


def test_configurazione_ammette_punti_iniziali_squadra() -> None:
    """La configurazione può fissare i punti iniziali della squadra."""
    configurazione = mersenne_backend.dominio.gara.Gara(
        punti_iniziali_squadra=19
    )

    assert configurazione.punti_iniziali_squadra == 19


def test_configurazione_rifiuta_valori_non_validi() -> None:
    """I parametri incompatibili con il dominio vengono rifiutati."""
    with pytest.raises(ValueError):
        mersenne_backend.dominio.gara.Gara(durata_secondi=-1)
    with pytest.raises(ValueError):
        mersenne_backend.dominio.gara.Gara(durata_crescita_secondi=7201)
    with pytest.raises(ValueError):
        mersenne_backend.dominio.gara.Gara(
            intervallo_incremento_punti_problema_secondi=0
        )
    with pytest.raises(ValueError):
        mersenne_backend.dominio.gara.Gara(
            blocco_incremento_punti_problema_dopo_soluzioni_corrette=0
        )
    with pytest.raises(ValueError):
        mersenne_backend.dominio.gara.Gara(moltiplicatore_jolly=0)
    with pytest.raises(ValueError):
        mersenne_backend.dominio.gara.Gara(punti_iniziali_squadra=-1)
    with pytest.raises(ValueError):
        mersenne_backend.dominio.gara.Gara(
            max_risposte_errate_per_squadra_per_incremento_punti_problema=-1
        )
    with pytest.raises(ValueError):
        mersenne_backend.dominio.gara.Gara(
            criterio_assegnazione_premi="criterio_inesistente"
        )
    with pytest.raises(ValueError):
        mersenne_backend.dominio.gara.Gara(
            bonus_punti_per_ordine_risposte_corrette=(-1,)
        )
    with pytest.raises(ValueError):
        mersenne_backend.dominio.gara.Gara(
            bonus_punti_per_soluzione_completa=(-1,)
        )


def test_configurazione_rifiuta_blocco_incremento_per_errore_negativo() -> None:
    """Il blocco dell'incremento per errore non può essere negativo."""
    with pytest.raises(ValueError, match="blocco dell'incremento per errore"):
        mersenne_backend.dominio.gara.Gara(
            blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette=-1
        )
