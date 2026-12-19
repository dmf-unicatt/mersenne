<!-- SPDX-License-Identifier: MIT -->

# Benchmark delle proiezioni

Questi benchmark sono strumenti espliciti e non fanno parte della raccolta
pytest ordinaria. Usano il venv del progetto e un database SQLite isolato;
possono essere eseguiti successivamente con un altro backend senza cambiare il
workload.

La preparazione della gara è separata dalla misura. Gli scenari usano timestamp
assoluti, chiavi di sorteggio e punti X/Y deterministici. I risultati grezzi
devono rimanere fuori dal repository, per esempio in `/tmp`.

Per campagne di journal costose è disponibile la modalità separata:

```text
PYTHONPATH=src ../.venv/bin/python benchmarks/importazioni.py \
  --source /percorso/journal \
  --tipo legacy \
  --modalita-campagna separata \
  --output /tmp/importazione.json
```

In questa modalità le ripetizioni temporali misurano soltanto l'importazione.
Una singola esecuzione strumentata esegue l'importazione, verifica integralmente
il documento JSON e il journal riesportato e raccoglie le invocazioni delle
esportazioni; una seconda esecuzione strumentata raccoglie soltanto query e
scritture dell'importazione, senza riesportare. Le esportazioni supplementari
non entrano nelle mediane temporali. Il parser legacy utilizza una sola
grammatica temporale e conserva i timestamp nel formato `HH:MM:SS.mmm`.

Misura temporale ordinaria (con risultati in una directory temporanea unica):

```text
RISULTATI=$(mktemp -d /tmp/mersenne-benchmark-XXXXXX)
PYTHONPATH=src ../.venv/bin/python benchmarks/proiezioni.py \
  --scenario controllato --sizes 20 80 200 750 \
  --output "$RISULTATI/proiezioni.json"
```

Scenario con revisioni, ospiti, jolly e bonus:

```text
RISULTATI=$(mktemp -d /tmp/mersenne-benchmark-XXXXXX)
PYTHONPATH=src ../.venv/bin/python benchmarks/proiezioni.py \
  --scenario ricco --output "$RISULTATI/proiezioni-ricco.json"
```

Scenario piccolo con revisioni strutturali di gara, squadra e problema:

```text
RISULTATI=$(mktemp -d /tmp/mersenne-benchmark-XXXXXX)
PYTHONPATH=src ../.venv/bin/python benchmarks/proiezioni.py \
  --scenario strutturale --output "$RISULTATI/proiezioni-strutturale.json"
```

Scenario applicativo con spareggio sulle prime risposte corrette:

```text
RISULTATI=$(mktemp -d /tmp/mersenne-benchmark-XXXXXX)
PYTHONPATH=src ../.venv/bin/python benchmarks/proiezioni.py \
  --scenario spareggio-risposte \
  --output "$RISULTATI/proiezioni-spareggio-risposte.json"
```

Classifica su una cronologia e una gara di dimensioni rappresentative:

```text
RISULTATI=$(mktemp -d /tmp/mersenne-benchmark-XXXXXX)
PYTHONPATH=src ../.venv/bin/python benchmarks/proiezioni.py \
  --scenario realistica --sizes 750 \
  --workload classifica_squadre \
  --workload classifica_unica \
  --output "$RISULTATI/classifica-realistica.json"
```

Confronto puro dei bonus per ordine e dei contributi di un problema:

```text
RISULTATI=$(mktemp -d /tmp/mersenne-benchmark-XXXXXX)
PYTHONPATH=src ../.venv/bin/python benchmarks/proiezioni.py \
  --scenario contributi \
  --output "$RISULTATI/contributi.json"
```

Misura del calcolo collettivo del superbonus:

```text
RISULTATI=$(mktemp -d /tmp/mersenne-benchmark-XXXXXX)
PYTHONPATH=src ../.venv/bin/python benchmarks/proiezioni.py \
  --scenario superbonus --output "$RISULTATI/superbonus.json"
```

Confronto puro dei punteggi storici delle prime risposte corrette:

```text
RISULTATI=$(mktemp -d /tmp/mersenne-benchmark-XXXXXX)
PYTHONPATH=src ../.venv/bin/python benchmarks/proiezioni.py \
  --scenario punteggi-storici \
  --output "$RISULTATI/punteggi-storici.json"
```

È possibile selezionare un workload ripetendo `--workload`, per esempio:

```text
RISULTATI=$(mktemp -d /tmp/mersenne-benchmark-XXXXXX)
PYTHONPATH=src ../.venv/bin/python benchmarks/proiezioni.py \
  --scenario controllato --sizes 20 80 \
  --workload classifica_squadre \
  --workload classifica_unica_incrementale \
  --output "$RISULTATI/classifiche.json"
```

`--ripetizioni` controlla le misure temporali ordinarie; `--ripetizioni-
strumentate` controlla le misure separate delle query e delle invocazioni.
Le esportazioni oltre `--limite-export` vengono riportate come saltate, senza
alterare le misure delle proiezioni singole.

`--solo-funzionale` esegue soltanto una misura funzionale per ogni workload,
senza tempi o strumentazione. `--solo-punti-extra` limita lo scenario ricco ai
due punti deterministici prima e dopo la chiusura degli inserimenti jolly.
Questi punti sono risolti dal dominio e misurano la classifica e i contatori
singoli.

