"""Test di CONTRATTO di CompanyLookup (auth/public.py): gli stessi scenari sul finto e sull'adapter SQL.

Che cosa prova: Jobs ottiene il nome di più aziende con UNA chiamata (`find_by_ids`) e riceve solo id e nome.
Il finto in tests/fakes.py e `SQLCompanyLookup` devono comportarsi allo stesso modo, altrimenti i test del Service
di Jobs (che usano il finto) non sarebbero affidabili. Aggiunge due prove solo SQL: una sola query per N aziende
(niente N+1) e nessun commit (la lettura non chiude la transazione di chi la usa).
Livello: C (contratto) + SQL. Scenari: CLK-01..07. Decisione: ADR 0006 §5.
Come eseguirlo:  pytest tests/test_company_lookup_contract.py -v
"""
import pytest
from sqlalchemy import event
from sqlmodel import Session

from app.core.clock import utcnow
from app.modules.auth.domain import Company
from app.modules.auth.public import CompanyInfo
from app.modules.auth.sql_company_lookup import SQLCompanyLookup
from app.modules.auth.sql_repository import SQLCompanyRepository, SQLUnitOfWork
from tests.fakes import FakeCompanyLookup, FakeCompanyRepository


@pytest.fixture(params=["fake", "sql"])
def env(request, file_engine):
    """(lookup, aggiungi_azienda, commit) per l'implementazione in prova. `aggiungi_azienda` salva con il
    repository della stessa implementazione e restituisce l'azienda."""
    if request.param == "fake":
        repo = FakeCompanyRepository()
        yield FakeCompanyLookup(repo), repo.add, lambda: None
    else:
        with Session(file_engine) as session:
            repo = SQLCompanyRepository(session)
            yield SQLCompanyLookup(session), repo.add, SQLUnitOfWork(session).commit


def company(name="Acme", email="hr@acme.it") -> Company:
    return Company.create(name, email, "hash-segreto", utcnow())


def test_known_ids_give_id_and_name_only(env):
    """CLK-01. Contesto: due aziende salvate. Input: find_by_ids con i loro id. Atteso: un dict id -> CompanyInfo con
    esattamente company_id e name (valori corretti)."""
    lookup, add, commit = env
    a, b = company("Acme", "a@x.it"), company("Beta", "b@x.it")
    add(a), add(b), commit()
    found = lookup.find_by_ids({a.id, b.id})
    assert found == {a.id: CompanyInfo(a.id, "Acme"), b.id: CompanyInfo(b.id, "Beta")}


def test_result_values_carry_no_private_data(env):
    """CLK-02. Atteso: i valori sono CompanyInfo e non hanno email né password_hash: il contratto non fa uscire
    l'entità Company né le sue colonne."""
    lookup, add, commit = env
    a = company()
    add(a), commit()
    info = lookup.find_by_ids({a.id})[a.id]
    assert type(info) is CompanyInfo
    assert not hasattr(info, "email") and not hasattr(info, "password_hash")


def test_unknown_ids_are_absent_from_the_result(env):
    """CLK-03. Input: un id che esiste e uno che non esiste. Atteso: solo quello che esiste; l'altro è assente (nessun
    errore, nessun nome inventato). Sta al chiamante decidere cosa fare di un'assenza."""
    lookup, add, commit = env
    a = company()
    add(a), commit()
    found = lookup.find_by_ids({a.id, "id-che-non-esiste"})
    assert set(found) == {a.id}


def test_empty_set_gives_an_empty_dict(env):
    """CLK-04. Input: insieme vuoto (es. elenco di annunci vuoto). Atteso: {} senza errori."""
    lookup, _, _ = env
    assert lookup.find_by_ids(set()) == {}


def test_only_unknown_ids_give_an_empty_dict(env):
    """CLK-05. Input: solo id inesistenti. Atteso: {}."""
    lookup, _, _ = env
    assert lookup.find_by_ids({"x", "y"}) == {}


def test_sql_lookup_uses_one_query_for_many_companies(file_engine):
    """CLK-06 (solo SQL). Contesto: 5 aziende. Input: find_by_ids con tutti gli id. Atteso: UNA sola istruzione
    SELECT (non una per azienda), con i valori passati come parametri. Verifica il recupero 'a lotto' che evita il
    problema N+1 nell'elenco degli annunci."""
    with Session(file_engine) as session:
        repo = SQLCompanyRepository(session)
        companies = [company(f"Azienda {i}", f"{i}@x.it") for i in range(5)]
        for c in companies:
            repo.add(c)
        SQLUnitOfWork(session).commit()
        statements: list[str] = []

        @event.listens_for(file_engine, "before_cursor_execute")
        def _count(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        found = SQLCompanyLookup(session).find_by_ids({c.id for c in companies})
        event.remove(file_engine, "before_cursor_execute", _count)
    assert len(found) == 5
    selects = [s for s in statements if s.lstrip().upper().startswith("SELECT")]
    assert len(selects) == 1, selects
    assert "password_hash" not in selects[0] and "email" not in selects[0]   # legge solo le colonne che servono


def test_sql_lookup_does_not_commit(file_engine):
    """CLK-07 (solo SQL). Contesto: un'azienda aggiunta ma NON ancora confermata (flush senza commit). Input:
    find_by_ids nella stessa sessione, poi rollback. Atteso: la lettura vede l'azienda (stessa transazione), ma dopo
    il rollback l'azienda non c'è: il lookup non ha chiuso la transazione di chi lo usa."""
    with Session(file_engine) as session:
        repo = SQLCompanyRepository(session)
        c = company()
        repo.add(c)
        assert set(SQLCompanyLookup(session).find_by_ids({c.id})) == {c.id}
        session.rollback()
        assert SQLCompanyLookup(session).find_by_ids({c.id}) == {}
