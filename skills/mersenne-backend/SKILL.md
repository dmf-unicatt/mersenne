---
name: mersenne-backend
description: Sviluppa il backend FastAPI minimale per una gara matematica a squadre, mantenendo separati dominio, persistenza asincrona e API.
---

<!-- SPDX-License-Identifier: MIT -->

# Backend mersenne

Questa skill guida l'evoluzione incrementale del backend per gare matematiche a
squadre. Il progetto deve rimanere piccolo, leggibile e privo di dipendenze
esterne non necessarie.

## Principi

- Procedere per incrementi piccoli e correlati: ogni modifica deve lasciare
  l'applicazione avviabile e verificabile.
- Non introdurre helper o metodi di conversione soltanto per nascondere una
  mappatura che deve restare leggibile nel punto d'uso. Quando la
  corrispondenza tra modello persistente e modello di dominio è breve e
  importante per capire il calcolo, scriverla esplicitamente nell'endpoint o
  nel servizio che la utilizza.
- Usare nomi locali specifici per il tipo proiettato (`gara`, `problema_effettivo`,
  `squadra_effettiva`, `configurazione`) ed evitare il generico `parametri`
  quando nasconde quale oggetto è stato proiettato.
- Non usare `replay` nei nomi di classi, funzioni o variabili della proiezione:
  usare `PuntoGara`, `punto_proiezione`, `proiezione` o
  `aggiornamento_incrementale` secondo il significato concreto. Il termine può
  restare soltanto nei riferimenti storici o nella descrizione generale
  dell'algoritmo.
- Prima di effettuare un commit, mostrare il risultato e attendere
  l'approvazione esplicita dell'utente. Il messaggio di commit deve contenere
  una frase sintetica che descriva il lavoro svolto e concludersi con una
  frase del tipo: "Questo commit è stato realizzato con l'assistenza del
  modello GPT-5.6 Luna.". Sostituire modello, versione e variante con quelli
  effettivamente utilizzati. Controllare anche gli apostrofi italiani nei
  messaggi di commit: usare forme come "l'inventario", "l'aggiornamento" e
  "dell'assistenza" quando grammaticalmente necessarie, senza ometterli.
  Il controllo `apostrofi-messaggio-commit` di `prek` blocca le forme note
  senza apostrofo. Il controllo deve riconoscere in modo generale le
  preposizioni articolate o gli articoli elisi separati dalla parola seguente
  (`l endpoint`, `d errore`, `all interno`, `dell evento`, ecc.), verificando
  che la parola seguente inizi con una vocale; non deve dipendere da un elenco
  chiuso di parole e non deve considerare `un` un errore.
- Codice, test, documentazione e skill che appartengono alla stessa modifica
  devono essere inclusi nello stesso commit. Non creare commit separati per
  correggere la documentazione di una modifica appena implementata; se la
  separazione è già avvenuta, usare un amend o una riscrittura controllata
  della serie di commit prima di proseguire.
- Concentrarsi prima sul backend; non introdurre un frontend complesso o un
  template full-stack.
- Usare codice e commenti in italiano.
- Scrivere sempre `mersenne` con la `m` minuscola, anche nella prosa e nella
  documentazione; non usare la grafia con la maiuscola per riferirsi al
  progetto.
- Il controllo `prek` deve rifiutare nei file testuali le parole che iniziano
  con `giust` o `sbagliat`, così la terminologia degli esiti resta uniforme.
- Il controllo `default-fallback-punteggio` deve impedire nel modulo del
  punteggio default numerici o nulli per contributi e fallback `.get(..., 0)` o
  `.get(..., None)`. La verifica è generale e non deve essere limitata a un
  solo tipo di bonus.
- L'elenco `models` in `backend/src/mersenne_backend/persistenza/database.py`
  deve rimanere in ordine alfabetico. Il controllo `ordine-modelli-database`
  di `prek` verifica questa regola; quando si aggiunge o si rinomina un modulo
  persistente, aggiornare nello stesso cambiamento sia l'elenco sia il test
  statico.
- Per l'esito delle risposte usare sempre `corretto`, `corretta` e parole
  derivate; non usare `giusto` o parole derivate.
  Usare sempre `errato`, `errata`, `errate` e parole derivate; non usare
  `sbagliato` o parole derivate. La terminologia vale per campi, endpoint,
  test e documentazione.
- Rispettare lo stile degli import: import assoluti nel pacchetto, niente
  import relativi, niente `from ... import ...` salvo per costruire l'API
  pubblica in `__init__.py`, e niente alias non convenzionali. È vietato anche
  `from typing import TYPE_CHECKING`: usare sempre `import typing` e
  `typing.TYPE_CHECKING`.
  Nei moduli persistenti importati da `persistenza.tempo`, i tipi di
  `persistenza.tempo` usati nelle annotazioni vanno lasciati come riferimenti
  qualificati tra virgolette: usare direttamente la classe durante la
  definizione delle funzioni introdurrebbe un ciclo d'importazione.
  creare assegnazioni locali del tipo `modulo_punteggio =
  mersenne_backend.xyz` per abbreviare un nome qualificato: usare il modulo
  importato direttamente o scegliere un nome di funzione adeguato. Non usare
  neppure `getattr` per aggirare questa regola o per abbreviare riferimenti:
  mantenere il riferimento qualificato completo. Se il riferimento supera la
  lunghezza Ruff, usare `# noqa: E501` soltanto sulla riga interessata.
- Preferire un gestore di database completamente asincrono. Incapsulare la
  persistenza in un modulo piccolo, così le operazioni di gara che richiedono
  coerenza possono essere gestite con transazioni esplicite.
- I parametri della gara devono poter essere modificati durante la gara in
  casi eccezionali, registrando in seguito la modifica quando sarà disponibile
  il modello degli eventi.
- Gli stessi parametri modellati esposti da `GaraCreazione` devono essere
  revisionabili da `RevisioneGaraCreazione`; il nome della gara è escluso e
  resta una proprietà separata.
- Il reset della gara è un'operazione amministrativa distruttiva: elimina gli
  eventi, le revisioni degli eventi e lo stato temporale, ma conserva gara,
  squadre, problemi e relative configurazioni. Il contatore della sequenza
  viene riallineato all'ultima revisione di configurazione conservata.
- La cancellazione della gara è distinta dal reset: è un'operazione distruttiva
  riservata all'amministratore e rimuove la gara insieme a tutti i dati
  associati.
- La creazione della gara può ricevere
  `incremento_punti_problema_per_risposta_errata`,
  `penalita_punti_squadra_per_risposta_errata` e
  `intervallo_incremento_punti_problema_secondi` e
  `incremento_punti_problema_per_intervallo`; il primo indica ogni quanti
  secondi si genera un evento temporale e il secondo quanti punti aggiunge
  ciascun evento. Ogni nuovo parametro esposto dall'API deve avere
  validazione positiva per l'intervallo e non negativa per l'incremento, e deve
  essere persistito prima di essere usato dal replay.
