"""Contratti di persistenza del modulo applications (interfacce).

Il Service conosce SOLO questi contratti: chi li realizza (SQL, memoria...) è un dettaglio che non vede.
Nessun metodo fa commit: la transazione la chiude il UnitOfWork. Il repository NON sa nulla degli annunci né delle
aziende: chi può vedere quali candidature lo decide il Service con JobLookup (contratto pubblico di jobs).
"""
from typing import Protocol

from app.modules.applications.domain import Application


class ApplicationRepository(Protocol):
    def add(self, application: Application) -> None:
        """Salva una nuova candidatura. Solleva DataInconsistency se l'annuncio indicato non esiste o se la chiave
        del curriculum è già usata da un'altra candidatura."""
        ...

    def get_by_id(self, application_id: str) -> Application | None: ...

    def list_by_job(self, job_id: str, limit: int, offset: int) -> list[Application]:
        """Le candidature di UN annuncio, dalla più recente (a parità di istante, ordine stabile per id)."""
        ...


class UnitOfWork(Protocol):
    """Chiude (o annulla) la transazione corrente."""

    def commit(self) -> None: ...

    def rollback(self) -> None: ...
