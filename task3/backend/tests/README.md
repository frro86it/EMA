# Indice dei test (R1-R3 auth, R4-R5 annunci, R6-R7 candidature)

Ogni file e ogni test ha un docstring: cosa prova, scenario (ID), contesto/input/atteso.
Per vederli: `pytest tests -v` (nomi) oppure aprire il file.

| File | Livello | Cosa prova | Scenari | Test |
|---|---|---|---|---|
| `test_config.py` | config | Limiti dei curriculum (default, configurabilita', limite richiesta > limite file); AUTH_MODE esplicito (`local`/`oidc`, nessun default, nessun fallback), JWT_SECRET (min 32, solo in `local`), `oidc` senza adapter = non parte, durate token; `.env.example` con segreto vuoto: copiato senza modifiche il server non parte | R2, CFG | 31 |
| `test_db_config.py` | config | Parametri del database per SQLite e PostgreSQL; chiavi esterne di SQLite attive su ogni connessione (PRAGMA) | DB | 14 |
| `test_requirements.py` | config | Ogni dipendenza ha una versione esatta | DEP | 12 |
| `test_domain.py` | D | Entita' pure: Company.create (istante dato dal chiamante), RefreshToken.revoke | R1, R3 | 5 |
| `test_ports_contract.py` | C | Stessi scenari su finto e adapter vero: PasswordHasher, TokenIssuer / AccessTokenValidator / RefreshTokenReader (identita' normalizzata, scadenza con orologio iniettato) | R1-R2, S2 | 47 |
| `test_security.py` | sicurezza | Adapter veri: claim JWT, firma alterata, `alg none`, claim mancanti o di tipo sbagliato, Argon2 | R2 | 28 |
| `test_repository_contract.py` | C | Stesso comportamento per repository finto e SQL (incl. `revoke_if_active`) | R1-R3 | 28 |
| `test_auth_service.py` | S | Logica con finti (repository, hash, token, orologio): commit, rotazione, riuso, gara, logout | R1-R3 | 27 |
| `test_sql_repository.py` | SQL | DB su file con 2 sessioni: commit/flush/rollback, gara sulla rotazione | R1-R3 | 14 |
| `test_auth_router.py` | R | Solo il router, service finto: status code, 422 senza chiamare il service | R1-R3 | 21 |
| `test_auth_api.py` | A | API intera (HTTP -> SQL), come la vede Flutter | R1-R3, S2 | 77 |
| `test_architecture.py` | confini | Regole R-01..R-17 su ogni modulo e sull'albero `app/` (scansione `ast`, import relativi inclusi), su alberi di prova con violazioni, cicli, wiring lecito, lista chiusa della composition root; R-14 e R-15 come liste chiuse (B6), wildcard vietato nei contratti pubblici, grafo reale dei moduli (ARCH-27), nessun nome privato altrui in applications (ARCH-28), nessun file statico (ARCH-29) | ARCH | 198 |
| `test_auth_public.py` | contratto | `AuthenticatedCompany`, `CompanyInfo` (id e nome soli), `CompanyLookup` (un solo metodo a lotto): forma, immutabilità, nessun dato sensibile | PUB | 10 |
| `test_auth_guards.py` | guardia | `require_company` con app consumatrice finta in `tests/`: proiezione minima, riuso strutturale di `get_current_company`, nessuna fuga di dati, 401 propagato | GRD | 5 |
| `test_auth_guards_http.py` | sicurezza | `require_company` con token veri: 401 identici a `/auth/me` (mancante, alterato, scaduto, refresh come access, azienda inesistente, claim mancanti), isolamento tra aziende, limite accettato dopo il logout. L'issuer *diverso* (GRH-08) usa un validatore FINTO: prova il comportamento della guardia rispetto alla porta, non l'issuer dentro un JWT vero (il provider locale assegna sempre `LOCAL_ISSUER`) | GRH | 18 |
| `test_company_lookup_contract.py` | C + SQL | `CompanyLookup` su finto e SQL: solo id e nome, id sconosciuti assenti, insieme vuoto, UNA query per N aziende, nessun commit | CLK | 12 |
| `test_jobs_domain.py` | D | `Job.create`: titolo e descrizione non vuoti, limiti 120/5000 inclusivi, id e istante, azienda obbligatoria | JOB-D | 12 |
| `test_job_repository_contract.py` | C + SQL | `JobRepository` su finto e SQL: ordine dal più recente con spareggio stabile, paginazione, filtro per azienda, copie, azienda inesistente rifiutata, rollback, normalizzazione UTC | JRC | 19 |
| `test_job_lookup_contract.py` | C + SQL | `JobLookup` su finto e SQL: `exists`, `belongs_to_company` (annuncio altrui = inesistente), una sola query parametrizzata | JLK | 9 |
| `test_jobs_public.py` | contratto | Superficie di `JobLookup`: due sole domande, nessuna entità riesportata | JPB | 3 |
| `test_jobs_service.py` | S | Casi d'uso di Jobs con finti: pubblica, dettaglio, elenco pubblico e privato; nome azienda mai inventato; recupero dei nomi in UNA chiamata; commit solo alle scritture | JSV | 14 |
| `test_jobs_router.py` | R | Solo il router, service finto: status, DTO senza `company_id`, proprietario dal contesto e non dal body, 422, `/mine` prima di `/{id}`, 500 generico con dettaglio solo nel log | JRT | 32 |
| `test_jobs_api.py` | A | API intera con token veri (S1, S2 fino al dettaglio): accesso, isolamento tra aziende, nessuna fuga di dati, persistenza dopo riavvio, FK, incoerenza = 500 generico | JAP | 26 |
| `test_route_inventory.py` | sicurezza | Inventario delle rotte (da OpenAPI): elenco esatto, riservate = hanno la guardia, 401 senza token / con spazzatura / con REFRESH token vero / con access token SCADUTO, nessuna rotta nascosta | INV | 42 |
| `test_pagination.py` | U + A | Politica unica di paginazione: default 50, limit 1..100, offset 0..10 000, valori limite, interi oltre i 64 bit | PAG | 16 |
| `test_request_session.py` | integrazione | UNA sessione per richiesta condivisa da guardia, repository, lookup e Unit of Work sul wiring di produzione (nessun override dei provider), sessioni diverse tra richieste, chiusura anche con eccezione, nessun commit dei lookup, un solo commit per scrittura (auth, jobs, applications) | SES | 9 |
| `test_applications_domain.py` | D | `Application`, `clean_applicant`, `looks_like_pdf`: dati validi, email, limiti, PDF riconosciuto dal contenuto | APD | 162 |
| `test_file_storage_contract.py` | C | `FileStorage` su finto e su cartella locale: chiavi nuove, mai sovrascritture, limite inclusivo, lettura a blocchi, nessun file parziale, chiavi malformate | FSC | 44 |
| `test_local_file_storage.py` | I | Sicurezza su disco: nome = chiave, permessi 0700/0600, nessun percorso fuori cartella, collegamenti simbolici non seguiti, collisioni, disco pieno, errori senza percorsi | LFS | 34 |
| `test_application_repository_contract.py` | C + SQL | `ApplicationRepository` su finto e SQL: ordine, paginazione, filtro per annuncio, copie, FK, chiave del CV univoca | ARC | 18 |
| `test_application_sql.py` | SQL | FK reale `applications.job_id -> jobs.id` senza cascata, `PRAGMA foreign_key_check`, nessun commit autonomo, date UTC, indice univoco | ASQ | 7 |
| `test_applications_service.py` | S | Invio (ordine dei controlli, rifiuti senza residui), compensazione tra database e archivio (commit incerto compreso), accesso dell'azienda con `JobLookup` sull'annuncio memorizzato | APS | 36 |
| `test_applications_router.py` | R | Solo il router, service finto: multipart, status 201/404/413/415/422/503, conferma minima, limite dell'intera richiesta (anche chunked), intestazioni del download | APR | 34 |
| `test_applications_api.py` | A | API intera con token veri, SQL e cartella temporanea (S2, S3): percorso completo, rifiuti senza effetti, nomi di file malevoli, nessun URL statico, isolamento tra aziende, compensazione con archivio vero | APA | 42 |
| `test_composition.py` | integrazione | `build_api_router()`: router nuovo a ogni chiamata, Jobs riceve il CompanyLookup di Auth, il wiring regge a `dependency_overrides.clear()` | CMP | 4 |
| `live_tests/test_registrazione.py` | L | Registrazione a server acceso | R1 | 10 |
| `live_tests/test_login.py` | L | Login a server acceso | R2 | 10 |
| `live_tests/test_sessione.py` | L | /me, refresh, riuso, 8 refresh simultanei, logout a server acceso | R2, R3 | 22 |
| `live_tests/test_annunci.py` | L | Pubblicazione, bacheca e dettaglio pubblici, elenco privato, 401/422/404, proprietario dal token (campi estranei = 422), paginazione, a server acceso | R4, R5 | 9 |
| `live_tests/test_candidature.py` | L | Percorso completo candidatura -> elenco -> dettaglio -> download, 404/415/413/422, richiesta enorme chunked, nomi di file malevoli, isolamento tra aziende, 401, nessun URL statico | R6, R7 | 9 |

Totale: **1110 offline + 60 live** (somma verificata per file con `pytest --co` e conteggio delle funzioni `test_` in `live_tests/`). Le regole di architettura sono in `ARCHITECTURE_RULES.md`; le prove con mutazione in `docs/mutation_checks.md`.

## Comandi
```bash
pytest tests -q                                   # tutto offline
pytest tests/test_auth_service.py -v              # un file
pytest tests -k "logout" -v                       # per parola chiave
pytest tests -k "refresh or logout" -v             # (gli ID R3-xx sono nei docstring, non nei nomi)
uvicorn app.main:app --port 8000                  # terminale 1 (serve AUTH_MODE=local e JWT_SECRET)
# consigliato per i test live (dati e curriculum temporanei, separati dai tuoi):
# DATABASE_URL=sqlite:///./live.db UPLOAD_DIR=./live_uploads uvicorn app.main:app --port 8000
pytest live_tests -q                              # terminale 2 (60 test)
BASE_URL=http://<IP>:8000/api pytest live_tests   # altro server
```

## Cosa NON provano i test di architettura
Lo scanner `ast` vede gli import statici. Non vede `importlib`/`__import__`, SQL grezzo su tabelle altrui, ne' se un'autorizzazione e' corretta a runtime: per questo ci sono i test HTTP di sicurezza (`test_auth_guards_http.py`) e, dalla Fase C, l'inventario delle rotte. Vedi `ARCHITECTURE_RULES.md`.

## Prove con mutazione (Fase B)
Ogni regola o controllo nuovo e' stato provato togliendolo temporaneamente e verificando che almeno un test fallisse (poi ripristinato). Gli script della Fase D e delle correzioni C1-C4 sono nella cartella `mutation_checks/` (esegui `python mutation_checks/mutate_d.py`: modificano un file alla volta e lo ripristinano in un blocco `finally`); quelli delle fasi precedenti non fanno parte del repository. L'elenco completo (147 mutazioni, tutte catturate: 113 storiche + 34 nuove di D1, D2, D3 e D5), con il test che ha intercettato ciascuna, e' in `docs/mutation_checks.md`.

## Decisioni documentate dai test
- **R3-10**: un refresh con un token gia' revocato (anche da logout) revoca TUTTE le sessioni dell'azienda
  (trattato come furto). Test: `test_refresh_with_a_logged_out_token_revokes_all_sessions` (service e API).
  Conseguenza: dopo un logout, non riprovare il refresh di quel token se si vuole tenere l'altra sessione.
- **R3-07**: l'access token resta valido fino alla scadenza (max 1 h) anche dopo il logout.
- **R1-03**: il 409 rivela che un'email e' registrata (limite accettato).
- **R2-18**: la rotazione del refresh e' atomica (`revoke_if_active`): di piu' richieste simultanee con lo stesso token ne vince una (ADR 0003).
- Rate limiting (429): rinviato a fine Fase 1. HTTPS / whitelist IP / WebSocket: Fase 1b.


## Aggiunte del consolidamento della Fase D (D1, D2, D3, D5)
- `test_local_file_storage.py` LFS-13..24: cartella radice (collegamento simbolico, file al posto della cartella, permessi larghi, proprietario, padre con collegamento ammesso, open/delete con radice sostituita), politica per Windows come funzione pura, `O_BINARY`, byte esatti. Le prove che usano permessi POSIX hanno `skipif` esplicito su Windows con motivazione; nessuno skip generico.
- `test_applications_service.py` APS-25..30: commit e rollback falliti = esito indeterminato; nessuna lettura della sessione compromessa; nessun dato personale nei log; rollback riuscito non e' prova di mancata persistenza.
- `test_applications_router.py` APR-21..23: 500 generico per `OutcomeUncertain` senza dati personali nei log; `no-store` su elenco e dettaglio; la conferma pubblica non riceve `no-store`.
- `test_applications_domain.py` APD-14..19 e `test_applications_api.py` APA-21..23: nomi internazionali intatti, caratteri di controllo rifiutati ovunque (compreso 0x1F, che `strip()` toglierebbe), email.
- Modifica a un test esistente: APD-12 (elenco dei moduli standard ammessi nel dominio) ora include `unicodedata`.
