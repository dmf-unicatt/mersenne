# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica identità persistenti e chiave canonica degli eventi."""

import asyncio
import datetime as dt
import types

import pytest
import tortoise
import tortoise.backends.base.client
import tortoise.transactions

import mersenne_backend.dominio.punto_gara
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente


@pytest.mark.anyio
async def test_inizializzazione_ripetuta_preserva_identita_persistenti(
    database: None,
) -> None:
    """L'inizializzazione ripetuta conserva installazione e generazioni."""
    del database
    gara_a = await mersenne_backend.persistenza.gara.Gara.create(nome="A")
    gara_b = await mersenne_backend.persistenza.gara.Gara.create(nome="B")
    installazione = (
        await mersenne_backend.persistenza.identita.inizializza_installazione()
    )
    await mersenne_backend.persistenza.identita.inizializza_installazione()
    ripetuta = await mersenne_backend.persistenza.identita.Installazione.get(
        id=1
    )
    assert installazione.identita == ripetuta.identita
    assert gara_a.identita != gara_b.identita
    assert (
        await mersenne_backend.persistenza.identita.Esecuzione.filter(
            gara_id=gara_a.id
        ).count()
        == 1
    )
    assert (
        await mersenne_backend.persistenza.identita.LineaAutorita.filter(
            gara_id=gara_b.id
        ).count()
        == 1
    )


@pytest.mark.anyio
async def test_inizializzazione_concorrente_condivide_identita_installazione(
    database: None,
) -> None:
    """Le chiamate concorrenti restituiscono l'unica identità persistita."""
    del database
    risultati = await asyncio.gather(
        *(
            mersenne_backend.persistenza.identita.inizializza_installazione()
            for _ in range(8)
        )
    )
    assert len({risultato.identita for risultato in risultati}) == 1
    assert (
        await mersenne_backend.persistenza.identita.Installazione.all().count()
        == 1
    )


@pytest.mark.anyio
async def test_identita_risorse_stabili_dopo_rinomina_e_rinumerazione(
    database: None,
) -> None:
    """Gli UUID nei modelli non dipendono da nome o numero."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Nome iniziale", chiave_sorteggio=1
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema iniziale", risposta_corretta=42
    )
    identita = (gara.identita, squadra.identita, problema.identita)
    gara.nome = "Gara rinominata"
    squadra.num, squadra.nome = 7, "Nome aggiornato"
    problema.num, problema.nome = 9, "Problema aggiornato"
    await gara.save(update_fields=["nome"])
    await squadra.save(update_fields=["num", "nome"])
    await problema.save(update_fields=["num", "nome"])
    assert (
        await mersenne_backend.persistenza.gara.Gara.get(id=gara.id)
    ).identita == identita[0]
    assert (
        await mersenne_backend.persistenza.squadra.Squadra.get(id=squadra.id)
    ).identita == identita[1]
    assert (
        await mersenne_backend.persistenza.problema.Problema.get(id=problema.id)
    ).identita == identita[2]
    assert len(set(identita)) == 3


@pytest.mark.anyio
async def test_creazione_gara_inizializza_identita_correlate(
    database: None,
) -> None:
    """Gara, esecuzione, linea e partecipazione nascono insieme."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    assert (
        await mersenne_backend.persistenza.identita.Installazione.all().count()
        == 1
    )
    assert await mersenne_backend.persistenza.identita.Esecuzione.filter(
        gara_id=gara.id, generazione=1
    ).exists()
    assert await mersenne_backend.persistenza.identita.LineaAutorita.filter(
        gara_id=gara.id, generazione=1
    ).exists()
    assert (
        await mersenne_backend.persistenza.identita.PartecipazioneLocale.filter(
            gara_id=gara.id
        ).count()
        == 1
    )


