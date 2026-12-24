"""Implementazioni FINTE dei contratti, in memoria: servono ai test del Service.

Restituiscono COPIE degli oggetti, come farebbe un database: se il Service
modifica un token e dimentica di chiamare save(), il test se ne accorge.
"""
import io
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.modules.auth.domain import Company, EmailAlreadyUsed, RefreshToken
from app.modules.auth.public import CompanyInfo
from app.modules.applications.domain import Application, DataInconsistency as ApplicationDataInconsistency
from app.modules.applications.ports import FileTooLarge, StorageUnavailable, StoredFile, StoredFileNotFound
from app.modules.jobs.domain import DataInconsistency, Job
from app.modules.auth.ports import (
    AuthenticatedIdentity, ExpiredToken, InvalidToken, IssuedRefreshToken, RefreshClaims,
)


class FakeCompanyRepository:
    def __init__(self):
        self.items: dict[str, Company] = {}

    def get_by_id(self, company_id):
        c = self.items.get(company_id)
        return replace(c) if c else None

    def find_by_email(self, email):
        c = next((c for c in self.items.values() if c.email == email), None)
        return replace(c) if c else None

    def add(self, company):
        if any(c.email == company.email for c in self.items.values()):
            raise EmailAlreadyUsed()
        self.items[company.id] = replace(company)


class FakeRefreshTokenRepository:
    def __init__(self):
        self.items: dict[str, RefreshToken] = {}

    def get_by_jti(self, jti):
        t = self.items.get(jti)
        return replace(t) if t else None

    def add(self, token):
        self.items[token.jti] = replace(token)

    def save(self, token):
        if token.jti not in self.items:
            raise LookupError(token.jti)
        self.items[token.jti] = replace(token)

    def revoke_if_active(self, jti, when):
        t = self.items.get(jti)
        if t is None or t.is_revoked:
            return False
        self.items[jti] = replace(t, revoked_at=when)
        return True

    def list_active_by_company(self, company_id):
        return [replace(t) for t in self.items.values()
                if t.company_id == company_id and not t.is_revoked]


class FakeCompanyLookup:
    """Finto del contratto pubblico CompanyLookup (auth/public.py). Legge da un FakeCompanyRepository e restituisce
    SOLO id e nome. Registra le chiamate: i test del Service verificano che il recupero sia 'a lotto' (una sola)."""

    def __init__(self, repository: "FakeCompanyRepository"):
        self._repository = repository
        self.calls: list[set[str]] = []

    def find_by_ids(self, company_ids):
        ids = set(company_ids)
        self.calls.append(ids)
        return {c.id: CompanyInfo(company_id=c.id, name=c.name)
                for c in self._repository.items.values() if c.id in ids}


class FakeJobRepository:
    """Finto di JobRepository. Come il database vero: restituisce COPIE, ordina dal più recente e rifiuta un annuncio
    la cui azienda non esiste (la chiave esterna jobs.company_id -> companies.id). Per questo riceve il
    FakeCompanyRepository: è l'unico modo per sapere quali aziende esistono."""

    def __init__(self, companies: "FakeCompanyRepository"):
        self._companies = companies
        self.items: dict[str, Job] = {}

    def add(self, job):
        if job.company_id not in self._companies.items:
            raise DataInconsistency(f"azienda inesistente: {job.company_id}")
        self.items[job.id] = replace(job)

    def get_by_id(self, job_id):
        j = self.items.get(job_id)
        return replace(j) if j else None

    def _newest_first(self, jobs):
        return sorted(jobs, key=lambda j: (j.created_at, j.id), reverse=True)

    def list_all(self, limit, offset):
        return [replace(j) for j in self._newest_first(self.items.values())][offset:offset + limit]

    def list_by_company(self, company_id, limit, offset):
        mine = [j for j in self.items.values() if j.company_id == company_id]
        return [replace(j) for j in self._newest_first(mine)][offset:offset + limit]


class FakeJobLookup:
    """Finto del contratto pubblico JobLookup (jobs/public.py): legge dagli annunci del FakeJobRepository."""

    def __init__(self, jobs: "FakeJobRepository"):
        self._jobs = jobs

    def exists(self, job_id):
        return job_id in self._jobs.items

    def belongs_to_company(self, job_id, company_id):
        job = self._jobs.items.get(job_id)
        return job is not None and job.company_id == company_id


class FakeUnitOfWork:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class FakeClock:
    """Orologio che il test può spostare. Parte da 'adesso' e poi non si muove da solo."""

    def __init__(self):
        self.current = datetime.now(timezone.utc)

    def now(self) -> datetime:
        return self.current

    def set(self, moment: datetime) -> None:
        self.current = moment

    def advance(self, **delta) -> None:
        self.current += timedelta(**delta)


class FakePasswordHasher:
    """Hash finto ma con le stesse proprietà che contano: salato, non reversibile a vista, verificabile.
    Conta quante verifiche 'a vuoto' (verify_dummy) sono state fatte."""

    def __init__(self):
        self.dummy_verifications = 0

    def hash(self, password: str) -> str:
        return f"fake${uuid4().hex[:8]}${password[::-1]}"

    def verify(self, password: str, password_hash: str) -> bool:
        parts = password_hash.split("$")
        return len(parts) == 3 and parts[0] == "fake" and parts[2] == password[::-1]

    def verify_dummy(self, password: str) -> None:
        self.dummy_verifications += 1


