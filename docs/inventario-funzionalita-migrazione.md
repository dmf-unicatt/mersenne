<!-- SPDX-License-Identifier: MIT -->

# Inventario delle funzionalità e stato della migrazione

## Scopo e criterio di lettura

Questo documento confronta le funzionalità presenti in `turing-dmf` con quelle
presenti nel nuovo progetto `mersenne`. È pensato come documento di controllo
per la migrazione: ogni voce deve poter essere marcata come migrata soltanto
quando il comportamento è disponibile nel backend FastAPI e non soltanto
quando esiste un modello o uno scheletro di codice.

Gli stati usati sono:

- **Non migrata**: la funzionalità esiste in `turing-dmf`, ma non esiste ancora
  in `mersenne`.
- **Parziale**: esiste una parte riconoscibile della funzionalità, ma mancano
  comportamento, persistenza, autorizzazioni o endpoint necessari.
- **Migrata**: il comportamento è disponibile in `mersenne` tramite un
  endpoint o un servizio equivalente, con test adeguati.
- **Solo in mersenne**: funzionalità introdotta nel nuovo progetto che non ha
  un corrispondente in `turing-dmf`.

La verifica è stata eseguita sul codice applicativo, sui template, sugli URL,
sui comandi Django, sui test e sul pacchetto `mathrace_interaction`. File
statici, screenshot e dati storici sono elencati come supporto o contenuto,
non come funzionalità autonome.

La tabella seguente elenca le funzionalità già riconoscibili in `mersenne` e
le confronta con `turing-dmf`. “Solo in mersenne” è usato esclusivamente per
una funzionalità che non ha un corrispondente funzionale in Turing; non indica
semplicemente che l'implementazione tecnica è nuova o che usa FastAPI invece
di Django.

Nel dominio mersenne è presente il replay ordinato dei contatori e dei
contributi della classifica (`backend/src/mersenne_backend/dominio/punteggio.py`):
i contatori globali contano le risposte delle squadre ufficiali, mentre i
contributi individuali conservano anche punti e penalità delle squadre ospiti.
L'ordine autorevole usa il `tempo_gara`, con la `sequenza` come spareggio a
parità di tempo. La classifica persistita è esposta via API e applica già
punti iniziali, contributi dei problemi, penalità, bonus, superbonus, jolly e
spareggi; restano da confrontare soltanto le componenti storiche non ancora
migrate.

| Funzionalità | Implementazione | Stato |
|---|---|---|
| Controllo di salute del backend | `backend/main.py`, funzione `health`, endpoint `GET /api/health` | Solo in mersenne |
| Lettura delle impostazioni da ambiente e `.env` | `backend/src/mersenne_backend/config/impostazioni.py`, funzione privata `_determina_env_file` e classe `Impostazioni` | Parziale: Turing usa una configurazione equivalente in `Turing/settings.py`, ma i campi e il caricamento non sono ancora stati confrontati uno a uno |
| Configurazione minima e mutabile dei parametri di una gara | `backend/src/mersenne_backend/dominio/gara.py`, classe `Gara`; `backend/main.py`, schema `GaraCreazione` | Migrata per i parametri attualmente modellati: sono distinti, validati, persistiti tramite revisioni e proiettati nel replay; restano soltanto eventuali parametri storici non ancora introdotti |
| Elenco delle gare | `backend/main.py`, funzione `elenca_gare`, endpoint `GET /api/gare` | Migrata per la lettura del backend; il confronto con tutte le colonne e viste Django resta nella verifica storica finale | `GET /api/gare` |
| Creazione di una gara | `backend/main.py`, funzione `crea_gara`, endpoint `POST /api/gare`; persistenza in `persistenza.gara.Gara` | Parzialmente migrata: sono presenti nome, durata, finestra di crescita validata e principali parametri di punteggio; avvio, sospensioni e termine sono registrati separatamente in `persistenza.tempo.StatoGara`, la cui proiezione corrente è leggibile dall'API | `POST /api/gare`, `GET /api/gare/{id}/stato` |
| Persistenza asincrona SQLite/PostgreSQL delle gare | `persistenza.database`, configurazione Tortoise e variabili `POSTGRES_*`; SQLite in memoria è usato direttamente dai test e Compose configura PostgreSQL | Migrata per il modello e il flusso attuali: PostgreSQL è il database applicativo previsto, SQLite in memoria è ammesso soltanto nei test; non è una migrazione dello schema Django storico | Nessun endpoint aggiuntivo |
| Creazione dell'amministratore iniziale | `persistenza.utente`, funzione `crea_amministratore_se_mancante`, ciclo di vita in `backend/main.py` | Migrata nel nuovo modello: all'avvio viene creato `admin` usando `ADMIN_PASSWORD`; il sistema dei permessi non pretende di replicare quello Django | Nessuno |
| Login e token bearer | `persistenza.utente`, funzioni `verifica_password`, `crea_token`, `verifica_token`; funzione `login` in `backend/main.py` | Migrata nel flusso API: il login è disponibile per amministratore e inseritori; logout e gestione password lato interfaccia non fanno parte del backend attuale | `POST /api/autenticazione/login` |
| Protezione degli endpoint delle gare | Dipendenze `utente_autenticato`, `utente_autenticato_se_presente`, `amministratore_autenticato` e `inseritore_operativo` in `backend/main.py` | Migrata nel modello applicativo concordato: lettura pubblica, operazioni dell'inseritore sulle risorse assegnate e pieni poteri dell'amministratore; il confronto con i nomi e i permessi Django resta soltanto storico | Endpoint pubblici e operativi delle gare |
| Ruoli utente e lettura pubblica delle gare | `persistenza.utente.RuoloUtente`, campo `Utente.ruolo`, dipendenze di autorizzazione | Migrata secondo il modello concordato: utente pubblico, inseritore e amministratore; non esiste un ruolo separato di consegnatore | `GET /api/gare`, endpoint operativi autenticati |
| Creazione amministrativa degli utenti | Modello `Utente`, schema `UtenteCreazione`, funzione `crea_utente` in `backend/main.py` | Migrata nel nuovo modello applicativo: l'amministratore crea utenti inseritori o amministratori; non viene replicata la gestione HTML di Turing | `POST /api/utenti` |
| Associazione molti-a-molti tra inseritori e gare | Campo `Gara.inseritori`, funzioni `assegna_inseritore` e `rimuovi_inseritore` in `backend/main.py` | Migrata: l'amministratore può associare più inseritori a una gara e rimuoverli; l'associazione viene usata dagli endpoint operativi e dall'elenco delle gare assegnate | `PUT /api/gare/{id}/inseritori/{nome_utente}`, `DELETE /api/gare/{id}/inseritori/{nome_utente}`, `GET /api/gare/assegnate` |
| Elenco delle gare assegnate all'utente | Funzione `elenca_gare_assegnate` in `backend/main.py` | Migrata: restituisce le gare associate all'inseritore; le azioni operative vengono poi autorizzate anche rispetto alle squadre assegnate | `GET /api/gare/assegnate` |
| Definizione e lettura dei problemi | Modello `persistenza.problema.Problema`, funzioni `crea_problema` ed `elenca_problemi` | Parziale: corrisponde a `Soluzione` e `Gara.get_problemi` di Turing; la lettura e il replay applicano le revisioni storiche, compresa `risposta_corretta`, mentre restano da completare alcune differenze storiche della gestione dei problemi | `GET /api/gare/{id}/problemi`, `POST /api/gare/{id}/problemi` |
| Definizione e lettura delle squadre | Modello `persistenza.squadra.Squadra`, funzioni `crea_squadra` ed `elenca_squadre` | Parziale: corrisponde al modello `Squadra` Turing con numero, nome e ospite; l'associazione operativa tra inseritori e squadre è migrata, mentre restano differenze storiche nella gestione complessiva delle squadre | `GET /api/gare/{id}/squadre`, `POST /api/gare/{id}/squadre` |
| Associazione degli inseritori alle squadre | Campo `Squadra.inseritori`, funzioni `assegna_inseritore_squadra` e `rimuovi_inseritore_squadra` | Migrata: sostituisce concettualmente `Squadra.consegnatore` e permette più inseritori per squadra; l'associazione viene verificata durante la registrazione e la modifica delle consegne e dei jolly | `PUT /api/gare/{id}/squadre/{squadra_id}/inseritori/{nome_utente}`, `DELETE /api/gare/{id}/squadre/{squadra_id}/inseritori/{nome_utente}` |
| Registrazione e lettura delle consegne | Modello `persistenza.consegna.Consegna`, dipendenza `inseritore_operativo`, funzioni `crea_consegna` ed `elenca_consegne` | Parziale: corrisponde a `Consegna`, `InserimentoView` e al flusso eventi di Turing; registra e legge lo stato effettivo tramite la proiezione pura `dominio.consegna.proietta_consegne`, applicando l'ultima revisione; il modello impone l'unicità della coppia gara-sequenza, ma non sono ancora migrate tutte le regole temporali o il punteggio | `POST /api/gare/{id}/squadre/{squadra_id}/consegne`, `GET /api/gare/{id}/consegne` |
| Revisione di una consegna da parte degli inseritori | Modello `persistenza.revisione_consegna.RevisioneConsegna`, funzione `revisiona_consegna` | Parziale: un inseritore può modificare solo una propria consegna relativa a una squadra assegnata, mentre solo un amministratore può registrare un'eliminazione; entrambe sono eventi separati e non alterano la consegna originaria; il replay applica le revisioni all'esito, al tempo e alla classifica. Restano da verificare soltanto eventuali differenze storiche residue | `POST /api/gare/{id}/consegne/{consegna_id}/revisioni` |
| Revisione dei problemi | Modelli `persistenza.problema.RevisioneUnariaProblema` e `RevisioneMultiariaProblema`, funzioni `persistenza.problema.proietta_problema`, `dominio.problema.proietta_problema` e `dominio.consegna.proietta_consegne` | Migrata per le revisioni previste: `MODIFICA` ed `ELIMINAZIONE` sono operazioni esplicite, distinte dalla categoria `UNARIA`/`MULTIARIA`; l'eliminazione è terminale, conserva record e cronologia, esclude il problema dalle proiezioni correnti e dai calcoli successivi e conserva le proiezioni storiche precedenti. Il numero effettivo al momento dell'eliminazione resta congelato e non riutilizzabile, mentre i numeri storici precedenti non sono automaticamente riservati. Le revisioni multiarie restano atomiche e non possono coinvolgere risorse eliminate. `proietta_consegne` applica i problemi effettivi alle consegne in ordine e calcola `corretta`, senza ricalcoli separati degli esiti | `POST /api/gare/{id}/problemi/{problema_id}/revisioni-parametri`, `DELETE /api/gare/{id}/problemi/{problema_id}`, `GET /api/gare/{id}/problemi/{problema_id}/revisioni-parametri` |

L'endpoint di health è un'aggiunta tecnica di mersenne e non una funzionalità
del dominio di Turing. Le altre voci della tabella hanno invece un
corrispondente concettuale in `turing-dmf`, anche quando la migrazione è
ancora parziale. In particolare, `Gara` è già il modello persistente e di
dominio del backend mersenne. Non è però una copia del modello Django
`Gara`: la migrazione usa eventi, revisioni, proiezioni e autorizzazioni con
una struttura diversa.

## 1. Gestione della gara

| Funzionalità | Implementazione in `turing-dmf` | Stato | Endpoint mersenne |
|---|---|---|---|
| Creazione completa di una gara | `engine.views.CreaGaraView`, `engine.forms.CreaGaraForm`, modello `engine.models.Gara` | Parziale: `POST /api/gare` crea nome, parametri temporali, parametri di punteggio e criteri di spareggio; non crea ancora nella stessa operazione le squadre e i problemi iniziali del flusso storico | `POST /api/gare` |
| Configurazione dei parametri della gara | `engine.views.GaraParametriView`, `ModificaGaraForm`, campi del modello `Gara` | Migrata per tutti i parametri modellati: mersenne li espone e persiste tramite revisioni, li proietta in modo puro, rimuove dalla proiezione le revisioni sostituite, consente di leggere la cronologia, impone una sequenza unica per gara e valida la coerenza delle durate; il nome della gara resta una proprietà separata | `POST /api/gare/{id}/revisioni-parametri`, `GET /api/gare/{id}/revisioni-parametri` |
| Nome e identificazione della gara | `Gara.nome`, `Gara.__str__`, URL `gara/<int:pk>` | Parziale: mersenne persiste il nome, lo restituisce nelle risposte API e ora permette di leggere una singola gara con la configurazione effettiva; non ha ancora tutte le forme di identificazione e gli URL storici | `POST /api/gare`, `GET /api/gare`, `GET /api/gare/{id}` |
| Avvio della gara | `Gara.inizio`, `Gara.get_ora_fine`, `Gara.finished`, `GaraView` | Parziale: mersenne registra l'avvio una sola volta tramite un endpoint amministrativo, con transazione e blocco della riga, e usa `StatoGara` per derivare il tempo effettivo; manca il termine automatico, sostituito intenzionalmente dal comando amministrativo `TERMINE` | `POST /api/gare/{id}/inizia` |
| Durata della gara | `Gara.durata`, `Gara.get_ora_fine`, `Gara.get_ora_blocco` | Parziale: mersenne persiste e valida la durata, usa la durata nominale per il cronometro e per la crescita del punteggio, calcola il tempo di gara saltando le sospensioni; gli inseritori possono continuare gli inserimenti fino all'evento esplicito `TERMINE`, mentre dopo `TERMINE` solo l'amministratore può intervenire. Avvio, sospensioni e termine esplicito sono registrati in `StatoGara` | `POST /api/gare`, `POST /api/gare/{id}/inizia`, `POST /api/gare/{id}/sospendi`, `POST /api/gare/{id}/riprendi`, `POST /api/gare/{id}/termina` |
| Sospensione della gara | `Gara.sospensione`, `GaraPauseView`, `Gara.pause` nei flussi di vista | Parziale: mersenne registra gli eventi `SOSPENSIONE` e `RIPRESA` in ordine e protegge le transizioni con una transazione e un blocco della riga; la cronologia viene proiettata nel dominio per il calcolo del tempo effettivo e lo stato corrente è esposto dall'API | `POST /api/gare/{id}/sospendi`, `POST /api/gare/{id}/riprendi`, `GET /api/gare/{id}/stato` |
| Ripresa della gara | `GaraResumeView` e aggiornamento dello stato della gara | Parziale: mersenne chiude l'ultima sospensione aperta in modo atomico e la proiezione di `StatoGara` usa la cronologia per derivare il tempo effettivo; restano da completare alcune differenze storiche nella gestione complessiva dello stato | `POST /api/gare/{id}/riprendi` |
| Termine automatico della gara | `Gara.finished`, controllo degli orari in `Evento.maybe_save` | Differenza intenzionale: in mersenne la durata nominale serve al cronometro e non chiude automaticamente la gara; gli inseritori possono completare gli inserimenti fino al comando amministrativo `TERMINE`, mentre dopo quel comando solo l'amministratore può intervenire. Il caso è coperto da `test_consegna_consentita_dopo_la_durata_della_gara`; non è quindi previsto un termine automatico come in turing-dmf | `POST /api/gare/{id}/squadre/{squadra_id}/consegne`, `POST /api/gare/{id}/termina` |
| Riduzione/modifica del numero di problemi | `CreaGaraForm.clean`, `ModificaGaraForm`, `GaraParametriView` | Parziale: è disponibile l'eliminazione storicizzata di singoli problemi, ma non è automaticamente migrata l'intera gestione storica della riduzione o modifica della quantità complessiva dei problemi | `DELETE /api/gare/{id}/problemi/{problema_id}` |
| Reset degli eventi e dei risultati | `GaraResetView`, `Gara` e cancellazione di `Evento`/sottoclassi | Migrata con semantica distruttiva: l'amministratore cancella consegne, jolly, bonus manuali e relative revisioni, oltre allo stato temporale; gara, squadre e problemi restano invariati. Le revisioni strutturali sono conservate, ma le loro sequenze vengono ordinate globalmente e rinumerate consecutivamente da 1, in modo atomico e preservando ID, predecessori tipizzati e ordine relativo; `SequenzaGara.ultima` viene riallineata all'ultima revisione conservata. Le eliminazioni strutturali sopravvivono al reset. I vecchi punti storici basati sulla sequenza sono semanticamente invalidati perché la cronologia viene ricostruita | `POST /api/gare/{id}/reset` |
| Cancellazione di una gara | `GaraDeleteView` | Migrata: solo l'amministratore può eliminare definitivamente la gara e tutti i dati associati | `DELETE /api/gare/{id}` |
| Caricamento di una gara da file | `UploadGaraView`, `UploadGaraForm`, `Gara.create_from_dict` | Non migrata | Nessuno |
| Scaricamento di una gara | `DownloadGaraView`, `Gara.dump_to_json`, `Gara.to_dict` | Non migrata | Nessuno |

Gli URL Django coinvolti sono `gara/new`, `gara/upload`, `gara/<pk>`,
`gara/<pk>/admin`, `gara/<pk>/parametri`, `gara/<pk>/download`,
`gara/<pk>/reset`, `gara/<pk>/delete`, `gara/<pk>/pause` e
`gara/<pk>/resume`.

## 2. Modello della gara

| Funzionalità | Implementazione in `turing-dmf` | Stato | Endpoint mersenne |
|---|---|---|---|
| Soglia della crescita temporale dopo soluzioni corrette | `Gara.n_blocco`, `Gara.get_ora_blocco`, logica in `views.py` e nei calcoli di classifica | Migrata: in mersenne `blocco_incremento_punti_problema_dopo_soluzioni_corrette` indica quante squadre ufficiali devono aver risolto il problema prima che si arresti la crescita temporale. Il dominio ignora le soluzioni ripetute della stessa squadra e le squadre ospiti | `POST /api/gare`, `POST /api/gare/{id}/revisioni-parametri`, `GET /api/gare/{id}/contatori-problemi`, `GET /api/gare/{id}/classifica-squadre` |
| Soglie degli incrementi per risposte errate | `Consegna`, calcolo nelle viste/classifiche | Migrata: `blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette` indica dopo quante soluzioni corrette di squadre ufficiali cessano gli incrementi per errore, mentre `max_risposte_errate_per_squadra_per_incremento_punti_problema` limita gli errori incrementanti di ciascuna squadra. `None` rimuove la soglia corrispondente e `0` disattiva quel contributo. La penalità della squadra resta distinta e si applica a ogni errore | `POST /api/gare`, `POST /api/gare/{id}/revisioni-parametri`, `GET /api/gare/{id}/contatori-problemi`, `GET /api/gare/{id}/classifica-squadre` |
| Durata della crescita | `Gara.durata_blocco` e `Gara.get_ora_blocco` | Migrata: `durata_crescita_secondi` è la durata effettiva della fase in cui il valore dei problemi può crescere, misurata dall'inizio della gara; il limite è direttamente questo valore, non la differenza rispetto alla durata complessiva. Il calcolo include l'incremento maturato al tempo esatto del limite, si arresta dopo tale limite e salta le sospensioni tramite il tempo effettivo di gara | `POST /api/gare`, `POST /api/gare/{id}/revisioni-parametri`, `GET /api/gare/{id}/contatori-problemi`, `GET /api/gare/{id}/classifica-squadre` |
| Punteggio iniziale delle squadre | `Gara.punteggio_iniziale_squadre`, default derivato dal numero di problemi | Migrata: mersenne persiste il parametro e, quando è assente, applica il default storico di dieci punti per problema nel calcolo dei contributi della classifica; il comportamento è verificato da `test_punti_iniziali_squadra_usano_il_default_derivato` | `POST /api/gare`, `GET /api/gare/{id}/classifica-squadre` |
| Punteggio iniziale dei problemi | `Soluzione.punteggio` e default del modello | Migrata: in mersenne è `Problema.valore_iniziale`, con default storico di 20, persistito per ogni problema, revisionabile e usato sia nei contatori sia nella classifica | `POST /api/gare/{id}/problemi`, `GET /api/gare/{id}/contatori-problemi`, `GET /api/gare/{id}/classifica-squadre` |
| Crescita temporale del valore dei problemi | calcolo delle classifiche in `views.py`, test `test_derivata` | Migrata: `dominio.punteggio.calcola_contributi_valore_problema` espone separatamente valore iniziale, incremento per risposte errate e crescita temporale; `intervallo_incremento_punti_problema_secondi` indica la durata del periodo e `incremento_punti_problema_per_intervallo` quanti punti aggiunge ogni periodo. Il dominio calcola direttamente il numero di periodi, senza materializzare eventi virtuali. Il replay completo e la classifica rispettano il limite temporale e la `blocco_incremento_punti_problema_dopo_soluzioni_corrette` | `GET /api/gare/{id}/contatori-problemi`, `GET /api/gare/{id}/classifica-squadre` |
| Crescita per risposta errata | calcolo in `views.py`, test storici e varianti | Migrata: il dominio distingue l'incremento del valore del problema dalla penalità della squadra, applica la soglia sulle soluzioni corrette e il limite individuale agli errori incrementanti, conservando la penalità per ogni errore; un errore incrementa il valore soltanto quando il tempo effettivo della singola consegna proiettata soddisfa `tempo_gara <= durata_crescita_secondi`; la stessa regola vale nel replay storico e nelle revisioni, mentre gli errori successivi continuano a contribuire ai contatori ordinari e alle penalità | `GET /api/gare/{id}/contatori-problemi`, `GET /api/gare/{id}/classifica-squadre` |
| Blocco della crescita dopo le risposte corrette | calcolo in `views.py`, test storici e varianti | Migrata: `dominio.punteggio.calcola_tempo_blocco_crescita_problema` individua il tempo della soluzione della squadra soglia, escludendo ospiti e duplicati; il limite è applicato sia nei contatori sia nel replay della classifica | `GET /api/gare/{id}/contatori-problemi`, `GET /api/gare/{id}/classifica-squadre` |
| Bonus ordinati per soluzione corretta | `Gara.fixed_bonus`, proprietà `fixed_bonus_array`, classifica | Parziale: mersenne persiste e revisiona il parametro, calcola il bonus e lo usa nella classifica; le revisioni delle consegne ricalcolano l'ordine anche quando modificano l'esito o il tempo di gara; una squadra ospite riceve il bonus corrente ma non fa avanzare l'ordine ufficiale (perciò un ospite primo e una squadra ufficiale subito dopo ricevono entrambi il primo bonus). Mancano ancora le altre componenti storiche collegate ai bonus | `GET /api/gare/{id}/classifica-squadre`, `POST /api/gare/{id}/revisioni-parametri`, `POST /api/gare/{id}/consegne/{consegna_id}/revisioni` |
| Superbonus per soluzione completa | `Gara.super_mega_bonus`, proprietà `super_mega_bonus_array`, classifica | Migrata: mersenne persiste e revisiona il parametro, calcola il completamento di tutti i problemi usando per ogni risposta la coppia `(tempo_gara, sequenza)`, e assegna i livelli in quell'ordine. Le squadre ospiti ricevono il livello disponibile al loro completamento ma non consumano una posizione ufficiale; una squadra ufficiale successiva può quindi ricevere lo stesso livello. Il superbonus viene ricalcolato dopo modifiche o eliminazioni delle consegne e dopo revisioni dei parametri dei problemi | `GET /api/gare/{id}/classifica-squadre`, `POST /api/gare/{id}/revisioni-parametri`, `POST /api/gare/{id}/consegne/{consegna_id}/revisioni`, `POST /api/gare/{id}/problemi/{problema_id}/revisioni-parametri` |
| Moltiplicazione del punteggio del jolly | `Jolly.get_valore`, classifica e test `test_jolly_doppio` | Migrata: mersenne rappresenta il jolly come evento e applica `moltiplicatore_jolly` configurato alla componente del problema, al bonus d'ordine e alle penalità delle risposte successive alla scelta, distinguendo gli eventi con la coppia `(tempo_gara, sequenza)`. L'effetto compare solo dopo il comando amministrativo di fine inserimento; prima della chiusura il jolly resta modificabile e il suo effetto non è visibile; dopo la chiusura gli inseritori sono bloccati, mentre l'amministratore può ancora inserire un jolly per una squadra senza jolly oppure correggere quelli esistenti | `GET /api/gare/{id}/classifica-squadre` |
| Modifica eccezionale dei parametri durante una gara | `GaraParametriView`, validazioni in `ModificaGaraForm`, test `test_modifica_parametri` | Parzialmente migrata: l'amministratore può registrare revisioni dei parametri dopo l'avvio, durante una sospensione e dopo `TERMINE`, senza sovrascrivere la configurazione originaria. Le revisioni di mersenne formano una sola catena lineare: la prima parte da `revisione_precedente_id = None`, le successive vengono collegate automaticamente all'ultima revisione e un riferimento esplicito è accettato soltanto se indica quella revisione. La validazione applica i nuovi campi alla configurazione effettiva precedente, quindi conserva le modifiche parziali e verifica anche vincoli come `durata_crescita_secondi <= durata_secondi` dopo ogni revisione; il confronto completo con tutte le validazioni storiche resta da completare | `POST /api/gare/{id}/revisioni-parametri` |

La classe `Gara` di `mersenne` contiene solo un sottoinsieme di
parametri concettualmente simili. Viene usata dal replay della classifica e
dai relativi endpoint; restano da confrontare soltanto le componenti storiche
non ancora migrate.

## 3. Squadre, problemi e soluzioni

