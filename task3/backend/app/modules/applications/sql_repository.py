"""Implementazione SQL (SQLModel) dei contratti di repository di applications.

Qui, e solo qui, ci sono query, sessione e conversione tra entità di dominio <-> righe (i "mapper").
Nessun commit: lo fa SQLUnitOfWork.
"""
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.modules.applications.domain import Application, DataInconsistency
from app.modules.applications.sql_models import ApplicationRow


def _as_utc(moment: datetime) -> datetime:
    """Normalizza in UTC con fuso (come in jobs): una data senza fuso si considera UTC, una con altro fuso si converte."""
    return moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment.astimezone(timezone.utc)


def _to_entity(row: ApplicationRow) -> Application:
    return Application(id=row.id, job_id=row.job_id, first_name=row.first_name, last_name=row.last_name,
                       email=row.email, cv_key=row.cv_key, cv_size=row.cv_size, created_at=_as_utc(row.created_at))


def _to_row(application: Application) -> ApplicationRow:
    return ApplicationRow(id=application.id, job_id=application.job_id, first_name=application.first_name,
                          last_name=application.last_name, email=application.email, cv_key=application.cv_key,
                          cv_size=application.cv_size, created_at=_as_utc(application.created_at))


_NEWEST_FIRST = (col(ApplicationRow.created_at).desc(), col(ApplicationRow.id).desc())


class SQLApplicationRepository:
    def __init__(self, session: Session):
        self.session = session

    def add(self, application: Application) -> None:
        self.session.add(_to_row(application))
        try:
            self.session.flush()      # invia l'INSERT ora, così chiave esterna e unicità scattano qui
        except IntegrityError:
            # errore SQL tradotto in errore di dominio: il Service non vede SQLAlchemy
            raise DataInconsistency("riferimento non valido: annuncio inesistente o chiave del curriculum già usata") from None

    def get_by_id(self, application_id: str) -> Application | None:
        row = self.session.get(ApplicationRow, application_id)
        return _to_entity(row) if row else None

    def list_by_job(self, job_id: str, limit: int, offset: int) -> list[Application]:
        rows = self.session.exec(
            select(ApplicationRow).where(ApplicationRow.job_id == job_id)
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
