"""Test del solo ROUTER di Jobs (app/modules/jobs/router.py): il service è una controfigura, l'azienda autenticata è decisa dal test.

Che cosa prova ciò che il router fa da solo: tradurre HTTP in chiamate al service, scegliere gli status code, trasformare
gli errori di dominio in errori HTTP, non far uscire campi fuori dal DTO (niente id dell'azienda), rifiutare i body e i
parametri non validi SENZA chiamare il service, e usare come proprietario dell'annuncio SOLO l'azienda del contesto
autenticato (mai un company_id arrivato nel body). Prova anche che `/jobs/mine` non venga catturata da `/jobs/{id}`.
Il database non esiste. La protezione con token vero è provata in test_jobs_api.py e test_route_inventory.py.
Livello: R (router). Scenari: R4/R5 (JRT-01..14). Come eseguirlo:  pytest tests/test_jobs_router.py -v
"""
import logging
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.modules.auth.guards import require_company
from app.modules.auth.public import AuthenticatedCompany
from app.modules.jobs.domain import DataInconsistency, InvalidJob, Job, JobNotFound
from app.modules.jobs.router import build_router
from app.modules.jobs.service import JobView

NOW = datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc)
BODY = {"title": "Cuoco", "description": "Cucina italiana"}


def view(job_id="j-1", company_id="c-1", name="Acme") -> JobView:
    return JobView(Job(job_id, company_id, "Cuoco", "Cucina italiana", NOW), name)


class StubService:
    """Controfigura di JobService: registra le chiamate e può sollevare errori a comando."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.errors: dict[str, Exception] = {}

    def _call(self, name, *args):
        self.calls.append((name, *args))
        if name in self.errors:
            raise self.errors[name]

    def publish(self, company_id, title, description):
        self._call("publish", company_id, title, description)
        return view(company_id=company_id)

    def get(self, job_id):
        self._call("get", job_id)
        return view(job_id)

    def list_public(self, limit, offset):
        self._call("list_public", limit, offset)
        return [view("j-1"), view("j-2", "c-2", "Beta")]

    def list_for_company(self, company_id, limit, offset):
        self._call("list_for_company", company_id, limit, offset)
        return [view("j-9", company_id)]


@pytest.fixture()
def env():
    service = StubService()
    app = FastAPI()
    app.include_router(build_router(lambda: service), prefix="/api")
    app.dependency_overrides[require_company] = lambda: AuthenticatedCompany("c-1")
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, service


def test_publish_returns_201_and_the_public_shape_without_company_id(env):
    """JRT-01. Input: POST /api/jobs valido. Atteso: 201 e SOLO i campi id, title, description, company_name, created_at.
    L'id dell'azienda non esce (nome sì, id no)."""
    client, service = env
    r = client.post("/api/jobs", json=BODY)
    assert r.status_code == 201
    assert set(r.json()) == {"id", "title", "description", "company_name", "created_at"}
    assert r.json()["company_name"] == "Acme"
    assert service.calls == [("publish", "c-1", "Cuoco", "Cucina italiana")]


def test_the_owner_is_the_authenticated_company_not_the_body(env):
    """JRT-02 (rivisto in Fase D, C1). Input: (a) body con il company_id di un'ALTRA azienda e altri campi inattesi;
    (b) body valido. Atteso: (a) 422 e il service NON viene chiamato (prima i campi in più erano ignorati e il test
    si aspettava 201: la decisione approvata era invece di rifiutarli); (b) il service riceve l'azienda del contesto
    autenticato ('c-1'). Il proprietario viene sempre e solo dalla guardia."""
    client, service = env
    r = client.post("/api/jobs", json={**BODY, "company_id": "c-ALTRO", "id": "forzato", "created_at": "2000-01-01T00:00:00Z"})
    assert r.status_code == 422 and service.calls == []
    assert client.post("/api/jobs", json=BODY).status_code == 201
    assert service.calls == [("publish", "c-1", "Cuoco", "Cucina italiana")]


@pytest.mark.parametrize("body", [
    {}, {"title": "Cuoco"}, {"description": "Cucina"},
    {"title": "", "description": "d"}, {"title": "   ", "description": "d"},
    {"title": "t", "description": ""}, {"title": "t", "description": "   "},
    {"title": "t" * 121, "description": "d"}, {"title": "t", "description": "d" * 5001},
    {"title": 5, "description": "d"}, {"title": None, "description": "d"}, {"title": ["a"], "description": "d"},
])
def test_invalid_body_is_422_and_never_reaches_the_service(env, body):
    """JRT-03. Input: body mancante, vuoto, solo spazi, troppo lungo o di tipo sbagliato. Atteso: 422 e il service non
    viene chiamato."""
    client, service = env
    assert client.post("/api/jobs", json=body).status_code == 422
    assert service.calls == []


def test_limits_are_inclusive_at_the_maximum(env):
    """JRT-04. Input: titolo di 120 caratteri e descrizione di 5000. Atteso: 201 (limiti inclusivi)."""
    client, _ = env
    assert client.post("/api/jobs", json={"title": "t" * 120, "description": "d" * 5000}).status_code == 201


def test_domain_invalid_job_is_422(env):
    """JRT-05. Contesto: il dominio rifiuta comunque i dati (difesa in profondità). Atteso: 422, non 500."""
    client, service = env
    service.errors["publish"] = InvalidJob("il titolo non può essere vuoto")
    assert client.post("/api/jobs", json=BODY).status_code == 422


def test_public_list_uses_defaults_and_returns_every_company_name(env):
    """JRT-06. Input: GET /api/jobs senza parametri. Atteso: 200, service chiamato con limit=50 e offset=0, ogni elemento
    con company_name e senza company_id."""
    client, service = env
    r = client.get("/api/jobs")
    assert r.status_code == 200
    assert service.calls == [("list_public", 50, 0)]
    assert [j["company_name"] for j in r.json()] == ["Acme", "Beta"]
    assert all("company_id" not in j for j in r.json())


def test_pagination_parameters_are_passed_through(env):
    """JRT-07. Input: ?limit=10&offset=20. Atteso: il service riceve 10 e 20."""
    client, service = env
    client.get("/api/jobs?limit=10&offset=20")
    assert service.calls == [("list_public", 10, 20)]


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "limit=-1", "limit=abc", "offset=-1", "offset=x",
                                   "offset=10001", "offset=" + "9" * 30])
def test_bad_pagination_is_422_and_never_reaches_the_service(env, query):
    """JRT-08. Input: limit fuori da 1..100 o non numerico, offset negativo o non numerico. Atteso: 422, service non chiamato.
    Il tetto a 100 impedisce di chiedere l'intera bacheca in una volta; il tetto dell'offset (10_000, C2) evita valori patologici."""
    client, service = env
    assert client.get(f"/api/jobs?{query}").status_code == 422
    assert service.calls == []


def test_mine_is_not_swallowed_by_the_detail_route(env):
    """JRT-09. Input: GET /api/jobs/mine. Atteso: viene eseguito l'elenco privato con l'azienda autenticata ('c-1'), NON il
    dettaglio con id 'mine'. L'ordine di dichiarazione delle rotte è parte del comportamento."""
    client, service = env
    r = client.get("/api/jobs/mine?limit=5&offset=1")
    assert r.status_code == 200
    assert service.calls == [("list_for_company", "c-1", 5, 1)]
    assert [j["id"] for j in r.json()] == ["j-9"]


