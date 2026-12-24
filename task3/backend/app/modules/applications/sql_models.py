"""Modelli di PERSISTENZA del modulo applications: descrivono solo la tabella `applications`.

Non sono le entità di dominio: la conversione la fa sql_repository.py.
`job_id` è una CHIAVE ESTERNA verso `jobs.id` (tabella di jobs), senza cancellazione a cascata: accoppiamento a livello di
schema accettato per EMA (ADR 0006 §6), indicato con il nome della tabella come testo (nessun import da jobs). Un modulo
possiede le proprie tabelle: la chiave esterna NON autorizza ad accedere alle tabelle di un altro modulo (si passa dai
contratti pubblici). `cv_key` è UNICA: due candidature non condividono lo stesso file.
SQLite applica le chiavi esterne solo con PRAGMA foreign_keys=ON (vedi app/core/db.py).
"""
from datetime import datetime

from sqlmodel import Field, SQLModel


class ApplicationRow(SQLModel, table=True):
    __tablename__ = "applications"

    id: str = Field(primary_key=True)
    job_id: str = Field(foreign_key="jobs.id", index=True)
    first_name: str
    last_name: str
    email: str
    cv_key: str = Field(unique=True, index=True)
    cv_size: int
    created_at: datetime = Field(index=True)
