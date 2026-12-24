# Regole architetturali (contratto del progetto)

Valgono per ogni modulo, presente e futuro. Chi scrive codice (persone o assistenti AI) le rispetta.
Le regole **R-xx** marcate con (test) sono verificate automaticamente da `tests/test_architecture.py`:
se le violi, i test falliscono e dicono quale file importa cosa.

## 1. Direzione delle dipendenze
```
router  ->  service  ->  contratti (repository.py, ports.py)  <-  adapter (sql_*, jwt, argon2...)
                |
             domain
```
Le frecce vanno sempre verso l'interno. Il dominio non conosce nessuno; i contratti conoscono solo il dominio;
il service conosce dominio e contratti; gli adapter implementano i contratti; solo `deps.py` li sceglie.
Tra moduli si passa solo da `public.py`/`contracts.py` (contratti puri) e `guards.py` (guardie HTTP): sezione 6.

## 2. Responsabilità dei livelli (per ogni modulo `app/modules/<nome>/`)
| File | Responsabilità | Non deve |
|---|---|---|
| `domain.py` | Entità, regole di business, errori di business | importare qualcosa che non sia la libreria standard |
| `repository.py` | Contratti di persistenza (`Protocol`) | importare SQL o FastAPI |
| `ports.py` | Contratti verso capacità esterne: hash, token, orologio, storage... (`Protocol`) | importare librerie concrete |
| `service.py` | Casi d'uso: orchestra dominio e contratti, chiude la transazione | importare SQL, FastAPI, `jwt`, `settings`, adapter, guardie |
| `schemas.py` | DTO HTTP (forma dei JSON) | contenere logica di business |
| `router.py` | HTTP: status code, DTO <-> dominio, errori di dominio -> HTTP | toccare persistenza o adapter |
| `deps.py` | **Composition root del modulo**: costruisce service e adapter, guardie interne degli endpoint | contenere logica di business |
| `public.py` / `contracts.py` | **Contratti applicativi pubblici** del modulo: `Protocol` e DTO immutabili che gli altri moduli possono importare | importare altro che la libreria standard e il `public` di altri moduli (R-14, lista chiusa) |
| `guards.py` | **Guardie HTTP pubbliche**: dipendenze FastAPI che gli altri moduli usano nei router (es. `require_company`); riusano la logica di `deps.py` | contenere logica di autenticazione propria; importare service, domain, repository, ports, adapter, SQL, JWT |
| `sql_models.py`, `sql_repository.py` | Righe SQL, query, mapper entità <-> riga | fare commit; uscire dal livello SQL |
| adapter (`*_provider.py`, `*_hasher.py`...) | Realizzano una porta con una tecnologia concreta | importare `settings`: i valori arrivano dal costruttore |
| `__init__.py` | Marca il package | riesportare file privati del modulo |

