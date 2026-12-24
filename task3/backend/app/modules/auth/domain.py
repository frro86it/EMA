"""Dominio del modulo auth: entità ed errori di business.

REGOLA: qui dentro non si importa nulla di SQLModel, SQLAlchemy o FastAPI.
Sono classi Python normali (dataclass): il Service ragiona solo su queste.
"""
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4


class AuthError(Exception):
    """Credenziali o token non validi (il router lo traduce in 401)."""


class EmailAlreadyUsed(Exception):
    """Email già registrata (il router lo traduce in 409)."""


@dataclass
class Company:
    id: str
    name: str
    email: str
    password_hash: str
    created_at: datetime

    @staticmethod
    def create(name: str, email: str, password_hash: str, created_at: datetime) -> "Company":
        """L'ID lo genera il dominio (UUID), non il database. L'istante lo decide chi chiama
        (il Service, con l'orologio iniettato): il dominio non legge mai l'ora da solo."""
        return Company(
            id=str(uuid4()),
            name=name.strip(),
            email=email.lower().strip(),
            password_hash=password_hash,
            created_at=created_at,
        )


@dataclass
class RefreshToken:
    jti: str
    company_id: str
    expires_at: datetime
    created_at: datetime
    revoked_at: datetime | None = None

    @property
    def is_revoked(self) -> bool:
        return self.revoked_at is not None

    def revoke(self, when: datetime) -> None:
        """Regola di business: un token già revocato non cambia data."""
        if self.revoked_at is None:
            self.revoked_at = when


@dataclass
class AuthResult:
    """Esito di login/refresh. Il router lo converte nel DTO TokenPair."""
    access_token: str
    refresh_token: str
    expires_in: int
    company: Company
