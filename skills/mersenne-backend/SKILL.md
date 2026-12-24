---
name: mersenne-backend
description: Sviluppa il backend FastAPI minimale per una gara matematica a squadre, mantenendo separati dominio, persistenza asincrona e API.
---

<!-- SPDX-License-Identifier: MIT -->

# Backend mersenne

Questa skill guida l'evoluzione incrementale del backend per gare matematiche a
squadre. Il progetto deve rimanere piccolo, leggibile e privo di dipendenze
esterne non necessarie.

## Principi operativi

- Procedere per incrementi piccoli e correlati; ogni modifica deve lasciare l'applicazione avviabile e verificabile.
- Prima di modificare una funzionalità, leggere il codice interessato, i regolamenti pertinenti e le sezioni corrispondenti di `docs/inventario-funzionalita-migrazione.md`. L'inventario è la fonte autorevole per semantica, parametri, confronto con turing-dmf, stato della migrazione e lavoro residuo; questa skill contiene procedure e vincoli operativi.
- Scegliere una sola fetta verticale piccola, scrivere test essenziali prima o insieme al codice e riassumere il risultato prima di passare alla fetta successiva.
- Nei test di dominio costruire direttamente gli oggetti funzionali rilevanti nello scenario; non nascondere quei dati in helper, fixture o factory aggiuntivi. Le fixture infrastrutturali, come database e client HTTP, restano ammesse.
- Codice, test, documentazione e skill appartenenti alla stessa modifica devono essere inclusi nello stesso commit. Prima di effettuare un commit, mostrare il risultato e attendere l'approvazione esplicita dell'utente. Prima di un commit o di un amend, applicare anche il controllo di separazione fra coordinamento operativo e contenuto permanente descritto di seguito.
- Preservare le modifiche effettuate dall'utente, comprese quelle introdotte durante la lavorazione e quelle relative ai file già interessati dall'intervento. Non ripristinare, sovrascrivere o annullare modifiche dell'utente per ricondurre il working tree o lo staging allo stato iniziale. In caso di modifiche concorrenti sullo stesso contenuto, esaminare le differenze, conservare le modifiche compatibili e chiedere indicazioni soltanto se esiste un conflitto effettivo che non può essere risolto senza alterare le intenzioni dell'utente.
- Il messaggio di commit deve contenere una frase sintetica sul lavoro svolto e concludersi con uno dei due footer seguenti: `Questo commit è stato realizzato con l'assistenza del modello GPT-6.2 Astra.` oppure `Questo commit è stato realizzato con l'assistenza dei modelli GPT-6 Luna e GPT-6.2 Astra.` I nomi dei modelli nei due footer sono sostituibili e non sono esempi da riprodurre obbligatoriamente. Usare la forma singolare se ha contribuito un solo modello e quella plurale se hanno contribuito più modelli. Riportare tutti e soltanto i modelli effettivamente utilizzati per il lavoro incluso nel commit, tenendo conto delle indicazioni dell'utente sui contributi degli altri agenti. Possono essere utilizzati, tra gli altri, GPT-6.3 Astra, GPT-6.2 Astra, GPT-6.2 Sol, GPT-6.1 Sol, GPT-6.1 Terra, GPT-6 Astra, GPT-6 Sol e GPT-6 Luna; l'elenco non è esaustivo. I controlli automatici non devono imporre nomi di modelli specifici. Usare sempre l'apostrofo ASCII U+0027 nei messaggi di commit, inclusi titolo, corpo e footer; non usare l'apostrofo tipografico U+2019. Preparare il messaggio evitando il quoting della shell, preferibilmente scrivendolo in un file temporaneo esterno al repository e passando quel file a `git commit -F`. Verificare il contenuto effettivo del messaggio prima del commit. Dopo il commit, distinguere le eventuali newline aggiunte dal comando di lettura dalle newline effettivamente contenute nel messaggio. Curare la correttezza linguistica dei messaggi di commit.
- Usare codice, test, commenti, docstring e documentazione in italiano e scrivere sempre `mersenne` con la `m` minuscola.
- Concentrarsi prima sul backend: non introdurre un frontend complesso o un template full-stack.
- Non usare `replay` nei nomi di classi, funzioni o variabili della proiezione; usare il nome che descrive il punto o l'aggiornamento concreto.

### Separazione fra coordinamento operativo e contenuto permanente

Le denominazioni convenzionali di fasi, sottofasi, audit, milestone, checklist e singoli interventi usate nel coordinamento con l'utente o nei rapporti operativi temporanei non costituiscono terminologia del progetto. Non devono essere riportate negli artefatti permanenti del repository, nemmeno quando compaiono nelle istruzioni operative ricevute.

Il divieto vale per titoli e corpi dei messaggi di commit, inventario funzionale, documentazione tecnica, README, skill, codice, commenti, docstring, nomi di funzioni, classi, variabili e test, messaggi di errore, configurazioni, workflow, nomi di file e directory, fixture, metadati e ogni altro contenuto destinato al versionamento.

