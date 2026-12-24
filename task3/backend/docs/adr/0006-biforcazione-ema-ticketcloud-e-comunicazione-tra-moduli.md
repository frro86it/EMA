# ADR 0006 - Biforcazione EMA / TicketCloud e comunicazione tra moduli tramite contratti pubblici

**Stato:** accettata (2026-11-29). Le parti marcate **[REALIZZATO]** esistono nel codice e sono verificate da test; quelle
marcate **[PIANIFICATO]** sono decise ma NON ancora implementate (Fasi C e D di `ROADMAP.md`): non vanno lette come
funzionalità presenti.
**Sostituisce / precisa:** ADR 0005 v2 (resta intatta, ora classificata come proposta per TicketCloud); la sezione 6 di
`ARCHITECTURE_RULES.md` (porta `JobCatalog` sostituita da `JobLookup`).

## Contesto
Dopo il refactoring S2 di Authentication, l'ADR 0005 v2 proponeva di separare Authentication e IAM (Identity, Membership,
RBAC multi-tenant, Entra). Quel modello serve a TicketCloud, ma la traccia universitaria di EMA (bacheca di annunci:
registrazione, login, logout di un'azienda; annunci; candidature con CV) non lo richiede. Servono inoltre regole per far
usare ad `jobs` e `applications` le funzioni di `auth` e di `jobs` senza dipendere dalle loro implementazioni interne.

## Decisioni

### 1. Biforcazione [REALIZZATO come decisione; il tag Git spetta allo studente]
EMA e TicketCloud sono progetti indipendenti. TicketCloud parte da una copia della base S2 (`foundation-s2`) e valuta
S3-S6 separatamente. Nessuna libreria condivisa obbligatoria tra i due.

### 2. EMA non implementa IAM, RBAC, Identity, Membership, Entra [REALIZZATO come perimetro]
`Company` resta l'account aziendale (email e `password_hash` incluse). Motivi: la traccia richiede una sola azienda
per account, nessun ruolo, nessun provider esterno; il costo (7 tabelle, regole anti-escalation, `CompanyContext`) non
è proporzionato a un MVP universitario e ritarderebbe R4-R7. Sono consentiti correzioni di bug, miglioramenti di
sicurezza, rate limiting e le modifiche minime per i contratti pubblici.

### 3. Comunicazione tra moduli: due tipi di interfaccia pubblica [REALIZZATO per Auth]
- `public.py` (o `contracts.py`): **contratti applicativi puri** (Protocol, DTO immutabili). Solo libreria standard e
  `public` di altri moduli; **nessun import dal proprio modulo, nemmeno `domain` o `ports`** (R-14): i DTO si definiscono
  nel contratto, così un'entità privata non può essere riesportata. `Company` resta privata; `AuthenticatedCompany`
  (`company_id: str`, `frozen`) è il contratto pubblico minimo.
- `guards.py`: **guardie HTTP pubbliche** (adapter HTTP sottile, R-15). Può usare FastAPI, il `public` e il `deps` del
  proprio modulo. Le importano solo `router.py` e `deps.py` (propri o di altri moduli). `require_company` riusa
  `get_current_company` senza duplicarlo e restituisce `AuthenticatedCompany`.
- Un modulo non importa `service`, `repository`, `sql_*`, `deps` (salvo `guards`), `domain`, né il package root di un
  altro modulo (R-08 esteso); l'`__init__.py` non riesporta file privati (R-17).
- Autenticazione e autorizzazione restano distinte: la guardia dice CHI è l'azienda; il modulo proprietario della risorsa
  decide se può operare su di essa. Il `company_id` viene sempre dal contesto autenticato, mai dal client.

### 4. Dependency Injection e Composition Root [PIANIFICATO per jobs/applications; regole REALIZZATE]
- Constructor Injection nei service; provider request-scoped (`Depends(get_session)` condivisa nella stessa richiesta,
  verificato su un prototipo fuori dal repository e da riverificare sull'implementazione).
- Un modulo che consuma un contratto di un altro riceve il provider da una **factory** (`make_get_*_service(provider)`)
  e, se serve, da una **router factory** (`build_router(get_service)`); la composition root (`app/composition.py`,
  `build_api_router()`) collega le implementazioni concrete. Auth usa il router tradizionale.
- `dependency_overrides` si usa **nei test**, non per il wiring di produzione. Nessun framework di DI, nessun service
  locator, nessun singleton che tenga sessioni aperte.
- Lista chiusa di eccezioni per la composition root (R-16): `composition.py` importa solo `deps` e `router` dei moduli;
  `main.py` solo `router` e `sql_models`; nessun altro file di `app/` importa file dei moduli; i moduli non importano
  `composition` né `main`. Allargare la lista richiede di cambiare il test ARCH-23 con una motivazione.

### 5. Contratti tra moduli decisi [PIANIFICATO, Fasi C e D]
- `jobs/public.py`: `JobLookup` (`exists`, `belongs_to_company`), usato da Applications; sostituisce `JobCatalog`.
  Implementazione SQL con query parametrizzata su `job_id` E `company_id`.
- `auth/public.py`: `CompanyInfo(company_id, name)` e `CompanyLookup.find_by_ids(set) -> dict`, usato da Jobs per il
  nome azienda (obbligatorio in elenco, dettaglio e candidatura). Un solo metodo: copre dettaglio ed elenco senza N+1.
  Insieme vuoto -> dizionario vuoto; id inesistenti assenti dal risultato; nessun commit. Il nome è dichiarato in
  registrazione e **non verificato**: non va presentato come identità aziendale verificata.
- Nessun contratto espone password_hash, email di login, credenziali, token o entità SQL.

### 6. Integrità referenziale e proprietà dei dati [PIANIFICATO, Fasi C e D]
EMA è un monolite con un database condiviso: `jobs.company_id -> companies.id` e `applications.job_id -> jobs.id` sono
Foreign Key del DBMS, con `PRAGMA foreign_keys=ON` su ogni connessione SQLite (da provare con test: riferimenti
inesistenti rifiutati), senza cancellazioni a cascata tra moduli. L'accoppiamento a livello di schema è un compromesso
**accettato per EMA**; non porta import di entità o repository altrui: ogni modulo resta proprietario delle proprie
tabelle e le altre vi accedono solo tramite i contratti pubblici. Un'inconsistenza imprevista (annuncio senza azienda)
produce 500 generico con log interno, senza inventare un nome né esporre dettagli. TicketCloud rivedrà il tema con
database indipendenti.

### 7. Claim `tenant_id` [REALIZZATO come documentazione]
L'access token contiene `tenant_id` uguale a `company_id`. Nessun componente lo legge né lo valida; resta invariato.
Eventuale revisione: TicketCloud.

### 8. Limiti dello scanner AST [REALIZZATO]
Vedi `ARCHITECTURE_RULES.md` ("Limiti dello scanner"). Controlla import statici e confini; non è un sistema di sicurezza.

## Conseguenze e compromessi
- Più file piccoli per modulo (`public.py`, `guards.py`) e un po' di duplicazione voluta tra `Company` e
  `AuthenticatedCompany`: due classi con motivi diversi di cambiare.
- I confini sono controllati da test architetturali, non dal linguaggio: Python non li impone.
- Compromessi di sicurezza accettati per l'MVP didattico: access token validi fino alla scadenza anche dopo il logout;
  il 409 della registrazione rivela che un'email è registrata; HTTP in chiaro solo in rete locale con dati fittizi;
  nessuna migrazione automatica (`create_all`); nome azienda non verificato; nessun rate limiting finché non arriva
  la Fase F. Nessuno di questi è una caratteristica adatta alla produzione.
- Per lo scenario S3 della traccia ("l'area riservata non è più accessibile dopo il logout") il server revoca il refresh
  token, ma l'access token già emesso resta valido fino a un'ora: il ritorno alla schermata pubblica e la
  cancellazione dei token sono garantiti dal client.

## Stato di attuazione (aggiunta dopo la Fase C, 2026-11-29)
Il testo sopra non è stato riscritto: le etichette [PIANIFICATO] erano corrette al momento della decisione. Dopo la Fase C:
- **§4 Wiring**: realizzato per `jobs` (factory `make_get_job_service`, router factory `build_router`, `build_api_router()` in `app/composition.py`, provider request-scoped verificato su implementazione reale e da `tests/test_composition.py`). Resta pianificato per `applications`.
- **§5 Contratti**: `CompanyInfo`/`CompanyLookup.find_by_ids` e `JobLookup` realizzati con adapter SQL e contract test su finto e SQL. `JobLookup` non ha ancora consumatori (Applications, Fase D).
- **§6 Integrità referenziale**: realizzata `jobs.company_id -> companies.id` con `PRAGMA foreign_keys=ON` su ogni connessione SQLite (test DB-05..08, JAP-17); un'incoerenza imprevista dà 500 generico con log interno (JRT-12, JAP-16). Resta pianificata `applications.job_id -> jobs.id`.
- **Correzioni dalla revisione indipendente (B6)**: R-14 e R-15 sono liste chiuse; vedi `ARCHITECTURE_RULES.md`.
- **Scoperta durante l'implementazione**: dalla versione 0.164 FastAPI racchiude i router inclusi in oggetti interni; l'inventario delle rotte usa quindi lo schema OpenAPI (API pubblica) e un controllo che nessuna rotta sia nascosta con `include_in_schema=False`.

## Stato di attuazione (aggiunta dopo la Fase D, 2026-11-29)
Ancora nessuna riscrittura del testo originale. Dopo la Fase D:
- **§4 Wiring**: realizzato anche per `applications` (`make_get_application_service(get_job_lookup)`, `build_router(get_service, max_request_bytes)`); `build_api_router()` collega tre moduli. Provider request-scoped verificato anche per l'invio e la lettura delle candidature (`tests/test_request_session.py`, SES-08/09).
- **§5 Contratti**: `JobLookup` ha ora un consumatore (Applications: `exists` all'invio, `belongs_to_company` in elenco, dettaglio e download). Applications non ha un `public.py`: nessun consumatore.
- **§6 Integrità referenziale**: realizzata anche `applications.job_id -> jobs.id` (senza cascata); la chiave del curriculum è univoca. `PRAGMA foreign_key_list(applications)` e `PRAGMA foreign_key_check` sono usati dai test (ASQ-01, ASQ-04) e consigliati in `README.md`. `create_all` non aggiunge vincoli a tabelle già esistenti: per un database creato prima della Fase D la tabella `applications` viene creata nuova (con il vincolo); non serve cancellare nulla.
- Gestione dei curriculum e consistenza tra database e filesystem: **ADR 0007**.
- Grafo dei moduli verificato da `tests/test_architecture.py::test_the_real_module_graph_is_the_expected_acyclic_one`: auth da nessuno; jobs da auth; applications da auth e jobs.
