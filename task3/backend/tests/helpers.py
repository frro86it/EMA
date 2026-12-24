"""Costruttori di token per i test: validi, alterati e volutamente sbagliati.

Non contiene test. Serve a test_security.py e test_auth_api.py per simulare chi prova a
ingannare il server (token scaduti, firma alterata, "alg: none", segreto diverso...).
"""
import base64
import json
import time

import jwt

from app.core.clock import SystemClock
from app.core.config import settings
from app.modules.auth.jwt_token_provider import JwtTokenProvider

OTHER_SECRET = "un-altro-segreto-lungo-almeno-trentadue-caratteri-0123456789"


def make_provider(access_ttl: int = 3600, refresh_ttl: int = 7 * 24 * 3600) -> JwtTokenProvider:
    """Un emettitore di token vero, con il segreto di prova e l'orologio di sistema. Con access_ttl
    negativo emette token già scaduti ma con firma valida."""
    return JwtTokenProvider(settings.jwt_secret, settings.jwt_algorithm, access_ttl, refresh_ttl, SystemClock())


def b64(data: dict) -> str:
    """JSON -> base64url senza padding, come nei JWT."""
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


def signed(payload: dict, secret: str | None = None) -> str:
    """Firma un payload qualsiasi con il segreto vero (o con quello indicato)."""
    return jwt.encode(payload, secret or settings.jwt_secret, algorithm="HS256")


def access_payload(now: int | None = None, **overrides) -> dict:
    """Payload di un access token valido per 10 minuti. `overrides` cambia o, con None, toglie un claim."""
    now = int(time.time()) if now is None else now
    payload = {"sub": "id", "tenant_id": "id", "type": "access", "iat": now, "exp": now + 600}
    payload.update(overrides)
    return {k: v for k, v in payload.items() if v is not None}


def refresh_payload(now: int | None = None, **overrides) -> dict:
    """Payload di un refresh token valido per 10 minuti, con un jti qualunque."""
    now = int(time.time()) if now is None else now
    payload = {"sub": "id", "type": "refresh", "jti": "jti-finto", "iat": now, "exp": now + 600}
    payload.update(overrides)
    return {k: v for k, v in payload.items() if v is not None}


def with_altered_signature(token: str) -> str:
    """Stesso token con gli ultimi caratteri della firma cambiati."""
    return token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")


def with_altered_payload(token: str, **changes) -> str:
    """Cambia il contenuto (es. sub) ma lascia la firma originale: la firma non torna più."""
    head, payload, sig = token.split(".")
    padded = payload + "=" * (-len(payload) % 4)
    data = json.loads(base64.urlsafe_b64decode(padded))
    data.update(changes)
    return f"{head}.{b64(data)}.{sig}"


def alg_none(payload: dict) -> str:
    """Token 'senza firma' (alg: none): un server ingenuo lo accetterebbe."""
    return f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64(payload)}."
