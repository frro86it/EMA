"""Test di CONTRATTO delle porte di sicurezza: gli stessi scenari girano sul FINTO e sull'adapter VERO.

Che cosa prova: che PasswordHasher, TokenIssuer, AccessTokenValidator e RefreshTokenReader finti (tests/fakes.py) si comportino come quelli veri
(Argon2, JWT). I test del Service usano i finti: se finto e vero passano gli stessi scenari, quei test
restano affidabili. Un futuro adapter (es. token RS256 con JWKS, hash bcrypt) si aggiunge come voce di
`params` e deve passarli tutti.
Livello: C (contratto). Scenari: R1-10, R2-05/06/08/09/10/11/17.
Come eseguirlo:  pytest tests/test_ports_contract.py -v
                 pytest tests/test_ports_contract.py -k real   # solo gli adapter veri
"""
from dataclasses import FrozenInstanceError
from datetime import timedelta

import pytest

from app.core.config import settings
from app.modules.auth.argon2_password_hasher import Argon2PasswordHasher
from app.modules.auth.jwt_token_provider import JwtTokenProvider
from app.modules.auth.ports import (
    AccessTokenValidator, AuthenticatedIdentity, ExpiredToken, InvalidToken, RefreshTokenReader, TokenIssuer,
)
from tests.fakes import FakeClock, FakePasswordHasher, FakeTokenProvider

ACCESS_TTL, REFRESH_TTL = 3600, 7 * 24 * 3600


# ----------------------------------------------------------------- PasswordHasher
@pytest.fixture(params=["fake", "real"])
def hasher(request):
    return FakePasswordHasher() if request.param == "fake" else Argon2PasswordHasher()


def test_hash_is_not_the_password_and_is_salted(hasher):
    """R1-10. Input: la stessa password hashata due volte. Atteso: nessun hash è la password in chiaro e i due
    hash sono diversi (sale casuale)."""
    h1, h2 = hasher.hash("password123"), hasher.hash("password123")
    assert "password123" != h1 and h1 != h2


def test_verify_accepts_the_right_password_only(hasher):
    """R2-03. Input: verify con la password giusta, una sbagliata e una vuota. Atteso: True, False, False."""
    h = hasher.hash("password123")
    assert hasher.verify("password123", h) is True
    assert hasher.verify("sbagliata1", h) is False
    assert hasher.verify("", h) is False


@pytest.mark.parametrize("broken", ["non-un-hash", "", "$argon2id$v=19$m=1$rotto"])
def test_verify_against_a_malformed_hash_is_false_not_an_error(hasher, broken):
    """R2-03. Contesto: nel database c'è un hash illeggibile. Input: verify contro di esso.
    Atteso: False, nessuna eccezione (prima era un errore 500 al login)."""
    assert hasher.verify("password123", broken) is False


def test_verify_dummy_does_the_work_without_a_verdict(hasher):
    """R2-05. Input: verify_dummy con una password qualunque. Atteso: nessun errore e nessun valore restituito:
    serve solo a far spendere al login lo stesso tempo anche quando l'email non esiste."""
    assert hasher.verify_dummy("password123") is None


# ----------------------------------------------------------------- TokenIssuer / AccessTokenValidator / RefreshTokenReader
@pytest.fixture()
def clock():
    return FakeClock()


@pytest.fixture(params=["fake", "real"])
def provider(request, clock):
    if request.param == "fake":
        return FakeTokenProvider(clock, ACCESS_TTL, REFRESH_TTL)
    return JwtTokenProvider(settings.jwt_secret, "HS256", ACCESS_TTL, REFRESH_TTL, clock)


def test_ttl_is_exposed(provider):
    """R2-01. Atteso: access_ttl_seconds è la durata dell'access token (il service la riporta come expires_in)."""
    assert provider.access_ttl_seconds == ACCESS_TTL


def test_access_token_roundtrip(provider):
    """R2-09. Input: si emette un access token e lo si rilegge. Atteso: l'id azienda torna uguale."""
    assert provider.validate(provider.issue_access_token("c1")).subject == "c1"


def test_validate_returns_a_normalized_identity(provider, clock):
    """S2-01. Input: access token emesso adesso, validato. Atteso: `AuthenticatedIdentity` con issuer 'local',
    subject = id con cui è stato emesso, nessuno scope, scadenza = adesso + durata (UTC, con fuso orario; nei JWT `exp` è in secondi interi, quindi
    si tollera meno di 1 secondo).
    È la forma che un adapter OIDC futuro dovrà produrre con il proprio formato di token: chi la usa
    non sa se arriva da un JWT nostro o da Entra."""
    identity = provider.validate(provider.issue_access_token("c1"))
    assert isinstance(identity, AuthenticatedIdentity)
    assert (identity.issuer, identity.subject, identity.scopes) == ("local", "c1", ())
    assert abs(identity.expires_at - (clock.now() + timedelta(seconds=ACCESS_TTL))) < timedelta(seconds=1)
    assert identity.expires_at.tzinfo is not None


