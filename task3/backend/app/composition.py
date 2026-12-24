"""Composition root dell'applicazione: unico punto che sceglie gli adapter in base alla configurazione.

Contiene il controllo della modalità di autenticazione e COLLEGA i moduli (auth, jobs, applications) con le factory in
`build_api_router()` (ADR 0006): è già così, non è un piano futuro. Nessun IAM in EMA: S3-S6 dell'ADR 0005 sono una
proposta per TicketCloud. Regola di fondo: la modalità è ESPLICITA e non esiste nessun fallback automatico verso
l'autenticazione locale.
"""
from fastapi import APIRouter

from app.core.config import Settings, settings
from app.modules.applications.deps import make_get_application_service
from app.modules.applications.router import build_router as build_applications_router
from app.modules.auth.deps import get_company_lookup
from app.modules.auth.router import router as auth_router
from app.modules.jobs.deps import get_job_lookup, make_get_job_service
from app.modules.jobs.router import build_router as build_jobs_router


class AuthModeNotAvailable(RuntimeError):
    """La modalità di autenticazione configurata non ha un adapter disponibile: il server non deve partire."""


def ensure_auth_mode_supported(settings: Settings) -> None:
    """Fa fallire l'avvio se per la modalità scelta non esiste un adapter.

    `local`: supportata. `oidc`: l'adapter (Microsoft Entra External ID) arriva in Fase 4, quindi oggi
    è un errore. Non si ripiega mai su `local`: un server che accetta token locali mentre ci si aspetta
    quelli del provider esterno sarebbe una falla di sicurezza.
    """
    if settings.auth_mode == "local":
        return
    raise AuthModeNotAvailable(
        f"AUTH_MODE={settings.auth_mode}: nessun adapter OIDC disponibile in questa versione. "
        "Il server non parte e non ripiega sull'autenticazione locale."
    )


def build_api_router(max_request_bytes: int | None = None) -> APIRouter:
    """Collega i moduli e restituisce il router di tutta l'API (prefisso /api). Ogni chiamata ne costruisce uno NUOVO.

    Qui, e solo qui, si decide chi dà cosa a chi: Jobs riceve il CompanyLookup di Auth (nomi delle aziende); Applications
    riceve il JobLookup di Jobs (esistenza e appartenenza degli annunci). Nessun modulo importa nulla di concreto da un altro.
    Nessuna logica, solo collegamenti (regola R-16: da qui si importano dei moduli solo `deps` e `router`). Il wiring NON usa
    `dependency_overrides`: quelle servono ai test. `max_request_bytes` è il limite dell'INTERA richiesta di invio candidatura
    (default: MAX_REQUEST_BYTES); il parametro esiste per poter costruire un'app di prova con un limite piccolo.
    """
    api = APIRouter(prefix="/api")

    @api.get("/health", tags=["system"])
    def health():
        return {"status": "ok"}

    api.include_router(auth_router)
    api.include_router(build_jobs_router(make_get_job_service(get_company_lookup)))
    api.include_router(build_applications_router(
        make_get_application_service(get_job_lookup),
        max_request_bytes=settings.max_request_bytes if max_request_bytes is None else max_request_bytes))
    return api
