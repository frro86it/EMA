# Architettura (stato attuale)

Backend FastAPI per la "Bacheca annunci" (progetto **EMA**): monolite modulare con architettura esagonale (Ports & Adapters).
Regole obbligatorie: `ARCHITECTURE_RULES.md`. Piano: `ROADMAP.md`. Decisioni: `docs/adr/` (ADR 0006 per la strategia EMA).
**EMA e TicketCloud sono progetti indipendenti** (ADR 0006): qui si descrive solo EMA. L'ADR 0005 v2 (IAM/RBAC/Entra) è una
proposta per TicketCloud, non approvata né realizzata in EMA.

## Moduli
| Modulo | Stato | Contenuto |
|---|---|---|
| `auth` | **realizzato** (R1-R3) | registrazione azienda, login, refresh con rotazione, logout, `/me`; interfaccia pubblica `public.py` + `guards.py` |
| `jobs` | **realizzato** (Fase C, R4-R5) | pubblicazione autenticata, bacheca e dettaglio pubblici con nome azienda, elenco privato; contratto pubblico `JobLookup`; router costruito da una factory |
| `applications` | **realizzato** (Fase D, R6-R7) | invio pubblico di una candidatura con curriculum PDF, elenco/dettaglio/download riservati all'azienda proprietaria dell'annuncio; porta `FileStorage` con adapter su cartella locale; usa `JobLookup` di jobs e `require_company` di auth |

Nulla di ciò che compare sotto la voce "Pianificato" esiste nel codice. Il collegamento tra i moduli sta in `app/composition.py` (`build_api_router()`).
Legenda delle etichette in questi documenti: **REALIZZATO** (c'è nel codice), **TESTATO NEL SANDBOX** (provato nell'ambiente di sviluppo Linux, Python 3.13),
**TESTATO LOCALMENTE DALLO STUDENTE** (provato dallo studente sul proprio Mac), **PIANIFICATO**, **NON VERIFICATO**, **LIMITAZIONE ACCETTATA**.


## Diagrammi (Fase D)

### 1. Architettura complessiva del monolite
```
                   Flutter (iPhone)  /  Swagger UI  /  test live
                                   |  HTTP (JSON, multipart/form-data)
                                   v
   +---------------------------- FastAPI  (app/main.py) ---------------------------+
   |  /api  ->  build_api_router()   [app/composition.py: unico punto di collegamento] |
   |                                                                                  |
   |   +----------+        +-------------+        +-------------------+              |
   |   |   auth   |<-------|    jobs     |<-------|   applications    |              |
   |   | R1-R3    |        |  R4-R5      |        |   R6-R7           |              |
   |   +----+-----+        +------+------+        +---------+---------+              |
   |        |                     |                         |                        |
   |   router -> service -> repository(Protocol)  <- adapter SQL    (stesso schema   |
   |                         porte (hasher, token, FileStorage)  <- adapter           per i 3)|
   +--------+---------------------+-------------------------+-------------------------+
            |                     |                         |
            v                     v                         v
        SQLite  (UN database condiviso: tabelle companies, refresh_tokens, jobs, applications)
                                                            |
                                                 cartella dei curriculum (UPLOAD_DIR, 0700, NON pubblica)
   core: configurazione, connessione al database, orologio, politica di paginazione (nessuna dipendenza dai moduli)
```

### 2. Dipendenze tra Auth, Jobs e Applications (grafo aciclico, verificato da test)
```
   applications ------> jobs        usa  jobs.public.JobLookup            (exists, belongs_to_company)
        |                 |
        |                 +------> auth   usa  auth.public.CompanyLookup, auth.guards.require_company
        +----------------------> auth   usa  auth.guards.require_company, auth.public.AuthenticatedCompany
   auth non dipende da nessuno.   Nessuna freccia in senso contrario (ARCH-27, regola R-09).
   Verso gli altri moduli escono SOLO public.py (contratti puri) e guards.py (guardie HTTP): mai service, repository, righe SQL.
```