| Funzionalità | Implementazione in `turing-dmf` | Stato | Endpoint mersenne |
|---|---|---|---|
| Creazione e modifica delle squadre | modello `Squadra`, `SquadraForm`, `GaraSquadreView` | Migrata per le revisioni previste: mersenne consente creazione, proiezione e revisione amministrativa di numero, nome e stato ospite; ogni squadra ha una sola catena lineare che può attraversare revisioni unarie e multiarie, con predecessori tipizzati e replay globale per sequenza. `MODIFICA` ed `ELIMINAZIONE` sono operazioni esplicite, distinte dalla categoria `UNARIA`/`MULTIARIA`; l'eliminazione terminale conserva record e cronologia, esclude la squadra dai calcoli correnti e lascia consultabili le proiezioni precedenti. Il numero effettivo al momento dell'eliminazione resta congelato e non riutilizzabile, mentre i numeri storici precedenti non sono automaticamente riservati. Le revisioni multiarie restano atomiche e non coinvolgono risorse eliminate | `POST /api/gare/{id}/squadre`, `POST /api/gare/{id}/squadre/{squadra_id}/revisioni-parametri`, `DELETE /api/gare/{id}/squadre/{squadra_id}`, `GET /api/gare/{id}/squadre`, `GET /api/gare/{id}/squadre/{squadra_id}/revisioni-parametri` |
| Numero univoco e consecutivo della squadra nella gara | `Squadra.num`, vincolo `unique_together` | Parziale: la creazione richiede il numero successivo; il dominio valida l'unicità dei numeri nello stato candidato; la revisione consente uno scambio atomico di due numeri come una sola revisione multiaria e supporta permutazioni più ampie nel replay. Mancano ancora alcune regole storiche collegate alla gestione delle squadre | `POST /api/gare/{id}/squadre`, `POST /api/gare/{id}/squadre/{squadra_id}/revisioni-parametri`, `GET /api/gare/{id}/squadre/{squadra_id}/revisioni-parametri` |
| Eliminazione storicizzata delle squadre | Revisione unaria `tipo=ELIMINAZIONE` | Migrata: `DELETE` richiede l'amministratore, restituisce `201`; una seconda eliminazione restituisce `409` senza nuovo evento né sequenza; revisioni e assegnazioni successive sulla squadra eliminata restituiscono `404`. La squadra originaria, la cronologia e gli eventi storici collegati restano conservati, mentre la proiezione corrente la esclude anche dai contributi, dai bonus, dagli spareggi e dai premi. Le viste incrementali rappresentano la scomparsa tramite il contratto esistente di elementi modificati e valori precedenti | `DELETE /api/gare/{id}/squadre/{squadra_id}`, `GET /api/gare/{id}/squadre/{squadra_id}/revisioni-parametri` |
| Nome della squadra | `Squadra.nome`, `Squadra.get_id_nome`, `Squadra.to_dict` | Parziale: il nome è persistito, proiettato, restituito dall'API e modificabile tramite revisione amministrativa; manca ancora il confronto completo con le regole storiche | `POST /api/gare/{id}/squadre`, `POST /api/gare/{id}/squadre/{squadra_id}/revisioni-parametri`, `GET /api/gare/{id}/squadre`, `GET /api/gare/{id}/squadre/{squadra_id}/revisioni-parametri` |
| Squadre ospiti | `Squadra.ospite`, filtri e classifica | Parziale: compaiono nella classifica e ricevono punti e penalità propri, ma sono escluse dai contatori globali e dalle regole che dipendono da essi; mancano ancora tutte le regole storiche della classifica | `GET /api/gare/{id}/classifica-squadre`, `GET /api/gare/{id}/contatori-problemi` |
| Associazione dell'inseritore alle squadre | In Turing è rappresentata da `Squadra.consegnatore`, `GaraSquadreView`, `SquadraForm`; in mersenne è una relazione many-to-many tra squadra e inseritore | Migrata: l'amministratore può associare o rimuovere più inseritori per squadra | `PUT /api/gare/{id}/squadre/{squadra_id}/inseritori/{nome_utente}`, `DELETE /api/gare/{id}/squadre/{squadra_id}/inseritori/{nome_utente}` |
| Inseritori associati alla gara | `Gara.inseritori`, `Gara.get_squadre_inseribili` | Migrata: l'amministratore può associare o rimuovere inseritori alla gara e l'API elenca le gare assegnate | `PUT /api/gare/{id}/inseritori/{nome_utente}`, `DELETE /api/gare/{id}/inseritori/{nome_utente}`, `GET /api/gare/assegnate` |
| Definizione dei problemi | modello `Soluzione`, `Gara.get_problemi`, `GaraRisposteView` | Parziale: mersenne espone creazione e lettura dei problemi, assegna in modo atomico le nuove numerazioni in coda e gestisce tramite revisione la modifica e lo scambio dei numeri; l'eliminazione storicizzata di singoli problemi è disponibile, mentre la gestione storica della quantità complessiva dei problemi resta distinta e non interamente migrata | `POST /api/gare/{id}/problemi`, `GET /api/gare/{id}/problemi`, `POST /api/gare/{id}/problemi/{problema_id}/revisioni-parametri`, `DELETE /api/gare/{id}/problemi/{problema_id}` |
| Eliminazione storicizzata dei problemi | Revisione unaria `tipo=ELIMINAZIONE` | Migrata: `DELETE` richiede l'amministratore anche durante sospensione e dopo `TERMINE`, restituisce `201`; una seconda eliminazione restituisce `409` senza effetti persistenti; revisioni, consegne, jolly e operazioni collegate successive restituiscono `404`. Il problema e la cronologia restano conservati, il numero effettivo al momento dell'eliminazione rimane congelato e la proiezione corrente lo esclude dai contatori, dalla crescita, dal superbonus, dalla classifica e dai premi. Le proiezioni storiche precedenti all'eliminazione continuano a includerlo | `DELETE /api/gare/{id}/problemi/{problema_id}`, `GET /api/gare/{id}/problemi/{problema_id}/revisioni-parametri` |
| Nome del problema | `Soluzione.nome` | Migrata: il nome è persistito e può essere modificato tramite una revisione dei parametri | `POST /api/gare/{id}/problemi`, `POST /api/gare/{id}/problemi/{problema_id}/revisioni-parametri` |
| Risposta intera da 0 a 9999 | `Soluzione.risposta`, `MaxValueValidator`, `InserimentoForm` | Parziale: in mersenne è `risposta_corretta`, validata e modificabile tramite revisione; non è esposta nella lettura pubblica dei problemi | `POST /api/gare/{id}/problemi`, `POST /api/gare/{id}/problemi/{problema_id}/revisioni-parametri` |
| Modifica delle risposte ufficiali | `GaraRisposteView`, `ModificaGaraForm`, storico `Soluzione.history` | Parziale: mersenne registra `risposta_corretta` come revisione storica separata e ricalcola gli esiti delle consegne; mancano ancora le integrazioni con la classifica completa | `POST /api/gare/{id}/problemi/{problema_id}/revisioni-parametri` |
| Validazione del problema appartenente alla gara | `Evento.clean`, `Consegna.maybe_save`, form di inserimento | Migrata: gli endpoint di consegna, jolly e bonus verificano che squadra e problema appartengano alla gara indicata; il test `test_eventi_rifiutati_se_dati_di_un_altra_gara` copre i riferimenti incrociati | `POST /api/gare/{id}/squadre/{squadra_id}/consegne`, `POST /api/gare/{id}/squadre/{squadra_id}/jolly`, `POST /api/gare/{id}/squadre/{squadra_id}/bonus-manuali` |

### Conseguenze per la migrazione

Il JavaScript non è soltanto un renderer: implementa una macchina a stati
temporale. In `mersenne` il flusso corretto è quindi:

1. registrare consegne, jolly e bonus con dati sufficienti a ricostruire il
   risultato;
2. applicare vincoli e transizioni in operazioni asincrone atomiche;
3. calcolare classifica e aggregati dal backend con una funzione
   deterministica;
4. esporre al frontend un risultato già calcolato e, se necessario, eventi o
   snapshot per il replay.

Non è sufficiente trasferire `client.js` in Python riga per riga: bisogna
separare stato persistente, eventi, calcolo derivato e rappresentazione API.
Le operazioni che aggiornano contemporaneamente problema, squadra e classifica
sono progettate con transazioni compatibili con il gestore async scelto.

### Decisione sull'ordine delle consegne in un database asincrono

L'ordine con cui i client inviano le richieste non è un ordine affidabile: le
richieste possono essere concorrenti, completare le attese asincrone in ordine
diverso e arrivare al database con tempi diversi. Neppure il `pk` assegnato a
tabelle diverse è un cursore globale utilizzabile dalla classifica.

La decisione tecnica è quindi usare un ordine autorevole assegnato dal
backend, separato dall'istante della gara:

- ogni evento della gara dovrà avere una `sequenza` monotona globale per quella
  gara, con vincolo di unicità `(gara, sequenza)`;
- la sequenza dovrà essere assegnata dentro la stessa transazione asincrona che
  valida e registra l'evento, bloccando la riga della gara o usando un
  meccanismo equivalente; non dovrà essere calcolata con `MAX(sequenza) + 1`
  senza lock;
- l'istante registrato dal server e la sequenza avranno ruoli diversi: il
  primo determina le regole dipendenti dal tempo, la seconda risolve i casi di
  parità e rende riproducibile l'ordine di applicazione;
- il cursore per gli aggiornamenti incrementali dovrà essere un unico cursore
  di gara, basato sulla sequenza, non tre ultimi ID separati per consegne,
  jolly e bonus;
- il client non potrà imporre retroattivamente l'ordine dichiarando un proprio
  timestamp. Eventuali correzioni degli inseritori dovranno essere nuovi eventi
  espliciti, con riferimento all'evento originario, e non modifiche silenziose
  della riga già registrata.

Non tutti gli eventi sono ugualmente sensibili all'ordine. Consegne relative a
problemi e squadre indipendenti possono spesso commutare nel risultato finale;
invece l'ordine è significativo per le risposte della stessa squadra o dello
stesso problema, per il raggiungimento della soglia di blocco, per i bonus
legati alla successione delle risposte corrette, per il superbonus, per il
jolly e per ogni transizione che dipende dallo stato precedente. Per questo
non conviene tentare di eliminare la sequenza globale sulla base di una
classificazione preventiva degli eventi: è più semplice e sicuro registrare
un ordine totale e lasciare che la funzione di dominio sfrutti soltanto gli
ordinamenti necessari.

La classifica dovrà essere una funzione pura della configurazione della gara e
della cronologia degli eventi. Gli eventi originari saranno immutabili; una
modifica o un'eliminazione eseguita dagli inseritori sarà memorizzata come un
nuovo evento di revisione, con il riferimento all'evento originario, autore,
istante e sequenza propri. Il replay dovrà quindi ricostruire prima l'effetto
delle revisioni e poi applicare alla classifica soltanto lo stato effettivo
degli eventi, secondo le regole temporali e l'ordine autorevole.

In una prima versione è preferibile ricalcolare la classifica dalla
cronologia completa dopo una lettura coerente; eventuali snapshot o cache
potranno essere aggiunti in seguito senza diventare la fonte primaria. Anche
la cancellazione sarà dunque una revisione logica, non una cancellazione
fisica dell'evento originario.

Il passaggio del tempo che produce incrementi di punteggio non è un evento
persistente e non richiede un processo in background. Durante il replay il
backend calcola direttamente quanti periodi completi sono trascorsi tra i
limiti effettivi, usando la configurazione valida per la proiezione. Se una
revisione cambia l'intervallo, il numero dei periodi viene ricalcolato con il
nuovo valore; non esiste una lista di eventi temporali da eliminare o
riordinare. Il `PuntoGara` persistente deve fornire insieme la `sequenza` e il
`tempo` autorevoli di calcolo, senza permettere che siano scelti
indipendentemente da chiamanti diversi. L'istante assoluto usato per risolvere
una richiesta basata sul tempo resta un dettaglio interno della persistenza e
non viene esposto nel punto risolto.

La sequenza globale è già persistita per consegne, revisioni delle consegne,
revisioni dei parametri dei problemi e revisioni dei parametri delle gare,
con vincolo di unicità `(gara, sequenza)`. Le transazioni coordinate per tutte
le tipologie di evento e il replay completo della classifica restano ancora da
migrare.

Il contatore tecnico della sequenza è già nel modello separato
`persistenza.sequenza_gara.SequenzaGara`, fuori da `Gara`. Analogamente,
avvio, sospensioni, riprese e termine sono rappresentati nella cronologia
immutabile `persistenza.tempo.StatoGara`. Nessuno di questi dati deve
diventare un'eccezione permanente alla regola di immutabilità dei modelli dopo
la creazione.


## 4. Consegne, jolly, bonus ed eventi

| Funzionalità | Implementazione in `turing-dmf` | Stato | Endpoint mersenne |
|---|---|---|---|
| Registrazione di una risposta | modello `Consegna`, `InserimentoView`, `InserimentoForm` | Parziale: mersenne registra risposta, squadra, problema, inseritore, istante, tempo di gara in millisecondi e sequenza globale; la lettura applica già l'ordine tempo-sequenza, ma non tutte le regole temporali | `POST /api/gare/{id}/squadre/{squadra_id}/consegne` |
| Registrazione dell'istante della consegna | `Evento.orario` con `auto_now_add=True` | Parziale: presente in `Consegna.consegnata_il` | `POST /api/gare/{id}/squadre/{squadra_id}/consegne` |
| Verifica della risposta corretta/errata | `Consegna.maybe_save`, confronto con `Soluzione.risposta` | Parziale: mersenne salva la risposta consegnata e calcola `corretta` nel dominio confrontandola con la risposta corretta del problema proiettato; il valore derivato non è persistito né revisionato. Le funzioni di punteggio e contatori richiedono un esito già determinato e rifiutano esplicitamente `corretta=None`; `False` rappresenta invece una risposta errata | `POST /api/gare/{id}/squadre/{squadra_id}/consegne`, `GET /api/gare/{id}/consegne` |
| Numero di protocollo della consegna | `Evento.pk`, messaggio prodotto da `Consegna.maybe_save` | Parzialmente migrata: nei software storici precedenti a turing il numero di protocollo corrisponde al numero di sequenza dell'evento; in mersenne è quindi `Consegna.sequenza`, restituita da `ConsegnaRisposta`. Non è ancora migrato il messaggio testuale storico prodotto al momento della registrazione | `POST /api/gare/{id}/squadre/{squadra_id}/consegne`, `GET /api/gare/{id}/consegne` |
| Rifiuto di consegne prima dell'avvio | `Evento.maybe_save` | Migrata: mersenne rifiuta le consegne prima dell'avvio; durante sospensione e dopo la fine gara l'amministratore può comunque intervenire, mentre gli inseritori sono bloccati. La libertà dell'amministratore è una differenza intenzionale | `POST /api/gare/{id}/squadre/{squadra_id}/consegne` |
| Rifiuto di consegne durante la sospensione | `Evento.maybe_save` | Migrata: mersenne blocca le consegne degli inseritori durante una sospensione e le riaccetta dopo la ripresa; l'amministratore può inserirle anche durante la sospensione. Questa libertà amministrativa è intenzionale | `POST /api/gare/{id}/squadre/{squadra_id}/consegne`, `POST /api/gare/{id}/sospendi`, `POST /api/gare/{id}/riprendi` |
| Regole sulle consegne dopo il termine | `Evento.maybe_save`, ruolo del creatore e del consegnatore | Migrata: la durata nominale serve al cronometro ma non blocca gli inserimenti; fino all'evento `TERMINE` gli inseritori possono ancora creare o modificare consegne, mentre dopo la chiusura solo l'amministratore può intervenire; nessuno può creare eventi prima dell'inizio. Il comportamento differisce intenzionalmente dal flusso storico | `POST /api/gare/{id}/squadre/{squadra_id}/consegne`, `POST /api/gare/{id}/consegne/{consegna_id}/revisioni` |
| Scelta del jolly | modello `Jolly`, `InserimentoForm`, `Jolly.maybe_save` | Migrata: mersenne rappresenta e persiste l'attivazione con squadra, problema, tempo e sequenza; gli endpoint di inserimento, revisione, lettura e cronologia proiettano gli eventi e il replay applica il jolly agli eventi successivi. Le viste dei problemi distinguono `ha_jolly`, scelta visibile secondo le autorizzazioni, da `jolly_utilizzato`, vero soltanto quando una risposta corretta ha ricevuto l'applicazione del moltiplicatore, anche se il moltiplicatore vale 1; prima della chiusura degli inserimenti quest'ultimo resta falso | `POST /api/gare/{id}/squadre/{squadra_id}/jolly`, `GET /api/gare/{id}/jolly`, `POST /api/gare/{id}/jolly/{jolly_id}/revisioni`, `GET /api/gare/{id}/jolly/{jolly_id}/revisioni` |
| Finestra dei primi dieci minuti per il jolly | `Jolly.maybe_save` | Differenza intenzionale: in mersenne il tempo non chiude automaticamente gli inserimenti; la disponibilità dell'effetto dipende dal comando esplicito di fine inserimento | `POST /api/gare/{id}/fine-inserimenti-jolly` |
| Un solo jolly per squadra | `Jolly.maybe_save` | Migrata: l'endpoint persistente rifiuta una seconda attivazione per la stessa squadra e conserva il vincolo anche dopo un'eliminazione logica; la proiezione e il dominio applicano lo stesso vincolo durante il calcolo | `POST /api/gare/{id}/squadre/{squadra_id}/jolly`, `DELETE /api/gare/{id}/jolly/{jolly_id}`, `GET /api/gare/{id}/classifica-squadre` |
| Vincolo del jolly dopo una risposta già corretta | `Jolly.maybe_save` | Migrata: mersenne rifiuta per gli inseritori la creazione o la modifica di un jolly dopo la prima risposta corretta della squadra per quel problema, usando le consegne effettive dopo le revisioni; l'amministratore può invece registrare o correggere il jolly anche in questo caso, per consentire correzioni eccezionali | `POST /api/gare/{id}/squadre/{squadra_id}/jolly`, `POST /api/gare/{id}/jolly/{jolly_id}/revisioni` |
| Bonus manuale | modello `Bonus`, `ModificaBonusForm`, `Bonus.maybe_save` | Migrata: mersenne consente soltanto all'amministratore di inserire, leggere, modificare ed eliminare bonus manuali; le modifiche e le eliminazioni sono revisioni separate, consultabili nella cronologia, e il valore attivo entra nella classifica. La proiezione è ora separata nel dominio e nella persistenza tramite `proietta_bonus_manuali`, come per gli altri eventi | `POST /api/gare/{id}/squadre/{squadra_id}/bonus-manuali`, `GET /api/gare/{id}/bonus-manuali`, `GET /api/gare/{id}/bonus-manuali/{bonus_id}/revisioni`, `POST /api/gare/{id}/bonus-manuali/{bonus_id}/revisioni`, `DELETE /api/gare/{id}/bonus-manuali/{bonus_id}`, `GET /api/gare/{id}/classifica-squadre` |
| Validazione della squadra per ogni evento | `Evento.clean`, `Bonus.clean` | Migrata per gli eventi presenti in mersenne: gli endpoint di consegna, jolly e bonus manuale verificano che la squadra appartenga alla gara indicata; eventuali nuovi tipi di evento dovranno riutilizzare lo stesso controllo | `POST /api/gare/{id}/squadre/{squadra_id}/consegne`, `POST /api/gare/{id}/squadre/{squadra_id}/jolly`, `POST /api/gare/{id}/squadre/{squadra_id}/bonus-manuali` |
| Tipo dinamico dell'evento | `KnowsChild`, `Evento.subclass`, `as_child`, `fill_subclass` | Migrata con una differenza tecnica intenzionale: mersenne usa modelli e endpoint espliciti per consegne, jolly e bonus manuali; il comportamento applicativo è quindi distribuito sui tipi concreti senza un dispatcher polimorfico unico | Gli endpoint specifici di consegne, jolly e bonus manuali |
| Serializzazione di consegne, jolly e bonus | `Evento.to_dict`, `Gara.get_consegne`, `Gara.get_jolly`, `Gara.get_bonus` | Migrata per il backend: mersenne espone modelli di risposta per consegne, jolly e bonus manuali, applica l'oscuramento dei dati riservati delle consegne, oscura al pubblico le viste durante la finestra finale e serializza separatamente le revisioni consultabili | `GET /api/gare/{id}/consegne`, `GET /api/gare/{id}/jolly`, `GET /api/gare/{id}/bonus-manuali`, `GET /api/gare/{id}/consegne/{consegna_id}/revisioni`, `GET /api/gare/{id}/jolly/{jolly_id}/revisioni`, `GET /api/gare/{id}/bonus-manuali/{bonus_id}/revisioni` |
| Modifica di un evento | `ModificaEventoView`, `ModificaConsegnaForm`, `ModificaJollyForm`, `ModificaBonusForm` | Parziale: mersenne persiste revisioni separate di consegne, jolly e bonus manuali, proietta l’ultima revisione attiva nella lettura e nel replay della classifica e applica i vincoli di ruolo; un inseritore può modificare solo una propria consegna o un proprio jolly della squadra a cui è assegnato, mentre l’amministratore può modificare qualsiasi evento. Una revisione può spostare il tempo di gara solo nel passato o fino all’istante corrente; i tempi futuri vengono rifiutati perché non rappresentano eventi già avvenuti. Mancano ancora alcune componenti storiche | `POST /api/gare/{id}/consegne/{consegna_id}/revisioni`, `POST /api/gare/{id}/jolly/{jolly_id}/revisioni`, `POST /api/gare/{id}/bonus-manuali/{bonus_id}/revisioni`, `GET /api/gare/{id}/jolly`, `GET /api/gare/{id}/jolly/{jolly_id}/revisioni` |
| Eliminazione di un evento | `EliminaEventoView` | Parziale: mersenne registra l'eliminazione come revisione separata e la applica alla proiezione per consegne, jolly e bonus manuali; l'eliminazione resta sempre riservata all'amministratore e usa gli endpoint di revisione delle consegne e gli endpoint dedicati per jolly e bonus manuali. Le revisioni dei parametri di gara e problema non hanno invece eliminazione: una revisione successiva può applicarsi alla versione precedente tramite `revisione_precedente_id`; mancano ancora alcune regole storiche comuni | `POST /api/gare/{id}/consegne/{consegna_id}/revisioni`, `DELETE /api/gare/{id}/jolly/{jolly_id}`, `DELETE /api/gare/{id}/bonus-manuali/{bonus_id}` |
| Chiusura definitiva della gara | Termine della gara e blocco delle modifiche degli inseritori | Migrata con una differenza intenzionale: mersenne persiste un evento `TERMINE` in `StatoGara` e blocca agli inseritori la creazione e la modifica degli eventi dopo il comando amministrativo; l'amministratore può continuare a creare, revisionare ed eliminare eventi anche dopo la chiusura, per correggere eventuali errori degli inseritori | `POST /api/gare/{id}/termina` |
| Storico delle modifiche | `HistoricalRecords` su `Gara`, `Soluzione`, `Evento` e sottoclassi; `Gara.get_last_update` | Migrata per le risorse presenti in mersenne: conserva revisioni separate per consegne, jolly, problemi, parametri gara, squadre e bonus manuali, con cronologie consultabili per ciascuna di queste risorse; restano da completare soltanto eventuali differenze storiche residue | `GET /api/gare/{id}/revisioni-parametri`, `GET /api/gare/{id}/problemi/{problema_id}/revisioni-parametri`, `GET /api/gare/{id}/squadre/{squadra_id}/revisioni-parametri`, `GET /api/gare/{id}/consegne/{consegna_id}/revisioni`, `GET /api/gare/{id}/jolly/{jolly_id}/revisioni`, `GET /api/gare/{id}/bonus-manuali/{bonus_id}/revisioni` |

mersenne differenzia esplicitamente la chiusura degli inserimenti jolly dalla
fine della gara. La chiusura degli inserimenti jolly è memorizzata nella
cronologia `StatoGara` con tipo `FINE_INSERIMENTO_JOLLY`; non esiste un modello
persistente separato per questo comando. Entrambe sono comandi amministrativi:
dopo la chiusura gli
inseritori non potranno più inserire o modificare gli eventi interessati, ma
l'amministratore potrà ancora correggerli. Nel caso dei jolly, inoltre, il
moltiplicatore entra nella classifica solo dopo la chiusura degli inserimenti.
La proiezione dei jolly effettivi è centralizzata in
`persistenza.jolly.proietta_jolly`: applica l'eventuale revisione più
recente, esclude le eliminazioni e può limitare la proiezione a una sequenza
storica. Il calcolo dei punteggi non deve ricostruire autonomamente questa
logica in più punti.
Le funzioni persistenti che ricostruiscono lo stato effettivo devono stare nel
modulo persistente del tipo di evento, insieme al modello originario e al
modello della revisione. Questo è già applicato alle consegne in
`persistenza.consegna`; la stessa riorganizzazione va applicata agli altri
tipi. Le funzioni pure del dominio devono stare nello stesso modo nel modulo
del tipo, accanto ai dati originari e revisionati. I nomi delle funzioni di
proiezione devono usare il prefisso `proietta_` in entrambi i livelli, per
esempio `proietta_consegne` nei due moduli delle consegne. La proiezione delle
consegne riceve i problemi già proiettati e calcola nello stesso passaggio
l'esito di ogni risposta. Nessuna proiezione di consegne
deve essere collocata nel modulo dei problemi.
Le classi di revisione del dominio e della persistenza restano distinte anche
quando hanno gli stessi campi o valori: la persistenza converte esplicitamente
i propri modelli negli oggetti di dominio.
Il calcolo del punteggio usa direttamente gli oggetti completi prodotti da
queste proiezioni: `Consegna`, `Jolly`, `BonusManuale` e `Squadra`. Non esistono
copie ridotte degli eventi nel modulo del punteggio. In particolare, una
consegna conserva soltanto `squadra_id`; l'informazione `ospite` appartiene
alla squadra proiettata. Le funzioni di dominio ricevono l'elenco delle
squadre e costruiscono internamente un indice per identificativo soltanto
quando il calcolo lo richiede.
Gli eventi di dominio usano tutti `tempo_gara: datetime.timedelta`; i campi
`tempo_gara_millisecondi` restano confinati ai modelli persistenti e alle
risposte dell'API.

Le scelte dei jolly sono riservate fino all'evento amministrativo
`FINE_INSERIMENTO_JOLLY`, valutato nella cronologia del punto richiesto.
Prima della chiusura l'amministratore vede tutte le scelte, un inseritore vede
soltanto quelle delle squadre a lui assegnate secondo le assegnazioni correnti,
anche quando il punto richiesto è storico, e il pubblico non vede alcuna scelta.
Dopo la chiusura le scelte sono visibili a tutte le viste autorizzate
secondo le restanti regole di oscuramento. Nelle viste aggregate il campo
`ha_jolly` vale `True` o `False` quando l'informazione è visibile e `None` quando
è oscurata; gli elenchi diretti dei jolly filtrano invece completamente gli
elementi non visibili. Le cronologie dei jolly non accessibili restituiscono
`404`, senza distinguere fra identificativo inesistente e risorsa riservata.
Le proiezioni delle consegne, dei jolly e dei bonus manuali usano la stessa
chiave d'ordinamento autorevole `(tempo_gara, sequenza)`: il tempo effettivo
determina l'ordine e la sequenza globale risolve soltanto le parità.
Le proiezioni persistenti dei tre tipi ricevono `persistenza.punto_gara.PuntoGara` e devono
escludere sia gli eventi originari sia le revisioni successive alla `sequenza`
contenuta nel punto. Il punto contiene anche il `tempo` di gara autorevole
della proiezione. Il tipo persistente e quello di dominio si chiamano entrambi
`PuntoGara`, ma sono classi distinte: il primo è il risultato della risoluzione
persistente, il secondo è il punto eventualmente parziale richiesto dall'API.
Quando una richiesta per tempo deve essere convertita in una sequenza durante
una sospensione aperta, il backend usa l'inizio della sospensione: il tempo
effettivo è fermo e gli eventuali eventi amministrativi successivi durante la
pausa non vengono inclusi nella proiezione per quel tempo. Al confine di una
sospensione conclusa, la conversione inversa usa invece l'istante della
ripresa, così la proiezione comprende gli eventi fino all'ultimo istante
compatibile scelto dal backend.
Le proiezioni pure del dominio ricevono invece dalla persistenza soltanto gli
oggetti già selezionati: il filtro temporale non viene duplicato nel dominio.
Per problemi e squadre sono disponibili sia proiezioni singole sia collettive:
`proietta_problema`/`proietta_problemi` e
`proietta_squadra`/`proietta_squadre`. Le proiezioni singole limitano le query
all'elemento richiesto; quelle collettive caricano gli elementi della gara e
sono necessarie per elenchi, classifiche e controlli di numerazione. Le
revisioni persistenti sono definite nello stesso modulo del relativo modello.
In entrambi i livelli la proiezione singola precede quella collettiva. Il punto
`persistenza.punto_gara.PuntoGara` appartiene alle proiezioni persistenti: il dominio
riceve gli oggetti già filtrati e applica soltanto le revisioni ricevute.
Per la gara esiste invece una sola proiezione singola, perché il sistema gestisce
una gara alla volta: `dominio.gara.proietta_gara` e
`persistenza.gara.proietta_gara`. La configurazione proiettata non contiene
l'identificativo della gara, che appartiene al modello persistente e non ai suoi
parametri.
La stessa regola di autorizzazione è applicata alla chiusura definitiva della
gara.

