# ADR 0005 - Authentication e Identity & Access separati, con IAM multi-tenant (versione 2)

> **Nota di stato (aggiunta il 2026-11-29, vedi ADR 0006).** Questa ADR resta come **PROPOSTA destinata al progetto TicketCloud**; **non è approvata per EMA**. Per EMA il refactoring di Authentication si ferma a **S2** (S0, S1, S2 realizzati). I passi **S3–S6** (Identity/Company/Credential separate, Membership, RBAC multi-tenant, modulo `iam`) non fanno parte di EMA. Il testo qui sotto non è stato modificato.

**Stato:** PROPOSTA v2, in attesa di approvazione. Approvati da ChatGPT: S0, S1, S2 (indipendenti dal modello dati). **S3 e successivi NON partono** finché questa versione non è approvata.
**Cosa cambia rispetto alla v1:** il modello `Identity` con un solo `company_id` è sostituito da un modello RBAC multi-tenant (Identity, Company, Membership, Role, Permission). Resta tutto il resto: due moduli, `auth → iam`, `AUTH_MODE` esplicito, nessun fallback, Entra rinviata.
**Obiettivo:** (1) poter sostituire il provider di autenticazione (locale oggi, Microsoft Entra External ID domani) senza toccare la logica applicativa; (2) avere un modulo IAM generale, riusabile in TicketCloud; (3) mantenere intatto il comportamento della Bacheca Annunci.

---

## 0. Sintesi in dieci righe

1. Due moduli nel monolite: `auth` (provider locale, sostituibile) e `iam` (persone, aziende, appartenenze, ruoli, permessi; resta sempre nostro). Dipendenza solo `auth → iam`.
2. Tre livelli di identità, mai confusi: `AuthenticatedIdentity` (chi dice il provider) → `Principal` (la persona nel nostro sistema) → `CompanyContext` (la persona che opera per *quella* azienda, con i permessi di quel momento).
3. Le persone non hanno `company_id`. Si collegano alle aziende con `Membership`; le Membership hanno ruoli (molti-a-molti); i ruoli hanno permessi (molti-a-molti).
4. I moduli applicativi controllano **permessi** (`jobs.create`), mai ruoli. Ogni modulo dichiara i propri permessi; `iam` non importa i moduli (li registra `composition.py`).
5. L'azienda su cui si opera non si legge dal token né si fida del client: arriva in un'intestazione `X-Company-Id` e si **verifica sul server a ogni richiesta** contro la Membership attiva.
6. Ruoli e permessi **non stanno nel token**: si leggono dal database a ogni richiesta. Revocare una Membership vale subito, anche con un access token ancora valido.
7. L'isolamento tra tenant è garantito in profondità: chiavi esterne composte nel database, repository sempre filtrati per azienda, 404 sulle risorse altrui, test dedicati.
8. Ora si costruisce: Identity, Company, Membership, Role, Permission, MembershipRole, RolePermission, un ruolo `owner` creato alla registrazione. **Non** si costruiscono: inviti, interfacce admin, gerarchie, ABAC, Entra.
9. La registrazione locale resta atomica con una sola transazione condivisa; Saga, Outbox ecc. restano documentate e rinviate.
10. Piano S0..S6 con S3 e S5 suddivisi, perché sono i passi rischiosi.

---

## 1. Analisi AS-IS (verificata sul codice)

| Dove | Cosa fa insieme | Problema |
|---|---|---|
| `Company` (`auth/domain.py`, `sql_models.py`) | azienda + email di login + `password_hash` | la credenziale appartiene all'azienda; con un IdP esterno la password non esiste da noi; una persona non può stare in due aziende |
| `AuthService.register` | crea l'azienda (IAM) e salva la credenziale (Authentication) | due responsabilità in un solo caso d'uso |
| `TokenProvider` | emette access, emette refresh, legge access, legge refresh | un adapter Entra dovrebbe implementare anche l'emissione |
| `AccessClaims.company_id` | il token "è" un'azienda | un token di Entra identifica una persona (`iss` + `oid`) |
| `get_current_company` | valida il token e carica l'azienda | autenticazione e risoluzione dell'identità nello stesso punto |
| `Settings.jwt_secret` | obbligatorio sempre | con un IdP esterno non serve e non deve esserci |
| `RefreshToken.company_id` | sessione legata all'azienda | deve essere legata alla persona |

**Si preserva:** dominio puro, `Protocol` per i repository, `UnitOfWork`, composition root, `PasswordHasher`, `Clock`, `revoke_if_active` (ADR 0003), riuso del refresh = revoca di tutte le sessioni (ADR 0002), `verify_dummy`, regole R-01..R-12, e i contratti HTTP `/api/auth/register|login|refresh|logout|me`.

---

## 2. Confini tra Authentication e IAM (punto 4)

| Domanda | Authentication (`auth`) | Identity & Access (`iam`) |
|---|---|---|
| Cosa risponde | "Chi sei? Lo dimostri?" | "Chi sei *per noi*? Per quale azienda? Cosa puoi fare?" |
| Possiede | credenziali (hash Argon2), sessioni/refresh, emissione e lettura dei token locali | Identity, Company, Membership, Role, Permission, ExternalIdentityLink |
| Non conosce | aziende, ruoli, permessi | password, JWT, Entra, refresh token |
| Sostituibile | **sì** (con Entra non esiste) | **no** (identico in ogni modalità) |
| Dati | tabelle `credentials`, `refresh_tokens` | tabelle `identities`, `companies`, `memberships`, `roles`, `permissions`, `role_permissions`, `membership_roles`, `external_identity_links` |

Frase-guida: **l'autenticazione identifica la persona; l'autorizzazione decide cosa può fare nel contesto di una specifica azienda.** Il token dice solo la prima cosa.

Regole di confine (verificate dagli architecture test):
- `auth` importa di `iam` solo `iam.public`. `iam` non importa `auth` (R-08, R-09: nessun ciclo).
- `auth` non vede tabelle, repository SQL o servizi privati di `iam`. Vede solo contratti (`Protocol`) esposti in `iam/public.py`.
- Un modulo applicativo (`jobs`, `applications`, in futuro `events`) importa solo `iam.public`.
- Solo `app/composition.py` e i `deps.py` incrociano i moduli per costruire gli oggetti.

---