### 3. Composition Root
```
 app/main.py  --> include_router( build_api_router() )
 app/composition.py :
     build_api_router(max_request_bytes=None)
         +-- auth_router
         +-- jobs.router.build_router( jobs.deps.make_get_job_service( auth.deps.get_company_lookup ) )
         +-- applications.router.build_router( applications.deps.make_get_application_service( jobs.deps.get_job_lookup ),
                                               max_request_bytes = settings.max_request_bytes )
 Ogni deps.py costruisce le implementazioni concrete (SQL, Argon2, JWT, LocalFileStorage, orologio) e le inietta nel service
 (Constructor Injection). Tutti i provider dipendono da get_session: UNA sessione per richiesta, condivisa da repository,
 lookup e Unit of Work (tests/test_request_session.py). Nessun dependency_overrides in produzione.
```

### 4. Struttura relazionale del database
```
 companies (id PK, name, email UNIQUE, password_hash, created_at)          <- possiede: auth
     |  1:N   jobs.company_id  -> companies.id        (FK, senza cascata)
     v
 jobs (id PK, company_id FK, title, description, created_at)              <- possiede: jobs
     |  1:N   applications.job_id -> jobs.id          (FK, senza cascata)
     v
 applications (id PK, job_id FK, first_name, last_name, email,
               cv_key UNIQUE, cv_size, created_at)                          <- possiede: applications
 refresh_tokens (jti PK, company_id [solo id, NESSUNA FK], expires_at, revoked_at, created_at)   <- possiede: auth
 Il file del curriculum NON è nel database: sta in UPLOAD_DIR con nome = cv_key (32 caratteri esadecimali).
 Le FK sono attive perché ogni connessione SQLite esegue PRAGMA foreign_keys=ON (app/core/db.py).
 Verifica manuale:  PRAGMA foreign_key_list(jobs);  PRAGMA foreign_key_list(applications);  PRAGMA foreign_key_check;
```

### 5. Flusso di invio della candidatura (POST /api/jobs/{id}/applications, pubblico)
```
 client --multipart--> [limite dell'intera richiesta: max_body_size -> 413 prima di leggere il corpo]
   router: campi Form + file (nome e tipo dichiarati NON letti) ........ mancanti -> 422
   service.submit:
     1. clean_applicant(nome, cognome, email) ........................... non validi      -> 422   (nessun file toccato)
     2. JobLookup.exists(job_id) ........................................ inesistente     -> 404   (nessun file toccato)
     3. intestazione + marcatore finale del PDF (solo pochi byte) ....... non PDF         -> 415   (nessun file toccato)
     4. FileStorage.save(file, MAX_CV_BYTES): chiave nuova, a blocchi .... oltre il limite  -> 413   (nessun file residuo)
                                                                          archivio guasto -> 503   (nessun file residuo)
     5. repository.add(Application)  (FK job_id)  +  uow.commit() ....... errore: vedi diagramma 7
   <-- 201 {id, job_id, created_at}      (nessun dato personale nella conferma)
```

### 6. Flusso di download autorizzato (GET /api/company/applications/{id}/cv)
```
 token --> require_company (401 se mancante/alterato/scaduto/refresh) --> AuthenticatedCompany(company_id)
   service.open_cv(company_id, application_id):
     a. applications.get_by_id(application_id) ........ assente  -> 404 "Candidatura non trovata"
     b. job_id = application.job_id   (dal DATABASE, mai dal client)
     c. JobLookup.belongs_to_company(job_id, company_id) . di un'altra azienda -> 404 identico ad (a)
     d. solo ora: FileStorage.open(application.cv_key) ... file mancante -> 404 "Curriculum non disponibile" (+ ERROR nel log)
                                                          archivio guasto -> 503
   <-- 200 application/pdf  Content-Disposition: attachment  Cache-Control: no-store  X-Content-Type-Options: nosniff
```