Gli URL Django per questo gruppo sono `inserisci/<pk>`,
`evento/<pk>/modifica` e `evento/<pk>/elimina`.

### Specifica del calcolo del punteggio

L'analisi di `Problema`, `Risposta` e `Squadra` in `client.js` mostra che il
punteggio deve essere calcolato riproducendo una macchina a stati, non sommando
semplicemente valori indipendenti:

- per ogni problema si contano le risposte corrette e gli errori precedenti
  alla prima soluzione; il valore base cresce nel tempo fino alla soglia o al
  momento di blocco determinato dalla sequenza delle corrette;
- il bonus del problema dipende dal numero di soluzioni corrette raggiunto;
- per ogni coppia squadra-problema si distinguono prima soluzione, errori e
  consegne successive; solo la prima corretta assegna il bonus e aggiorna lo
  stato globale del problema;
- gli errori producono una penalità e possono contribuire al valore del
  problema secondo i limiti della gara;
- il jolly moltiplica il punteggio della risposta e ha una propria finestra
  temporale e uno stato per squadra;
- il punteggio per i premi è una derivazione che ignora le penalità degli
  errori, senza modificare il punteggio normale;
- il superbonus e i bonus manuali sono stato della squadra e devono essere
  ricostruiti nello stesso replay delle consegne.

Ne consegue che non tutti gli aggiornamenti devono avere lo stesso costo:

- una nuova consegna accettata, successiva all'ultimo evento dello snapshot e
  senza revisione retroattiva, può essere applicata incrementando soltanto gli
  stati coinvolti: squadra, problema e aggregati della classifica;
- una nuova consegna può richiedere un ricalcolo dal proprio punto di
  inserimento se modifica una soglia, un bonus ordinato, un jolly o un
  superbonus da cui dipendono eventi successivi;
- una modifica o eliminazione retroattiva invalida lo snapshot dal punto della
  revisione. Il ricalcolo deve propagarsi almeno a quel problema, alle squadre
  coinvolte e a tutti gli aggregati dipendenti; se l'impatto non è dimostrabile
  come locale, si deve eseguire il replay completo della gara;
- anche una modifica retroattiva ai parametri della gara invalida lo snapshot:
  per esempio, cambiare `risposta_corretta` di un problema può trasformare
  consegne precedentemente errate in corrette, o viceversa, alterando blocchi,
  bonus, penalità e classifica. I parametri devono quindi essere storicizzati
  con una versione e una sequenza, non sovrascritti senza traccia;
- una revisione dei parametri deve riferire la versione precedente che
  sostituisce; in questo modo può essere registrata oggi ma correggere
  retroattivamente lo stato storico senza introdurre una seconda sequenza
  arbitraria;
- il replay completo resta sempre il percorso autorevole per ricostruire o
  verificare uno snapshot, mentre l'aggiornamento incrementale è
  un'ottimizzazione derivata e sostituibile. Il calcolo dovrà accettare uno
  stato alla sequenza `X` e si richiede la classifica allo stato della sequenza
  `Y`: se `X < Y`, applicare gli eventi con `X < sequenza <= Y`; se `X > Y`,
  riavvolgere annullando gli eventi con `Y < sequenza <= X`; se `X == Y`, non
  applicare eventi. Se l'intervallo
  contiene una revisione che cambia l'interpretazione di eventi precedenti a
  `X`, dovrà richiedere il replay completo invece di restituire uno stato
  parzialmente aggiornato. Il calcolo dovrà accettare uno stato iniziale e una
  sequenza di transizioni, così da poter essere usato sia nel replay completo
  sia, in seguito, nell'aggiornamento incrementale. La prima implementazione
  dovrà essere una funzione pura di dominio, con test delle transizioni una
  alla volta; l'aggiornamento incrementale dovrà essere verificato
  confrontandolo con il replay completo.

La cache futura dovrà quindi memorizzare almeno un punto di sequenza, la
versione dei parametri, lo stato derivato a quel punto e il primo punto di
invalidazione. Non sarà sufficiente memorizzare soltanto la classifica finale:
una revisione di un evento o dei parametri deve poter invalidare gli stati
successivi senza perdere la cronologia immutabile.


### Contratto dell'aggiornamento incrementale

La decisione API successiva alla prima versione descritta nel commit
precedente supera la proposta di trattare l'aggiornamento soltanto come un
parametro di query. L'API pubblica è organizzata così:

```text
GET  /api/gare/{id}/classifica-unica
POST /api/gare/{id}/classifica-unica/incrementale
```

Il `GET` senza stringa di query restituisce esclusivamente lo stato corrente.
Ogni aggiornamento incrementale usa il `POST`, perché riceve un corpo
strutturato con il punto finale richiesto.

Il corpo del `POST` contiene il punto finale richiesto. Il punto può essere
parziale: `sequenza` e `tempo` possono comparire insieme, oppure uno dei due
può essere omesso. Un corpo vuoto equivale al punto finale senza coordinate
esplicite:

```json
{
  "punto_finale": {
    "sequenza": 42,
    "tempo": "00:17:35.250"
  }
}
```

`punto_finale` identifica il punto finale della proiezione e non contiene una
data e ora assoluta: `tempo` è il tempo di gara, con precisione al millisecondo,
e tiene conto delle sospensioni. Quando
sono presenti entrambe le coordinate, il server verifica che siano coerenti.
Il server calcola autonomamente lo stato autorevole al punto richiesto; il
client non invia una classifica o un altro stato derivato da considerare fonte
autorevole. I modelli Pydantic della richiesta rifiutano i campi sconosciuti,
così un payload con una struttura diversa non viene interpretato
silenziosamente come una richiesta al punto corrente.

Le eliminazioni storicizzate di problemi e squadre sono rappresentate anche
nelle viste incrementali: una risorsa presente al punto iniziale e assente al
punto finale scompare da `dati`, mentre il contratto esistente di
`elementi_modificati` e `valori_precedenti` consente al client di ricostruire
la transizione. Le scelte di jolly ancora riservate non vengono rivelate da
questa differenza.

Il corpo può contenere anche un
`punto_iniziale`, per esempio:

```json
{
  "punto_iniziale": {
    "sequenza": 20,
    "tempo": "00:10:00.000"
  },
  "punto_finale": {
    "sequenza": 25,
    "tempo": "00:12:30.000"
  }
}
```

I due punti hanno ruoli distinti. `punto_finale` è il solo punto richiesto
per il calcolo autorevole: il server deve ricostruire lo stato completo a
quel punto. `punto_iniziale` non è una classifica, non è uno snapshot fornito
dal client e non può diventare una fonte autorevole; serve soltanto a chiedere
che la risposta evidenzi le modifiche rispetto a quel punto. Il server deve
quindi verificare e risolvere autonomamente anche il punto iniziale. La
risposta dovrà comunque contenere lo stato completo a `punto_finale`, oltre
alle eventuali informazioni differenziali in un campo separato. La forma
proposta per questo campo è una lista `elementi_modificati` presente nello
stesso involucro che contiene `punto_corrente` e i dati completi. Per una
risposta dedicata a una sola vista, come `classifica-squadre` o
`punteggi-problemi`, userà sempre la sezione `dati`, perché questo è il nome
del campo che contiene la risposta completa. Per `classifica-unica`, che
contiene più viste aggregate, la stessa struttura potrà contenere più sezioni
con i nomi dei rispettivi campi:

```json
{
  "elementi_modificati": {
    "classifica_squadre": [{
      "identificatore": {"squadra_id": 7},
      "valori_precedenti": {"posizione": 2}
    }],
    "stato_problemi": [
      {
        "identificatore": {"squadra_id": 7, "problema_id": 3},
        "valori_precedenti": {"risolto": false, "risposte_errate": 1}
      }
    ]
  }
}
```

La mappa indica, per ogni sezione, quali elementi del dato completo possono
essere aggiornati o ridisegnati, con i valori precedenti dei campi cambiati;
i nuovi valori sono già presenti nei dati completi e non sostituisce
`dati` o le altre sezioni complete della risposta. Le chiavi devono essere
sufficienti a individuare univocamente gli elementi nella sezione. Per una
modifica che non può essere rappresentata localmente, il server può indicare
la sezione intera con una lista vuota. Se non sarà
possibile produrre in modo affidabile la parte differenziale, il contratto
dovrà prevedere il ritorno dello stato completo senza dati differenziali,
senza usare dati inviati dal client per alterare il calcolo.

Uno snapshot interno usato per un replay incrementale non può essere soltanto
la lista della classifica visualizzata. Deve contenere tutti i dati derivati
necessari per applicare o annullare eventi senza reinterpretare implicitamente
la cronologia:

| Componente | Contenuto necessario |
|---|---|
| Punto dello stato | Sequenza `X` e istante autorevole corrispondente |
| Configurazione effettiva | Parametri della gara proiettati a `X`, con la sequenza delle revisioni che li hanno prodotti |
| Problemi | Problemi proiettati a `X`, inclusi identificativo, numero, risposta corretta e valore iniziale |
| Squadre | Squadre proiettate a `X`, inclusi numero, stato ospite e identificativo |
| Stato per problema | Contatori globali, contatori per squadra, prima risposta corretta, soglia che arresta la crescita temporale dopo soluzioni corrette, contributi temporali e contributi per risposte errate |
| Stato per squadra | Punteggio iniziale, contributi dei problemi, penalità, bonus ordinati, superbonus e bonus manuali |
| Jolly | Jolly effettivi, squadra e problema associati, tempo di attivazione e stato della chiusura degli inserimenti |
| Spareggi e premi | Dati necessari per ricostruire l'ordinamento e l'eventuale premio, inclusa la prima risposta che lo ha prodotto |
| Invalidazione | Prima sequenza da cui una revisione modifica l'interpretazione dello stato |

Il risultato dell'operazione è uno stato completo e immutabile al punto finale
richiesto. Anche per il `POST /incrementale` il server calcola internamente lo
stato completo. Per gara, problemi, squadre, consegne, jolly e bonus manuali il
`GET` e il `POST /incrementale` restituiscono `punto_corrente` e `dati`; il
POST include inoltre il punto iniziale opzionale e, quando è presente,
`elementi_modificati["dati"]`. La classifica visualizzata sarà derivata dallo
stato completo.
Per `X < Y` il calcolo potrà applicare soltanto gli eventi nell'intervallo
`X < sequenza <= Y` se nessuna revisione nell'intervallo invalida lo stato a
`X`. Per `Y < X` gli eventi dovranno essere annullati in ordine inverso,
partendo dall'evento immediatamente precedente allo stato corrente e arrivando
fino a `Y`. Per esempio, prima si annullano le consegne successive e poi
l'attivazione di un jolly; analogamente, prima si annullano le risposte
successive e poi la prima risposta corretta. In questo modo una risposta
successiva non viene promossa mentre gli eventi che la precedono sono ancora
presenti nello stato.

Il passaggio avanti e quello indietro devono quindi essere operazioni
incrementali sullo stesso stato: se si torna da `X` a `Y` e poi si riparte da
`Y`, il nuovo avanzamento riprende esattamente da `Y`. Non si devono sottrarre
aggregati già calcolati né saltare direttamente a un altro punto temporale.

Questa ottimizzazione non deve gestire eventi retroattivi. Se un nuovo evento
o una revisione cambia l'interpretazione di un punto già superato, il replay
incrementale viene abbandonato e si usa il replay completo della cronologia,
eventualmente partendo da uno snapshot valido precedente. Una revisione
registrata nella cronologia resta comunque un evento da applicare o annullare
nella posizione della propria sequenza quando si percorre una cronologia già
stabile.

Il replay completo resta l'implementazione di riferimento. Ogni futura
funzione incrementale dovrà essere verificata confrontando il proprio stato
finale con quello prodotto dal replay completo sugli stessi eventi e allo
stesso punto `Y`.

Dopo il completamento della migrazione si lavorerà inoltre su due formati di
import/export: JSON nativo di mersenne, completo delle quattro viste derivate
dopo ogni elemento della cronologia; `classifica-unica` non viene duplicata
perché è una loro composizione; e journal compatibile soltanto con la revisione
`r25013` del sottoprogetto `mathrace-interaction`. La gestione del journal sarà
semplificata e non riprodurrà la gerarchia delle revisioni storiche. Nella
stessa fase futura si potrà duplicare ogni endpoint per
operare su una gara clone, mantenendo separati i dati e la cronologia della
gara originale.



### Distinzione tra crescita temporale, incremento per errore e penalità

Il calcolo distingue tre meccanismi. La crescita temporale usa
`blocco_incremento_punti_problema_dopo_soluzioni_corrette` per stabilire dopo
quante soluzioni corrette di squadre ufficiali si arrestano gli incrementi
automatici nel tempo. Una stessa squadra conta una sola volta e le squadre
ospiti non fanno avanzare questa soglia.

Gli errori hanno una soglia indipendente:
`blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette`
stabilisce dopo quante soluzioni corrette di squadre ufficiali cessano gli
incrementi dovuti alle risposte errate. Inoltre
`max_risposte_errate_per_squadra_per_incremento_punti_problema` limita, per
ciascuna squadra e problema, il numero di risposte errate che può aumentare il
valore del problema. Una risposta corretta ripetuta dalla stessa squadra non
fa avanzare la soglia.

Per ciascuna soglia, `None` significa assenza del limite. La soglia della
crescita temporale accetta soltanto `None` oppure un intero almeno pari a 1;
la soglia degli incrementi per errore e il limite individuale accettano anche
`0`, che disattiva il relativo incremento. La penalità
`penalita_punti_squadra_per_risposta_errata` è indipendente: si applica a ogni
risposta errata valida, anche quando quella risposta non aumenta il valore del
problema perché una soglia è stata raggiunta o perché la squadra aveva già
risolto il problema. Le revisioni dei parametri modificano retroattivamente il
replay e quindi possono cambiare i valori derivati.
| Punteggio totale della squadra | `Squadra.punteggio` | Migrata: `persistenza.punteggio.classifica_squadre_gara` ricostruisce dal replay il punteggio iniziale, i problemi, le penalità, i bonus ordinati, il superbonus, il jolly, i bonus manuali e i premi; l'ordinamento applica inoltre i criteri di spareggio configurati | `GET /api/gare/{id}/classifica-squadre` |
| Classifica e ordinamento | `Gara.classifica`, `Gara.custom_sort` | Migrata: mersenne espone una classifica backend con replay evento per evento, ordinamento deterministico, bonus, superbonus, jolly, penalità, premi e criteri di spareggio; le viste frontend storiche ancora mancanti sono elencate separatamente | `GET /api/gare/{id}/classifica-squadre` |
| Vista unificata e scorrimento | `classifica/<id>/unica`, `classifica/<id>/scorrimento`, `_mostraUnicaOScorrimento` in `client.js` | Non ancora migrata come presentazione frontend. Il backend espone già i dati da comporre: classifica totale, stato problema-squadra e contatori dettagliati per problema e squadra, inclusi jolly, penalità, bonus d'ordine e punteggio utile all'assegnazione del premio. La composizione della vista e gli aggiornamenti visuali restano da implementare | `GET /api/gare/{id}/classifica-squadre`, `GET /api/gare/{id}/stato-problemi`, `GET /api/gare/{id}/contatori-problemi` |
| Spareggi della classifica | `Gara.custom_sort`: punteggio totale, punteggio jolly, punteggi dei singoli problemi decrescenti, ID squadra | Migrata: la configurazione è persistita e revisionabile e l'ordinamento backend applica il punteggio algebrico totale e i criteri ordinari configurati. Il default è `punteggio_jolly`, `punteggi_problemi`; il sorteggio finale è automatico e si applica soltanto ai gruppi ancora in parità. Il seed usa le chiavi persistenti dedicate al sorteggio: `{chiave_sorteggio_gara}:{chiave_squadra_1,chiave_squadra_2,...}` con le chiavi ordinate, seguito da SHA-256; ogni squadra è ordinata tramite SHA-256 di `{seed_esadecimale}:{chiave_squadra}`. `punteggi_risposte_corrette` e `numero_squadra` sono criteri espliciti alternativi. | `POST /api/gare`, `POST /api/gare/{id}/revisioni-parametri`, `GET /api/gare/{id}/classifica-squadre` |

| Punteggi aggregati per problema | `Gara.punti_problemi` e `Problema.punti_base`/`bonus` | Migrata: l'endpoint espone contatori globali e per squadra, valore iniziale, incremento per risposte errate, crescita temporale, penalità, bonus ordinati, indicatore di jolly e punteggio rilevante per l'assegnazione dei premi; il jolly resta correttamente un contributo della singola squadra nel replay della classifica | `GET /api/gare/{id}/contatori-problemi`, `GET /api/gare/{id}/classifica-squadre` |
| Posizioni storiche per replay | `Gara.get_classifica_posizioni`, `passato_consegne_posizioni`, `futuro_consegne_posizioni` | Non migrata | Il replay richiede snapshot o ricalcolo deterministico; mantenere liste mutabili nel processo web non è sufficiente |
| Ora server e traslazione del replay | `ServerDate`, `ServerDateWithOffset`, `ServerDateWithoutOffset` nei template `classifiche/class_template.html` | Non migrata | Il backend deve essere l'unica fonte dell'ora e deve validare gli intervalli di replay |
| Normalizzazione degli eventi oltre il termine | costruttori `Consegna` e `Bonus`, che spostano gli eventi oltre `gara.fine` alla fine della gara | Differenza intenzionale: in mersenne la durata nominale limita la crescita del punteggio ma non chiude la gara; le consegne successive sono ammesse fino al comando esplicito di chiusura e conservano il loro tempo reale | `POST /api/gare/{id}/squadre/{squadra_id}/consegne`, `POST /api/gare/{id}/termina` |



## 5. Classifiche, stato e visualizzazioni

I criteri di spareggio disponibili sono:

| Criterio | Significato | Direzione | Disponibilità |
| --- | --- | --- | --- |
| `punteggio_jolly` | Punteggio del problema scelto come jolly, con bonus e penalità | Maggiore prima | Disponibile |
| `punteggi_problemi` | Contributi dei problemi della squadra, dal maggiore al minore | Maggiore prima | Disponibile |
| `punteggi_risposte_corrette` | Punteggi delle singole risposte corrette, dal maggiore al minore | Maggiore prima | Disponibile |
| `numero_problemi_risolti` | Numero di problemi risolti | Maggiore prima | Disponibile |
| `numero_risposte_errate` | Numero di risposte errate | Minore prima | Disponibile |
| `numero_squadra` | Numero corrente della squadra | Minore prima | Disponibile |
| Sorteggio finale automatico | Ordinamento stabile del gruppo ancora pari | Digest SHA-256 | Sempre disponibile |

| Funzionalità | Implementazione in `turing-dmf` | Stato | Endpoint mersenne |
|---|---|---|---|
| Classifica ordinata delle squadre | `ClassificaView`, template `classifiche/squadre.html` | Migrata nel backend per le componenti modellate: mersenne espone punteggio iniziale, contributi dei problemi, penalità, bonus, superbonus, premi e spareggi configurabili. Il `GET` restituisce lo stato corrente; il `POST /incrementale` riceve `punto_finale` e il punto iniziale opzionale, restituendo stato completo e differenziale. L'oscuramento pubblico usa `durata_oscuramento_secondi` e si applica a tutte le viste pubbliche di lettura della gara; inseritori e amministratore continuano a vedere i dati. Restano il confronto storico finale e il frontend | `GET /api/gare/{id}/classifica-squadre`, `POST /api/gare/{id}/classifica-squadre/incrementale` |
| Oscuramento delle viste pubbliche | Regole di pubblicazione della gara e viste di eventi/classifiche | Migrata: durante la finestra definita da `durata_oscuramento_secondi`, tutte le viste pubbliche di lettura della gara rispondono `409`, comprese viste aggregate, eventi e cronologie delle revisioni; inseritori e amministratore continuano a poterle consultare. Il replay storico verso un punto precedente alla finestra resta consentito; dopo l'evento `TERMINE` i dati finali tornano pubblici | Tutti gli endpoint `GET` e `POST /incrementale` di lettura della gara |
| Punteggio totale di ogni squadra | `ClassificaView` e funzioni di calcolo in `views.py` | Migrata per le componenti già presenti in mersenne: dominio e persistenza conservano il punteggio totale algebrico, incluse tutte le penalità anche quando il risultato è negativo. L'API restituisce invece `max(0, punteggio_algebrico)`. L'ordinamento usa sempre prima il punteggio algebrico decrescente: due squadre che visualizzano entrambe zero non sono necessariamente a pari merito; solo se coincidono anche i punteggi algebrici si applicano gli altri criteri di spareggio configurati. Il troncamento non si applica ai singoli contributi né ai relativi criteri di spareggio; le visualizzazioni storiche mancanti sono documentate separatamente | `GET /api/gare/{id}/classifica-squadre` |
| Punteggio del singolo problema | `PuntiProblemiView`, template `classifiche/punti_problemi.html` | Migrata per il backend: i contributi per problema sono calcolati dal dominio e restituiti dai contatori e dai punteggi aggregati, inclusi penalità, bonus ordinati, indicatore di jolly e, soltanto se è configurato un criterio di assegnazione, il punteggio rilevante per il premio. Questo punteggio è quello maturato al momento della prima risposta corretta, include il moltiplicatore del jolly sul valore del problema e sul bonus d'ordine se il jolly era già attivo in quel momento, mentre le penalità degli eventi successivi alla selezione sono moltiplicate separatamente; non usa il valore corrente del problema. Resta da completare soltanto la modalità di presentazione storica dedicata | `GET /api/gare/{id}/contatori-problemi`, `GET /api/gare/{id}/punteggi-problemi` |
| Spareggio nell'assegnazione del premio | criterio `migliore_risposta_esclusa_prima_classificata` e ordinamento della classifica | Migrata: se più squadre hanno lo stesso punteggio utile per il premio, prevale quella che ha consegnato per prima la risposta che ha prodotto quel punteggio; il caso è verificato da `test_premio_a_parita_va_alla_risposta_consegnata_prima` | `GET /api/gare/{id}/classifica-squadre` |
| Stato di risoluzione dei problemi | `StatoProblemiView`, template `classifiche/stato_problemi.html` | Migrata nel backend: mersenne espone per ogni coppia problema-squadra lo stato di risoluzione, le risposte errate e la presenza del jolly, anche nel replay storico; resta il frontend | `GET /api/gare/{id}/stato-problemi` |
| Contatori di risposte corrette ed errate per problema | calcolo nella classifica e stato dei problemi | Migrata nel backend: replay puro in `dominio.punteggio`, contatori globali distinti dai contributi individuali delle squadre ospiti, limite di replay coerente e uso delle proiezioni condivise; resta il confronto storico finale | `GET /api/gare/{id}/contatori-problemi`, `GET /api/gare/{id}/classifica-squadre`, `GET /api/gare/{id}/classifica-unica` |
| Valore del problema in base agli errori | `Problema.punti_base` e aggiornamento per errori | Migrata nel backend per le regole attuali: il dominio separa valore iniziale, incremento per errori e crescita temporale, applicandoli nei contatori e nel replay della classifica | `GET /api/gare/{id}/contatori-problemi`, `GET /api/gare/{id}/classifica-squadre` |
| Vista unificata | `UnicaView`, template `classifiche/unica.html` | Backend migrato: usa `classifica-unica`, che restituisce classifica, stato squadra-problema, contatori e punteggi dei problemi usando una sola sequenza di snapshot; il `GET` restituisce lo stato corrente e il `POST /incrementale` riceve `punto_finale` e il punto iniziale opzionale, restituendo stato completo e differenziale; la vista pubblica rispetta l'oscuramento comune alle altre viste; restano da migrare il template e la composizione frontend | `GET /api/gare/{id}/classifica-unica`, `POST /api/gare/{id}/classifica-unica/incrementale` |
| Scorrimento della classifica | `ScorrimentoView`, template `classifiche/scorrimento.html` | Backend migrato: usa lo stesso payload di `classifica-unica` e cambia soltanto ordine e modalità di presentazione; restano da migrare il template e la composizione frontend | `GET /api/gare/{id}/classifica-unica` |
| Cronaca degli eventi | `StatusView`, `Gara.get_eventi_recenti`, template `classifiche/replay_control.html` | Non migrata | Nessuno |
| Aggiornamento incrementale di una gara | `StatusView`, parametri `last_consegna_id`, `last_jolly_id`, `last_bonus_id` | Migrata nel backend per il calcolo a sequenza o tempo di gara: le viste aggregate ricostruiscono gara, problemi, squadre, consegne, jolly, bonus manuali, classifica, contatori, stato dei problemi e premi fino al punto finale richiesto. Gli endpoint `POST /incrementale` ricevono il punto finale e il punto iniziale opzionale e restituiscono stato completo e differenziale; resta da completare la cronologia/export | Endpoint `POST /incrementale` delle risorse e viste aggregate |
| Filtraggio degli eventi per amministratore | `Gara.get_all_eventi`, `QueryForm`, `QueryView` | Non migrata | Nessuno |
| Aggiornamento incrementale dello stato | `Gara.get_last_update`, `StatusView`, URL `status/<pk>` | Non migrata | Nessuno |

Gli URL principali sono `classifica/<pk>/squadre`,
`classifica/<pk>/problemi`, `classifica/<pk>/stato`,
`classifica/<pk>/unica`, `classifica/<pk>/scorrimento`, `status/<pk>` e
`query/<pk>`.

## 6. Utenti, ruoli e autorizzazioni