@pytest.mark.anyio
async def test_creazione_gara_annulla_entita_correlate_se_fallisce(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La creazione atomica non conserva la gara se manca la linea iniziale."""
    del database
    installazioni_iniziali = (
        await mersenne_backend.persistenza.identita.Installazione.all().count()
    )

    async def fallisci_creazione_linea(
        cls: type[mersenne_backend.persistenza.identita.LineaAutorita],
        **campi: object,
    ) -> mersenne_backend.persistenza.identita.LineaAutorita:
        del cls, campi
        raise RuntimeError("fallimento sintetico della linea")

    monkeypatch.setattr(
        mersenne_backend.persistenza.identita.LineaAutorita,
        "create",
        classmethod(fallisci_creazione_linea),
    )
    with pytest.raises(RuntimeError, match="fallimento sintetico"):
        await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    assert await mersenne_backend.persistenza.gara.Gara.all().count() == 0
    assert (
        await mersenne_backend.persistenza.identita.Esecuzione.all().count()
        == 0
    )
    assert (
        await mersenne_backend.persistenza.identita.Installazione.all().count()
        == installazioni_iniziali
    )


@pytest.mark.anyio
async def test_famiglie_evento_dichiarate_sui_modelli(database: None) -> None:
    """Le famiglie sono dichiarate una sola volta presso i modelli concreti."""
    del database
    modelli = mersenne_backend.persistenza.identita.modelli_evento()
    mersenne_backend.persistenza.identita.verifica_famiglie_evento()
    assert modelli
    assert all(modello.famiglia_evento for modello in modelli)
    assert len({modello.famiglia_evento for modello in modelli}) == len(modelli)
    assert mersenne_backend.persistenza.identita.Evento._meta.abstract
    assert all(not modello._meta.abstract for modello in modelli)


@pytest.mark.anyio
async def test_schema_eventi_concreti_eredita_campi_e_vincoli(
    database: None,
) -> None:
    """Ogni famiglia ha una tabella con coordinate e vincolo canonico."""
    del database
    modelli = mersenne_backend.persistenza.identita.modelli_evento()
    tabelle = {modello._meta.db_table for modello in modelli}
    assert len(tabelle) == len(modelli)
    assert not any(
        tabella.lower() in {"evento", "eventi"} for tabella in tabelle
    )
    for modello in modelli:
        assert {
            "id",
            "gara",
            "esecuzione",
            "linea_autorita",
            "sequenza",
        } <= set(modello._meta.fields_map)
        assert (
            "esecuzione",
            "linea_autorita",
            "sequenza",
        ) in modello._meta.unique_together
        assert modello._meta.fields_map["gara"].null is False
        assert modello._meta.fields_map["esecuzione"].null is False
        assert modello._meta.fields_map["linea_autorita"].null is False


@pytest.mark.anyio
async def test_evento_concreto_riceve_coordinate_canoniche_automatiche(
    database: None,
) -> None:
    """La famiglia è dichiarata dal modello e le coordinate sono assegnate."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    evento = await mersenne_backend.persistenza.tempo.StatoGara.registra(
        gara=gara, tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO
    )
    assert evento.famiglia == "stato_gara"
    assert evento.sequenza == 1
    assert await mersenne_backend.persistenza.tempo.StatoGara.get(id=evento.id)
    contatore = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara.id
        )
    )
    assert contatore.ultima == 1


@pytest.mark.anyio
async def test_sequenza_richiesta_non_puo_essere_riutilizzata(
    database: None,
) -> None:
    """Un chiamante non può scegliere una sequenza già occupata."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    await mersenne_backend.persistenza.tempo.StatoGara.registra(
        gara=gara, tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO
    )
    with pytest.raises(ValueError, match="tempi o coordinate autorevoli"):
        await mersenne_backend.persistenza.tempo.StatoGara.registra(
            gara=gara,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
            sequenza=1,
        )
    assert await mersenne_backend.persistenza.tempo.StatoGara.all().count() == 1
    contatore = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara.id
        )
    )
    assert contatore.ultima == 1


@pytest.mark.anyio
async def test_errore_payload_annulla_anche_allocazione(database: None) -> None:
    """Un payload invalido non consuma la prossima sequenza."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    with pytest.raises(ValueError, match="non nullable field"):
        await mersenne_backend.persistenza.tempo.StatoGara.registra(
            gara=gara, tipo=None
        )
    contatore = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara.id
        )
    )
    assert contatore.ultima == 0
    evento = await mersenne_backend.persistenza.tempo.StatoGara.registra(
        gara=gara, tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO
    )
    assert evento.sequenza == 1