Descrivere le modifiche attraverso il loro significato tecnico e funzionale, con formulazioni autonome e comprensibili senza accesso alle conversazioni precedenti. Una richiesta di completare o committare una determinata attività definisce il perimetro del lavoro, ma non autorizza a trasferirne la denominazione convenzionale negli artefatti permanenti.

Gli identificativi operativi possono comparire soltanto nelle comunicazioni con l'utente e nelle evidenze temporanee conservate fuori dal repository. La regola non limita identificativi con significato autonomo nel progetto, come versioni di formato, codici di evento, identificativi persistenti o riferimenti a standard tecnici.

Prima di consegnare un intervento:

1. Identificare le denominazioni convenzionali presenti nelle istruzioni operative.
2. Esaminare tutte le modifiche destinate al repository.
3. Sostituire ogni riferimento operativo con una descrizione tecnica autonoma.

Prima di un commit o di un amend:

1. Leggere integralmente il titolo e il corpo del messaggio.
2. Verificare che non contengano denominazioni di fasi, sottofasi, audit o altri riferimenti comprensibili soltanto nel contesto della conversazione.
3. Verificare che il messaggio descriva il contenuto effettivo del diff.
4. Eseguire il commit soltanto dopo questi controlli; il superamento degli hook Git non li sostituisce.

## Architettura e separazione dei livelli

- Mantenere separati dominio, persistenza asincrona e API. Le API validano e autorizzano; la persistenza legge e proietta; il dominio esegue calcoli puri senza accesso al database.
- Preferire un gestore di database completamente asincrono e usare transazioni esplicite per le operazioni che richiedono coerenza.
- Per ogni tipo revisionabile mantenere modello originario, revisione e proiezione nello stesso file del rispettivo livello. I tipi omonimi di dominio e persistenza restano classi distinte e devono essere convertiti esplicitamente.
- Usare il prefisso `proietta_` a entrambi i livelli. Il dominio riceve dati già selezionati; il filtraggio persistente non va duplicato nel dominio e una proiezione non va collocata nel modulo di un altro tipo.
- Passare al calcolo gli oggetti completi proiettati; non introdurre copie ridotte o proprietà duplicate soltanto per abbreviare una firma.
- Non introdurre helper o conversioni soltanto per nascondere una mappatura importante. Scrivere esplicitamente le corrispondenze brevi e significative nel punto d'uso.
- Nei moduli di persistenza non introdurre wrapper dedicati esclusivamente alla conversione fra modelli persistenti e dataclass di dominio quando la conversione può essere scritta direttamente nel punto d'uso. Un wrapper è ammesso soltanto in presenza di riutilizzo effettivo o di complessità significativa.
- Non sovrascrivere né salvare in-place, dopo la creazione, dati capaci di modificare la classifica. Ogni modifica è un evento o una revisione separata; le revisioni si concatenano con `revisione_precedente_id` e le eliminazioni sono logiche.
- Quando si introduce una revisione, controllare tutti i lettori: API, autorizzazioni, contatori e classifica devono usare lo stato effettivo proiettato.
- Le funzioni di dominio che calcolano punteggi o contatori devono ricevere consegne con `corretta` già determinato dalla proiezione; devono rifiutare esplicitamente `None`, senza interpretarlo come risposta errata.
- Il calcolo autorevole resta un replay deterministico. Ogni aggiornamento incrementale o futura cache deve essere confrontato con il replay completo; una modifica retroattiva deve invalidare lo stato dal punto corretto oppure richiedere un replay completo.

Per la semantica funzionale della gara, dei parametri, degli eventi, dei ruoli e delle autorizzazioni consultare le sezioni `1. Gestione della gara`, `2. Modello della gara`, `3. Squadre, problemi e consegne` e `4. Consegne, jolly, bonus ed eventi` dell'inventario. Per classifiche, spareggi, oscuramento e viste consultare `5. Classifiche, stato e visualizzazioni`.

## Convenzioni del codice

- mersenne è in fase di sviluppo: il codice persistente non deve introdurre compatibilità, migrazioni o backfill per precedenti schemi del database, salvo requisito esplicito. La normale riapertura dello schema corrente deve comunque preservare i dati e le identità.
- Nei nuovi identificatori del progetto preferire una nomenclatura italiana coerente; mantenere i termini tecnici consolidati e i nomi imposti dalle API esterne.
- Le semplificazioni devono essere strutturali, non puramente testuali. Dopo la rimozione di cast, alias, wrapper, parametri o rami, riesaminare il codice circostante ed eliminare le costruzioni divenute ridondanti. Il superamento dei controlli automatici non sostituisce la valutazione della leggibilità e della necessità delle singole istruzioni.
- Evitare sigle e abbreviazioni interne non immediatamente comprensibili; preferire nomi italiani completi e descrittivi. Nei commenti e nelle docstring privilegiare il concetto applicativo rispetto alle abbreviazioni implementative. Mantenere le sigle tecniche standard quando appropriate e non rinominare identificatori imposti da librerie esterne o alterare alias già autorizzati.