### 7. Gestione degli errori tra database e filesystem (ADR 0007)
```
   save(file) OK ──► repository.add ──► commit ──► 201
        │                │ errore         │ errore
        │                v                v
        │         rollback + DELETE   rollback, poi VERIFICA: la candidatura esiste?
        │         (certo: nessun commit)     ├─ sì  -> file CONSERVATO, 201 (avviso nel log)
        │                                    ├─ no  -> DELETE del file, errore originale
        │                                    └─ verifica impossibile -> file CONSERVATO, errore, chiave nel log (ERROR)
        └── DELETE fallisce -> file orfano, errore originale non nascosto, chiave nel log (ERROR)
   Processo interrotto tra save e commit -> file orfano (LIMITAZIONE ACCETTATA, nessuna compensazione).

   Variante D2 (revisione della Fase D): commit fallito E rollback fallito
        commit ERRORE ──► rollback ERRORE ──► sessione incerta: NON si interroga, il file NON si cancella,
                                              OutcomeUncertain (500), id e chiave nel log (solo nomi delle classi, mai dati personali)
```

## Mappa del modulo auth
```
HTTP -> router.py -> (deps.py: guardia JWT, composition root) -> service.py
                                                                    |
                          dominio (domain.py)      contratti: repository.py, ports.py (+ Clock da core)
                                                                    ^
                      adapter SQL (sql_repository.py)   adapter sicurezza (argon2_password_hasher.py,
                                                        jwt_token_provider.py)   + SystemClock (core/clock.py)

Interfaccia pubblica verso gli altri moduli:
  public.py  : contratti puri (oggi `AuthenticatedCompany(company_id)`), nessun import dal resto di auth
  guards.py  : `require_company` (guardia HTTP), riusa `get_current_company` di deps.py senza duplicarlo
```
- Il service dipende solo da contratti e dominio.
- `deps.py` costruisce le implementazioni concrete e le inietta.
- `app/core` contiene solo ciò che è davvero condiviso: configurazione, connessione al database (`db.py`, SQLite e PostgreSQL), orologio (`Clock`, `SystemClock`).

## Comunicazione tra moduli
- Un modulo importa di un altro solo i contratti pubblici (`public.py`) e, dai propri router/deps, le guardie (`guards.py`). Non importa service, repository, adapter SQL, righe SQL, `deps.py`, né il package root altrui.
- `Company` (con email e `password_hash`) resta un'entità privata di auth. Verso gli altri moduli esce solo `AuthenticatedCompany(company_id: str)`, immutabile.
- Autenticazione e autorizzazione sono distinte: `require_company` stabilisce CHI è l'azienda; il modulo che possiede una risorsa decide se può operarci (risorse private altrui: 404). Il `company_id` viene sempre dal token verificato, mai dal client.
- Direzione delle dipendenze consentita: `applications -> jobs`, `applications -> auth`, `jobs -> auth`. Nessun ciclo.
- I confini sono verificati dagli architecture test (R-01..R-17); Python non li impone, e lo scanner statico ha dei limiti (vedi `ARCHITECTURE_RULES.md`, "Limiti dello scanner").

### Realizzato nella Fase C
- `auth/public.py`: `CompanyInfo(company_id, name)` e `CompanyLookup.find_by_ids(set) -> dict`, adapter `SQLCompanyLookup` (una query, solo id e nome). Jobs li usa per il nome dell'azienda, **obbligatorio** in elenco, dettaglio e creazione; se per un annuncio l'azienda non si trova è un'incoerenza (500 generico, dettaglio solo nel log), mai un nome inventato. Nelle risposte pubbliche l'id dell'azienda non compare.
- `jobs/public.py`: `JobLookup` (`exists`, `belongs_to_company`) con adapter `SQLJobLookup` (una query su id annuncio E id azienda). Dalla Fase D lo usa Applications.
- Wiring esplicito senza `dependency_overrides` in produzione: `jobs.deps.make_get_job_service(get_company_lookup)` riceve il provider scelto da `app/composition.py`; `jobs.router.build_router(get_service)` è una router factory; `build_api_router()` crea un router nuovo a ogni chiamata. Provider request-scoped: la stessa sessione per repository, lookup e UnitOfWork della richiesta.
- Chiave esterna `jobs.company_id -> companies.id` (senza cascata) e `PRAGMA foreign_keys=ON` su ogni connessione SQLite (`app/core/db.py`). Il database di un'installazione precedente riceve la tabella `jobs` all'avvio (`create_all`), senza migrazioni. L'accoppiamento di schema tra moduli è un compromesso accettato per EMA (ADR 0006 §6).
- Paginazione di bacheca e `/jobs/mine`: `limit` 1..100 (default 50), `offset` >= 0, ordine dal più recente con spareggio stabile per id.
- Inventario delle rotte (`tests/test_route_inventory.py`): ogni endpoint è elencato e classificato; le rotte riservate dipendono dalla guardia e rispondono 401 senza token.