@pytest.mark.anyio
async def test_importazione_evento_non_accetta_coordinate_esplicite(
    database: None,
) -> None:
    """L'importazione non può assegnare coordinate canoniche manualmente."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    altra_gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Altra"
    )
    linea_altra = await mersenne_backend.persistenza.identita.LineaAutorita.get(
        gara_id=altra_gara.id
    )
    with pytest.raises(ValueError, match="coordinate canoniche"):
        await mersenne_backend.persistenza.tempo.StatoGara.crea_importato(
            gara=gara,
            linea_autorita=linea_altra,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
            avvenuto_il=dt.datetime.now(dt.UTC),
            sequenza=1,
        )


@pytest.mark.anyio
async def test_salvataggio_diretto_evento_non_crea_record(
    database: None,
) -> None:
    """Le famiglie evento si persistono attraverso l'ingresso atomico create."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    evento = mersenne_backend.persistenza.tempo.StatoGara(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC),
        sequenza=1,
    )
    with pytest.raises(RuntimeError, match="si creano con registra"):
        await evento.save()
    assert await mersenne_backend.persistenza.tempo.StatoGara.all().count() == 0


@pytest.mark.anyio
async def test_generazioni_esecuzione_validano_predecessore_e_gara(
    database: None,
) -> None:
    """Le esecuzioni consecutive hanno un predecessore della stessa gara."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    altra_gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Altra"
    )
    precedente = await mersenne_backend.persistenza.identita.Esecuzione.get(
        gara_id=gara.id
    )
    precedente_altra = (
        await mersenne_backend.persistenza.identita.Esecuzione.get(
            gara_id=altra_gara.id
        )
    )
    with pytest.raises(ValueError, match="prima esecuzione"):
        await mersenne_backend.persistenza.identita.Esecuzione(
            gara=gara, generazione=1, precedente=precedente
        ).save()
    with pytest.raises(ValueError, match="deve avere un predecessore"):
        await mersenne_backend.persistenza.identita.Esecuzione(
            gara=gara, generazione=2
        ).save()
    with pytest.raises(ValueError, match="altra gara"):
        await mersenne_backend.persistenza.identita.Esecuzione(
            gara=gara, generazione=2, precedente=precedente_altra
        ).save()
    with pytest.raises(ValueError, match="altra gara"):
        await mersenne_backend.persistenza.identita.Esecuzione(
            gara=gara, generazione=3, precedente=precedente
        ).save()
    successiva = mersenne_backend.persistenza.identita.Esecuzione(
        gara=gara, generazione=2, precedente=precedente
    )
    await successiva.save()
    assert (
        await mersenne_backend.persistenza.identita.Esecuzione.filter(
            gara_id=gara.id
        ).count()
        == 2
    )


@pytest.mark.anyio
async def test_generazioni_linea_validano_predecessore_e_gara(
    database: None,
) -> None:
    """Le linee successive hanno un predecessore della stessa gara."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    altra_gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Altra"
    )
    precedente = await mersenne_backend.persistenza.identita.LineaAutorita.get(
        gara_id=gara.id
    )
    precedente_altra = (
        await mersenne_backend.persistenza.identita.LineaAutorita.get(
            gara_id=altra_gara.id
        )
    )
    with pytest.raises(ValueError, match="prima linea"):
        await mersenne_backend.persistenza.identita.LineaAutorita(
            gara=gara, generazione=1, precedente=precedente
        ).save()
    with pytest.raises(ValueError, match="deve avere un predecessore"):
        await mersenne_backend.persistenza.identita.LineaAutorita(
            gara=gara, generazione=2
        ).save()
    with pytest.raises(ValueError, match="altra gara"):
        await mersenne_backend.persistenza.identita.LineaAutorita(
            gara=gara, generazione=2, precedente=precedente_altra
        ).save()
    with pytest.raises(ValueError, match="altra gara"):
        await mersenne_backend.persistenza.identita.LineaAutorita(
            gara=gara, generazione=3, precedente=precedente
        ).save()
    successiva = mersenne_backend.persistenza.identita.LineaAutorita(
        gara=gara, generazione=2, precedente=precedente
    )
    await successiva.save()
    assert (
        await mersenne_backend.persistenza.identita.LineaAutorita.filter(
            gara_id=gara.id
        ).count()
        == 2
    )


