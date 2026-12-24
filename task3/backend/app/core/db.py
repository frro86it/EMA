"""Connessione al database e sessione per le richieste.

Funziona con SQLite (oggi) e PostgreSQL (Fase 2, anche Azure Database for PostgreSQL): l'unico
punto che conosce le differenze è `engine_options`. Il database si sceglie con DATABASE_URL.
"""
from sqlalchemy import event
from sqlalchemy.engine import Engine, make_url
from sqlmodel import Session, SQLModel, create_engine

from app.core.config import settings


def engine_options(url: str) -> dict:
    """Parametri di create_engine adatti al tipo di database indicato nell'URL."""
    if make_url(url).get_backend_name() == "sqlite":
        # check_same_thread=False: FastAPI usa thread diversi per le richieste (solo SQLite)
        return {"connect_args": {"check_same_thread": False}}
    # Server di rete (PostgreSQL...): prima di usare una connessione del pool, verifica che sia viva
    return {"pool_pre_ping": True}


def uses_sqlite_pragmas(url: str) -> bool:
    """True solo per SQLite: `PRAGMA ...` è un comando SQLite e su PostgreSQL farebbe fallire la connessione."""
    return make_url(url).get_backend_name() == "sqlite"


def enable_sqlite_foreign_keys(engine: Engine) -> None:
    """Attiva le chiavi esterne su OGNI nuova connessione SQLite dell'engine.

    SQLite le ignora di default, e il PRAGMA vale per la singola connessione (non per il database): per questo
    si aggancia all'evento `connect` e non si esegue una volta sola. Senza, `jobs.company_id` potrebbe puntare
    a un'azienda inesistente senza che nessuno se ne accorga. Su PostgreSQL le chiavi esterne sono sempre attive."""
    @event.listens_for(engine, "connect")
    def _foreign_keys_on(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def build_engine(url: str) -> Engine:
    engine = create_engine(url, **engine_options(url))
    if uses_sqlite_pragmas(url):
        enable_sqlite_foreign_keys(engine)
    return engine


engine = build_engine(settings.database_url)


def create_db_and_tables() -> None:
    SQLModel.metadata.create_all(engine)


def get_session():
    """Dependency: una sessione per richiesta, chiusa alla fine."""
    with Session(engine) as session:
        yield session