- Distinguere sempre l'incremento dei punti del problema dovuto alle risposte
  errate (`incremento_punti_problema_per_risposta_errata`) dalla penalità dei
  punti della squadra (`penalita_punti_squadra_per_risposta_errata`). Non usare
  un nome generico per confondere queste due operazioni.
- Gli incrementi dovuti alle risposte errate devono essere calcolati in ordine
  cronologico. La soglia
  `blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette`
  arresta questi incrementi dopo il numero configurato di soluzioni corrette
  di squadre ufficiali; il limite
  `max_risposte_errate_per_squadra_per_incremento_punti_problema` limita invece
  gli errori incrementanti di ciascuna squadra per ciascun problema.
  `None` significa assenza del limite corrispondente. La soglia che arresta la
  crescita temporale accetta soltanto `None` oppure un intero almeno pari a 1;
  la soglia sugli incrementi per errore e il limite individuale accettano
  anche `0`, che disattiva il relativo incremento. La penalità della squadra
  resta separata e comprende tutti gli errori.
- Mantenere aggiornato `docs/inventario-funzionalita-migrazione.md` a ogni
  nuova funzionalità, migrazione, endpoint o decisione che cambi lo stato del
  confronto con Turing.
- Quando si modifica una voce dell'inventario, aggiornare nello stesso
  cambiamento anche la tabella iniziale `Stato sintetico attuale`: i conteggi
  delle funzionalità individuate, migrate, parziali e non migrate devono
  corrispondere alle sezioni dettagliate. Non lasciare la tabella sintetica
  per un commit o un messaggio successivo.
- Nell'inventario distinguere sempre tra funzionalità di dominio e dettagli
  tecnici: usare "Solo in mersenne" soltanto quando non esiste un
  corrispondente funzionale in Turing, non quando cambia il framework o il
  gestore della persistenza.
- Dopo ogni modifica al backend, prima del commit, eseguire sempre la suite
  completa con il venv del progetto e misurare la coverage dell'intero
  pacchetto. Il controllo obbligatorio è `coverage run
  --source=mersenne_backend -m pytest` seguito da `coverage report
  --fail-under=100 --show-missing --skip-covered`, eseguito fuori dal sandbox
  di Codex; il commit non deve procedere se la suite non passa o la coverage
  è inferiore al 100%. Non sostituire questo controllo con una singola
  sottocartella di test o con una soglia inferiore.
- La gestione utenti deve distinguere accesso pubblico in lettura, inseritori
  con azioni operative limitate e amministratori con pieni poteri; ogni nuovo
  endpoint deve dichiarare esplicitamente il ruolo minimo richiesto.
- L'associazione tra inseritori e gare è molti-a-molti: un inseritore può
  partecipare a più gare e ogni gara può avere più inseritori.
- Anche l'associazione tra inseritori e squadre è molti-a-molti: una squadra
  può avere più inseritori e un inseritore può operare per più squadre.
- Gli endpoint operativi dell'inseritore devono limitare i dati alle gare
  assegnate, mentre l'amministratore può operare su tutte le gare.
- Non introdurre un ruolo separato di consegnatore: un inseritore può operare
  per una o più squadre e può essere associato a più gare.
- La logica di dominio oggi presente in `turing-dmf` nel frontend, in
  particolare il calcolo della classifica in `client.js`, deve essere
  trasferita nel backend come calcolo deterministico su dati persistiti ed
  eventi, non portata nel nuovo frontend.
- Distinguere sempre i diversi risultati storici della gara: la classifica
  delle squadre è l'ordinamento delle squadre e in mersenne usa
  `GET /api/gare/{id}/classifica-squadre`; i punteggi aggregati dei problemi
  sono una vista per problema e non una matrice squadra-problema; lo stato
  squadra-problema è la matrice che indica, per ogni coppia, se il problema è
  stato risolto, quante risposte errate ci sono state e se è stato selezionato
  il jolly e usa
  `GET /api/gare/{id}/stato-problemi`. I contatori dettagliati dei problemi
  usano invece
  `GET /api/gare/{id}/contatori-problemi`, mentre i punteggi
  aggregati di tutti i problemi usano
  `GET /api/gare/{id}/punteggi-problemi`.
  La gara, le risorse problemi, squadre, consegne, jolly e bonus manuali, le
  tre viste aggregate dei problemi e la classifica delle squadre espongono un
  `GET` corrente e un `POST /incrementale`. Entrambe le risposte contengono
  `punto_corrente` e `dati`;
  il corpo del `POST` contiene
  `punto_finale`, che identifica sempre il punto finale richiesto, con
  `sequenza` e/o `tempo` di gara (`ora:minuti:secondi`)
  eventualmente presenti; senza coordinate si usa lo stato corrente. La
  richiesta deve rifiutare i campi sconosciuti; non ignorare silenziosamente
  una struttura JSON diversa da quella prevista.
  persistenza risolve il punto richiesto in un proprio `PuntoGara`, che contiene
  `sequenza` e `tempo` autorevoli. `dominio.punto_gara.PuntoGara` rappresenta
  il punto eventualmente parziale richiesto dall'API, mentre
  `persistenza.punto_gara.PuntoGara` rappresenta lo stesso punto dopo la risoluzione
  autorevole della persistenza: i due tipi hanno lo stesso nome per simmetria,
  ma restano classi distinte e non devono essere importati l'uno nell'altro.
  Il dominio usa un solo `PuntoGara` per la richiesta: non reintrodurre classi
  distinte per sequenza, istante e stato corrente. Il campo `tempo` è una durata di gara,
  non una data e ora assoluta; nelle risposte API viene serializzato come
  `ora:minuti:secondi.millisecondi` e può essere `null` prima dell'avvio.
  `punto_iniziale` è opzionale e `punto_finale` resta il solo punto usato per il calcolo autorevole dello
  stato completo; `punto_iniziale` servirà esclusivamente a delimitare le
  modifiche da restituire. Non rappresenterà una classifica o uno snapshot
  fornito dal client e non dovrà mai essere usato come fonte del calcolo.
  La risposta dovrà continuare a contenere lo stato completo a `punto_finale`,
  con eventuali dati differenziali in un campo separato. Il formato proposto
  per questo campo è `elementi_modificati`, posto nello stesso involucro di
  `punto_corrente` e dei dati completi. In una risposta dedicata a una sola
  vista, come classifica delle squadre o punteggi dei problemi, userà sempre
  la sezione `dati`, perché questo è il nome del campo della risposta
  completa. In `classifica-unica` la mappa userà invece i nomi dei campi
  aggregati (`classifica_squadre`, `stato_problemi`, `contatori_problemi` o
  `punteggi_problemi`) ed elenco delle chiavi stabili modificate; ogni elemento
  contiene `identificatore` e `valori_precedenti`, limitati ai campi cambiati;
  la stessa risposta può contenere più sezioni. Il differenziale
  indica quali elementi e campi del dato completo possono essere ridisegnati e
  fornisce i valori precedenti. I nuovi valori sono già presenti nella risposta
  completa e non vanno duplicati. Per una
  modifica non rappresentabile localmente si può indicare la sezione intera
  con una lista vuota. Se la parte
  differenziale non è ricostruibile in modo affidabile, si dovrà restituire lo
  stato completo senza usare dati client per alterarlo.
  Il replay storico va confrontato con la finestra di oscuramento usando il
  tempo di gara della sequenza richiesta: una sequenza precedente è leggibile
  dal pubblico, mentre una sequenza nella finestra resta oscurata.
  Questo endpoint restituisce per ogni problema numero, nome, valore
  corrente, bonus corrente e stato di blocco, senza sostituire i contatori
  dettagliati dei singoli problemi. I contatori dettagliati devono inoltre
  esporre, per ogni squadra presente nelle consegne, la presenza del jolly e
  il punteggio composto da valore del problema e bonus d'ordine rilevante per
  l'assegnazione del premio, oppure `None` quando non è configurato alcun
  criterio di assegnazione. Il punteggio per il premio va calcolato al momento
  della prima risposta corretta: include il moltiplicatore del jolly solo se
  il jolly era già attivo allora e non deve usare il valore corrente del
  problema. Il jolly moltiplica il valore del problema e il bonus d'ordine se
  è già attivo al momento della prima risposta corretta; moltiplica inoltre le
  penalità degli eventi successivi alla selezione. Non creare un endpoint
  separato per questa vista. I tre endpoint aggregati devono condividere la
  stessa proiezione batch di problemi e squadre; il dominio e la persistenza calcolano valore,
  bonus, stato di blocco, punteggio utile al premio e stato dei jolly, mentre
  `main.py` si limita a validare la gara e serializzare i risultati.
