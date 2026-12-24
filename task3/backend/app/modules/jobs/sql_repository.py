"""Implementazione SQL (SQLModel) dei contratti di repository di jobs.

Qui, e solo qui, ci sono query, sessione e conversione tra entità di dominio <-> righe (i "mapper").
Nessun commit: lo fa SQLUnitOfWork.
"""
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.modules.jobs.domain import DataInconsistency, Job
from app.modules.jobs.sql_models import JobRow


def _as_utc(moment: datetime) -> datetime:
    """Normalizza in UTC con fuso. Difesa deliberata: a seconda del database e del driver una data può tornare SENZA fuso
    (e in quel caso un client Flutter la leggerebbe come ora locale). Una data senza fuso si considera UTC (è così che
    la si salva); una con un altro fuso viene convertita. Così la risposta ha sempre lo stesso formato."""
    return moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment.astimezone(timezone.utc)


def _to_entity(row: JobRow) -> Job:
    return Job(id=row.id, company_id=row.company_id, title=row.title,
               description=row.description, created_at=_as_utc(row.created_at))


def _to_row(job: Job) -> JobRow:
    return JobRow(id=job.id, company_id=job.company_id, title=job.title,
                  description=job.description, created_at=_as_utc(job.created_at))


_NEWEST_FIRST = (col(JobRow.created_at).desc(), col(JobRow.id).desc())


class SQLJobRepository:
    def __init__(self, session: Session):
        self.session = session

    def add(self, job: Job) -> None:
        self.session.add(_to_row(job))
        try:
            self.session.flush()      # invia l'INSERT ora, così la chiave esterna scatta qui
        except IntegrityError:
            # errore SQL tradotto in errore di dominio: il Service non vede SQLAlchemy
            raise DataInconsistency(f"azienda inesistente: {job.company_id}") from None

    def get_by_id(self, job_id: str) -> Job | None:
        row = self.session.get(JobRow, job_id)
        return _to_entity(row) if row else None

    def list_all(self, limit: int, offset: int) -> list[Job]:
        rows = self.session.exec(select(JobRow).order_by(*_NEWEST_FIRST).limit(limit).offset(offset)).all()
        return [_to_entity(r) for r in rows]

    def list_by_company(self, company_id: str, limit: int, offset: int) -> list[Job]:
        rows = self.session.exec(
            select(JobRow).where(JobRow.company_id == company_id)
            .order_by(*_NEWEST_FIRST).limit(limit).offset(offset)
        ).all()
        return [_to_entity(r) for r in rows]


class SQLUnitOfWork:
    def __init__(self, session: Session):
        self.session = session

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()
