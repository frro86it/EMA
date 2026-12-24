"""Test di CONTRATTO di ApplicationRepository: gli stessi scenari sul repository FINTO e su quello SQL.

Che cosa prova: salvare e rileggere candidature; ordine dal più recente con spareggio per id; paginazione; filtro per annuncio
(fatto dal database); copie e non riferimenti; rifiuto di una candidatura per un annuncio inesistente (chiave esterna
applications.job_id -> jobs.id); chiave del curriculum univoca. Il finto in tests/fakes.py deve comportarsi come il database vero.
Livello: C (contratto). Scenari: R6/R7 (ARC-01..11). Come eseguirlo:  pytest tests/test_application_repository_contract.py -v
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session

from app.modules.applications.domain import Application, DataInconsistency
from app.modules.applications.sql_models import ApplicationRow
from app.modules.applications.sql_repository import SQLApplicationRepository, SQLUnitOfWork, _to_entity, _to_row
from app.modules.auth.domain import Company
from app.modules.auth.sql_repository import SQLCompanyRepository
from app.modules.jobs.domain import Job
from app.modules.jobs.sql_repository import SQLJobRepository
from tests.fakes import FakeApplicationRepository, FakeCompanyRepository, FakeJobRepository

T0 = datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc)


class Env:
    def __init__(self, apps, add_job, commit):
        self.apps, self._add_job, self.commit = apps, add_job, commit
        self._n = 0

    def job(self) -> str:
        self._n += 1
        return self._add_job(self._n)


@pytest.fixture(params=["fake", "sql"])
def env(request, file_engine):
    if request.param == "fake":
        companies = FakeCompanyRepository()
        jobs = FakeJobRepository(companies)
        company = Company.create("Acme", "a@acme.it", "h", T0)
        companies.add(company)

        def add_job(n):
            j = Job.create(company.id, f"Annuncio {n}", "Descrizione", T0)
            jobs.add(j)
            return j.id

        yield Env(FakeApplicationRepository(jobs), add_job, lambda: None)
    else:
        with Session(file_engine) as session:
            company = Company.create("Acme", "a@acme.it", "h", T0)
            SQLCompanyRepository(session).add(company)

            def add_job(n):
                j = Job.create(company.id, f"Annuncio {n}", "Descrizione", T0)
                SQLJobRepository(session).add(j)
                return j.id

            yield Env(SQLApplicationRepository(session), add_job, SQLUnitOfWork(session).commit)


def application(job_id, minutes=0, key=None, email="mario@example.com") -> Application:
    a = Application.create(job_id, "Mario", "Rossi", email, key or f"{minutes:032x}", 1234, T0 + timedelta(minutes=minutes))
    return a


def test_added_application_can_be_read_back_by_id(env):
    """ARC-01. Input: add, commit, get_by_id. Atteso: un'Application di dominio con tutti i campi uguali (data con fuso UTC)."""
    a = application(env.job())
    env.apps.add(a)
    env.commit()
    found = env.apps.get_by_id(a.id)
    assert isinstance(found, Application) and found == a and found.created_at.tzinfo is not None


def test_unknown_id_is_none(env):
    """ARC-02. Input: get_by_id di un id mai salvato. Atteso: None."""
    assert env.apps.get_by_id("non-esiste") is None


def test_an_application_for_a_missing_job_is_rejected(env):
    """ARC-03. Input: add di una candidatura per un annuncio inesistente. Atteso: DataInconsistency (chiave esterna
    applications.job_id -> jobs.id): nessun riferimento orfano può entrare nel database."""
    with pytest.raises(DataInconsistency):
        env.apps.add(application("annuncio-che-non-esiste"))


def test_list_is_newest_first_with_a_stable_tiebreak(env):
    """ARC-04. Input: tre candidature a istanti diversi e due allo stesso istante. Atteso: dal più recente; a parità
    d'istante, ordine stabile per id decrescente."""
    job = env.job()
    older, newer = application(job, 1), application(job, 5)
    tie_a, tie_b = application(job, 3, key="1" * 32), application(job, 3, key="2" * 32)
    for a in (older, tie_a, newer, tie_b):
        env.apps.add(a)
    env.commit()
    listed = env.apps.list_by_job(job, 10, 0)
    expected = [newer] + sorted([tie_a, tie_b], key=lambda x: x.id, reverse=True) + [older]
    assert [a.id for a in listed] == [a.id for a in expected]


def test_list_only_returns_the_applications_of_that_job(env):
    """ARC-05. Input: candidature per due annunci. Atteso: l'elenco di un annuncio contiene solo le sue (filtro del database)."""
    j1, j2 = env.job(), env.job()
    a1, a2 = application(j1, 1), application(j2, 2)
    env.apps.add(a1)
    env.apps.add(a2)
    env.commit()
    assert [a.id for a in env.apps.list_by_job(j1, 10, 0)] == [a1.id]
    assert [a.id for a in env.apps.list_by_job(j2, 10, 0)] == [a2.id]
    assert env.apps.list_by_job("altro", 10, 0) == []


def test_pagination_with_limit_and_offset(env):
    """ARC-06. Input: 5 candidature, pagine da 2. Atteso: pagine [5,4], [3,2], [1]; offset oltre la fine = lista vuota."""
    job = env.job()
    for i in range(1, 6):
        env.apps.add(application(job, i))
    env.commit()
    pages = [[a.created_at.minute for a in env.apps.list_by_job(job, 2, o)] for o in (0, 2, 4)]
    assert pages == [[5, 4], [3, 2], [1]]
    assert env.apps.list_by_job(job, 2, 10) == []


def test_returned_objects_are_copies(env):
    """ARC-07. Input: si modifica un'Application restituita da get_by_id. Atteso: una nuova lettura restituisce i dati originali."""
    a = application(env.job())
    env.apps.add(a)
    env.commit()
    env.apps.get_by_id(a.id).first_name = "MODIFICATO"
    assert env.apps.get_by_id(a.id).first_name == "Mario"


def test_the_cv_key_is_unique(env):
    """ARC-08. Input: due candidature con la STESSA chiave di curriculum. Atteso: DataInconsistency alla seconda (due
    candidature non possono condividere lo stesso file: cancellarne una lascerebbe l'altra senza curriculum)."""
    job = env.job()
    env.apps.add(application(job, 1, key="e" * 32))
    with pytest.raises(DataInconsistency):
        env.apps.add(application(job, 2, key="e" * 32))


def test_the_same_email_may_apply_twice(env):
    """ARC-09. Input: la stessa email si candida due volte allo stesso annuncio. Atteso: due candidature (nessuna regola di
    unicità in R6: la traccia non la chiede, e senza account non esiste un'identità da proteggere)."""
    job = env.job()
    env.apps.add(application(job, 1))
    env.apps.add(application(job, 2))
    assert len(env.apps.list_by_job(job, 10, 0)) == 2
