# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica identità persistenti e chiave canonica degli eventi."""

import asyncio
import datetime as dt
import types
import typing
import uuid

import pytest
import tortoise
import tortoise.backends.base.client
import tortoise.transactions

import mersenne_backend.dominio.punto_gara
import mersenne_backend.persistenza.assegnazione_inseritori
import mersenne_backend.persistenza.bonus_manuale
import mersenne_backend.persistenza.consegna
import mersenne_backend.persistenza.gara
import mersenne_backend.persistenza.identita
import mersenne_backend.persistenza.problema
import mersenne_backend.persistenza.scritture_protette
import mersenne_backend.persistenza.sequenza_gara
import mersenne_backend.persistenza.squadra
import mersenne_backend.persistenza.tempo
import mersenne_backend.persistenza.utente


async def elimina_partecipazione_per_stato_incoerente(gara_id: int) -> None:
    """Costruisce solo con SQL il caso negativo di partecipazione assente."""
    nome_tabella = tortoise.Tortoise.apps["modelli"][
        "PartecipazioneLocale"
    ]._meta.db_table
    await tortoise.Tortoise.get_connection("default").execute_query(
        f'DELETE FROM "{nome_tabella}" WHERE "gara_id" = {gara_id}'
    )


async def elimina_righe_coordinate_per_gara(
    nome_modello: str, gara_id: int
) -> None:
    """Costruisce via SQL uno stato incoerente per un test negativo."""
    nome_tabella = tortoise.Tortoise.apps["modelli"][
        nome_modello
    ]._meta.db_table
    await tortoise.Tortoise.get_connection("default").execute_query(
        f'DELETE FROM "{nome_tabella}" WHERE "gara_id" = {gara_id}'
    )


async def crea_esecuzione_sintetica(
    gara_id: int, generazione: int, precedente_id: uuid.UUID
) -> mersenne_backend.persistenza.identita.Esecuzione:
    """Crea una generazione soltanto per una fixture isolata."""
    token = (
        mersenne_backend.persistenza.identita._scrittura_esecuzione_autorizzata
    ).set("reset")
    try:
        return await mersenne_backend.persistenza.identita.Esecuzione.create(
            gara_id=gara_id,
            generazione=generazione,
            precedente_id=precedente_id,
        )
    finally:
        (
            mersenne_backend.persistenza.identita._scrittura_esecuzione_autorizzata
        ).reset(token)


async def salva_esecuzione_sintetica(
    esecuzione: mersenne_backend.persistenza.identita.Esecuzione,
) -> None:
    """Salva una generazione valida per una fixture isolata."""
    token = (
        mersenne_backend.persistenza.identita._scrittura_esecuzione_autorizzata
    ).set("reset")
    try:
        await esecuzione.save()
    finally:
        (
            mersenne_backend.persistenza.identita._scrittura_esecuzione_autorizzata
        ).reset(token)


