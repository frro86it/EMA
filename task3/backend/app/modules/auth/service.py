"""Logica di business del modulo auth.

Dipende SOLO da: entità di dominio, contratti di persistenza (repository.py), porte (ports.py) e dalla
porta Clock. Non conosce SQLModel, la sessione, gli schemi HTTP, né librerie come jwt o Argon2: se
domani i token diventano RS256 o l'hash cambia, questo file non si tocca.
Le dipendenze arrivano dal costruttore (Dependency Injection).
"""
from typing import NoReturn

from app.core.clock import Clock
from app.modules.auth.domain import (
    AuthError, AuthResult, Company, EmailAlreadyUsed, RefreshToken,
)
from app.modules.auth.ports import InvalidToken, PasswordHasher, RefreshTokenReader, TokenIssuer
from app.modules.auth.repository import (
    CompanyRepository, RefreshTokenRepository, UnitOfWork,
)


class AuthService:
    def __init__(
        self,
        companies: CompanyRepository,
        tokens: RefreshTokenRepository,
        uow: UnitOfWork,
        hasher: PasswordHasher,
        token_issuer: TokenIssuer,
        token_reader: RefreshTokenReader,
        clock: Clock,
    ):
        self.companies = companies
        self.tokens = tokens
        self.uow = uow
        self.hasher = hasher
        self.token_issuer = token_issuer
        self.token_reader = token_reader
        self.clock = clock

    # ---------- casi d'uso ----------
    def register(self, name: str, email: str, password: str) -> Company:
        email = email.lower().strip()
        if self.companies.find_by_email(email):
            raise EmailAlreadyUsed()
        company = Company.create(name, email, self.hasher.hash(password), self.clock.now())
        try:
            self.companies.add(company)
        except EmailAlreadyUsed:
            # due registrazioni simultanee: il vincolo UNIQUE ha fermato la seconda
            self.uow.rollback()
            raise
        self.uow.commit()
        return company

    def login(self, email: str, password: str) -> AuthResult:
        company = self.companies.find_by_email(email.lower().strip())
        # Messaggio unico: non riveliamo se è sbagliata l'email o la password.
        # E nemmeno col tempo: se l'azienda non esiste verifichiamo comunque un hash finto.
        if company is None:
            self.hasher.verify_dummy(password)
            raise AuthError("Email o password non corretti")
        if not self.hasher.verify(password, company.password_hash):
            raise AuthError("Email o password non corretti")
        result = self._issue_tokens(company)
        self.uow.commit()
        return result

    def refresh(self, refresh_token: str) -> AuthResult:
        """Rotazione: il vecchio token viene revocato e se ne emette uno nuovo."""
        try:
            claims = self.token_reader.read_refresh_token(refresh_token)
        except InvalidToken:
            raise AuthError("Refresh token non valido o scaduto")

        stored = self.tokens.get_by_jti(claims.jti)
        if stored is None:
            raise AuthError("Refresh token sconosciuto")

        if stored.is_revoked:
            self._reject_reuse(stored.company_id)

        company = self.companies.get_by_id(stored.company_id)
        if company is None:
            raise AuthError("Account inesistente")

        # Atomico: se due richieste usano lo stesso token insieme, il database ne fa vincere una sola.
        if not self.tokens.revoke_if_active(stored.jti, self.clock.now()):
            self._reject_reuse(stored.company_id)  # l'ha già usato un'altra richiesta

        result = self._issue_tokens(company)  # ne nasce uno nuovo
        self.uow.commit()                # UN SOLO commit: revoca e nuova emissione insieme
        return result

    def _reject_reuse(self, company_id: str) -> NoReturn:
        """Token già usato: possibile furto. Chiude tutte le sessioni e fa commit PRIMA di
        sollevare l'errore, altrimenti la revoca verrebbe annullata insieme alla richiesta."""
        now = self.clock.now()
        for t in self.tokens.list_active_by_company(company_id):
            t.revoke(now)
            self.tokens.save(t)
        self.uow.commit()
        raise AuthError("Refresh token già utilizzato: effettua di nuovo il login")

    def logout(self, refresh_token: str) -> None:
        """Revoca il refresh token. Idempotente: token non valido = nessun errore."""
        try:
            claims = self.token_reader.read_refresh_token(refresh_token)
        except InvalidToken:
            return
        stored = self.tokens.get_by_jti(claims.jti)
        if stored and not stored.is_revoked:
            stored.revoke(self.clock.now())
            self.tokens.save(stored)
            self.uow.commit()

    def get_company(self, company_id: str) -> Company | None:
        return self.companies.get_by_id(company_id)

    # ---------- interno ----------
    def _issue_tokens(self, company: Company) -> AuthResult:
        """Crea i due token e registra il refresh. Non fa commit."""
        access = self.token_issuer.issue_access_token(company.id)
        refresh = self.token_issuer.issue_refresh_token(company.id)
        self.tokens.add(
            RefreshToken(jti=refresh.jti, company_id=company.id,
                         expires_at=refresh.expires_at, created_at=self.clock.now())
        )
        return AuthResult(
            access_token=access,
            refresh_token=refresh.token,
            expires_in=self.token_issuer.access_ttl_seconds,
            company=company,
        )
