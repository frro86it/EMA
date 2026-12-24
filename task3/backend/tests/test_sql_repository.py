"""Test di INTEGRAZIONE dei repository SQL con un vero database SQLite.

Che cosa prova: query, mapper entità <-> riga, vincolo UNIQUE, e soprattutto la transazione:
cosa vede un'ALTRA connessione dopo flush, commit e rollback. Per questo la seconda parte usa un
database su FILE temporaneo con due sessioni (il DB in memoria ha una sola connessione condivisa e
non potrebbe dimostrarlo).
Livello: C (integrazione SQL). Scenari: R1-01/03/05, R2-15, R2-18, R3-01.
Come eseguirlo:  pytest tests/test_sql_repository.py -v
"""
import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, func, select

from app.core.clock import utcnow
from app.modules.auth import sql_models  # noqa: F401  (registra le tabelle)
from app.modules.auth.domain import Company, EmailAlreadyUsed, RefreshToken
from app.modules.auth.sql_models import CompanyRow
from app.modules.auth.sql_repository import (
    SQLCompanyRepository, SQLRefreshTokenRepository, SQLUnitOfWork,
)


@pytest.fixture()
def session():
    """Una sessione su DB in memoria: basta per i test che usano una sola connessione."""
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s
    engine.dispose()


def make_company(email="hr@acme.it"):
    return Company.create("Acme", email, "hash", utcnow())


def make_token(jti, company="c1"):
    now = utcnow()
    return RefreshToken(jti=jti, company_id=company, expires_at=now, created_at=now)


# =================== una sola connessione (DB in memoria) ===================
def test_company_roundtrip_returns_domain_entity(session):
    """R1-01. Input: add di un'azienda, commit, ricerca per email e per id.
    Atteso: si ottiene un Company di dominio (non una riga) con gli stessi dati; id o email
    inesistenti restituiscono None."""
    repo, uow = SQLCompanyRepository(session), SQLUnitOfWork(session)
    c = make_company()
    repo.add(c)
    uow.commit()
    found = repo.find_by_email("hr@acme.it")
    assert isinstance(found, Company)
    assert (found.id, found.name, found.password_hash) == (c.id, "Acme", "hash")
    assert repo.get_by_id(c.id).email == "hr@acme.it"
    assert repo.get_by_id("inesistente") is None and repo.find_by_email("x@y.it") is None


def test_unique_email_violation_becomes_domain_error(session):
    """R1-03. Input: due aziende con la stessa email ma id diversi.
    Atteso: la seconda solleva EmailAlreadyUsed (errore di dominio, non SQLAlchemy); dopo il
    rollback la sessione è di nuovo utilizzabile."""
    repo, uow = SQLCompanyRepository(session), SQLUnitOfWork(session)
    repo.add(make_company())
    uow.commit()
    with pytest.raises(EmailAlreadyUsed):
        repo.add(make_company())
    uow.rollback()
    repo.add(make_company("altra@acme.it"))
    uow.commit()
    assert repo.find_by_email("altra@acme.it") is not None


def test_repository_does_not_commit_by_itself(session):
    """Regola di architettura. Input: add senza commit, poi rollback.
    Atteso: l'azienda sparisce: il repository scrive (flush) ma la transazione la chiude solo il UnitOfWork."""
    repo = SQLCompanyRepository(session)
    repo.add(make_company())
    session.rollback()
    assert repo.find_by_email("hr@acme.it") is None


def test_token_add_save_and_list_active(session):
    """R2-16/R3-01. Contesto: tre token (due della stessa azienda, uno di un'altra). Input: si
    revoca uno e si salva. Atteso: list_active vede solo i token attivi dell'azienda richiesta."""
    tokens, uow = SQLRefreshTokenRepository(session), SQLUnitOfWork(session)
    a, b, other = make_token("aaa"), make_token("bbb"), make_token("ccc", "c2")
    for t in (a, b, other):
        tokens.add(t)
    uow.commit()
    assert {t.jti for t in tokens.list_active_by_company("c1")} == {"aaa", "bbb"}

    a.revoke(utcnow())
    tokens.save(a)
    uow.commit()
    assert tokens.get_by_jti("aaa").is_revoked
    assert {t.jti for t in tokens.list_active_by_company("c1")} == {"bbb"}
    assert tokens.get_by_jti("zzz") is None


def test_save_unknown_token_raises(session):
    """R3-05. Input: save() di un token che non è nel database. Atteso: LookupError."""
    with pytest.raises(LookupError):
        SQLRefreshTokenRepository(session).save(make_token("x", "c"))


# ============== due connessioni (DB su file): la transazione vera ==============
def count_companies(engine) -> int:
    with Session(engine) as s:
        return s.exec(select(func.count()).select_from(CompanyRow)).one()


def test_committed_data_is_visible_to_another_session(file_engine):
    """R1-01. Input: la sessione A salva un'azienda e fa commit. Atteso: la sessione B (altra connessione) la vede."""
    with Session(file_engine) as a, Session(file_engine) as b:
        SQLCompanyRepository(a).add(make_company())
        SQLUnitOfWork(a).commit()
        assert SQLCompanyRepository(b).find_by_email("hr@acme.it") is not None


def test_flushed_but_uncommitted_data_is_invisible_to_another_session(file_engine):
    """R1-05. Input: la sessione A fa add (flush: l'INSERT parte) ma non commit.
    Atteso: la sessione B non vede nulla. Il repository da solo non rende i dati definitivi."""
    with Session(file_engine) as a, Session(file_engine) as b:
        SQLCompanyRepository(a).add(make_company())
        assert SQLCompanyRepository(b).find_by_email("hr@acme.it") is None
        SQLUnitOfWork(a).rollback()