async def salva_linea_sintetica(
    linea: mersenne_backend.persistenza.identita.LineaAutorita,
) -> None:
    """Salva una linea valida per una fixture isolata."""
    token = (
        mersenne_backend.persistenza.identita._scrittura_linea_autorizzata
    ).set(True)
    try:
        await linea.save()
    finally:
        (
            mersenne_backend.persistenza.identita._scrittura_linea_autorizzata
        ).reset(token)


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
    partecipazione = (
        await mersenne_backend.persistenza.identita.PartecipazioneLocale.get(
            gara_id=gara.id, installazione_id=1
        )
    )
    linea = await mersenne_backend.persistenza.identita.LineaAutorita.get(
        gara_id=gara.id, generazione=1
    )
    assert partecipazione.ruolo == (
        mersenne_backend.persistenza.identita.RuoloPartecipazione.AUTORITA
    )
    assert (
        object.__getattribute__(partecipazione, "linea_autorita_id")
        == linea.identita
    )
    with pytest.raises(RuntimeError, match="si crea con l'inizializzazione"):
        await mersenne_backend.persistenza.identita.PartecipazioneLocale.create(
            installazione_id=1,
            gara_id=gara.id,
            linea_autorita_id=linea.identita,
            ruolo=mersenne_backend.persistenza.identita.RuoloPartecipazione.AUTORITA,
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
async def test_ruolo_discendente_blocca_mutazioni_senza_consumare_sequenze(
    database: None,
) -> None:
    """Il ruolo non autorevole blocca gli ingressi prima dell'allocazione."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra sintetica"
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema sintetico", risposta_corretta=42
    )
    partecipazione = (
        await mersenne_backend.persistenza.identita.PartecipazioneLocale.get(
            gara_id=gara.id
        )
    )
    connessione = tortoise.Tortoise.get_connection("default")
    tabella = partecipazione._meta.db_table
    campo_ruolo = (
        partecipazione._meta.fields_map["ruolo"].source_field or "ruolo"
    )
    campo_identita = (
        partecipazione._meta.fields_map["identita"].source_field or "identita"
    )
    await connessione.execute_query(
        f'UPDATE "{tabella}" SET "{campo_ruolo}" = \'discendente\' '
        f"WHERE \"{campo_identita}\" = '{partecipazione.identita}'"
    )

    with pytest.raises(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata
    ):
        await mersenne_backend.persistenza.tempo.StatoGara.registra(
            gara_id=gara.id,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        )
    with pytest.raises(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata
    ):
        await mersenne_backend.persistenza.squadra.Squadra.create(
            gara_id=gara.id, num=2, nome="Altra squadra"
        )
    (
        squadra_letta,
        creata,
    ) = await mersenne_backend.persistenza.squadra.Squadra.get_or_create(
        id=squadra.id,
        defaults={"gara_id": gara.id, "num": 1, "nome": "Squadra sintetica"},
    )
    assert squadra_letta.id == squadra.id
    assert not creata
    with pytest.raises(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata
    ):
        await mersenne_backend.persistenza.squadra.Squadra.update_or_create(
            id=squadra.id, defaults={"nome": "Nome non autorizzato"}
        )
    with pytest.raises(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata
    ):
        await mersenne_backend.persistenza.problema.Problema.update_or_create(
            id=problema.id, defaults={"nome": "Nome non autorizzato"}
        )

    with pytest.raises(RuntimeError, match="non si aggiorna via QuerySet"):
        await mersenne_backend.persistenza.identita.PartecipazioneLocale.filter(
            gara_id=gara.id
        ).update(
            ruolo=(
                mersenne_backend.persistenza.identita.RuoloPartecipazione.AUTORITA
            )
        )

    altra_gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Altra gara"
    )
    await mersenne_backend.persistenza.tempo.StatoGara.registra(
        gara=altra_gara,
        tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
    )
    assert (
        await mersenne_backend.persistenza.tempo.StatoGara.filter(
            gara_id=altra_gara.id
        ).count()
        == 1
    )

    contatore = await (
        mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara.id
        )
    )
    assert contatore.ultima == 0
    assert not await mersenne_backend.persistenza.tempo.StatoGara.filter(
        gara_id=gara.id
    ).exists()


@pytest.mark.anyio
async def test_scritture_collettive_non_aggirano_i_percorsi_autorizzati(
    database: None,
) -> None:
    """I manager ORM respingono le mutazioni collettive non protette."""
    del database
    with pytest.raises(RuntimeError, match="gara non si aggiorna"):
        await mersenne_backend.persistenza.gara.Gara.all().update(nome="x")
    with pytest.raises(RuntimeError, match="gara si crea"):
        mersenne_backend.persistenza.gara.Gara.bulk_create([])
    with pytest.raises(RuntimeError, match="gara non si aggiorna"):
        mersenne_backend.persistenza.gara.Gara.bulk_update([], fields=["nome"])
    with pytest.raises(RuntimeError, match="gara si elimina"):
        mersenne_backend.persistenza.gara.Gara.all().delete()

    with pytest.raises(RuntimeError, match="problemi non si aggiornano"):
        await mersenne_backend.persistenza.problema.Problema.all().update(num=2)
    with pytest.raises(RuntimeError, match="problemi si creano"):
        mersenne_backend.persistenza.problema.Problema.bulk_create([])
    with pytest.raises(RuntimeError, match="problemi non si aggiornano"):
        mersenne_backend.persistenza.problema.Problema.bulk_update(
            [], fields=["num"]
        )

    with pytest.raises(RuntimeError, match="squadre non si aggiornano"):
        await mersenne_backend.persistenza.squadra.Squadra.all().update(num=2)
    with pytest.raises(RuntimeError, match="squadre si creano"):
        mersenne_backend.persistenza.squadra.Squadra.bulk_create([])
    with pytest.raises(RuntimeError, match="squadre non si aggiornano"):
        mersenne_backend.persistenza.squadra.Squadra.bulk_update(
            [], fields=["num"]
        )

    with pytest.raises(RuntimeError, match="partecipazione non si aggiorna"):
        await (
            mersenne_backend.persistenza.identita.PartecipazioneLocale.all().update
        )(ruolo="x")
    with pytest.raises(RuntimeError, match="partecipazione si crea"):
        mersenne_backend.persistenza.identita.PartecipazioneLocale.bulk_create(
            []
        )
    with pytest.raises(RuntimeError, match="partecipazione non si aggiorna"):
        mersenne_backend.persistenza.identita.PartecipazioneLocale.bulk_update(
            [], fields=["ruolo"]
        )


@pytest.mark.anyio
async def test_assegnazioni_inseritori_usano_un_percorso_autorizzato(
    database: None,
) -> None:
    """Le modifiche delle assegnazioni rispettano l'autorità della gara."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra sintetica"
    )
    inseritore = await mersenne_backend.persistenza.utente.Utente.create(
        id=1,
        nome_utente="inseritore sintetico",
        hash_password="hash sintetico di prova",
    )
    tecnico = await mersenne_backend.persistenza.utente.crea_account_tecnico()
    with pytest.raises(TypeError, match="transazione attiva"):
        await (
            mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
        )(
            gara,
            inseritore,
            "aggiungi",
            tortoise.Tortoise.get_connection("default"),
        )
    async with tortoise.transactions.in_transaction() as connessione:
        with pytest.raises(ValueError, match="account non è un inseritore"):
            await (
                mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
            )(gara, tecnico, "aggiungi", connessione)
        assert (
            not await gara.inseritori.filter(id=tecnico.id)
            .using_db(connessione)
            .exists()
        )
        await (
            mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
        )(gara, inseritore, "aggiungi", connessione)
        await (
            mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
        )(squadra, inseritore, "aggiungi", connessione)
        assert (
            await gara.inseritori.filter(id=inseritore.id)
            .using_db(connessione)
            .exists()
        )
        assert (
            await squadra.inseritori.filter(id=inseritore.id)
            .using_db(connessione)
            .exists()
        )
        with pytest.raises(ValueError, match="non riconosciuta"):
            await (
                mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
            )(
                gara,
                inseritore,
                typing.cast("typing.Any", "rimuovi-tutto"),
                connessione,
            )
        assert (
            await gara.inseritori.filter(id=inseritore.id)
            .using_db(connessione)
            .exists()
        )
        with pytest.raises(ValueError, match="richiede un inseritore"):
            await (
                mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
            )(gara, None, "aggiungi", connessione)
        with pytest.raises(ValueError, match="richiede un inseritore"):
            await (
                mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
            )(gara, None, "rimuovi", connessione)
        with pytest.raises(TypeError, match="non supporta inseritori"):
            await (
                mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
            )(
                typing.cast("mersenne_backend.persistenza.gara.Gara", object()),
                inseritore,
                "aggiungi",
                connessione,
            )
        squadra_non_persistita = mersenne_backend.persistenza.squadra.Squadra(
            id=999999, gara_id=gara.id, num=99, nome="Squadra sintetica"
        )
        with pytest.raises(ValueError, match="non esiste più"):
            await (
                mersenne_backend.persistenza.scritture_protette.verifica_riferimenti_risorsa_immutabili
            )(squadra_non_persistita, gara.id, uuid.uuid4(), connessione)
        squadra_altra_identita = mersenne_backend.persistenza.squadra.Squadra(
            id=squadra.id,
            gara_id=gara.id,
            num=1,
            nome="Squadra sintetica",
            identita=uuid.uuid4(),
        )
        with pytest.raises(
            ValueError, match="riferirsi alla squadra persistita"
        ):
            await (
                mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
            )(squadra_altra_identita, inseritore, "svuota", connessione)
        await (
            mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
        )(gara, inseritore, "rimuovi", connessione)
        await (
            mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
        )(squadra, None, "svuota", connessione)
        assert (
            not await gara.inseritori.filter(id=inseritore.id)
            .using_db(connessione)
            .exists()
        )
        assert (
            not await squadra.inseritori.filter(id=inseritore.id)
            .using_db(connessione)
            .exists()
        )

        await (
            mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
        )(gara, inseritore, "aggiungi", connessione)
        partecipazione = await (
            mersenne_backend.persistenza.identita.PartecipazioneLocale.get(
                gara_id=gara.id, using_db=connessione
            )
        )
        campo_ruolo = (
            partecipazione._meta.fields_map["ruolo"].source_field or "ruolo"
        )
        campo_identita = (
            partecipazione._meta.fields_map["identita"].source_field
            or "identita"
        )
        await connessione.execute_query(
            f'UPDATE "{partecipazione._meta.db_table}" '
            f"SET \"{campo_ruolo}\" = 'discendente' "
            f"WHERE \"{campo_identita}\" = '{partecipazione.identita}'"
        )
        with pytest.raises(
            mersenne_backend.persistenza.identita.ScritturaLocaleNegata
        ):
            await (
                mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
            )(gara, None, "svuota", connessione)
        assert (
            await gara.inseritori.filter(id=inseritore.id)
            .using_db(connessione)
            .exists()
        )


