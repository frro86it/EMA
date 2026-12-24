"""Modelli di PERSISTENZA: descrivono solo le tabelle SQLite.

Non sono le entità di dominio: la conversione la fa sql_repository.py.
Nomi di tabella e colonne identici a prima, quindi bacheca.db resta valido.
"""
from datetime import datetime

from sqlmodel import Field, SQLModel


class CompanyRow(SQLModel, table=True):
    __tablename__ = "companies"

    id: str = Field(primary_key=True)
    name: str
    email: str = Field(unique=True, index=True)
    password_hash: str
    created_at: datetime


class RefreshTokenRow(SQLModel, table=True):
    __tablename__ = "refresh_tokens"

    jti: str = Field(primary_key=True)
    company_id: str = Field(index=True)  # solo ID, niente relationship tra moduli
    expires_at: datetime
    revoked_at: datetime | None = None
    created_at: datetime