## 3. Regole (test = verificata da `tests/test_architecture.py`)
Valgono per ogni cartella in `app/modules`: i moduli futuri sono coperti senza scrivere nuovi test.
- **R-01 (test)** `domain.py` importa solo la libreria standard. Nessun framework, SQL, libreria di sicurezza, orologio, altro livello o altro modulo: l'istante lo riceve da chi lo chiama.
- **R-02 (test)** `repository.py`, `ports.py` e `service.py` importano solo la libreria standard, `app.core.clock` e, del proprio modulo, `domain`, `repository` e `ports`. **Di un altro modulo possono importare soltanto il suo `public.py`/`contracts.py`** (es. il service di `applications` usa `jobs.public.JobLookup`); mai le sue guardie (R-15). Nessuna libreria esterna (`jwt`, `pwdlib`, `kafka`, `azure`, `httpx`, SQL, FastAPI...), nessun adapter, nessun `router`/`deps`.
- **R-03 (test)** Né `service.py` né gli adapter importano `app.core.config`: la configurazione arriva dal costruttore, già pronta. Solo `deps.py` legge `settings`.
- **R-04 (test)** `router.py` e `schemas.py` usano solo `fastapi`/`starlette`/`pydantic` e non importano file concreti (SQL, adapter) del modulo.
- **R-05 (test)** I file concreti di un modulo (`sql_repository.py`, adapter...) li importa solo `deps.py` dello stesso modulo (o altri file concreti dello stesso modulo).
- **R-06 (test)** Le righe SQL (`sql_models`) le importa solo un file concreto dello stesso modulo e `main.py` (creazione tabelle).
- **R-07 (test)** `app/core` non importa `app.modules`, né `app.composition`, né `app.main`: il core non è un intermediario per aggirare i confini tra moduli.
- **R-08 (test)** Un modulo importa di un altro modulo solo `public.py` o `contracts.py` e, dai propri `router.py`/`deps.py`, `guards.py` (R-15). Mai domain, service, repository, ports, righe SQL, adapter, `deps.py`. **Nemmeno dal package root** (`from app.modules.a import X`, `import app.modules.a`): un `__init__.py` potrebbe riesportare l'interno. Vale anche per i file con un nome non riconosciuto: un nome insolito non è un'esenzione.
- **R-09 (test)** Nessun ciclo tra moduli (a -> b -> a, anche a tre, anche via `guards` o con import relativi).
- **R-10 (test)** Nessuna classe o file `Fake*` in `app/`: i finti vivono solo in `tests/`.
- **R-11 (test)** `deps.py` usa solo `fastapi`/`starlette`/`sqlmodel`/`sqlalchemy`. Le librerie esterne (`jwt`, `pwdlib`, SDK di broker e cloud) compaiono solo negli adapter.
- **R-12 (test)** Gli import relativi (`from . import x`, `from ..b import y`) contano come quelli assoluti: lo scanner li risolve. Un test dedicato prova che li vede.
- **R-13 (test)** `service.py`, `ports.py` e `repository.py` conoscono dell'orologio solo la porta `Clock`. `SystemClock` e `utcnow` non compaiono nemmeno come nome (né importati, né usati con `app.core.clock.SystemClock`): l'orologio vero si crea in `deps.py`/composition root.
- **R-14 (test, stretta in Fase B, LISTA CHIUSA in B6)** `public.py` e `contracts.py` espongono solo contratti puri e sono **autosufficienti**. Possono importare **soltanto**: la libreria standard e il `public`/`contracts` di **altri** moduli. Vietato tutto il resto: librerie esterne (FastAPI, SQLAlchemy, Pydantic...), `app.core.*` (nemmeno `Clock`: oggi non serve; un'eccezione futura va aggiunta nella regola, motivata e testata), qualsiasi file di `app/` fuori dai moduli (un file intermedio potrebbe portarsi dietro FastAPI), **qualsiasi import dal proprio modulo, nemmeno `domain` e `ports`** (i DTO pubblici si definiscono lì dentro, così un'entità privata come `Company` non può essere riesportata: import assoluto, relativo, alias, asterisco, package root) e di un altro modulo tutto ciò che non è il suo `public`/`contracts`.
- **R-15 (test, Fase B, lista chiusa in B6)** `guards.py` è un adapter HTTP sottile e può importare **soltanto**: libreria standard, `fastapi`/`starlette` e, del **proprio** modulo, `public` e `deps`. Vietati: ogni altra libreria (SQL, JWT, Pydantic), `app.core.*`, qualsiasi file di `app/` fuori dal proprio modulo (compreso il `public` di un altro modulo e i file intermedi), service, domain, repository, ports, adapter e il package root. **Un `guards.py` lo importano soltanto `router.py` e `deps.py`** (del modulo stesso o di altri); `service`, `domain`, `repository`, `ports`, `public`, `schemas` e gli adapter no.
- **R-16 (test, Fase B)** Lista chiusa della composition root. `app/composition.py` può importare dei moduli solo `deps` e `router`; `app/main.py` solo `router` e `sql_models`; **qualsiasi altro file in `app/`** (fuori da `core/` e `modules/`) non importa nessun file dei moduli, quindi non si aggira un confine con un "file intermedio". I moduli non importano mai `app.composition` né `app.main`. La lista è in `APP_ROOT_ALLOWED` (`tests/architecture_rules.py`) e il test ARCH-23 la fissa: allargarla richiede di cambiare quel test con una motivazione (e un ADR).
- **R-17 (test, Fase B)** L'`__init__.py` di un modulo non importa file privati dello stesso modulo (può importare `public`/`contracts`): non diventa un canale di riesportazione.

