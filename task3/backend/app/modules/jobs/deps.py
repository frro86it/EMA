"""Composition root del modulo jobs: costruisce le implementazioni concrete (SQL, orologio) e le inietta.

Il provider del JobService si crea con una FACTORY: `make_get_job_service(get_company_lookup)` riceve dall'esterno
(dalla composition root dell'app) il provider di `CompanyLookup`, il contratto pubblico di auth per i nomi delle aziende.
Jobs non importa le implementazioni di auth. Tutti i provider usano `Depends(get_session)`: FastAPI lo risolve UNA
volta per richiesta, quindi repository, lookup e UnitOfWork condividono la stessa sessione (e la stessa transazione).
"""
from typing import Callable

from fastapi import Depends
from sqlmodel import Session

from app.core.clock import Clock, SystemClock
from app.core.db import get_session
from app.modules.auth.public import CompanyLookup
from app.modules.jobs.public import JobLookup
from app.modules.jobs.service import JobService
from app.modules.jobs.sql_job_lookup import SQLJobLookup
from app.modules.jobs.sql_repository import SQLJobRepository, SQLUnitOfWork


def get_clock() -> Clock:
    return SystemClock()


def get_job_lookup(session: Session = Depends(get_session)) -> JobLookup:
    """Il contratto pubblico JobLookup, per Applications (dalla Fase D). Stessa sessione della richiesta, nessun commit."""
    return SQLJobLookup(session)


def make_get_job_service(get_company_lookup: Callable[..., CompanyLookup]) -> Callable[..., JobService]:
    """Costruisce il provider del JobService collegandolo al provider di CompanyLookup scelto da chi compone l'app."""

    def get_job_service(
        session: Session = Depends(get_session),
        companies: CompanyLookup = Depends(get_company_lookup),
        clock: Clock = Depends(get_clock),
    ) -> JobService:
        return JobService(jobs=SQLJobRepository(session), companies=companies,
                          uow=SQLUnitOfWork(session), clock=clock)

    return get_job_service
