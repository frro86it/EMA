# ADR 0007 — Curriculum: archivio su cartella locale, limiti di upload e consistenza tra database e filesystem

Stato: **accettata** (Fase D di EMA, 2026-11-29). Vale per EMA universitario. Non modifica le ADR 0005 e 0006.
Etichette usate: REALIZZATO, TESTATO NEL SANDBOX, TESTATO LOCALMENTE DALLO STUDENTE, PIANIFICATO, NON VERIFICATO, LIMITAZIONE ACCETTATA.

## Contesto
R6 chiede che il candidato, senza account, invii nome, cognome, email e un curriculum PDF per un annuncio; R7 chiede che l'azienda
veda le candidature dei propri annunci e scarichi i curriculum. Il curriculum è un dato personale: non deve essere pubblico, non deve
poter uscire dalla sua cartella, non deve consumare risorse senza limite. E il file e la riga SQL **non stanno nella stessa transazione**:
un `rollback` non cancella un file, un `commit` non lo crea.

## Decisioni
1. **Porta `FileStorage`** (`applications/ports.py`): `save(content, max_bytes)`, `open(key)`, `delete(key)`. Parla di flussi di byte e di chiavi
   opache generate dal server; non conosce HTTP, `UploadFile` né percorsi. Un solo adapter, `LocalFileStorage` (cartella locale, `UPLOAD_DIR`).
   Un domani un adapter per un archivio in cloud sostituirebbe questo senza toccare il Service. **Nessuna dipendenza da Azure ora.**
2. **Nome fisico generato dal server** (uuid4 esadecimale, 32 caratteri). Il nome del file scelto dal candidato **non viene nemmeno letto**:
   non entra nella firma di `submit` né di `save`, e non si conserva nel database. Il download usa un nome scelto dal server
   (`curriculum-<id candidatura>.pdf`). Una chiave che non ha esattamente la forma attesa non viene cercata (niente `..`, separatori, percorsi assoluti):
   anche con un database manomesso non si esce dalla cartella.
3. **Sicurezza sul disco**: creazione con `O_EXCL` (mai sovrascrivere), `O_NOFOLLOW` (mai seguire collegamenti simbolici), permessi 0600 sui file e
   0700 sulla cartella, in lettura solo file regolari, `fsync` prima di dichiarare il salvataggio riuscito. Nessun mount statico: i file escono solo
   dall'endpoint autenticato.
4. **Formato PDF dal contenuto**, non dal nome né da `Content-Type` (che il client sceglie): intestazione `%PDF-<cifra>.<cifra>` nei primi byte e marcatore `%%EOF`
   negli ultimi 1024. Si leggono solo quei byte (il file non si carica in memoria). **Non è un antivirus** e non garantisce che il documento sia ben formato o innocuo.
5. **Due limiti distinti**: `MAX_REQUEST_BYTES` (2,5 MiB) per l'**intera richiesta** multipart e `MAX_CV_BYTES` (2 MiB) per il **singolo curriculum**; la
   configurazione rifiuta di partire se il primo non è maggiore del secondo. Il limite della richiesta usa il meccanismo **nativo** di FastAPI/Starlette
   (`max_body_size` sulla rotta), che agisce *prima* che il parser multipart legga il corpo: con `Content-Length` troppo grande risponde 413 subito; senza
   `Content-Length` (chunked) o con uno falso conta i byte che arrivano davvero e si ferma. Il parser mette comunque su disco temporaneo ciò che riceve
   (oltre 1 MiB per file): con il limite, al massimo 2,5 MiB per richiesta, rimossi a fine richiesta. La lettura verso l'archivio è a blocchi da 64 KiB e si interrompe
   al superamento del limite del singolo file, con rimozione del file parziale.
6. **Ordine del flusso di invio** (diagramma in `ARCHITECTURE.md`): dati validi → annuncio esistente (`JobLookup.exists`) → formato PDF → salvataggio del file →
   riga SQL (la chiave esterna `applications.job_id → jobs.id` è la seconda garanzia) → commit. **Il file si salva prima della riga**: un file senza riga è un difetto di
   pulizia, una riga senza file violerebbe R6 e darebbe un download rotto.