- Per gli esiti usare sempre `corretto`, `corretta` e derivate; non usare `giusto` o derivate. Usare sempre `errato`, `errata`, `errate` e derivate; non usare `sbagliato` o derivate.
- Non usare `e_` nei nomi delle funzioni come abbreviazione di "è"; usare un nome esplicito, per esempio `attualmente_`.
- Le regole complete sugli import, sui riferimenti qualificati, sull'ordine dei modelli e sui controlli statici sono nella sezione `Controlli statici e import` qui sotto; non aggirarle con alias o valori equivalenti.

## Regole operative dettagliate

### Controlli statici e import

- Tutto il codice Python tracciato nel repository deve essere sottoposto a controlli di qualità appropriati. La configurazione Ruff comune è in `pyproject.toml` alla radice; `backend/pyproject.toml` la estende e conserva soltanto le impostazioni specifiche del backend. Ruff e Ty controllano anche strumenti e test delle skill; le regole specifiche del dominio applicativo mantengono il proprio perimetro. Le eccezioni ai controlli richiedono una motivazione tecnica puntuale. L'output previsto dell'interfaccia CLI può giustificare soppressioni T201 individuali, non un'esenzione generale per gli script.
- Non aggirare le convenzioni sulle annotazioni con soppressioni Ruff `UP037`, `TC002`, `TC004` o varianti multiple/generiche. Preferire importazioni e annotazioni coerenti con il comportamento runtime; mantenere soltanto eccezioni già necessarie a importazioni di tipo effettivamente valutate a runtime e motivate puntualmente.
- Gli hook Ruff e Ty controllano i file Python selezionati da Prek, compresi quelli riconosciuti come Python tramite shebang. Le modifiche a `pyproject.toml` o `backend/pyproject.toml` attivano anche i controlli globali: Ruff senza correzioni automatiche, Ruff format in modalità verifica e Ty sull'intero perimetro. Una modifica a `prek.toml` attiva la validazione esplicita della configurazione. Il controllo globale Ty canonico, dalla radice del repository, è `uv run --project backend --locked --no-sync ty check --project . --python .venv --error-on-warning`.
- `vocabolario-esiti-risposte` deve rifiutare nei file testuali le parole che iniziano con `giust` o `sbagliat`; usare soltanto le famiglie `corrett` ed `errat`.
- `default-fallback-punteggio` deve impedire i default espliciti pari a `0` o `None` nei parametri dei contributi e i fallback `.get(..., 0)` o `.get(..., None)`. I lookup `.get` senza fallback esplicito sono ammessi. Deve inoltre verificare che il campo `num` del problema sia obbligatorio e privo di default.
- `ordine-modelli-database` verifica l'ordine alfabetico di `models` in `persistenza/database.py`; aggiornare elenco e controllo nello stesso cambiamento.
- `riferimenti-qualificati` rifiuta gli alias locali introdotti negli import e quelli creati da riferimenti diretti a moduli, classi o funzioni, indipendentemente dal nome locale. Ammette soltanto `import datetime as dt`; non classifica automaticamente gli accessi più profondi, che possono indicare sia valori sia membri e richiedono una verifica ulteriore. Usare direttamente il riferimento nel punto d'uso. L'unica eccezione ammessa è un commento Python standalone contenente soltanto `alias-riferimento-qualificato-consentito` immediatamente sopra l'istruzione di assegnazione, in un file sotto `backend/tests` o `skills/mersenne-backend/tests`, e soltanto quando un test conserva intenzionalmente il riferimento originale per un monkeypatch.
- `scritture-persistenti-protette` analizza le dichiarazioni dei modelli persistenti senza inizializzare l'ORM o collegarsi al database. Individua le famiglie evento dalle classi concrete che derivano da `Evento`, verifica la dichiarazione univoca della famiglia e della politica di reset, e controlla le scritture ORM delle coordinate canoniche e del contatore. Il controllo statico non sostituisce le protezioni runtime e non impedisce scritture SQL esterne all'applicazione.
- `accessi-parametri-originari` segnala la lettura dei campi revisionabili originari di `Gara`, `Problema`, `Squadra`, `Consegna`, `Jolly` e `BonusManuale` fuori dalle proiezioni. L'eccezione è riservata ai test API sotto `backend/tests/base/api/` che verificano esplicitamente che una revisione non modifichi il record originario. Richiede un commento Python autonomo con il marker `accesso-parametro-originario-consentito`, eventualmente seguito da `: motivazione`, immediatamente prima e con la stessa indentazione della singola istruzione autorizzata. Stringhe, marker fuori dal perimetro e marker orfani non autorizzano accessi.
- Usare import assoluti tramite nodi `import`, niente import relativi o `from ... import ...`, niente `from typing import TYPE_CHECKING`, import differiti o `from __future__ import annotations` come workaround. Usare `import typing` e `typing.TYPE_CHECKING`.
- Non creare assegnazioni `modulo_punteggio = mersenne_backend.xyz` e non usare `getattr` per abbreviare riferimenti. Usare riferimenti qualificati. Le soppressioni `# noqa: E501` sono ammesse esclusivamente quando la lunghezza della riga è inevitabilmente determinata da un identificatore o riferimento qualificato indivisibile, considerando anche l'indentazione e la sintassi necessarie, e non esiste una riformattazione leggibile e semanticamente equivalente compatibile con Ruff. Prima di introdurre una soppressione, occorre valutare la disposizione multilinea dell'espressione. Non sono ammessi alias, abbreviazioni, modifiche della tipizzazione o altre deroghe alle convenzioni del progetto introdotti al solo scopo di rispettare il limite di lunghezza delle righe.
- Non utilizzare istruzioni `assert` nel codice applicativo (`backend/src/` e `backend/main.py`). Gli invarianti e le validazioni devono essere verificati con eccezioni esplicite, indipendenti dalle opzioni di ottimizzazione dell'interprete. Gli `assert` sono ammessi nei test.
- Un esito privo di corrispondenze non deve confondersi con un errore operativo di uno strumento: gli script e gli hook personalizzati devono controllare e propagare gli exit code e gli errori di enumerazione, lettura e analisi.
- I file di testo tracciati mantenuti nel repository richiedono l'intestazione SPDX completa prevista per il formato, comprese le configurazioni TOML e YAML. Le sole esclusioni sono `uv.lock`, il marker `backend/src/mersenne_backend/py.typed`, `AUTHORS`, `LICENSE` e i journal di fixture e i JSON gold `.arricchito.json` sotto `backend/tests/storici/data/`; non escludere estensioni intere. I file YAML devono avere un separatore iniziale, rispettare 80 caratteri e controllare i valori truthy anche nelle chiavi. Una soppressione puntuale della lunghezza è ammessa solo per una riga indivisibile con motivazione tecnica, preservando i commenti inline richiesti dagli strumenti che aggiornano le GitHub Actions.

