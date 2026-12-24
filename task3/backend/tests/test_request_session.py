"""La SESSIONE SQL è una per richiesta HTTP, condivisa da tutti i componenti coinvolti, e viene sempre chiusa.

Perché esiste (correzione C4 della revisione indipendente): i test dei singoli moduli provano il comportamento
dei pezzi, ma NON dimostravano che, nella stessa richiesta, repository, lookup e Unit of Work ricevano la STESSA
Session. Se non fosse così, un lookup potrebbe leggere fuori dalla transazione in corso, o un Unit of Work potrebbe
fare commit su una sessione diversa da quella usata dal repository.

Come è fatto (e perché prova il wiring di produzione): NON si usa `dependency_overrides` e non si sostituisce nessun
provider. Si rimpiazzano solo i punti di osservazione: l'engine di `app.core.db` (un DB in memoria invece del file) e
la classe `Session` (una sottoclasse che conta commit e chiusure). Le classi SQL costruite dai provider veri vengono
sostituite da sottoclassi identiche che in più ricordano QUALE sessione hanno ricevuto. Il comportamento osservato
(chi riceve quale sessione, quando si chiude) resta quello dei provider di produzione.
Livello: integrazione. Scenari: SES-01..07. Come eseguirlo:  pytest tests/test_request_session.py -v
"""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

import app.core.db as db_module
import app.modules.applications.deps as applications_deps
import app.modules.auth.deps as auth_deps
import app.modules.jobs.deps as jobs_deps
from app.main import app
from app.modules.jobs.sql_repository import SQLJobRepository

ACME = {"company_name": "Acme Srl", "email": "hr@acme.it", "password": "password123"}
JOB = {"title": "Sviluppatore Python", "description": "Backend con FastAPI e SQLite"}

# (modulo dei provider, nome della classe SQL che costruisce, etichetta)
SPIED = [
    (auth_deps, "SQLCompanyRepository", "auth.companies"),
    (auth_deps, "SQLRefreshTokenRepository", "auth.refresh_tokens"),
    (auth_deps, "SQLUnitOfWork", "auth.uow"),
    (auth_deps, "SQLCompanyLookup", "auth.company_lookup"),
    (jobs_deps, "SQLJobRepository", "jobs.repository"),
    (jobs_deps, "SQLUnitOfWork", "jobs.uow"),
    (jobs_deps, "SQLJobLookup", "jobs.lookup"),
    (applications_deps, "SQLApplicationRepository", "applications.repository"),
    (applications_deps, "SQLUnitOfWork", "applications.uow"),
]


@pytest.fixture()
def wired(memory_engine, monkeypatch):
    """L'app VERA, con gli ingressi osservabili. Restituisce client, sessioni create e sessioni ricevute per etichetta."""
    sessions: list = []
    received: dict[str, list] = {label: [] for _, _, label in SPIED}

    class SpySession(Session):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.commits, self.closed = 0, False
            sessions.append(self)

        def commit(self):
            self.commits += 1
            return super().commit()

        def close(self):
            self.closed = True
            return super().close()

    def spy(cls, label):
        class Spy(cls):
            def __init__(self, session, *args, **kwargs):
                received[label].append(session)
                super().__init__(session, *args, **kwargs)
        return Spy

    monkeypatch.setattr(db_module, "engine", memory_engine)    # get_session di produzione apre sessioni su questo engine
    monkeypatch.setattr(db_module, "Session", SpySession)
    for module, name, label in SPIED:
        monkeypatch.setattr(module, name, spy(getattr(module, name), label))
    assert app.dependency_overrides == {}                      # nessun override: si prova il wiring di produzione
    with TestClient(app, raise_server_exceptions=False) as client:
        yield SimpleNamespace(client=client, sessions=sessions, received=received)
    assert app.dependency_overrides == {}


