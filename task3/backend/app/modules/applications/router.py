"""Livello HTTP di applications: path, status code, multipart, conversione DTO <-> dominio, errori, download del curriculum.

Come in jobs il router si costruisce con una FACTORY (`build_router`): la composition root gli passa il provider del
ApplicationService e il limite della richiesta. Le rotte riservate usano la guardia pubblica di auth (`require_company`):
l'azienda arriva dal token, mai dal body né dal percorso.

LIMITE DELLA RICHIESTA. L'invio ha `max_body_size`: il limite nativo di FastAPI/Starlette sull'INTERA richiesta (file, campi e
separatori del multipart). Si applica PRIMA che il corpo sia letto dal parser: con un Content-Length troppo grande la risposta
413 è immediata, e senza Content-Length (chunked) o con un Content-Length falso si contano i byte che arrivano davvero. Così un
upload enorme non viene accettato e messo su disco dal parser. Il limite del SINGOLO curriculum è nel service/archivio.

Nei percorsi: `/jobs/{job_id}/applications` (pubblico, annuncio scelto dal candidato) e `/company/...` (riservati).
"""
import logging
from typing import BinaryIO, Callable, Iterator

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from fastapi.responses import StreamingResponse

from app.core.pagination import limit_query, offset_query
from app.modules.applications.domain import (
    Application, ApplicationNotFound, CvUnavailable, DataInconsistency, InvalidApplication, JobNotFound, OutcomeUncertain,
    UnsupportedFileType,
)
from app.modules.applications.ports import FileTooLarge, StorageUnavailable
from app.modules.applications.schemas import ApplicationOut, ApplicationReceipt
from app.modules.applications.service import ApplicationService
from app.modules.auth.guards import require_company
from app.modules.auth.public import AuthenticatedCompany

logger = logging.getLogger(__name__)

DOWNLOAD_CHUNK = 64 * 1024
_STORAGE_DOWN = "Archivio dei curriculum non disponibile, riprova più tardi"


def _receipt(a: Application) -> ApplicationReceipt:
    return ApplicationReceipt(id=a.id, job_id=a.job_id, created_at=a.created_at)


def _out(a: Application) -> ApplicationOut:
    return ApplicationOut(id=a.id, job_id=a.job_id, first_name=a.first_name, last_name=a.last_name,
                          email=a.email, cv_size_bytes=a.cv_size, created_at=a.created_at)


def _internal_error(error: DataInconsistency) -> HTTPException:
    """Incoerenza dei dati: il dettaglio va nel log, al client solo un messaggio fisso."""
    if isinstance(error, OutcomeUncertain):
        # la causa è l'errore del driver SQL, che può riportare i parametri della query (dati personali): solo i nomi delle classi
        cause = error.__cause__
        logger.error("Esito del salvataggio di una candidatura indeterminato: %s (causa: %s). "
                     "Il service ha già registrato id candidatura e chiave del file.",
                     type(error).__name__, type(cause).__name__ if cause else "nessuna")
    else:
        logger.error("Incoerenza dei dati in applications: %s", error, exc_info=True)
    return HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Errore interno")


_PRIVATE_NO_STORE = "no-store"     # D3: solo sulle risposte riservate con dati personali (elenco, dettaglio, CV)


def _chunks(stream: BinaryIO) -> Iterator[bytes]:
    """Il file si legge a blocchi e si chiude sempre, anche se il client interrompe il download."""
    try:
        while chunk := stream.read(DOWNLOAD_CHUNK):
            yield chunk
    finally:
        stream.close()


def build_router(get_service: Callable[..., ApplicationService], max_request_bytes: int) -> APIRouter:
    router = APIRouter(tags=["applications"])
    limit_q, offset_q = limit_query(), offset_query()   # stessa politica di jobs (app/core/pagination.py)

    @router.post("/jobs/{job_id}/applications", response_model=ApplicationReceipt,
                 status_code=status.HTTP_201_CREATED, max_body_size=max_request_bytes)
    def submit(job_id: str,
               first_name: str = Form(), last_name: str = Form(), email: str = Form(),
               cv: UploadFile = File(), service: ApplicationService = Depends(get_service)):
        # Del file si usa SOLO il contenuto: nome e tipo dichiarati dal client non vengono mai letti.
        try:
            return _receipt(service.submit(job_id, first_name, last_name, email, cv.file))
        except InvalidApplication as e:
            raise HTTPException(422, str(e))
        except JobNotFound:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Annuncio non trovato")
        except UnsupportedFileType:
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Il curriculum deve essere un file PDF")
        except FileTooLarge:
            raise HTTPException(413, "Curriculum troppo grande")   # numero esplicito: il nome della costante cambia tra le versioni
        except StorageUnavailable:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, _STORAGE_DOWN)
        except DataInconsistency as e:
            raise _internal_error(e)

    @router.get("/company/jobs/{job_id}/applications", response_model=list[ApplicationOut])
    def list_for_job(job_id: str, response: Response, limit: int = limit_q, offset: int = offset_q,
                     company: AuthenticatedCompany = Depends(require_company),
                     service: ApplicationService = Depends(get_service)):
        try:
            response.headers["Cache-Control"] = _PRIVATE_NO_STORE     # dati personali dei candidati: mai in cache
            return [_out(a) for a in service.list_for_job(company.company_id, job_id, limit, offset)]
        except JobNotFound:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Annuncio non trovato")

    @router.get("/company/applications/{application_id}", response_model=ApplicationOut)
    def detail(application_id: str, response: Response, company: AuthenticatedCompany = Depends(require_company),
               service: ApplicationService = Depends(get_service)):
        try:
            response.headers["Cache-Control"] = _PRIVATE_NO_STORE     # dati personali del candidato: mai in cache
            return _out(service.get(company.company_id, application_id))
        except ApplicationNotFound:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Candidatura non trovata")

    @router.get("/company/applications/{application_id}/cv", response_class=StreamingResponse,
                responses={200: {"content": {"application/pdf": {}}, "description": "Il curriculum in PDF"}})
    def download_cv(application_id: str, company: AuthenticatedCompany = Depends(require_company),
                    service: ApplicationService = Depends(get_service)):
        try:
            application, stream = service.open_cv(company.company_id, application_id)
        except ApplicationNotFound:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Candidatura non trovata")
        except CvUnavailable:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Curriculum non disponibile")
        except StorageUnavailable:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, _STORAGE_DOWN)
        return StreamingResponse(_chunks(stream), media_type="application/pdf", headers={
            # nome scelto dal server (mai dal candidato); 'attachment' = si scarica, non si esegue nel browser
            "Content-Disposition": f'attachment; filename="curriculum-{application.id}.pdf"',
            "Content-Length": str(application.cv_size),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        })

    return router