@pytest.mark.anyio
async def test_assegnazione_inseritore_rollback_include_la_relazione(
    database: None,
) -> None:
    """L'annullamento della transazione ripristina le assegnazioni."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    inseritore = await mersenne_backend.persistenza.utente.Utente.create(
        nome_utente="inseritore rollback sintetico",
        hash_password="hash sintetico di prova",
    )
    with pytest.raises(RuntimeError, match="annullamento sintetico"):
        async with tortoise.transactions.in_transaction() as connessione:
            await (
                mersenne_backend.persistenza.assegnazione_inseritori.modifica_assegnazione_inseritore
            )(gara, inseritore, "aggiungi", connessione)
            raise RuntimeError("annullamento sintetico")
    assert not await gara.inseritori.filter(id=inseritore.id).exists()


@pytest.mark.anyio
async def test_cancellazioni_orm_protette_e_cascata_autorizzata(
    database: None,
) -> None:
    """Le risorse si cancellano solo con la cascata autorizzata della gara."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra sintetica"
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema sintetico", risposta_corretta=42
    )
    partecipazione = (
        await mersenne_backend.persistenza.identita.PartecipazioneLocale.get(
            gara_id=gara.id
        )
    )

    with pytest.raises(RuntimeError, match="squadre si eliminano"):
        await squadra.delete()
    with pytest.raises(RuntimeError, match="squadre si eliminano"):
        mersenne_backend.persistenza.squadra.Squadra.filter(
            id=squadra.id
        ).order_by("id").delete()
    with pytest.raises(RuntimeError, match="problemi si eliminano"):
        await problema.delete()
    with pytest.raises(RuntimeError, match="problemi si eliminano"):
        mersenne_backend.persistenza.problema.Problema.filter(
            id=problema.id
        ).delete()
    with pytest.raises(RuntimeError, match="partecipazione si elimina"):
        await partecipazione.delete()
    with pytest.raises(RuntimeError, match="partecipazione si elimina"):
        mersenne_backend.persistenza.identita.PartecipazioneLocale.filter(
            gara_id=gara.id
        ).delete()

    await gara.delete()
    assert not await mersenne_backend.persistenza.squadra.Squadra.filter(
        id=squadra.id
    ).exists()
    assert not await mersenne_backend.persistenza.problema.Problema.filter(
        id=problema.id
    ).exists()
    assert not await (
        mersenne_backend.persistenza.identita.PartecipazioneLocale.filter(
            gara_id=gara.id
        ).exists()
    )