Nota B6: R-14 e R-15 sono liste chiuse (si elencano gli import ammessi, non quelli vietati): un import nuovo e imprevisto è una violazione finché non lo si ammette con una motivazione.
Nota Fase D: in `public.py`/`contracts.py` sono vietati anche gli **import wildcard** (`from x import *`, anche dalla libreria standard o dal `public` di un altro modulo): un contratto dichiara per nome ciò che usa, altrimenti la sua superficie cambierebbe in silenzio quando cambia il file importato. Il grafo reale dei moduli è fissato da ARCH-27 (`auth` da nessuno; `jobs` da `auth`; `applications` da `auth` e `jobs`); ARCH-28 verifica che `applications` importi solo `auth.public`, `auth.guards` e `jobs.public` e non nomini mai classi private altrui; ARCH-29 vieta `StaticFiles` e i mount (i curriculum non si pubblicano come file statici).

Debito noto: `KNOWN_DEBT` in `tests/test_architecture.py` elenca le violazioni che esistono oggi e che un intervento in corso elimina. Può solo ridursi, e un test fallisce se una voce non è più vera. Oggi è vuoto.

### Differenze tra sistemi operativi (principio, Fase D)
Le differenze tra macOS, Linux e Windows (permessi POSIX contro ACL, `O_NOFOLLOW`, `O_BINARY`, collegamenti simbolici, junction) sono una responsabilità **dell'adapter infrastrutturale** (`LocalFileStorage`), mai del dominio, del service o del contratto `FileStorage`. Dove una garanzia di sicurezza non è disponibile su una piattaforma si adotta un comportamento esplicito e documentato (fail-closed o limite dichiarato), senza fingere sicurezza con controlli che su quella piattaforma non hanno lo stesso significato. È un principio di progetto verificato dai test dell'adapter, non una nuova regola R-xx dello scanner.

### Limiti dello scanner (cosa è un controllo statico e cosa no)
Lo scanner legge gli import con `ast`: è uno strumento **proporzionato** di verifica dei confini, non un sistema di sicurezza.

| Lo scanner vede (statico) | Lo scanner NON vede (serve un test a runtime o una revisione) |
|---|---|
| Import assoluti e relativi, con alias e asterisco, anche dentro `if TYPE_CHECKING` (in modo prudente) | `importlib`, `__import__`, nomi di moduli in stringhe, `exec`/`eval` |
| `from app import composition` (importa un file) | **Limite residuo noto, non bloccante:** `import app` seguito da `app.composition` (accesso per attributo senza import del file) non viene segnalato; negli import dei contratti pubblici l'asterisco ora è vietato |
| Chi importa chi, il ruolo di ogni file, i cicli tra moduli | Comportamenti dinamici di Python (`getattr`, plugin, monkeypatch a runtime) |
| Riesportazioni attraverso import (package root, `__init__.py`, `public.py`) | SQL grezzo che tocca tabelle di altri moduli (es. `text("SELECT ... FROM jobs")`) |
| Che un file non autorizzato in `app/` o in un modulo importi ciò che non deve | Che una rotta sia davvero protetta dalla guardia, che le query siano filtrate per `company_id`, che l'autorizzazione sia corretta |

