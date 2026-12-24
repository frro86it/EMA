# Roadmap

## Fasi
| Fase | Contenuto | Stato |
|---|---|---|
| 1 | Backend FastAPI + Flutter: R1-R7, consegna d'esame (progetto **EMA**) | in corso (backend R1-R7 completo: Fasi B, C e D chiuse; D in attesa di revisione prima della E) |
| 1b | HTTPS, whitelist IP, WebSocket, (gRPC opzionale) | pianificata |
| 2 | Docker, PostgreSQL, Alembic, test di integrazione su PostgreSQL | pianificata |
| 3 | Firebase | pianificata |
| 4 | Microservizi su Azure (Service Bus, Web PubSub, Entra External ID, RS256/JWKS, tenant_id) | pianificata, **progetto TicketCloud**, non fa parte di EMA |

## Consolidamento del modulo auth (prima di `jobs` e `applications`)
Stato iniziale registrato: **199 test offline passati, 41 test live passati**, nessun warning (Python 3.14, httpx2).
Stato dopo i 5 interventi: **326 test offline e 42 live passati** (dopo S0-S2: 370 offline, 42 live), nessun warning nemmeno con `-W error`. Tutti e 5 gli interventi sono chiusi.

| # | Intervento | Criteri di accettazione |
|---|---|---|
| 1 ✅ | Race condition nella rotazione del refresh | Un test a due sessioni (DB su file) fallisce prima e passa dopo: di due rotazioni concorrenti con lo stesso token ne riesce una sola; l'altra viene trattata come riuso (revoca di tutte le sessioni) e non emette token. Contratto con un solo metodo atomico (`revoke_if_active`), provato su finto e SQL. Tutti i test esistenti restano verdi. |
| 2 ✅ | Architecture test generali | Lo scanner risolve gli import relativi (test sintetico che lo prova). Le regole R-01..R-14 valgono per ogni cartella in `app/modules`. Test sintetici di violazione per ogni regola. Nessuna regola cita `auth` per nome. |
| 3 ✅ | `db.py` per SQLite e PostgreSQL | `engine_options(url)` testata: SQLite -> `check_same_thread=False`; altri database -> nessun parametro SQLite e `pool_pre_ping`. Nessun cambio di comportamento con SQLite. |
| 4 ✅ | Dipendenze bloccate | `requirements.txt` con versioni esatte; installazione pulita e 199+ test verdi. |
| 5 ✅ | Porte `PasswordHasher`, `TokenProvider`, `Clock` | `service.py` non importa `jwt`, `settings` né `security` (regola R-02/R-03 attiva). Gli adapter stanno in `modules/auth`; `core/security.py` rimosso. Errori di PyJWT tradotti in errori applicativi. Contract test su finto e adapter reale. Comportamento delle API e proprietà di sicurezza invariati (test esistenti verdi, mutazioni prese). |
| 6 ✅ | S0-S2 (ADR 0005): regole R-13/R-14, `AUTH_MODE` esplicito, porte dei token separate | Il cuore non importa `SystemClock`; `public.py`/`contracts.py` solo contratti; senza `AUTH_MODE` o con `oidc` il server non parte, nessun fallback; la guardia dipende solo da `AccessTokenValidator` e da `AuthenticatedIdentity(issuer, subject, scopes, expires_at)`. 370 test offline, 42 live. S3-S6 (ADR 0005 v2) **non** fanno parte di EMA: vedi ADR 0006. |
| 7 ✅ | Fase B: contratti pubblici e confini (ADR 0006) | Architecture test R-14 stretta e R-15/R-16/R-17, R-08 sul package root, R-07 esteso; `auth/public.py` (`AuthenticatedCompany`) e `auth/guards.py` (`require_company`) con test d'unita' e HTTP con token veri; `.env.example` con `JWT_SECRET` vuoto (il server non parte senza segreto); `.gitignore`; documentazione. 493 test offline. Mutation check eseguite e riportate nel report. |
| 8 ✅ | B6: correzioni dalla revisione indipendente | R-14 e R-15 diventano **liste chiuse** (nessun `app.core.*` nei contratti pubblici, nessun file intermedio di `app/`, nessun import da altri moduli nelle guardie); test Red prima, mutation check dopo; precisato che il test dell'issuer usa un validatore finto. Dettagli in `docs/mutation_checks.md`. |