@pytest.mark.anyio
async def test_risorsa_non_cambia_gara_o_identita_dopo_la_creazione(
    database: None,
) -> None:
    """La mutazione di una risorsa non può trasferirne gara o identità."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    altra_gara = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Altra gara"
    )
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra sintetica"
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema sintetico", risposta_corretta=42
    )

    squadra.gara_id = altra_gara.id
    with pytest.raises(ValueError, match="identità e la gara di appartenenza"):
        await squadra.save()
    problema.identita = uuid.uuid4()
    with pytest.raises(ValueError, match="identità e la gara di appartenenza"):
        await problema.save()

    squadra_persistita = await mersenne_backend.persistenza.squadra.Squadra.get(
        id=squadra.id
    )
    problema_persistito = (
        await mersenne_backend.persistenza.problema.Problema.get(id=problema.id)
    )
    assert (
        typing.cast(
            "int", object.__getattribute__(squadra_persistita, "gara_id")
        )
        == gara.id
    )
    assert squadra_persistita.identita == squadra.identita
    assert (
        typing.cast(
            "int", object.__getattribute__(problema_persistito, "gara_id")
        )
        == gara.id
    )
    assert problema_persistito.identita != problema.identita


@pytest.mark.anyio
async def test_ingressi_orm_alternativi_rispettano_lautorita(
    database: None,
) -> None:
    """Le letture sono consentite, le varianti che scrivono no."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    squadra = await mersenne_backend.persistenza.squadra.Squadra.create(
        gara=gara, num=1, nome="Squadra sintetica"
    )
    problema = await mersenne_backend.persistenza.problema.Problema.create(
        gara=gara, num=1, nome="Problema sintetico", risposta_corretta=42
    )
    partecipazione = (
        await mersenne_backend.persistenza.identita.PartecipazioneLocale.get(
            gara_id=gara.id
        )
    )
    campo_ruolo = (
        partecipazione._meta.fields_map["ruolo"].source_field or "ruolo"
    )
    campo_identita = (
        partecipazione._meta.fields_map["identita"].source_field or "identita"
    )
    await tortoise.Tortoise.get_connection("default").execute_query(
        f'UPDATE "{partecipazione._meta.db_table}" '
        f"SET \"{campo_ruolo}\" = 'discendente' "
        f"WHERE \"{campo_identita}\" = '{partecipazione.identita}'"
    )

    (
        squadra_esistente,
        creata,
    ) = await mersenne_backend.persistenza.squadra.Squadra.get_or_create(
        gara_id=gara.id, num=1, defaults={"nome": "Nome non applicato"}
    )
    assert not creata
    assert squadra_esistente.id == squadra.id

    with pytest.raises(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata
    ):
        await mersenne_backend.persistenza.squadra.Squadra.get_or_create(
            gara_id=gara.id, num=2, defaults={"nome": "Creazione vietata"}
        )
    with pytest.raises(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata
    ):
        await mersenne_backend.persistenza.squadra.Squadra.update_or_create(
            gara_id=gara.id, num=1, defaults={"nome": "Aggiornamento vietato"}
        )

    squadra_persistita = await mersenne_backend.persistenza.squadra.Squadra.get(
        id=squadra.id
    )
    assert squadra_persistita.id == squadra.id

    gara.nome = "Modifica vietata"
    with pytest.raises(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata
    ):
        await gara.save()
    squadra.nome = "Modifica vietata"
    with pytest.raises(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata
    ):
        await squadra.save()
    problema.nome = "Modifica vietata"
    with pytest.raises(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata
    ):
        await problema.save()
    with pytest.raises(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata
    ):
        await gara.delete()

    contatore_prima = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara.id
        )
    ).ultima
    for (
        modello_evento
    ) in mersenne_backend.persistenza.identita.modelli_evento():
        with pytest.raises(
            mersenne_backend.persistenza.identita.ScritturaLocaleNegata
        ):
            await modello_evento.registra(gara_id=gara.id)
    contatore_dopo = (
        await mersenne_backend.persistenza.sequenza_gara.SequenzaGara.get(
            gara_id=gara.id
        )
    ).ultima
    assert contatore_dopo == contatore_prima