- Nella migrazione storica, `classifica/<id>/problemi` di `turing-dmf`
  corrisponde ai punteggi aggregati dei problemi: il template mostra una riga
  per problema con valore base e bonus, senza distinguere le squadre.
  `classifica/<id>/stato` è invece la matrice squadra-problema. Le viste
  `classifica/<id>/unica` e `classifica/<id>/scorrimento` sono modalità
  composite o di presentazione e non devono essere confuse con nuovi tipi di
  classifica backend. La loro futura migrazione frontend dovrà comporre i dati
  di `classifica-squadre`, `stato-problemi` e dei contatori dettagliati per
  problema: questi ultimi espongono anche jolly, penalità, bonus d'ordine e
  punteggio utile al criterio di assegnazione del premio. L'endpoint
  `classifica-unica` può aggregare questi dati in una sola lettura coerente;
  non introdurre un endpoint distinto per la modalità a scorrimento. Quando
  non è richiesta una sequenza storica, deve catturare l'ultima sequenza della
  gara una sola volta e passarla a tutte le viste, senza mantenere aperta una
  transazione durante il calcolo.
- L'ordine semantico degli eventi non deve dipendere dall'ordine delle
  richieste lato client né da ID locali a singole tabelle: ogni gara dovrà
  avere una sequenza globale assegnata dal backend dentro una transazione
  asincrona, con vincolo di unicità e cursore incrementale unico.
- Istante di gara e sequenza globale sono concetti distinti: l'istante serve
  alle regole temporali, mentre la sequenza risolve le parità e rende
  riproducibile il replay. La classifica deve essere una funzione pura degli
  eventi ordinati e di una configurazione immutabile della gara.
- La crescita temporale regolata da
  `blocco_incremento_punti_problema_dopo_soluzioni_corrette` è un fenomeno
  automatico che il backend deve calcolare senza persistere eventi periodici
  né avviare un cronometro per crearli. Il
  backend deve calcolare il punteggio usando il proprio orologio e la
  cronologia temporale persistita. Eventuali aggiornamenti live del frontend
  devono sincronizzarsi con l'orologio del backend tramite timestamp o
  notifiche server, senza rendere l'orologio del frontend autorevole.
- Prima di introdurre snapshot o cache, preferire il ricalcolo dalla
  cronologia completa dopo una lettura coerente. Gli eventi che modificano una
  classifica già registrata devono restare immutabili: ogni modifica deve
  diventare un nuovo evento di revisione, con riferimento all'evento
  originario, autore, istante e sequenza propri. Anche ogni eliminazione,
  riservata all'amministratore, deve essere logica e mai fisica.
- Solo dopo aver completato la migrazione si lavorerà su import/export in due
  formati: JSON nativo di mersenne, che deve includere tutto e le quattro viste
  derivate dopo ogni elemento della cronologia; `classifica-unica` non deve
  essere esportata separatamente perché è una loro composizione; e journal
  compatibile soltanto con l'ultima revisione `r25013` di
  `mathrace-interaction`. Per il journal si userà un'implementazione
  semplificata, senza la gerarchia delle revisioni storiche, con nuovi codici
  per consegne, jolly, bonus, stato, revisioni ed eliminazioni. Non si
  manterrà il formato JSON di turing né la compatibilità con le altre revisioni
  storiche del journal. Nella stessa fase futura si potrà duplicare ciascun endpoint per
  operare su una gara clone, mantenendo separati gara originale, cronologia ed
  eventi clonati.
- Per la specifica journal non usare i primi codici incontrati nel codice:
  calcolare sempre i valori effettivi della classe `JournalReaderR25013` e
  `JournalWriterR25013` seguendo tutta la catena di ereditarietà. Le revisioni
  mersenne devono riferirsi al numero di protocollo (`PROT:<sequenza>`) degli
  eventi originari; non usare ID del database né riferimenti indipendenti.
  Usare `002` come definizione corrente della gara e mettere in blacklist
  `003`, che è il formato legacy e non deve comparire nell'export. Mantenere
  l'ordine tipico delle sezioni del journal. Per ogni evento revisionabile documentare codici distinti per
  modifica ed eliminazione, preferibilmente consecutivi all'originale, senza
  collisioni con codici già esistenti.
- Per la specifica journal tutte le revisioni devono formare una catena tramite
  `revisione_precedente_id`: la prima si applica all'oggetto originario e ogni
  revisione successiva si applica alla versione effettiva precedente. Le righe di eliminazione devono
  contenere sia il `PROT` originale sia il nuovo `PROT` della revisione.
- Il JSON nativo deve descrivere il modello logico e ricostruibile, non gli ID
  del database: non esportare le chiavi primarie Tortoise, le chiavi esterne,
  il contatore tecnico della sequenza, password o token. Usare riferimenti
  logici locali al documento per gara, squadra, problema ed evento, da
  rimappare durante il futuro reimport.
- Conservare sempre i timestamp originali (`consegnata_il`, `creata_il`,
  `avvenuto_il`) e non sostituirli con l'istante del reimport. Il controllo che
  impedisce a una revisione API di spostare un evento nel futuro non deve
  impedire la ricostruzione storica durante l'import.
- La consegna ha `consegnata_il`, non un secondo `creata_il`; le revisioni
  hanno invece `creata_il` proprio perché sono registrate in un momento
  diverso dall'evento originario. `corretta` è derivata dalla proiezione del
  problema, ma va comunque inclusa nell'export per lettura e verifica; non è
  la fonte da cui ricostruire la gara.