| 9 ✅ | Fase D: correzioni C1-C4 dalla revisione della Fase C | C1 `extra="forbid"` su `JobIn`; C2 tetto dell'offset (0..10 000, politica unica in `app/core/pagination.py`); C3 inventario con refresh token veri e access token scaduti; C4 sessione request-scoped sul wiring di produzione. Test Red prima, mutation check dopo. |
| 11 ✅ | Fase D, consolidamento dopo la revisione indipendente (D1, D2, D3, D5, D9). **BASELINE STABILE APPROVATA** dopo la revisione mirata finale e le verifiche dello studente sul Mac (Python 3.14.6) | Cartella dei curriculum verificata e rifiutata se non sicura (fail-closed), esito indeterminato con rollback fallito, `no-store` su elenco e dettaglio, rifiuto dei caratteri di controllo, documentazione e portabilità. 34 nuove mutation check. Riverificata dallo studente sul Mac; il codice di produzione del backend non si modifica più prima della Fase E. |
| 10 ✅ | Fase D: Applications (R6, R7) | Dominio, repository, `FileStorage` con adapter locale, service con compensazione, router con `max_body_size`, FK `applications.job_id`, download autenticato, ADR 0007. 954 test offline, 60 live (sandbox), 113 mutation check catturate. |

## Eventi e messaggistica (prima della distribuzione completa)
Si distinguono elementi che risolvono problemi diversi e si introducono separatamente, solo con un caso d'uso concreto:
1. **Domain Events** (fatti nel dominio, es. `ApplicationSubmitted`): con `jobs`, `applications` e `notifications`.
2. **`EventPublisher` (porta) + `InProcessEventBus`**: nel monolite, senza broker. Primo esperimento: una candidatura inviata genera un evento elaborato dal modulo `notifications`.
3. **Integration Events**: con identificativo, tipo, timestamp, versione dello schema, correlation/causation id, tenant, payload senza dati sensibili. Quando un evento esce da un modulo.
4. **Transactional Outbox**: quando la pubblicazione deve essere atomica con la scrittura (Fase 4 o quando c'è un broker).
5. **Adapter Kafka / Azure Service Bus**: Fase 4, valutando garanzie diverse di consegna, ordinamento, persistenza ed errori.
6. **Saga distribuite, Inbox, Dead Letter Queue, Circuit Breaker, tracing distribuito**: Fase 4, con più servizi.

## Microservizi (Fase 4)
Verifica locale degli access token con firme asimmetriche (RS256) e JWKS, senza chiamare il servizio auth a ogni richiesta. Estrazione dei moduli cambiando adapter, configurazione e composizione. Un database per servizio.

## EMA: fasi di sviluppo del backend (Jobs, Applications, Flutter)
Ogni fase termina con revisione indipendente prima della successiva. **Fatte: B, C e D (la A e' a carico dello studente); il resto e' PIANIFICATO.**
| Fase | Contenuto | Stato |
|---|---|---|
| A | Salvare lo ZIP S2 come punto di partenza (Git locale, tag `foundation-s2`; senza repository remoto basta una cartella di copie) | a carico dello studente |
| B | Architecture test, `AuthenticatedCompany`, `require_company`, verifica HTTP, documentazione | **fatta** |
| C | Jobs (R4, R5) + `CompanyInfo`/`CompanyLookup` + `JobLookup` + `build_api_router()` + inventario delle rotte + FK con `PRAGMA foreign_keys=ON` + verifica anticipata da iPhone | **fatta**; TESTATA LOCALMENTE DALLO STUDENTE (665 offline + 51 live sul Mac); iPhone reale NON verificato |
| D | Correzioni C1-C4; Applications (R6, R7), `JobLookup`, `FileStorage` locale, limiti di upload, ADR 0007 | **fatta nel sandbox** (1110 offline dopo il consolidamento, 147 mutation check; 954 offline e 60 live gia' verificati dallo studente sulla versione precedente); approvata come baseline stabile; prossimo passo: piano della Fase E |
| E | Frontend Flutter (include l'invio di un PDF da iPhone e la verifica reale di ATS e rete locale) | pianificata |
| F | Rate limiting, test di accettazione S1-S3, consolidamento della sicurezza (incluso `_timestamp()`: vedi sotto) | pianificata |
| G | Consegna (repository pulito, istruzioni, dati fittizi) | pianificata |

## Dopo la consegna universitaria (NON da anticipare durante Jobs e Applications)
Le attivita' seguenti sono successive alla consegna del monolite EMA: non entrano nelle Fasi C-G e non devono rallentarle.
Domain Events, `InProcessEventBus`, modulo `notifications`, Saga, Transactional Outbox, Inbox, Dead Letter Queue,
microservizi (database per servizio, consistenza distribuita), IAM avanzato (separazione Authentication/IAM,
riprendendo e adattando S3-S6 dell'ADR 0005), RBAC, Microsoft Entra External ID, revisione delle Foreign Key tra
moduli, containerizzazione, Kubernetes e Azure. L'idea e' conservare una versione stabile di EMA e studiarle su una
copia sperimentale (progetto TicketCloud). L'elenco "Eventi e messaggistica" e la Fase 4 qui sopra descrivono
quel percorso futuro, non il lavoro di EMA.

## Backlog della Fase F dalla revisione della Fase D (NON implementato adesso)
- **D4** validazione PDF: oggi si controlla intestazione e marcatore finale, non la struttura; valutare miglioramenti proporzionati.
- **D6** chiusura dello stream: verificare che il file si chiuda con disconnessione anticipata del client, anche prima dell'inizio dell'iterazione della risposta.
- **D7** mutation runner: distinguere fallimenti attesi da errori di configurazione, di collection o di fixture; verificare che il fallimento sia coerente con il difetto; timeout sistematici; documentare mutazioni equivalenti o sopravvissute.
- **D8** `Content-Length` non veritiero: distinguere i controlli del parser HTTP di Uvicorn da quelli del livello ASGI/FastAPI.
- **Riservatezza dei log (revisione finale della Fase D)**: verifica mirata dei percorsi di errore SQL diversi da `OutcomeUncertain`, in particolare dove si usa `exc_info=True` o si propagano eccezioni originali dei driver, che possono riportare i parametri delle query (dati personali).
- Uniformazione della validazione delle email tra Auth (`EmailStr`) e Applications (controllo di forma nel dominio): **facoltativa, non bloccante**; per la baseline l'asimmetria è accettata e non si introduce un'interfaccia `EmailValidator`.
- Già pianificati: rate limiting, `_timestamp()` con NaN/Infinity (sotto), hardening finale, prove end-to-end con Flutter.
- Limiti da tenere documentati: nessun antivirus, nessuna cifratura dei curriculum, file orfani dopo interruzioni, HTTP in chiaro solo per prove locali con dati fittizi, PostgreSQL e Windows non verificati.

## Miglioramento di sicurezza noto, non bloccante (da fare nella Fase F)
`_timestamp()` nel validatore JWT (`jwt_token_provider.py`): valori numerici non finiti (NaN, Infinity) nei claim
temporali possono sollevare eccezioni non tradotte in `InvalidToken` durante la conversione a intero, e valori
fuori dall'intervallo supportato possono creare problemi nella conversione a `datetime`. Segnalato dalla revisione
indipendente; punto preesistente (non introdotto dalla Fase B). Da fare con test mirati (Red prima) e una
correzione proporzionata che non cambi il comportamento dei token validi. Verifica fatta leggendo il codice: `_timestamp()` fa `int(value)` su un float, e `int(float('nan'))` solleva `ValueError`, `int(float('inf'))` solleva `OverflowError`; non e' ancora riprodotto con un test. Servirebbe un token firmato con la chiave del server, quindi non e' sfruttabile da un client esterno senza il segreto. **Non ancora corretto.**