## 3. Diagramma dei moduli (punto 3)

```mermaid
flowchart LR
  subgraph apps["Moduli applicativi (consumatori)"]
    JOBS["jobs"]
    APPL["applications"]
    EVT["events (TicketCloud)"]
  end
  subgraph iam["iam (SEMPRE nostro)"]
    IPUB["public.py<br/>AuthenticatedIdentity, Principal, CompanyContext,<br/>require_permission, PermissionDeclaration,<br/>AccessTokenValidator, IdentityRegistration"]
    ISVC["IAM services<br/>(IdentityService, MembershipService, AccessResolver)"]
    IDB[("identities, companies, memberships,<br/>roles, permissions, role_permissions,<br/>membership_roles, external_identity_links")]
  end
  subgraph auth["auth (provider LOCALE, sostituibile)"]
    ASVC["AuthService"]
    ADIR["LocalIdentityDirectory"]
    JWT["JwtTokenProvider<br/>(validator + issuer + refresh reader)"]
    ARG["Argon2PasswordHasher"]
    ADB[("credentials, refresh_tokens")]
  end
  OIDC["OidcTokenValidator<br/>(FUTURO, Entra)"]
  COMP["composition.py<br/>sceglie gli adapter in base a AUTH_MODE<br/>registra i permessi dei moduli in iam"]

  JOBS --> IPUB
  APPL --> IPUB
  EVT --> IPUB
  ISVC --> IDB
  IPUB --> ISVC
  ADIR --> IPUB
  ASVC --> ADIR
  ASVC --> ADB
  ASVC --> JWT
  ASVC --> ARG
  COMP -. "local" .-> JWT
  COMP -. "oidc" .-> OIDC
  COMP -. "permessi dichiarati" .-> IPUB
```

Frecce: dipendenze consentite. Tratteggiate: scelte della composition root, non `if` nella logica. Nessuna freccia da `iam` verso `auth` o verso i moduli applicativi.

---

## 4. Modello concettuale completo (livello A)

### 4.1 Entità e responsabilità

| Entità | Modulo | Responsabilità | Campi principali |
|---|---|---|---|
| **Identity** | iam | persona applicativa, stabile, indipendente da azienda e provider | `id` (UUID), `email` (contatto, unica), `status` (`active`/`disabled`), `created_at` |
| **Company** | iam | tenant applicativo | `id`, `name`, `status`, `created_at` |
| **Membership** | iam | "questa persona appartiene a questa azienda" | `id`, `identity_id`, `company_id`, `status` (`active`/`revoked`), `created_at`, `revoked_at` |
| **Role** | iam | ruolo **di una specifica azienda** | `id`, `company_id`, `key` (es. `owner`), `name`, `is_system` |
| **MembershipRole** | iam | ruolo assegnato a una Membership | `membership_id`, `role_id`, `company_id`, `assigned_at` |
| **Permission** | iam | operazione autorizzabile, dichiarata dai moduli | `key` (es. `jobs.create`), `description`, `declared_by` |
| **RolePermission** | iam | permesso concesso a un ruolo | `role_id`, `permission_key` |
| **ExternalIdentityLink** | iam | collega un utente del provider alla nostra Identity | `issuer`, `subject` (`oid` per Entra), `identity_id` |
| **Credential** | auth | credenziale locale | `identity_id`, `password_hash` |
| **RefreshToken** | auth | sessione locale | `jti`, `identity_id`, date, `revoked_at` |

### 4.2 Relazioni e cardinalità

| Relazione | Cardinalità | Tabella ponte |
|---|---|---|
| Identity ↔ Company | molti-a-molti | `memberships` |
| Membership ↔ Role | molti-a-molti | `membership_roles` |
| Role ↔ Permission | molti-a-molti | `role_permissions` |
| Company → Role | uno-a-molti (ogni ruolo appartiene a una sola azienda) | FK `roles.company_id` |
| Identity → ExternalIdentityLink | uno-a-molti | FK |
| Identity → Credential | uno-a-zero-o-uno (solo in modalità locale) | FK |
| Identity → RefreshToken | uno-a-molti | FK |

### 4.3 Diagramma Entity-Relationship (punto 2)

```mermaid
erDiagram
  IDENTITY ||--o{ MEMBERSHIP : "ha"
  COMPANY  ||--o{ MEMBERSHIP : "ha"
  COMPANY  ||--o{ ROLE : "definisce"
  MEMBERSHIP ||--o{ MEMBERSHIP_ROLE : "riceve"
  ROLE ||--o{ MEMBERSHIP_ROLE : "assegnato in"
  ROLE ||--o{ ROLE_PERMISSION : "concede"
  PERMISSION ||--o{ ROLE_PERMISSION : "concesso da"
  IDENTITY ||--o{ EXTERNAL_IDENTITY_LINK : "collegata a"
  IDENTITY ||--o| CREDENTIAL : "ha (solo locale)"
  IDENTITY ||--o{ REFRESH_TOKEN : "ha (solo locale)"

  IDENTITY {
    string id PK
    string email UK "contatto, NON chiave di collegamento"
    string status "active|disabled"
    datetime created_at
  }
  COMPANY {
    string id PK
    string name
    string status "active|suspended"
    datetime created_at
  }
  MEMBERSHIP {
    string id PK
    string identity_id FK
    string company_id FK
    string status "active|revoked"
    datetime revoked_at
  }
  ROLE {
    string id PK
    string company_id FK
    string key
    string name
    bool is_system
  }
  MEMBERSHIP_ROLE {
    string membership_id PK_FK
    string role_id PK_FK
    string company_id FK "uguale su membership e role"
  }
  PERMISSION {
    string key PK "es. jobs.create"
    string description
    string declared_by "modulo"
  }
  ROLE_PERMISSION {
    string role_id PK_FK
    string permission_key PK_FK
  }
  EXTERNAL_IDENTITY_LINK {
    string issuer PK
    string subject PK "oid per Entra"
    string identity_id FK
  }
  CREDENTIAL {
    string identity_id PK_FK
    string password_hash
  }
  REFRESH_TOKEN {
    string jti PK
    string identity_id FK
    datetime expires_at
    datetime revoked_at
  }
```

### 4.4 Vincoli di database (elenco completo)