| Funzionalità | Implementazione in `turing-dmf` | Stato | Endpoint mersenne |
|---|---|---|---|
| Modello utente Django esteso | `engine.models.User`, campo `gender` | Parziale: esiste `persistenza.utente.Utente`, ma manca il campo `gender` e il modello non copre ancora tutti i ruoli Turing | Nessuno |
| Registrazione utente | `SignUpForm`, `SignUpView` | Non migrata | Nessuno |
| Chiusura configurabile della registrazione | `SignUpClosedView`, `settings.REGISTRATION_OPEN` | Non migrata | Nessuno |
| Login, logout e gestione password | URL `accounts/`, viste auth Django e template `registration/` | Parziale: mersenne implementa soltanto il login con token bearer | `POST /api/autenticazione/login` |
| Superutente/amministratore | `createsu.Command`, permessi Django, `User.can_administrate` | Parziale: mersenne crea l'utente `admin`, ma non ha ancora l'intero sistema di permessi Django | Nessuno |
| Amministratore della singola gara | `Gara.admin`, `User.can_administrate` | Non migrata: mersenne usa per ora un amministratore globale | Nessuno |
| Inseritore | `Gara.inseritori`, `User.is_inseritore` | Parziale: mersenne ha il ruolo e le associazioni a gare e squadre, ma il modello dei permessi non coincide ancora con quello storico | `PUT /api/gare/{id}/inseritori/{nome_utente}`, `GET /api/gare/assegnate` |
| Operatività dell'inseritore sulle squadre | In Turing è distribuita tra `Squadra.consegnatore`, `User.is_consegnatore` e i permessi di inserimento; in mersenne il ruolo inseritore sostituisce il consegnatore | Parziale: l'inseritore può operare sulle squadre assegnate e più inseritori possono condividere una squadra, ma il confronto completo con i permessi storici non è concluso | `POST /api/gare/{id}/squadre/{squadra_id}/consegne`, `POST /api/gare/{id}/squadre/{squadra_id}/jolly` |
| Permesso di inserire per una gara | `User.can_insert_gara`, `CheckPermissionsMixin` | Parziale: l'associazione dell'inseritore alla gara è verificata negli endpoint operativi, ma manca ancora il modello completo dei permessi storici | `PUT /api/gare/{id}/inseritori/{nome_utente}`, `GET /api/gare/assegnate` |
| Permesso di inserire per una squadra | `User.can_insert_squadra`, `Gara.get_squadre_inseribili` | Parziale: gli endpoint operativi verificano l'associazione dell'inseritore alla squadra | `POST /api/gare/{id}/squadre/{squadra_id}/consegne`, `POST /api/gare/{id}/squadre/{squadra_id}/jolly` |
| Permesso di modificare/eliminare eventi | `User.can_edit_or_delete`, `ModificaEventoView`, `EliminaEventoView` | Parziale: mersenne distingue modifica ed eliminazione; l'inseritore modifica solo i propri eventi assegnati, mentre l'eliminazione è riservata all'amministratore | `POST /api/gare/{id}/consegne/{consegna_id}/revisioni`, `POST /api/gare/{id}/jolly/{jolly_id}/revisioni`, `POST /api/gare/{id}/bonus-manuali/{bonus_id}/revisioni`, `DELETE /api/gare/{id}/jolly/{jolly_id}`, `DELETE /api/gare/{id}/bonus-manuali/{bonus_id}` |
| Riservatezza dei dati delle consegne | dati della risposta nei template e nelle viste degli eventi | Migrata: il pubblico può vedere l'esito `corretta`, ma non `risposta_consegnata` né l'identità dell'inseritore; inseritori e amministratore possono vedere i dati riservati | `GET /api/gare/{id}/consegne`, `GET /api/gare/{id}/consegne/{consegna_id}/revisioni` |

## 7. Form, amministrazione e interfaccia web

| Funzionalità | Implementazione in `turing-dmf` | Stato | Endpoint mersenne |
|---|---|---|---|
| Home e lista delle gare | `IndexView`, `context_processors.gare`, `templates/index.html` | Non migrata | Nessuno |
| Pagina informativa | `AboutView`, `templates/about.html` | Non migrata | Nessuno |
| Visualizzazione dell'ora | `NowView`, `templates/now.html` | Non migrata | Nessuno |
| Form multi-valore per interi | `IntegerMultiField` in `formfields.py` | Non migrata | Nessuno |
| Validazione di risposte e parametri | `RispostaEsattaFormSet`, `BaseSquadraFormSet`, `InserimentoForm`, `ModificaGaraForm` | Non migrata | Nessuno |
| Pannello amministrativo Django | `engine.admin` e classi `GaraAdmin`, `SquadraAdmin`, `SoluzioneAdmin`, `ConsegnaAdmin`, `JollyAdmin`, `BonusAdmin`, `MyUserAdmin` | Non migrata | Nessuno |
| Filtri nel pannello amministrativo | `GaraFilter`, `SquadraFilter`, `ProblemaFilter` | Non migrata | Nessuno |
| Messaggi e pagine di errore | middleware Django, `templates/403.html`, messaggi delle viste | Non migrata | Nessuno |
| CSS, JavaScript e librerie frontend | `engine/static/`, Bootstrap, jQuery, DataTables, Chart.js, Font Awesome | Non migrata | Nessuno |

Questa sezione è intenzionalmente marcata come non migrata anche quando una
funzionalità potrebbe essere sostituita in futuro da un client più semplice:
non esiste ancora un endpoint FastAPI equivalente.

## 8. Import/export, gestione operativa e deployment

| Funzionalità | Implementazione in `turing-dmf` | Stato | Endpoint mersenne |
|---|---|---|---|
| Creazione del superutente da comando | `engine.management.commands.createsu.Command` | Non migrata | Nessuno |
| Importazione delle squadre da CSV | `engine.management.commands.load_teams.Command` | Non migrata | Nessuno |
| Importazione completa di una gara JSON | `mersenne_backend.io.importazione_json` | Implementata come servizio interno transazionale; valida il JSON nativo, ricostruisce gli eventi persistenti, rigenera i virtuali e verifica le proiezioni prima del commit. Il JSON storico di Turing non è migrato | Nessuno |
| Esportazione completa di una gara JSON | `mersenne_backend.io.esportazione_json` | Implementata come servizio interno: il JSON nativo contiene dati logici senza ID del database, eventi persistenti, revisioni, virtuali di avanzamento tempo e quattro viste complete dopo ogni elemento. `classifica-unica` non è duplicata perché è una loro composizione | Nessuno |
| Gestione di file dei testi dei problemi | `get_file_path`, `UploadGaraForm`, `CreaGaraForm._read_text_upload` | Non migrata | Nessuno |
| Database SQLite locale | `Turing.settings.DATABASES` | Supportato solo per i test di mersenne, con database in memoria; non è il database applicativo previsto | Nessuno |
| Database PostgreSQL configurabile | `Turing.settings.DATABASES`, variabili `RDS_*` | Supportato nel backend mersenne tramite `DATABASE_URL` costruita dalla configurazione `POSTGRES_*` e Compose; restano soltanto il deployment completo e il confronto con la configurazione Turing | Nessuno |
| Logging con indirizzo IP | `IPAddressFilter`, `LOGGING` in `Turing/settings.py` | Non migrata | Nessuno |
| Containerizzazione Docker | `docker/Dockerfile` e script in `docker/` | Non migrata | Nessuno |

### Specifica del JSON nativo di mersenne

Il JSON nativo deve rappresentare il modello logico della gara, non la
struttura fisica del database. È un formato pensato anche per un futuro
reimport in un database diverso: gli identificativi delle righe Tortoise non
devono quindi essere esportati, perché cambierebbero durante il reimport.

Il documento contiene questi campi principali:

- `formato`, con valore costante `mersenne`;
- `versione_formato`, che identifica la versione dello schema JSON;
- `esportato_il`, timestamp dell'esportazione, utile per audit ma ignorato nel
  reimport;
- `modalita`, con valore `completo` oppure `incrementale`;
- `punto_finale`, il punto risolto `Y`, e, nella modalità incrementale,
  `punto_iniziale`, il punto risolto `X`;
- `gara`, con nome, `chiave_sorteggio` persistente e configurazione iniziale
  completa;
- `squadre`, con `chiave_sorteggio` persistente e valori iniziali;
- `problemi`, con valori iniziali;
- `cronologia`, unica lista ordinata degli eventi e dei risultati derivati.

Il documento non deve contenere password, token o altri dati di autenticazione.
Gli autori originali non vengono esportati. L'utente autenticato che importa
il documento diventa autore di tutti gli eventi importati.

Gli oggetti gara, squadra e problema devono avere un `riferimento` logico
locale al documento, per esempio `gara-1`, `squadra-1` e `problema-1`. Questi
`riferimenti` non sono le chiavi di sorteggio: la `chiave_sorteggio` della gara
e quella di ogni squadra sono interi positivi, indipendenti dagli ID ORM, dai
riferimenti logici e dai numeri revisionabili. La chiave della gara è
persistente e quella delle squadre è unica nella gara, anche per risorse
eliminate logicamente; entrambe restano immutate nelle revisioni e nel reset,
e sono dati sorgente obbligatori dell'import/export, non dati derivati.
Questi riferimenti sostituiscono rispettivamente `gara_id`, `squadra_id` e
`problema_id`. Al reimport vengono tradotti nei nuovi identificativi del
database mediante una mappa interna.

Le `chiave_sorteggio` sono interi positivi compresi fra `1` e
`2147483647`, estremi inclusi. La chiave della gara non è globalmente unica;
le chiavi delle squadre sono uniche nella gara e non vengono riutilizzate,
anche dopo un'eliminazione logica.

La gara contiene:

- `riferimento`;
- `nome`;
- `configurazione_iniziale`, con tutti i parametri effettivi della gara,
  compreso `max_risposte_errate_per_squadra_per_incremento_punti_problema`.

Le revisioni non sono duplicate nelle sezioni delle risorse: la cronologia è
l'unica fonte autorevole e contiene gli snapshot completi delle revisioni.

Ogni squadra contiene:

- `riferimento`;
- `num` iniziale;
- `nome` iniziale;
- `ospite` iniziale;
- `sequenza_creazione`, cioè l'ultima sequenza persistente raggiunta prima
  della creazione;
- `tempo_creazione`, tempo di gara al momento della creazione, nullo se la
  gara non era ancora iniziata;
- le revisioni sono nella cronologia e contengono lo snapshot completo
  risultante, mantenendo il riferimento al predecessore;
- il numero della definizione originaria resta distinto dal numero effettivo
  risultante dalle revisioni.

Ogni problema contiene:

- `riferimento`;
- `num` iniziale;
- `nome` iniziale;
- `risposta_corretta` iniziale;
- `valore_iniziale` iniziale;
- `sequenza_creazione` e `tempo_creazione`, con la stessa semantica della
  squadra;
- le revisioni sono nella cronologia e contengono lo snapshot completo
  risultante, mantenendo i predecessori tipizzati.

Il campo derivato `corretta` delle consegne non è un dato sorgente da usare per
ricostruire la gara: deve essere ricalcolato usando la risposta corretta
effettiva del problema. Va comunque esportato dentro l'evento consegna perché
è utile nella lettura dell'export e permette di confrontare il risultato
ricalcolato durante il reimport.

La lista `cronologia` contiene in un’unica sequenza:

- eventi persistenti;
- revisioni persistenti;
- eventi di stato della gara, cioè avvio, sospensione, ripresa e termine;
- eventi virtuali di avanzamento del tempo.

Ogni elemento della lista contiene soltanto:

- `evento`, con i dati dell'evento;
- `classifica_squadre`, completa dopo l'evento;
- `stato_problemi`, completo dopo l'evento;
- `contatori_problemi`, completi dopo l'evento;
- `punteggi_problemi`, completi dopo l'evento.

Non deve esserci un campo `ordine`: la posizione nella lista è già l'ordine
della cronologia. La `sequenza` resta dentro gli eventi persistenti perché è un
dato semantico della gara, usato per replay, revisioni e numero di protocollo.
Gli eventi virtuali non ricevono una sequenza globale artificiale.

Una consegna contiene:

- `riferimento` logico;
- `sequenza`;
- `consegnata_il`, cioè l'istante originale di registrazione;
- riferimenti logici a squadra e problema;
- `risposta_consegnata`;
- `tempo_gara` in millisecondi o nella rappresentazione testuale equivalente.

Non contiene `creata_il`: il modello persistente della consegna ha soltanto
`consegnata_il`, che è anche il timestamp dell'evento originale. Una revisione
di consegna contiene invece `creata_il`, perché indica quando la revisione è
stata registrata, e può modificare retroattivamente risposta e tempo di gara.

Un jolly contiene riferimento, sequenza, `creato_il`, riferimenti a
squadra e problema e `tempo_gara`. Un bonus manuale contiene riferimento,
sequenza, `creato_il`, riferimento alla squadra, punti e `tempo_gara`.
Le rispettive revisioni contengono inoltre il tipo di operazione e il
riferimento logico all'oggetto revisionato. Le eliminazioni sono eventi di
revisione logica e non rimuovono l'evento originario dal JSON.

Gli eventi di stato contengono `tipo`, `sequenza` e `avvenuto_il`. Le date
originali devono essere mantenute: durante il reimport non possono essere
sostituite con la data e l'ora del reimport, perché ciò modificherebbe tempo di
gara, ordine e classifiche.

Gli eventi virtuali di avanzamento tempo contengono `tipo`, con valore
`avanzamento_tempo`, e `tempo_gara`. Sono generati durante l'esportazione a
ogni periodo di incremento previsto dalla configurazione effettiva. Non hanno
ID database, `creata_il` o sequenza globale persistente. Se una revisione
modifica l'intervallo o il valore dell'incremento, gli eventi virtuali vengono
rigenerati con i nuovi parametri durante il replay e non vengono trattati come
righe persistenti da conservare o cancellare.

L'aggiunta di una squadra o di un problema durante una gara è ammessa soltanto
come operazione eccezionale e non viene trasformata in un evento autonomo di
creazione. La squadra o il problema vengono quindi aggiunti direttamente ai
dati iniziali persistenti, mentre le modifiche successive restano revisioni.
I metadati `sequenza_creazione` e `tempo_creazione` conservano comunque il
punto di creazione rappresentabile, senza consumare una sequenza persistente;
non si inventa un evento autonomo per la creazione.

Le quattro viste derivate associate a ciascun elemento della cronologia sono
complete, non differenziali. La classifica unica non viene esportata perché è
una composizione di classifica squadre, stato problemi, contatori problemi e
punteggi problemi e può essere ricostruita senza duplicare dati.

Esempio canonico completo: definizioni iniziali, cronologia unica, eventi persistenti e virtuali, e quattro viste derivate **complete dopo ogni elemento**. I dati delle viste sono calcolati dalle funzioni pure del dominio; l’import usa i dati sorgente e verifica le viste ricalcolandole. Lo stesso scenario è serializzato nel journal mersenne esteso più avanti.

