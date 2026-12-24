"""Test di CONTRATTO di JobRepository: gli stessi scenari sul repository FINTO e su quello SQL.

Che cosa prova: salvare e rileggere annunci, ordine dal più recente, paginazione, filtro per azienda, copie (non
riferimenti), rifiuto di un annuncio senza azienda. Il finto in tests/fakes.py deve comportarsi come il database vero,
altrimenti i test del Service (che usano il finto) non sarebbero affidabili.
Livello: C (contratto). Scenari: R4/R5 (JRC-01..10). Come eseguirlo:  pytest tests/test_job_repository_contract.py -v
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import Session

from app.core.clock import utcnow
from app.modules.auth.domain import Company
from app.modules.auth.sql_repository import SQLCompanyRepository
from app.modules.jobs.domain import DataInconsistency, Job
from app.modules.jobs.sql_models import JobRow
from app.modules.jobs.sql_repository import SQLJobRepository, SQLUnitOfWork, _to_entity, _to_row
from tests.fakes import FakeCompanyRepository, FakeJobRepository

T0 = datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc)


class Env:
    """Repository in prova + modo di creare aziende e confermare, uguale per le due implementazioni."""

    def __init__(self, jobs, add_company, commit):
        self.jobs, self._add_company, self.commit = jobs, add_company, commit

    def company(self, name="Acme") -> str:
        company = Company.create(name, f"{name.lower()}-{utcnow().timestamp()}@x.it", "hash", utcnow())
        self._add_company(company)
        return company.id


@pytest.fixture(params=["fake", "sql"])
def env(request, file_engine):
    if request.param == "fake":
        companies = FakeCompanyRepository()
        yield Env(FakeJobRepository(companies), companies.add, lambda: None)
    else:
        with Session(file_engine) as session:
            yield Env(SQLJobRepository(session), SQLCompanyRepository(session).add, SQLUnitOfWork(session).commit)


def job(company_id, title="Titolo", minutes=0) -> Job:
    return Job.create(company_id, title, "Descrizione", T0 + timedelta(minutes=minutes))


def test_added_job_can_be_read_back_by_id(env):
    """JRC-01. Input: add di un annuncio, commit, get_by_id. Atteso: un Job di dominio con tutti i campi uguali
    (compreso l'istante, con fuso UTC: stesso valore che si è salvato)."""
    c = env.company()
    j = job(c)
    env.jobs.add(j)
    env.commit()
    found = env.jobs.get_by_id(j.id)
    assert isinstance(found, Job)
    assert found == j and found.created_at.tzinfo is not None


def test_unknown_job_gives_none(env):
    """JRC-02. Input: id inesistente. Atteso: None, mai un errore."""
    assert env.jobs.get_by_id("non-esiste") is None


def test_list_all_is_newest_first_and_includes_every_company(env):
    """JRC-03. Contesto: 3 annunci di 2 aziende, pubblicati in momenti diversi. Atteso: list_all li dà dal più recente
    al più vecchio, indipendentemente dall'azienda."""
    a, b = env.company("Acme"), env.company("Beta")
    old, mid, new = job(a, "vecchio", 0), job(b, "medio", 5), job(a, "nuovo", 10)
    for j in (mid, old, new):                       # ordine di inserimento diverso dall'ordine cronologico
        env.jobs.add(j)
    env.commit()
    assert [j.title for j in env.jobs.list_all(limit=10, offset=0)] == ["nuovo", "medio", "vecchio"]


def test_same_instant_gives_a_stable_order(env):
    """JRC-04. Contesto: tre annunci con lo STESSO istante. Atteso: due letture consecutive danno lo stesso ordine
    (spareggio deterministico per id), così la paginazione non salta né ripete annunci."""
    c = env.company()
    for n in range(3):
        env.jobs.add(job(c, f"t{n}", minutes=0))
    env.commit()
    first = [j.id for j in env.jobs.list_all(10, 0)]
    assert first == [j.id for j in env.jobs.list_all(10, 0)]
    assert first == sorted(first, reverse=True)


def test_pagination_with_limit_and_offset(env):
    """JRC-05. Contesto: 5 annunci. Input: pagine da 2. Atteso: 2 + 2 + 1, senza ripetizioni né buchi; una pagina oltre
    la fine è vuota."""
    c = env.company()
    for n in range(5):
        env.jobs.add(job(c, f"t{n}", minutes=n))
    env.commit()
    pages = [[j.title for j in env.jobs.list_all(limit=2, offset=o)] for o in (0, 2, 4, 6)]
    assert pages == [["t4", "t3"], ["t2", "t1"], ["t0"], []]


def test_list_by_company_returns_only_that_company(env):
    """JRC-06. Contesto: annunci di due aziende. Atteso: list_by_company(A) contiene solo quelli di A, più recenti
    prima, e rispetta limit/offset. Per un'azienda senza annunci: lista vuota."""
    a, b, c = env.company("Acme"), env.company("Beta"), env.company("Gamma")
    env.jobs.add(job(a, "a1", 0)), env.jobs.add(job(b, "b1", 1)), env.jobs.add(job(a, "a2", 2))
    env.commit()
    assert [j.title for j in env.jobs.list_by_company(a, 10, 0)] == ["a2", "a1"]
    assert [j.title for j in env.jobs.list_by_company(a, 1, 1)] == ["a1"]
    assert env.jobs.list_by_company(c, 10, 0) == []
    assert env.jobs.list_by_company("id-inesistente", 10, 0) == []


def test_repository_returns_copies(env):
    """JRC-07. Input: si modifica l'oggetto restituito senza salvarlo. Atteso: una nuova lettura mostra il valore
    originale (il repository non restituisce riferimenti interni)."""
    c = env.company()
    j = job(c, "originale")
    env.jobs.add(j)
    env.commit()
    env.jobs.get_by_id(j.id).title = "modificato"
    assert env.jobs.get_by_id(j.id).title == "originale"


def test_job_of_a_missing_company_is_refused_with_a_domain_error(env):
    """JRC-08. Input: add di un annuncio la cui azienda non esiste. Atteso: DataInconsistency (errore di dominio, non
    un errore del database). Nel SQL lo decide la chiave esterna jobs.company_id -> companies.id."""
    with pytest.raises(DataInconsistency):
        env.jobs.add(job("azienda-che-non-esiste"))


def test_sql_rollback_discards_an_added_job(file_engine):
    """JRC-09 (solo SQL). Input: add + flush, poi rollback dell'UnitOfWork. Atteso: l'annuncio non esiste più: il
    repository scrive ma non chiude la transazione, la chiude il UnitOfWork."""
    with Session(file_engine) as session:
        company = Company.create("Acme", "a@x.it", "hash", utcnow())
        SQLCompanyRepository(session).add(company)
        uow = SQLUnitOfWork(session)
        uow.commit()
        repo = SQLJobRepository(session)
        j = job(company.id)
        repo.add(j)
        assert repo.get_by_id(j.id) is not None          # visibile nella stessa transazione
        uow.rollback()
        assert repo.get_by_id(j.id) is None


def test_sql_job_survives_in_another_session_only_after_commit(file_engine):
    """JRC-10 (solo SQL). Input: add + flush senza commit, lettura da un'ALTRA sessione; poi commit e nuova lettura.
    Atteso: prima invisibile, dopo visibile. Prova che il repository non fa commit da solo."""
    with Session(file_engine) as writer, Session(file_engine) as reader:
        company = Company.create("Acme", "a@x.it", "hash", utcnow())
        SQLCompanyRepository(writer).add(company)
        SQLUnitOfWork(writer).commit()
        j = job(company.id)
        SQLJobRepository(writer).add(j)
        assert SQLJobRepository(reader).get_by_id(j.id) is None
        SQLUnitOfWork(writer).commit()
        reader.rollback()                                  # chiude la transazione di lettura precedente
        assert SQLJobRepository(reader).get_by_id(j.id) is not None


def test_sql_mapper_always_gives_utc_dates_with_a_timezone():
    """JRC-11 (solo SQL, sul mapper). Input: una riga con data SENZA fuso (come la restituiscono certi driver), poi un annuncio
    con data in un altro fuso (+02:00). Atteso: l'entità ha sempre fuso UTC (la data naive è considerata UTC); la riga salvata
    per la data +02:00 è convertita in UTC (stesso istante). Prova una difesa che nei test d'integrazione con SQLite non si
    vede, perché qui il dialetto restituisce già date con fuso."""
    naive = JobRow(id="j", company_id="c", title="t", description="d", created_at=datetime(2026, 11, 29, 10, 0))
    entity = _to_entity(naive)
    assert entity.created_at == datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc)
    assert entity.created_at.utcoffset() == timedelta(0)
    plus_two = timezone(timedelta(hours=2))
    row = _to_row(Job("j", "c", "t", "d", datetime(2026, 11, 29, 12, 0, tzinfo=plus_two)))
    assert row.created_at == datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc)
