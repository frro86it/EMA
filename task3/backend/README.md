# Bacheca Annunci - Backend (Fase 1)

FastAPI + SQLModel + SQLite. Monolite modulare: `app/modules/{auth,jobs,applications}`.
Stato: `core` + moduli `auth` (JWT access 1h + refresh 7gg con rotazione), `jobs` (annunci: R4, R5) e `applications` (candidature con curriculum PDF: R6, R7).
Il backend e' completo rispetto ai requisiti R1-R7; mancano il frontend Flutter (Fase E), il rate limiting e il consolidamento della sicurezza (Fase F). Vedi `ROADMAP.md`.
Progetto **EMA**: indipendente da TicketCloud (ADR 0006).

## API disponibili (prefisso `/api`)
| Metodo e percorso | Chi | Cosa |
|---|---|---|
| `GET /health` | pubblico | stato del server |
| `POST /auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout` | pubblico (usano credenziali o refresh token nel body) | R1, R2, R3 |
| `GET /auth/me` | azienda autenticata | profilo |
| `POST /jobs` | **azienda autenticata** | R4: pubblica un annuncio (titolo max 120, descrizione max 5000); l'azienda e' quella del token |
| `GET /jobs?limit=&offset=` | pubblico | R5: bacheca, dal piu' recente (limit 1..100 default 50; offset 0..10 000), con il nome dell'azienda |
| `GET /jobs/{id}` | pubblico | R5: dettaglio con il nome dell'azienda (404 se non esiste) |
| `GET /jobs/mine?limit=&offset=` | **azienda autenticata** | i soli annunci dell'azienda |
| `POST /jobs/{id}/applications` | pubblico (il candidato non ha account) | R6: `multipart/form-data` con `first_name`, `last_name`, `email`, `cv` (PDF). 201 con `{id, job_id, created_at}`; 404 annuncio inesistente; 413 troppo grande (file o richiesta); 415 non PDF (giudicato dal contenuto); 422 dati non validi; 503 archivio non disponibile |
| `GET /company/jobs/{id}/applications?limit=&offset=` | **azienda autenticata** | R7: candidature ricevute per un proprio annuncio (stessa paginazione); 404 se l'annuncio non e' dell'azienda o non esiste |
| `GET /company/applications/{id}` | **azienda autenticata** | R7: dettaglio (nome, cognome, email, dimensione del CV); 404 se non esiste O e' di un'altra azienda (stesso messaggio) |
| `GET /company/applications/{id}/cv` | **azienda autenticata** | R7: scarica il PDF (`attachment`, `no-store`, `nosniff`); 404 «Curriculum non disponibile» se il file manca |

Tutte le rotte sono elencate e classificate (pubblica/riservata) da `tests/test_route_inventory.py`. L'id dell'azienda non esce mai dalle risposte pubbliche; il nome azienda e' dichiarato in registrazione e **non verificato**.

## Architettura di un modulo (esempio: auth)
```
Router (HTTP, DTO)  ->  Service (business)  ->  Repository Protocol  <-  SQL Repository  ->  SQLite
                                  |                                          |
                          entita' di dominio (domain.py)            tabelle (sql_models.py) + mapper
```
| File | Ruolo |
|---|---|
| `schemas.py` | DTO: forma dei JSON in entrata/uscita |
| `domain.py` | Entita' di dominio ed errori di business (nessun import di ORM/FastAPI) |
| `repository.py` | Contratti di persistenza (Protocol): CompanyRepository, RefreshTokenRepository, UnitOfWork |
| `ports.py` | Contratti verso capacita' esterne (Protocol): PasswordHasher, TokenIssuer, AccessTokenValidator, RefreshTokenReader (+ Clock in `core/clock.py`) |
| `public.py` | Contratti PUBBLICI verso gli altri moduli: `AuthenticatedCompany(company_id)`, `CompanyInfo(company_id, name)`, `CompanyLookup.find_by_ids` (nessun import dal resto di auth) |
| `guards.py` | Guardia HTTP PUBBLICA `require_company`: riusa `get_current_company`, restituisce solo `AuthenticatedCompany` |
| `argon2_password_hasher.py`, `jwt_token_provider.py` | Adapter delle porte di sicurezza (Argon2, JWT). Non leggono `settings` |
| `sql_models.py` | Tabelle SQLModel (persistenza) |
| `sql_company_lookup.py` | Adapter SQL di `CompanyLookup` (solo id e nome, una query) |
| `sql_repository.py` | Implementazione SQL + mapper entita' <-> riga. Nessun commit |
| `service.py` | AuthService: logica, dipende solo dai contratti |
| `deps.py` | Composition root: sceglie SQL, Argon2, JWT, orologio e legge la configurazione + guardia degli endpoint |
| `router.py` | Endpoint, status code, conversione dominio -> DTO |