### Proiezioni e revisioni

- Modello, revisioni e proiezione devono stare nello stesso file del rispettivo livello. I tipi omonimi di dominio e persistenza restano classi distinte e vanno convertiti esplicitamente.
- Le proiezioni persistenti ricevono `persistenza.punto_gara.PuntoGara`; quelle pure di dominio ricevono liste già selezionate e non ripetono il filtraggio.
- Problemi e squadre devono avere proiezioni singole e collettive. Le due forme devono condividere lo stesso motore di replay; quando esistono revisioni multiarie, la proiezione singola può interrogare e ricostruire il contesto completo della gara per validare atomicità e predecessori. La collettiva va usata per elenchi, classifiche e numerazione. Non ripetere proiezioni singole dentro cicli quando serve una proiezione batch.
- Gara è un'entità singola: usare una proiezione singola simmetrica, non una collettiva artificiale. Le funzioni e le docstring dei moduli dominio/persistenza devono restare simmetriche quando non esiste una differenza motivata.
- Le proiezioni di consegne, jolly e bonus manuali devono preservare l'ordinamento autorevole degli eventi secondo `(tempo_gara, sequenza)`. Il dominio riceve gli oggetti completi proiettati, non copie ridotte o proprietà duplicate.
- Ogni modifica a dati che possono cambiare la classifica è una revisione o un evento separato; non sovrascrivere né salvare in-place. Per problemi e squadre, le revisioni unarie e multiarie formano una sola catena lineare per oggetto, con predecessori tipizzati e replay ordinato nella sequenza globale; l'aggiornamento di una revisione multiaria è atomico per tutti gli oggetti coinvolti. Per le altre revisioni ed eventi valgono le rispettive convenzioni già documentate, senza introdurre automaticamente predecessori tipizzati. Ogni modifica deve essere verificata in tutti i lettori: API, autorizzazioni, contatori, classifiche e serializzazioni.

### Replay, invalidazione e cache

- Il replay completo è il riferimento. Ogni aggiornamento incrementale deve essere confrontato con il replay completo allo stesso punto. Una revisione retroattiva che cambia eventi precedenti al punto iniziale invalida l'ottimizzazione e richiede replay completo o uno snapshot precedente valido.
- Una nuova consegna può aggiornare localmente uno stato solo se non cambia eventi precedenti. Modifiche ed eliminazioni retroattive devono invalidare dalla prima sequenza dipendente e ricalcolare parametri, correttezza, jolly, bonus, superbonus e spareggi coinvolti.
- La crescita temporale va rigenerata deterministicamente dal backend senza cronometro in background né eventi periodici persistiti. Non introdurre cache, replica, code o real-time prima che una funzionalità concreta le richieda; una futura cache dovrà conservare sequenza, versione dei parametri e punto di invalidazione.