@pytest.mark.anyio
async def test_partecipazione_persistita_non_si_salva_di_nuovo(
    database: None,
) -> None:
    """Un record di partecipazione esistente non si modifica via save."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    partecipazione = (
        await mersenne_backend.persistenza.identita.PartecipazioneLocale.get(
            gara_id=gara.id
        )
    )
    with pytest.raises(RuntimeError, match="si crea con l'inizializzazione"):
        await partecipazione.save()

    linea = await mersenne_backend.persistenza.identita.LineaAutorita.get(
        gara_id=gara.id, generazione=1
    )
    token = (
        mersenne_backend.persistenza.identita._inizializzazione_partecipazione
    ).set(True)
    modelli = tortoise.Tortoise.apps["modelli"]
    try:
        partecipazione_non_valida = modelli["PartecipazioneLocale"](
            installazione_id=1,
            gara_id=gara.id,
            linea_autorita_id=uuid.UUID(int=0),
            ruolo=(
                mersenne_backend.persistenza.identita.RuoloPartecipazione.AUTORITA
            ),
        )
        with pytest.raises(ValueError, match="linea della gara"):
            await partecipazione_non_valida.save()
    finally:
        (
            mersenne_backend.persistenza.identita._inizializzazione_partecipazione
        ).reset(token)
    assert object.__getattribute__(linea, "gara_id") == gara.id


@pytest.mark.anyio
async def test_coordinate_autoritative_non_si_modificano_direttamente(
    database: None,
) -> None:
    """Esecuzioni e linee cambiano solo nei percorsi iniziali autorizzati."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    esecuzione = await mersenne_backend.persistenza.identita.Esecuzione.get(
        gara_id=gara.id
    )
    linea = await mersenne_backend.persistenza.identita.LineaAutorita.get(
        gara_id=gara.id
    )

    with pytest.raises(
        RuntimeError, match="soltanto durante inizializzazione o reset"
    ):
        await esecuzione.save(update_fields=["creata_il"])
    with pytest.raises(
        RuntimeError, match="soltanto durante l'inizializzazione"
    ):
        await linea.save(update_fields=["creata_il"])
    with pytest.raises(
        RuntimeError, match="soltanto durante inizializzazione o reset"
    ):
        await mersenne_backend.persistenza.identita.Esecuzione.create(
            gara=gara, generazione=2, precedente=esecuzione
        )
    with pytest.raises(
        RuntimeError, match="soltanto durante l'inizializzazione della gara"
    ):
        await mersenne_backend.persistenza.identita.LineaAutorita.create(
            gara=gara, generazione=2, precedente=linea
        )
    with pytest.raises(RuntimeError, match="esecuzione si elimina"):
        await esecuzione.delete()
    with pytest.raises(RuntimeError, match="linea si elimina"):
        await linea.delete()
    with pytest.raises(RuntimeError, match="non si aggiornano via QuerySet"):
        mersenne_backend.persistenza.identita.Esecuzione.filter(
            gara_id=gara.id
        ).update(generazione=2)
    with pytest.raises(RuntimeError, match="non si eliminano via QuerySet"):
        mersenne_backend.persistenza.identita.LineaAutorita.filter(
            gara_id=gara.id
        ).delete()

    await gara.delete()
    assert not await mersenne_backend.persistenza.identita.Esecuzione.filter(
        gara_id=gara.id
    ).exists()
    assert not await mersenne_backend.persistenza.identita.LineaAutorita.filter(
        gara_id=gara.id
    ).exists()