7. **Compensazione locale**, solo dove l'esito è certo:
   | Situazione | Effetto sul file | Effetto sulla riga | Risposta |
   |---|---|---|---|
   | Dati non validi / annuncio inesistente / non PDF | nessun file creato | nessuna | 422 / 404 / 415 |
   | File oltre il limite o archivio non disponibile | nessun file residuo (rimosso dall'adapter) | nessuna | 413 / 503 |
   | Il repository fallisce **prima** del commit (inclusa la chiave esterna) | **cancellato** (nessun commit tentato: è certo che sia orfano) | rollback | 404 (annuncio sparito) o 500 |
   | `commit` fallisce, e dopo il rollback la candidatura **non risulta** | **cancellato** | assente | errore originale (500) |
   | `commit` fallisce, ma la candidatura **risulta salvata** (conferma arrivata, risposta persa) | **conservato** | presente | **201**: ritentare duplicherebbe |
   | `commit` fallisce **e la verifica successiva fallisce** (database irraggiungibile) | **conservato** | non determinabile | errore originale; chiave nel log (ERROR) |
   | `commit` fallisce **e anche il rollback fallisce** (sessione in stato incerto) | **conservato** | non determinabile (la sessione NON si interroga) | `OutcomeUncertain` (500 generico); id candidatura e chiave nel log (ERROR), senza dati personali; causa originale in `__cause__` |
   | La cancellazione compensativa fallisce | resta un file orfano | — | l'errore originale non viene nascosto; chiave nel log (ERROR) |
   | Il processo muore tra il salvataggio e il commit | file orfano | assente | — (nessuna compensazione possibile) |
   Un rollback **riuscito** non è la prova che il commit non sia avvenuto: per questo, dopo il rollback, si **verifica** con una lettura prima di cancellare. Un rollback **fallito**, invece, rende la sessione inaffidabile come testimone: non si legge e non si cancella. Nei log di questi percorsi compaiono solo i **nomi delle classi** di errore (i messaggi dei driver SQL riportano i parametri della query, cioè nome ed email del candidato).
   Regola: **non si cancella mai un file se non è certo che nessuna candidatura lo usi**. Un orfano costa spazio; un file cancellato che serve è perdita di dati.
8. **Download protetto**: token → azienda → candidatura dal repository → `job_id` **dalla candidatura memorizzata** (mai da un dato del client) → `JobLookup.belongs_to_company` →
   solo allora si apre il file. Risposta con `Content-Type: application/pdf`, `Content-Disposition: attachment`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`.
   Candidatura altrui e inesistente: stesso 404. Candidatura esistente ma file mancante: 404 «Curriculum non disponibile» (e `ERROR` nel log): mai un download riuscito.
9. **Applications non ha `public.py`**: nessun altro modulo ne consuma un contratto. Si crea quando esiste un consumatore concreto.
10. **Paginazione** dell'elenco delle candidature con la stessa politica di Jobs (`app/core/pagination.py`: limit 1..100, offset 0..10 000). Il tetto dell'offset
    **non sostituisce** il rate limiting (Fase F).

11. **Cartella radice dei curriculum** (D1, revisione della Fase D) [REALIZZATO, TESTATO NEL SANDBOX]. `O_NOFOLLOW` protegge solo l'ultimo componente del percorso (il file): non dice nulla su `UPLOAD_DIR` né sui suoi padri.
    `LocalFileStorage` verifica quindi la **radice** con `lstat` (senza seguirla) a ogni operazione e la **rifiuta** (fail-closed, `StorageUnavailable` → 503 senza percorsi nel messaggio; motivo e rimedio solo nel log) se: è un collegamento simbolico o un reparse point; non è una cartella;
    (POSIX) appartiene a un altro utente o ha permessi diversi da 0700. EMA **non modifica** mai i permessi di una cartella esistente (la crea con 0700 solo se manca) e non verifica i componenti padre (su macOS `/tmp` e `/var` sono collegamenti legittimi).
12. **Portabilità** (D1) — differenze del sistema operativo confinate in `LocalFileStorage`; `ApplicationService`, dominio e contratto `FileStorage` non cambiano. macOS/Linux: tutte le garanzie sopra. **Windows: compatibilità PROGETTUALE, NON VERIFICATA su una macchina reale**: `O_NOFOLLOW` non esiste (il file singolo non è protetto dai collegamenti simbolici),
    i bit 0700/0600 non hanno significato e **non si finge di controllarli**, le ACL non sono lette; si rifiutano la radice con reparse point e si apre sempre in binario (`O_BINARY`, senza cui i fine riga alterano i PDF). La politica è una funzione pura (`_root_problem`) provata anche con stat simulati; Windows non è dichiarato né testato né pienamente supportato.
13. **Privacy** (D3, D5). Elenco e dettaglio delle candidature rispondono `Cache-Control: no-store` (come il download); la conferma pubblica e la bacheca no. Nome, cognome ed email con caratteri di controllo (NUL, tab, a capo, DEL, separatori di riga) sono **rifiutati**, controllando il valore grezzo prima di `strip()`, che altrimenti ne toglierebbe alcuni in silenzio;
    accenti, apostrofi, trattini e alfabeti non latini restano intatti. `email-validator` non è usato nel dominio (R-01: nessuna libreria esterna); la forma dell'email resta un controllo proporzionato, non una verifica di esistenza.

## Alternative scartate
- **Curriculum come BLOB nel database**: gonfia database e backup, obbliga a caricare byte in memoria; una porta `FileStorage` isola meglio la scelta.
- **Prima la riga, poi il file**: se il file fallisce dopo il commit resta una candidatura senza curriculum, contro R6. Con file-prima il caso peggiore è un file in più.
- **Saga, Outbox, transazioni distribuite, coda di pulizia**: sproporzionati per un monolite con un solo database e una cartella; sono materia della copia sperimentale (post-consegna).
- **Mount statico o URL pubblici dei file**: accessi non autorizzati. **URL firmati**: richiedono un servizio di archiviazione con quel meccanismo (futuro adapter).
- **Middleware o classe di rotta propri per il limite**: duplicherebbero un meccanismo che la versione bloccata di FastAPI offre già e che è stato verificato (413 con Content-Length dichiarato, chunked e Content-Length falso).
- **Libreria per analizzare il PDF / antivirus**: fuori proporzione e fuori traccia; limite documentato.

## Implicazioni per una futura estrazione di Applications come microservizio (PIANIFICATO, non in EMA)
- La chiave esterna `applications.job_id → jobs.id` e la transazione unica scompaiono: `JobLookup` diventerebbe una chiamata remota o una replica locale, quindi
  *eventualmente consistente* (un annuncio potrebbe sparire dopo il controllo).
- Il «file prima, riga dopo» richiederebbe idempotenza (chiave di richiesta), un processo di pulizia dei file senza riga e, se serve atomicità tra riga ed evento, Transactional Outbox.
- `FileStorage` sostituito da un adapter su archivio di oggetti: `save`/`open`/`delete` restano; cambiano gli errori transitori e la necessità di URL firmati.
- Autorizzazione: `require_company` e il token andrebbero verificati dal servizio con chiavi pubbliche; il `company_id` resta quello del token.
Non si presume che un sistema distribuito offra le stesse garanzie ACID e di integrità referenziale del monolite.

## Limiti accettati (LIMITAZIONE ACCETTATA)
- **TOCTOU sulla radice** (D1): la radice è verificata prima di ogni operazione, ma chi potesse sostituirla esattamente tra il controllo e l'uso non è fermato (servirebbero operazioni relative a un descrittore di cartella). Per farlo servono già permessi sull'account del server: rischio accettato per l'MVP.
- Si verifica la radice, non tutti i padri. Windows non verificato (vedi punto 12).
- Interruzione brusca del processo tra salvataggio e commit: file orfano senza riga. Non c'è un processo di pulizia: va ricercato a mano confrontando la cartella con la colonna `applications.cv_key`.
- Nessuna cifratura a riposo, nessun antivirus, nessuna conservazione limitata nel tempo né cancellazione di candidature (dati personali: cancellare è una funzione fuori dalla traccia).
- Il PDF è riconosciuto da intestazione e marcatore finale: un file costruito apposta può passare il controllo.
- `Content-Length` della risposta di download = dimensione memorizzata: se il file su disco fosse stato alterato fuori dall'applicazione, il download si interromperebbe.
- Nessun rate limiting (Fase F): il tetto dell'offset e i limiti di dimensione non impediscono molte richieste valide.
- Un candidato può inviare più candidature per lo stesso annuncio (nessuna identità da proteggere: nessun account). La traccia non chiede l'unicità.

## Aggiornamento dopo la revisione della Fase D (2026-11-29)
Aggiunti in modo additivo (nessuna decisione precedente riaperta): punti 11-13 sopra (D1, D2, D3, D5), la riga della tabella per il rollback fallito e due limiti. Rinviati alla Fase F: D4 (validazione strutturale del PDF), D6 (chiusura dello stream in caso di disconnessione anticipata), D7 (classificazione dei risultati del mutation runner), D8 (Content-Length non veritiero: distinguere i controlli del parser HTTP di Uvicorn da quelli di FastAPI).