- Gara, squadre e problemi devono esportare valori iniziali e revisioni con
  sequenza, autore, timestamp, riferimento alla versione sostituita e soli
  campi modificati. La configurazione non va duplicata negli eventi: si
  ricostruisce dalla configurazione iniziale e dalle revisioni.
- La cronologia nativa è una sola lista ordinata che unisce eventi persistenti,
  revisioni, stati della gara ed eventi virtuali di avanzamento tempo. Non
  aggiungere un campo `ordine`: la posizione nella lista è sufficiente e la
  sequenza resta soltanto negli eventi persistenti, dove ha significato
  applicativo.
- Gli eventi virtuali hanno tempo di gara ma non ID, `creata_il` o sequenza
  globale persistente; vengono rigenerati dalla configurazione effettiva e
  non sono righe da conservare o cancellare. Ogni elemento della cronologia
  contiene le quattro viste complete: classifica squadre, stato problemi,
  contatori problemi e punteggi problemi. Gli snapshot servono per verifica e
  audit; il reimport deve ricostruire gli stessi risultati dagli eventi.
- L'aggiunta eccezionale di una squadra o di un problema durante una gara non
  deve introdurre un evento autonomo di creazione: resta un'aggiunta diretta
  ai dati persistenti e va documentata come limitazione dell'export storico,
  perché la cronologia non ne conserva il punto esatto di comparsa. Non
  inventare una sequenza per rappresentarla.
- L'export nativo deve avere una modalità incrementale con `punto_iniziale`
  e `punto_finale`, usando lo stesso formato parziale degli altri endpoint
  incrementali (`sequenza` e/o `tempo`, eventualmente assenti). L'intervallo
  limita gli elementi restituiti, ma dopo ogni evento reale o virtuale vanno
  esportate le quattro viste complete. Se la gara contiene un'aggiunta
  eccezionale di una squadra o di un problema non rappresentata da un evento,
  l'endpoint deve restituire un errore esplicito e il client deve usare
  l'export non incrementale. Le revisioni retroattive non cambiano
  il formato: le quattro viste complete vanno esportate dopo ogni evento e il
  backend può ricalcolare dalla cronologia completa prima di selezionare
  l'intervallo richiesto. Questa modalità è diversa dagli endpoint applicativi
  `/incrementale`, che sono ottimizzati per il client.
- Prima di iniziare cache, export incrementali o altre attività successive alla
  migrazione, verificare e implementare l'oscuramento di tutte le viste
  pubbliche della gara: il pubblico non deve ricevere nuovi dati di gara,
  mentre inseritori e amministratore devono continuare a vedere i dati
  aggiornati. La
  regola va confrontata con i regolamenti e con il comportamento di turing-dmf
  prima di scegliere la forma definitiva dell'endpoint. L'opzione di gara
  `durata_oscuramento_secondi` esprime la durata della finestra finale: per
  esempio, 300 secondi significa oscurare al pubblico i dati negli ultimi 5
  minuti della gara, senza oscurarli a inseritori e amministratore. Tutti gli
  endpoint pubblici di lettura, comprese viste aggregate, eventi e relative
  revisioni, rispondono `409` durante l'oscuramento;
  prima dell'avvio la classifica resta visibile. Dopo la registrazione dell'evento esplicito `TERMINE`, la
  classifica finale torna visibile al pubblico; il termine della gara è quindi
  anche l'evento autorevole di pubblicazione finale.
- Usare sempre i termini inseritore/inseritori, evitando il termine giuria.
  Un inseritore può registrare una modifica solo a una consegna inserita da
  lui stesso e relativa a una squadra a lui assegnata, mentre solo un
  amministratore può registrare una eliminazione, anche quando l'inseritore è
  l'autore dell'evento. La revisione deve
  conservare l'evento originario senza modificarlo e usare la stessa sequenza
  globale della gara; il calcolo della classifica dovrà applicarla solo dopo
  aver ricostruito lo stato effettivo degli eventi.
- `Consegna.corretta` è un risultato derivato del dominio: si calcola dopo aver
  proiettato sia le consegne sia i problemi effettivi. Non aggiungere il campo
  `corretta` ai modelli persistenti o alle revisioni delle consegne e non
  salvarlo nel database; persistere soltanto la risposta consegnata e i dati
  temporali necessari al replay.
- La creazione di un problema è riservata all'amministratore e assegna sempre
  il numero successivo in coda. Il conteggio e la creazione devono avvenire
  nella stessa transazione con blocco della gara, per impedire numeri duplicati
  in caso di richieste concorrenti. La riduzione del numero di problemi non è
  ancora parte della migrazione.
- Il modello di dominio `Problema` deve conservare anche il proprio `id`
  persistente. Le consegne e le revisioni devono riferirsi a questo
  identificativo, evitando mappe che confondano l'identificativo del problema
  con quello della consegna.
- Non usare `e_` nei nomi delle funzioni come abbreviazione di "è"; usare
  invece un nome esplicito, per esempio `attualmente_` quando si descrive lo
  stato corrente.
- Nei riferimenti storici, il numero di protocollo delle consegne indica il
  numero di sequenza dell'evento, non l'identificativo tecnico del record. In
  mersenne usare quindi `sequenza` per il protocollo storico e `id` solo per
  l'identificativo persistente.