Lo scanner AST è uno strumento di controllo delle dipendenze, **non una sandbox di sicurezza di Python**; non si prevede di estenderlo ancora (Fase D, decisione della revisione indipendente). Anche l'**inventario delle rotte** ha limiti: si basa sullo schema OpenAPI e su un controllo statico contro `include_in_schema=False`; non è una garanzia assoluta contro rotte aggiunte dinamicamente a runtime (`add_api_route` dopo l'avvio), duplicate o sotto-applicazioni montate (queste ultime le intercetta INV-02 solo a primo livello). E controlla l'**autenticazione** (chi sei), non l'**autorizzazione** sulle singole risorse (che cosa puoi vedere): quella ha test propri per modulo (isolamento tra aziende).

Per ciò che l'analisi statica non copre servono test funzionali e di sicurezza: test HTTP con token mancante, alterato, scaduto, refresh usato come access, azienda inesistente e risorse di un'altra azienda (isolamento), più l'**inventario delle rotte** pubbliche e riservate (`tests/test_route_inventory.py`, Fase C). Un test che passa a vuoto è un difetto: ogni regola ha test sintetici di violazione e un controllo con mutazione (si toglie la regola e il test deve fallire).

## 4. Dati
- Ogni modulo è **proprietario esclusivo** delle proprie tabelle. Nessun altro modulo fa query su di esse né ne importa le righe.
- Un modulo che ha bisogno di dati altrui li chiede attraverso un **contratto pubblico** del proprietario (sezione 6).
- Le entità di dominio non si condividono tra moduli: si scambiano valori semplici o piccoli DTO immutabili di contratto.
- Il repository scrive (`flush`) ma non fa mai commit. Commit e rollback sono del `UnitOfWork`, chiamato dal service: una transazione = un caso d'uso. Le implementazioni dei contratti di lettura tra moduli (lookup) non fanno commit.
- Le operazioni che devono essere atomiche (es. revoca + emissione di un token) stanno nella stessa transazione. Le "letture poi scritture" che possono correre in parallelo si fanno con un aggiornamento condizionale nel repository, non con "leggi, controlla, scrivi" nel service.
- **Integrità referenziale**: `jobs.company_id -> companies.id` [REALIZZATA in Fase C] e `applications.job_id -> jobs.id` [REALIZZATA in Fase D] sono Foreign Key del DBMS, con `PRAGMA foreign_keys=ON` su ogni connessione SQLite e senza cancellazioni a cascata tra moduli. `create_all` non è un sistema di migrazione: non aggiunge vincoli a tabelle già esistenti.
- **Database e filesystem**: un file non partecipa alla transazione SQL. Chi salva file e righe (Applications) salva il file PRIMA, compensa solo quando l'esito è certo e documenta i limiti (ADR 0007). È un accoppiamento a livello di schema, **accettato per il monolite EMA** (ADR 0006); non cambia le regole di import.

## 5. Ports & Adapters e Dependency Injection
- Una **porta** si crea solo quando esiste una capacità concreta da isolare (persistenza, hash, token, orologio, storage, notifiche...). Niente interfacce per ogni funzione.
- La porta la definisce chi la **usa**, con i termini del suo dominio, non quelli della tecnologia.
- Gli adapter ricevono configurazione e collaboratori dal **costruttore**. Non leggono `settings`, non fanno `import` di globali.
- Le librerie esterne lanciano errori propri: l'adapter li **traduce** in errori applicativi (es. errori di PyJWT -> `InvalidToken`). Il service non conosce le eccezioni delle librerie.
- La scelta dell'adapter avviene **solo** in `deps.py` (e nella composition root `app/composition.py`, nei limiti di R-16).
- **Constructor Injection** nei service; provider **request-scoped** (la stessa sessione SQL per tutte le dipendenze della stessa richiesta); nessun singleton che tenga sessioni aperte; nessun framework di DI né service locator.
- `dependency_overrides` serve a **sostituire dipendenze nei test**, non è il meccanismo ordinario di wiring in produzione.

