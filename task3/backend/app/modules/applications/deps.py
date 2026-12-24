"""Composition root del modulo applications: costruisce le implementazioni concrete (SQL, archivio su disco, orologio) e le inietta.

Il provider dell'ApplicationService si crea con una FACTORY: `make_get_application_service(get_job_lookup)` riceve dall'esterno
(dalla composition root dell'app) il provider di `JobLookup`, il contratto pubblico di jobs. Applications non importa le
implementazioni di jobs. Tutti i provider usano `Depends(get_session)`: FastAPI lo risolve UNA volta per richiesta, quindi
repository, lookup e UnitOfWork condividono la stessa sessione (test_request_session.py lo dimostra).
"""
from typing import Callable

from fastapi import Depends
from sqlmodel import Session

from app.core.clock import Clock, SystemClock
from app.core.config import settings
from app.core.db import get_session
from app.modules.applications.file_storage import LocalFileStorage
from app.modules.applications.ports import FileStorage
from app.modules.applications.service import ApplicationService
from app.modules.applications.sql_repository import SQLApplicationRepository, SQLUnitOfWork
from app.modules.jobs.public import JobLookup


def get_clock() -> Clock:
    return SystemClock()


def get_file_storage() -> FileStorage:
    """L'archivio dei curriculum su cartella locale (UPLOAD_DIR). Costruirlo non tocca il disco: la cartella nasce al primo salvataggio."""
    return LocalFileStorage(settings.upload_dir)


def make_get_application_service(get_job_lookup: Callable[..., JobLookup]) -> Callable[..., ApplicationService]:
    """Costruisce il provider dell'ApplicationService collegandolo al provider di JobLookup scelto da chi compone l'app."""

    def get_application_service(
        session: Session = Depends(get_session),
        jobs: JobLookup = Depends(get_job_lookup),
        storage: FileStorage = Depends(get_file_storage),
        clock: Clock = Depends(get_clock),
    ) -> ApplicationService:
        return ApplicationService(applications=SQLApplicationRepository(session), jobs=jobs, storage=storage,
                                  uow=SQLUnitOfWork(session), clock=clock, max_cv_bytes=settings.max_cv_bytes)

    return get_application_service