- L'eliminazione di un jolly deve essere logica: `DELETE
  /api/gare/{id}/jolly/{jolly_id}` crea una revisione di tipo eliminazione,
  accessibile solo all'amministratore. La lettura e il punteggio devono
  escludere il jolly eliminato senza cancellare l'evento originario.
- Le revisioni dei parametri della gara e dei problemi non si eliminano:
  una nuova revisione può sostituire logicamente una revisione precedente
  tramite `revisione_precedente_id`, conservando entrambe nella cronologia.
- I problemi hanno una numerazione esplicita persistita. La creazione assegna
  il numero successivo in coda; modifica e scambio dei numeri sono gestiti
  tramite revisioni, senza sovrascrivere la cronologia. I numeri devono restare
  consecutivi: un nuovo problema può essere aggiunto solo in coda e una
  modifica può soltanto scambiare il numero con un problema esistente.
- Anche i parametri delle squadre devono essere modificati tramite revisioni
  persistite. Lo scambio di numeri richiede una transazione e deve lasciare
  leggibile la cronologia delle modifiche.
- Quando si introduce una revisione per un modello, bisogna controllare tutti
  i lettori del modello: API, autorizzazioni, contatori e classifica devono
  usare lo stato effettivo proiettato e non leggere direttamente i campi
  originari ignorando le revisioni.
- I campi revisionabili originari di `Gara`, `Problema`, `Squadra`, `Consegna`,
  `Jolly` e `BonusManuale` non devono essere letti direttamente nei moduli
  applicativi, compreso `backend/main.py`, e ai test. I test possono leggere
  direttamente un record originario soltanto per verificare esplicitamente
  che una revisione non lo abbia sovrascritto, usando il commento di
  autorizzazione `accesso-parametro-originario-consentito` sulla riga
  precedente. Il controllo statico
  `accessi-parametri-originari` di `prek` deve segnalare questi accessi fuori
  dalle funzioni di proiezione dei parametri effettivi. I valori originari
  sono ammessi soltanto nel percorso che costruisce la proiezione iniziale; il
  dominio deve ricevere la configurazione effettiva.
- Dopo la creazione, i modelli che contengono dati capaci di modificare la
  classifica non possono essere sovrascritti né salvati in-place. Ogni modifica
  deve essere un evento o una revisione separata. Il contatore tecnico della
  sequenza è in `SequenzaGara`, mentre avvio, sospensioni, riprese e termine
  sono eventi immutabili di `StatoGara`, separati da `Gara`.
- Le letture delle consegne devono proiettare lo stato effettivo applicando le
  revisioni in ordine di sequenza: una modifica sostituisce i dati derivati
  della consegna, mentre un'eliminazione la esclude logicamente. L'evento
  originario deve comunque restare leggibile per il replay storico.
- Nelle letture pubbliche delle consegne l'esito `corretta` può essere esposto,
  ma `risposta_consegnata` è un dato sensibile e deve essere restituito solo
  agli utenti autenticati con ruolo inseritore o amministratore. Anche
  `inseritore_id` è un dato operativo riservato e non deve essere esposto nelle
  letture pubbliche delle consegne, dei jolly e dei bonus manuali. La stessa
  protezione vale per le cronologie delle revisioni.
- La proiezione delle revisioni deve vivere in una funzione pura di dominio,
  separata dall'endpoint e dal gestore async del database, così da poterla
  riusare nel calcolo della classifica e testare senza connessioni.
- Distinguere il percorso autorevole dalle ottimizzazioni: una nuova consegna
  successiva può aggiornare incrementalmente uno snapshot se non invalida
  eventi precedenti; modifiche o eliminazioni retroattive devono invalidare lo
  snapshot dal punto corretto e ricalcolare almeno tutte le dipendenze
  coinvolte, usando il replay completo quando l'impatto non è dimostrabile
  come locale. Lo stesso vale per modifiche retroattive ai parametri della
  gara, come `risposta_corretta` di un problema: anche i parametri devono
  essere storicizzati con versione e sequenza. Prima corrette, errori, blocchi,
  bonus, jolly e superbonus possono dipendere da eventi precedenti e da altre
  squadre.
- Ogni aggiornamento incrementale della classifica deve poter essere
  confrontato con il replay completo della stessa cronologia; la cache deve
  conservare il punto di sequenza, la versione dei parametri e il punto di
  invalidazione, non soltanto il risultato finale.
- Le modifiche ai parametri che cambiano l'interpretazione degli eventi, come
  i parametri di un problema (`nome`, `risposta_corretta` e
  `valore_iniziale`), devono essere
  eventi storici separati assegnati nella sequenza globale della gara e
  autorizzati almeno dall'amministratore. Possono essere modifiche parziali,
  ma non devono sovrascrivere il valore storico senza versione: una revisione
  deve riferire la versione precedente che sostituisce, così una correzione
  può essere retroattiva senza introdurre una sequenza di efficacia separata.
- La proiezione dei parametri storici deve essere una funzione pura di dominio,
  cumulativa e ordinata per sequenza, separata dall'accesso al database.
- Per ogni tipo di dato revisionabile, il modulo di dominio e quello di
  persistenza devono mantenere una struttura quanto più simmetrica possibile:
  modello originario, revisione e proiezione devono stare nello stesso file
  del rispettivo livello. Le classi di revisione dei due livelli restano
  distinte e la persistenza deve convertirle esplicitamente nel tipo di
  dominio.
- Il calcolo del punteggio deve ricevere gli oggetti di dominio completi già
  proiettati (`Consegna`, `Jolly`, `BonusManuale`, `Squadra`), senza introdurre
  copie ridotte come `EventoRispostaProblema` o `EventoJollyProblema`. Una
  proprietà appartenente a un altro oggetto non va duplicata: in particolare
  `Consegna` conserva `squadra_id`, mentre lo stato `ospite` si legge dalla
  proiezione di `Squadra`. Le firme pubbliche del dominio devono ricevere la
  sequenza delle squadre; quando serve un accesso per identificativo, la
  funzione costruisce internamente l'indice senza imporlo al chiamante.
- Il ricalcolo degli esiti appartiene al modulo delle consegne: riceve
  consegne già proiettate e parametri già proiettati. Non deve proiettare
  internamente i parametri del problema; l'orchestrazione deve chiamare
  separatamente le proiezioni e poi il ricalcolo.
- L'esito delle consegne in lettura deve essere ricalcolato usando la
  proiezione attiva dei parametri; una revisione dei parametri può quindi
  modificare retroattivamente l'interpretazione degli eventi precedenti.
- Il calcolo progressivo della classifica deve essere costruito come replay
  puro degli eventi ordinati per sequenza. Per i primi contatori di un problema,
  gli errori di una squadra si contano fino alla prima risposta corretta. Le
  squadre ospiti compaiono nella classifica e ricevono i propri punti e
  penalità, ma non contribuiscono ai contatori globali né alle regole che da
  essi dipendono, come blocco_incremento_punti_problema_dopo_soluzioni_corrette, incrementi globali, bonus ordinati e superbonus.
- La sequenza identifica la revisione tecnica dell'evento, non il suo ordine
  logico. Ogni evento deve avere anche un tempo di gara nel formato
  `ora:minuti`; il replay deve ordinare gli eventi per questo tempo. In fase di
  modifica il tempo può cambiare e, se non viene indicato, resta quello
  dell'evento originale.
- Il tempo di gara è obbligatorio negli eventi di dominio: un evento privo del
  tempo calcolato è invalido e non deve entrare nel replay.
- In persistenza il tempo di gara non viene memorizzato: si derivano gli eventi
  da `consegnata_il` e dalla cronologia immutabile `StatoGara`, che contiene
  avvio, sospensioni, riprese e termine. La rappresentazione persistita deve
  mantenere l'ordine crescente e ammettere una sospensione aperta soltanto
  nell'ultimo stato pertinente.
- La proiezione delle consegne deve calcolare il tempo per ogni riga persistita
  prima di costruire l'evento di dominio; una consegna di una gara non iniziata
  è un'incoerenza e deve essere rifiutata, non trasformata in un tempo nullo.
- L'avvio della gara deve creare una sola volta uno stato `AVVIO`; un secondo
  avvio deve essere rifiutato. Le consegne possono essere registrate soltanto
  dopo questo passaggio.
- La sospensione crea uno stato `SOSPENSIONE` e la ripresa crea uno stato
  `RIPRESA`. Entrambe richiedono una gara iniziata, non permettono due
  sospensioni aperte e sono operazioni amministrative.
- `Consegna.tempo_gara_millisecondi` è il valore storico calcolato
  all'inserimento; `RevisioneConsegna.tempo_gara_millisecondi` è nullo per
  mantenere il tempo
  originale oppure contiene il nuovo tempo scelto nella revisione. Il replay
  deve usare questi valori persistiti e non ricalcolarli dalla cronologia
  corrente.
- Una revisione di consegna, jolly o bonus manuale può spostare il tempo di
  gara soltanto nel passato o fino all’istante corrente. Un tempo futuro deve
  essere rifiutato: non rappresenta un evento già avvenuto e falserebbe il
  replay storico.
- Una revisione di eliminazione non può contenere un nuovo tempo: il tempo è
  significativo soltanto per una consegna attiva o per una sua modifica.
- Il tempo di gara si calcola sottraendo l'inizio della gara all'istante di
  registrazione e sottraendo tutti gli intervalli di sospensione. Una gara
  senza inizio non ha tempo di gara; solo l'ultima sospensione può avere fine
  `None`, indicando una gara attualmente sospesa.
- Il replay deve poter restituire sia i contatori aggregati del problema sia
  quelli separati per squadra; il totale aggregato deve derivare dai risultati
  per squadra, non da un secondo algoritmo parallelo.
- La proiezione storica delle consegne è
  `persistenza.consegna.proietta_consegne`: riceve i problemi effettivi,
  applica le revisioni delle consegne e calcola nello stesso passaggio il
  campo derivato `corretta`. Il parametro interno
  `persistenza.punto_gara.PuntoGara` deve
  escludere sia le consegne sia le loro revisioni e le revisioni dei parametri
  del problema successive al limite. Le viste aggregate della classifica,
  dei contatori, dello stato dei problemi e dei premi applicano lo stesso
  confine anche a jolly, bonus manuali, configurazione della gara e stati
  temporali; il replay completo degli eventi e l'export restano attività
  successive.
- Anche i bonus manuali devono avere un modello e una proiezione nel dominio,
  distinti dai modelli persistenti. La proiezione persistente deve limitarsi a
  convertire i record e le revisioni, mentre `proietta_bonus_manuali` nel
  dominio deve applicare modifiche ed eliminazioni senza duplicare questa
  logica negli endpoint o nel calcolo del punteggio.
- Le proiezioni degli eventi ordinabili durante la gara devono restituire gli
  eventi con la stessa chiave autorevole `(tempo_gara, sequenza)`. La sequenza
  da sola serve soltanto a risolvere le parità del tempo e non deve sostituire
  l'ordine temporale effettivo.
- Le proiezioni persistenti di consegne, jolly e bonus manuali devono accettare
  `persistenza.punto_gara.PuntoGara` e applicare la `sequenza` contenuta nel punto sia agli eventi originari sia alle
  revisioni, così da poter essere riutilizzate nel replay storico. Le proiezioni
  pure del dominio ricevono invece le liste già selezionate dalla persistenza:
  non devono duplicare il filtraggio né ricevere necessariamente
  `persistenza.punto_gara.PuntoGara`.
- I calcoli persistenti aggregati che usano queste proiezioni devono propagare
  `persistenza.punto_gara.PuntoGara` a tutti i tipi di evento e usare il `tempo`
  autorevole del punto per la crescita temporale; senza sequenza devono usare
  la sequenza corrente del backend. Anche la chiusura degli inserimenti jolly deve essere
  verificata entro la sequenza richiesta: un replay precedente alla chiusura
  non può applicare il jolly soltanto perché la gara corrente è già chiusa.
- La crescita temporale del punteggio deve essere rappresentata nel replay da
  eventi temporali virtuali. Questi eventi non vengono persistiti e non
  richiedono un processo in background: il backend li genera
  deterministicamente quando calcola il risultato. Una revisione che cambia
  l'intervallo di crescita invalida gli scatti successivi, che devono essere
  ricostruiti con la nuova configurazione. Il contesto di replay deve tenere
  insieme sequenza e tempo autorevoli di calcolo; non si devono passare
  separatamente a consumatori indipendenti.
- Anche le squadre devono avere un modello di dominio e una proiezione
  simmetrica (`dominio.squadra.proietta_squadre` e
  `persistenza.squadra.proietta_squadre`). La revisione persistente deve stare
  nello stesso modulo del modello persistente; i nuovi consumatori devono usare
  oggetti `Squadra` proiettati invece di tuple anonime di parametri.
- Problemi e squadre devono offrire entrambe le forme di proiezione, singola e
  collettiva. La forma singola deve interrogare solo l'elemento richiesto; la
  forma collettiva deve essere usata per elenchi, classifiche e controlli della
  numerazione, evitando proiezioni singole ripetute dentro cicli. Nei moduli
  di dominio e persistenza, dichiarare la proiezione singola prima di quella
  collettiva. Il modulo persistente riceve `persistenza.punto_gara.PuntoGara`; il
  dominio riceve invece gli oggetti già selezionati dalla persistenza.
- La gara è un'entità singola nel contesto della richiesta: deve avere una
  proiezione singola simmetrica (`dominio.gara.proietta_gara` e
  `persistenza.gara.proietta_gara`), non una proiezione collettiva artificiale.
  `Gara` contiene i parametri di configurazione del dominio e non deve
  duplicare l'identificativo del modello persistente `Gara`.
- Per ogni squadra si conta una sola risposta corretta, la prima in sequenza,
  ma si contano anche le risposte errate che seguono quella corretta.
- La soglia per gli incrementi dovuti alle risposte errate considera le
  soluzioni corrette di squadre ufficiali. Gli errori successivi alla prima
  soluzione corretta della stessa squadra non aumentano il valore del problema,
  ma continuano a produrre la penalità prevista.
- Per ogni squadra il risultato deve conservare anche la sequenza della prima
  risposta corretta (`sequenza_prima_risposta_corretta`), necessaria ai
  successivi bonus legati all'ordine.
- L'endpoint dei contatori deve limitarsi a proiettare consegne effettive e
  passare il calcolo al dominio; non deve reimplementare la logica del replay.
- Il valore statico di un problema può essere calcolato separatamente dai
  contatori come `valore_iniziale` più gli incrementi dovuti alle risposte
  errate. La crescita temporale e gli incrementi per errore restano contributi
  distinti. Il contatore degli errori incrementanti deve usare il filtro delle
  soglie e del limite individuale, mentre la penalità continua ad applicarsi a
  ogni risposta errata valida.
- `blocco_incremento_punti_problema_dopo_soluzioni_corrette` e `blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette` sono regole separate: la prima governa la
  crescita automatica nel tempo e il numero di squadre che hanno risolto il
  problema, mentre la seconda governa gli incrementi dovuti alle risposte
  errate. Il regolamento prevede inoltre che le prime `n - 1` squadre
  possano continuare a ricevere la crescita automatica dopo la soluzione.
  Queste regole devono essere modellate e testate separatamente, comprese le
  modifiche retroattive dei parametri.
- La configurazione di dominio usa i due blocchi per distinguere crescita
  temporale e incremento per errore. La soglia temporale ammette soltanto
  `None` oppure valori almeno pari a 1. La soglia sugli incrementi per errore e
  il limite individuale ammettono anche `0`, che disattiva il relativo
  incremento; `None` indica assenza di limite. Le risposte escluse
  dall'incremento continuano comunque a produrre la penalità.
- I parametri `blocco_incremento_punti_problema_dopo_soluzioni_corrette`, `blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette`,
  `incremento_punti_problema_per_risposta_errata`,
  `penalita_punti_squadra_per_risposta_errata` e
  `intervallo_incremento_punti_problema_secondi` e
  `incremento_punti_problema_per_intervallo` sono persistiti e
  restituiti dall'API.
  Il dominio espone già il calcolo puro della crescita temporale, ma finché
  il replay completo non sarà terminato questi parametri non devono essere
  interpretati dagli endpoint come se la classifica fosse già migrata.
- L'API deve accettare `None` per entrambe le soglie e per il limite
  individuale; deve rifiutare i valori negativi e deve applicare i vincoli
  specifici previsti per l'intervallo temporale.
- La soglia di `blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette` deve essere applicata soltanto agli eventi
  rilevanti della gara: le squadre ospiti non fanno aumentare il valore del
  problema. Dopo il raggiungimento della soglia, le risposte errate successive
  conservano la penalità ma non producono altri incrementi.
- Il dominio espone il calcolo dei contatori delle risposte errate
  incrementanti; questo conteggio non deve essere usato per eliminare o
  ridurre le penalità delle risposte oltre soglia.
- Il valore statico deve usare quel numero filtrato, non il totale delle
  risposte errate; il totale resta disponibile per il calcolo delle penalità.
- Gli endpoint che calcolano il valore devono costruire la configurazione del
  dominio dai parametri persistiti della gara, inclusi `blocco_incremento_punti_problema_dopo_soluzioni_corrette` e
  `blocco_incremento_punti_problema_per_risposta_errata_dopo_soluzioni_corrette`; non devono ricadere sui soli default del dominio.
- Le consegne del dominio devono conservare l'identificativo della squadra; il
  replay riceve separatamente l'elenco delle squadre proiettate, così può
  applicare le regole per gli ospiti senza leggere direttamente il modello
  Tortoise ORM e senza duplicare quel dato nella consegna.
- Tutti gli eventi temporali del dominio, compresi `Consegna`, `Jolly` e
  `BonusManuale`, devono usare `tempo_gara: datetime.timedelta`. Il formato
  `tempo_gara_millisecondi` appartiene soltanto ai modelli persistenti e alle
  conversioni verso l'API.
- I test del database usano `--database=auto` per default: preferiscono
  PostgreSQL quando disponibile e usano SQLite in memoria come fallback. Le
  opzioni esplicite `--database=postgres` e `--database=sqlite` devono fallire
  se la configurazione non è coerente o il database richiesto non è disponibile;
  non devono trasformare il caso in uno skip.
- Tutti i test di persistenza devono usare la fixture condivisa in
  `backend/tests/persistenza/conftest.py`. I singoli file di test non devono
  inizializzare direttamente Tortoise, generare schemi o fissare
  `sqlite://:memory:`: la scelta del database deve restare quella dell'opzione
  pytest comune, con SQLite soltanto come fallback di `auto`.
