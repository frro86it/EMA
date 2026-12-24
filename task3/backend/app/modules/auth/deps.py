"""Composition root: qui, e solo qui, si sceglie l'implementazione concreta di ogni porta
(SQL, Argon2, JWT, orologio di sistema) e si legge la configurazione. Contiene anche la guardia
che protegge gli endpoint."""
from functools import lru_cache

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlmodel import Session

from app.core.clock import Clock, SystemClock
from app.core.config import settings
from app.core.db import get_session
from app.modules.auth.argon2_password_hasher import Argon2PasswordHasher
from app.modules.auth.domain import Company
from app.modules.auth.jwt_token_provider import JwtTokenProvider
from app.modules.auth.public import CompanyLookup
from app.modules.auth.ports import (
    LOCAL_ISSUER, AccessTokenValidator, ExpiredToken, InvalidToken, PasswordHasher, RefreshTokenReader, TokenIssuer,
)
from app.modules.auth.service import AuthService
from app.modules.auth.sql_company_lookup import SQLCompanyLookup
from app.modules.auth.sql_repository import (
    SQLCompanyRepository, SQLRefreshTokenRepository, SQLUnitOfWork,
)

# auto_error=False: gestiamo noi l'errore per avere sempre 401
_bearer = HTTPBearer(auto_error=False)


def get_clock() -> Clock:
    return SystemClock()


@lru_cache
def get_password_hasher() -> PasswordHasher:
    """Una sola istanza per processo: costruirla calcola un hash Argon2 (costoso)."""
    return Argon2PasswordHasher()


def get_jwt_token_provider(clock: Clock = Depends(get_clock)) -> JwtTokenProvider:
    """L'adapter JWT locale: una sola classe che realizza le tre porte. Le funzioni sotto lo espongono
    ciascuna con il solo contratto che serve a chi lo chiede (e sono i punti da sostituire nei test
    o con un altro provider)."""
    return JwtTokenProvider(
        secret=settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
        access_ttl_seconds=settings.access_ttl_seconds,
        refresh_ttl_seconds=settings.refresh_ttl_seconds,
        clock=clock,
    )


def get_access_token_validator(provider: JwtTokenProvider = Depends(get_jwt_token_provider)) -> AccessTokenValidator:
    return provider


def get_token_issuer(provider: JwtTokenProvider = Depends(get_jwt_token_provider)) -> TokenIssuer:
    return provider


def get_refresh_token_reader(provider: JwtTokenProvider = Depends(get_jwt_token_provider)) -> RefreshTokenReader:
    return provider


def get_auth_service(
    session: Session = Depends(get_session),
    hasher: PasswordHasher = Depends(get_password_hasher),
    token_issuer: TokenIssuer = Depends(get_token_issuer),
    token_reader: RefreshTokenReader = Depends(get_refresh_token_reader),
    clock: Clock = Depends(get_clock),
) -> AuthService:
    """Unico punto che conosce le classi SQL. FastAPI chiama get_session una sola
    volta per richiesta, quindi repository e UnitOfWork condividono la stessa sessione."""
    return AuthService(
        companies=SQLCompanyRepository(session),
        tokens=SQLRefreshTokenRepository(session),
        uow=SQLUnitOfWork(session),
        hasher=hasher,
        token_issuer=token_issuer,
        token_reader=token_reader,
        clock=clock,
    )


def get_company_lookup(session: Session = Depends(get_session)) -> CompanyLookup:
    """Il contratto pubblico CompanyLookup (nomi delle aziende) per gli altri moduli. La composition root lo passa
    a chi lo consuma (Jobs). Usa la stessa sessione della richiesta: nessun commit, nessuna connessione in più."""
    return SQLCompanyLookup(session)


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"}
    )


def get_current_company(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    service: AuthService = Depends(get_auth_service),
    validator: AccessTokenValidator = Depends(get_access_token_validator),
) -> Company:
    if creds is None:
        raise _unauthorized("Autenticazione richiesta")
    try:
        identity = validator.validate(creds.credentials)
    except ExpiredToken:
        raise _unauthorized("Token scaduto")  # l'app qui chiama /auth/refresh
    except InvalidToken:
        raise _unauthorized("Token non valido")
    if identity.issuer != LOCAL_ISSUER:
        raise _unauthorized("Token non valido")   # in modalità locale contano solo le identità del provider locale
    company = service.get_company(identity.subject)
    if company is None:
        raise _unauthorized("Account inesistente")
    return company