@pytest.mark.anyio
async def test_ingressi_rilevano_identita_persistenti_mancanti(
    database: None,
) -> None:
    """Gli ingressi rifiutano gare senza partecipazione o generazioni."""
    del database
    async with tortoise.transactions.in_transaction() as connessione:
        with pytest.raises(
            mersenne_backend.persistenza.identita.ScritturaLocaleNegata
        ):
            await (
                mersenne_backend.persistenza.identita.verifica_scrivibilita_locale
            )(999, connessione)

    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    await elimina_partecipazione_per_stato_incoerente(gara.id)
    async with tortoise.transactions.in_transaction() as connessione:
        with pytest.raises(
            mersenne_backend.persistenza.identita.ScritturaLocaleNegata
        ):
            await (
                mersenne_backend.persistenza.identita.verifica_scrivibilita_locale
            )(gara.id, connessione)

    gara_con_esecuzione = await mersenne_backend.persistenza.gara.Gara.create(
        nome="Gara senza esecuzione"
    )
    await elimina_righe_coordinate_per_gara(
        "Esecuzione", gara_con_esecuzione.id
    )
    with pytest.raises(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata
    ):
        await mersenne_backend.persistenza.tempo.StatoGara.registra(
            gara_id=gara_con_esecuzione.id,
            tipo=mersenne_backend.persistenza.tempo.TipoStatoGara.AVVIO,
        )
    with pytest.raises(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata
    ):
        await mersenne_backend.persistenza.identita.resetta_gara(
            gara_con_esecuzione.id
        )


