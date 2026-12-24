"""Aspetti SQL specifici delle candidature: schema, chiavi esterne reali, date, rollback, nessun commit autonomo.

Che cosa prova: la tabella `applications` ha la chiave esterna verso `jobs.id` (senza cancellazione a cascata) e `PRAGMA
foreign_key_check` non trova righe orfane; le date tornano con fuso UTC; il mapper entità <-> riga è fedele; il repository non
fa commit da solo (un rollback annulla); un annuncio con candidature non si può cancellare.
Livello: I (integrazione SQL). Scenari: R6 (ASQ-01..07). Come eseguirlo:  pytest tests/test_application_sql.py -v
"""
from datetime import datetime, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app.modules.applications.domain import Application
from app.modules.applications.sql_models import ApplicationRow
from app.modules.applications.sql_repository import SQLApplicationRepository, SQLUnitOfWork, _to_entity, _to_row
from app.modules.auth.domain import Company
from app.modules.auth.sql_repository import SQLCompanyRepository
from app.modules.jobs.domain import Job
from app.modules.jobs.sql_repository import SQLJobRepository

T0 = datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc)


@pytest.fixture()
def session(file_engine):
    with Session(file_engine) as s:
        yield s


@pytest.fixture()
def job_id(session):
    company = Company.create("Acme", "a@acme.it", "h", T0)
    SQLCompanyRepository(session).add(company)
    job = Job.create(company.id, "Titolo", "Descrizione", T0)
    SQLJobRepository(session).add(job)
    SQLUnitOfWork(session).commit()
    return job.id


def test_applications_table_has_a_real_foreign_key_to_jobs_without_cascade(file_engine):
    """ASQ-01. Atteso: `PRAGMA foreign_key_list(applications)` mostra applications.job_id -> jobs.id con ON DELETE NO ACTION
    (nessuna cancellazione a cascata), e `PRAGMA foreign_keys` è attivo su ogni connessione dell'engine."""
    with file_engine.connect() as c:
        assert c.execute(text("PRAGMA foreign_keys")).scalar() == 1
        fks = c.execute(text("PRAGMA foreign_key_list(applications)")).all()
    # colonne del PRAGMA: id, seq, table, from, to, on_update, on_delete, match
    assert [(f[2], f[3], f[4], f[6]) for f in fks] == [("jobs", "job_id", "id", "NO ACTION")]


def test_a_dangling_reference_is_rejected_by_the_database_itself(session):
    """ASQ-02. Input: INSERT diretta (senza passare dal repository) con un job_id inesistente. Atteso: IntegrityError del
    database: la garanzia non dipende dal codice dell'applicazione."""
    session.add(ApplicationRow(id="x", job_id="inesistente", first_name="A", last_name="B", email="a@b.it",
                               cv_key="f" * 32, cv_size=1, created_at=T0))
    with pytest.raises(IntegrityError):
        session.flush()


def test_a_job_with_applications_cannot_be_deleted(session, job_id):
    """ASQ-03. Contesto: un annuncio con una candidatura. Input: DELETE dell'annuncio. Atteso: IntegrityError (nessuna cascata:
    non si perdono candidature né curriculum per sbaglio). Nessun endpoint cancella annunci in EMA."""
    app = Application.create(job_id, "Mario", "Rossi", "m@r.it", "a" * 32, 10, T0)
    SQLApplicationRepository(session).add(app)
    SQLUnitOfWork(session).commit()
    with pytest.raises(IntegrityError):
        session.execute(text("DELETE FROM jobs WHERE id = :i"), {"i": job_id})
        session.commit()
    session.rollback()


def test_foreign_key_check_finds_no_orphans_after_normal_use(session, job_id, file_engine):
    """ASQ-04. Input: alcune candidature valide, commit, `PRAGMA foreign_key_check`. Atteso: nessuna riga (nessun orfano)."""
    repo = SQLApplicationRepository(session)
    for i in range(3):
        repo.add(Application.create(job_id, "Mario", "Rossi", "m@r.it", f"{i:032x}", 10, T0))
    SQLUnitOfWork(session).commit()
    with file_engine.connect() as c:
        assert c.execute(text("PRAGMA foreign_key_check")).all() == []


def test_the_repository_never_commits_by_itself(session, job_id, file_engine):
    """ASQ-05. Input: add senza commit, poi rollback. Atteso: un'altra sessione non vede nulla né prima né dopo (il repository
    partecipa alla transazione, la chiude solo il Unit of Work)."""
    app = Application.create(job_id, "Mario", "Rossi", "m@r.it", "a" * 32, 10, T0)
    SQLApplicationRepository(session).add(app)
    with Session(file_engine) as other:
        assert SQLApplicationRepository(other).get_by_id(app.id) is None
    SQLUnitOfWork(session).rollback()
    with Session(file_engine) as other:
        assert SQLApplicationRepository(other).get_by_id(app.id) is None


def test_mapper_roundtrip_and_naive_dates_become_utc(job_id):
    """ASQ-06. Input: entità -> riga -> entità; e una riga con data SENZA fuso. Atteso: dati identici; la data senza fuso
    è letta come UTC (e una con un altro fuso viene convertita), così il client riceve sempre lo stesso formato."""
    app = Application.create(job_id, "Mario", "Rossi", "m@r.it", "a" * 32, 10, T0)
    assert _to_entity(_to_row(app)) == app
    row = _to_row(app)
    row.created_at = datetime(2026, 11, 29, 10, 0)
    assert _to_entity(row).created_at == T0 and _to_entity(row).created_at.tzinfo is not None


def test_the_cv_key_has_a_unique_index(file_engine):
    """ASQ-07. Atteso: esiste un indice UNIVOCO sulla colonna cv_key (la garanzia sta nel database, non solo nel codice)."""
    with file_engine.connect() as c:
        indexes = c.execute(text("PRAGMA index_list(applications)")).all()
        unique_columns = {c.execute(text(f"PRAGMA index_info('{i.name}')")).all()[0].name for i in indexes if i.unique}
    assert "cv_key" in unique_columns
