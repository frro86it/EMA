"""Livello HTTP: path, status code, conversione DTO <-> dominio, errori."""
from fastapi import APIRouter, Depends, HTTPException, status

from app.modules.auth.deps import get_auth_service, get_current_company
from app.modules.auth.domain import AuthError, AuthResult, Company, EmailAlreadyUsed
from app.modules.auth.schemas import (
    CompanyOut, LoginIn, RefreshIn, RegisterIn, TokenPair,
)
from app.modules.auth.service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


# ---- mapper dominio -> DTO (formato delle risposte JSON) ----
def _company_out(c: Company) -> CompanyOut:
    return CompanyOut(id=c.id, name=c.name, email=c.email)


def _token_pair(r: AuthResult) -> TokenPair:
    return TokenPair(
        access_token=r.access_token,
        refresh_token=r.refresh_token,
        expires_in=r.expires_in,
        company=_company_out(r.company),
    )


def _401(e: Exception) -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, str(e), headers={"WWW-Authenticate": "Bearer"}
    )


@router.post("/register", response_model=CompanyOut, status_code=status.HTTP_201_CREATED)
def register(data: RegisterIn, service: AuthService = Depends(get_auth_service)):
    try:
        company = service.register(data.company_name, data.email, data.password)
    except EmailAlreadyUsed:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email già registrata")
    return _company_out(company)


@router.post("/login", response_model=TokenPair)
def login(data: LoginIn, service: AuthService = Depends(get_auth_service)):
    try:
        return _token_pair(service.login(data.email, data.password))
    except AuthError as e:
        raise _401(e)


@router.post("/refresh", response_model=TokenPair)
def refresh(data: RefreshIn, service: AuthService = Depends(get_auth_service)):
    try:
        return _token_pair(service.refresh(data.refresh_token))
    except AuthError as e:
        raise _401(e)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(data: RefreshIn, service: AuthService = Depends(get_auth_service)):
    service.logout(data.refresh_token)


@router.get("/me", response_model=CompanyOut)
def me(company: Company = Depends(get_current_company)):
    return _company_out(company)