## 6. Comunicazione tra moduli
Un modulo che usa le funzioni di un altro dipende solo dai suoi **contratti pubblici**, mai dalle implementazioni.
- **Contratti applicativi** (`public.py`/`contracts.py`): `Protocol` e DTO immutabili, senza FastAPI né SQL né import dal proprio modulo (R-14). Possono usarli anche `service.py` (R-02) e `router.py`. Esempi [REALIZZATI]: `auth.public.AuthenticatedCompany`, `auth.public.CompanyLookup`/`CompanyInfo` (Fase C), `jobs.public.JobLookup` (Fase C; consumatore dalla Fase D: Applications).
- **Guardie HTTP** (`guards.py`): solo `router.py`/`deps.py` di altri moduli le importano (R-15). Esempio: `auth.guards.require_company`, che riusa `get_current_company` e restituisce `AuthenticatedCompany` [REALIZZATO]. I service non conoscono FastAPI.
- **Wiring** [REALIZZATO per jobs e applications]: un modulo che consuma un contratto riceve il provider concreto da una factory (`jobs.deps.make_get_job_service(get_company_lookup)`) e una router factory (`jobs.router.build_router(get_service)`); `app/composition.py` (`build_api_router()`) collega le implementazioni, con la lista chiusa di R-16. L'implementazione concreta del contratto appartiene al modulo che lo espone (es. `SQLJobLookup` in `jobs`), con una query mirata e parametrizzata.
- Il `company_id` che autorizza un'operazione viene **sempre** dal contesto autenticato (la guardia), mai da un parametro scelto dal client. La guardia verifica l'identità; il modulo proprietario della risorsa verifica che l'azienda possa operare su quella risorsa (404 per le risorse private altrui).
- **Asincrona**: eventi (vedi `ROADMAP.md`, progetto TicketCloud). In EMA non c'è event bus: la comunicazione tra moduli del monolite è fatta di chiamate locali e contratti Python.
- Un modulo espone all'esterno solo ciò che dichiara pubblico. Il resto è interno (R-08).
- Dipendenze consentite: `applications -> jobs`, `applications -> auth`, `jobs -> auth`. `auth` non dipende da `jobs` né da `applications`; `jobs` non dipende da `applications`; nessun ciclo (R-09).

## 7. Testing
- Si lavora in TDD: test che fallisce (Red), codice minimo (Green), pulizia (Refactor). Per le modifiche di sicurezza si fa anche una **mutation check**: si toglie temporaneamente il controllo, si verifica che il test pertinente fallisca, si ripristina.
- La logica (service) si prova con finti in memoria, senza database né rete. I finti vivono in `tests/`.
- Ogni contratto ha **contract test** eseguito sia sul finto sia sull'implementazione reale: se divergono, falliscono.
- Cosa un finto non sa riprodurre (transazioni, UNIQUE, concorrenza, chiavi esterne) si prova con test di integrazione su un database vero (file SQLite, poi PostgreSQL) con due sessioni.
- Livelli: dominio, service, contract, integrazione SQL, router (service finto), API intera, live (server acceso), sicurezza, architettura, configurazione.
- Una guardia pubblica si prova con una **app consumatrice fittizia che vive in `tests/`** (mai nell'app di produzione).
- Ogni test ha un docstring: scenario, contesto, input, atteso. Un test non si indebolisce per farlo passare; se cambia, si motiva (ADR o messaggio di commit o docstring).
- Un test che passa "a vuoto" è un difetto: gli architecture test hanno test sintetici che provano che lo scanner trova le violazioni.

## 8. Indipendenza dalle tecnologie
La logica applicativa non deve dipendere da: tecnologia di persistenza, comunicazione sincrona o asincrona, provider di identità, storage, cloud. Si può avviare e testare tutto in locale, senza servizi cloud. Il passaggio di ambiente cambia configurazione e adapter, non dominio né service.

## 9. Decisioni
Ogni decisione architetturale importante si registra come ADR in `docs/adr/` (breve: contesto, decisione, conseguenze). Le ADR non si riscrivono retroattivamente: una decisione superata si annota con una nota di stato datata, senza cambiare il testo originale. L'ADR 0005 v2 è una proposta per TicketCloud; la strategia di EMA è nell'ADR 0006.