### Realizzato nella Fase D (correzioni C1-C4 e Applications)
- **C1**: `JobIn` rifiuta i campi estranei (`extra="forbid"`): 422 se il body contiene `company_id`, `company_name`, ecc.; il proprietario viene solo dalla guardia.
- **C2**: `app/core/pagination.py` è la politica unica di Jobs e Applications: `limit` 1..100 (default 50), `offset` 0..10 000. Il tetto dell'offset evita valori patologici (es. interi oltre i 64 bit) e **non sostituisce il rate limiting** (Fase F).
- **C3**: l'inventario delle rotte prova, per ogni rotta riservata, il rifiuto di: nessun token, token spazzatura/alterato, **refresh token vero usato come access**, **access token scaduto**.
- **C4**: `tests/test_request_session.py` prova sul wiring di produzione (nessun override dei provider) che repository, lookup e Unit of Work della stessa richiesta ricevano la stessa sessione, che richieste diverse ne abbiano di diverse, che la sessione si chiuda anche con un'eccezione e che i lookup non facciano commit.
- **Applications**: dominio (`Application`, `clean_applicant`, `looks_like_pdf`), `ApplicationRepository` + SQL, `ApplicationService`, porta `FileStorage` con `LocalFileStorage`, router con `max_body_size`, download autenticato. Decisioni e compromessi: **ADR 0007**. Nessun `public.py`: nessun consumatore.
- Wildcard (`from x import *`) vietati nei contratti pubblici (R-14).

### Consolidamento della Fase D (revisione indipendente: D1, D2, D3, D5)
- **D1** [REALIZZATO, TESTATO NEL SANDBOX]: la cartella radice dei curriculum è verificata a ogni operazione e rifiutata (fail-closed) se è un collegamento simbolico o un reparse point, non è una cartella, è di un altro utente o (POSIX) non rispetta la politica sui permessi: il proprietario deve avere rwx (lettura, scrittura, attraversamento) e gruppo e altri nessun accesso, cioè in pratica esattamente 0700. Nessuna modifica automatica dei permessi. Vedi ADR 0007, punti 11-12.
- **D2** [REALIZZATO, TESTATO NEL SANDBOX]: commit e rollback entrambi falliti = esito indeterminato (`OutcomeUncertain`): nessuna lettura sulla sessione compromessa, file conservato, nessun successo dichiarato, causa originale in `__cause__`, log senza dati personali.
- **D3** [REALIZZATO, TESTATO NEL SANDBOX]: `Cache-Control: no-store` su elenco e dettaglio delle candidature (dati personali).
- **D5** [REALIZZATO, TESTATO NEL SANDBOX]: caratteri di controllo (NUL compreso) rifiutati in nome, cognome ed email sul valore grezzo; nomi internazionali intatti.
- **Rinviati alla Fase F** [PIANIFICATO]: verifica mirata della riservatezza dei log nei percorsi di errore SQL diversi da `OutcomeUncertain` (dove si usa `exc_info=True` o si propagano le eccezioni originali); D4 validazione strutturale del PDF; D6 chiusura dello stream con disconnessione anticipata; D7 mutation runner (classificazione dei fallimenti, timeout, mutazioni equivalenti); D8 `Content-Length` non veritiero (parser HTTP di Uvicorn contro livello ASGI/FastAPI).