```json
{
  "formato": "mersenne",
  "versione_formato": 1,
  "esportato_il": "2030-01-01T00:04:30Z",
  "modalita": "completo",
  "punto_finale": {
    "sequenza": 27,
    "tempo": "00:04:00.000"
  },
  "gara": {
    "riferimento": "gara:1",
    "chiave_sorteggio": 101,
    "nome": "Gara canonica",
    "configurazione_iniziale": {
      "durata_secondi": 300,
      "durata_crescita_secondi": 240,
      "durata_oscuramento_secondi": 0,
      "intervallo_incremento_punti_problema_secondi": 30,
      "incremento_punti_problema_per_intervallo": 2,
      "blocco_incremento_punti_problema_dopo_soluzioni_corrette": 2,
      "incremento_punti_problema_per_risposta_errata": 3,
      "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette": 1,
      "max_risposte_errate_per_squadra_per_incremento_punti_problema": 1,
      "penalita_punti_squadra_per_risposta_errata": 10,
      "bonus_punti_per_ordine_risposte_corrette": [
        20,
        15,
        10
      ],
      "bonus_punti_per_soluzione_completa": [
        50,
        40
      ],
      "criteri_spareggio": [
        "punteggio_jolly",
        "punteggi_problemi",
        "numero_squadra"
      ],
      "punti_iniziali_squadra": null,
      "moltiplicatore_jolly": 2,
      "criterio_assegnazione_premi": null
    }
  },
  "squadre": [
    {
      "riferimento": "squadra:origine:1",
      "chiave_sorteggio": 1,
      "num": 1,
      "nome": "Squadra Alfa",
      "ospite": false,
      "sequenza_creazione": 0,
      "tempo_creazione": null
    },
    {
      "riferimento": "squadra:origine:2",
      "chiave_sorteggio": 2,
      "num": 2,
      "nome": "Squadra Beta",
      "ospite": false,
      "sequenza_creazione": 0,
      "tempo_creazione": null
    },
    {
      "riferimento": "squadra:origine:3",
      "chiave_sorteggio": 3,
      "num": 3,
      "nome": "Squadra Ospite",
      "ospite": true,
      "sequenza_creazione": 0,
      "tempo_creazione": null
    }
  ],
  "problemi": [
    {
      "riferimento": "problema:origine:1",
      "num": 1,
      "nome": "Problema 1",
      "risposta_corretta": 1234,
      "valore_iniziale": 20,
      "sequenza_creazione": 0,
      "tempo_creazione": null
    },
    {
      "riferimento": "problema:origine:2",
      "num": 2,
      "nome": "Problema 2",
      "risposta_corretta": 2345,
      "valore_iniziale": 20,
      "sequenza_creazione": 0,
      "tempo_creazione": null
    }
  ],
  "cronologia": [
    {
      "evento": {
        "tipo": "avvio",
        "persistente": true,
        "sequenza": 1,
        "punto": {
          "sequenza": 1,
          "tempo": "00:00:00.000"
        },
        "tempo_registrazione": "00:00:00.000",
        "creato_il": "2030-01-01T00:00:00Z",
        "stato": "avvio",
        "avvenuto_il": "2030-01-01T00:00:00Z",
        "tempo_gara": "00:00:00.000"
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 20,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 20,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 20,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 0,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 0,
          "per_squadra": {}
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 0,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 0,
          "per_squadra": {}
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 20,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 20,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "sospensione",
        "persistente": true,
        "sequenza": 2,
        "punto": {
          "sequenza": 2,
          "tempo": "00:00:20.000"
        },
        "tempo_registrazione": "00:00:20.000",
        "creato_il": "2030-01-01T00:00:20Z",
        "stato": "sospensione",
        "avvenuto_il": "2030-01-01T00:00:20Z",
        "tempo_gara": "00:00:20.000"
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 20,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 20,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 20,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 0,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 0,
          "per_squadra": {}
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 0,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 0,
          "per_squadra": {}
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 20,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 20,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "ripresa",
        "persistente": true,
        "sequenza": 3,
        "punto": {
          "sequenza": 3,
          "tempo": "00:00:20.000"
        },
        "tempo_registrazione": "00:00:20.000",
        "creato_il": "2030-01-01T00:00:50Z",
        "stato": "ripresa",
        "avvenuto_il": "2030-01-01T00:00:50Z",
        "tempo_gara": "00:00:20.000"
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 20,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 20,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 20,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 0,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 0,
          "per_squadra": {}
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 0,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 0,
          "per_squadra": {}
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 20,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 20,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "consegna",
        "persistente": true,
        "sequenza": 4,
        "punto": {
          "sequenza": 4,
          "tempo": "00:01:10.000"
        },
        "tempo_registrazione": "00:01:10.000",
        "consegnata_il": "2030-01-01T00:01:40Z",
        "riferimento": "consegna:PROT:4",
        "squadra": "squadra:origine:1",
        "problema": "problema:origine:1",
        "risposta_consegnata": 9999,
        "tempo_gara": "00:01:10.000",
        "corretta": false
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 20,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 20,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": -10,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 10,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 1,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 0,
          "risposte_errate": 1,
          "incremento_punti_per_risposte_errate": 3,
          "crescita_punti_per_tempo": 4,
          "per_squadra": {
            "squadra:origine:1": {
              "risposte_corrette": 0,
              "risposte_errate": 1,
              "punti_problema": 0,
              "penalita_punti_per_risposte_errate": -10,
              "sequenza_prima_risposta_corretta": null,
              "bonus_punti_per_ordine_risposte_corrette": 0,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 0,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 4,
          "per_squadra": {}
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 27,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 24,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "consegna",
        "persistente": true,
        "sequenza": 5,
        "punto": {
          "sequenza": 5,
          "tempo": "00:01:20.000"
        },
        "tempo_registrazione": "00:01:20.000",
        "consegnata_il": "2030-01-01T00:01:50Z",
        "riferimento": "consegna:PROT:5",
        "squadra": "squadra:origine:2",
        "problema": "problema:origine:1",
        "risposta_consegnata": 1234,
        "tempo_gara": "00:01:20.000",
        "corretta": true
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 27,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 67,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 20,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": -10,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 10,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 1,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 1,
          "incremento_punti_per_risposte_errate": 3,
          "crescita_punti_per_tempo": 4,
          "per_squadra": {
            "squadra:origine:1": {
              "risposte_corrette": 0,
              "risposte_errate": 1,
              "punti_problema": 0,
              "penalita_punti_per_risposte_errate": -10,
              "sequenza_prima_risposta_corretta": null,
              "bonus_punti_per_ordine_risposte_corrette": 0,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 27,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 0,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 4,
          "per_squadra": {}
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 27,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 24,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "consegna",
        "persistente": true,
        "sequenza": 6,
        "punto": {
          "sequenza": 6,
          "tempo": "00:01:30.000"
        },
        "tempo_registrazione": "00:01:30.000",
        "consegnata_il": "2030-01-01T00:02:00Z",
        "riferimento": "consegna:PROT:6",
        "squadra": "squadra:origine:3",
        "problema": "problema:origine:2",
        "risposta_consegnata": 2345,
        "tempo_gara": "00:01:30.000",
        "corretta": true
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 29,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 69,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 26,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 66,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": -10,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 10,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 1,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 1,
          "incremento_punti_per_risposte_errate": 3,
          "crescita_punti_per_tempo": 6,
          "per_squadra": {
            "squadra:origine:1": {
              "risposte_corrette": 0,
              "risposte_errate": 1,
              "punti_problema": 0,
              "penalita_punti_per_risposte_errate": -10,
              "sequenza_prima_risposta_corretta": null,
              "bonus_punti_per_ordine_risposte_corrette": 0,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 29,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 0,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 6,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 26,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 29,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 26,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "jolly",
        "persistente": true,
        "sequenza": 7,
        "punto": {
          "sequenza": 7,
          "tempo": "00:01:50.000"
        },
        "tempo_registrazione": "00:01:50.000",
        "creato_il": "2030-01-01T00:02:20Z",
        "riferimento": "jolly:PROT:7",
        "riferimento_evento_originale": "jolly:PROT:7",
        "squadra": "squadra:origine:1",
        "problema": "problema:origine:2",
        "tempo_gara": "00:01:50.000"
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 29,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 69,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 26,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 66,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": -10,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 10,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 1,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": true,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 1,
          "incremento_punti_per_risposte_errate": 3,
          "crescita_punti_per_tempo": 6,
          "per_squadra": {
            "squadra:origine:1": {
              "risposte_corrette": 0,
              "risposte_errate": 1,
              "punti_problema": 0,
              "penalita_punti_per_risposte_errate": -10,
              "sequenza_prima_risposta_corretta": null,
              "bonus_punti_per_ordine_risposte_corrette": 0,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 29,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 0,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 6,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 26,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 29,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 26,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "fine_inserimento_jolly",
        "persistente": true,
        "sequenza": 8,
        "punto": {
          "sequenza": 8,
          "tempo": "00:01:55.000"
        },
        "tempo_registrazione": "00:01:55.000",
        "creato_il": "2030-01-01T00:02:25Z",
        "stato": "fine_inserimento_jolly",
        "avvenuto_il": "2030-01-01T00:02:25Z",
        "tempo_gara": "00:01:55.000"
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 29,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 69,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 26,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 66,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": -10,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 10,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 1,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": true,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 1,
          "incremento_punti_per_risposte_errate": 3,
          "crescita_punti_per_tempo": 6,
          "per_squadra": {
            "squadra:origine:1": {
              "risposte_corrette": 0,
              "risposte_errate": 1,
              "punti_problema": 0,
              "penalita_punti_per_risposte_errate": -10,
              "sequenza_prima_risposta_corretta": null,
              "bonus_punti_per_ordine_risposte_corrette": 0,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 29,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 0,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 6,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 26,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 29,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 26,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "avanzamento_tempo",
        "persistente": false,
        "sequenza": null,
        "punto": {
          "sequenza": 8,
          "tempo": "00:02:00.000"
        },
        "operazione": "avanzamento_tempo",
        "punto_richiesto": {
          "sequenza": 8,
          "tempo": "00:02:00.000"
        },
        "tempo_gara": "00:02:00.000",
        "periodo_incremento": 4
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 31,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 71,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 28,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 68,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": -10,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 10,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 1,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": true,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 1,
          "incremento_punti_per_risposte_errate": 3,
          "crescita_punti_per_tempo": 8,
          "per_squadra": {
            "squadra:origine:1": {
              "risposte_corrette": 0,
              "risposte_errate": 1,
              "punti_problema": 0,
              "penalita_punti_per_risposte_errate": -10,
              "sequenza_prima_risposta_corretta": null,
              "bonus_punti_per_ordine_risposte_corrette": 0,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 31,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 0,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 8,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 28,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 31,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 28,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "consegna",
        "persistente": true,
        "sequenza": 9,
        "punto": {
          "sequenza": 9,
          "tempo": "00:02:10.000"
        },
        "tempo_registrazione": "00:02:10.000",
        "consegnata_il": "2030-01-01T00:02:40Z",
        "riferimento": "consegna:PROT:9",
        "squadra": "squadra:origine:1",
        "problema": "problema:origine:2",
        "risposta_consegnata": 2345,
        "tempo_gara": "00:02:10.000",
        "corretta": true
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 56,
          "penalita_punti_per_risposte_errate": -10,
          "bonus_punti_per_ordine_risposte_corrette": 40,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 106,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 31,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 71,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 28,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 68,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 1,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": true,
          "jolly_utilizzato": true
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 1,
          "incremento_punti_per_risposte_errate": 3,
          "crescita_punti_per_tempo": 8,
          "per_squadra": {
            "squadra:origine:1": {
              "risposte_corrette": 0,
              "risposte_errate": 1,
              "punti_problema": 0,
              "penalita_punti_per_risposte_errate": -10,
              "sequenza_prima_risposta_corretta": null,
              "bonus_punti_per_ordine_risposte_corrette": 0,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 31,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 8,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 28,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 56,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 40,
              "ha_jolly": true,
              "jolly_utilizzato": true,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 31,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 28,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "bonus_manuale",
        "persistente": true,
        "sequenza": 10,
        "punto": {
          "sequenza": 10,
          "tempo": "00:02:15.000"
        },
        "tempo_registrazione": "00:02:15.000",
        "creato_il": "2030-01-01T00:02:45Z",
        "riferimento": "bonus-manuale:PROT:10",
        "riferimento_evento_originale": "bonus-manuale:PROT:10",
        "squadra": "squadra:origine:1",
        "punti": 5,
        "tempo_gara": "00:02:15.000"
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 56,
          "penalita_punti_per_risposte_errate": -10,
          "bonus_punti_per_ordine_risposte_corrette": 40,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 5,
          "punteggio_totale": 111,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 31,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 71,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 28,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 68,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 1,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": true,
          "jolly_utilizzato": true
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 1,
          "incremento_punti_per_risposte_errate": 3,
          "crescita_punti_per_tempo": 8,
          "per_squadra": {
            "squadra:origine:1": {
              "risposte_corrette": 0,
              "risposte_errate": 1,
              "punti_problema": 0,
              "penalita_punti_per_risposte_errate": -10,
              "sequenza_prima_risposta_corretta": null,
              "bonus_punti_per_ordine_risposte_corrette": 0,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 31,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 8,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 28,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 56,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 40,
              "ha_jolly": true,
              "jolly_utilizzato": true,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 31,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 28,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "revisione_consegna",
        "persistente": true,
        "sequenza": 11,
        "punto": {
          "sequenza": 11,
          "tempo": "00:02:30.000"
        },
        "tempo_registrazione": "00:02:30.000",
        "creata_il": "2030-01-01T00:03:00Z",
        "riferimento_revisione_precedente": "PROT:4",
        "riferimento": "revisione-consegna:PROT:11",
        "riferimento_evento_originale": "consegna:PROT:4",
        "operazione": "MODIFICA",
        "campi_modificati": {
          "risposta_consegnata": 1234,
          "tempo_gara": "00:01:10.000"
        },
        "snapshot": {
          "riferimento": "consegna:PROT:4",
          "squadra": "squadra:origine:1",
          "problema": "problema:origine:1",
          "risposta_consegnata": 1234,
          "tempo_gara": "00:01:10.000",
          "corretta": true,
          "consegnata_il": "2030-01-01T00:01:40Z",
          "attiva": true
        },
        "tempo_gara": "00:01:10.000",
        "corretta": true
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 84,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 60,
          "bonus_punti_per_soluzione_completa": 50,
          "bonus_manuali": 5,
          "punteggio_totale": 219,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 30,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 70,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 24,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 15,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 59,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": true,
          "jolly_utilizzato": true
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 2,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 4,
          "per_squadra": {
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 24,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 4,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 24,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 15,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 10,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 30,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 60,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 40,
              "ha_jolly": true,
              "jolly_utilizzato": true,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 24,
          "bonus_punti_per_ordine_risposte_corrette": 15,
          "bloccato": true
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 30,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "revisione_consegna",
        "persistente": true,
        "sequenza": 12,
        "punto": {
          "sequenza": 12,
          "tempo": "00:02:40.000"
        },
        "tempo_registrazione": "00:02:40.000",
        "creata_il": "2030-01-01T00:03:10Z",
        "riferimento_revisione_precedente": "PROT:11",
        "riferimento": "revisione-consegna:PROT:12",
        "riferimento_evento_originale": "consegna:PROT:4",
        "operazione": "MODIFICA",
        "campi_modificati": {
          "risposta_consegnata": 1234,
          "tempo_gara": "00:02:30.000"
        },
        "snapshot": {
          "riferimento": "consegna:PROT:4",
          "squadra": "squadra:origine:1",
          "problema": "problema:origine:1",
          "risposta_consegnata": 1234,
          "tempo_gara": "00:02:30.000",
          "corretta": true,
          "consegnata_il": "2030-01-01T00:01:40Z",
          "attiva": true
        },
        "tempo_gara": "00:02:30.000",
        "corretta": true
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 90,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 55,
          "bonus_punti_per_soluzione_completa": 50,
          "bonus_manuali": 5,
          "punteggio_totale": 220,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 30,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 70,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 30,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 70,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": true,
          "jolly_utilizzato": true
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 2,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 10,
          "per_squadra": {
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 30,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 30,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 4,
              "bonus_punti_per_ordine_risposte_corrette": 15,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 10,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 30,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 60,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 40,
              "ha_jolly": true,
              "jolly_utilizzato": true,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 30,
          "bonus_punti_per_ordine_risposte_corrette": 15,
          "bloccato": true
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 30,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "eliminazione_consegna",
        "persistente": true,
        "sequenza": 13,
        "punto": {
          "sequenza": 13,
          "tempo": "00:02:45.000"
        },
        "tempo_registrazione": "00:02:45.000",
        "creata_il": "2030-01-01T00:03:15Z",
        "riferimento_revisione_precedente": "PROT:12",
        "riferimento": "revisione-consegna:PROT:13",
        "riferimento_evento_originale": "consegna:PROT:4",
        "operazione": "ELIMINAZIONE",
        "campi_modificati": {},
        "snapshot": {
          "riferimento": "consegna:PROT:4",
          "squadra": "squadra:origine:1",
          "problema": "problema:origine:1",
          "risposta_consegnata": 1234,
          "tempo_gara": "00:02:30.000",
          "corretta": true,
          "consegnata_il": "2030-01-01T00:01:40Z",
          "attiva": false
        },
        "tempo_gara": "00:02:30.000",
        "corretta": true
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 60,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 40,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 5,
          "punteggio_totale": 125,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 30,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 70,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 30,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 70,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": true,
          "jolly_utilizzato": true
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 10,
          "per_squadra": {
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 30,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 10,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 30,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 60,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 40,
              "ha_jolly": true,
              "jolly_utilizzato": true,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 30,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 30,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "revisione_jolly",
        "persistente": true,
        "sequenza": 14,
        "punto": {
          "sequenza": 14,
          "tempo": "00:02:50.000"
        },
        "tempo_registrazione": "00:02:50.000",
        "creata_il": "2030-01-01T00:03:20Z",
        "riferimento_revisione_precedente": "PROT:7",
        "operazione": "MODIFICA",
        "campi_modificati": {
          "problema": "problema:origine:1"
        },
        "riferimento": "revisione-jolly:PROT:14",
        "riferimento_evento_originale": "jolly:PROT:7",
        "snapshot": {
          "riferimento": "jolly:PROT:7",
          "squadra": "squadra:origine:1",
          "problema": "problema:origine:1",
          "tempo_gara": "00:01:50.000",
          "creato_il": "2030-01-01T00:02:20Z",
          "attiva": true
        },
        "tempo_gara": "00:01:50.000"
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 30,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 5,
          "punteggio_totale": 75,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 30,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 70,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 30,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 70,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": true,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 10,
          "per_squadra": {
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 30,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 10,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 30,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 30,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 30,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 30,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "eliminazione_jolly",
        "persistente": true,
        "sequenza": 15,
        "punto": {
          "sequenza": 15,
          "tempo": "00:02:55.000"
        },
        "tempo_registrazione": "00:02:55.000",
        "creata_il": "2030-01-01T00:03:25Z",
        "riferimento_revisione_precedente": "PROT:14",
        "operazione": "ELIMINAZIONE",
        "campi_modificati": {},
        "riferimento": "revisione-jolly:PROT:15",
        "riferimento_evento_originale": "jolly:PROT:7",
        "snapshot": {
          "riferimento": "jolly:PROT:7",
          "squadra": "squadra:origine:1",
          "problema": "problema:origine:1",
          "tempo_gara": "00:01:50.000",
          "creato_il": "2030-01-01T00:02:20Z",
          "attiva": false
        },
        "tempo_gara": "00:01:50.000"
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 30,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 5,
          "punteggio_totale": 75,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 30,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 70,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 30,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 70,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 10,
          "per_squadra": {
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 30,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 10,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 30,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 30,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 30,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 30,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "revisione_bonus_manuale",
        "persistente": true,
        "sequenza": 16,
        "punto": {
          "sequenza": 16,
          "tempo": "00:03:00.000"
        },
        "tempo_registrazione": "00:03:00.000",
        "creata_il": "2030-01-01T00:03:30Z",
        "riferimento_revisione_precedente": "PROT:10",
        "operazione": "MODIFICA",
        "campi_modificati": {
          "punti": 7
        },
        "riferimento": "revisione-bonus-manuale:PROT:16",
        "riferimento_evento_originale": "bonus-manuale:PROT:10",
        "snapshot": {
          "riferimento": "bonus-manuale:PROT:10",
          "squadra": "squadra:origine:1",
          "punti": 7,
          "tempo_gara": "00:02:15.000",
          "creato_il": "2030-01-01T00:02:45Z",
          "attiva": true
        },
        "tempo_gara": "00:02:15.000"
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 7,
          "punteggio_totale": 79,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 72,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 72,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 12,
          "per_squadra": {
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 12,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 32,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 32,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "eliminazione_bonus_manuale",
        "persistente": true,
        "sequenza": 17,
        "punto": {
          "sequenza": 17,
          "tempo": "00:03:05.000"
        },
        "tempo_registrazione": "00:03:05.000",
        "creata_il": "2030-01-01T00:03:35Z",
        "riferimento_revisione_precedente": "PROT:16",
        "operazione": "ELIMINAZIONE",
        "campi_modificati": {},
        "riferimento": "revisione-bonus-manuale:PROT:17",
        "riferimento_evento_originale": "bonus-manuale:PROT:10",
        "snapshot": {
          "riferimento": "bonus-manuale:PROT:10",
          "squadra": "squadra:origine:1",
          "punti": 7,
          "tempo_gara": "00:02:15.000",
          "creato_il": "2030-01-01T00:02:45Z",
          "attiva": false
        },
        "tempo_gara": "00:02:15.000"
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 72,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 72,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 72,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 12,
          "per_squadra": {
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 12,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 32,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 32,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "revisione_problema",
        "persistente": true,
        "sequenza": 18,
        "punto": {
          "sequenza": 18,
          "tempo": "00:03:10.000"
        },
        "tempo_registrazione": "00:03:10.000",
        "creata_il": "2030-01-01T00:03:40Z",
        "riferimento": "revisione-problema:PROT:18",
        "problema": "problema:origine:1",
        "riferimento_evento_originale": "problema:origine:1",
        "operazione": "MODIFICA",
        "predecessore": "DEF:1",
        "campi_modificati": {
          "nome": "Problema 1 revisionato"
        },
        "snapshot": {
          "riferimento": "problema:origine:1",
          "num_originario": 1,
          "num": 1,
          "nome": "Problema 1 revisionato",
          "risposta_corretta": 1234,
          "valore_iniziale": 20
        }
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 72,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 72,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 72,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 12,
          "per_squadra": {
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 12,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1 revisionato",
          "valore_problema": 32,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 32,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "revisione_squadra",
        "persistente": true,
        "sequenza": 19,
        "punto": {
          "sequenza": 19,
          "tempo": "00:03:15.000"
        },
        "tempo_registrazione": "00:03:15.000",
        "creata_il": "2030-01-01T00:03:45Z",
        "riferimento": "revisione-squadra:PROT:19",
        "squadra": "squadra:origine:1",
        "riferimento_evento_originale": "squadra:origine:1",
        "operazione": "MODIFICA",
        "predecessore": "DEF:1",
        "campi_modificati": {
          "nome": "Squadra Alfa revisionata"
        },
        "snapshot": {
          "riferimento": "squadra:origine:1",
          "num_originario": 1,
          "num": 1,
          "nome": "Squadra Alfa revisionata",
          "ospite": false
        }
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 72,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 72,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 72,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 12,
          "per_squadra": {
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 12,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1 revisionato",
          "valore_problema": 32,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 32,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "revisione_gara",
        "persistente": true,
        "sequenza": 20,
        "punto": {
          "sequenza": 20,
          "tempo": "00:03:20.000"
        },
        "tempo_registrazione": "00:03:20.000",
        "creata_il": "2030-01-01T00:03:50Z",
        "riferimento": "revisione-gara:PROT:20",
        "operazione": "MODIFICA",
        "campi_modificati": {
          "bonus_punti_per_ordine_risposte_corrette": [
            30,
            20,
            10
          ],
          "durata_crescita_secondi": 230
        },
        "snapshot": {
          "durata_secondi": 300,
          "durata_crescita_secondi": 230,
          "durata_oscuramento_secondi": 0,
          "intervallo_incremento_punti_problema_secondi": 30,
          "incremento_punti_problema_per_intervallo": 2,
          "blocco_incremento_punti_problema_dopo_soluzioni_corrette": 2,
          "incremento_punti_problema_per_risposta_errata": 3,
          "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette": 1,
          "max_risposte_errate_per_squadra_per_incremento_punti_problema": 1,
          "penalita_punti_squadra_per_risposta_errata": 10,
          "bonus_punti_per_ordine_risposte_corrette": [
            30,
            20,
            10
          ],
          "bonus_punti_per_soluzione_completa": [
            50,
            40
          ],
          "criteri_spareggio": [
            "punteggio_jolly",
            "punteggi_problemi",
            "numero_squadra"
          ],
          "punti_iniziali_squadra": null,
          "moltiplicatore_jolly": 2,
          "criterio_assegnazione_premi": null
        },
        "riferimento_revisione_precedente": null
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 30,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 82,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 30,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 82,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 30,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 82,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 12,
          "per_squadra": {
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 30,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 12,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 30,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 30,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1 revisionato",
          "valore_problema": 32,
          "bonus_punti_per_ordine_risposte_corrette": 30,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 32,
          "bonus_punti_per_ordine_risposte_corrette": 30,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "revisione_bonus_ordine",
        "persistente": true,
        "sequenza": 21,
        "punto": {
          "sequenza": 21,
          "tempo": "00:03:25.000"
        },
        "tempo_registrazione": "00:03:25.000",
        "creata_il": "2030-01-01T00:03:55Z",
        "riferimento": "revisione-gara:PROT:21",
        "operazione": "MODIFICA",
        "campi_modificati": {
          "bonus_punti_per_ordine_risposte_corrette": [
            25,
            15,
            5
          ]
        },
        "snapshot": {
          "durata_secondi": 300,
          "durata_crescita_secondi": 230,
          "durata_oscuramento_secondi": 0,
          "intervallo_incremento_punti_problema_secondi": 30,
          "incremento_punti_problema_per_intervallo": 2,
          "blocco_incremento_punti_problema_dopo_soluzioni_corrette": 2,
          "incremento_punti_problema_per_risposta_errata": 3,
          "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette": 1,
          "max_risposte_errate_per_squadra_per_incremento_punti_problema": 1,
          "penalita_punti_squadra_per_risposta_errata": 10,
          "bonus_punti_per_ordine_risposte_corrette": [
            25,
            15,
            5
          ],
          "bonus_punti_per_soluzione_completa": [
            50,
            40
          ],
          "criteri_spareggio": [
            "punteggio_jolly",
            "punteggi_problemi",
            "numero_squadra"
          ],
          "punti_iniziali_squadra": null,
          "moltiplicatore_jolly": 2,
          "criterio_assegnazione_premi": null
        },
        "riferimento_revisione_precedente": "PROT:20"
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 77,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 77,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 32,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 77,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 12,
          "per_squadra": {
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 25,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 12,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 25,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 32,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 25,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1 revisionato",
          "valore_problema": 32,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 32,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "revisione_superbonus",
        "persistente": true,
        "sequenza": 22,
        "punto": {
          "sequenza": 22,
          "tempo": "00:03:30.000"
        },
        "tempo_registrazione": "00:03:30.000",
        "creata_il": "2030-01-01T00:04:00Z",
        "riferimento": "revisione-gara:PROT:22",
        "operazione": "MODIFICA",
        "campi_modificati": {
          "bonus_punti_per_soluzione_completa": [
            60,
            45
          ]
        },
        "snapshot": {
          "durata_secondi": 300,
          "durata_crescita_secondi": 230,
          "durata_oscuramento_secondi": 0,
          "intervallo_incremento_punti_problema_secondi": 30,
          "incremento_punti_problema_per_intervallo": 2,
          "blocco_incremento_punti_problema_dopo_soluzioni_corrette": 2,
          "incremento_punti_problema_per_risposta_errata": 3,
          "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette": 1,
          "max_risposte_errate_per_squadra_per_incremento_punti_problema": 1,
          "penalita_punti_squadra_per_risposta_errata": 10,
          "bonus_punti_per_ordine_risposte_corrette": [
            25,
            15,
            5
          ],
          "bonus_punti_per_soluzione_completa": [
            60,
            45
          ],
          "criteri_spareggio": [
            "punteggio_jolly",
            "punteggi_problemi",
            "numero_squadra"
          ],
          "punti_iniziali_squadra": null,
          "moltiplicatore_jolly": 2,
          "criterio_assegnazione_premi": null
        },
        "riferimento_revisione_precedente": "PROT:21"
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 34,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 79,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 34,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 79,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 34,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 79,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 14,
          "per_squadra": {
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 34,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 25,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 14,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 34,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 25,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 34,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 25,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1 revisionato",
          "valore_problema": 34,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bloccato": true
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 34,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bloccato": true
        }
      ]
    },
    {
      "evento": {
        "tipo": "revisione_multiaria_problemi",
        "persistente": true,
        "sequenza": 23,
        "punto": {
          "sequenza": 23,
          "tempo": "00:03:35.000"
        },
        "tempo_registrazione": "00:03:35.000",
        "creata_il": "2030-01-01T00:04:05Z",
        "riferimento": "revisione-multiaria-problemi:PROT:23",
        "operazione": "MODIFICA",
        "elementi": [
          {
            "riferimento": "problema:origine:1",
            "problema": "problema:origine:1",
            "predecessore": "PROT:18",
            "riferimento_evento_originale": "problema:origine:1",
            "campi_modificati": {
              "num": 2
            },
            "snapshot": {
              "riferimento": "problema:origine:1",
              "num_originario": 1,
              "num": 2,
              "nome": "Problema 1 revisionato",
              "risposta_corretta": 1234,
              "valore_iniziale": 20
            }
          },
          {
            "riferimento": "problema:origine:2",
            "problema": "problema:origine:2",
            "predecessore": "DEF:2",
            "riferimento_evento_originale": "problema:origine:2",
            "campi_modificati": {
              "num": 1
            },
            "snapshot": {
              "riferimento": "problema:origine:2",
              "num_originario": 2,
              "num": 1,
              "nome": "Problema 2",
              "risposta_corretta": 2345,
              "valore_iniziale": 20
            }
          }
        ]
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 34,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 79,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 34,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 79,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 34,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 79,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 14,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 34,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 25,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 34,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 25,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 14,
          "per_squadra": {
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 34,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 25,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:2",
          "num": 1,
          "nome": "Problema 2",
          "valore_problema": 34,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bloccato": true
        },
        {
          "problema": "problema:origine:1",
          "num": 2,
          "nome": "Problema 1 revisionato",
          "valore_problema": 34,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bloccato": true
        }
      ]
    },
    {
      "evento": {
        "tipo": "eliminazione_problema",
        "persistente": true,
        "sequenza": 24,
        "punto": {
          "sequenza": 24,
          "tempo": "00:03:40.000"
        },
        "tempo_registrazione": "00:03:40.000",
        "creata_il": "2030-01-01T00:04:10Z",
        "riferimento": "revisione-problema:PROT:24",
        "problema": "problema:origine:1",
        "riferimento_evento_originale": "problema:origine:1",
        "operazione": "ELIMINAZIONE",
        "predecessore": "PROT:23",
        "campi_modificati": {},
        "snapshot": {
          "riferimento": "problema:origine:1",
          "num_originario": 1,
          "num": 2,
          "nome": "Problema 1 revisionato",
          "risposta_corretta": 1234,
          "valore_iniziale": 20
        }
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 10,
          "punti_problemi": 34,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bonus_punti_per_soluzione_completa": 60,
          "bonus_manuali": 0,
          "punteggio_totale": 129,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 10,
          "punti_problemi": 34,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bonus_punti_per_soluzione_completa": 60,
          "bonus_manuali": 0,
          "punteggio_totale": 129,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 10,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 10,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 14,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 34,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 25,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 34,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 25,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:2",
          "num": 1,
          "nome": "Problema 2",
          "valore_problema": 34,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bloccato": true
        }
      ]
    },
    {
      "evento": {
        "tipo": "revisione_multiaria_squadre",
        "persistente": true,
        "sequenza": 25,
        "punto": {
          "sequenza": 25,
          "tempo": "00:03:45.000"
        },
        "tempo_registrazione": "00:03:45.000",
        "creata_il": "2030-01-01T00:04:15Z",
        "riferimento": "revisione-multiaria-squadre:PROT:25",
        "operazione": "MODIFICA",
        "elementi": [
          {
            "riferimento": "squadra:origine:1",
            "squadra": "squadra:origine:1",
            "predecessore": "PROT:19",
            "riferimento_evento_originale": "squadra:origine:1",
            "campi_modificati": {
              "num": 2
            },
            "snapshot": {
              "riferimento": "squadra:origine:1",
              "num_originario": 1,
              "num": 2,
              "nome": "Squadra Alfa revisionata",
              "ospite": false
            }
          },
          {
            "riferimento": "squadra:origine:2",
            "squadra": "squadra:origine:2",
            "predecessore": "DEF:2",
            "riferimento_evento_originale": "squadra:origine:2",
            "campi_modificati": {
              "num": 1
            },
            "snapshot": {
              "riferimento": "squadra:origine:2",
              "num_originario": 2,
              "num": 1,
              "nome": "Squadra Beta",
              "ospite": false
            }
          }
        ]
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 10,
          "punti_problemi": 34,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bonus_punti_per_soluzione_completa": 60,
          "bonus_manuali": 0,
          "punteggio_totale": 129,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 10,
          "punti_problemi": 34,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bonus_punti_per_soluzione_completa": 60,
          "bonus_manuali": 0,
          "punteggio_totale": 129,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 10,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 10,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 14,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 34,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 25,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 34,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 25,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:2",
          "num": 1,
          "nome": "Problema 2",
          "valore_problema": 34,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bloccato": true
        }
      ]
    },
    {
      "evento": {
        "tipo": "eliminazione_squadra",
        "persistente": true,
        "sequenza": 26,
        "punto": {
          "sequenza": 26,
          "tempo": "00:03:50.000"
        },
        "tempo_registrazione": "00:03:50.000",
        "creata_il": "2030-01-01T00:04:20Z",
        "riferimento": "revisione-squadra:PROT:26",
        "squadra": "squadra:origine:1",
        "riferimento_evento_originale": "squadra:origine:1",
        "operazione": "ELIMINAZIONE",
        "predecessore": "PROT:25",
        "campi_modificati": {},
        "snapshot": {
          "riferimento": "squadra:origine:1",
          "num_originario": 1,
          "num": 2,
          "nome": "Squadra Alfa revisionata",
          "ospite": false
        }
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 10,
          "punti_problemi": 34,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bonus_punti_per_soluzione_completa": 60,
          "bonus_manuali": 0,
          "punteggio_totale": 129,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 10,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 10,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 0,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 14,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 34,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 25,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:2",
          "num": 1,
          "nome": "Problema 2",
          "valore_problema": 34,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bloccato": true
        }
      ]
    },
    {
      "evento": {
        "tipo": "termine",
        "persistente": true,
        "sequenza": 27,
        "punto": {
          "sequenza": 27,
          "tempo": "00:04:00.000"
        },
        "tempo_registrazione": "00:04:00.000",
        "creato_il": "2030-01-01T00:04:30Z",
        "stato": "termine",
        "avvenuto_il": "2030-01-01T00:04:30Z",
        "tempo_gara": "00:04:00.000"
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 10,
          "punti_problemi": 34,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 25,
          "bonus_punti_per_soluzione_completa": 60,
          "bonus_manuali": 0,
          "punteggio_totale": 129,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 10,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 10,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 0,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 14,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 34,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 25,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:2",
          "num": 1,
          "nome": "Problema 2",
          "valore_problema": 34,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bloccato": true
        }
      ]
    }
  ]
}
```

L'importazione completa è già disponibile e:

1. creare gara, squadre e problemi usando i dati iniziali;
2. costruire la mappa tra riferimenti logici e nuovi ID del database;
3. ricreare le revisioni e gli eventi persistenti preservando sequenze, tempi
   di gara e, nel JSON nativo, i timestamp assoluti disponibili;
4. rigenerare gli eventi virtuali dal replay;
5. ricalcolare sempre le quattro viste derivate;
6. verificare obbligatoriamente, prima del commit, i dati sorgente, il punto
   finale e le condizioni di rappresentabilità applicabili;
7. confrontare facoltativamente le viste derivate ricalcolate con quelle
   esportate, quando `verifica_viste=True`.

Gli snapshot derivati presenti nel JSON servono quindi per verifica, audit e
letture veloci, ma non sono la fonte primaria del reimport: la fonte primaria
resta la cronologia degli eventi e delle revisioni.

### Export incrementale

Il JSON nativo deve avere anche una modalità incrementale, distinta dagli
endpoint incrementali già esistenti per le viste applicative. La richiesta
usa gli stessi punti degli altri endpoint incrementali: `punto_iniziale` e
`punto_finale`. Ogni punto della richiesta è parziale: può contenere
`sequenza`, `tempo`, entrambi oppure nessuno dei due. Il documento esportato
contiene invece sempre i punti risolti dalla persistenza, con `sequenza` e
`tempo` autorevoli. Per esempio:

```json
{
  "punto_iniziale": {
    "sequenza": 20,
    "tempo": "00:10:00.000"
  },
  "punto_finale": {
    "sequenza": 25,
    "tempo": "00:12:30.000"
  }
}
```

L'assenza di `punto_iniziale` richiede l'export dall'inizio della cronologia;
l'assenza di `punto_finale` richiede l'export fino allo stato corrente. I
punti non sono classifiche o snapshot forniti dal client: il backend deve
risolverli autonomamente e serializzare nel risultato il punto finale effettivo
e, per l'incrementale, anche il punto iniziale effettivo. Non esistono quindi
campi separati `sequenza_iniziale` e `sequenza_finale`.

La risposta contiene gli eventi persistenti e virtuali compresi nell'intervallo
richiesto. Non restituisce soltanto le differenze delle classifiche: dopo ogni
evento della risposta deve includere le quattro viste complete:

- classifica squadre;
- stato problemi;
- contatori problemi;
- punteggi problemi.

`punto_iniziale` serve a delimitare il primo evento esportato, non a delegare
il calcolo al client. Il backend può usare il replay completo della cronologia
per arrivare al risultato corretto; `punto_finale` delimita l'ultimo evento
esportato.

