"""Contratti di persistenza del modulo jobs (interfacce).

Il Service conosce SOLO questi contratti: chi li realizza (SQL, memoria...) è un dettaglio che non vede.
Nessun metodo fa commit: la transazione la chiude il UnitOfWork.
"""
from typing import Protocol

from app.modules.jobs.domain import Job


class JobRepository(Protocol):
    def add(self, job: Job) -> None:
        """Salva un nuovo annuncio. Solleva DataInconsistency se l'azienda indicata non esiste."""
        ...

    def get_by_id(self, job_id: str) -> Job | None: ...

    def list_all(self, limit: int, offset: int) -> list[Job]:
        """Tutti gli annunci, dal più recente (a parità di istante, ordine stabile per id)."""
        ...

    def list_by_company(self, company_id: str, limit: int, offset: int) -> list[Job]:
        """Gli annunci di UN'azienda, dal più recente. Il filtro per azienda è fatto dal database."""
        ...


class UnitOfWork(Protocol):
    """Chiude (o annulla) la transazione corrente."""

    def commit(self) -> None: ...

    def rollback(self) -> None: ...