### Ruoli, dati e test

- La lettura pubblica, le operazioni dell'inseritore e i poteri dell'amministratore sono distinti. L'associazione inseritore-gara e inseritore-squadra è molti-a-molti; l'inseritore opera soltanto sulle associazioni assegnate e modifica solo le proprie consegne. Le eliminazioni logiche sono riservate all'amministratore.
- L'esito `corretta` può essere pubblico, ma `risposta_consegnata` e `inseritore_id` sono dati riservati. La stessa protezione vale per jolly, bonus manuali e revisioni.

## Invarianti operative

Queste invarianti restano nella skill perché devono guidare ogni modifica, mentre la loro semantica completa e il confronto storico restano nell'inventario:

- I parametri effettivi usati dal dominio devono essere proiettati. I campi originari revisionabili non si leggono nei moduli applicativi né nei test, salvo l'eccezione circoscritta ai test API di immutabilità descritta nella regola `accessi-parametri-originari`.
- Gli eventi storici sono immutabili. Le letture applicano le revisioni nell'ordine della sequenza globale e mantengono l'evento originario disponibile per il replay.
- L'ordine logico degli eventi usa `(tempo_gara, sequenza)`: il tempo è primario e la sequenza risolve soltanto le parità. I tipi persistenti e di dominio del punto di gara restano distinti.
- Gli incrementi temporali usano intervallo iniziale escluso ed estremo finale incluso: lo scatto al tempo esatto dell'intervallo è già maturato. Non persistere eventi temporali né creare un cronometro in background; il backend li calcola deterministicamente.
- Il dominio riceve tempi come `datetime.timedelta` obbligatori; i millisecondi appartengono ai modelli persistenti e alle conversioni API. L'assenza di tempo prima dell'avvio va gestita esplicitamente al confine documentato, non trasformata implicitamente in uno storico di dominio.
- Gli ospiti partecipano alle classifiche e ricevono i contributi previsti, ma non fanno avanzare contatori globali o soglie riservate alle squadre ufficiali.
- Il punteggio algebrico resta intatto nel dominio e nella persistenza. Solo l'API tronca il totale visualizzato a zero; l'ordinamento conserva il punteggio algebrico prima degli altri spareggi.
- La penalità per una risposta errata è distinta dall'incremento del valore del problema. Una risposta esclusa dall'incremento continua a produrre la penalità prevista.
- La classifica pubblica, gli eventi e le revisioni rispettano oscuramento e ruoli. Dati sensibili come la risposta consegnata e l'identificativo dell'inseritore non sono pubblici.
- L'inseritore opera soltanto su gare e squadre assegnate e può modificare solo le proprie consegne; eliminazioni e poteri amministrativi restano riservati all'amministratore.

Per import/export, journal, export incrementale, cache, sincronizzazione e cronaca consultare `8. Import/export` e `9. Pacchetto mathrace_interaction`. Per la logica storicamente presente nel frontend consultare `10. Logica frontend Turing`; per suite e lavoro residuo consultare `11. Test e validazione` e `12. Mappa degli endpoint e del lavoro residuo`.

## Test e validazione

### Sincronizzazione locale dell'ambiente uv

Il dispatcher opzionale mantiene allineato il venv locale quando operazioni
Git interessate modificano il lockfile o i manifest del progetto. L'installazione
è esplicita, limitata al repository e reversibile; non viene eseguita durante
eventi Git. I repository Docker-only non richiedono il dispatcher.

Prima dell'installazione individuare un interprete host Python 3.14 o superiore
compatibile con il gestore, il venv già scelto per il repository e l'eseguibile
uv già disponibile. Usare percorsi assoluti e non installare Python o uv, creare
un venv o cambiare interprete in risposta a un hook. Il profilo conserva il
venv, l'interprete, uv, i gruppi e gli extras selezionati; usare un venv distinto
per ciascun worktree e non condividerlo fra worktree.

Dalla radice del repository, assegnare alle variabili i percorsi effettivi
dell'ambiente locale:

```bash
CONTROL_PYTHON="$(command -v python3.14)"
VENV="$(pwd)/.venv"
UV="$(command -v uv)"
GESTORE=skills/mersenne-backend/gestisci-hook-uv.py
```

Verificare che ogni variabile individui il percorso previsto prima di
continuare; se Python o uv non sono nel `PATH`, assegnare il loro percorso
assoluto effettivo.

Controllare lo stato e provare l'installazione senza modifiche:

```bash
"$CONTROL_PYTHON" "$GESTORE" status
"$CONTROL_PYTHON" "$GESTORE" install --venv "$VENV" \
  --python "$VENV/bin/python" --uv "$UV" --project backend \
  --group dev --dry-run
```

Verificare che il dry-run non abbia cambiato la configurazione Git, i profili,
i puntatori o gli artefatti managed. Se l'anteprima è corretta, installare
esplicitamente con le stesse opzioni omettendo `--dry-run`, quindi controllare
di nuovo `status`. L'installazione imposta `core.hooksPath` soltanto nel
repository locale e delega agli hook precedenti; non modifica la configurazione
globale. Non usare `prek install --force` e non installare hook Prek aggiuntivi.

Per la sincronizzazione manuale usare il Python del venv selezionato, non
l'interprete host:

```bash
"$VENV/bin/python" "$GESTORE" sync
```

La sync esegue prima il controllo del lockfile e poi una sincronizzazione
locked del progetto, preservando gruppi ed extras del profilo. Se uv o il venv
locale mancano, gli hook non installano strumenti e non creano ambienti; in
quel caso sono un no-op. Quando entrambi sono presenti, gli errori effettivi
di controllo o sincronizzazione vengono segnalati. Gli hook preesistenti
continuano a essere invocati e i loro errori non vanno nascosti.

| uv presente | Venv presente | Comportamento |
|---|---|---|
| Sì | Sì | Controllo e sincronizzazione locked |
| Sì | No | No-op |
| No | Sì | No-op |
| No | No | No-op |

Per rimuovere l'installazione controllare prima l'anteprima e poi eseguire la
rimozione effettiva:

```bash
"$CONTROL_PYTHON" "$GESTORE" uninstall --dry-run
"$CONTROL_PYTHON" "$GESTORE" uninstall
```

Per cambiare venv, gruppi o extras, disinstallare il profilo corrente e
installare esplicitamente quello desiderato. La copia managed del gestore è
stabile e indipendente dal sorgente nel working tree: dopo una modifica del
gestore, controllare lo stato e aggiornarla con la procedura esplicita di
disinstallazione e nuova installazione. Non rimuovere a mano file o directory
managed; per residui parziali usare `status`, `uninstall --dry-run` e soltanto
dopo la verifica eseguire il recupero effettivo.

Un hook post-operazione può fallire dopo che Git ha già completato pull,
checkout o merge. In caso di errore verificare lo stato reale del repository e
dell'ambiente: non presumere che l'operazione Git sia stata annullata. Le
callback non osservano ogni modifica manuale a file o configurazioni; dopo
operazioni non coperte, eseguire la sync manuale dall'interprete del venv.
Il dispatcher non avvia Docker né ricostruisce container.

### Profili delle suite

- La suite base contiene i test unitari, API, ORM e SQLite necessari alla certificazione applicativa. La normale invocazione `pytest` seleziona solo `tests/base`, configurata come `testpaths`; la raccolta esplicita senza coverage si esegue con `uv run --locked --no-sync pytest --database sqlite tests/base`. La suite applicativa ufficiale si esegue dalla directory `backend` con il venv ufficiale e SQLite: `uv run --locked --no-sync coverage run -m pytest --database sqlite tests/base`, poi `uv run --locked --no-sync coverage report --fail-under=100 --show-missing --skip-covered`. La sola suite applicativa deve mantenere il 100% esatto di statement e branch sul perimetro applicativo ufficiale; la coverage storica non si combina con essa.
- La suite storica si esegue separatamente dalla directory `backend`; i JSON gold sono conservati una sola volta in `tests/storici/data`: `uv run --locked --no-sync pytest tests/storici --database sqlite`. L'appartenenza alle suite dipende esclusivamente dalla directory: `testpaths` seleziona `tests/base` per il comando predefinito, mentre `tests/storici` si seleziona esplicitamente.
- La raccolta completa delle suite backend esistenti si esegue dalla directory `backend` con `uv run --locked --no-sync pytest tests --database sqlite`.
- La suite degli strumenti resta separata e si esegue dalla radice con `uv run pytest skills/mersenne-backend/tests`. I test infrastrutturali che richiedono servizi seguono i rispettivi comandi e workflow; non sono automaticamente test storici. Per lo sviluppo mirato selezionare esplicitamente file o node ID pertinenti e non presentare tale selezione come certificazione completa. Nei job CI SQLite, PostgreSQL/Redis e Docker la suite base e quella storica vengono eseguite separatamente; soltanto la suite base contribuisce alla coverage applicativa. Le directory `tests/infrastrutturali` e `tests/carico` verranno create quando vi saranno raccolte pytest con finalità autonome; al momento i test con servizi verificano funzionalità applicative nella suite base.
- Quando cambiano dati gold, motore dei punteggi, cronologia, revisioni, importatori, esportatori o formati, eseguire le verifiche storiche pertinenti oltre ai controlli applicativi.