@pytest.mark.anyio
async def test_evento_rifiuta_famiglie_non_dichiarate_e_coordinate_immutabili(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Famiglia, politica reset e coordinate persistenti sono vincolate."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    altra_gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Altra"
    )
    evento = mersenne_backend.persistenza.tempo.StatoGara(
        gara=gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        avvenuto_il=dt.datetime.now(dt.UTC),
    )
    with monkeypatch.context() as contesto:
        contesto.setattr(
            mersenne_backend.persistenza.tempo.StatoGara, "famiglia_evento", ""
        )
        with pytest.raises(RuntimeError, match="famiglia dell'evento"):
            await evento.save()
    with monkeypatch.context() as contesto:
        contesto.setattr(
            mersenne_backend.persistenza.tempo.StatoGara,
            "conserva_al_reset",
            None,
        )
        with pytest.raises(RuntimeError, match="politica di reset"):
            await evento.save()
    assert (
        evento.famiglia
        == mersenne_backend.persistenza.tempo.StatoGara.famiglia_evento
    )

    evento_persistito = await (
        mersenne_backend.persistenza.tempo.StatoGara.registra(
            gara=gara,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        )
    )
    with pytest.raises(RuntimeError, match="non si ricrea con force_create"):
        await evento_persistito.save(force_create=True)
    evento_persistito.avvenuto_il += dt.timedelta(seconds=1)
    with pytest.raises(ValueError, match="immutabili fuori dal reset"):
        await evento_persistito.save(update_fields=["avvenuto_il"])
    evento_persistito.avvenuto_il -= dt.timedelta(seconds=1)
    evento_persistito.sequenza = 0
    with pytest.raises(
        ValueError, match="sequenza dell'evento deve essere positiva"
    ):
        await evento_persistito.save()
    evento_persistito.sequenza = 1
    altra_linea = await mersenne_backend.persistenza.identita.LineaAutorita.get(
        gara_id=altra_gara.id
    )
    evento_persistito.linea_autorita_id = altra_linea.identita
    with pytest.raises(ValueError, match="stessa gara delle coordinate"):
        await evento_persistito.save()
    successiva = mersenne_backend.persistenza.identita.Esecuzione(
        gara=gara,
        generazione=2,
        precedente=await mersenne_backend.persistenza.identita.Esecuzione.get(
            gara_id=gara.id
        ),
    )
    await successiva.save()
    evento_persistito.linea_autorita_id = (
        await mersenne_backend.persistenza.identita.LineaAutorita.get(
            gara_id=gara.id
        )
    ).identita
    evento_persistito.esecuzione_id = successiva.identita
    with pytest.raises(ValueError, match="immutabili"):
        await evento_persistito.save()