def _login(client) -> dict:
    client.post("/api/auth/register", json=ACME)
    pair = client.post("/api/auth/login", json={"email": ACME["email"], "password": ACME["password"]}).json()
    return {"Authorization": f"Bearer {pair['access_token']}"}


def _forget(w):
    """Dopo il preparativo (registrazione, login) si azzerano le osservazioni: si guarda UNA sola richiesta."""
    w.sessions.clear()
    for received in w.received.values():
        received.clear()


def test_one_request_uses_exactly_one_session_shared_by_all_components(wired):
    """SES-01. Input: POST /api/jobs con token vero (coinvolge: guardia di auth con i suoi repository e Unit of Work,
    CompanyLookup, repository e Unit of Work di jobs). Atteso: in tutta la richiesta viene creata UNA sola sessione e
    TUTTI i componenti elencati hanno ricevuto proprio quella. Se uno ne ricevesse un'altra, il commit del
    Unit of Work non riguarderebbe ciò che il repository ha scritto."""
    headers = _login(wired.client)
    _forget(wired)
    assert wired.client.post("/api/jobs", json=JOB, headers=headers).status_code == 201
    assert len(wired.sessions) == 1
    only = wired.sessions[0]
    for label in ("auth.companies", "auth.refresh_tokens", "auth.uow", "auth.company_lookup", "jobs.repository", "jobs.uow"):
        received = wired.received[label]
        assert received, f"{label} non è stato costruito: il test non prova nulla"
        assert all(s is only for s in received), label


def test_public_listing_shares_one_session_between_repository_and_lookup(wired):
    """SES-02. Input: GET /api/jobs (senza token). Atteso: una sola sessione; il repository degli annunci e il
    CompanyLookup (che dà i nomi delle aziende) hanno ricevuto la stessa istanza: i nomi sono letti nello stesso
    contesto transazionale degli annunci."""
    headers = _login(wired.client)
    wired.client.post("/api/jobs", json=JOB, headers=headers)
    _forget(wired)
    assert wired.client.get("/api/jobs").status_code == 200
    assert len(wired.sessions) == 1
    assert [wired.received["jobs.repository"][0]] == [wired.sessions[0]]
    assert [wired.received["auth.company_lookup"][0]] == [wired.sessions[0]]


def test_different_requests_get_different_sessions(wired):
    """SES-03. Input: due GET /api/jobs consecutive. Atteso: due sessioni distinte (nessuna sessione condivisa tra
    richieste: lo stato di una richiesta non può filtrare in un'altra)."""
    _forget(wired)
    wired.client.get("/api/jobs")
    wired.client.get("/api/jobs")
    assert len(wired.sessions) == 2 and wired.sessions[0] is not wired.sessions[1]


def test_the_session_is_closed_when_the_request_ends(wired):
    """SES-04. Input: una richiesta riuscita (200) e una rifiutata (404). Atteso: al termine ogni sessione creata è
    stata chiusa (nessuna connessione lasciata aperta)."""
    _forget(wired)
    assert wired.client.get("/api/jobs").status_code == 200
    assert wired.client.get("/api/jobs/inesistente").status_code == 404
    assert len(wired.sessions) == 2 and all(s.closed for s in wired.sessions)


def test_the_session_is_closed_even_if_the_endpoint_raises(wired, monkeypatch):
    """SES-05. Contesto: il repository degli annunci solleva un'eccezione imprevista durante la pubblicazione. Atteso: la
    richiesta termina con 500, NULLA è salvato, e la sessione è stata comunque chiusa."""
    headers = _login(wired.client)
    _forget(wired)

    def boom(self, job):
        raise RuntimeError("guasto simulato")

    with monkeypatch.context() as only_here:       # il guasto vale solo per questa richiesta
        only_here.setattr(SQLJobRepository, "add", boom)
        assert wired.client.post("/api/jobs", json=JOB, headers=headers).status_code == 500
    assert len(wired.sessions) == 1 and wired.sessions[0].closed
    assert wired.client.get("/api/jobs").json() == []