- Nell'ambiente Codex i test asincroni con SQLite/Tortoise possono bloccarsi
  per l'isolamento dei thread del sandbox, anche quando il venv è corretto.
  `backend/tests/conftest.py` rifiuta automaticamente l'avvio quando il
  repository risulta non scrivibile, come nel sandbox. In questo caso
  eseguire pytest fuori dal sandbox, usando comunque il venv del progetto;
  non usare variabili di consenso per aggirare il controllo e non modificare
  il codice per aggirare il problema ambientale. La suite completa può durare
  più di 30 secondi:
  avviarla in una sessione persistente del terminale e attendere il
  completamento, invece di considerare l'assenza del riepilogo iniziale come
  un blocco.
- Prima di introdurre cache o altre ottimizzazioni, il calcolo dovrà prevedere
  anche un aggiornamento incrementale tra due punti: dato lo stato a un punto
  iniziale `X`, si deve poter richiedere lo stato completo a un punto finale
  `Y`. Il punto iniziale serve soltanto per il sottoinsieme differenziale della
  risposta e non sostituisce il calcolo autorevole fino a `Y`. Se `X < Y` dovrà applicare gli eventi con
  `X < sequenza <= Y`; se `X > Y` dovrà riavvolgere annullando gli eventi con
  `Y < sequenza <= X`; se `X == Y` non dovrà applicare eventi. L'intervallo
  può quindi contenere più eventi oppure essere vuoto. Un intervallo che contiene
  una revisione capace
  di cambiare l'interpretazione di eventi
  precedenti a `X` non è incrementale in modo sicuro: in assenza di una
  strategia migliore deve richiedere esplicitamente il replay completo, senza
  produrre una classifica parzialmente aggiornata.
