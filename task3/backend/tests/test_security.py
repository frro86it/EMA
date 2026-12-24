"""Test di SICUREZZA degli adapter veri: JwtTokenProvider (token JWT) e Argon2PasswordHasher (password).

Che cosa prova: ciò che è specifico di JWT e Argon2 (contenuto dei claim, firma) e soprattutto i casi
abusivi: token alterati, firmati col segreto sbagliato, senza firma (alg none), senza claim obbligatori,
con claim di tipo sbagliato. Gli scenari comuni a ogni implementazione (andata e ritorno, scadenza,
tipo sbagliato) stanno in test_ports_contract.py.
Livello: unitario (nessun database, nessun HTTP). Scenari: R1-10, R2-05, R2-08, R2-10, R2-11, R2-12.
Come eseguirlo:  pytest tests/test_security.py -v
"""
from datetime import timedelta

import jwt
import pytest

from app.core.config import settings
from app.modules.auth.argon2_password_hasher import Argon2PasswordHasher
from app.modules.auth.jwt_token_provider import JwtTokenProvider
from app.modules.auth.ports import InvalidToken
from tests.fakes import FakeClock
from tests.helpers import (
    OTHER_SECRET, access_payload, alg_none, refresh_payload, signed,
    with_altered_payload, with_altered_signature,
)


@pytest.fixture()
def clock():
    return FakeClock()


@pytest.fixture()
def provider(clock):
    return JwtTokenProvider(settings.jwt_secret, "HS256", 3600, 7 * 24 * 3600, clock)


def _claims(token: str) -> dict:
    """Legge i claim senza controllare scadenza e iat: serve a ispezionare il contenuto di un token."""
    return jwt.decode(token, settings.jwt_secret, algorithms=["HS256"],
                      options={"verify_exp": False, "verify_iat": False})


# ---------- password (Argon2) ----------
def test_argon2_hash_format():
    """R1-10. Input: una password hashata. Atteso: formato Argon2 ($argon2...), mai la password in chiaro."""
    assert Argon2PasswordHasher().hash("password123").startswith("$argon2")


def test_dummy_verification_runs_a_real_argon2_verification(monkeypatch):
    """R2-05. Input: verify_dummy. Atteso: viene eseguita UNA verifica Argon2 vera su un hash argon2,
    cioè lo stesso lavoro di un login con email esistente: il tempo di risposta non rivela quali email esistono."""
    hasher = Argon2PasswordHasher()
    calls = []
    real_verify = hasher._hasher.verify
    monkeypatch.setattr(hasher._hasher, "verify", lambda pwd, h: calls.append(h) or real_verify(pwd, h))
    hasher.verify_dummy("password123")
    assert len(calls) == 1 and calls[0].startswith("$argon2")


def test_dummy_hash_matches_no_real_password():
    """R2-05. Atteso: l'hash finto non coincide con nessuna password che un utente possa inviare:
    verify_dummy non può mai far entrare qualcuno (non restituisce nulla) e l'hash è diverso a ogni istanza."""
    a, b = Argon2PasswordHasher(), Argon2PasswordHasher()
    assert a._dummy_hash != b._dummy_hash
    assert not a.verify("password123", a._dummy_hash) and not a.verify("", a._dummy_hash)


# ---------- contenuto dei token (usano l'orologio iniettato, non l'ora vera) ----------
def test_access_token_claims_come_from_the_clock(provider, clock):
    """R2-08. Contesto: orologio spostato 2 ore indietro. Input: si emette un access token.
    Atteso: sub e tenant_id = id azienda, type 'access', iat = ora dell'orologio, exp = iat + 3600 s."""
    clock.set(clock.current - timedelta(hours=2))
    claims = _claims(provider.issue_access_token("c1"))
    now = int(clock.current.timestamp())
    assert claims["sub"] == claims["tenant_id"] == "c1" and claims["type"] == "access"
    assert claims["iat"] == now and claims["exp"] == now + 3600