def test_detail_returns_the_job_with_company_name(env):
    """JRT-10. Input: GET /api/jobs/j-1. Atteso: 200 con company_name e senza company_id."""
    client, service = env
    r = client.get("/api/jobs/j-1")
    assert r.status_code == 200 and r.json()["company_name"] == "Acme" and "company_id" not in r.json()
    assert service.calls == [("get", "j-1")]


def test_unknown_job_is_404_with_a_generic_message(env):
    """JRT-11. Contesto: il service dice JobNotFound. Atteso: 404 con un messaggio fisso (non ripete l'id ricevuto)."""
    client, service = env
    service.errors["get"] = JobNotFound("j-x")
    r = client.get("/api/jobs/j-x")
    assert r.status_code == 404 and r.json() == {"detail": "Annuncio non trovato"}


def test_data_inconsistency_is_a_generic_500_and_the_detail_goes_only_to_the_log(env, caplog):
    """JRT-12. Contesto: il service segnala un'incoerenza (azienda mancante). Atteso: 500 con corpo fisso
    {'detail': 'Errore interno'} che NON contiene il dettaglio; il dettaglio è nel log a livello ERROR."""
    client, service = env
    service.errors["get"] = DataInconsistency("azienda/e inesistente/i: ['SEGRETO-ID']")
    with caplog.at_level(logging.ERROR):
        r = client.get("/api/jobs/j-1")
    assert r.status_code == 500 and r.json() == {"detail": "Errore interno"}
    assert "SEGRETO-ID" not in r.text
    assert any("SEGRETO-ID" in record.getMessage() and record.levelno == logging.ERROR for record in caplog.records)


def test_data_inconsistency_on_publish_and_lists_is_also_a_generic_500(env):
    """JRT-13. Contesto: incoerenza durante pubblicazione, elenco pubblico ed elenco privato. Atteso: sempre lo stesso 500 fisso."""
    client, service = env
    for method, call, url in (("publish", client.post, "/api/jobs"), ("list_public", client.get, "/api/jobs"),
                              ("list_for_company", client.get, "/api/jobs/mine")):
        service.errors[method] = DataInconsistency("x")
        r = call(url, json=BODY) if call == client.post else call(url)
        assert r.status_code == 500 and r.json() == {"detail": "Errore interno"}, url


def test_created_at_is_serialized_with_a_timezone(env):
    """JRT-14. Atteso: created_at è una data ISO 8601 con fuso (Z o +00:00): un client Flutter la legge come UTC e non come ora locale."""
    client, _ = env
    value = client.get("/api/jobs/j-1").json()["created_at"]
    assert value.endswith("Z") or value.endswith("+00:00")
