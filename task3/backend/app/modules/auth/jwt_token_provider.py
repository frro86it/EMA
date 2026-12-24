"""Adapter delle porte TokenIssuer, AccessTokenValidator e RefreshTokenReader (una sola classe).

Token JWT firmati con un segreto condiviso (HS256).

Qui, e solo qui, si importa `jwt` (PyJWT). I suoi errori diventano InvalidToken/ExpiredToken.
Segreto, algoritmo, durate e orologio arrivano dal costruttore: l'adapter non legge `settings`.
La scadenza si controlla con l'orologio iniettato (non con l'ora vera), così è testabile.
"""
import uuid
from datetime import datetime, timedelta, timezone

import jwt

from app.core.clock import Clock
from app.modules.auth.ports import (
    LOCAL_ISSUER, AuthenticatedIdentity, ExpiredToken, InvalidToken, IssuedRefreshToken, RefreshClaims,
)

# Claim che un token DEVE contenere, anche se la firma è giusta: senza `exp` un token non scadrebbe mai,
# senza `sub` o `jti` il codice a valle non saprebbe chi è / cosa revocare.
_REQUIRED_CLAIMS = ["exp", "iat", "sub", "type"]


class JwtTokenProvider:
    def __init__(self, secret: str, algorithm: str, access_ttl_seconds: int,
                 refresh_ttl_seconds: int, clock: Clock) -> None:
        self._secret = secret
        self._algorithm = algorithm
        self.access_ttl_seconds = access_ttl_seconds
        self.refresh_ttl_seconds = refresh_ttl_seconds
        self._clock = clock

    # ---------- emissione ----------
    def issue_access_token(self, company_id: str) -> str:
        now = self._clock.now()
        return self._encode({
            "sub": company_id,
            "tenant_id": company_id,  # oggi tenant == azienda; utile nelle fasi successive
            "type": "access",
            "iat": now,
            "exp": now + timedelta(seconds=self.access_ttl_seconds),
        })

    def issue_refresh_token(self, company_id: str) -> IssuedRefreshToken:
        jti = str(uuid.uuid4())
        now = self._clock.now()
        expires_at = now + timedelta(seconds=self.refresh_ttl_seconds)
        token = self._encode({
            "sub": company_id, "type": "refresh", "jti": jti, "iat": now, "exp": expires_at,
        })
        return IssuedRefreshToken(token=token, jti=jti, expires_at=expires_at)

    # ---------- lettura ----------
    def validate(self, token: str) -> AuthenticatedIdentity:
        payload = self._decode(token, "access")
        return AuthenticatedIdentity(
            issuer=LOCAL_ISSUER,
            subject=payload["sub"],
            scopes=(),
            expires_at=datetime.fromtimestamp(payload["exp"], tz=timezone.utc),
        )

    def read_refresh_token(self, token: str) -> RefreshClaims:
        payload = self._decode(token, "refresh")
        return RefreshClaims(company_id=payload["sub"], jti=payload["jti"])

    # ---------- interno ----------
    def _encode(self, payload: dict) -> str:
        return jwt.encode(payload, self._secret, algorithm=self._algorithm)

    def _decode(self, token: str, expected_type: str) -> dict:
        required = _REQUIRED_CLAIMS + (["jti"] if expected_type == "refresh" else [])
        try:
            payload = jwt.decode(
                token,
                self._secret,
                algorithms=[self._algorithm],  # lista fissa: blocca "alg: none"
                # exp e iat li controlliamo noi qui sotto, con l'orologio iniettato
                options={"require": required, "verify_exp": False, "verify_iat": False},
            )
        except jwt.InvalidTokenError as error:
            raise InvalidToken(str(error)) from None
        if payload.get("type") != expected_type:
            raise InvalidToken("tipo di token errato")
        now = int(self._clock.now().timestamp())
        if self._timestamp(payload["iat"]) > now:
            raise InvalidToken("token emesso nel futuro")
        if self._timestamp(payload["exp"]) <= now:
            raise ExpiredToken("token scaduto")
        return payload

    @staticmethod
    def _timestamp(value) -> int:
        """exp/iat devono essere numeri. Un booleano, una stringa o una lista firmati bene sono comunque da scartare."""
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise InvalidToken("claim temporale non numerico")
        return int(value)