| # | Vincolo | Come | Cosa impedisce |
|---|---|---|---|
| V1 | `identities.email` unica (minuscola) | `UNIQUE` | due persone con la stessa email |
| V2 | una sola Membership per coppia persona-azienda | `UNIQUE(identity_id, company_id)`; la revoca cambia `status`, non cancella | duplicati; la riammissione riattiva la riga |
| V3 | un ruolo per chiave e azienda | `UNIQUE(company_id, key)` | due `owner` nella stessa azienda |
| V4 | **coerenza tenant Membership-Role** | `memberships` e `roles` espongono `UNIQUE(id, company_id)`; `membership_roles` ha `company_id` e **due FK composte**: `(membership_id, company_id) → memberships(id, company_id)` e `(role_id, company_id) → roles(id, company_id)` | assegnare a una Membership di Cinema Milano un ruolo di Teatro Roma: il database lo rifiuta anche se il codice sbaglia |
| V5 | FK sui permessi | `role_permissions.permission_key → permissions.key` | permessi inesistenti |
| V6 | ponti senza duplicati | PK composte | stessa assegnazione due volte |
| V7 | un utente esterno, un solo collegamento | `PK(issuer, subject)` | lo stesso `oid` agganciato a due persone |
| V8 | stati ammessi | `CHECK(status IN (...))` | valori inventati |
| V9 | cancellazioni sicure | `ON DELETE RESTRICT` sulle FK di iam (si revoca, non si cancella) | perdere la storia degli accessi |

Nota tecnica: SQLite non applica le FK se non si esegue `PRAGMA foreign_keys=ON` a ogni connessione; `engine_options` lo farà e un test lo prova. PostgreSQL le applica sempre.

### 4.5 Cosa garantisce il database e cosa la logica

| Regola | Database | Logica applicativa |
|---|---|---|
| unicità email, Membership, ruolo, collegamento esterno | **sì** | gestisce l'errore e risponde 409 |
| Membership e Role della **stessa azienda** | **sì** (V4) | verifica anch'essa, per dare un errore chiaro |
| una Membership revocata non dà accesso | no | **sì**: `AccessResolver` considera solo `status='active'` |
| un utente non si assegna ruoli | no | **sì**: serve il permesso `iam.members.manage` |
| non si concede ciò che non si possiede | no | **sì**: regola anti-escalation (§8) |
| non si toglie l'ultimo `owner` | no | **sì** |
| l'utente opera solo per aziende a cui appartiene | no | **sì**: Membership verificata a ogni richiesta |
| i dati di un modulo sono filtrati per azienda | no (in futuro: Row Level Security su PostgreSQL, Fase 2, opzionale) | **sì**: ogni repository richiede `company_id` |

Principio: **il database blocca le incoerenze strutturali; la logica applica le regole di business.** Le due difese si sommano.

---

## 5. Principal, contesto aziendale e autorizzazione (punto 5)

### 5.1 Tre livelli, non due

| Livello | Chi lo produce | Contenuto | Si fida del client? |
|---|---|---|---|
| `AuthenticatedIdentity` | `AccessTokenValidator` (adapter del provider) | `issuer`, `subject`, `scopes`, `expires_at` | no: firma verificata |
| `Principal` | `iam` (`IdentityService.resolve`) | `identity_id` (la persona nostra, `active`) | no: letta dal database |
| `CompanyContext` | `iam` (`AccessResolver.resolve_context`) | `principal`, `company_id`, `membership_id`, `roles`, `permissions` (insieme congelato per questa richiesta) | **no**: l'azienda chiesta è verificata |

Distinguere `Principal` da `CompanyContext` è utile: l'identità esiste anche quando non c'è un'azienda scelta (es. l'elenco delle mie aziende), mentre le operazioni sui dati richiedono sempre un `CompanyContext`. I moduli applicativi ricevono solo il `CompanyContext`.

### 5.2 Come si sceglie l'azienda (meccanismo sicuro)

1. Il client invia `X-Company-Id: <uuid>` insieme al token. **È solo una richiesta**, non un'informazione affidabile.
2. `AccessResolver` cerca una Membership **attiva** per `(identity_id, company_id)`. Se non c'è: **403** (stessa risposta sia se l'azienda non esiste, sia se non vi appartiene: nessun modo di scoprire quali aziende esistono).
3. Carica i ruoli di quella Membership e l'unione dei permessi dei ruoli.
4. Compatibilità con la Bacheca: se l'intestazione manca **e** la persona ha **esattamente una** Membership attiva, si usa quella. Con zero o più di una: **400** `company_context_required`.
5. L'azienda **non** è mai nel token: così non si può usare un token per un'altra azienda e non si hanno permessi obsoleti incollati nel token.
6. I moduli non leggono mai un `company_id` dal corpo o dall'URL per decidere l'accesso: usano `context.company_id`. Un `company_id` presente nel percorso (`/companies/{id}/jobs`) viene confrontato con il contesto e, se diverso, risponde 403.

### 5.3 Autorizzazione basata sui permessi

Il modulo applicativo scrive:

```python
@router.post("/jobs")
def create_job(ctx: CompanyContext = Depends(require_permission("jobs.create")), ...):
    service.create(company_id=ctx.company_id, ...)
```

`require_permission` è una dipendenza FastAPI fornita da `iam.public`. Se il permesso manca: **403**. **Deny-by-default**: nessun permesso = nessun accesso; un permesso mai dichiarato non è mai concesso.

Ordine delle verifiche (punto 5 della richiesta):

1. valida il token → 2. `AuthenticatedIdentity` → 3. `Principal` (la persona deve essere `active`) → 4. azienda richiesta → 5. Membership attiva → 6. ruoli → 7. permessi effettivi → 8. consenti o rifiuta (401 se i passi 1-3 falliscono, 400/403 per i passi 4-8).

Il controllo sulle **risorse specifiche** resta del modulo: `jobs` verifica che l'annuncio appartenga a `ctx.company_id` (query con `WHERE id=? AND company_id=?`). IAM dice "puoi creare annunci per questa azienda"; non sa quale annuncio è di chi.

### 5.4 Come i moduli dichiarano i permessi senza dipendenze inverse

`iam` non importa `jobs`. Ogni modulo applicativo espone in un proprio file `permissions.py` (importabile solo da `composition.py`) una lista di `PermissionDeclaration(key, description)`; `composition.py` la passa a `iam.public.register_permissions(...)` all'avvio. Esempio:

```python
# jobs/permissions.py
JOBS_CREATE = PermissionDeclaration("jobs.create", "Pubblicare annunci")
JOBS_UPDATE = PermissionDeclaration("jobs.update", "Modificare annunci")
JOBS_DELETE = PermissionDeclaration("jobs.delete", "Eliminare annunci")
APPLICATIONS_READ = PermissionDeclaration("applications.read", "Vedere le candidature")
```

All'avvio il catalogo viene sincronizzato (aggiunge i nuovi permessi; non cancella mai quelli esistenti). La dipendenza va `composition → jobs` e `composition → iam`, mai `iam → jobs`. Convenzione dei nomi: `<modulo>.<azione>` (`jobs.create`, `ticket.validate`).

Ruolo di default: alla creazione di un'azienda, `iam` crea nel tenant il ruolo di sistema `owner` con **tutti i permessi del catalogo in quel momento**. Quando un modulo aggiunge un permesso, la sincronizzazione lo concede ai ruoli `owner` esistenti. Altri ruoli (Staff Manager, Ticket Validator...) sono dati dell'azienda, creati da una futura interfaccia admin (livello D) o da dati di prova.

---

## 6. Isolamento tra tenant (punto 8)

| Rischio (elenco della richiesta) | Difesa |
|---|---|
| Operare per un'azienda a cui non si appartiene | Membership attiva verificata a ogni richiesta (§5.2); 403 uniforme |
| Una Membership con ruoli di un'altra azienda | FK composte V4 + controllo nel servizio |
| Permessi di un'azienda usati in un'altra | i permessi si calcolano **per Membership**, quindi per azienda; non esiste un insieme globale per persona |
| Auto-assegnarsi ruoli o permessi | serve `iam.members.manage`; anti-escalation (§8) |
| Membership revocata che dà ancora accesso | ruoli e permessi letti dal database a ogni richiesta, non dal token |
| Manipolare gli id nelle richieste HTTP | i moduli usano solo `ctx.company_id`; query sempre filtrate; risorse di un altro tenant → **404** (non 403: non si rivela che esistono) |