- Non introdurre cache, replica, code o interfacce real-time prima che una
  funzionalità concreta le renda necessarie. L'autenticazione è ora
  necessaria: l'amministratore iniziale usa `ADMIN_PASSWORD`, viene creato in
  modo idempotente all'avvio e la password deve essere sempre memorizzata solo
  come hash con salt.

## Dominio da preservare

Il sistema deve poter rappresentare gare, problemi, squadre, partecipanti,
scelta del jolly e consegne. Una consegna deve conservare l'istante registrato
dal server, `risposta_consegnata`, l'esito e i dati necessari a ricostruire il
valore iniziale del problema.

Il calcolo del punteggio deve essere deterministico e ricostruibile dalle
consegne registrate. Deve tenere conto di: crescita temporale del valore,
penalità per risposte errate, bonus per l'ordine delle risposte corrette,
raddoppio del jolly, valore iniziale del problema, superbonus e criteri di
spareggio.
I bonus ordinati sono configurati in
`bonus_punti_per_ordine_risposte_corrette`; l'ordine usa tempo di gara e
sequenza. Le squadre ospiti ricevono il bonus senza consumare una posizione
delle squadre ufficiali. Il parametro è persistito nella gara e nelle
revisioni dei parametri, non duplicato in costanti del calcolo della
classifica.
Il superbonus usa invece `bonus_punti_per_soluzione_completa`, persistito nella
gara e nelle revisioni dei parametri: una squadra deve avere una risposta
corretta per ogni problema e l'ordine è determinato dal tempo di completamento
dell'ultimo problema; il contributo è poi passato separatamente alla classifica.
Il completamento di ciascun problema è identificato da `(tempo_gara, sequenza)`.
Le squadre ospiti ricevono il livello disponibile al loro completamento, ma non
consumano una posizione ufficiale: il completamento ufficiale successivo può
ricevere lo stesso livello.
Le differenze tra regolamenti devono essere modellate come configurazione della
gara, non nascoste in costanti globali.