- Prima delle certificazioni integrali completare, nell'ordine, i controlli sintattici pertinenti, Ruff e gli import, Ruff format, Ty canonico, i controlli degli strumenti interessati, Prek preliminare globale e infine test e coverage mirati pertinenti. Verificare che gli strumenti non abbiano lasciato modifiche automatiche. Prek deve terminare senza errori, warning o modifiche ai file. Solo dopo un preflight positivo congelare il candidato e avviare le raccolte integrali; non usare le suite costose per scoprire errori rilevabili prima.
- Individuare la radice effettiva del repository e usare il venv ufficiale della workspace nella radice, mai un ambiente creato sotto `backend/`. Verificare la versione Python richiesta e usare gli strumenti gestiti dal progetto tramite `uv`; non confonderli con eventuali installazioni globali. `uv` può essere installato fuori dal venv. Per una verifica su un ambiente già predisposto usare, quando appropriato, `uv run --project backend --locked --no-sync`; la preparazione iniziale dell'ambiente resta distinta e può richiedere la sincronizzazione bloccata delle dipendenze.
- Prima di una campagna individuare la radice effettiva del repository e verificare la directory di lavoro, i percorsi effettivi degli strumenti, il venv ufficiale, le cache necessarie, i permessi richiesti e i percorsi distinti dei log. Controllare soltanto le risorse che verranno usate e richiedere preventivamente gli accessi autorizzati. Se una modalità è già nota come incompatibile con le operazioni previste, non avviare da quella modalità. Eseguire i test ORM fuori dal sandbox quando richiesto dalle protezioni del progetto; non aggirare il blocco né ripetere un comando fallito senza averne corretta la causa.
- Riutilizzare le cache funzionanti. Se una cache necessaria è danneggiata, obsoleta o incompatibile, pulire e ricostruire soltanto quella cache con gli accessi ordinari autorizzati; verificare prima la disponibilità della rete quando la ricostruzione la richiede e non ripetere tentativi destinati a fallire. Non eliminare risorse estranee al problema né creare cache vuote senza necessità.
- Specificare la directory di lavoro per ogni comando. Distinguere le operazioni dalla radice del repository da quelle dalla directory `backend`, senza dipendere da cambi di directory impliciti. Usare percorsi assoluti o verificati e controllare che gli eseguibili e i file passati agli strumenti esistano. Dalla radice, validare davvero la configurazione con `uv run --project backend --locked --no-sync prek validate-config "$(pwd)/prek.toml"`; un exit code positivo senza caricamento della configurazione non è una validazione.
- Prima delle verifiche registrare separatamente HEAD, contenuto staged e working tree. Lo staging è gestito dall'utente, salvo autorizzazione esplicita; variazioni dell'indice durante il lavoro non sono di per sé modifiche ai file. Non ripristinare lo staging. Non aggiornare incidentalmente il lockfile; eseguire `uv lock --check` quando cambiano dipendenze, configurazioni rilevanti o lockfile, o quando esiste una ragione concreta. Se tali elementi sono invariati rispetto a una baseline certificata, riutilizzare la verifica precedente.
- Usare controlli mirati durante il lavoro e riservare le suite complete ai punti di certificazione previsti. Non ripetere suite complete quando il contenuto applicativo certificato è identico; non indebolire test o controlli per ottenere un esito positivo.
- Quando un comando fallisce per una causa operativa, registrare comando, directory, messaggio effettivo ed exit code; correggere la causa prima di riprovare e ripetere soltanto se vi sono ragioni concrete per aspettarsi un esito diverso.
- Tutte le modifiche permanenti si applicano progressivamente nel working tree del repository effettivo. Richiedere e ottenere prima l'accesso autorizzato necessario; non sviluppare modifiche permanenti in copie esterne del repository. Se l'accesso non viene concesso, informare subito l'utente e attendere una decisione sulla modalità alternativa. Preparare una patch esterna soltanto previa autorizzazione esplicita. Lasciare all'utente la possibilità di esaminare e aggiungere allo staging le modifiche durante il lavoro; non modificare autonomamente l'indice Git.
- Conservare le evidenze in una directory temporanea univoca, separata da cache e altri temporanei. Registrare comandi effettivi, exit code e log, distinguendo tentativi falliti dalle verifiche definitive; mantenere append-only il resoconto working. Completare rapporto e resoconto prima del manifest, creare effettivamente lo ZIP e verificarne integrità, membri e digest. Escludere cache, credenziali, venv, database temporanei Coverage.py e metadati Git; conservare directory e archivio e riportarne percorsi e SHA-256.
- Non inserire strumentazione diagnostica temporanea nei file versionati del working tree principale: l'utente può modificare lo staging durante la lavorazione e potrebbe includerla accidentalmente. Script, `print` di debug, breakpoint, chiamate a debugger o a proiezioni usate per introspezione, scritture diagnostiche, percorsi assoluti verso directory temporanee e modifiche provvisorie ad asserzioni o configurazioni devono restare nella directory delle evidenze, limitati al processo o in copie isolate. Non creare worktree Git senza autorizzazione. Per le copie isolate, verificare che sorgenti e moduli importati provengano dalla copia prevista.
- I test dei controlli personalizzati risiedono in `skills/mersenne-backend/tests` e usano pytest, separati dalla suite applicativa e senza dipendenze dal database. Quando cambiano gli script, i wrapper, la configurazione dei relativi hook o i loro test, eseguirli dalla radice con `uv run pytest skills/mersenne-backend/tests`. Eseguire la suite completa degli strumenti quando cambiano gli strumenti, i checker, i wrapper, gli hook, i relativi test o altri elementi che ne modificano il comportamento; una modifica soltanto testuale delle istruzioni della skill non la richiede automaticamente. Verificare le dipendenze effettive prima di decidere e riutilizzare gli esiti precedenti per contenuti invariati. Il job ordinario del workflow di pre-commit esegue esplicitamente la stessa suite; Prek continua a verificare la conformità e non avvia questi test.
- Eseguire la certificazione locale con Python 3.14, il venv ufficiale, la directory di lavoro `backend`, SQLite esplicito e, quando richiesto dall'ambiente, fuori dal sandbox. Il perimetro applicativo è definito soltanto in `backend/pyproject.toml` e comprende tutto `mersenne_backend` e `backend/main.py`; non restringerlo con opzioni locali.
- La configurazione centralizzata abilita insieme statement e branch coverage. Raccogliere entrambe esclusivamente durante l’esecuzione di `tests/base`; non combinare dati Coverage delle suite, senza un'opzione `--branch` nel comando:

  ```text
  coverage run -m pytest --database sqlite tests/base
  coverage report --fail-under=100 --show-missing --skip-covered
  ```

  Il 100% è esatto: non accettare una percentuale visualizzata come 100% se rimangono statement o rami mancanti. Non introdurre pragma, filtri, skip o xfail per raggiungere la soglia; una nuova esclusione esplicita richiede una motivazione tecnica autonoma e l'approvazione dell'utente. Le esclusioni automatiche del codice destinato soltanto all'analisi statica sono distinte da quelle esplicite; quelle preesistenti non sono considerate approvate finché non ne è concluso il riesame.
