"""Contratti di persistenza del modulo auth (interfacce).

Il Service conosce SOLO questi contratti. Chi li realizza (SQL, memoria,
Firestore...) è un dettaglio che il Service non vede.
Nessun metodo fa commit: la transazione la chiude il UnitOfWork.
"""
from datetime import datetime
from typing import Protocol

from app.modules.auth.domain import Company, RefreshToken


class CompanyRepository(Protocol):
    def get_by_id(self, company_id: str) -> Company | None: ...

    def find_by_email(self, email: str) -> Company | None: ...

    def add(self, company: Company) -> None:
        """Salva una nuova azienda. Solleva EmailAlreadyUsed se l'email esiste."""
        ...


class RefreshTokenRepository(Protocol):
    def get_by_jti(self, jti: str) -> RefreshToken | None: ...

    def add(self, token: RefreshToken) -> None: ...

    def save(self, token: RefreshToken) -> None:
        """Riporta nel DB le modifiche fatte a un token già esistente."""
        ...

    def list_active_by_company(self, company_id: str) -> list[RefreshToken]: ...

    def revoke_if_active(self, jti: str, when: datetime) -> bool:
        """Revoca il token SOLO se è ancora attivo, in un'unica operazione atomica.

        True = l'hai revocato tu (hai vinto). False = era già revocato o non esiste.
        Serve a far vincere una sola tra più richieste simultanee con lo stesso token.
        """
        ...


class UnitOfWork(Protocol):
    """Chiude (o annulla) la transazione corrente."""

    def commit(self) -> None: ...

    def rollback(self) -> None: ...