class FakeTokenProvider:
    """Token finti: stringhe leggibili che portano tipo, azienda, jti e scadenza. La scadenza si controlla
    con l'orologio iniettato, come fa l'adapter vero."""

    def __init__(self, clock, access_ttl_seconds: int = 3600, refresh_ttl_seconds: int = 7 * 24 * 3600):
        self._clock = clock
        self.access_ttl_seconds = access_ttl_seconds
        self.refresh_ttl_seconds = refresh_ttl_seconds

    def issue_access_token(self, company_id: str) -> str:
        exp = int((self._clock.now() + timedelta(seconds=self.access_ttl_seconds)).timestamp())
        return f"fake-access:{company_id}:{exp}:{uuid4().hex[:6]}"

    def issue_refresh_token(self, company_id: str) -> IssuedRefreshToken:
        jti = str(uuid4())
        expires_at = self._clock.now() + timedelta(seconds=self.refresh_ttl_seconds)
        return IssuedRefreshToken(f"fake-refresh:{company_id}:{jti}:{int(expires_at.timestamp())}", jti, expires_at)

    def validate(self, token: str) -> AuthenticatedIdentity:
        kind, company_id, exp = self._parse(token, "fake-access", 4)[:3]
        self._check_not_expired(exp)
        return AuthenticatedIdentity("local", company_id, (), datetime.fromtimestamp(int(exp), tz=timezone.utc))

    def read_refresh_token(self, token: str) -> RefreshClaims:
        kind, company_id, jti, exp = self._parse(token, "fake-refresh", 4)
        self._check_not_expired(exp)
        return RefreshClaims(company_id=company_id, jti=jti)

    @staticmethod
    def _parse(token: str, kind: str, size: int):
        parts = token.split(":") if isinstance(token, str) else []
        if len(parts) != size or parts[0] != kind:
            raise InvalidToken("token non valido")
        if kind == "fake-access":
            return parts[0], parts[1], parts[2]
        return parts[0], parts[1], parts[2], parts[3]

    def _check_not_expired(self, exp: str) -> None:
        if not exp.isdigit():
            raise InvalidToken("token non valido")
        if int(exp) <= int(self._clock.now().timestamp()):
            raise ExpiredToken("token scaduto")


class FakeAccessTokenValidator:
    """Validatore finto indipendente da ogni formato di token: restituisce l'identità decisa dal test
    (o solleva l'errore deciso dal test). Serve a provare che la guardia HTTP dipende SOLO dalla porta
    AccessTokenValidator e non da JWT, segreti o dal provider di autenticazione."""

    def __init__(self, identity: AuthenticatedIdentity | None = None, error: Exception | None = None):
        self.identity, self.error = identity, error
        self.seen: list[str] = []

    def validate(self, token: str) -> AuthenticatedIdentity:
        self.seen.append(token)
        if self.error is not None:
            raise self.error
        assert self.identity is not None
        return self.identity


class FakeFileStorage:
    """Finto di FileStorage, in memoria. Come l'archivio vero: chiave nuova generata a ogni save, lettura a blocchi con
    limite di dimensione, nessun file parziale se si supera il limite, open su chiave assente = StoredFileNotFound,
    delete idempotente. In più il test può far fallire le operazioni (`fail_save`, `fail_delete`, `fail_open`)
    e leggere cosa è stato fatto (`files`, `saved_keys`, `deleted_keys`)."""

    def __init__(self):
        self.files: dict[str, bytes] = {}
        self.saved_keys: list[str] = []
        self.deleted_keys: list[str] = []
        self.fail_save = self.fail_delete = self.fail_open = False
        self.save_calls = 0
        self._counter = 0

    def save(self, content, max_bytes):
        self.save_calls += 1
        if self.fail_save:
            raise StorageUnavailable("archivio non disponibile (finto)")
        data = bytearray()
        while chunk := content.read(65536):
            data += chunk
            if len(data) > max_bytes:
                raise FileTooLarge(max_bytes)
        self._counter += 1
        key = f"{self._counter:032x}"
        self.files[key] = bytes(data)
        self.saved_keys.append(key)
        return StoredFile(key=key, size=len(data))

    def open(self, key):
        if self.fail_open:
            raise StorageUnavailable("archivio non disponibile (finto)")
        if key not in self.files:
            raise StoredFileNotFound(key)
        return io.BytesIO(self.files[key])

    def delete(self, key):
        if self.fail_delete:
            raise StorageUnavailable("archivio non disponibile (finto)")
        self.deleted_keys.append(key)
        self.files.pop(key, None)


class FakeApplicationRepository:
    """Finto di ApplicationRepository. Come il database vero: COPIE, dal più recente (spareggio per id), rifiuto di una
    candidatura per un annuncio inesistente (chiave esterna) e di una chiave di curriculum già usata (unicità).
    Riceve il FakeJobRepository per sapere quali annunci esistono."""

    def __init__(self, jobs: "FakeJobRepository"):
        self._jobs = jobs
        self.items: dict[str, Application] = {}
        self.fail_add: Exception | None = None

    def add(self, application):
        if self.fail_add is not None:
            raise self.fail_add
        if application.job_id not in self._jobs.items:
            raise ApplicationDataInconsistency(f"annuncio inesistente: {application.job_id}")
        if any(a.cv_key == application.cv_key for a in self.items.values()):
            raise ApplicationDataInconsistency("chiave del curriculum già usata")
        self.items[application.id] = replace(application)

    def get_by_id(self, application_id):
        a = self.items.get(application_id)
        return replace(a) if a else None

    def list_by_job(self, job_id, limit, offset):
        mine = sorted((a for a in self.items.values() if a.job_id == job_id), key=lambda a: (a.created_at, a.id), reverse=True)
        return [replace(a) for a in mine][offset:offset + limit]
