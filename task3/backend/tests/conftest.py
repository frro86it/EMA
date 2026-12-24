"""Strumenti condivisi dai test: segreto di prova, orologio controllabile, database, client HTTP.

Non contiene test. Le fixture qui dentro sono disponibili a tutti i file di tests/.
"""
import os

# Il server NON parte senza JWT_SECRET (correzione 1): i test ne impostano uno di prova
# PRIMA di importare l'app. Se esiste un .env vero, l'ambiente ha comunque la precedenza.
os.environ.setdefault("AUTH_MODE", "local")   # modalità esplicita: i test usano il provider locale
os.environ.setdefault("JWT_SECRET", "segreto-di-prova-solo-per-i-test-0123456789abcdef")

from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, Session, create_engine

import app.core.clock as clock_module
from app.core.db import enable_sqlite_foreign_keys, get_session
from app.main import app
from app.modules.auth import sql_models  # noqa: F401  (registra le tabelle)
from app.modules.jobs import sql_models as _jobs_sql_models  # noqa: F401  (registra la tabella jobs)
from app.modules.applications import sql_models as _applications_sql_models  # noqa: F401  (registra la tabella applications)
from tests.fakes import FakeClock


@pytest.fixture(autouse=True)
def no_real_database_on_startup(monkeypatch):
    """All'avvio l'app creerebbe bacheca.db: nei test non deve toccare il file vero."""
    monkeypatch.setattr("app.main.create_db_and_tables", lambda: None)


# ---------- orologio ----------
@pytest.fixture()
def clock(monkeypatch):
    """Ferma `utcnow()` (e quindi l'orologio di sistema dell'app) a un istante deciso dal test.

    Serve ai test che passano dall'app vera (API). Anche la scadenza dei token segue questo orologio:
    per provare un token scaduto si emette il token e poi si fa avanzare l'orologio (clock.advance(days=8)).
    I test del Service non ne hanno bisogno: ricevono un FakeClock dal costruttore.
    """
    fake = FakeClock()

    class _FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fake.current if tz else fake.current.replace(tzinfo=None)

    monkeypatch.setattr(clock_module, "datetime", _FrozenDatetime)
    return fake


# ---------- database ----------
@pytest.fixture()
def memory_engine():
    """DB in memoria: veloce, una sola connessione condivisa. Per i test dell'API intera."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    enable_sqlite_foreign_keys(engine)        # come in produzione: le chiavi esterne di SQLite vanno attivate
    SQLModel.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def file_engine(tmp_path):
    """DB su FILE temporaneo: ogni Session ha la sua connessione, come in produzione.
    Serve per dimostrare cosa vede un'altra sessione dopo commit, flush o rollback."""
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False}
    )
    enable_sqlite_foreign_keys(engine)
    SQLModel.metadata.create_all(engine)
    yield engine
    engine.dispose()


# ---------- client HTTP ----------
@pytest.fixture()
def client(memory_engine):
    """L'API intera (router, dipendenze, service, SQL) su un DB in memoria.
    Gli errori imprevisti diventano risposte 500 invece di eccezioni nel test."""

    def override():
        with Session(memory_engine) as s:
            yield s

    app.dependency_overrides[get_session] = override
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
    app.dependency_overrides.clear()