@pytest.mark.anyio
async def test_evento_rifiuta_coordinate_di_creazione_non_autorizzate(
    database: None,
) -> None:
    """Solo l'allocatore può assegnare le coordinate dell'evento."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    with pytest.raises(RuntimeError, match="esclusivamente con registra"):
        await mersenne_backend.persistenza.tempo.StatoGara.create(
            gara=gara,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
            avvenuto_il=dt.datetime.now(dt.UTC),
            sequenza=0,
        )
    with pytest.raises(RuntimeError, match="esclusivamente con registra"):
        await mersenne_backend.persistenza.tempo.StatoGara.create(
            gara=gara,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
            avvenuto_il=dt.datetime.now(dt.UTC),
            famiglia="stato_gara",
        )
    with pytest.raises(RuntimeError, match="esclusivamente con registra"):
        await mersenne_backend.persistenza.tempo.StatoGara.create(
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
            avvenuto_il=dt.datetime.now(dt.UTC),
        )
    with pytest.raises(RuntimeError, match="esclusivamente con registra"):
        await mersenne_backend.persistenza.tempo.StatoGara.create(
            gara=gara,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.TERMINE,
            avvenuto_il=dt.datetime.now(dt.UTC),
        )


@pytest.mark.anyio
async def test_ingressi_orm_evento_non_autorizzati(database: None) -> None:
    """Le scritture ORM alternative non aggirano la registrazione."""
    del database
    query_evento = mersenne_backend.persistenza.identita._QuerySetEvento(
        mersenne_backend.persistenza.tempo.StatoGara
    )
    with pytest.raises(RuntimeError, match="solo con percorsi autorizzati"):
        query_evento.update(sequenza=3)
    with pytest.raises(RuntimeError, match="esclusivamente con registra"):
        query_evento.bulk_create([])
    with pytest.raises(RuntimeError, match="solo con percorsi autorizzati"):
        query_evento.bulk_update([], fields=["sequenza"])
    with pytest.raises(RuntimeError, match="esclusivamente mediante reset"):
        query_evento.delete()

    with pytest.raises(RuntimeError, match="esclusivamente con registra"):
        await mersenne_backend.persistenza.tempo.StatoGara.get_or_create(
            gara_id=1
        )
    with pytest.raises(RuntimeError, match="esclusivamente con registra"):
        await mersenne_backend.persistenza.tempo.StatoGara.update_or_create(
            gara_id=1
        )
    with pytest.raises(RuntimeError, match="esclusivamente con registra"):
        mersenne_backend.persistenza.tempo.StatoGara.bulk_create([])
    with pytest.raises(RuntimeError, match="solo con percorsi autorizzati"):
        mersenne_backend.persistenza.tempo.StatoGara.bulk_update(
            [], fields=["sequenza"]
        )
    evento = mersenne_backend.persistenza.tempo.StatoGara()
    with pytest.raises(RuntimeError, match="esclusivamente mediante reset"):
        await evento.delete()
    with pytest.raises(ValueError, match="coordinate autorevoli"):
        await (
            mersenne_backend.persistenza.consegna.RevisioneConsegna.registra
        )(gara_id=1, sequenza=1)
    with pytest.raises(ValueError, match="coordinate autorevoli"):
        await mersenne_backend.persistenza.tempo.StatoGara.registra(
            gara_id=1, sequenza=1
        )


@pytest.mark.anyio
@pytest.mark.anyio
async def test_creazione_evento_verifica_input_e_gara(database: None) -> None:
    """La creazione comune rifiuta input incompleti prima della persistenza."""
    del database
    con_evento = {"avvenuto_il": dt.datetime.now(dt.UTC)}
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    with pytest.raises(ValueError, match=r"sequenza.*non è valida"):
        await mersenne_backend.persistenza.identita._crea_evento(
            mersenne_backend.persistenza.tempo.StatoGara,
            None,
            0,
            con_evento,
            "importazione",
        )
    with pytest.raises(ValueError, match="deve conservare avvenuto_il"):
        await mersenne_backend.persistenza.identita._crea_evento(
            mersenne_backend.persistenza.tempo.StatoGara,
            None,
            1,
            {},
            "importazione",
        )
    with pytest.raises(TypeError, match="avvenuto_il deve essere un datetime"):
        await mersenne_backend.persistenza.identita._crea_evento(
            mersenne_backend.persistenza.tempo.StatoGara,
            None,
            1,
            {"gara_id": gara.id, "avvenuto_il": "tempo non valido"},
            "importazione",
        )
    with pytest.raises(ValueError, match="assegnato dall'orologio"):
        await mersenne_backend.persistenza.identita._crea_evento(
            mersenne_backend.persistenza.tempo.StatoGara,
            None,
            None,
            con_evento,
            "ordinaria",
        )
    with pytest.raises(ValueError, match="riferirsi a una gara"):
        await mersenne_backend.persistenza.identita._crea_evento(
            mersenne_backend.persistenza.tempo.StatoGara,
            None,
            None,
            {},
            "ordinaria",
        )
    with pytest.raises(ValueError, match="gara dell'evento non esiste"):
        await mersenne_backend.persistenza.identita._crea_evento(
            mersenne_backend.persistenza.tempo.StatoGara,
            None,
            None,
            {"gara_id": 987654},
            "ordinaria",
        )


def test_timestamp_importato_richiede_fuso_e_normalizza_in_utc() -> None:
    """Preserva gli istanti consapevoli e rifiuta timestamp ambigui."""
    base = dt.datetime(2032, 4, 5, 6, 7, 8, tzinfo=dt.UTC)
    con_offset = base.astimezone(dt.timezone(dt.timedelta(hours=5, minutes=30)))
    assert (
        mersenne_backend.persistenza.identita._normalizza_avvenuto_il_importato(
            con_offset
        )
        == base
    )
    assert (
        mersenne_backend.persistenza.identita._normalizza_avvenuto_il_importato(
            base
        )
        == base
    )
    with pytest.raises(ValueError, match="includere un fuso orario"):
        mersenne_backend.persistenza.identita._normalizza_avvenuto_il_importato(
            base.replace(tzinfo=None)
        )
    with pytest.raises(TypeError, match="deve essere un datetime"):
        mersenne_backend.persistenza.identita._normalizza_avvenuto_il_importato(
            "istante"
        )


@pytest.mark.anyio
async def test_evento_temporizzato_richiede_avvio_gara(database: None) -> None:
    """Un evento temporizzato senza avvio non consuma la sequenza."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    with pytest.raises(ValueError, match="richiede una gara iniziata"):
        await mersenne_backend.persistenza.identita._crea_evento(
            mersenne_backend.persistenza.consegna.Consegna,
            None,
            None,
            {"gara_id": gara.id},
            "ordinaria",
        )
    assert (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara.id
        )
    ).ultima == 0