Il modulo `jobs` ha la stessa struttura (`domain`, `repository`, `service`, `sql_*`, `schemas`, `router`, `deps`) piu' `public.py` (`JobLookup`, usato da Applications) e un router costruito da una factory (`build_router`). Il modulo `applications` ha la stessa struttura piu' `ports.py` (porta `FileStorage`) e `file_storage.py` (adapter su cartella locale); non ha `public.py` perche' nessun modulo ne consuma i contratti. `app/composition.py` collega i moduli in `build_api_router()`. Politica di paginazione unica: `app/core/pagination.py`. I diagrammi (architettura, dipendenze, composition root, database, flussi di invio e download, errori tra database e filesystem) sono in `ARCHITECTURE.md`; la gestione dei curriculum e' nell'ADR 0007.

Regole: i repository non fanno commit (lo fa il UnitOfWork); il Service non importa SQL, FastAPI, jwt ne' settings. Tutte le regole: `ARCHITECTURE_RULES.md` (verificate da test).
Documenti: `ARCHITECTURE.md`, `ROADMAP.md`, `docs/adr/`.

## Avvio
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # poi imposta JWT_SECRET in .env (vuoto di proposito: senza, il server NON parte)
python -c "import secrets; print(secrets.token_urlsafe(48))"   # genera un segreto casuale da incollare in JWT_SECRET
pytest tests -q             # 1110 test offline (nessun server necessario)
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
Documentazione interattiva: http://127.0.0.1:8000/docs
Dall'iPhone: http://<IP_DEL_MAC>:8000/docs (procedura e limiti: `docs/RAGGIUNGIBILITA_IPHONE.md`)

Se hai gia' un `bacheca.db` creato con una versione precedente, all'avvio vengono aggiunte le tabelle mancanti (`jobs`, `applications`): non serve cancellarlo. `create_all` NON e' un sistema di migrazione e non aggiunge vincoli a tabelle gia' esistenti. Per ripartire da zero elimina il file (solo dati di prova) **a server SPENTO**: se lo cancelli mentre il server e' acceso, il server continua a usare il file cancellato e ogni scrittura fallisce con `attempt to write a readonly database` (errore 500). In quel caso: ferma il server, `rm -f bacheca.db`, riavvialo.