### Portabilità del filesystem (LocalFileStorage)
Le differenze tra sistemi operativi stanno **solo** nell'adapter `LocalFileStorage`; `ApplicationService`, dominio e contratto `FileStorage` sono identici ovunque.
| | macOS | Linux | Windows |
|---|---|---|---|
| Funzionamento previsto | sì | sì | sì, con garanzie ridotte |
| Funzionamento verificato | versione consolidata (D1-D5): studente, Python 3.14.6 (test automatici, prove manuali da iPhone, rifiuto 503 con cartella 0755, download) | sandbox, Python 3.13 (1110 offline, 60 live) | **NON VERIFICATO** (solo la politica della radice, come funzione pura con stat simulati) |
| Garanzie di sicurezza | radice non collegamento, proprietario corretto, permessi 0700 (proprietario rwx, gruppo e altri nessun accesso), `O_EXCL`, `O_NOFOLLOW`, file 0600 | come macOS | nessun controllo di permessi POSIX né ACL; radice con reparse point rifiutata; `O_NOFOLLOW` assente; `O_BINARY` attivo |
| Limiti | TOCTOU sulla radice; padri non controllati | come macOS | file singolo non protetto dai collegamenti simbolici; ACL non lette; non dichiarato supportato |

### Pianificato (NON ancora implementato)
- Frontend Flutter e verifica da iPhone reale (procedura in `docs/RAGGIUNGIBILITA_IPHONE.md`).
- Rate limiting e consolidamento della sicurezza (incluso `_timestamp()` nel validatore JWT, vedi `ROADMAP.md`).

## Cosa è già vero (verificato da test)
- Transazioni: repository con `flush`, `UnitOfWork` con `commit/rollback`, chiamato dal service.
- Sicurezza: password Argon2, JWT access (1 h) e refresh (7 gg) con rotazione atomica (`revoke_if_active`), riuso del refresh = revoca di tutte le sessioni, logout idempotente, nessuna enumerazione degli account tramite il login (stesso messaggio e tempo simile).
- Configurazione: `AUTH_MODE` obbligatorio (`local`; `oidc` non disponibile e senza fallback); in `local` il `JWT_SECRET` (min. 32 caratteri) è obbligatorio e `.env.example` lo lascia vuoto di proposito.
- Il service riceve per costruttore repository, `PasswordHasher`, `TokenIssuer`, `RefreshTokenReader` e `Clock` (la guardia HTTP riceve solo `AccessTokenValidator`): non importa `jwt`, `pwdlib`, `settings` né SQL.
- `require_company` risponde come `/auth/me` a ogni credenziale sbagliata (provato con token veri) e il codice della rotta protetta non gira se l'autenticazione fallisce.
- Test a livelli (vedi `tests/README.md`) e architecture test automatici (R-01..R-17) validi per ogni modulo, più il grafo reale dei moduli (ARCH-27/28/29).
- Curriculum: nome fisico generato dal server, nessun percorso dal client, nessun URL statico, limiti di dimensione (file e richiesta), formato PDF dal contenuto, accesso solo autenticato e autorizzato, nessun file residuo dopo un rifiuto, compensazione tra database e filesystem (ADR 0007).

## Claim `tenant_id` dell'access token
L'access token contiene `tenant_id`, oggi uguale al `company_id`. Nessun componente lo legge né lo valida: resta invariato e la sua eventuale revisione è rinviata a TicketCloud.

## Limiti accettati (documentati; non adatti alla produzione)
- `Company` è direttamente l'account autenticato: nessuna Identity separata, nessun IAM, nessun RBAC, un solo utente per azienda, nessun Identity Provider esterno.
- L'access token già emesso resta valido fino alla scadenza (max 1 h) anche dopo il logout: lo scenario S3 della traccia ("l'area riservata non è più accessibile") è garantito dal client che cancella i token; il server revoca il refresh token.
- Il 409 della registrazione rivela che un'email è registrata (enumerazione degli account possibile da lì).
- HTTP in chiaro, solo in rete locale didattica e con dati fittizi.
- Nessuna migrazione automatica: le tabelle si creano con `create_all` all'avvio; ricreare il database di sviluppo è possibile solo previa approvazione e senza dati da preservare.
- Rate limiting non ancora presente (Fase F).
- Il nome dell'azienda mostrato negli annunci è dichiarato in registrazione e **non verificato**: non è un'identità aziendale verificata; due aziende possono avere lo stesso nome.
- Annunci non modificabili né cancellabili (fuori dalla traccia): un annuncio pubblicato resta in bacheca. Idem le candidature.
- Cartella dei curriculum: una cartella esistente con permessi troppo larghi, di altro utente o collegamento simbolico viene RIFIUTATA (503), non corretta; sostituzione concorrente della radice (TOCTOU) e padri non controllati: LIMITAZIONE ACCETTATA.
- Curriculum: un file può restare orfano se il processo si interrompe tra il salvataggio e il commit; nessuna cifratura a riposo, nessun antivirus (la verifica del PDF è proporzionata, non una scansione); nessuna scadenza dei dati personali dei candidati. Dettagli in ADR 0007.

