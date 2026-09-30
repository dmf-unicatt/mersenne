---
name: mersenne-backend
description: Sviluppa il backend FastAPI minimale per una gara matematica a squadre, mantenendo separati dominio, persistenza asincrona e API.
---

<!-- SPDX-License-Identifier: MIT -->

# Backend Mersenne

Questa skill guida l'evoluzione incrementale del backend per gare matematiche a
squadre. Il progetto deve rimanere piccolo, leggibile e privo di dipendenze
esterne non necessarie.

## Principi

- Procedere per incrementi piccoli e correlati: ogni modifica deve lasciare
  l'applicazione avviabile e verificabile.
- Concentrarsi prima sul backend; non introdurre un frontend complesso o un
  template full-stack.
- Usare codice e commenti in italiano.
- Rispettare lo stile degli import: import assoluti nel pacchetto, niente
  import relativi, niente `from ... import ...` salvo per costruire l'API
  pubblica in `__init__.py`, e niente alias non convenzionali.
- Preferire un gestore di database completamente asincrono. Incapsulare la
  persistenza in un modulo piccolo, così le operazioni di gara che richiedono
  coerenza possono essere gestite con transazioni esplicite.
- Non introdurre autenticazione, cache, replica, code o interfacce real-time
  prima che una funzionalità concreta le renda necessarie.

## Dominio da preservare

Il sistema deve poter rappresentare gare, problemi, squadre, partecipanti,
scelta del jolly e consegne. Una consegna deve conservare l'istante registrato
dal server, la risposta dichiarata, l'esito e i dati necessari a ricostruire il
punteggio.

Il calcolo del punteggio deve essere deterministico e ricostruibile dalle
consegne registrate. Deve tenere conto di: crescita temporale del valore,
penalità per risposte errate, bonus per l'ordine delle risposte corrette,
raddoppio del jolly, punteggio iniziale, superbonus e criteri di spareggio.
Le differenze tra regolamenti devono essere modellate come configurazione della
gara, non nascoste in costanti globali.

## Metodo di lavoro

1. Prima leggere il codice esistente e i regolamenti pertinenti.
2. Scegliere una sola fetta verticale piccola.
3. Scrivere test essenziali prima o insieme al codice.
4. Verificare import, formattazione, test e avvio dell'applicazione.
5. Riassumere chiaramente ciò che è cambiato prima di passare alla fetta
   successiva.
