"""Test della COMPOSITION ROOT (app/composition.py): `build_api_router()` collega i moduli senza stato globale.

Che cosa prova: il wiring è esplicito (factory e provider), ogni chiamata costruisce un router nuovo, Jobs riceve il
CompanyLookup di Auth (i nomi azienda compaiono davvero), e ripulire `dependency_overrides` non rompe il collegamento
(il wiring di produzione non dipende dagli override dei test).
Livello: integrazione. Scenari: CMP-01..04. Come eseguirlo:  pytest tests/test_composition.py -v
"""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.composition import build_api_router
from app.core.db import get_session
from sqlmodel import Session


def make_app(engine) -> FastAPI:
    application = FastAPI()
    application.include_router(build_api_router())

    def override():
        with Session(engine) as s:
            yield s
    application.dependency_overrides[get_session] = override
    return application


def paths_of(router) -> set[str]:
    """Percorsi esposti da un router, letti dallo schema OpenAPI di un'app che lo include (API pubblica di FastAPI)."""
    application = FastAPI()
    application.include_router(router)
    return set(application.openapi()["paths"])


def test_each_call_builds_a_new_independent_router():
    """CMP-01. Atteso: due chiamate danno due router diversi con le stesse rotte (nessun router globale condiviso)."""
    first, second = build_api_router(), build_api_router()
    assert first is not second
    assert paths_of(first) == paths_of(second)


def test_the_router_exposes_auth_jobs_and_health_under_api():
    """CMP-02. Atteso: tutte le rotte stanno sotto /api e comprendono health, auth e jobs."""
    paths = paths_of(build_api_router())
    assert all(p.startswith("/api/") for p in paths)
    assert {"/api/health", "/api/auth/login", "/api/jobs", "/api/jobs/mine", "/api/jobs/{job_id}"} <= paths


def test_jobs_get_company_names_from_the_auth_contract(memory_engine):
    """CMP-03. Contesto: app costruita SOLO con build_api_router. Passi: registrazione, login, pubblicazione, lettura. Atteso:
    il nome dell'azienda arriva nella risposta degli annunci (Jobs ha ricevuto il CompanyLookup di Auth dalla composition root)."""
    with TestClient(make_app(memory_engine)) as client:
        client.post("/api/auth/register", json={"company_name": "Acme", "email": "a@x.it", "password": "password123"})
        token = client.post("/api/auth/login", json={"email": "a@x.it", "password": "password123"}).json()["access_token"]
        client.post("/api/jobs", json={"title": "t", "description": "d"}, headers={"Authorization": f"Bearer {token}"})
        assert [j["company_name"] for j in client.get("/api/jobs").json()] == ["Acme"]


def test_clearing_dependency_overrides_does_not_break_the_wiring(memory_engine):
    """CMP-04. Input: si svuotano le dependency_overrides (come fa il teardown dei test) e si legge l'elenco con un
    override della sola sessione rimesso dopo. Atteso: il collegamento Jobs -> CompanyLookup funziona ancora: non dipendeva
    da override registrati, ma dai provider passati alle factory."""
    application = make_app(memory_engine)
    with TestClient(application) as client:
        client.post("/api/auth/register", json={"company_name": "Acme", "email": "a@x.it", "password": "password123"})
        token = client.post("/api/auth/login", json={"email": "a@x.it", "password": "password123"}).json()["access_token"]
        override = application.dependency_overrides[get_session]
        application.dependency_overrides.clear()
        application.dependency_overrides[get_session] = override
        r = client.post("/api/jobs", json={"title": "t", "description": "d"}, headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 201 and r.json()["company_name"] == "Acme"