## Stato di verifica
- **TESTATO NEL SANDBOX** (Python 3.13, Linux), versione consolidata: 1110 test offline con `-W error` (anche da estrazione pulita dello ZIP) e 60 test live contro Uvicorn con dati temporanei; 34 nuove mutation check (in tutto 147, tutte catturate: 113 storiche + 34 nuove; vedi `docs/mutation_checks.md`).
- **TESTATO LOCALMENTE DALLO STUDENTE** (Mac, Python 3.14.6), sulla versione **consolidata** (`ema_fase_d_final`): test automatici offline e live tutti superati; registrazione e login di un'azienda fittizia; pubblicazione di un annuncio; invio di un PDF da Safari su iPhone con risposta 201; curriculum salvato con nome generato dal server, permessi 0600 e dimensione 185520 byte; cartella dei curriculum creata dal server con permessi 0700; rifiuto di una cartella preesistente con permessi 0755 con risposta 503, senza modifica dei permessi e senza scrittura del file; download autorizzato con risposta 200 e intestazioni del download verificate.
- **TESTATO LOCALMENTE DALLO STUDENTE sulla versione PRECEDENTE** (baseline `ema_fase_d`): Foreign Key SQLite corrette (`PRAGMA foreign_key_list` su `jobs` e `applications`) e `PRAGMA foreign_key_check` senza violazioni (verifica manuale non ripetuta sulla versione consolidata; i test automatici sulle FK, invece, sì).
- **REVISIONE INDIPENDENTE** della versione consolidata: esito positivo (D1, D2, D3, D5, D9 approvate). Il revisore ha estratto e letto il codice, compilato i sorgenti, eseguito lo scanner architetturale (0 violazioni) e verificato a mano alcuni comportamenti di `LocalFileStorage` e della validazione; **non ha potuto eseguire l'intera suite** (SQLModel assente nel suo ambiente): i risultati delle suite complete sono quelli del sandbox e quelli del Mac.
- **BASELINE**: la versione consolidata della Fase D è **approvata come baseline stabile del backend EMA** e non si modifica ulteriormente il codice di produzione prima della Fase E.
- **NON VERIFICATO**: app Flutter; App Transport Security (ATS) e HTTP in chiaro dall'app; PostgreSQL; Windows; i rifiuti 415 e 413 provati a mano dall'iPhone (solo test automatici); il rifiuto del download con cartella non sicura in prova manuale (solo test automatici, LFS-18). La raggiungibilità da Safari non è il funzionamento dell'app Flutter.
- **LIMITAZIONE ACCETTATA** (oltre a quanto sopra): asimmetria nella validazione delle email (l'azienda con `EmailStr`/`email-validator` al confine HTTP, il candidato con un controllo di forma nel dominio, dove R-01 vieta librerie esterne): accettata per la baseline, non si introduce un'interfaccia `EmailValidator` né si uniforma adesso.
- **PIANIFICATO (Fase F)**: rate limiting, `_timestamp()` con NaN/Infinity, D4, D6, D7, D8, **verifica mirata della riservatezza dei log nei percorsi di errore SQL diversi da `OutcomeUncertain` (punti con `exc_info=True` o che propagano le eccezioni originali)**, uniformazione facoltativa della validazione delle email, prove end-to-end con Flutter, revisione finale della sicurezza.