Principi: **minimo privilegio** (un'azienda nuova ha solo `owner` per il suo fondatore, nessun altro permesso), **deny-by-default**, nessun superutente implicito.

**Revoca e dati obsoleti.** Il token contiene solo l'identità (1 ora): non c'è nulla di "vecchio" da revocare lì dentro. Ruoli e permessi si leggono dal database a ogni richiesta (una query con join, indicizzata). Se in futuro si aggiungesse una cache, regole obbligatorie: durata breve (≤ 60 s), invalidazione esplicita quando cambiano Membership/ruoli/permessi, e nessun permesso mai dentro il token. Una Identity `disabled` è rifiutata anche con token valido.

**Difesa in più (rinviata, Fase 2):** Row Level Security di PostgreSQL con `company_id` impostato per sessione. Non ora: aggiunge complessità e non si può provare con SQLite.

---

## 7. Porte e adapter (punto 5 della richiesta di consegna)

### Definite da `iam` (consumatore)
| Porta | Contratto | Adapter oggi | Adapter futuro |
|---|---|---|---|
| `AccessTokenValidator` | `validate(token) -> AuthenticatedIdentity`; solleva `InvalidToken`/`ExpiredToken` | `JwtTokenProvider` (HS256) | `OidcTokenValidator` (RS256, JWKS in cache con refresh su `kid` sconosciuto; firma, issuer esatto, audience, `ver == "2.0"`, scadenza, rifiuto ID token; vedi §15) |
| `IdentityRepository`, `CompanyRepository`, `MembershipRepository`, `RoleRepository`, `PermissionRepository` | persistenza | SQL + finti | SQL (o database di un servizio) |
| `IdentityRegistration` (esposta in `public.py`) | `register_owner(email, company_name) -> RegisteredOwner(identity_id, company_id)`; **non fa commit** | `IdentityService` | chiamata HTTP, se `iam` diventa servizio |

### Definite da `auth` (solo provider locale)
| Porta | Contratto |
|---|---|
| `PasswordHasher` | `hash`, `verify`, `verify_dummy` (già esiste) |
| `TokenIssuer` | `issue_access_token(identity_id)`, `issue_refresh_token(identity_id)`, `access_ttl_seconds` |
| `RefreshTokenReader` | `read_refresh_token(token) -> RefreshClaims(identity_id, jti)` |
| `CredentialRepository`, `RefreshTokenRepository` | persistenza, come ora con `identity_id` |
| `IdentityDirectory` | `register_owner(...)`, `find_identity_by_email(...)`; l'adapter `LocalIdentityDirectory` chiama `iam.public` |

`JwtTokenProvider` resta **una classe** che soddisfa tre `Protocol` (validator, issuer, reader): nessun duplicato e nessun adapter è costretto a implementare ciò che non gli compete (Interface Segregation).

### Condivisa
`UnitOfWork` (porta in `core`, un `commit`/`rollback` su una sessione per richiesta). I repository di `auth` e di `iam` ricevono **la stessa sessione** dalla composition root; i repository fanno solo `flush`, commit lo decide il service chiamante.

### Ricapitolando chi fa cosa nella richiesta
`get_current_context` (in `iam/deps.py`): `AccessTokenValidator` → `IdentityService.resolve` → `AccessResolver.resolve_context` → `CompanyContext`. `require_permission(p)` costruisce sopra questa dipendenza.

---

## 8. Regole di sicurezza della gestione ruoli (anti-escalation)

Implementate **nel servizio** (`MembershipService`) e testate ora, anche se l'interfaccia HTTP admin arriva più tardi (livello D):

1. Assegnare/revocare un ruolo richiede `iam.members.manage` nel `CompanyContext`.
2. **Non si concede ciò che non si possiede:** si può assegnare un ruolo solo se i suoi permessi sono un sottoinsieme dei propri.
3. Non ci si modifica da soli ruoli o Membership.
4. Il ruolo assegnato deve avere lo stesso `company_id` della Membership (altrimenti errore, oltre al vincolo V4).
5. L'ultimo `owner` attivo di un'azienda non può essere rimosso né revocato.
6. Modificare i permessi di un ruolo richiede `iam.roles.manage` e vale per l'azienda proprietaria del ruolo; i ruoli `is_system` non si modificano.
7. Ogni modifica avviene in una transazione; gli effetti si vedono alla richiesta successiva (nessuna cache).

---

## 9. Esempio concreto (punto 7)

Persone: Mario Rossi (M), Luca Bianchi (L), Anna Verdi (A). Aziende: Cinema Milano (CM), Teatro Roma (TR).

**`memberships`**

| id | identità | azienda | stato |
|---|---|---|---|
| m1 | M | CM | active |
| m2 | M | TR | active |
| m3 | L | CM | active |
| m4 | A | CM | active |
| m5 | A | TR | active |

**`roles`** (ogni ruolo appartiene a UNA azienda)

| id | azienda | key | permessi |
|---|---|---|---|
| r1 | CM | staff_manager | `iam.members.manage`, `report.read` |
| r2 | CM | data_manager | `report.read`, `data.export` |
| r3 | CM | ticket_validator | `ticket.validate`, `ticket.read` |
| r4 | CM | administrator | tutti i permessi del catalogo |
| r5 | TR | ticket_validator | `ticket.validate`, `ticket.read` |
| r6 | TR | staff_manager | `iam.members.manage`, `report.read` |

**`membership_roles`**

| membership | ruolo | note |
|---|---|---|
| m1 (M-CM) | r1, r2, r3 | tre ruoli nella stessa azienda |
| m2 (M-TR) | r5 | ruolo diverso in un'altra azienda |
| m3 (L-CM) | r4 | |
| m4 (A-CM) | r3 | |
| m5 (A-TR) | r6 | |

**Cosa ne segue**
- Mario con `X-Company-Id = CM`: permessi = unione di r1, r2, r3 = `iam.members.manage, report.read, data.export, ticket.validate, ticket.read`.
- Mario con `X-Company-Id = TR`: solo `ticket.validate, ticket.read`. Non può esportare dati a Teatro Roma, anche se può farlo a Cinema Milano.
- Luca con `X-Company-Id = TR`: nessuna Membership → 403.
- Tentativo di inserire `(m4, r6)` (Anna in CM con un ruolo di TR): rifiutato dal database (V4) e dal servizio.
- Revoca di m1: Mario perde subito CM e conserva TR, con lo stesso token.

```mermaid
sequenceDiagram
  participant C as Client (Mario)
  participant G as get_current_context (iam)
  participant V as AccessTokenValidator
  participant R as AccessResolver
  participant M as jobs/events (modulo)
  C->>G: GET /events  Bearer + X-Company-Id: TR
  G->>V: validate(token)
  V-->>G: AuthenticatedIdentity(local, subject=M)
  G->>R: principal(M) + company TR
  R->>R: Membership(M, TR) attiva? sì (m2)
  R->>R: ruoli m2 = r5 → permessi {ticket.validate, ticket.read}
  R-->>G: CompanyContext(M, TR, perms)
  G-->>M: ctx
  M->>M: require_permission("ticket.read") ok → query WHERE company_id = TR
  M-->>C: 200
```

---

## 10. Diagrammi di sequenza (punto 6)

### 10.1 Registrazione locale atomica (una transazione, due moduli)

```mermaid
sequenceDiagram
  participant C as Client
  participant AS as AuthService (auth)
  participant D as LocalIdentityDirectory (auth)
  participant IR as IdentityRegistration (iam.public)
  participant UOW as UnitOfWork (sessione condivisa)
  C->>AS: POST /auth/register {name, email, password}
  AS->>D: register_owner(email, name)
  D->>IR: register_owner(...)
  IR->>IR: crea Identity, Company, ruolo owner (+permessi), Membership, MembershipRole
  IR-->>D: RegisteredOwner (nessun commit)
  AS->>AS: hash(password) → Credential
  AS->>UOW: commit (tutto o niente)
  AS-->>C: 201 {id = company_id, name, email}
```
Se la `Credential` o uno qualsiasi dei passaggi fallisce, `rollback`: non restano né Identity né Company né Membership. Email già usata → 409 (come oggi).

### 10.2 Autenticazione e autorizzazione multi-tenant

```mermaid
sequenceDiagram
  participant C as Client
  participant G as get_current_context
  participant V as AccessTokenValidator (adapter di AUTH_MODE)
  participant I as IdentityService
  participant R as AccessResolver
  C->>G: richiesta + Bearer + X-Company-Id
  G->>V: validate(token)
  alt token non valido o scaduto
    V-->>C: 401
  end
  V-->>G: AuthenticatedIdentity(issuer, subject)
  G->>I: resolve(issuer, subject)
  alt identità sconosciuta o disabled
    I-->>C: 401
  end
  I-->>G: Principal(identity_id)
  G->>R: resolve_context(principal, company_id|None)
  alt nessuna Membership attiva
    R-->>C: 403
  else azienda mancante e più di una Membership
    R-->>C: 400 company_context_required
  end
  R-->>G: CompanyContext(roles, permissions)
  G->>G: require_permission(p)? 403 se manca
  G-->>C: prosegue verso il caso d'uso
```
In modalità `oidc` cambia solo `V` (e `resolve` cerca per `ExternalIdentityLink`): il resto è identico → l'autorizzazione è indipendente dal provider.

### 10.3 Tentativo cross-tenant (negato)

```mermaid
sequenceDiagram
  participant C as Client (Luca, solo CM)
  participant G as get_current_context
  participant R as AccessResolver
  C->>G: GET /events  X-Company-Id: TR
  G->>R: resolve_context(Luca, TR)
  R->>R: Membership(Luca, TR)? assente
  R-->>C: 403 (identico se TR non esistesse)
```

---

## 11. Configurazione e modalità (punti 7 e 8 della richiesta)

| Modalità | `AUTH_MODE` | Richiede | Non richiede |
|---|---|---|---|
| Test | non è un valore di produzione: i test iniettano `FakeAccessTokenValidator` e repository finti con `create_app(...)`/`dependency_overrides` | niente | rete, segreti, cloud |
| Sviluppo locale | `local` | `JWT_SECRET` (min. 32) | Azure |
| Azure (futuro) | `oidc` | issuer, audience, JWKS URL, scope | `JWT_SECRET`, tabelle credenziali |

- La modalità è **esplicita**. `AUTH_MODE=oidc` **senza adapter disponibile impedisce l'avvio** (errore chiaro). Oggi, finché non esiste l'adapter, `oidc` è sempre un errore di avvio. Nessuna modalità "test" in produzione: i test non possono quindi attivare per errore un finto in un ambiente reale.
- In `oidc` le rotte locali `/auth/register|login|refresh|logout` **non esistono**; `/api/auth/me` sì (la serve `iam`).
- **Nessun fallback automatico verso l'autenticazione locale**, in nessun caso.

### Resilienza rispetto all'Identity Provider (punto 8)
L'indisponibilità di Entra **non** implica rifiutare tutte le richieste: la firma si verifica in locale con le chiavi pubbliche già in cache, quindi un access token ancora valido continua a essere accettato se **tutti** i controlli passano (firma, issuer, audience, `ver`, scadenza, `tenant`/scope). Si rifiutano invece: token scaduti, non verificabili, o firmati con un `kid` sconosciuto che non si riesce a recuperare (JWKS irraggiungibile). Mai fallback al provider locale. Un test del validatore OIDC (futuro) simula "JWKS irraggiungibile" nei tre casi.

---

## 12. Contratti API

| Rotta | Oggi | Dopo |
|---|---|---|
| `POST /api/auth/register` | 201 `{id, name, email}` | invariata (`id` = id azienda) |
| `POST /api/auth/login`, `refresh`, `logout` | invariate | invariate |
| `GET /api/auth/me` | 200 azienda | invariata per chi ha una sola Membership (o invia `X-Company-Id`); con più Membership e senza intestazione: **400** `company_context_required` (decisione D9) |
| `GET /api/iam/memberships` | non esiste | **nuova, additiva**: le aziende a cui appartengo, per scegliere il contesto; non richiede `X-Company-Id` |

`sub` del token diventa l'id **dell'identità**. Conseguenze: i token già emessi non valgono più; il database di sviluppo va ricreato (approvato, "purché non si perdano dati da preservare": oggi il DB è solo di sviluppo). Nessuna migrazione: Alembic arriva in Fase 2.

---

## 13. Strategia di test (punto 9 e punto 11 della richiesta)

### Livelli (invariati)
Unit (dominio, service con finti) · Contract (finto vs reale, parametrizzati) · Integration (SQL su DB su file, due sessioni) · Architecture (AST) · API · Live (server vero).

### Nuovi test, mappati sulla richiesta
| Scenario richiesto | Livello | Note |
|---|---|---|
| Una persona in più aziende | service + SQL | Mario in CM e TR |
| Più persone nella stessa azienda | service + SQL | |
| Più ruoli nella stessa azienda | service + contract | |
| Ruoli diversi in aziende diverse | service | |
| Unione dei permessi di più ruoli | unit del resolver | |
| Revoca di una Membership | service + API | effetto immediato con token valido |
| Revoca di un ruolo | service + API | |
| Modifica dei permessi di un ruolo | service + API | effetto alla richiesta successiva |
| Accesso cross-tenant | API + live | 403, e 404 sulle risorse altrui |
| Ruolo di un'altra azienda | **SQL** (violazione della FK composta) + service | prova doppia: DB e logica |
| Privilege escalation | service | auto-assegnazione, ruolo con permessi superiori, ultimo owner, ruolo di sistema |
| Atomicità della registrazione | service con `FakeUnitOfWork` + **SQL su file** | errore alla Credential → niente righe in `iam` |
| Indipendenza dal provider | API con `FakeAccessTokenValidator` | gli stessi test di autorizzazione passano con validatore finto e JWT locale |
| Catalogo permessi | unit | sincronizzazione idempotente; nessun permesso cancellato; `owner` riceve i nuovi |
| `AUTH_MODE` | config | `oidc` senza adapter non parte; `local` senza segreto non parte; in `oidc` il segreto non serve |
| FK attive su SQLite | integration | `PRAGMA foreign_keys=ON` verificato |

### Consolidamento del backlog della revisione precedente
| Punto | Quando |
|---|---|
| I service non importano `SystemClock` | **S0** |
| Regole più forti su `public.py` e `contracts.py` | **S0** |
| `FakeUnitOfWork` con commit/rollback veri | S3 |
| Fixture unitarie separate da quelle di integrazione | durante S3-S5, senza passo dedicato |
| Concorrenza realmente simultanea su PostgreSQL | Fase 2 |

Mutation check dopo ogni passo di sicurezza (togliere un controllo e vedere il test fallire).

---

## 14. Quattro livelli: cosa si fa adesso (punto 10)

| Livello | Contenuto |
|---|---|
| **A. Modello concettuale** | §4: tutte le entità e relazioni |
| **B. Dati da implementare adesso** | Identity, Company, Membership, Role, Permission, MembershipRole, RolePermission (+ Credential, RefreshToken in `auth`). **Motivo dello scostamento dalla richiesta "predisporre"**: queste sette tabelle costano poco e rifarle dopo (con `jobs` già scritto) costerebbe molto. `ExternalIdentityLink` **non** ora: serve solo con Entra e si aggiunge senza toccare le altre (tabella nuova, nessuna modifica) |
| **C. Necessario alla Bacheca** | la registrazione crea Identity + Company + `owner` + Membership + MembershipRole; l'azienda ha una sola Membership; l'API resta identica |
| **D. Rinviato** | inviti, interfaccia admin e ruoli personalizzati via HTTP, gerarchie di ruoli, ABAC, Entra reale, estrazione di `iam` come servizio, sincronizzazione distribuita, Row Level Security |

Compromesso consapevole: le regole di gestione ruoli (§8) esistono nei service e nei test ora, anche se nessuna rotta HTTP le espone: sono la parte che non si può aggiungere dopo senza rischi.

---

## 15. Compromesso del monolite e futura evoluzione (punto 9)

**Oggi.** La registrazione locale tocca `iam` e `auth` e deve essere atomica. Nel monolite i due moduli usano **la stessa sessione e un solo commit** (nel service di `auth`), con contratto esplicito: `iam.public.IdentityRegistration.register_owner` **non fa commit**. `auth` non conosce tabelle né repository di `iam`; `iam` non conosce `auth`. Compromesso consapevole: i due moduli condividono una transazione, quindi una futura separazione richiede un lavoro.

**Se `iam` diventa un servizio**, serviranno, **solo quando necessari e non prima**:

| Pattern | Serve per |
|---|---|
| Saga (con compensazione) | registrazione distribuita: crea in iam, poi la credenziale; se fallisce, annulla in iam |
| Transactional Outbox | pubblicare l'evento "IdentityRegistered" nella stessa transazione del dato |
| Idempotent Consumer + Inbox | gestire messaggi consegnati più volte |
| Retry con exponential backoff | chiamate tra servizi temporaneamente non disponibili |
| Recovery Worker | riprendere registrazioni rimaste a metà |
| Dead Letter Queue | messaggi che non riescono mai |
| Distributed Tracing | seguire una richiesta tra servizi |

**Se l'autenticazione passa interamente a Entra**, `auth` (locale) può non essere mai estratto come servizio: sparirebbe dalla produzione e resterebbe per sviluppo e test. In quel caso la registrazione tocca solo `iam` (una transazione) e il problema scompare.

---

## 16. Riutilizzo in TicketCloud (punto 10 della consegna)

| Parte | Riutilizzabile? | Come |
|---|---|---|
| `iam` (modello, servizi, guardie, regole anti-escalation, test) | **sì, quasi interamente** | copia del modulo; non contiene nulla di Bacheca |
| `auth` locale | sì, per sviluppo | oppure Entra |
| Dichiarazione dei permessi | sì | TicketCloud ha il suo `permissions.py` (`event.create`, `ticket.validate`...) |
| Ruoli di esempio (Staff Manager, Ticket Validator...) | solo come dati | creati per azienda, non nel codice |
| Architecture test e regole | sì | stesso motore |
| Acquirenti dei biglietti (clienti finali) | **no, non sono Membership** | un'azienda ha staff (Membership) e clienti (altro modulo `customers`): non vanno mischiati in `iam` |

Raccomandazione: **copiare** il modulo quando TicketCloud parte, e trasformarlo in libreria condivisa solo quando due progetti lo usano davvero e l'interfaccia è stabile. Una libreria prematura obbliga a versionare un contratto ancora in movimento.

---

## 17. Rischi di overengineering (punto 11 della consegna)

| Rischio | Valutazione | Decisione |
|---|---|---|
| 7 tabelle IAM per un titolare per azienda | pesante per la sola Bacheca; giustificato dall'obiettivo dichiarato (TicketCloud) e dal costo di rifarle | **adesso**, ma senza interfacce |
| Ruoli per azienda (copiati) invece di ruoli globali | più righe, ma abilita FK composte (V4) e personalizzazione | **adesso** (D7) |
| `CompanyContext` come terzo livello | un oggetto in più; evita di mischiare identità e azienda | **adesso** |
| Catalogo permessi dichiarato dai moduli | un meccanismo in più rispetto a costanti nel codice; evita la dipendenza inversa | **adesso**, minimo (lista + sincronizzazione) |
| Cache dei permessi | ottimizzazione senza misure | **no** |
| `ExternalIdentityLink`, JWKS, onboarding | inutili senza Entra | **rinviati** |
| Gerarchie di ruoli, ABAC, RLS, inviti | non richiesti | **rinviati** |
| Saga/Outbox/Inbox | non servono nel monolite | **rinviati** |
| Quattro porte di token (validator, issuer, reader + repository) | classi piccole ma separate | **adesso** (S2), è lo scopo dell'ADR |

Criterio per non esagerare: ogni elemento *adesso* o è richiesto dalla Bacheca, o costa molto di più da aggiungere dopo. Altrimenti è rinviato con la fase indicata.

---

## 18. Piano incrementale rivisto (punto 12)

TDD, ogni passo lascia **tutto verde**, con un report alla fine (file, problema, principio, test, risultati reali, regressioni, decisioni).

| Passo | Contenuto | Dipende dal nuovo modello? | Stato |
|---|---|---|---|
| **S0** | Regole di architettura R-13 (il cuore non importa `SystemClock`/`utcnow`) e R-14 (`public.py`/`contracts.py` solo contratti puri) | no | **FATTO** (80 test architettura) |
| **S1** | `AUTH_MODE` (solo `local`; `oidc` senza adapter = errore all'avvio); `JWT_SECRET` richiesto solo in `local` | no | **FATTO** (`AUTH_MODE` obbligatorio, senza default) |
| **S2** | Porte separate `TokenIssuer`, `AccessTokenValidator`, `RefreshTokenReader`; `AuthenticatedIdentity`; la guardia usa il validatore; `JwtTokenProvider` invariato come classe | no | **FATTO** (nota: le porte stanno ancora in `auth/ports.py`; in S4 `AccessTokenValidator` e `AuthenticatedIdentity` passano a `iam.public`) |
| **S3** | Dentro `auth`: separare `Company` / `Identity` / `Credential`; `sub` = id identità; `FakeUnitOfWork` transazionale; `PRAGMA foreign_keys=ON`; DB ricreato | sì | in attesa |
| **S4** | Estrarre `iam` (Company, Identity, `IdentityService`, `public.py`, `composition.py`, `IdentityRegistration`, `LocalIdentityDirectory`, `/auth/me`) | sì | in attesa |
| **S5a** | **Dominio RBAC puro e finti**: Membership, Role, Permission, regole anti-escalation, `AccessResolver`; nessun database | sì | in attesa |
| **S5b** | **SQL**: tabelle, FK composte V4, repository, contract test finto-vs-SQL, test di violazione dei vincoli | sì | in attesa |
| **S5c** | `CompanyContext`, `require_permission`, `X-Company-Id`, catalogo permessi, ruolo `owner` alla registrazione, `/api/iam/memberships`, test API e cross-tenant | sì | in attesa |
| **S6** | Verifica completa (offline, live, mutazioni), documenti, ADR → accettata, zip | — | in attesa |

Suddivisione: S3 e S4 erano già i passi più grandi; il RBAC (S5) è stato diviso in tre perché ciascun sotto-passo ha un oggetto di verifica distinto (dominio, vincoli del database, HTTP). Dopo S6: rate limiting, documento di progetto, poi `jobs` e `applications` su `iam.public` (permessi `jobs.*`, `applications.*`).

---

## 19. Decisioni nuove da confermare (le prime sei sono già approvate da ChatGPT)

Approvate: D1 due moduli `auth`/`iam`; D2 modello RBAC multi-tenant (al posto di Identity minima); D3 DB di sviluppo ricreato; D4 transazione condivisa, saga rinviata; D5 `AUTH_MODE` esplicito, `/api/auth/me` mantenuto; D6 estrazione di `iam` prima di `jobs`.

| # | Decisione | Proposta |
|---|---|---|
| **D7** | Ruoli: per azienda (copiati dal modello) o globali con deroga | **per azienda**: permette le FK composte e la personalizzazione |
| **D8** | Come si indica l'azienda | intestazione `X-Company-Id`, sempre verificata; con una sola Membership si può omettere |
| **D9** | `/auth/me` con più aziende e senza intestazione | **400** `company_context_required`; nuova `GET /api/iam/memberships` per elencarle |
| **D10** | Email dell'Identity | unica globale, **solo contatto**: non chiave di collegamento con Entra |
| **D11** | Ruolo `owner` | creato alla registrazione, con tutti i permessi del catalogo (sincronizzati quando ne arrivano di nuovi) |
| **D12** | Nome dei permessi | `<modulo>.<azione>` (`jobs.create`); permessi di IAM: `iam.members.manage`, `iam.roles.manage` |
| **D13** | Regole anti-escalation nei service ora, interfaccia admin rinviata | sì |

---

## 20. Verifica su Microsoft Entra External ID (documentazione Microsoft, novembre 2026)

**Esito: l'architettura è realizzabile.** Il backend valida in locale i token con le chiavi pubbliche del provider, senza contattare Microsoft a ogni richiesta; il client mobile usa Authorization Code + PKCE. Servono tre correzioni (già incorporate sopra) e un prototipo.

### Confermato dalle pagine ufficiali
| Punto | Cosa dice la documentazione | Effetto sul progetto |
|---|---|---|
| Validazione locale | l'API controlla firma, issuer, tenant (`tid`), eventualmente `azp` e `oid`; `scp` per token con utente, `roles` per token applicativi; niente ID token come prova di permesso; libreria consolidata | conferma `AccessTokenValidator`; l'adapter rifiuta gli ID token |
| Chiavi di firma | le librerie le prendono da un indirizzo pubblico; chiavi cablate o aggiornate solo ogni 24 ore possono bloccare l'API dopo una rotazione | cache JWKS con aggiornamento su `kid` sconosciuto |
| `aud` | nei token v2.0 è l'ID client dell'API e va validato | `audience` = ID client della nostra API |
| `sub` | **pairwise**: cambia per ogni applicazione; `oid` resta uguale tra applicazioni dello stesso tenant | **correzione 1**: `ExternalIdentityLink.subject` = `oid` (con issuer/`tid`) |
| Email e nomi | `preferred_username`, `name`, `upn` mutabili e solo per visualizzazione; nessun claim `email` documentato | **correzione 2**: l'email non è chiave né è garantita; l'onboarding raccoglie l'email di contatto |
| Flusso mobile | Authorization Code per app mobili; PKCE raccomandato; implicit sconsigliato | conferma il flusso |
| Endpoint | i tenant esterni usano `https://<sottodominio>.ciamlogin.com/` | discovery e `jwks_uri` letti dal documento OpenID del tenant |
| Versione token | l'esempio ufficiale imposta `accessTokenAcceptedVersion = 2` | il validatore pretende `ver == "2.0"` |
| Costo | gratuito fino a 50.000 utenti attivi al mese; tenant collegato a una sottoscrizione | nessun costo per sviluppo e prove |

### Segnalato solo da forum (da verificare con un token vero)
- Il formato dell'issuer **può variare** (`ciamlogin.com` oppure `login.microsoftonline.com`, e `sts.windows.net` per token v1). **Correzione 3**: issuer configurato esatto e confrontato con quello del tuo tenant; mai confronto parziale, mai più issuer di default.
- Lo scope sbagliato produce un token con `aud` = Microsoft Graph. Lo scope va chiesto come `api://<id-client-api>/<nome-scope>`.
- Le chiavi del tenant esterno sono diverse da quelle di `login.microsoftonline.com`: usare il `jwks_uri` del tenant esterno.

### Non verificato
- **Flutter**: nessun SDK ufficiale Microsoft trovato; plugin della community (`msal_auth`, dichiarati per Entra ID/B2C, supporto esplicito dei tenant esterni non risultante) e il pacchetto generico `flutter_appauth`. **Serve un prototipo** del login dal telefono prima di impegnarsi.
- Ruoli applicativi, durata esatta dei token, logout nei tenant esterni.
- Emulatore ufficiale per lo sviluppo locale: non trovato. Strategia di test: chiavi RSA generate nel test e JWKS finto. In Fase 2 si potrebbe aggiungere in Docker un provider OIDC di prova (mia proposta, non una fonte).

### Effetto sul piano
Nessun passo S0-S6 cambia. In Fase 4 (Azure): `OidcTokenValidator`, tabella `external_identity_links`, onboarding al primo accesso (creazione di Identity + Company + Membership collegate a `oid`), mappatura scope → permessi, prototipo Flutter.

---

## Nota di stato (aggiunta il 2026-11-29)

Decisione successiva (ADR 0006): EMA e TicketCloud sono progetti indipendenti, biforcati dalla base S2 (tag `foundation-s2` da creare, a cura dello studente, sul punto S2).

- **Per EMA** restano valide e realizzate le parti S0 (R-13, R-14), S1 (`AUTH_MODE` esplicito) e S2 (porte dei token separate, `AuthenticatedIdentity`). `Company` continua a rappresentare l'account aziendale (email e `password_hash` restano in `Company`); non si introducono Identity, Membership, RBAC, modulo `iam` né Entra.
- **Per TicketCloud** questa proposta (S3–S6, modello RBAC multi-tenant, `CompanyContext`, Entra) resta il punto di partenza da valutare e approvare separatamente.
- Il punto di §18 sulle porte che in S4 passerebbero a `iam.public` **non si applica a EMA**: in EMA l'interfaccia pubblica di Auth è `auth/public.py` (`AuthenticatedCompany`) più la guardia `auth/guards.py` (`require_company`).
- Il claim `tenant_id` dell'access token resta invariato: oggi vale come `company_id`, nessun componente lo legge; la sua revisione è rinviata a TicketCloud.
