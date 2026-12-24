"""Test del DOMINIO (app/modules/auth/domain.py): classi Python pure.

Che cosa prova: le regole che stanno dentro le entità, senza database, senza HTTP, senza token.
Livello: D (dominio). Scenari: R1-01/02 (creazione azienda), R3-01 (revoca di un token).
Come eseguirlo:  pytest tests/test_domain.py -v
"""
from datetime import datetime, timedelta, timezone

from app.modules.auth.domain import Company, RefreshToken

NOW = datetime(2026, 1, 15, 10, 30, tzinfo=timezone.utc)


def test_company_create_generates_a_unique_id_each_time():
    """R1-01. Input: due aziende identiche create di seguito.
    Atteso: id diversi, lunghi 36 caratteri (UUID). L'id lo genera il dominio, non il database."""
    a = Company.create("Acme", "a@acme.it", "hash", NOW)
    b = Company.create("Acme", "a@acme.it", "hash", NOW)
    assert a.id != b.id and len(a.id) == 36


def test_company_create_normalizes_name_and_email():
    """R1-02. Input: nome '  Acme Srl ' ed email '  HR@Acme.IT '.
    Atteso: nome senza spazi ai bordi, email in minuscolo e senza spazi."""
    c = Company.create("  Acme Srl ", "  HR@Acme.IT ", "hash", NOW)
    assert (c.name, c.email) == ("Acme Srl", "hr@acme.it")


def test_company_created_at_is_the_instant_it_is_given():
    """R1-01. Input: un istante deciso dal chiamante (il Service lo prende dall'orologio iniettato).
    Atteso: created_at è esattamente quell'istante, in UTC. Il dominio non legge mai l'ora da solo."""
    c = Company.create("Acme", "a@acme.it", "hash", NOW)
    assert c.created_at == NOW
    assert c.created_at.utcoffset() == timedelta(0)


def test_refresh_token_revoke(clock):
    """R3-01. Input: revoke() su un token attivo.
    Atteso: prima is_revoked è falso; dopo è vero e revoked_at è l'istante indicato."""
    t = RefreshToken(jti="j1", company_id="c1", expires_at=clock.current, created_at=clock.current)
    assert not t.is_revoked
    t.revoke(clock.current)
    assert t.is_revoked and t.revoked_at == clock.current


def test_revoking_twice_keeps_the_first_revocation_date(clock):
    """R3-03. Contesto: token già revocato. Input: un secondo revoke() più tardi.
    Atteso: la data resta quella della prima revoca (regola di business: non si riscrive)."""
    t = RefreshToken(jti="j1", company_id="c1", expires_at=clock.current, created_at=clock.current)
    first = clock.current
    t.revoke(first)
    t.revoke(first + timedelta(hours=1))
    assert t.revoked_at == first