- La coverage completa non sostituisce test funzionali discriminanti: verificare risultati, proprietà matematiche, rifiuto degli input invalidi e invarianti applicativi, non il solo attraversamento del codice.
- Non sostituire la suite con una sottocartella o una soglia inferiore e attendere il riepilogo finale anche se l'esecuzione dura più di trenta secondi. Se il contenuto cambia dopo la certificazione, ripetere i controlli necessari sul contenuto definitivo. Per modifiche esclusivamente di formattazione, commenti o documentazione, dimostrare prima l'equivalenza del contenuto applicativo con confronto strutturale o AST, quando appropriato. Se è dimostrata, documentare quali evidenze precedenti restano riutilizzabili e ripetere soltanto i controlli pertinenti ai file modificati; non ripetere automaticamente le suite SQLite, PostgreSQL o storiche. Questa regola non si applica a modifiche funzionali e non sostituisce le certificazioni necessarie dopo tali modifiche.
- Tutti i test di persistenza devono usare la fixture `database` definita in `backend/tests/conftest.py`; i singoli test non devono inizializzare Tortoise, generare schemi o fissare `sqlite://:memory:`.
- `--database=auto` deve preferire PostgreSQL e usare SQLite in memoria come fallback. `--database=postgres` e `--database=sqlite` devono fallire se configurazione o disponibilità non coincidono, non fare skip.
- Nell'ambiente Codex, se il repository non è scrivibile il controllo dei test asincroni deve rifiutare l'avvio: non usare variabili di consenso né modificare il codice per aggirare il problema, ma eseguire pytest fuori dal sandbox.

## Metodo di lavoro

1. Leggere codice, regolamenti e le sezioni pertinenti dell'inventario.
2. Identificare il contratto esistente e tutti i lettori della funzionalità.
3. Scegliere una sola fetta verticale piccola.
4. Scrivere test essenziali prima o insieme al codice.
5. Aggiornare insieme codice, documentazione funzionale e tabella iniziale dell'inventario quando cambia lo stato della migrazione, applicando la separazione fra coordinamento operativo e contenuto permanente.
6. Verificare import, formattazione, suite completa, coverage e avvio dell'applicazione.
7. Mostrare il risultato, attendere l'approvazione e soltanto dopo creare il commit con il footer del modello richiesto, verificando prima il messaggio secondo la procedura di separazione sopra descritta; la stessa verifica vale per ogni amend.