@pytest.mark.anyio
async def test_reset_elimina_eventi_non_conservati(database: None) -> None:
    """Il reset elimina gli eventi con politica non conservativa."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    evento = await mersenne_backend.persistenza.tempo.StatoGara.registra(
        gara=gara, tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO
    )
    assert evento.conserva_al_reset is False
    assert await mersenne_backend.persistenza.identita.resetta_gara(gara.id)
    assert not await type(evento).filter(id=evento.id).exists()


@pytest.mark.anyio
async def test_evento_segnala_identita_iniziali_assenti(database: None) -> None:
    """Una gara senza coordinate iniziali non può acquisire eventi."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    await mersenne_backend.persistenza.identita.Esecuzione.filter(
        gara_id=gara.id
    ).delete()
    await mersenne_backend.persistenza.identita.LineaAutorita.filter(
        gara_id=gara.id
    ).delete()
    with pytest.raises(RuntimeError, match="non ha un'esecuzione"):
        await mersenne_backend.persistenza.tempo.StatoGara.registra(
            gara=gara,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        )


@pytest.mark.anyio
async def test_reset_verifica_appartenenza_e_predecessore_delle_esecuzioni(
    database: None,
) -> None:
    """Il reset rifiuta coordinate di esecuzione incoerenti."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    precedente = await mersenne_backend.persistenza.identita.Esecuzione.get(
        gara_id=gara.id
    )
    successiva = await mersenne_backend.persistenza.identita.Esecuzione.create(
        gara=gara, generazione=2, precedente=precedente
    )
    connessione = precedente._choose_db(True)
    async with tortoise.transactions.in_transaction(
        connessione.connection_name
    ) as transazione:
        with pytest.raises(ValueError, match="appartenere alla gara"):
            await mersenne_backend.persistenza.identita._resetta_eventi_gara(
                gara.id + 1, precedente, successiva, transazione
            )
        successiva.generazione += 1
        with pytest.raises(ValueError, match="non segue quella precedente"):
            await mersenne_backend.persistenza.identita._resetta_eventi_gara(
                gara.id, precedente, successiva, transazione
            )


@pytest.mark.anyio
async def test_verifica_famiglie_rileva_integrazioni_mancanti_e_collisioni(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Una famiglia incompleta o duplicata interrompe il bootstrap ORM."""
    del database
    app = tortoise.Tortoise.apps["modelli"]
    modello_strutturale = type(
        "EventoStrutturaleNonIntegrato",
        (),
        {
            "_meta": types.SimpleNamespace(
                fields_map={"gara_id": object(), "avvenuto_il": object()}
            )
        },
    )
    with monkeypatch.context() as contesto:
        contesto.setitem(
            app, "EventoStrutturaleNonIntegrato", modello_strutturale
        )
        with pytest.raises(
            RuntimeError, match="coordinate evento non integrati"
        ):
            mersenne_backend.persistenza.identita.verifica_famiglie_evento()

    modello_dichiarativo = type(
        "FamigliaDichiarataNonIntegrata",
        (),
        {"famiglia_evento": "famiglia_sintetica"},
    )
    with monkeypatch.context() as contesto:
        contesto.setitem(
            app, "FamigliaDichiarataNonIntegrata", modello_dichiarativo
        )
        with pytest.raises(RuntimeError, match="Famiglie evento non integrate"):
            mersenne_backend.persistenza.identita.verifica_famiglie_evento()

    with monkeypatch.context() as contesto:
        contesto.setattr(
            mersenne_backend.persistenza.tempo.StatoGara,
            "conserva_al_reset",
            None,
        )
        with pytest.raises(RuntimeError, match="politica di reset"):
            mersenne_backend.persistenza.identita.verifica_famiglie_evento()

    altro = next(
        modello
        for modello in mersenne_backend.persistenza.identita.modelli_evento()
        if modello is not mersenne_backend.persistenza.tempo.StatoGara
    )
    with monkeypatch.context() as contesto:
        contesto.setattr(
            mersenne_backend.persistenza.tempo.StatoGara,
            "famiglia_evento",
            altro.famiglia_evento,
        )
        with pytest.raises(RuntimeError, match="famiglie persistenti"):
            mersenne_backend.persistenza.identita.verifica_famiglie_evento()

    assert mersenne_backend.persistenza.identita.famiglie_evento_per_reset(
        conserva=True
    )
    assert mersenne_backend.persistenza.identita.famiglie_evento_per_reset(
        conserva=False
    )


