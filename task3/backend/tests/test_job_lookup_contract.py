"""Test di CONTRATTO di JobLookup (jobs/public.py): gli stessi scenari sul finto e sull'adapter SQL.

Che cosa prova: Applications (Fase D) potrà chiedere a Jobs 'questo annuncio esiste?' e 'è di questa azienda?' senza
conoscere tabelle né repository di Jobs. L'appartenenza si decide con UNA query sui due valori insieme (id annuncio E id
azienda): un annuncio altrui è indistinguibile da uno inesistente (nessuna informazione fatta trapelare).
Livello: C (contratto). Scenari: JLK-01..05. Come eseguirlo:  pytest tests/test_job_lookup_contract.py -v
"""
from datetime import datetime, timezone

import pytest
from sqlalchemy import event
from sqlmodel import Session

from app.core.clock import utcnow
from app.modules.auth.domain import Company
from app.modules.auth.sql_repository import SQLCompanyRepository
from app.modules.jobs.domain import Job
from app.modules.jobs.sql_job_lookup import SQLJobLookup
from app.modules.jobs.sql_repository import SQLJobRepository, SQLUnitOfWork
from tests.fakes import FakeCompanyRepository, FakeJobLookup, FakeJobRepository

NOW = datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc)


@pytest.fixture(params=["fake", "sql"])
def env(request, file_engine):
    """(lookup, funzione che crea un'azienda e un suo annuncio e restituisce (company_id, job_id))."""
    if request.param == "fake":
        companies = FakeCompanyRepository()
        jobs = FakeJobRepository(companies)

        def seed(name):
            c = Company.create(name, f"{name}@x.it", "h", utcnow())
            companies.add(c)
            j = Job.create(c.id, "Titolo", "Descrizione", NOW)
            jobs.add(j)
            return c.id, j.id
        yield FakeJobLookup(jobs), seed
    else:
        with Session(file_engine) as session:
            def seed(name):
                c = Company.create(name, f"{name}@x.it", "h", utcnow())
                SQLCompanyRepository(session).add(c)
                j = Job.create(c.id, "Titolo", "Descrizione", NOW)
                SQLJobRepository(session).add(j)
                SQLUnitOfWork(session).commit()
                return c.id, j.id
            yield SQLJobLookup(session), seed


def test_exists_is_true_only_for_a_published_job(env):
    """JLK-01. Input: id di un annuncio salvato e id inesistente. Atteso: True / False."""
    lookup, seed = env
    _, job_id = seed("acme")
    assert lookup.exists(job_id) is True
    assert lookup.exists("non-esiste") is False


def test_belongs_to_company_is_true_for_the_owner(env):
    """JLK-02. Input: annuncio e la sua azienda. Atteso: True."""
    lookup, seed = env
    company_id, job_id = seed("acme")
    assert lookup.belongs_to_company(job_id, company_id) is True


def test_belongs_to_company_is_false_for_another_company(env):
    """JLK-03. Contesto: due aziende, ognuna con un annuncio. Input: l'annuncio di A chiesto per B. Atteso: False (e lo
    stesso False di un annuncio che non esiste: nessuna differenza osservabile)."""
    lookup, seed = env
    a_company, a_job = seed("acme")
    b_company, b_job = seed("beta")
    assert lookup.belongs_to_company(a_job, b_company) is False
    assert lookup.belongs_to_company(b_job, a_company) is False
    assert lookup.belongs_to_company("non-esiste", a_company) is False


def test_belongs_to_company_is_false_for_unknown_company(env):
    """JLK-04. Input: annuncio esistente con un'azienda inesistente o vuota. Atteso: False."""
    lookup, seed = env
    _, job_id = seed("acme")
    assert lookup.belongs_to_company(job_id, "azienda-che-non-esiste") is False
    assert lookup.belongs_to_company(job_id, "") is False


def test_sql_belongs_to_company_is_a_single_query_on_both_values(file_engine):
    """JLK-05 (solo SQL). Input: belongs_to_company. Atteso: UNA sola SELECT che confronta SIA l'id dell'annuncio SIA
    l'id dell'azienda, con valori passati come parametri (non incollati nel testo SQL): non si legge l'annuncio per poi
    controllare l'azienda in Python."""
    with Session(file_engine) as session:
        c = Company.create("acme", "a@x.it", "h", utcnow())
        SQLCompanyRepository(session).add(c)
        j = Job.create(c.id, "Titolo", "Descrizione", NOW)
        SQLJobRepository(session).add(j)
        SQLUnitOfWork(session).commit()
        statements: list[tuple[str, tuple]] = []

        @event.listens_for(file_engine, "before_cursor_execute")
        def _spy(conn, cursor, statement, parameters, context, executemany):
            statements.append((statement, tuple(parameters)))

        assert SQLJobLookup(session).belongs_to_company(j.id, c.id) is True
        event.remove(file_engine, "before_cursor_execute", _spy)
    selects = [(s, p) for s, p in statements if s.lstrip().upper().startswith("SELECT")]
    assert len(selects) == 1
    statement, params = selects[0]
    assert "company_id" in statement and "id" in statement
    assert j.id in params and c.id in params and j.id not in statement and c.id not in statement
