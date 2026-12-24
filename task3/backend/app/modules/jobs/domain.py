"""Dominio del modulo jobs: l'entità `Job` e gli errori di business.

REGOLA: qui dentro non si importa nulla di SQLModel, SQLAlchemy o FastAPI (né di altri moduli).
Un annuncio è l'offerta di lavoro pubblicata da UN'azienda: ha sempre titolo e descrizione non vuoti.
Il nome dell'azienda NON sta qui: appartiene ad auth e si ottiene dal suo contratto pubblico (CompanyLookup).
"""
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

TITLE_MAX_LENGTH = 120
DESCRIPTION_MAX_LENGTH = 5000


class InvalidJob(ValueError):
    """I dati di un annuncio non rispettano le regole (il router li ha già filtrati con un 422; questa è la difesa del dominio)."""


class JobNotFound(Exception):
    """L'annuncio richiesto non esiste (il router lo traduce in 404)."""


class DataInconsistency(Exception):
    """I dati sono incoerenti in modo imprevisto (es. un annuncio la cui azienda non esiste più).
    Non è un errore del client: il router risponde 500 generico e registra il dettaglio solo nel log."""


@dataclass
class Job:
    id: str
    company_id: str
    title: str
    description: str
    created_at: datetime

    @staticmethod
    def create(company_id: str, title: str, description: str, created_at: datetime) -> "Job":
        """L'ID lo genera il dominio (UUID). L'istante lo decide chi chiama (il Service, con l'orologio iniettato)."""
        title, description = title.strip(), description.strip()
        if not company_id:
            raise InvalidJob("l'annuncio deve appartenere a un'azienda")
        if not title:
            raise InvalidJob("il titolo non può essere vuoto")
        if len(title) > TITLE_MAX_LENGTH:
            raise InvalidJob(f"il titolo supera {TITLE_MAX_LENGTH} caratteri")
        if not description:
            raise InvalidJob("la descrizione non può essere vuota")
        if len(description) > DESCRIPTION_MAX_LENGTH:
            raise InvalidJob(f"la descrizione supera {DESCRIPTION_MAX_LENGTH} caratteri")
        return Job(id=str(uuid4()), company_id=company_id, title=title, description=description, created_at=created_at)