Se nella gara esiste un'aggiunta diretta di una squadra o di un problema non
rappresentata da un evento della cronologia, il JSON incrementale e il journal
mersenne esteso devono restituire un errore esplicito: il modello non consente
di ricostruire l'aggiunta come evento nell'intervallo. Il journal legacy deve
anch'esso rifiutare il delta quando l'aggiunta non è rappresentabile nella sua
grammatica. Per l'export completo storico di scambio, se una definizione
originaria ha un punto di creazione successivo al punto finale richiesto o non
è compatibile con la cronologia esportata, l'export viene rifiutato
esplicitamente senza retrodatare né cancellare il metadato. Il comportamento
delle proiezioni storiche applicative resta invariato e il limite non implica
la ricostruzione delle definizioni realmente esistenti al punto finale. Le
revisioni di una risorsa nata nell'intervallo restano eventi distinti nel JSON
e nel journal esteso; soltanto il legacy completo può assorbirle nella
definizione finale.

In un export incrementale, la `chiave_sorteggio` della gara e quelle delle
squadre appartengono ai dati sorgente immutabili della gara di destinazione.
La chiave della gara è trasmessa nell'intestazione del journal esteso e deve
essere verificata esplicitamente rispetto alla gara di destinazione. Il journal
esteso incrementale non trasmette necessariamente le chiavi delle squadre:
esse appartengono alla base compatibile e non possono quindi essere verificate
direttamente quando non sono presenti nel delta. La verifica della
compatibilità della base e delle relative chiavi delle squadre è verificata
nei controlli locali disponibili, senza ricostruire artificialmente la gara di
destinazione. Non si creano eventi fittizi e le chiavi non
si ripetono nelle revisioni. Il journal legacy non le contiene e non può quindi
garantire la riproducibilità del sorteggio nativo.

Il modello persistente conserva per `Problema` e `Squadra` il punto di
creazione mediante `sequenza_creazione` e `tempo_creazione`; il metadato non
consuma una sequenza, non è revisionabile e resta distinto dalle chiavi di
sorteggio. `crea_problema()` assegna il numero successivo contando i record
della gara; `crea_squadra()` richiede anch'essa il numero successivo. La
validazione completa verifica che la sequenza appartenga alla cronologia
rappresentata, che il tempo sia nullo prima dell'avvio e definito dopo
l'avvio, che sia compatibile con il tempo raggiunto a quella sequenza e che
la risorsa preceda gli eventi che la utilizzano. Per un incrementale con base
`X`, una creazione strettamente precedente a `X` è dimostrabilmente nella
base; una creazione coincidente con `X` è ambigua e viene rifiutata; una
creazione successiva a `X` non è rappresentabile e viene rifiutata. L'assenza
di `X` richiede invece l'export dall'inizio della cronologia e non equivale a
un `X` esplicito `(0, null)`, che resta soggetto alla stessa verifica
conservativa. Dopo un reset le definizioni conservate appartengono alla nuova
base, i loro metadati vengono riportati a `(0, null)` e i punti della
cronologia precedente non sono automaticamente compatibili.

Esempio concreto di export incrementale, estratto dallo stesso scenario canonico (intervallo `(X,Y]`):

```json
{
  "formato": "mersenne",
  "versione_formato": 1,
  "esportato_il": "2030-01-01T00:04:30Z",
  "gara": {
    "riferimento": "gara:1",
    "chiave_sorteggio": 101,
    "nome": "Gara canonica",
    "configurazione_iniziale": {
      "durata_secondi": 300,
      "durata_crescita_secondi": 240,
      "durata_oscuramento_secondi": 0,
      "intervallo_incremento_punti_problema_secondi": 30,
      "incremento_punti_problema_per_intervallo": 2,
      "blocco_incremento_punti_problema_dopo_soluzioni_corrette": 2,
      "incremento_punti_problema_per_risposta_errata": 3,
      "blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette": 1,
      "max_risposte_errate_per_squadra_per_incremento_punti_problema": 1,
      "penalita_punti_squadra_per_risposta_errata": 10,
      "bonus_punti_per_ordine_risposte_corrette": [
        20,
        15,
        10
      ],
      "bonus_punti_per_soluzione_completa": [
        50,
        40
      ],
      "criteri_spareggio": [
        "punteggio_jolly",
        "punteggi_problemi",
        "numero_squadra"
      ],
      "punti_iniziali_squadra": null,
      "moltiplicatore_jolly": 2,
      "criterio_assegnazione_premi": null
    }
  },
  "squadre": [
    {
      "riferimento": "squadra:origine:1",
      "chiave_sorteggio": 1,
      "num": 1,
      "nome": "Squadra Alfa",
      "ospite": false,
      "sequenza_creazione": 0,
      "tempo_creazione": null
    },
    {
      "riferimento": "squadra:origine:2",
      "chiave_sorteggio": 2,
      "num": 2,
      "nome": "Squadra Beta",
      "ospite": false,
      "sequenza_creazione": 0,
      "tempo_creazione": null
    },
    {
      "riferimento": "squadra:origine:3",
      "chiave_sorteggio": 3,
      "num": 3,
      "nome": "Squadra Ospite",
      "ospite": true,
      "sequenza_creazione": 0,
      "tempo_creazione": null
    }
  ],
  "problemi": [
    {
      "riferimento": "problema:origine:1",
      "num": 1,
      "nome": "Problema 1",
      "risposta_corretta": 1234,
      "valore_iniziale": 20,
      "sequenza_creazione": 0,
      "tempo_creazione": null
    },
    {
      "riferimento": "problema:origine:2",
      "num": 2,
      "nome": "Problema 2",
      "risposta_corretta": 2345,
      "valore_iniziale": 20,
      "sequenza_creazione": 0,
      "tempo_creazione": null
    }
  ],
  "modalita": "incrementale",
  "punto_iniziale": {
    "sequenza": 8,
    "tempo": "00:01:55.000"
  },
  "punto_finale": {
    "sequenza": 9,
    "tempo": "00:02:10.000"
  },
  "cronologia": [
    {
      "evento": {
        "tipo": "avanzamento_tempo",
        "persistente": false,
        "sequenza": null,
        "punto": {
          "sequenza": 8,
          "tempo": "00:02:00.000"
        },
        "operazione": "avanzamento_tempo",
        "punto_richiesto": {
          "sequenza": 8,
          "tempo": "00:02:00.000"
        },
        "tempo_gara": "00:02:00.000",
        "periodo_incremento": 4
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 31,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 71,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 28,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 68,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 0,
          "penalita_punti_per_risposte_errate": -10,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 10,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 1,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": true,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 1,
          "incremento_punti_per_risposte_errate": 3,
          "crescita_punti_per_tempo": 8,
          "per_squadra": {
            "squadra:origine:1": {
              "risposte_corrette": 0,
              "risposte_errate": 1,
              "punti_problema": 0,
              "penalita_punti_per_risposte_errate": -10,
              "sequenza_prima_risposta_corretta": null,
              "bonus_punti_per_ordine_risposte_corrette": 0,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 31,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 0,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 8,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 28,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 31,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 28,
          "bonus_punti_per_ordine_risposte_corrette": 0,
          "bloccato": false
        }
      ]
    },
    {
      "evento": {
        "tipo": "consegna",
        "persistente": true,
        "sequenza": 9,
        "punto": {
          "sequenza": 9,
          "tempo": "00:02:10.000"
        },
        "tempo_registrazione": "00:02:10.000",
        "consegnata_il": "2030-01-01T00:02:40Z",
        "riferimento": "consegna:PROT:9",
        "squadra": "squadra:origine:1",
        "problema": "problema:origine:2",
        "risposta_consegnata": 2345,
        "tempo_gara": "00:02:10.000",
        "corretta": true
      },
      "classifica_squadre": [
        {
          "posizione": 1,
          "squadra": "squadra:origine:1",
          "punti_iniziali": 20,
          "punti_problemi": 56,
          "penalita_punti_per_risposte_errate": -10,
          "bonus_punti_per_ordine_risposte_corrette": 40,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 106,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 2,
          "squadra": "squadra:origine:2",
          "punti_iniziali": 20,
          "punti_problemi": 31,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 71,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        },
        {
          "posizione": 3,
          "squadra": "squadra:origine:3",
          "punti_iniziali": 20,
          "punti_problemi": 28,
          "penalita_punti_per_risposte_errate": 0,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bonus_punti_per_soluzione_completa": 0,
          "bonus_manuali": 0,
          "punteggio_totale": 68,
          "premio_assegnato": false,
          "premio_problema": null,
          "punteggio_premio": null
        }
      ],
      "stato_problemi": [
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:1",
          "risolto": false,
          "risposte_errate": 1,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:2",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:1",
          "squadra": "squadra:origine:3",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:1",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": true,
          "jolly_utilizzato": true
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:2",
          "risolto": false,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        },
        {
          "problema": "problema:origine:2",
          "squadra": "squadra:origine:3",
          "risolto": true,
          "risposte_errate": 0,
          "ha_jolly": false,
          "jolly_utilizzato": false
        }
      ],
      "contatori_problemi": [
        {
          "problema": "problema:origine:1",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 1,
          "incremento_punti_per_risposte_errate": 3,
          "crescita_punti_per_tempo": 8,
          "per_squadra": {
            "squadra:origine:1": {
              "risposte_corrette": 0,
              "risposte_errate": 1,
              "punti_problema": 0,
              "penalita_punti_per_risposte_errate": -10,
              "sequenza_prima_risposta_corretta": null,
              "bonus_punti_per_ordine_risposte_corrette": 0,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:2": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 31,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 5,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            }
          }
        },
        {
          "problema": "problema:origine:2",
          "valore_iniziale": 20,
          "risposte_corrette": 1,
          "risposte_errate": 0,
          "incremento_punti_per_risposte_errate": 0,
          "crescita_punti_per_tempo": 8,
          "per_squadra": {
            "squadra:origine:3": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 28,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 6,
              "bonus_punti_per_ordine_risposte_corrette": 20,
              "ha_jolly": false,
              "jolly_utilizzato": false,
              "punteggio_per_premio": null
            },
            "squadra:origine:1": {
              "risposte_corrette": 1,
              "risposte_errate": 0,
              "punti_problema": 56,
              "penalita_punti_per_risposte_errate": 0,
              "sequenza_prima_risposta_corretta": 9,
              "bonus_punti_per_ordine_risposte_corrette": 40,
              "ha_jolly": true,
              "jolly_utilizzato": true,
              "punteggio_per_premio": null
            }
          }
        }
      ],
      "punteggi_problemi": [
        {
          "problema": "problema:origine:1",
          "num": 1,
          "nome": "Problema 1",
          "valore_problema": 31,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        },
        {
          "problema": "problema:origine:2",
          "num": 2,
          "nome": "Problema 2",
          "valore_problema": 28,
          "bonus_punti_per_ordine_risposte_corrette": 20,
          "bloccato": false
        }
      ]
    }
  ]
}
```

Il journal esteso incrementale corrispondente allo stesso intervallo è:

```text
--- 001 inizializzazione simulatore, formato mersenne esteso incrementale CHIAVE:101 X=8@00:01:55.000 Y=9@00:02:10.000
00:02:00.000 101 aggiorna punteggio esercizi
00:02:10.000 110 1 2 2345 PROT:9
--- 999 fine simulatore
```

L'endpoint deve restituire le viste complete dopo ogni evento dell'intervallo,
anche quando l'intervallo contiene una revisione retroattiva. La revisione non
è quindi una condizione speciale che modifica il formato della risposta: il
backend può ricalcolare la gara dalla cronologia completa, applicare la
revisione nel punto corretto e poi selezionare soltanto gli elementi richiesti
dall'intervallo. Non deve tentare di costruire un differenziale sottraendo
contributi.

La modalità incrementale dell'export è quindi un filtro sull'output della
cronologia, non una promessa che il calcolo interno sia incrementale. Questo è
diverso dagli altri endpoint incrementali di mersenne, che restituiscono lo
stato finale e gli elementi modificati per ridurre il lavoro del client.

L'export incrementale deve quindi mantenere la stessa semantica dei punti
degli altri endpoint: l'intervallo è definito da `punto_iniziale` e
`punto_finale`, anche quando uno dei due è assente o contiene soltanto una
coordinata.


### Cache, punti di proiezione e aggiornamenti incrementali

Il termine `replay` descrive un meccanismo interno, non l'operazione che il
frontend chiede al backend. Nelle API e nella documentazione rivolta al
client si preferiscono quindi i termini **proiezione a punto**,
**aggiornamento incrementale** e **proiezione completa**.

Il GET corrente non deve chiedere al client di fidarsi dei propri dati
precedenti. Deve restituire un involucro contenente sia il risultato completo
sia il punto autorevole del server, per esempio:

```json
{
  "punto_corrente": {
    "sequenza": 42,
    "tempo": "00:17:35.250"
  },
  "dati": []
}
```

La sequenza identifica l'ultimo evento persistito; il tempo è il tempo di gara
autorevole della proiezione e non deve essere ricavato dal client. I due valori
possono quindi essere diversi: la sequenza può essere ferma mentre il tempo
continua a scorrere e produce nuovi incrementi temporali. Se la gara non è
iniziata, il tempo è `null`.

Il client può chiedere una proiezione a un punto richiesto, ma il server deve
validare e risolvere autonomamente il punto iniziale. Non deve accettare una
classifica iniziale fornita dal client come fonte autorevole: dati falsi non
devono consentire di ottenere una classifica arbitraria. Un eventuale
aggiornamento incrementale lato client potrà chiedere in seguito un sottoinsieme
o indicare quali elementi sono cambiati, ma il risultato canonico deve sempre
essere calcolato dal server.

Il risultato di una proiezione a punto deve essere sempre lo stato completo
del punto finale richiesto, non una somma di differenze rispetto al punto
iniziale. Eventuali informazioni sui campi modificati possono essere aggiunte
separatamente per supportare aggiornamenti visivi, lampeggi e riduzione dei
dati trasferiti. Il punto iniziale delimita soltanto questa parte differenziale
e non modifica il punto da cui il server calcola la proiezione.

La cache futura deve usare una chiave basata sul punto normalizzato, non
sull'istante arbitrario ricevuto dal client. Un istante richiesto deve essere
convertito immediatamente nel numero di incremento temporale effettivo,
tenendo conto del termine della gara, delle sospensioni e della configurazione
valida. Due richieste che ricadono nello stesso intervallo di incremento
devono quindi poter condividere lo stesso risultato in cache. Gli eventi
temporali virtuali restano utili come modello logico del dominio e per il
replay degli eventi rilevanti, ma non devono essere necessariamente persistiti
né generati da un processo in background.

Durante una gara in corso il flusso previsto è:

- un inserimento persistito produce un nuovo punto di cronologia;
- il backend calcola e memorizza la proiezione canonica e avvisa i client che
  esiste un nuovo aggiornamento;
- ogni client richiede la proiezione aggiornata usando il punto autorevole
  ricevuto dal server;
- gli incrementi temporali possono essere richiesti dal client quando il suo
  orologio sincronizzato raggiunge il successivo punto di incremento, anche
  se non è stato inserito un nuovo evento manuale.

I client possono avere orologi locali sfalsati: il backend resta l'unica fonte
autorevole e normalizza ogni istante ricevuto. Le richieste per squadra o per
problema possono usare un punto iniziale soltanto per ottenere un sottoinsieme
dei dati cambiati; i comandi avanti e indietro devono invece essere risolti dal
server, che restituisce il successivo o il precedente evento rilevante. Il
client può implementare `>>` e `<<` ripetendo queste richieste, ma non può
calcolare autonomamente quale evento venga dopo.

Per una squadra o un problema, gli incrementi temporali vanno inclusi nella
sequenza degli eventi rilevanti solo quando modificano effettivamente la vista
richiesta. Per esempio, possono cambiare la classifica a squadre ma non la
tabella dello stato problema-squadra.

### Uso futuro di Redis