def test_authenticated_identity_is_immutable():
    """S2-02. Atteso: `AuthenticatedIdentity` è congelata: dopo la validazione nessuno può cambiare
    chi è la persona autenticata (es. un modulo che cambia `subject` per sbaglio)."""
    identity = AuthenticatedIdentity("local", "c1", (), FakeClock().now())
    with pytest.raises(FrozenInstanceError):
        identity.subject = "altro"  # type: ignore[misc]


def test_each_port_is_a_separate_small_contract(provider):
    """S2-03. Atteso: le tre capacità sono tre contratti distinti e ciascuno ha SOLO il proprio metodo
    (Interface Segregation): chi valida non può emettere, chi emette non può leggere i refresh. L'adapter
    JWT li soddisfa tutti e tre con una sola classe, un adapter OIDC ne soddisferà uno solo."""
    def members(proto):
        methods = {n for n, v in vars(proto).items() if not n.startswith("_") and callable(v)}
        return methods | set(getattr(proto, "__annotations__", {}))
    assert members(AccessTokenValidator) == {"validate"}
    assert members(RefreshTokenReader) == {"read_refresh_token"}
    assert members(TokenIssuer) == {"access_ttl_seconds", "issue_access_token", "issue_refresh_token"}
    for proto in (AccessTokenValidator, RefreshTokenReader, TokenIssuer):
        assert all(hasattr(provider, name) for name in members(proto))


def test_refresh_token_roundtrip_and_expiry(provider, clock):
    """R2-08. Input: si emette un refresh token e lo si rilegge. Atteso: id azienda e jti uguali a quelli
    emessi, e scadenza = adesso + 7 giorni (secondo l'orologio iniettato)."""
    issued = provider.issue_refresh_token("c1")
    claims = provider.read_refresh_token(issued.token)
    assert (claims.company_id, claims.jti) == ("c1", issued.jti)
    assert issued.expires_at == clock.now() + timedelta(seconds=REFRESH_TTL)


def test_every_refresh_token_has_its_own_jti(provider):
    """R2-06. Input: due refresh token per la stessa azienda. Atteso: jti e token diversi (ognuno si revoca da solo)."""
    a, b = provider.issue_refresh_token("c1"), provider.issue_refresh_token("c1")
    assert a.jti != b.jti and a.token != b.token


def test_token_of_the_wrong_kind_is_rejected(provider):
    """R2-11. Input: un access token letto come refresh e viceversa. Atteso: InvalidToken in entrambi i casi."""
    with pytest.raises(InvalidToken):
        provider.read_refresh_token(provider.issue_access_token("c1"))
    with pytest.raises(InvalidToken):
        provider.validate(provider.issue_refresh_token("c1").token)


@pytest.mark.parametrize("junk", ["", "abc", "a.b.c", "....", "Bearer x", "fake-access", "fake-access:a:b"])
def test_garbage_is_rejected(provider, junk):
    """R2-10/17. Input: stringhe che non sono token. Atteso: InvalidToken per tutte, mai un'altra eccezione."""
    with pytest.raises(InvalidToken):
        provider.validate(junk)
    with pytest.raises(InvalidToken):
        provider.read_refresh_token(junk)


def test_access_token_expires_with_the_injected_clock(provider, clock):
    """R2-10. Input: access token emesso adesso; l'orologio avanza di 59 minuti, poi di altri 2 minuti.
    Atteso: dopo 59 minuti è ancora valido, dopo 61 solleva ExpiredToken. La scadenza segue l'orologio
    iniettato, non l'ora vera."""
    token = provider.issue_access_token("c1")
    clock.advance(minutes=59)
    assert provider.validate(token).subject == "c1"
    clock.advance(minutes=2)
    with pytest.raises(ExpiredToken):
        provider.validate(token)


def test_refresh_token_expires_with_the_injected_clock(provider, clock):
    """R2-17. Input: refresh token emesso adesso; l'orologio avanza di 6 giorni, poi di altri 2.
    Atteso: dopo 6 giorni valido, dopo 8 ExpiredToken."""
    token = provider.issue_refresh_token("c1").token
    clock.advance(days=6)
    assert provider.read_refresh_token(token).company_id == "c1"
    clock.advance(days=2)
    with pytest.raises(ExpiredToken):
        provider.read_refresh_token(token)


def test_an_expired_token_is_also_an_invalid_token(provider, clock):
    """R2-10. Atteso: ExpiredToken è una sottoclasse di InvalidToken, quindi chi gestisce solo InvalidToken
    (service, logout) copre anche i token scaduti; solo la guardia HTTP distingue 'scaduto' da 'non valido'."""
    token = provider.issue_access_token("c1")
    clock.advance(hours=2)
    with pytest.raises(InvalidToken):
        provider.validate(token)
