"""Modelli di PERSISTENZA del modulo jobs: descrivono solo la tabella `jobs`.

Non sono le entità di dominio: la conversione la fa sql_repository.py.
`company_id` è una CHIAVE ESTERNA verso `companies.id` (tabella di auth): è un accoppiamento a livello di
schema, accettato per EMA (ADR 0006 §6). Si indica con il nome della tabella come testo: nessun import da auth.
SQLite applica la chiave esterna solo con PRAGMA foreign_keys=ON (vedi app/core/db.py).
"""
from datetime import datetime

from sqlmodel import Field, SQLModel


class JobRow(SQLModel, table=True):
    __tablename__ = "jobs"

    id: str = Field(primary_key=True)
    company_id: str = Field(foreign_key="companies.id", index=True)
    title: str
    description: str
    created_at: datetime = Field(index=True)
