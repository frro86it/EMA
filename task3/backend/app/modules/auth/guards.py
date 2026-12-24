"""Guardie HTTP PUBBLICHE di auth: l'interfaccia che i router degli altri moduli (jobs, applications) usano
per proteggere le proprie rotte, senza conoscere JWT, Argon2, AuthService o i repository di auth.

È un adapter HTTP SOTTILE (R-15, verificata da test_architecture.py): usa FastAPI, il `public` e il `deps` del
proprio modulo e nient'altro. Non contiene logica di autenticazione: la RIUSA da `get_current_company`
(token firmato, non scaduto, tipo `access`, issuer locale, azienda esistente), la stessa guardia di /auth/me.
Può essere importata solo da router.py e deps.py (R-15): i service non conoscono FastAPI.

Autenticazione e autorizzazione sono cose diverse. Qui si stabilisce CHI è l'azienda; se quell'azienda possa
leggere o modificare una certa risorsa lo decide il modulo che la possiede (es. jobs: l'annuncio è suo?).
"""
from fastapi import Depends

from app.modules.auth.deps import get_current_company
from app.modules.auth.public import AuthenticatedCompany

__all__ = ["require_company"]


def require_company(company=Depends(get_current_company)) -> AuthenticatedCompany:
    """Dipendenza FastAPI: risponde 401 se la richiesta non è autenticata come azienda, altrimenti fornisce
    il DTO pubblico minimo. `company` (l'entità privata, con email e hash) non esce da auth: se ne copia solo l'id."""
    return AuthenticatedCompany(company_id=company.id)