Redis non richiede una dipendenza Python speciale per essere eseguito, ma il
pacchetto `redis` installabile con `pip` è soltanto il client: richiede un
server Redis già in esecuzione. Per lo sviluppo il server potrà essere
aggiunto al `docker compose`; non è quindi necessario introdurlo subito nel
codice applicativo. Per i test unitari si potrà usare un falso server o un
adapter in memoria, mentre i test di integrazione dovranno usare un'istanza
Redis reale separata. La documentazione ufficiale indica sia
`pip install redis` per il client sia Docker come avvio rapido del server
Redis ([guida redis-py](https://redis.io/docs/latest/develop/clients/redis-py/),
[installazione Redis](https://redis.io/docs/latest/operate/oss_and_stack/install/install-stack/)).

La cache va introdotta dopo il completamento della migrazione. Prima bisogna
definire il contratto della proiezione completa, il punto normalizzato, le
regole di invalidazione e il comportamento dopo revisioni retroattive. Redis
deve accelerare il calcolo, non diventare la fonte primaria della cronologia.

### Sincronizzazione gerarchica tra istanze

Una gara potrà dichiarare una catena di istanze, per esempio `padre` →
`figlio` → `nipote`, con nome e URL di ogni nodo. Il nodo padre invia gli
eventi al figlio e il figlio li inoltra al nipote. Il ruolo gerarchico è una
proprietà della gara e dell'istanza: sui nodi figli e nipoti gli eventi non
possono essere inseriti o revisionati tramite le normali API, nemmeno
dall'amministratore. Devono essere accettati soltanto dal canale di
sincronizzazione.

La sincronizzazione usa credenziali dedicate, con un ruolo distinto da
amministratore e inseritore. Un amministratore deve poter richiedere le
credenziali del sincronizzatore del nodo figlio; il sincronizzatore del figlio
deve poter ottenere quelle del nipote. Le credenziali devono essere revocabili
e non devono coincidere con quelle degli utenti ordinari.

L'invio non deve bloccare il padre: dopo aver registrato e processato
localmente un evento, il padre lo mette in una coda persistente di
sincronizzazione. Un worker indipendente invia gli eventi ai nodi successivi,
con timeout, ritentativi e stato osservabile. La coda deve essere ordinata per
gara e sequenza, non per ordine di arrivo: se arrivano prima gli eventi 27 e
poi 26, il 27 resta in attesa finché il 26 non è stato consegnato. Un evento
mancante non deve essere saltato in silenzio; deve produrre un errore e
bloccare esplicitamente la catena successiva fino a recupero o reset.

Il reset manuale della sincronizzazione deve operare soltanto sui nodi figli
e discendenti, azzerare il loro stato e ripartire dall'inizio della cronologia
del padre. Il padre non deve essere modificato né bloccato durante il reset.

### Log amministrativo e cronaca pubblica

La cronaca pubblica mostra gli eventi rilevanti quando il backend li rende
disponibili e gli incrementi temporali quando un client li richiede. Un nuovo
client pubblico parte dal momento del collegamento e non riceve
automaticamente tutta la cronologia precedente.

La modalità amministrativa mostra invece tutti gli eventi dall'inizio della
gara, con i dettagli riservati e lo stato della sincronizzazione. Revisioni,
eliminazioni logiche e cambi dei parametri devono comparire come eventi
distinti; i dati sensibili delle consegne restano esclusi dalla cronaca
pubblica.


## 9. Pacchetto `mathrace_interaction`

Il sottoprogetto è una libreria separata, ma fa parte del repository e del
comportamento operativo di `turing-dmf`. Non è una funzionalità web Django: è
un insieme di lettori, scrittori, filtri e convertitori di giornali di gara.

| Funzionalità | Implementazione | Stato | Endpoint mersenne |
|---|---|---|---|
| Individuazione della versione del giornale | `determine_journal_version.determine_journal_version` | Non migrata: mersenne userà direttamente l'ultima revisione supportata, `r25013`, senza mantenere la logica per riconoscere tutte le revisioni storiche | Nessuno |
| Elenco delle versioni supportate | `list_journal_versions.list_journal_versions` | Non migrata: non sarà mantenuto un elenco di revisioni storiche; il formato previsto sarà `r25013` | Nessuno |
| Lettura del journal | `journal_reader.journal_reader`, ultima revisione `JournalReaderR25013` | Implementata nel backend per la grammatica `r25013`, con estensioni mersenne separate per i journal estesi; le altre revisioni storiche non sono migrate | Nessuno |
| Scrittura del journal | `journal_writer.journal_writer`, ultima revisione `JournalWriterR25013` | Implementata nel backend per l'emissione `r25013` e per il journal esteso mersenne; non conserva la grammatica JSON storica di Turing né le altre revisioni | Nessuno |
| Conversione tra versioni del journal | `journal_version_converter` | Non prevista: non verrà mantenuta una catena di conversione tra revisioni storiche | Nessuno |
| Conversione journal live verso formato Turing live | `live_journal_to_live_turing.live_journal_to_live_turing` | Non prevista: non interessa mantenere il formato JSON o live storico di turing | Nessuno |
| Conversione formato Turing live verso journal | `live_turing_to_live_journal.live_turing_to_live_journal` | Non prevista: non interessa mantenere il formato JSON o live storico di turing | Nessuno |
| Filtri per ID, timestamp, eventi non gestiti e attributi | moduli `filter/journal_event_filterer*`, `strip_*` | Non migrata | Nessuno |
| Lettura live con limite di chiamate aperte | `filter.live_journal.LiveJournal` | Non migrata | Nessuno |
| Conversione timestamp | `time.convert_timestamp_to_number_of_seconds.convert_timestamp_to_number_of_seconds` | Non migrata | Nessuno |
| Accesso SSH a file remoti | `network.get_ssh_client`, `network.open_file_on_ssh_host` | Non migrata | Nessuno |
| Classifica Turing via Selenium | `network.turing_classification_selenium` | Non migrata | Nessuno |

Le classi versionate dei lettori e scrittori non sono duplicazioni casuali: ogni
versione gestisce differenze concrete nel formato dei giornali, nelle sezioni
di definizione, negli eventi e nei bonus. La decisione documentata è limitarsi
alla compatibilità con l'ultima revisione supportata, senza mantenere tutte le
revisioni storiche.

### Specifica tecnica del journal mersenne

mersenne supporta due formati journal (`r25013` legacy e mersenne esteso) e
due modalità (completa e incrementale). Ogni evento occupa una sola riga
fisica. `modalita` vale `completo` oppure `incrementale`. `punto_finale`
identifica `Y`; nella modalità incrementale è richiesto anche
`punto_iniziale`, che identifica `X`, e l'intervallo è `(X,Y]` secondo le
convenzioni di `PuntoGara`. Nel JSON nativo i punti risolti sono oggetti con
`sequenza` e `tempo`; nel journal esteso sono metadati posizionali della riga
`001`, mentre il legacy non contiene metadati di punto aggiuntivi.
Un export completo senza `Y` usa il punto corrente risolto; un export
incrementale contiene entrambi i punti risolti `X` e `Y`.
Un documento completo risolto contiene sempre la sequenza del punto finale;
una cronologia vuota usa `(0, null)`. I delimitatori parziali senza sequenza
restano ammessi nei documenti incrementali e nelle richieste di delimitazione;
non vengono normalizzati silenziosamente nel documento completo risolto.

Il journal legacy `r25013` conserva la grammatica emessa da mersenne compatibile
con `r25013`: `004` usa il placeholder `0000`, `110` conserva l'esito `0/1`
e non esistono revisioni o
eliminazioni rappresentate come nuovi eventi. Il completo legacy esporta lo
stato proiettato a `Y`, assorbendo le revisioni; il relativo incrementale
esporta soltanto una transizione rappresentabile e fallisce se dovrebbe
modificare retroattivamente dati già rappresentati a `X`. Prima di costruire
il delta, l'exporter verifica inoltre che `Y` non preceda `X`, riutilizza il
controllo F.4.C delle coordinate di creazione per una base `X` esplicita e
richiede che ogni elemento nuovo abbia tempo effettivo successivo a `X` (o,
quando coincide, un ordinamento successivo rappresentabile). L'assenza di `X`
resta invece la modalità distinta di export dall'inizio della cronologia.

Nel journal esteso una revisione operativa può riferirsi a un evento originario
precedente a `X`: il predecessore e lo snapshot della revisione sono sufficienti
per la riga del delta e non si richiede che l'evento originario sia ripetuto
nell'intervallo. Il legacy assorbe invece le revisioni soltanto quando il
risultato può essere rappresentato come una nuova riga compatibile con la base.

Il formato è identificato dalla riga `001`: il legacy usa
`--- 001 inizializzazione simulatore`, mentre l'esteso usa la riga `001` con
modalità e punti risolti. Nel JSON nativo i punti sono oggetti strutturati;
nel journal esteso sono metadati posizionali della riga `001`; il journal
legacy non contiene metadati di punto fuori dalla propria grammatica storica.
Il reader deve determinare la grammatica dalla riga `001` prima di
interpretare `004`, `005`, `110` e `121`.
Il journal esteso conserva definizioni originarie, eventi persistenti,
revisioni, eliminazioni e predecessori. Il completo contiene la cronologia
fino a `Y`; l'incrementale contiene gli eventi in `(X,Y]` e si applica soltanto
a una gara già coerente al punto `X`. Anche quando il tempo avanza senza nuovi
eventi persistenti, l'incrementale può contenere aggiornamenti virtuali. Il
journal non contiene le quattro viste derivate: esse sono presenti nel JSON e
vengono ricalcolate dopo l'import del journal.

Completo e incrementale condividono la validazione dello stato legacy: la
configurazione compatta, i parametri nullable, le liste bonus, le numerazioni
contigue e i nomi devono essere rappresentabili sia al punto di proiezione
richiesto sia, per un delta, alla base e al punto finale. Le configurazioni
effettive rappresentate dal legacy determinano anche il calendario degli
aggiornamenti virtuali: il calendario viene generato nuovamente con le funzioni
temporali autorevoli per l'intervallo, la durata di crescita, il punto finale,
l'avvio e l'eventuale `TERMINE` rappresentati; non viene ottenuto filtrando il
calendario amministrativo nativo e non contiene aggiornamenti successivi a
`TERMINE`.

Il legacy non emette timestamp nulli per gli eventi: una gara pre-avvio
costituita soltanto da configurazione e definizioni può essere esportata come
setup, ma un singolo evento con tempo nullo non rappresentabile viene rifiutato,
anziché trasformato silenziosamente in zero o nella stringa `NULL`. La
compatibilità con il reader storico va distinta in modo esplicito: la modalità
rigorosa può rifiutare consegne o chiusure anteriori al primo `101`, mentre la
modalità non rigorosa può accettare le consegne anteriori al primo `101` e altre
famiglie compatibili, con offset nullo prima dell'inizializzazione e con perdita
o arrotondamento temporale. Il primo `101`, quando presente, deve essere
coerente con il calendario storico rappresentato, normalmente a 60 secondi;
l'assenza di `101` non è da sola un errore. Questi sono limiti verificabili del
reader disponibile e non costituiscono una garanzia di riproduzione integrale
delle classifiche native, che il legacy non può offrire anche per l'assenza delle
chiavi di sorteggio.

Le definizioni originarie del journal mersenne esteso devono inoltre
identificare senza ambiguità la `chiave_sorteggio` persistente della gara e di
ogni squadra. Le chiavi sono dati funzionali immutabili, non ID ORM, numeri di
squadra o riferimenti logici; restano uguali dopo revisioni, eliminazioni,
reset e importazione. Il journal legacy conserva invece soltanto la propria
grammatica storica e non garantisce la riproducibilità del sorteggio nativo
mersenne. Nel journal esteso la chiave della gara è nell'intestazione `001`,
mentre le chiavi delle squadre sono nelle definizioni `005`; non sono aggiunte
a `002`, `031`, `035` o `036`. La compatibilità applicativa è limitata a
`r25013`; il reader originale disponibile richiede ancora `quesito` nelle
definizioni `004`, mentre mersenne ne omette intenzionalmente il delimitatore
nella propria emissione. Il JSON storico di Turing e le altre revisioni non
sono migrati.

Il journal esteso conserva inoltre i metadati di creazione delle definizioni
originarie mediante un campo posizionale prima del nome:
`CREAZIONE:<sequenza>@<tempo>`. Il tempo nullo è rappresentato da `NULL` e
resta distinto da `00:00:00.000`; per esempio `CREAZIONE:0@NULL` identifica
una definizione presente nella base pre-avvio. Il campo compare soltanto nelle
definizioni estese `004` e `005`, non nelle revisioni strutturali e non nel
journal legacy.

Nel formato esteso `NULL` resta distinto da `00:00:00.000` anche nei punti e
nei timestamp degli eventi: prima dell'avvio il tempo di gara e il tempo di
registrazione possono essere nulli; dopo l'avvio un evento che richiede un
tempo definito non può tornare a `NULL`. Le coordinate `X` e `Y` omesse nelle
richieste sono risolte dal backend e non equivalgono a coordinate esplicite
`0@NULL`.

Tutti i journal usano il tempo di gara come timestamp della riga e `PROT` per
l'ordine globale del formato esteso. Non vengono esportati ID ORM né autori
originali: l'importatore diventa autore di tutti gli eventi.

I punti risolti `X` e `Y` sono metadati del JSON nativo e dell'API di
import/export, non campi della grammatica legacy. Il legacy conserva soltanto
la grammatica storica e non riceve una riga di metadati aggiuntiva. Nel journal
esteso sono rappresentati posizionalmente sulla riga `001`, mantenendo il
marcatore concordato:

```text
--- 001 inizializzazione simulatore, formato mersenne esteso completo CHIAVE:<chiave-gara> Y=<sequenza>@<tempo>
--- 001 inizializzazione simulatore, formato mersenne esteso incrementale CHIAVE:<chiave-gara> X=<sequenza>@<tempo> Y=<sequenza>@<tempo>
```

La grammatica permette di distinguere modalità, punti con la stessa sequenza e
un punto finale successivo all'ultimo evento persistente, senza introdurre JSON
nel journal. Il timestamp usa `HH:MM:SS.mmm`.
Nel JSON la serializzazione di `tempo` deve rimanere quella usata da
`api.punto_gara.PuntoCorrenteRisposta` e dai punti risolti degli endpoint
incrementali.

I codici di `r25013` già esistenti sono questi, nell'ordine tipico dei file.
`002` è la definizione corrente, introdotta da `r17548`, più permissiva perché
rappresenta in una sola riga anche gare con squadre ospiti e le soglie
compatte degli incrementi.
`003` è la definizione legacy e viene mantenuta soltanto per documentare i
file storici: mersenne non la deve emettere. Nella grammatica legacy di `002`
e in `003`, le durate e le soglie temporali sono espresse in minuti; nella
grammatica estesa di `002` sono espresse in secondi.

| Codice | Significato in mersenne | Dati e sintassi del journal | Campi JSON non mappati nel journal | Dati del journal non mappati nel JSON |
|---|---|---|---|---|
| `001` | Inizio file e identificazione del formato | Legacy: `--- 001 inizializzazione simulatore`; esteso completo: `--- 001 inizializzazione simulatore, formato mersenne esteso completo CHIAVE:<chiave-gara> Y=<sequenza>@<tempo>`; esteso incrementale: `--- 001 inizializzazione simulatore, formato mersenne esteso incrementale CHIAVE:<chiave-gara> X=<sequenza>@<tempo> Y=<sequenza>@<tempo>`. `<tempo>` usa `HH:MM:SS.mmm`; `X` e `Y` sono i punti risolti. La grammatica legacy resta invariata. | — | — |
| `002` | Configurazione compatta della gara | Legacy: `numero_squadre[+numero_squadre_ospiti][:punti_iniziali_squadra] numero_problemi[:valore_iniziale_predefinito] n[.limite_errori][;k] durata_in_minuti[-riduzione_soglia_in_minuti]`. Esteso: gli stessi campi e posizioni, ma `durata_secondi[-riduzione_soglia_secondi]`, seguiti in ordine da `durata_oscuramento_secondi`, `intervallo_incremento_punti_problema_secondi`, `incremento_punti_problema_per_intervallo`, `incremento_punti_problema_per_risposta_errata`, `penalita_punti_squadra_per_risposta_errata`, `moltiplicatore_jolly`, `criteri_spareggio`, `criterio_assegnazione_premi`. `n` è il blocco delle soluzioni corrette per la crescita; `.limite_errori` è il limite degli errori incrementanti per squadra; `;k` è il blocco degli incrementi per errore. Il prefisso rappresenta squadre ospiti, punti iniziali, valore iniziale predefinito, durata e riduzione della soglia. `031` usa esattamente la forma estesa completa, seguita dalle liste bonus e superbonus. Nel legacy i campi aggiuntivi non sono rappresentabili. | Nel legacy: oscuramento, intervallo e valori degli incrementi, penalità, moltiplicatore jolly, spareggi e premi. Nell'esteso questi campi sono nel blocco aggiuntivo. | Cardinalità e forma compatta storica. |
| `003` | Configurazione legacy della gara, esclusa dall'export | Dopo i dati di squadre e problemi: `punti_iniziali_squadra`, cardinalità storiche delle liste bonus e superbonus, `blocco_incremento_punti_problema_dopo_soluzioni_corrette`, `max_risposte_errate_per_squadra_per_incremento_punti_problema`, `blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette`, tipo di gara storico, `durata_in_minuti` e soglia temporale in minuti. Il codice è in blacklist. | `durata_oscuramento_secondi`, `intervallo_incremento_punti_problema_secondi`, `incremento_punti_problema_per_intervallo`, `penalita_punti_squadra_per_risposta_errata`, `moltiplicatore_jolly`, `criteri_spareggio`, `criterio_assegnazione_premi` e i valori completi delle liste bonus/superbonus. | Il tipo di gara storico, le cardinalità duplicate e i tempi espressi in minuti. |
| `004` | Definizione di un problema | Legacy: `--- 004 numero valore 0000 nome`; esteso: `--- 004 numero valore risposta CREAZIONE:<sequenza>@<tempo> nome`. Nel legacy `0000` è il placeholder della risposta ufficiale; nel formato esteso il campo di creazione precede il nome effettivo del problema. `NULL` indica un tempo nullo. | Metadati JSON ulteriori del problema non previsti da questa riga. | La forma numerica compatta legacy, il placeholder `0000` e il metadato di creazione esteso. |
| `005` | Definizione di una squadra | Legacy: `--- 005 numero ospite nome`; esteso: `--- 005 numero chiave_sorteggio ospite CREAZIONE:<sequenza>@<tempo> nome`. `ospite` vale `0` o `1`; la chiave e il metadato di creazione appartengono esclusivamente alla definizione originaria estesa. | Metadati JSON ulteriori della squadra non previsti da questa riga. | La codifica numerica legacy di `ospite`, la chiave e il metadato di creazione estesi. |
| `011` | Lista dei bonus dopo le risposte corrette | `--- 011 cardinalità valore_1 ... valore_n`; valori in ordine decrescente. | Nessuno se la lista JSON viene esportata integralmente. | La cardinalità duplicata e la convenzione testuale della riga. |
| `012` | Lista del superbonus dopo la soluzione completa | `--- 012 cardinalità valore_1 ... valore_n`; valori in ordine decrescente. | Nessuno se la lista JSON viene esportata integralmente. | La cardinalità duplicata e la convenzione testuale della riga. |
| `031` | Revisione generale configurazione gara | `<tempo> 031 <configurazione-estesa-002> <N> <bonus-1> ... <bonus-N> <M> <superbonus-1> ... <superbonus-M> PROT:<sequenza>`. La riga rappresenta una sola revisione persistente e contiene entrambe le liste complete. Non contiene un predecessore esplicito: la catena è determinata dall'ordine delle revisioni. I campi relativi a squadre e problemi della configurazione descrivono cardinalità e parametri, non creano né eliminano risorse. | Viste derivate. | — |
| `032` | Revisione unaria problema | `<tempo> 032 <predecessore> <numero-originale> <numero-effettivo> <valore> <risposta> <nome-problema> PROT:<sequenza>`, con predecessore `DEF:n` o `PROT:n`. Il payload segue la forma estesa di `004`, senza chiave di sorteggio né delimitatore aggiuntivo; il primo numero identifica la risorsa originaria e il secondo quello effettivo risultante. | Viste derivate. | — |
| `033` | Revisione multiaria problemi | Una sola riga con cardinalità `N` e `N` coppie predecessore/snapshot separate da `\|`, incluso il delimitatore iniziale e quello prima del `PROT` finale. | Viste derivate. | — |
| `034` | Eliminazione problema | `<tempo> 034 <predecessore> <numero-originale> PROT:<sequenza>`, con predecessore `DEF:n` o `PROT:n`; non produce uno snapshot né riattiva la risorsa. | Viste derivate. | — |
| `035` | Revisione unaria squadra | `<tempo> 035 <predecessore> <numero-originale> <numero-effettivo> <ospite> <nome-squadra> PROT:<sequenza>`, con predecessore `DEF:n` o `PROT:n`. Il payload contiene soltanto i dati revisionabili della squadra e non ripete la chiave di sorteggio immutabile di `005`; il primo numero identifica la risorsa originaria e il secondo quello effettivo risultante. | Viste derivate. | — |
| `036` | Revisione multiaria squadre | Una sola riga con cardinalità `N` e `N` coppie predecessore/snapshot separate da `\|`, incluso il delimitatore iniziale e quello prima del `PROT` finale. Ogni snapshot contiene soltanto i dati revisionabili e non la chiave di sorteggio immutabile. | Viste derivate. | — |
| `037` | Eliminazione squadra | `<tempo> 037 <predecessore> <numero-originale> PROT:<sequenza>`, con predecessore `DEF:n` o `PROT:n`; non produce uno snapshot né riattiva la risorsa. | Viste derivate. | — |
| `041` | Revisione esclusiva bonus ordine | `<tempo> 041 <N> <bonus-1> ... <bonus-N> PROT:<sequenza>`. È una rappresentazione specializzata della stessa catena `RevisioneGara` e modifica esclusivamente la lista dei bonus d'ordine. | Viste derivate. | — |
| `042` | Revisione esclusiva superbonus | `<tempo> 042 <M> <superbonus-1> ... <superbonus-M> PROT:<sequenza>`. È una rappresentazione specializzata della stessa catena `RevisioneGara` e modifica esclusivamente la lista dei superbonus. | Viste derivate. | — |
| `200` | Avvio gara | Timestamp relativo e testo `inizio gara`, con `PROT` nell’esteso. | Dati derivati delle viste. | Testo descrittivo storico. |
| `101` | Avanzamento temporale virtuale | Timestamp relativo e testo dell'aggiornamento. | Dati derivati delle viste. | Testo del timer storico. |
| `901` | Aggiornamento del secondo timer | Timestamp relativo e dati del secondo timer; viene ignorato dal reader principale. | Non esiste un secondo timer nel JSON nativo. | Il secondo timer storico. |
| `110` | Consegna | Legacy: timestamp, squadra, problema, esito `0`/`1`, `PROT`. Esteso: timestamp, squadra, problema, risposta numerica, `PROT`; la correttezza viene ricalcolata. | Dati derivati delle viste. | Testo descrittivo storico. |
| `111` | Revisione consegna | `<tempo-revisione> 111 <PROT-predecessore> <tempo-effettivo> <altri-campi-evento-originario> PROT:<sequenza>`. Il tempo effettivo è sempre presente, anche quando invariato. | Dati derivati delle viste. | — |
| `112` | Eliminazione consegna | Timestamp, `PROT` del predecessore e `PROT` della revisione eliminativa. | Dati derivati delle viste. | — |
| `120` | Selezione del jolly | Timestamp, squadra, problema, `PROT` e testo descrittivo. | Dati derivati delle viste. | Testo descrittivo storico. |
| `121` | Fine inserimento jolly | Timestamp e `PROT`; nel formato legacy conserva la semantica storica di chiusura/timeout degli inserimenti. | Dati derivati delle viste. | — |
| `122` | Revisione jolly | `<tempo-revisione> 122 <PROT-predecessore> <tempo-effettivo> <altri-campi-evento-originario> PROT:<sequenza>`. Il payload segue l'ordine di `120`. | Dati derivati delle viste. | — |
| `123` | Eliminazione jolly | Timestamp, `PROT` del predecessore e `PROT` della revisione eliminativa. | Dati derivati delle viste. | — |
| `130` | Bonus manuale | Timestamp, squadra, punti, `PROT` e testo descrittivo. | Dati derivati delle viste. | Testo descrittivo storico. |
| `131` | Revisione bonus manuale | `<tempo-revisione> 131 <PROT-predecessore> <tempo-effettivo> <altri-campi-evento-originario> PROT:<sequenza>`. Il payload segue l'ordine di `130`. | Dati derivati delle viste. | — |
| `132` | Eliminazione bonus manuale | Timestamp, `PROT` del predecessore e `PROT` della revisione eliminativa. | Dati derivati delle viste. | — |
| `201` | Sospensione gara | Timestamp relativo, `PROT` nell’esteso e testo di sospensione. | Dati derivati delle viste. | Testo descrittivo storico. |
| `202` | Ripresa gara | Timestamp relativo, `PROT` nell’esteso e testo di ripresa. | Dati derivati delle viste. | Testo descrittivo storico. |
| `210` | Fine gara | Timestamp relativo, `PROT` nell’esteso e testo storico `fine gara`. | Dati derivati delle viste. | Testo descrittivo storico. |
| `999` | Fine file | Riga esatta `--- 999 fine simulatore`; nessun dato di gara. | Tutti i dati JSON della gara. | Testo fisso di chiusura. |

Il confronto con la configurazione JSON di mersenne non è uno a uno. I tre
valori compatti di `002` corrispondono a:

- `n`: blocco dell'incremento temporale dopo le soluzioni corrette;
- il valore dopo il punto: limite individuale degli errori incrementanti;
- il valore dopo il punto e virgola: blocco degli incrementi per errore.

Nel prefisso compatto un componente omesso mantiene il default previsto dal
reader e non equivale a zero; `0` è invece un valore esplicito quando ammesso
dal modello. Il formato esteso usa `NULL` soltanto per i parametri nullable
che risultano effettivamente nulli; non usa `NULL` per sostituire un campo
omesso dalla grammatica legacy. `criteri_spareggio` vuota è rappresentata con
il token riservato `[]`; le liste bonus vuote sono rappresentate con
cardinalità `0` nelle righe `011`, `012`, `041` e `042`, senza campi
posizionali aggiuntivi. Le liste non nullable devono rispettare i vincoli del
modello `Gara`.

Poiché `002` contiene un solo valore iniziale ausiliario mentre il JSON può
conservare valori diversi per i singoli problemi, il journal esteso usa `0`
quando non esistono problemi e il valore del problema col numero più basso
negli altri casi. I valori effettivi restano nelle definizioni `004`, `032` e
`033`; il valore compatto non costituisce un nuovo vincolo di uniformità.

Le liste complete dei bonus e dei superbonus della configurazione originaria
sono rappresentate esclusivamente da `011` e `012`; non sono duplicate in
`002`. Restano realmente mancanti in `002` il moltiplicatore jolly, la
penalità per risposta errata, gli incrementi numerici completi, l'intervallo
di incremento, l'oscuramento, i criteri di spareggio e il criterio premi.
L'estensione `002` condivide il prefisso storico con `002` legacy e aggiunge
in coda le posizioni necessarie per i parametri mancanti. `031` usa esattamente
lo stesso blocco completo, preceduto dal tempo di gara della revisione e
seguito da `PROT`. L'ordine aggiuntivo è:

```text
durata_oscuramento_secondi
intervallo_incremento_punti_problema_secondi
incremento_punti_problema_per_intervallo
incremento_punti_problema_per_risposta_errata
penalita_punti_squadra_per_risposta_errata
moltiplicatore_jolly
criteri_spareggio
criterio_assegnazione_premi
```

Nel blocco esteso i valori interi sono decimali senza arrotondamento; `NULL`
è il valore posizionale per un parametro nullable. `criteri_spareggio` è una
lista ordinata separata da `|`, oppure `[]` quando vuota, mentre
`criterio_assegnazione_premi` è una
stringa singola o `NULL`; i valori devono appartenere all'insieme accettato
dal modello `Gara`. I valori omessi dalla grammatica legacy restano distinti
da `NULL`: nell'esteso devono essere serializzati esplicitamente quando fanno
parte della configurazione risultante.

I valori `bonus_punti_per_ordine_risposte_corrette` e
`bonus_punti_per_soluzione_completa` restano nelle righe `011` e `012` nella
definizione originaria. Nelle revisioni `031` la configurazione risultante
contiene entrambe le liste, precedute dalle rispettive cardinalità, mentre non
si creano eventi separati se una sola revisione persistente modifica più parti
della configurazione. Le durate del prefisso legacy sono
in minuti; nel formato esteso le stesse posizioni sono in secondi e conservano
anche valori non divisibili per 60. La posizione `riduzione_soglia` vale
`durata_totale - durata_crescita`. Il formato legacy continua invece a
rifiutare una durata non rappresentabile esattamente in minuti.

Il legacy rifiuta inoltre configurazioni con parametri aggiuntivi diversi dai
default storici, un blocco per risposta errata diverso da `1` o numerazioni
attive non contigue. Nel completo, gli eventi operativi riferiti a risorse
assenti al punto esportato sono esclusi dalla proiezione legacy, senza
rifiutare necessariamente l'intero export; nell'incrementale, invece, la
rappresentazione effettiva alla base e quella finale devono avere le stesse
definizioni e la base deve essere un prefisso invariato della rappresentazione
finale. Una transizione che modifichi una definizione, una configurazione o un
evento già rappresentato viene rifiutata, mentre il delta è il solo suffisso
nuovo rappresentabile. I tempi delle righe operative legacy sono i tempi
effettivi risultanti dalla proiezione, non i timestamp amministrativi delle
revisioni; gli eventi con tempo effettivo uguale sono ordinati con la
sequenza persistente, anteponendo gli aggiornamenti virtuali privi di
sequenza. Le operazioni effettive che resterebbero dopo `TERMINE`, e quindi
verrebbero ignorate dal reader storico, rendono l'export non rappresentabile;
le revisioni amministrative assorbibili nello stato precedente e gli
aggiornamenti virtuali successivi a `TERMINE` non vengono emessi.

Il numero dopo il codice dell'evento non è un ID database: quando compare
`PROT:<sequenza>` è il numero di protocollo, cioè la stessa `sequenza` globale
assegnata dall'istanza mersenne. Le revisioni devono riferirsi a questo numero
di protocollo e non a un identificativo locale nuovo. Se un codice storico non
contiene già un numero di protocollo, l'estensione mersenne deve aggiungerlo
senza cambiare il significato dei campi storici.

Una riga di revisione contiene il `PROT` del predecessore, lo snapshot
completo risultante e il nuovo `PROT`. Per `111`, `122` e `131` il timestamp
iniziale è il tempo di gara di registrazione della revisione e il campo subito
dopo il predecessore è il tempo effettivo risultante dell'evento; entrambi
usano `HH:MM:SS.mmm`. Le eliminazioni `112`, `123` e `132` non contengono il
secondo tempo perché non producono uno snapshot effettivo dell'evento.
Una definizione `004` o `005` non ha
sequenza globale: per la prima revisione il predecessore è quindi `DEF:<numero>`.

La grammatica operativa completa è:

```text
<tempo-revisione> <codice> <PROT-predecessore> <tempo-effettivo> <altri-campi-evento-originario> PROT:<sequenza>
```

Il `<tempo-revisione>` iniziale è il tempo di gara in cui viene registrata la
revisione; `<tempo-effettivo>` è il tempo risultante dell'evento revisionato.
Entrambi sono obbligatori e usano `HH:MM:SS.mmm`. Per `112`, `123` e `132`
resta invece la forma breve con solo predecessore e nuovo `PROT`, perché
l'eliminazione non produce uno snapshot effettivo.
`DEF:n` identifica il numero originario immutabile della definizione e resta
invariato dopo revisioni, scambi di numerazione ed eliminazioni. `PROT:n`
identifica invece un evento persistente o una revisione. Le revisioni successive
usano il `PROT` dell'ultima revisione. Una revisione multiaria ha grammatica `<tempo> <codice> <N> | <predecessore-1> <snapshot-1> | ... | <predecessore-N> <snapshot-N> | PROT:<sequenza>`, con `N >= 2` e un solo evento atomico. I delimitatori `|` sono obbligatori anche prima del primo elemento e prima del `PROT` finale. Ogni coppia identifica una risorsa distinta; i predecessori possono essere misti fra `DEF` e `PROT`. Nei nomi testuali un `|` letterale si rappresenta come `\|`, e una barra inversa letterale come `\\`; il parser deve riconoscere soltanto i separatori non sottoposti a escaping. Una riga
di eliminazione contiene il `PROT` del predecessore e
il nuovo `PROT`, senza riattivare l'evento.

Per revisioni ed eliminazioni non esiste ancora un codice in `r25013`. La
specifica mersenne usa i codici aggiuntivi seguenti esclusivamente nel journal
esteso; il journal legacy non li emette:

| Evento originale | Modifica | Eliminazione | Significato |
|---|---|---|---|
| `110` consegna | `111` | `112` | revisione o eliminazione di una consegna |
| `120` jolly | `122` | `123` | revisione o eliminazione di un jolly; `121` chiude gli inserimenti |
| `130` bonus manuale | `131` | `132` | revisione o eliminazione di un bonus manuale |
| `002` configurazione gara | `031` | — | revisione completa della configurazione |
| `011` bonus configurabili | `041` | — | revisione completa dei bonus |
| `012` superbonus configurabili | `042` | — | revisione completa dei superbonus |
| `004` problema | `032`/`033` | `034` | revisione unaria/multiaria o eliminazione |
| `005` squadra | `035`/`036` | `037` | revisione unaria/multiaria o eliminazione |

Per le revisioni di gara, problema e squadra il codice identifica già il tipo
concreto dell'oggetto e la riga contiene tutti i suoi campi effettivi; non si
introduce un codice generico che perda questa distinzione. La configurazione
gara è quindi riscritta integralmente da `031`, senza un riferimento separato
alla configurazione originale.

Per consegna, jolly e bonus manuale la revisione indica il predecessore tramite
`PROT`; per problemi e squadre il predecessore è tipizzato e distingue la
revisione unaria da quella multiaria. Le revisioni `031`, `041` e `042` della
gara appartengono alla stessa catena lineare e non contengono un predecessore
esplicito. Le revisioni sono snapshot completi e
le revisioni multiarie sono atomiche. `041` e `042` appartengono alla stessa
catena lineare di `031` e sono ammesse soltanto quando modificano esclusivamente
la rispettiva lista; se una revisione modifica entrambe le liste o qualsiasi
altro parametro, usa `031`. Una singola revisione persistente non viene mai
suddivisa in più righe journal. L'eliminazione chiude la catena.

Le revisioni valide restano proiettabili ai punti storici precedenti agli eventi
successivi. Le letture autonome di consegne, jolly e bonus manuali escludono gli
eventi collegati a problemi o squadre eliminate al punto richiesto, senza
creare eliminazioni a cascata; le cronologie amministrative restano consultabili.
Il reset conserva le revisioni strutturali e le rinumera globalmente in modo
consecutivo, invalidando semanticamente i vecchi punti storici basati sulle
sequenze precedenti.

Nel JSON nativo, le revisioni compaiono esclusivamente nella cronologia e
conservano sia `campi_modificati`, cioè la modifica amministrativa registrata,
sia lo snapshot risultante, che deve essere ottenuto applicando la modifica e
verificato dal replay. Le definizioni originarie restano nelle sezioni
`gara`, `squadre` e `problemi`; gli autori originali sono omessi e l'importatore
diventa autore degli eventi. Le quattro viste derivate complete, comprese le
strutture annidate `per_squadra`, sono presenti dopo ogni elemento della
cronologia ma non sono fonti autoritative.

Il journal non è una codifica completa del JSON nativo: restano intenzionalmente
fuori dal journal, salvo i campi esplicitamente previsti dalle sue righe, il
nome della gara, i timestamp assoluti, gli autori, i riferimenti logici opachi,
la distinzione fra `campi_modificati` e snapshot completi e tutte le viste
derivate. Queste differenze non autorizzano a ricostruire tali dati con testo
descrittivo o con ID ORM; il JSON resta il formato di scambio completo.

I codici `031`, `041` e `042`, come gli altri codici di revisione ed
eliminazione aggiunti da mersenne, appartengono esclusivamente al journal
esteso: il legacy non li emette. Una variazione effettiva della configurazione
fra la base e il punto finale rende il delta legacy non rappresentabile e deve
essere rifiutata. Questi codici estesi non modificano retroattivamente i
codici `r25013`. Il controllo automatico delle collisioni deve essere eseguito
prima di congelare la tabella. Il tempo di gara usa millisecondi nel testo
(`HH:MM:SS.mmm`); non si esportano timestamp assoluti, ID del database o
autori originali.

Gli esempi completi JSON e journal presenti in questa versione sono generati
dallo stesso scenario documentale costruito con le funzionalità esistenti del
backend. Il parser del journal esteso completo valida la grammatica e
l'importazione F.6.1--F.6.2 riutilizza la persistenza JSON transazionale,
ricalcola le proiezioni e verifica il round-trip delle righe effettivamente
rappresentate. Gli aggiornamenti virtuali sono dati derivati: quelli presenti
nel documento vengono verificati, mentre quelli illustrativamente omessi
possono essere rigenerati al riesportare. L'importazione del journal esteso
incrementale è riconosciuta ma resta rifiutata dall'importatore completo fino
all'applicazione dei delta. F.6.3 implementa il parsing e l'importazione
transazionale del journal legacy completo. Nel legacy l'esito `1` significa
corretta e `0` errata; l'importazione lo converte rispettivamente nelle
risposte sintetiche native `0` e `1`, senza ricostruire risposte numeriche
originarie. Le definizioni 004 usano il placeholder `0000`, i protocolli non
diventano sequenze native e le nuove sequenze persistenti sono consecutive
nell'ordine rappresentato; le chiavi di sorteggio sono nuove e i metadati di
creazione iniziali sono `(0,null)`. La modalità temporale è esplicita: quella
mersenne conserva i timestamp `HH:MM:SS.mmm`, quella storica accetta anche i
secondi interi, applica l'offset dal primo 101 nell'ordine di lettura e
distingue strict e non-strict secondo le famiglie effettivamente controllate
dal reader. Nella modalità storica la disambiguazione al millisecondo è
applicata alle consegne, ai jolly e ai bonus manuali, cioè alle famiglie che
il reader tratta come eventi temporali; il tempo disambiguato è conservato
coerentemente in `tempo_gara`, `tempo_registrazione`, timestamp assoluto,
cronologia e punto finale. Una cronologia che non può essere rappresentata
coerentemente dal modello nativo viene rifiutata. Per uno stato amministrativo
(`121`, `200`, `201`, `202` o `210`) collocato nello stesso secondo storico
dell'ultima operazione disambiguata, il parser può riusare l'ultimo istante
disambiguato per mantenere l'ordine nativo; non applica questa normalizzazione
agli stati appartenenti a un secondo precedente. Il primo evento disambiguato
allo stesso istante dell'avvio segue l'origine iniziale del reader e diventa
`00:00:00.001`. La modalità storica accetta le varianti r25013 verificate nelle
tre fixture reali disponibili: commenti, il commento finale di `002`, il
placeholder testuale `quesito` nelle definizioni `004`, le descrizioni storiche
di `110`, `120` e `130`, il testo `timeout jolly` di `121`, il testo `termine
gara` di `210` e il suffisso `orologio` degli aggiornamenti `101`. Accetta
inoltre `901` come annotazione del secondo timer, che il reader r25013 ignora e
che non ha una rappresentazione persistente nativa; la riga originale resta
comunque conservata nel contenitore sorgente. Questa estensione riguarda
soltanto la lettura storica: l'emissione mersenne non cambia grammatica e non
reintroduce `quesito`.

Il reader r25013 disponibile al momento del controllo è quello del repository
esterno alla revisione `fa170a5b7d6514af39bc6f2a5e47fc0db14897b4`. Esso
richiede ancora il token `quesito` in `004`, mentre il journal emesso da
mersenne lo omette per decisione approvata. I tre journal storici reali vengono
letti direttamente dal reader, ma un journal emesso da mersenne non può quindi
essere dichiarato compatibile end-to-end con questa copia non aggiornata; non è
stata trovata una versione aggiornata senza tale requisito. La modalità storica
del parser mersenne è perciò verificata separatamente dalla compatibilità
diretta di emissione.

Gli aggiornamenti storici `101` usati per il primo offset e quelli entro la
durata di crescita possono essere rappresentati come virtuali nativi. Gli
aggiornamenti successivi alla crescita sono invece marcatori dell'orologio
storico: vengono verificati nell'ordine temporale, ma non diventano eventi
virtuali di scoring e non alterano il calendario nativo. Il codice `901` segue
la stessa regola di perdita intenzionale e non determina il punto finale nativo;
la sua riga resta soltanto nel contenitore sorgente storico. La verifica della
perdita del punto finale confronta comunque integralmente configurazione,
definizioni ed eventi persistenti: una consegna successiva alla crescita resta
obbligatoriamente rappresentata e non rende il round-trip non valido. Quando
il punto storico eccede quello riesportabile, il callback usa il documento JSON
autorevole già costruito dal core e richiede che il journal legacy termini
esattamente all'ultimo evento persistente o virtuale nativo rappresentabile.
Non sono quindi ammesse riduzioni arbitrarie del punto finale: la sola coda
temporale storica non rappresentabile oltre la crescita può essere perduta.
Due o più marker `101` identici oltre la crescita sono ammessi come annotazioni storiche
ridondanti, senza virtuali nativi duplicati. Più chiusure storiche `121` non
vengono cancellate o sostituite automaticamente: sono conservate come eventi
amministrativi rappresentabili, mentre il reader storico espone soltanto
l'ultima chiusura nel proprio campo ausiliario.

La Disfida 2024 è stata importata transazionalmente con entrambe le righe
`121`. Le proiezioni prima della prima chiusura, fra le due chiusure e dopo la
seconda sono state confrontate nella stessa gara: la prima chiusura attiva i
jolly, la seconda non produce una nuova attivazione e le API native successive
mantengono una sola transizione di stato. La riesportazione legacy ed estesa
conserva entrambe le registrazioni. Il reader storico continua invece a
esporre soltanto l'ultimo timestamp ausiliario; questa è una differenza
intenzionale di rappresentazione, non una seconda operazione nativa.

L'archivio permanente dei test contiene le tre fixture r25013 originali di
`mathrace_interaction` in `backend/tests/data/2023/disfida.journal`,
`backend/tests/data/2024/disfida.journal` e
`backend/tests/data/2024/february_9_short_run.journal`, copiate senza
modifiche salvo la conversione manuale autorizzata dei terminatori CRLF in LF
dello short run. Contiene inoltre l'ultimo snapshot numerico di ciascuna
manifestazione r25013 individuata in `turing-live-logs`: `DMFsfida` 2024
(548), `DreaMsfida` 2025 (593) e 2026 (585), `disfida` 2025 (712) e 2026
(676), `disfida-femminile` 2025 (653), `smartematica` 2025 (574) e 2026
(707). Lo snapshot `disfida` 2024 (686) non è duplicato perché coincide
byte per byte con la fixture originale 2024. Le copie sono verificate nel
test di archivio per cronologia, sequenze e punto finale; la compatibilità
con il reader storico è una verifica separata e non viene inferita dalla
sola presenza del file.

La scansione ha classificato tutti i nove snapshot di `turing-live-logs`
come `r25013`. Tutte le 11 fixture dell'archivio sono analizzabili in
modalità storica non-strict; i tre journal originari sono inoltre compatibili
con strict secondo le regole del reader. Sono state autorizzate due modifiche
manuali dopo l'acquisizione: in `DMFsfida` 2024 il timestamp di `TERMINE` è
stato corretto da `01:30:00.000` a `01:30:25.487`, dopo l'ultima operazione, e
nei terminatori di `february_9_short_run.journal` CRLF è stato convertito in LF.
Le altre righe sono rimaste inalterate. Il parser non corregge automaticamente
inversioni temporali: un TERMINE precedente a un'operazione continua a
essere rifiutato.

Il confronto indipendente con il reader r25013 disponibile alla revisione
`fa170a5b7d6514af39bc6f2a5e47fc0db14897b4` coincide per famiglia, squadra,
problema, esito, punti, tempo normalizzato e ordine in tutte le 11 fixture:
704, 134, 698, 7, 165, 740, 352, 678, 84, 800 e 372 operazioni,
rispettivamente secondo l'ordine dell'archivio. I digest congelati nel test
di regressione sono aspettative indipendenti dal parser di mersenne; le
differenze intenzionali dei nomi e delle annotazioni restano documentate.

Un test separato confronta inoltre, per tutte le 11 fixture, durata, crescita,
cardinalità ufficiali e ospiti, numerazioni, liste bonus e superbonus, valori
iniziali individuali e risposta sintetica `0000`. Le aspettative sono fissate
indipendentemente dal parser attraverso i dati sorgente delle fixture.

Nei journal privi di eventi `121`, il reader può comunque restituire scelte
jolly, ma il journal non consente di stabilire se e quando il motore storico
abbia attivato i jolly. L'equivalenza delle operazioni lette non implica quindi
equivalenza dei punteggi storici; non vengono inventate chiusure `121`.

La compatibilità semantica in emissione è stata verificata su una gara
sintetica reale del backend: l'output dell'exporter mersenne è stato letto dal
reader r25013 `fa170a5b7d6514af39bc6f2a5e47fc0db14897b4` dopo avere aggiunto,
soltanto in una copia temporanea, il token `quesito` richiesto dalle sue
definizioni `004`. Configurazione, durata, crescita, squadre ufficiali e
ospiti, valori iniziali, liste bonus e superbonus, consegne corrette ed errate,
jolly, bonus manuale, tempi normalizzati e ordine sono coincidenti. I
protocolli sono stati verificati nel journal emesso e composto dal parser; il
reader disponibile non li espone come dato semantico confrontabile. Lo stesso
scenario verifica inoltre il consumo di un journal completo ricostruito da un
incrementale legacy, con uguaglianza della firma persistente. Questo è un
confronto semantico con adattamento della fixture, non una compatibilità
end-to-end diretta dell'emissione, perché il reader disponibile continua a
richiedere `quesito`.

Le importazioni transazionali diagnostiche delle 11 fixture sono terminate
con commit riuscito. I tempi osservati in SQLite isolato sono: short run
`2.0 s`, DreaMsfida 2026 `18.7 s`, DreaMsfida 2025 `32.8 s`, DMFsfida 2024
`22.6 s`, Disfida femminile 2025 `96.8 s`, Smartematica 2026 `114.1 s`,
Disfida 2023 `351.5 s`, Smartematica 2025 `348.6 s`, Disfida 2025
`402.3 s`, Disfida 2024 `532.5 s` e Disfida 2026 `578.9 s`. Ogni
importazione completa ha eseguito due esportazioni JSON, ha completato tutte
le chiamate `_viste()` osservate e ha raggiunto il callback legacy e il
commit. La diagnosi mostra quindi un costo generale e progressivo delle
proiezioni ripetute, non un blocco specifico della Disfida 2024; caching,
riduzione dei ricalcoli e ottimizzazione delle query restano rinviati ad A10.

Una verifica separata ha cancellato un'importazione durante la costruzione
delle viste dopo `0.520 s`: i record preesistenti di tutte le 16 tabelle sono
rimasti identici e non è rimasta alcuna gara parziale. Questa verifica del
rollback per cancellazione è distinta dalle verifiche dei rifiuti applicativi.

Sono rappresentabili anche sospensioni aperte e TERMINE durante una
sospensione; gli aggiornamenti virtuali presenti sono verificati come
sottosequenza ordinata del calendario autorevole e quelli legittimamente
mancanti possono essere rigenerati al riesportare. Il round-trip garantisce
l'equivalenza semantica dei dati rappresentabili, non l'identità testuale,
delle risposte numeriche originarie, delle chiavi di sorteggio o dei campi
storici che il reader non propaga.

Esempio completo, corrispondente alla gara dell'esempio JSON nativo:

```text
--- 001 inizializzazione simulatore, formato mersenne esteso completo CHIAVE:101 Y=27@00:04:00.000
--- 002 2+1:NULL 2:20 2.1;1 300-60 0 30 2 3 10 2 punteggio_jolly|punteggi_problemi|numero_squadra NULL
--- 011 3 20 15 10
--- 012 2 50 40
--- 004 1 20 1234 CREAZIONE:0@NULL Problema 1
--- 004 2 20 2345 CREAZIONE:0@NULL Problema 2
--- 005 1 1 0 CREAZIONE:0@NULL Squadra Alfa (--)
--- 005 2 2 0 CREAZIONE:0@NULL Squadra Beta (--)
--- 005 3 3 1 CREAZIONE:0@NULL Squadra Ospite (--)
00:00:00.000 200 inizio gara PROT:1
00:00:20.000 201 sospensione gara PROT:2
00:00:20.000 202 ripresa gara PROT:3
00:01:10.000 110 1 1 9999 PROT:4
00:01:20.000 110 2 1 1234 PROT:5
00:01:30.000 110 3 2 2345 PROT:6
00:01:50.000 120 1 2 PROT:7
00:01:55.000 121 fine inserimenti jolly PROT:8
00:02:00.000 101 aggiorna punteggio esercizi
00:02:10.000 110 1 2 2345 PROT:9
00:02:15.000 130 1 5 PROT:10
00:02:30.000 111 PROT:4 00:01:10.000 1 1 1234 PROT:11
00:02:40.000 111 PROT:11 00:02:30.000 1 1 1234 PROT:12
00:02:45.000 112 PROT:12 PROT:13
00:02:50.000 122 PROT:7 00:01:50.000 1 1 PROT:14
00:02:55.000 123 PROT:14 PROT:15
00:03:00.000 131 PROT:10 00:02:15.000 1 7 PROT:16
00:03:05.000 132 PROT:16 PROT:17
00:03:10.000 032 DEF:1 1 1 20 1234 Problema 1 revisionato PROT:18
00:03:15.000 035 DEF:1 1 1 0 Squadra Alfa revisionata (--) PROT:19
00:03:20.000 031 2+1:NULL 2:20 2.1;1 300-70 0 30 2 3 10 2 punteggio_jolly|punteggi_problemi|numero_squadra NULL 3 30 20 10 2 50 40 PROT:20
00:03:25.000 041 3 25 15 5 PROT:21
00:03:30.000 042 2 60 45 PROT:22
00:03:35.000 033 2 | PROT:18 1 2 20 1234 Problema 1 revisionato | DEF:2 2 1 20 2345 Problema 2 | PROT:23
00:03:40.000 034 PROT:23 1 PROT:24
00:03:45.000 036 2 | PROT:19 1 2 0 Squadra Alfa revisionata (--) | DEF:2 2 1 0 Squadra Beta (--) | PROT:25
00:03:50.000 037 PROT:25 1 PROT:26
00:04:00.000 210 fine gara PROT:27
--- 999 fine simulatore
```

Il journal rappresenta **gli stessi 27 eventi persistenti** del JSON (con `PROT:1`–`PROT:27`) e un aggiornamento virtuale `101` privo di protocollo. Lo scenario contiene tre squadre, di cui una ospite, e due problemi. Le definizioni originarie `004`/`005` precedono la cronologia e non consumano sequenze. Le revisioni `111`, `122` e `131` usano il protocollo del predecessore; `033` e `036` rappresentano una singola revisione multiaria con `N = 2` e con `|` obbligatorio prima di ciascuna coppia e prima del protocollo finale. Le eliminazioni sono terminali. Nel JSON, diversamente dal journal, rimangono anche timestamp assoluti, riferimenti leggibili, dettagli delle revisioni e tutte le quattro viste derivate dopo ogni evento. Il journal non include tali viste e il reimport deve ricalcolarle.

L'esempio documentale conserva tutti i 27 eventi persistenti ma mostra, per
brevità, un solo aggiornamento virtuale rappresentativo. Un export reale deve
generare gli aggiornamenti virtuali a ogni periodo di incremento previsto dalla
configurazione effettiva, anche negli intervalli che non contengono nuovi
eventi persistenti.

## 10. Logica di dominio attualmente nel frontend Turing

Questa sezione considera soltanto il codice client che esegue operazioni di
dominio o calcoli che in `mersenne` dovranno essere responsabilità del
backend. Sono esclusi rendering HTML, animazioni, aggiornamento del DOM,
grafici e controlli puramente visuali.

Il codice principale è
`turing/engine/static/engine/js/client.js`. Il backend Turing, in
`turing/engine/views.py`, classe `StatusView`, costruisce invece il payload
iniziale e gli aggiornamenti incrementali: `get_squadre`, `get_problemi`,
`get_consegne`, `get_jolly`, `get_bonus` e `get_last_update`. Questo confine è
importante: il browser riceve eventi e parametri, quindi il risultato può
essere ricostruito in modo diverso da client diversi e non è garantito dal
database.

| Logica di dominio nel frontend | File, classe e metodi | Stato in mersenne | Implicazioni per il backend asincrono |
|---|---|---|---|
| Ricostruzione dello stato della gara a partire dal payload | `client.js`, classe `Gara`, costruttore, `add_consegna`, `add_jolly`, `add_bonus` | Non migrata | Il backend dovrà leggere uno stato coerente in una transazione o da eventi ordinati, senza affidare la ricostruzione al client |
| Avanzamento e riavvolgimento temporale degli eventi | `Gara.time`, `Gara.progress`, `Gara.update_events` | Non migrata | Il calcolo deve usare un istante server e una sequenza deterministica; letture concorrenti non devono osservare metà del ricalcolo |
| Aggiornamento incrementale della gara | `ClassificaClient.init`, `ClassificaClient.update`; parametri `last_consegna_id`, `last_jolly_id`, `last_bonus_id` e `last_update` | Non migrata | Servono cursori/eventi consistenti e una strategia asincrona per evitare duplicati o buchi durante aggiornamenti concorrenti |
| Crescita del valore di un problema nel tempo | `Problema.punti_base`, `Gara.soglia_blocco`, `Gara.tempo_blocco` | Migrata: mersenne calcola la crescita dal tempo di gara lato backend, separa il contributo temporale dagli altri contributi e la integra nel replay della classifica, rispettando sospensioni e limite della `blocco_incremento_punti_problema_dopo_soluzioni_corrette` | `GET /api/gare/{id}/contatori-problemi`, `GET /api/gare/{id}/classifica-squadre` |
| Blocco della crescita dopo risposte corrette | `Problema.aggiungi_risposta`, `Problema.rimuovi_risposta`, campo `lock_time` e parametro storico della soglia | Migrata: in mersenne `blocco_incremento_punti_problema_dopo_soluzioni_corrette` e `calcola_tempo_blocco_crescita_problema` individuano il tempo della soluzione della squadra soglia e il replay limita la crescita a quel momento, anche nella classifica | `GET /api/gare/{id}/contatori-problemi`, `GET /api/gare/{id}/classifica-squadre` |
| Incremento per risposte errate | `Problema.aggiungi_risposta`, `Problema.rimuovi_risposta`, `_risposte_errate`, calcolo nelle viste/classifiche | Migrata per la semantica configurata | In mersenne il replay applica cronologicamente la soglia sulle soluzioni corrette e il limite individuale degli errori incrementanti; la penalità della squadra è un contributo distinto e resta applicata agli errori esclusi dall'incremento |
| Bonus ordinati del problema | `Problema.bonus`, `Gara.fixed_bonus` e contatore `_risposte_corrette` | Migrata: mersenne assegna il bonus in base all'ordine degli eventi corretti nel replay, esclude le squadre ospiti dal conteggio delle posizioni ufficiali e ricalcola l'ordine dopo revisioni dell'esito o del tempo | `GET /api/gare/{id}/contatori-problemi`, `GET /api/gare/{id}/classifica-squadre` |
| Esito e punteggio di una risposta | `Risposta.consegna`, `Risposta.undo_consegna`, proprietà `Risposta.punteggio` | Migrata: mersenne conserva risposta, esito, istante e problema; ricalcola l'esito con i parametri effettivi del problema e ricostruisce i contributi dal replay dopo revisioni dell'evento o dei parametri | `POST /api/gare/{id}/squadre/{squadra_id}/consegne`, `GET /api/gare/{id}/consegne`, `GET /api/gare/{id}/classifica-squadre` |
| Penalità per errori | `Risposta.punteggio`, campo `errori` e `Gara.penalita_errore` | Migrata: mersenne calcola e espone per squadra la penalità negativa per ogni risposta errata, incluse quelle successive alla prima risposta corretta, e la ricostruisce nel replay | `GET /api/gare/{id}/contatori-problemi`, `GET /api/gare/{id}/classifica-squadre` |
| Jolly e raddoppio del punteggio | `Risposta.is_jolly`, setter `is_jolly`, `Gara.add_jolly`, `Gara.scadenza_jolly`, `Gara.coefficiente_jolly` | Parziale: mersenne calcola nel dominio il moltiplicatore di punti, penalità e bonus per gli eventi successivi alla scelta, rendendolo efficace solo dopo la chiusura degli inserimenti; resta da completare il confronto con tutte le regole storiche | `POST /api/gare/{id}/squadre/{squadra_id}/jolly`, `POST /api/gare/{id}/fine-inserimenti-jolly`, `GET /api/gare/{id}/classifica-squadre` |
| Punteggio per premi senza penalità | `Risposta.punteggio_per_premio` | Migrata: `premi_migliore_risposta_esclusa_prima_classificata` usa il punteggio del problema e il bonus per l'ordine delle risposte corrette, escludendo la penalità per risposte errate. Se non ci sono squadre o candidate ammissibili, non viene assegnato alcun premio; il comportamento è verificato da `test_classifica_assegna_il_premio_esclusa_la_prima` e dai test dei casi senza candidate. | `GET /api/gare/{id}/classifica-squadre` |
| Bonus manuali | `Squadra.aggiungi_bonus_manuale`, `Squadra.rimuovi_bonus_manuale`, `Bonus` | Migrata: mersenne registra bonus, revisioni ed eliminazioni amministrative e li considera nel replay della classifica; l'inserimento è riservato all'amministratore | Gli endpoint dei bonus manuali e `GET /api/gare/{id}/classifica-squadre` |
| Superbonus per soluzione completa | `Squadra.aggiungi_risposta`, `Squadra.rimuovi_risposta`, `_en_plein_bonus`, `Gara.en_plein_bonus` | Migrata: mersenne lo calcola nel replay della classifica e lo ricalcola dopo revisioni o eliminazioni delle consegne, incluse le modifiche del tempo di gara e dei parametri dei problemi | `GET /api/gare/{id}/classifica-squadre` |

## 11. Test che descrivono comportamento da migrare

I test di `turing-dmf/turing/engine/tests.py` costituiscono una specifica
operativa importante. Oltre ai test già citati nelle sezioni precedenti,
coprono esplicitamente:

- punteggio iniziale, soglia della crescita temporale, soglia degli incrementi
  per errore e limite individuale, rispettando le rispettive validazioni:
  la soglia temporale ammette `None` o valori almeno pari a 1, mentre gli
  altri due parametri ammettono anche `0`;
- bonus fissi, superbonus, jolly, squadre ospiti e gare statiche;
- replay, export/import JSON e modifica dei bonus;
- modifica e cancellazione di consegne, jolly e bonus;
- inserimenti prima dell'inizio, dopo la fine, durante la sospensione e su
  problemi o squadre inesistenti;
- permessi per amministratore, inseritore, consegnatore e utente non abilitato;
- creazione, modifica, reset, cancellazione, sospensione e ripresa della gara;
- inserimento di soluzioni, consegne e jolly da parte dei ruoli autorizzati;
- filtraggio, modifica ed eliminazione degli eventi;
- comportamento della classifica e del doppio punteggio del jolly.

I test sono quindi da trasferire progressivamente nella suite FastAPI, non da
considerare soltanto test dell'interfaccia HTML.

### Controllo obbligatorio della suite

Dopo ogni modifica al backend bisogna eseguire la suite completa usando il venv
del progetto e verificare anche la coverage dell'intero pacchetto
`mersenne_backend`. Il controllo richiesto, da eseguire fuori dal sandbox di
Codex, è:

```text
coverage run --source=mersenne_backend -m pytest
coverage report --fail-under=100 --show-missing --skip-covered
```

La modifica può essere committata soltanto se tutti i test passano e la
coverage raggiunge il 100%. L'esecuzione di una sola sottocartella non è
sufficiente per dichiarare concluso il controllo; se la suite richiede più di
alcuni secondi bisogna attenderne il completamento senza interpretare l'assenza
di un riepilogo intermedio come un blocco.

I test di persistenza condividono la fixture in
`backend/tests/persistenza/conftest.py`. I singoli moduli non devono creare
connessioni Tortoise o imporre SQLite in memoria: la fixture applica la scelta
`--database=auto|postgres|sqlite` all'intera sottosuite e usa SQLite in memoria
soltanto come fallback automatico.

## 12. Mappa degli endpoint e del lavoro residuo

La tabella distingue gli endpoint già presenti dalle funzionalità ancora da
completare.

| Gruppo | Stato attuale |
|---|---|
| `/api/gare` | Presenti elenco, creazione, lettura singola, avvio, sospensione, ripresa, termine, stato, reset e cancellazione. Le revisioni della configurazione sono esposte separatamente. |
| `/api/gare/{id}/problemi` | Presenti elenco, creazione, proiezione corrente, revisioni dei parametri e lettura delle revisioni. |
| `/api/gare/{id}/squadre` | Presenti elenco, creazione, proiezione corrente, revisioni dei parametri e associazione degli inseritori. |
| `/api/gare/{id}/consegne` | Presenti inserimento, elenco, revisioni e lettura dei dati riservati secondo il ruolo. |
| `/api/gare/{id}/jolly` | Presenti inserimento, elenco, revisioni e comando amministrativo di chiusura degli inserimenti. |
| `/api/gare/{id}/bonus-manuali` | Presenti inserimento, elenco, revisioni ed eliminazione amministrativa. |
| `/api/gare/{id}/classifica-squadre` | Presenti `GET` corrente e `POST /incrementale`, con punto finale e punto iniziale opzionale. |
| `/api/gare/{id}/stato-problemi` | Presenti `GET` corrente e `POST /incrementale`, con stato completo e modifiche rispetto al punto iniziale. |
| `/api/gare/{id}/contatori-problemi` | Presenti `GET` corrente e `POST /incrementale`, con contatori completi e modifiche rispetto al punto iniziale. |
| `/api/gare/{id}/punteggi-problemi` | Presenti `GET` corrente e `POST /incrementale`, con punteggi completi e modifiche rispetto al punto iniziale. |
| `/api/gare/{id}/classifica-unica` | Presenti `GET` corrente e `POST /incrementale`; riunisce le quattro viste senza duplicare una quinta classifica. |
| `/api/gare/{id}/eventi` | Non ancora presente come cronaca aggregata; resta da definire insieme alle modalità pubblica e amministrativa. |
| `/api/autenticazione` e `/api/utenti` | Presenti login, creazione utenti e gestione dei ruoli secondo il modello applicativo di mersenne. |
| Export JSON nativo, JSON Turing e journal | Non ancora esposti da endpoint; i contratti del JSON nativo e dell'export incrementale sono definiti nella sezione 8. |
| Frontend, vista unica e scorrimento | Non ancora migrati come interfaccia web; il backend espone già i dati necessari. |
| Cache e sincronizzazione tra istanze | Rinviate a dopo la stabilizzazione dell'export e delle proiezioni; Redis e la sincronizzazione gerarchica sono documentati nella sezione 8. |

## 13. Criterio di aggiornamento

Quando una funzionalità viene migrata, aggiornare la riga corrispondente con:

1. modulo, classe e metodo o funzione FastAPI effettivi;
2. endpoint HTTP e metodo (`GET`, `POST`, ecc.);
3. test che dimostrano il comportamento;
4. eventuali differenze intenzionali rispetto a Django;
5. vincoli di consistenza richiesti dal gestore asincrono del database.

Una riga non deve essere marcata come migrata se esiste soltanto il modello
del database o se l'endpoint non applica ancora tutte le regole indicate.