### Curriculum (candidature)
I PDF si salvano in `UPLOAD_DIR` (default `./uploads`, creata al primo invio con permessi 0700, **mai pubblica**, esclusa da Git). Limiti configurabili in `.env` (vedi `.env.example`): `MAX_CV_BYTES` (singolo curriculum, default 2 MiB) e `MAX_REQUEST_BYTES` (intera richiesta, default 2,5 MiB, sempre maggiore del precedente: altrimenti il server non parte). Per provare senza mescolare i dati (anche per i test live):
```bash
DATABASE_URL=sqlite:///./live.db UPLOAD_DIR=./live_uploads uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Verifiche utili sul database: `sqlite3 bacheca.db "PRAGMA foreign_key_list(applications); PRAGMA foreign_key_check;"` (il secondo comando non deve stampare nulla).

## Test
Indice completo (file -> cosa prova -> scenari -> comandi): `tests/README.md`.

```bash
pytest tests -q          # 1110 test offline: dominio, service, SQL, file su disco, router, API, sicurezza, architettura, configurazione
pytest live_tests -q     # 60 test contro il server ACCESO (avvialo prima con uvicorn)
python mutation_checks/mutate_d.py   # opzionale: mutation check della Fase D (vedi docs/mutation_checks.md)
```
Le dipendenze sono bloccate a versioni esatte in `requirements.txt` (un test lo verifica).
Il server NON parte senza `AUTH_MODE` (`local`; `oidc` non e' ancora disponibile e non ripiega mai su `local`) e, in modalita' `local`, senza `JWT_SECRET` (min. 32 caratteri): e' voluto, non esistono valori di default.

## Stato di verifica
- **TESTATO NEL SANDBOX** (Python 3.13, Linux), versione consolidata: 1110 test offline con `-W error` (anche da estrazione pulita dello ZIP) e 60 test live contro Uvicorn con dati temporanei; 34 nuove mutation check (in tutto 147, tutte catturate: 113 storiche + 34 nuove; vedi `docs/mutation_checks.md`).
- **TESTATO LOCALMENTE DALLO STUDENTE** (Mac, Python 3.14.6), sulla versione **consolidata** (`ema_fase_d_final`): test automatici offline e live tutti superati; registrazione e login di un'azienda fittizia; pubblicazione di un annuncio; invio di un PDF da Safari su iPhone con risposta 201; curriculum salvato con nome generato dal server, permessi 0600 e dimensione 185520 byte; cartella dei curriculum creata dal server con permessi 0700; rifiuto di una cartella preesistente con permessi 0755 con risposta 503, senza modifica dei permessi e senza scrittura del file; download autorizzato con risposta 200 e intestazioni del download verificate.
- **TESTATO LOCALMENTE DALLO STUDENTE sulla versione PRECEDENTE** (baseline `ema_fase_d`): Foreign Key SQLite corrette (`PRAGMA foreign_key_list` su `jobs` e `applications`) e `PRAGMA foreign_key_check` senza violazioni (verifica manuale non ripetuta sulla versione consolidata; i test automatici sulle FK, invece, sì).
- **REVISIONE INDIPENDENTE** della versione consolidata: esito positivo (D1, D2, D3, D5, D9 approvate). Il revisore ha estratto e letto il codice, compilato i sorgenti, eseguito lo scanner architetturale (0 violazioni) e verificato a mano alcuni comportamenti di `LocalFileStorage` e della validazione; **non ha potuto eseguire l'intera suite** (SQLModel assente nel suo ambiente): i risultati delle suite complete sono quelli del sandbox e quelli del Mac.
- **BASELINE**: la versione consolidata della Fase D è **approvata come baseline stabile del backend EMA** e non si modifica ulteriormente il codice di produzione prima della Fase E.
- **NON VERIFICATO**: app Flutter; App Transport Security (ATS) e HTTP in chiaro dall'app; PostgreSQL; Windows; i rifiuti 415 e 413 provati a mano dall'iPhone (solo test automatici); il rifiuto del download con cartella non sicura in prova manuale (solo test automatici, LFS-18). La raggiungibilità da Safari non è il funzionamento dell'app Flutter.
- **LIMITAZIONE ACCETTATA** (oltre a quanto sopra): asimmetria nella validazione delle email (l'azienda con `EmailStr`/`email-validator` al confine HTTP, il candidato con un controllo di forma nel dominio, dove R-01 vieta librerie esterne): accettata per la baseline, non si introduce un'interfaccia `EmailValidator` né si uniforma adesso.
- **PIANIFICATO (Fase F)**: rate limiting, `_timestamp()` con NaN/Infinity, D4, D6, D7, D8, **verifica mirata della riservatezza dei log nei percorsi di errore SQL diversi da `OutcomeUncertain` (punti con `exc_info=True` o che propagano le eccezioni originali)**, uniformazione facoltativa della validazione delle email, prove end-to-end con Flutter, revisione finale della sicurezza.
- Non mettere nel repository pubblico: `.env`, segreti JWT, database (`*.db`), curriculum e file caricati (`uploads/`, `live_uploads/`), credenziali, token.
  Usa solo dati e curriculum fittizi. Il `.gitignore` copre questi file.

## Cartella dei curriculum: regole di sicurezza (Fase D)
A ogni operazione sui curriculum il server controlla `UPLOAD_DIR` e **rifiuta** (errore 503 «Archivio dei curriculum non disponibile», con il motivo nel log del server) una cartella che: e' un collegamento simbolico, non e' una cartella, appartiene a un altro utente, oppure (solo macOS/Linux) non rispetta la politica sui permessi: il proprietario deve avere rwx (lettura, scrittura, attraversamento) e gruppo e altri nessun accesso, cioè in pratica esattamente 0700. EMA **non corregge** i permessi di una cartella esistente: se serve, correggili tu, per esempio `chmod 700 uploads`. Se la cartella non esiste, la crea lui con 0700. Su Windows i permessi POSIX non hanno significato e non vengono controllati (Windows NON verificato).

## Script di supporto
`scripts/prepara_prova.py` (server acceso): registra un'azienda finta, pubblica un annuncio e crea `~/Desktop/cv_finto.pdf`; stampa il `job_id` da usare nello Swagger dell'iPhone. Non fa parte dei test automatici e usa solo dati fittizi.

## Per ripetere le verifiche sul Mac
```bash
source .venv/bin/activate
pytest tests -q -W error                       # test offline (atteso: 1110 passed)
pytest tests/test_architecture.py -q           # solo lo scanner architetturale (atteso: 198 passed)
# terminale 1: server con dati temporanei
DATABASE_URL=sqlite:///./live.db UPLOAD_DIR=./live_uploads uvicorn app.main:app --port 8000
# terminale 2:
pytest live_tests -q                           # test live (atteso: 60 passed); poi ferma il server con Ctrl+C
sqlite3 live.db "PRAGMA foreign_key_list(jobs);"
sqlite3 live.db "PRAGMA foreign_key_list(applications);"
sqlite3 live.db "PRAGMA foreign_key_check;"    # non deve stampare nulla
# per le prove manuali dall'iPhone: stesso server con --host 0.0.0.0 (vedi docs/RAGGIUNGIBILITA_IPHONE.md)
```
