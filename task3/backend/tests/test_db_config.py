"""Test della configurazione del database (app/core/db.py): SQLite oggi, PostgreSQL domani.

Che cosa prova: i parametri di connessione dipendono dall'URL. `check_same_thread` esiste solo per
SQLite e con PostgreSQL farebbe fallire la connessione; PostgreSQL invece ha bisogno di
`pool_pre_ping` per scartare connessioni cadute. Il test non apre connessioni a PostgreSQL (qui non
c'è un server né il driver): verifica le scelte di configurazione. Il test su PostgreSQL vero è della Fase 2.
Livello: config. Scenario: DB-01..04, DB-05..08 (chiavi esterne di SQLite, Fase C).
Come eseguirlo:  pytest tests/test_db_config.py -v
"""
import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import StaticPool
from sqlmodel import create_engine, text

from app.core.db import build_engine, engine_options, enable_sqlite_foreign_keys


@pytest.mark.parametrize("url", [
    "sqlite:///./bacheca.db",
    "sqlite:////tmp/x.db",
    "sqlite://",
    "sqlite+pysqlite:///./x.db",
])
def test_sqlite_urls_get_the_sqlite_only_option(url):
    """DB-01. Input: vari URL SQLite (file relativo, assoluto, memoria, driver esplicito).
    Atteso: connect_args con check_same_thread=False (FastAPI usa thread diversi) e nessun pool_pre_ping."""
    options = engine_options(url)
    assert options["connect_args"] == {"check_same_thread": False}
    assert "pool_pre_ping" not in options


@pytest.mark.parametrize("url", [
    "postgresql://utente:pw@localhost:5432/bacheca",
    "postgresql+psycopg://utente:pw@db.postgres.database.azure.com:5432/bacheca?sslmode=require",
    "postgresql+asyncpg://utente:pw@localhost/bacheca",
    "mysql+pymysql://utente:pw@localhost/bacheca",
])
def test_other_databases_get_no_sqlite_option(url):
    """DB-02. Input: URL PostgreSQL (anche Azure, con driver diversi) e MySQL.
    Atteso: nessun connect_args (il parametro SQLite li farebbe fallire) e pool_pre_ping attivo."""
    options = engine_options(url)
    assert "connect_args" not in options
    assert options["pool_pre_ping"] is True


def test_url_scheme_is_matched_exactly():
    """DB-03. Input: un URL che CONTIENE 'sqlite' ma non è SQLite (es. nome del database).
    Atteso: trattato come non-SQLite: si guarda lo schema dell'URL, non una parola qualsiasi."""
    options = engine_options("postgresql://u:p@host/sqlite_backup")
    assert "connect_args" not in options


def test_build_engine_makes_a_working_sqlite_engine():
    """DB-04. Input: build_engine('sqlite://'). Atteso: un engine che esegue una query semplice."""
    engine = build_engine("sqlite://")
    try:
        with engine.connect() as connection:
            assert connection.execute(text("select 1")).scalar() == 1
    finally:
        engine.dispose()    # chiude davvero la connessione SQLite


# ---- Fase C: SQLite ignora le chiavi esterne se non si attiva PRAGMA foreign_keys su OGNI connessione ----
def _fk_schema(engine):
    with engine.begin() as connection:
        connection.execute(text("create table parent (id text primary key)"))
        connection.execute(text("create table child (id text primary key, parent_id text references parent(id))"))


def test_build_engine_turns_foreign_keys_on_for_every_sqlite_connection(tmp_path):
    """DB-05. Input: build_engine su un file SQLite; si aprono DUE connessioni distinte e si chiede lo stato del PRAGMA.
    Atteso: foreign_keys = 1 su entrambe. In SQLite il PRAGMA vale per la singola connessione: attivarlo una volta
    sola non basterebbe, perché il pool ne apre di nuove."""
    engine = build_engine(f"sqlite:///{tmp_path / 'fk.db'}")
    try:
        with engine.connect() as first, engine.connect() as second:
            assert first.execute(text("pragma foreign_keys")).scalar() == 1
            assert second.execute(text("pragma foreign_keys")).scalar() == 1
    finally:
        engine.dispose()


def test_a_row_pointing_to_a_missing_parent_is_rejected(tmp_path):
    """DB-06. Contesto: tabella figlia con chiave esterna verso il padre. Input: inserimento di un figlio con un
    parent_id che non esiste. Atteso: IntegrityError. Senza il PRAGMA SQLite accetterebbe l'orfano in silenzio."""
    engine = build_engine(f"sqlite:///{tmp_path / 'fk.db'}")
    try:
        _fk_schema(engine)
        with pytest.raises(IntegrityError):
            with engine.begin() as connection:
                connection.execute(text("insert into child values ('c1', 'inesistente')"))
        with engine.begin() as connection:
            connection.execute(text("insert into parent values ('p1')"))
            connection.execute(text("insert into child values ('c1', 'p1')"))
    finally:
        engine.dispose()


def test_enable_sqlite_foreign_keys_can_be_applied_to_a_test_engine():
    """DB-07. Input: un engine SQLite in memoria creato a mano (come nei test) e poi passato a
    enable_sqlite_foreign_keys. Atteso: il PRAGMA risulta attivo, quindi i test possono usare lo stesso
    comportamento della produzione. Senza la funzione lo stato sarebbe 0 (prova che il test non è vuoto)."""
    plain = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with plain.connect() as connection:
        assert connection.execute(text("pragma foreign_keys")).scalar() == 0
    enable_sqlite_foreign_keys(plain)
    plain.dispose()
    fixed = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    enable_sqlite_foreign_keys(fixed)
    with fixed.connect() as connection:
        assert connection.execute(text("pragma foreign_keys")).scalar() == 1
    fixed.dispose()


def test_non_sqlite_urls_do_not_get_the_sqlite_pragma():
    """DB-08. Input: lo schema dell'URL. Atteso: il PRAGMA si collega solo a SQLite (`uses_sqlite_pragmas` è False per
    PostgreSQL): `PRAGMA foreign_keys` è un comando SQLite e farebbe fallire ogni connessione a PostgreSQL, dove
    le chiavi esterne sono sempre attive."""
    from app.core.db import uses_sqlite_pragmas
    assert uses_sqlite_pragmas("sqlite:///x.db") is True
    assert uses_sqlite_pragmas("sqlite://") is True
    assert uses_sqlite_pragmas("postgresql://u:p@h/sqlite_backup") is False
    assert uses_sqlite_pragmas("postgresql+psycopg://u:p@h/db") is False
