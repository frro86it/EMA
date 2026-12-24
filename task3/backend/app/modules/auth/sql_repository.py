"""Implementazione SQL (SQLite via SQLModel) dei contratti di repository.

Qui, e solo qui, ci sono query, sessione e conversione tra
entità di dominio <-> righe di tabella (i "mapper").
Nessun commit: lo fa SQLUnitOfWork.
"""
from datetime import datetime

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.modules.auth.domain import Company, EmailAlreadyUsed, RefreshToken
from app.modules.auth.sql_models import CompanyRow, RefreshTokenRow


# ---------- mapper ----------
def _company_to_entity(row: CompanyRow) -> Company:
    return Company(
        id=row.id, name=row.name, email=row.email,
        password_hash=row.password_hash, created_at=row.created_at,
    )


def _company_to_row(c: Company) -> CompanyRow:
    return CompanyRow(
        id=c.id, name=c.name, email=c.email,
        password_hash=c.password_hash, created_at=c.created_at,
    )


def _token_to_entity(row: RefreshTokenRow) -> RefreshToken:
    return RefreshToken(
        jti=row.jti, company_id=row.company_id, expires_at=row.expires_at,
        created_at=row.created_at, revoked_at=row.revoked_at,
    )


def _token_to_row(t: RefreshToken) -> RefreshTokenRow:
    return RefreshTokenRow(
        jti=t.jti, company_id=t.company_id, expires_at=t.expires_at,
        created_at=t.created_at, revoked_at=t.revoked_at,
    )


# ---------- repository ----------
class SQLCompanyRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_by_id(self, company_id: str) -> Company | None:
        row = self.session.get(CompanyRow, company_id)
        return _company_to_entity(row) if row else None

    def find_by_email(self, email: str) -> Company | None:
        row = self.session.exec(
            select(CompanyRow).where(CompanyRow.email == email)
        ).first()
        return _company_to_entity(row) if row else None

    def add(self, company: Company) -> None:
        self.session.add(_company_to_row(company))
        try:
            self.session.flush()  # invia l'INSERT ora, così il vincolo UNIQUE scatta qui
        except IntegrityError:
            # errore SQL tradotto in errore di dominio: il Service non vede SQLAlchemy
            raise EmailAlreadyUsed() from None


class SQLRefreshTokenRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_by_jti(self, jti: str) -> RefreshToken | None:
        row = self.session.get(RefreshTokenRow, jti)
        return _token_to_entity(row) if row else None

    def add(self, token: RefreshToken) -> None:
        self.session.add(_token_to_row(token))
        self.session.flush()

    def save(self, token: RefreshToken) -> None:
        row = self.session.get(RefreshTokenRow, token.jti)
        if row is None:
            raise LookupError(f"refresh token {token.jti} inesistente")
        row.expires_at = token.expires_at
        row.revoked_at = token.revoked_at
        self.session.add(row)
        self.session.flush()

    def list_active_by_company(self, company_id: str) -> list[RefreshToken]:
        rows = self.session.exec(
            select(RefreshTokenRow).where(
                RefreshTokenRow.company_id == company_id,
                col(RefreshTokenRow.revoked_at).is_(None),
            )
        ).all()
        return [_token_to_entity(r) for r in rows]

    def revoke_if_active(self, jti: str, when: datetime) -> bool:
        # Un solo UPDATE condizionale: il database decide chi vince, anche tra due connessioni.
        result = self.session.execute(
            update(RefreshTokenRow)
            .where(col(RefreshTokenRow.jti) == jti, col(RefreshTokenRow.revoked_at).is_(None))
            .values(revoked_at=when)
        )
        return result.rowcount == 1


class SQLUnitOfWork:
    def __init__(self, session: Session):
        self.session = session

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()
