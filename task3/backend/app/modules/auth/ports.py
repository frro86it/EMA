"""Porte (contratti) del modulo auth verso capacità esterne: hash delle password e token.

Il Service conosce SOLO questi contratti (una porta per capacità, nessun contratto unico per i token). Chi li realizza (Argon2, JWT firmato RS256, finti nei test...)
è un dettaglio degli adapter. Qui non si importa nessuna libreria esterna.
L'orologio (`Clock`) è una porta condivisa: sta in app.core.clock.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


class InvalidToken(Exception):
    """Token illeggibile, alterato, del tipo sbagliato, senza i campi obbligatori o scaduto.
    Gli adapter traducono in questa i propri errori (es. quelli di PyJWT): il Service non li conosce."""


class ExpiredToken(InvalidToken):
    """Token valido ma scaduto. È anche un InvalidToken: solo la guardia HTTP li distingue."""


LOCAL_ISSUER = "local"   # `issuer` delle identità autenticate dal nostro provider proprietario


@dataclass(frozen=True)
class AuthenticatedIdentity:
    """Chi è la persona autenticata, nella forma NORMALIZZATA uguale per ogni provider.

    `issuer` dice CHI l'ha autenticata ("local" per il nostro provider, l'URL del tenant per Entra),
    `subject` è il suo identificativo presso quel provider, `scopes` ciò che il token consente,
    `expires_at` la scadenza (UTC). Con provider diversi lo stesso `subject` può indicare persone diverse:
    per questo l'identità è sempre la coppia (issuer, subject). L'email non ne fa parte.
    """
    issuer: str
    subject: str
    scopes: tuple[str, ...]
    expires_at: datetime


@dataclass(frozen=True)
class RefreshClaims:
    company_id: str
    jti: str


@dataclass(frozen=True)
class IssuedRefreshToken:
    token: str
    jti: str
    expires_at: datetime


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str:
        """Hash salato della password."""
        ...

    def verify(self, password: str, password_hash: str) -> bool:
        """True se la password corrisponde. Un hash illeggibile dà False, non un errore."""
        ...

    def verify_dummy(self, password: str) -> None:
        """Fa lo stesso lavoro di una verifica vera, senza esito. Serve al login per rispondere
        in tempi simili anche quando l'email non esiste (nessuna enumerazione degli account)."""
        ...


class AccessTokenValidator(Protocol):
    """Capacità: dato un access token, dire chi è la persona autenticata. È tutto ciò che serve alla guardia
    HTTP. Un adapter OIDC (Entra) implementerà solo questa."""

    def validate(self, token: str) -> AuthenticatedIdentity:
        """Solleva ExpiredToken (scaduto) o InvalidToken (qualsiasi altro difetto)."""
        ...


class TokenIssuer(Protocol):
    """Capacità del provider LOCALE: emettere token. Con un provider esterno non esiste."""
    access_ttl_seconds: int

    def issue_access_token(self, company_id: str) -> str: ...

    def issue_refresh_token(self, company_id: str) -> IssuedRefreshToken: ...


class RefreshTokenReader(Protocol):
    """Capacità del provider LOCALE: leggere i refresh token che ha emesso."""

    def read_refresh_token(self, token: str) -> RefreshClaims:
        """Solleva ExpiredToken (scaduto) o InvalidToken (qualsiasi altro difetto)."""
        ...