@pytest.mark.anyio
async def test_reset_rileva_linea_persistente_mancante(database: None) -> None:
    """La ricollocazione si ferma se manca la linea della gara."""
    del database
    gara = await mersenne_backend.persistenza.gara.Gara.create(nome="Gara")
    esecuzione_precedente = (
        await mersenne_backend.persistenza.identita.Esecuzione.get(
            gara_id=gara.id, generazione=1
        )
    )
    esecuzione_nuova = await crea_esecuzione_sintetica(
        gara.id, 2, esecuzione_precedente.identita
    )
    await elimina_partecipazione_per_stato_incoerente(gara.id)
    await elimina_righe_coordinate_per_gara("LineaAutorita", gara.id)
    async with tortoise.transactions.in_transaction() as connessione:
        with pytest.raises(RuntimeError, match="linea di autorità persistita"):
            await mersenne_backend.persistenza.identita._resetta_eventi_gara(
                gara.id, esecuzione_precedente, esecuzione_nuova, connessione
            )


@pytest.mark.anyio
async def test_reset_persistente_rifiuta_gara_assente(database: None) -> None:
    """Il servizio persistente segnala una gara assente senza effetti."""
    del database
    assert not await mersenne_backend.persistenza.identita.resetta_gara(999999)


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
    await salva_esecuzione_sintetica(successiva)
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
    await salva_linea_sintetica(successiva)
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
    await salva_esecuzione_sintetica(successiva)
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
    with pytest.raises(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata
    ):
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
    await elimina_partecipazione_per_stato_incoerente(gara.id)
    await elimina_righe_coordinate_per_gara("Esecuzione", gara.id)
    await elimina_righe_coordinate_per_gara("LineaAutorita", gara.id)
    with pytest.raises(
        mersenne_backend.persistenza.identita.ScritturaLocaleNegata
    ):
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
    successiva = await crea_esecuzione_sintetica(
        gara.id, 2, precedente.identita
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
