"""Test di CONTRATTO dei repository: gli stessi scenari girano sul repository FINTO e su quello SQL.

Che cosa prova: che il fake in tests/fakes.py si comporti come il vero repository. Se tutti e due
passano, i test del Service (che usano il fake) restano affidabili. Un futuro repository (es. Firestore)
si aggiunge come terza voce di `params`: se li passa tutti, è intercambiabile.
Livello: C (contratto). Scenari: R1-01/03/10 (aziende), R2-01/15/16 e R3-01/06 (refresh token).
Come eseguirlo:  pytest tests/test_repository_contract.py -v
                 pytest tests/test_repository_contract.py -k sql   # solo il repository SQL
"""
import pytest
from sqlmodel import Session

from app.core.clock import utcnow

from app.modules.auth.domain import Company, EmailAlreadyUsed, RefreshToken
from app.modules.auth.sql_repository import (
    SQLCompanyRepository, SQLRefreshTokenRepository, SQLUnitOfWork,
)
from tests.fakes import FakeCompanyRepository, FakeRefreshTokenRepository


# ---------------------------------------------------------------- aziende
@pytest.fixture(params=["fake", "sql"])
def companies(request, file_engine):
    """Restituisce (repository, funzione_commit) per l'implementazione in prova."""
    if request.param == "fake":
        yield FakeCompanyRepository(), lambda: None
    else:
        with Session(file_engine) as session:
            yield SQLCompanyRepository(session), SQLUnitOfWork(session).commit


def make(email="hr@acme.it", name="Acme"):
    return Company.create(name, email, "hash", utcnow())


def test_added_company_can_be_found_by_email_and_by_id(companies):
    """R1-01. Input: add di un'azienda, commit, poi ricerca per email e per id.
    Atteso: in entrambi i casi un Company di dominio con gli stessi campi (non una riga di tabella)."""
    repo, commit = companies
    c = make()
    repo.add(c)
    commit()
    for found in (repo.find_by_email("hr@acme.it"), repo.get_by_id(c.id)):
        assert isinstance(found, Company)
        assert (found.id, found.name, found.email, found.password_hash) == (
            c.id, "Acme", "hr@acme.it", "hash")


def test_unknown_company_gives_none(companies):
    """R2-04. Input: ricerca di un'email e di un id che non esistono. Atteso: None, mai un errore."""
    repo, _ = companies
    assert repo.find_by_email("nessuno@x.it") is None
    assert repo.get_by_id("inesistente") is None


def test_same_email_twice_raises_a_domain_error(companies):
    """R1-03. Contesto: azienda già salvata. Input: add di un'altra con la stessa email (altro id).
    Atteso: EmailAlreadyUsed, l'errore di dominio (non un errore del database)."""
    repo, commit = companies
    repo.add(make())
    commit()
    with pytest.raises(EmailAlreadyUsed):
        repo.add(make())


def test_two_different_companies_are_both_stored(companies):
    """R1-01. Input: due aziende con email diverse. Atteso: entrambe ritrovabili, con id diversi."""
    repo, commit = companies
    repo.add(make("a@acme.it"))
    repo.add(make("b@acme.it"))
    commit()
    assert repo.find_by_email("a@acme.it").id != repo.find_by_email("b@acme.it").id


def test_returned_company_is_a_copy_not_a_live_view(companies):
    """R1-10. Input: si modifica l'oggetto restituito senza salvarlo.
    Atteso: l'archivio non cambia. Così se il Service dimentica un save(), un test se ne accorge."""
    repo, commit = companies
    repo.add(make())
    commit()
    first = repo.find_by_email("hr@acme.it")
    first.name = "MODIFICATO"
    assert repo.find_by_email("hr@acme.it").name == "Acme"


# ---------------------------------------------------------------- refresh token
@pytest.fixture(params=["fake", "sql"])
def tokens(request, file_engine):
    """Restituisce (repository_token, funzione_commit) per l'implementazione in prova."""
    if request.param == "fake":
        yield FakeRefreshTokenRepository(), lambda: None
    else:
        with Session(file_engine) as session:
            yield SQLRefreshTokenRepository(session), SQLUnitOfWork(session).commit