def test_lookups_never_commit_on_their_own(wired):
    """SES-06. Input: richieste di sola lettura che passano dai lookup: GET /api/jobs, GET /api/jobs/mine, GET
    /api/jobs/{id}. Atteso: ZERO commit sulle sessioni coinvolte (un lookup è una lettura: non conferma nulla)."""
    headers = _login(wired.client)
    job_id = wired.client.post("/api/jobs", json=JOB, headers=headers).json()["id"]
    _forget(wired)
    assert wired.client.get("/api/jobs").status_code == 200
    assert wired.client.get("/api/jobs/mine", headers=headers).status_code == 200
    assert wired.client.get(f"/api/jobs/{job_id}").status_code == 200
    assert wired.sessions and sum(s.commits for s in wired.sessions) == 0


def test_a_write_commits_exactly_once_through_the_unit_of_work(wired):
    """SES-07. Input: una pubblicazione riuscita. Atteso: esattamente UN commit sulla sessione della richiesta (quello del
    Unit of Work di jobs): né più commit parziali né nessuno."""
    headers = _login(wired.client)
    _forget(wired)
    assert wired.client.post("/api/jobs", json=JOB, headers=headers).status_code == 201
    assert sum(s.commits for s in wired.sessions) == 1


PDF = b"%PDF-1.4\n1 0 obj\n<< >>\nendobj\ntrailer\n<< >>\n%%EOF\n"


def _apply(w, job_id):
    return w.client.post(f"/api/jobs/{job_id}/applications", data={"first_name": "Mario", "last_name": "Rossi", "email": "m@r.it"},
                         files={"cv": ("cv.pdf", PDF, "application/pdf")})


def test_an_application_request_shares_one_session_between_lookup_repository_and_unit_of_work(wired, tmp_path, monkeypatch):
    """SES-08. Input: POST /api/jobs/{id}/applications (invio pubblico: JobLookup di jobs, repository e Unit of Work di
    applications, archivio su cartella temporanea). Atteso: UNA sola sessione per la richiesta, ricevuta da tutti e tre i
    componenti, e UN solo commit. Il lookup di jobs e il repository di applications partecipano alla stessa transazione."""
    from app.core.config import settings
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "cv"))
    headers = _login(wired.client)
    job_id = wired.client.post("/api/jobs", json=JOB, headers=headers).json()["id"]
    _forget(wired)
    assert _apply(wired, job_id).status_code == 201
    assert len(wired.sessions) == 1
    only = wired.sessions[0]
    for label in ("jobs.lookup", "applications.repository", "applications.uow"):
        assert wired.received[label] and all(s is only for s in wired.received[label]), label
    assert only.commits == 1 and only.closed


def test_company_reads_of_applications_share_one_session_and_never_commit(wired, tmp_path, monkeypatch):
    """SES-09. Input: GET dell'elenco, del dettaglio e del curriculum di una candidatura (autenticazione + JobLookup +
    repository). Atteso: per ogni richiesta una sola sessione, condivisa da guardia, lookup e repository, chiusa, e ZERO commit."""
    from app.core.config import settings
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "cv"))
    headers = _login(wired.client)
    job_id = wired.client.post("/api/jobs", json=JOB, headers=headers).json()["id"]
    application_id = _apply(wired, job_id).json()["id"]
    for url in (f"/api/company/jobs/{job_id}/applications", f"/api/company/applications/{application_id}",
                f"/api/company/applications/{application_id}/cv"):
        _forget(wired)
        assert wired.client.get(url, headers=headers).status_code == 200
        assert len(wired.sessions) == 1 and wired.sessions[0].closed and wired.sessions[0].commits == 0, url
        only = wired.sessions[0]
        for label in ("auth.companies", "jobs.lookup", "applications.repository"):
            assert wired.received[label] and all(s is only for s in wired.received[label]), (url, label)