def test_rollback_discards_the_insert_for_good(file_engine):
    """R1-05. Input: add, poi rollback. Atteso: nel database non resta nessuna azienda."""
    with Session(file_engine) as a:
        SQLCompanyRepository(a).add(make_company())
        SQLUnitOfWork(a).rollback()
    assert count_companies(file_engine) == 0


def test_race_between_two_registrations_is_stopped_by_the_database(file_engine):
    """R1-05. Sequenza: B controlla (nessun duplicato), A registra e fa commit, B prova a scrivere.
    Atteso: B riceve EmailAlreadyUsed (scatta l'UNIQUE del database) e nel database resta una sola riga."""
    with Session(file_engine) as a, Session(file_engine) as b:
        repo_a, repo_b = SQLCompanyRepository(a), SQLCompanyRepository(b)
        assert repo_b.find_by_email("hr@acme.it") is None
        repo_a.add(make_company())
        SQLUnitOfWork(a).commit()
        with pytest.raises(EmailAlreadyUsed):
            repo_b.add(make_company())
        SQLUnitOfWork(b).rollback()
    assert count_companies(file_engine) == 1


def test_rotation_commit_makes_revocation_and_new_token_visible_together(file_engine):
    """R2-15. Sequenza: si revoca il vecchio token e si aggiunge il nuovo nella stessa transazione, poi commit.
    Atteso: un'altra sessione vede il vecchio revocato e il nuovo attivo, insieme."""
    with Session(file_engine) as a, Session(file_engine) as b:
        tokens_a, uow_a = SQLRefreshTokenRepository(a), SQLUnitOfWork(a)
        old = make_token("vecchio")
        tokens_a.add(old)
        uow_a.commit()
        old.revoke(utcnow())
        tokens_a.save(old)
        tokens_a.add(make_token("nuovo"))
        uow_a.commit()
        seen = SQLRefreshTokenRepository(b)
        assert seen.get_by_jti("vecchio").is_revoked
        assert not seen.get_by_jti("nuovo").is_revoked


def test_rotation_rollback_undoes_both_the_revocation_and_the_new_token(file_engine):
    """R2-15. Sequenza: revoca del vecchio + aggiunta del nuovo, poi rollback (es. un errore a metà).
    Atteso: il vecchio resta attivo e il nuovo non esiste: o succede tutto o niente."""
    with Session(file_engine) as a:
        tokens, uow = SQLRefreshTokenRepository(a), SQLUnitOfWork(a)
        old = make_token("vecchio")
        tokens.add(old)
        uow.commit()
        old.revoke(utcnow())
        tokens.save(old)
        tokens.add(make_token("nuovo"))
        uow.rollback()
    with Session(file_engine) as b:
        seen = SQLRefreshTokenRepository(b)
        assert not seen.get_by_jti("vecchio").is_revoked
        assert seen.get_by_jti("nuovo") is None


def test_revoked_state_survives_in_another_session(file_engine):
    """R3-01. Input: logout = revoca + save + commit. Atteso: una nuova sessione trova il token revocato."""
    with Session(file_engine) as a:
        tokens, uow = SQLRefreshTokenRepository(a), SQLUnitOfWork(a)
        t = make_token("j1")
        tokens.add(t)
        uow.commit()
        t.revoke(utcnow())
        tokens.save(t)
        uow.commit()
    with Session(file_engine) as b:
        assert SQLRefreshTokenRepository(b).get_by_jti("j1").is_revoked


def test_two_sessions_rotating_the_same_token_only_one_wins(file_engine):
    """R2-18 (la race condition). Sequenza: le sessioni A e B leggono entrambe lo stesso token e lo
    vedono ATTIVO (come due richieste di refresh simultanee). A lo revoca e fa commit. Poi B prova a revocarlo.
    Atteso: A ottiene True, B ottiene False. Con "leggi, controlla, scrivi" riuscirebbero entrambe e da un
    solo token nascerebbero due sessioni; con l'UPDATE condizionale del database ne vince una sola."""
    with Session(file_engine) as setup:
        SQLRefreshTokenRepository(setup).add(make_token("j1"))
        SQLUnitOfWork(setup).commit()
    with Session(file_engine) as a, Session(file_engine) as b:
        tokens_a, tokens_b = SQLRefreshTokenRepository(a), SQLRefreshTokenRepository(b)
        assert not tokens_a.get_by_jti("j1").is_revoked
        assert not tokens_b.get_by_jti("j1").is_revoked      # entrambe lo vedono attivo
        assert tokens_a.revoke_if_active("j1", utcnow()) is True
        SQLUnitOfWork(a).commit()
        assert tokens_b.revoke_if_active("j1", utcnow()) is False
        SQLUnitOfWork(b).rollback()


def test_revoke_if_active_is_not_visible_before_commit(file_engine):
    """R2-18. Sequenza: A revoca ma non fa commit. Atteso: un'altra sessione vede ancora il token attivo;
    dopo il rollback di A il token è ancora attivo per tutti (la revoca fa parte della transazione)."""
    with Session(file_engine) as setup:
        SQLRefreshTokenRepository(setup).add(make_token("j1"))
        SQLUnitOfWork(setup).commit()
    with Session(file_engine) as a, Session(file_engine) as b:
        assert SQLRefreshTokenRepository(a).revoke_if_active("j1", utcnow()) is True
        assert not SQLRefreshTokenRepository(b).get_by_jti("j1").is_revoked
        SQLUnitOfWork(a).rollback()
    with Session(file_engine) as c:
        assert not SQLRefreshTokenRepository(c).get_by_jti("j1").is_revoked
