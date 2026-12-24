"""Livello HTTP di jobs: path, status code, conversione DTO <-> dominio, errori.

Il router si costruisce con una FACTORY (`build_router`): chi lo monta (la composition root) gli passa il provider del
JobService, già collegato a CompanyLookup di auth. Così jobs non sceglie da solo le implementazioni di altri moduli.
Le rotte riservate usano la guardia pubblica di auth (`require_company`): l'azienda arriva dal token, mai dal body.

ATTENZIONE all'ordine: `/mine` è dichiarata PRIMA di `/{job_id}`, altrimenti 'mine' verrebbe letto come un id.
"""
import logging
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.pagination import limit_query, offset_query
from app.modules.auth.guards import require_company
from app.modules.auth.public import AuthenticatedCompany
from app.modules.jobs.domain import DataInconsistency, InvalidJob, JobNotFound
from app.modules.jobs.schemas import JobIn, JobOut
from app.modules.jobs.service import JobService, JobView

logger = logging.getLogger(__name__)


def _job_out(view: JobView) -> JobOut:
    j = view.job
    return JobOut(id=j.id, title=j.title, description=j.description,
                  company_name=view.company_name, created_at=j.created_at)


def _internal_error(error: DataInconsistency) -> HTTPException:
    """Incoerenza dei dati: il dettaglio va nel log, al client solo un messaggio fisso (nessuna informazione interna)."""
    logger.error("Incoerenza dei dati in jobs: %s", error, exc_info=True)
    return HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Errore interno")


def build_router(get_service: Callable[..., JobService]) -> APIRouter:
    router = APIRouter(prefix="/jobs", tags=["jobs"])
    limit_q, offset_q = limit_query(), offset_query()   # politica unica in app/core/pagination.py

    @router.post("", response_model=JobOut, status_code=status.HTTP_201_CREATED)
    def publish(data: JobIn, company: AuthenticatedCompany = Depends(require_company),
                service: JobService = Depends(get_service)):
        try:
            return _job_out(service.publish(company.company_id, data.title, data.description))
        except InvalidJob as e:
            raise HTTPException(422, str(e))   # numero esplicito: il nome della costante cambia tra le versioni di Starlette
        except DataInconsistency as e:
            raise _internal_error(e)

    @router.get("", response_model=list[JobOut])
    def list_public(limit: int = limit_q, offset: int = offset_q, service: JobService = Depends(get_service)):
        try:
            return [_job_out(v) for v in service.list_public(limit, offset)]
        except DataInconsistency as e:
            raise _internal_error(e)

    @router.get("/mine", response_model=list[JobOut])
    def list_mine(limit: int = limit_q, offset: int = offset_q,
                  company: AuthenticatedCompany = Depends(require_company),
                  service: JobService = Depends(get_service)):
        try:
            return [_job_out(v) for v in service.list_for_company(company.company_id, limit, offset)]
        except DataInconsistency as e:
            raise _internal_error(e)

    @router.get("/{job_id}", response_model=JobOut)
    def detail(job_id: str, service: JobService = Depends(get_service)):
        try:
            return _job_out(service.get(job_id))
        except JobNotFound:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Annuncio non trovato")
        except DataInconsistency as e:
            raise _internal_error(e)

    return router