Ogni risultato JSON contiene commit, sorgente importata, ambiente, cardinalità
effettive, punti X/Y, seed, digest funzionali, misure individuali, statistiche
reale/CPU e conteggi strumentati. Include inoltre il digest deterministico del
sorgente applicativo e del runner, il numero di riscaldamenti e le ripetizioni
specifiche degli export. I wrapper SQL sono attivi soltanto nella sezione
strumentata e distinguono `execute_query`, `execute_query_dict` e le scritture
intercettate da `execute_insert`, `execute_many` ed `execute_script`.
`operazioni_sql_intercettate` è il totale delle chiamate intercettate; non è
una promessa di copertura di ogni operazione interna del driver. Il runner usa
un riferimento temporale deterministico per il parser dei journal e un punto
finale esplicito per l'export successivo. Il digest del documento ignora
soltanto `esportato_il`, cioè l'istante di generazione dell'export; tutti gli
altri dati sorgente, compresi i campi `creato_il`, restano confrontati.

Le cardinalità distinguono `eventi_persistenti_operativi` (consegne, jolly,
bonus, stati e relative revisioni) da `eventi_persistenti_strutturali`
(revisioni di gara, squadre e problemi). `eventi_persistenti` è la loro somma.
Quando una revisione modifica la risposta corretta di un problema, il runner
riporta separatamente `consegne_corrette_originarie` e
`consegne_corrette_proiettate`, oltre a `consegne_originarie`,
`consegne_proiettate` e `consegne_errate_originarie`. Non usa più un campo
ambiguo per il conteggio originario.

Durante una singola operazione l'exporter riutilizza i contesti strutturali e
operativi acquisiti collettivamente. Le proiezioni e i calcoli dello scoring
restano valutati per il punto richiesto, senza cache condivise fra punti
differenti.

Gli scenari `superbonus` e `contributi` sono puri dominio e non usano il database. Confrontano gli
scenari deterministici con la funzione collettiva disponibile nel sorgente
corrente e, in una copia baseline che non la contiene, con il percorso
precedente per squadra. Il risultato riporta il digest funzionale, le
cardinalità, il numero di consegne in ingresso e il numero di invocazioni del
percorso esercitato. `numero_consegne_input` descrive la cardinalità dello
scenario e non è un conteggio delle scansioni interne.

I campi `strumentazione` dei workload puri sono conteggi effettivi ottenuti da
wrapper separati dalla misura temporale; eventuali `conteggi_teorici` descrivono
invece soltanto il percorso previsto dal runner e non vanno interpretati come
invocazioni misurate.

I risultati grezzi, i log, gli stdout, i profiler dump e le copie temporanee
del sorgente devono restare in `/tmp`, in una directory distinta per
esecuzione. Il repository contiene soltanto il runner e questa documentazione;
non contiene risultati sperimentali.

Per confrontare due risultati si possono estrarre i workload con `jq` senza
modificare il repository:

```text
jq '.scenari[] | {identificatore, cardinalita, workload}' \
  /tmp/benchmark-proiezioni.json
```

## Importazione dei journal

Il runner separato `benchmarks/importazioni.py` misura importazioni complete su
un database SQLite in memoria nuovo per ogni ripetizione. Le misure temporali
non usano wrapper; una ripetizione distinta raccoglie query per famiglia,
invocazioni di `esporta_json_completo`, `_viste` e del generatore journal.
Sono supportate le modalità `legacy` ed `esteso`; il formato legacy utilizza
la stessa semantica temporale con precisione al millisecondo.

> **Esempio obsoleto:** il comando seguente fa riferimento alla fixture
> `february_9_short_run.journal`, rimossa dall'archivio corrente. Non eseguirlo
> come esempio operativo; l'aggiornamento del runner e dei suoi esempi è rinviato
> alla revisione dei benchmark.

```text
RISULTATI=$(mktemp -d /tmp/mersenne-benchmark-importazioni-XXXXXX)
PYTHONPATH=src ../.venv/bin/python -m benchmarks.importazioni \
  --tipo legacy \
  --source tests/data/2024/february_9_short_run.journal \
  --modalita-temporale storica \
  --output "$RISULTATI/importazione.json"
```

Il risultato contiene le ripetizioni individuali, statistiche reali e CPU,
digest del risultato JSON, digest del journal riesportato, numero di righe del
journal, digest della sorgente, conteggi delle query e delle scritture
intercettate e identificazione del runner e del sorgente applicativo. Nella
strumentazione delle invocazioni distingue `ricostruzione_autorevole`,
`documento_sorgente`, `documento_arricchito`, `_viste` e i generatori dei
journal. La ricostruzione autorevole è il costruttore comune e non va sommata
alle chiamate dei singoli profili come se fosse un'operazione indipendente. I risultati grezzi e le
eventuali copie delle sorgenti restano in `/tmp` e non sono raccolti da
pytest. Il campo `digest` confronta la semantica dell'importazione ignorando
soltanto `esportato_il`; `digest_completo` mantiene la stessa regola e serve a
conservare una seconda rappresentazione diagnostica. I timestamp sorgente e
il tempo del punto finale non vengono eliminati dal confronto.

Per una baseline su un commit precedente, eseguire lo stesso runner dalla
copia temporanea del sorgente applicativo e passare esplicitamente `--commit`.
Non usare checkout, stash o staging per preparare la baseline.