Gli spareggi sono configurabili tramite `criteri_spareggio`. I criteri supportati
sono `punteggio_jolly`, `punteggi_risposte_corrette`, `punteggi_problemi`,
`numero_problemi_risolti`, `numero_risposte_errate` e `numero_squadra`; non
devono essere ripetuti. Il default della Disfida è jolly e problemi. Per
Cesenatico il criterio dopo il
jolly è la sequenza decrescente dei punteggi delle risposte corrette. Il numero
di squadra è un criterio esplicito alternativo. Al termine dei criteri ordinari
il software applica automaticamente un sorteggio deterministico, che non viene
memorizzato. Per ogni gruppo ancora in parità il seed
è la rappresentazione ASCII `{gara_id}:{id1,id2,...,idN}`, con gli identificativi
ordinati numericamente; il seed effettivo è il digest SHA-256 di questa stringa
in esadecimale. Ogni squadra del gruppo viene poi ordinata in base al digest
SHA-256 ASCII di `{seed_esadecimale}:{squadra_id}`. Il sorteggio viene applicato
esclusivamente ai gruppi ancora in parità dopo tutti i criteri ordinari
configurati e determina l'ordinamento finale di ciascun gruppo. I contributi usati dagli spareggi devono rimanere separati dal punteggio
totale aggregato.

| Criterio | Significato | Direzione | Disponibilità |
| --- | --- | --- | --- | --- |
| `punteggio_jolly` | Punteggio del problema scelto come jolly, con bonus e penalità | Maggiore prima | Disponibile |
| `punteggi_problemi` | Contributi dei problemi della squadra, dal maggiore al minore | Maggiore prima | Disponibile |
| `punteggi_risposte_corrette` | Punteggi delle singole risposte corrette, dal maggiore al minore | Maggiore prima | Disponibile |
| `numero_problemi_risolti` | Numero di problemi risolti | Maggiore prima | Disponibile |
| `numero_risposte_errate` | Numero di risposte errate | Minore prima | Disponibile |
| `numero_squadra` | Numero corrente della squadra | Minore prima | Disponibile |
| Sorteggio finale automatico | Ordinamento stabile del gruppo ancora pari | Digest SHA-256 | Sempre disponibile |

Il dominio e la persistenza conservano il punteggio totale algebrico, comprese
le penalità che possono renderlo negativo. Nelle risposte API della classifica
il solo campo `punteggio_totale` è invece il punteggio visualizzato:
`max(0, punteggio_algebrico)`. I singoli contributi non vengono troncati.
L'ordinamento applica sempre prima il punteggio algebrico decrescente, anche
quando più squadre visualizzano zero; soltanto in caso di uguaglianza dei
punteggi algebrici si applicano gli altri criteri di spareggio configurati.

La chiusura degli inserimenti jolly è uno stato amministrativo della cronologia
`persistenza.tempo.StatoGara`, con tipo
`TipoStatoGara.FINE_INSERIMENTO_JOLLY`, distinto dalla fine della gara. Non
deve esistere un modello persistente separato `FineInserimentoJolly`. Prima
della chiusura il jolly può essere inserito o modificato
dall'inseritore, ma il suo moltiplicatore non deve ancora comparire in
classifica. Dopo la chiusura gli inseritori non possono più inserire o
modificare i jolly, mentre l'amministratore può ancora inserire un jolly per
una squadra senza jolly e correggere quelli esistenti; il moltiplicatore è
visibile. Il valore del moltiplicatore proviene sempre da
`Gara.moltiplicatore_jolly`, anche per bonus e penalità degli eventi successivi
alla scelta. I confronti tra jolly e consegne usano sempre
`(tempo_gara, sequenza)`, così eventi con lo stesso tempo sono ordinati dalla
sequenza. La cronologia delle revisioni è leggibile pubblicamente, ma non deve
esporre l'identificativo dell'inseritore agli utenti non autenticati.
Il vincolo che il jolly preceda la prima risposta corretta vale per gli
inseritori; l'amministratore può registrare o correggere il jolly anche dopo
quella risposta, quando serve per una correzione amministrativa.
La chiusura definitiva della gara è registrata con uno stato `TERMINE` dal
comando amministrativo `POST /api/gare/{id}/termina`. Dopo la chiusura gli
inseritori non possono creare, modificare o eliminare eventi; l'amministratore
può invece continuare ad aggiungere, revisionare o eliminare eventi esistenti.
La durata nominale serve al cronometro, ma non blocca gli inserimenti: fino a
lo stato `TERMINE` anche gli inseritori possono terminare le registrazioni. La
stessa libertà amministrativa vale durante una sospensione. In ogni caso, il
controllo del tempo di gara impedisce a chiunque di creare un evento prima
dell'inizio della gara.

Durante una sospensione gli inseritori non possono creare nuovi eventi —
consegne, jolly o bonus manuali — mentre l'amministratore può continuare a
operare. Le revisioni amministrative degli eventi già registrati restano
possibili anche dopo la fine della gara.

Il bonus manuale è un evento riservato all'amministratore: un inseritore non
può inserirlo, modificarlo o eliminarlo. Deve conservare gara, squadra,
amministratore, punti, tempo di gara e sequenza.

La persistenza del jolly e del comando di fine inserimento deve mantenere due
cronologie distinte: il jolly contiene squadra, problema, inseritore, tempo e
sequenza, mentre la chiusura è uno stato `StatoGara` che identifica
l'amministratore e la sequenza della chiusura.
Gli endpoint devono applicare il blocco agli inseritori soltanto dopo la
chiusura, lasciando all'amministratore la possibilità di correggere i jolly.
Le modifiche dei jolly devono essere eventi separati dall'attivazione
originaria e devono conservare problema, tempo e sequenza della revisione.
La proiezione dei jolly effettivi deve essere centralizzata in
`persistenza.jolly.proietta_jolly`: applica la revisione più recente,
esclude le eliminazioni e accetta, quando serve, un limite di sequenza. Il
calcolo dei punteggi deve usare questa proiezione e non duplicarne la logica.

Le funzioni persistenti che ricostruiscono lo stato effettivo devono stare nel
modulo persistente del tipo di evento, insieme al modello originario e al
modello della revisione. Per le consegne questa regola è già applicata in
`persistenza.consegna`; va applicata allo stesso modo agli altri tipi. La
trasformazione pura, senza accesso al database, deve stare nel corrispondente
modulo `dominio.<tipo>`, accanto ai dati originari e revisionati. I nomi delle
proiezioni devono usare il prefisso `proietta_` a entrambi i livelli. Non
collocare una proiezione di un tipo nel modulo di un altro tipo. Le classi di
revisione del dominio e della persistenza devono restare distinte anche
quando hanno gli stessi campi o gli stessi valori: la persistenza deve
convertire esplicitamente i propri oggetti nei corrispondenti oggetti di
dominio.

Il controllo `riferimenti-qualificati` di `prek` analizza l'AST Python: rifiuta
assegnazioni a nomi `modulo_*` o `modello_*` quando il valore è un riferimento
a modulo o classe, ma ammette i risultati di chiamate che creano o recuperano
oggetti. Non aggirare il controllo con alias equivalenti.

## Metodo di lavoro

1. Prima leggere il codice esistente e i regolamenti pertinenti.
2. Scegliere una sola fetta verticale piccola.
3. Scrivere test essenziali prima o insieme al codice.
4. Verificare import, formattazione, test e avvio dell'applicazione.
5. Riassumere chiaramente ciò che è cambiato prima di passare alla fetta
   successiva.