@pytest.mark.anyio
async def test_contatore_assente_non_viene_ricreato_implicitamente(
    database: None,
) -> None:
    """L'assenza del contatore è un'incoerenza esplicita, non un fallback."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    with pytest.raises(RuntimeError, match="non si elimina direttamente"):
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.filter(
            gara_id=gara.id
        ).delete()


@pytest.mark.anyio
async def test_contatore_rifiuta_scrittura_diretta_e_reset_senza_record(
    database: None,
) -> None:
    """Il contatore resta protetto anche fuori dai percorsi transazionali."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    contatore = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara.id
        )
    )
    with pytest.raises(
        RuntimeError, match="gestito esclusivamente dai percorsi interni"
    ):
        await contatore.save()
    with pytest.raises(RuntimeError, match="non si elimina direttamente"):
        await contatore.delete()


@pytest.mark.anyio
async def test_contatore_rifiuta_creazioni_e_mutazioni_esterne(
    database: None,
) -> None:
    """I metodi ORM collettivi non possono aggirare l'allocatore."""
    del database
    with pytest.raises(RuntimeError, match="si inizializza insieme alla gara"):
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.create(
            gara_id=1
        )
    with pytest.raises(RuntimeError, match="si inizializza insieme alla gara"):
        await (
            mersenne_backend.persistenza.sequenza_gara.SequenzaGara
        ).get_or_create(gara_id=1)
    with pytest.raises(RuntimeError, match="percorsi interni"):
        await (
            mersenne_backend.persistenza.sequenza_gara.SequenzaGara
        ).update_or_create(gara_id=1)
    with pytest.raises(RuntimeError, match="si inizializza insieme alla gara"):
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.bulk_create([])
    with pytest.raises(RuntimeError, match="percorsi interni"):
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.bulk_update(
            [], fields=["ultima"]
        )
    query = mersenne_backend.persistenza.sequenza_gara.SequenzaGara.filter(
        gara_id=1
    )
    with pytest.raises(RuntimeError, match="percorsi interni"):
        query.update(ultima=1)
    with pytest.raises(RuntimeError, match="si inizializza insieme alla gara"):
        query.bulk_create([])
    with pytest.raises(RuntimeError, match="percorsi interni"):
        query.bulk_update([], fields=["ultima"])


@pytest.mark.anyio
async def test_allocatore_e_azzeramento_rifiutano_contatore_assente(
    database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """I percorsi interni segnalano un contatore mancante senza ricrearlo."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")

    class QueryContatoreAssente:
        def using_db(
            self, connessione: tortoise.backends.base.client.BaseDBAsyncClient
        ) -> QueryContatoreAssente:
            del connessione
            return self

        async def get_or_none(self, **filtri: object) -> None:
            del filtri
            return None

    monkeypatch.setattr(
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara,
        "select_for_update",
        QueryContatoreAssente,
    )
    connessione = mersenne_backend.persistenza.gara.Gara._choose_db(True)
    with pytest.raises(RuntimeError, match=r"contatore.*assente"):
        await mersenne_backend.persistenza.sequenza_gara._assegna_prossima(
            gara.id, connessione
        )
    with pytest.raises(RuntimeError, match=r"contatore.*assente"):
        await mersenne_backend.persistenza.sequenza_gara._azzera_per_reset(
            gara.id, connessione
        )