def test_refresh_token_claims_and_returned_expiry(provider, clock):
    """R2-08. Contesto: orologio spostato 2 ore indietro. Input: si emette un refresh token.
    Atteso: type 'refresh', sub, jti uguale a quello restituito, exp = iat + 7 giorni, e la scadenza
    restituita coincide con quella scritta nel token."""
    clock.set(clock.current - timedelta(hours=2))
    issued = provider.issue_refresh_token("c1")
    claims = _claims(issued.token)
    now = int(clock.current.timestamp())
    assert claims["type"] == "refresh" and claims["sub"] == "c1" and claims["jti"] == issued.jti
    assert claims["iat"] == now and claims["exp"] == now + 7 * 24 * 3600
    assert int(issued.expires_at.timestamp()) == claims["exp"]


def test_ttl_can_be_negative_to_make_an_already_expired_token(clock):
    """R2-10. Input: provider con durata dell'access token -10 s. Atteso: il token emesso risulta già scaduto.
    (Serve ai test dell'API per ottenere un token scaduto con firma valida.)"""
    expired = JwtTokenProvider(settings.jwt_secret, "HS256", -10, 3600, clock)
    with pytest.raises(InvalidToken):
        expired.validate(expired.issue_access_token("c1"))


# ---------- abusi ----------
def test_tampered_signature_is_rejected(provider):
    """R2-10. Input: token valido con gli ultimi caratteri della firma cambiati. Atteso: InvalidToken."""
    with pytest.raises(InvalidToken):
        provider.validate(with_altered_signature(provider.issue_access_token("c1")))


def test_tampered_payload_is_rejected(provider):
    """R2-10. Input: token valido in cui il sub è stato cambiato (ci si finge un'altra azienda) lasciando
    la firma originale. Atteso: InvalidToken, la firma non torna."""
    forged = with_altered_payload(provider.issue_access_token("c1"), sub="altra-azienda")
    with pytest.raises(InvalidToken):
        provider.validate(forged)


def test_token_signed_with_another_secret_is_rejected(provider):
    """R2-10. Input: token ben formato ma firmato con un altro segreto. Atteso: InvalidToken."""
    with pytest.raises(InvalidToken):
        provider.validate(signed(access_payload(), OTHER_SECRET))


def test_algorithm_none_is_rejected(provider):
    """R2-10. Input: token con alg 'none' (senza firma). Atteso: InvalidToken: gli algoritmi ammessi sono fissi."""
    with pytest.raises(InvalidToken):
        provider.validate(alg_none(access_payload()))


@pytest.mark.parametrize("missing", ["exp", "iat", "sub", "type"])
def test_access_token_without_a_required_claim_is_rejected(provider, missing):
    """R2-12. Input: token firmato col segreto giusto ma privo di un claim obbligatorio (uno per volta).
    Atteso: InvalidToken. Senza exp non scadrebbe mai."""
    with pytest.raises(InvalidToken):
        provider.validate(signed(access_payload(**{missing: None})))


@pytest.mark.parametrize("missing", ["exp", "iat", "sub", "type", "jti"])
def test_refresh_token_without_a_required_claim_is_rejected(provider, missing):
    """R2-12. Come sopra per il refresh token, che in più deve avere il jti (serve a revocarlo)."""
    with pytest.raises(InvalidToken):
        provider.read_refresh_token(signed(refresh_payload(**{missing: None})))


@pytest.mark.parametrize("claim,value", [
    ("exp", "mai"), ("exp", True), ("exp", None), ("exp", [1]),
    ("iat", "ieri"), ("iat", True), ("iat", {"a": 1}),
    ("sub", 123),
])
def test_signed_token_with_a_claim_of_the_wrong_type_is_rejected(provider, claim, value):
    """R2-12. Input: token firmato bene ma con exp/iat/sub di tipo sbagliato (stringa, booleano, lista...).
    Atteso: InvalidToken, mai un errore interno e mai un token che 'non scade'. Questo caso esiste perché la
    scadenza la controlliamo noi con l'orologio iniettato, non la libreria."""
    token = signed(access_payload(**{claim: value}))
    with pytest.raises(InvalidToken):
        provider.validate(token)


def test_token_issued_in_the_future_is_rejected(provider, clock):
    """R2-10. Input: token con iat 10 minuti dopo l'ora dell'orologio. Atteso: InvalidToken (come faceva
    la libreria con l'ora vera)."""
    now = int(clock.current.timestamp())
    with pytest.raises(InvalidToken):
        provider.validate(signed(access_payload(now=now + 600, exp=now + 1200)))