def make_token(jti, company="c1", now=None):
    from app.core.clock import utcnow
    now = now or utcnow()
    return RefreshToken(jti=jti, company_id=company, expires_at=now, created_at=now)


def test_added_token_is_found_by_jti(tokens):
    """R2-01. Input: add di un refresh token e commit. Atteso: get_by_jti lo restituisce attivo (non revocato)."""
    repo, commit = tokens
    repo.add(make_token("j1"))
    commit()
    found = repo.get_by_jti("j1")
    assert isinstance(found, RefreshToken) and found.jti == "j1" and not found.is_revoked


def test_unknown_jti_gives_none(tokens):
    """R2-17. Input: jti che non esiste. Atteso: None."""
    repo, _ = tokens
    assert repo.get_by_jti("zzz") is None


def test_save_persists_a_revocation(tokens):
    """R3-01. Input: si revoca un token, save(), commit. Atteso: get_by_jti lo restituisce revocato."""
    repo, commit = tokens
    t = make_token("j1")
    repo.add(t)
    commit()
    t.revoke(t.created_at)
    repo.save(t)
    commit()
    assert repo.get_by_jti("j1").is_revoked


def test_save_of_an_unknown_token_raises(tokens):
    """R3-05. Input: save() di un token mai salvato. Atteso: LookupError (errore di programmazione, non silenzio)."""
    repo, _ = tokens
    with pytest.raises(LookupError):
        repo.save(make_token("mai-salvato"))


def test_list_active_returns_only_active_tokens_of_that_company(tokens):
    """R2-16. Contesto: tre token della stessa azienda (uno revocato) e uno di un'altra azienda.
    Atteso: list_active_by_company restituisce solo i due attivi dell'azienda richiesta."""
    repo, commit = tokens
    for t in (make_token("a"), make_token("b"), make_token("c"), make_token("x", company="c2")):
        repo.add(t)
    commit()
    revoked = repo.get_by_jti("c")
    revoked.revoke(revoked.created_at)
    repo.save(revoked)
    commit()
    assert {t.jti for t in repo.list_active_by_company("c1")} == {"a", "b"}
    assert {t.jti for t in repo.list_active_by_company("c2")} == {"x"}
    assert repo.list_active_by_company("nessuna") == []


def test_returned_token_is_a_copy_not_a_live_view(tokens):
    """R3-01. Input: si revoca l'oggetto restituito senza chiamare save(). Atteso: l'archivio non cambia."""
    repo, commit = tokens
    repo.add(make_token("j1"))
    commit()
    t = repo.get_by_jti("j1")
    t.revoke(t.created_at)
    assert not repo.get_by_jti("j1").is_revoked


def test_revoke_if_active_wins_only_once(tokens):
    """R2-18. Contesto: un token attivo. Input: revoke_if_active due volte di fila.
    Atteso: la prima restituisce True e il token risulta revocato con la data indicata; la seconda
    restituisce False (il token era già stato usato) e non cambia la data. È il "chi arriva primo vince"
    che rende la rotazione sicura anche con richieste simultanee."""
    from datetime import timedelta
    repo, commit = tokens
    repo.add(make_token("j1"))
    commit()
    first_moment = make_token("x").created_at
    assert repo.revoke_if_active("j1", first_moment) is True
    commit()
    assert repo.revoke_if_active("j1", first_moment + timedelta(hours=1)) is False
    commit()
    stored = repo.get_by_jti("j1")
    assert stored.is_revoked and stored.revoked_at == first_moment


def test_revoke_if_active_on_unknown_jti_is_false(tokens):
    """R2-18. Input: revoke_if_active su un jti che non esiste. Atteso: False, nessun errore."""
    repo, _ = tokens
    assert repo.revoke_if_active("non-esiste", make_token("x").created_at) is False


def test_revoke_if_active_touches_only_that_token(tokens):
    """R2-18. Contesto: due token attivi della stessa azienda. Input: revoke_if_active su uno.
    Atteso: l'altro resta attivo."""
    repo, commit = tokens
    repo.add(make_token("j1"))
    repo.add(make_token("j2"))
    commit()
    repo.revoke_if_active("j1", make_token("x").created_at)
    commit()
    assert repo.get_by_jti("j2").is_revoked is False
