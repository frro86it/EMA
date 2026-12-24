"""Test del SERVICE di Jobs (app/modules/jobs/service.py) con repository, lookup, orologio e UnitOfWork FINTI.

Che cosa prova la logica dei casi d'uso, senza database né HTTP: pubblicare un annuncio (R4), vedere elenco e dettaglio
pubblici con il nome dell'azienda (R5), vedere i propri annunci. Verifica in particolare: commit solo quando si scrive,
nome azienda SEMPRE presente (mai inventato: se manca è un errore di coerenza), recupero dei nomi 'a lotto' (una sola
chiamata per tutta la pagina) e che il company_id usato per scrivere sia quello ricevuto dal contesto autenticato.
Livello: S (service). Scenari: R4/R5 (JSV-01..14). Come eseguirlo:  pytest tests/test_jobs_service.py -v
"""
from datetime import timedelta

import pytest

from app.modules.auth.domain import Company
from app.modules.jobs.domain import DataInconsistency, InvalidJob, JobNotFound
from app.modules.jobs.service import JobService
from tests.fakes import FakeClock, FakeCompanyLookup, FakeCompanyRepository, FakeJobRepository, FakeUnitOfWork


class World:
    """Un 'mondo' di prova: aziende, annunci, lookup, UnitOfWork e orologio finti, collegati al Service."""

    def __init__(self):
        self.clock = FakeClock()
        self.companies = FakeCompanyRepository()
        self.jobs = FakeJobRepository(self.companies)
        self.lookup = FakeCompanyLookup(self.companies)
        self.uow = FakeUnitOfWork()
        self.service = JobService(jobs=self.jobs, companies=self.lookup, uow=self.uow, clock=self.clock)

    def company(self, name="Acme") -> str:
        c = Company.create(name, f"{name.lower()}@x.it", "hash", self.clock.now())
        self.companies.add(c)
        return c.id


@pytest.fixture()
def w():
    return World()


def test_publish_saves_the_job_for_the_given_company_and_commits_once(w):
    """JSV-01. Contesto: azienda esistente. Input: publish con titolo e descrizione. Atteso: un annuncio salvato con
    quell'azienda, l'istante dell'orologio iniettato, UN commit; il risultato porta anche il nome dell'azienda."""
    cid = w.company("Acme")
    view = w.service.publish(cid, "Cuoco", "Cucina italiana")
    stored = w.jobs.get_by_id(view.job.id)
    assert stored.company_id == cid and stored.created_at == w.clock.now()
    assert (view.job.title, view.job.description, view.company_name) == ("Cuoco", "Cucina italiana", "Acme")
    assert w.uow.commits == 1 and w.uow.rollbacks == 0


def test_publish_with_invalid_data_saves_nothing_and_does_not_commit(w):
    """JSV-02. Input: titolo vuoto. Atteso: InvalidJob, nessun annuncio salvato, nessun commit."""
    cid = w.company()
    with pytest.raises(InvalidJob):
        w.service.publish(cid, "   ", "Descrizione")
    assert w.jobs.items == {} and w.uow.commits == 0


def test_publish_for_a_missing_company_is_a_consistency_error(w):
    """JSV-03. Contesto: l'id azienda non corrisponde ad alcuna azienda (es. cancellata dopo il login). Atteso:
    DataInconsistency, nulla salvato, nessun commit, e nessun nome inventato."""
    with pytest.raises(DataInconsistency):
        w.service.publish("azienda-fantasma", "Cuoco", "Cucina")
    assert w.jobs.items == {} and w.uow.commits == 0


def test_publish_rolls_back_when_the_repository_refuses_the_job(w):
    """JSV-04. Contesto: il repository rifiuta l'annuncio (la chiave esterna scatta nonostante il controllo, es. gara con
    la cancellazione dell'azienda). Atteso: rollback, DataInconsistency propagata, nessun commit."""
    cid = w.company()

    def refuse(job):
        raise DataInconsistency("azienda sparita")
    w.jobs.add = refuse
    with pytest.raises(DataInconsistency):
        w.service.publish(cid, "Cuoco", "Cucina")
    assert w.uow.rollbacks == 1 and w.uow.commits == 0


def test_get_returns_the_job_with_its_company_name(w):
    """JSV-05. Input: id di un annuncio esistente. Atteso: JobView con l'annuncio e il nome dell'azienda; nessun commit."""
    cid = w.company("Beta")
    published = w.service.publish(cid, "Cuoco", "Cucina")
    w.uow.commits = 0
    view = w.service.get(published.job.id)
    assert view.job.id == published.job.id and view.company_name == "Beta"
    assert w.uow.commits == 0


def test_get_of_unknown_job_raises_job_not_found(w):
    """JSV-06. Input: id inesistente. Atteso: JobNotFound."""
    with pytest.raises(JobNotFound):
        w.service.get("non-esiste")


def test_get_never_invents_a_company_name(w):
    """JSV-07. Contesto: un annuncio la cui azienda NON esiste (incoerenza imprevista). Input: get. Atteso:
    DataInconsistency, non un nome vuoto o 'azienda sconosciuta': il nome è obbligatorio e non si inventa."""
    cid = w.company()
    job_id = w.service.publish(cid, "Cuoco", "Cucina").job.id
    del w.companies.items[cid]
    with pytest.raises(DataInconsistency):
        w.service.get(job_id)


def test_list_public_is_newest_first_with_names_from_a_single_lookup_call(w):
    """JSV-08. Contesto: 5 annunci di 3 aziende. Input: list_public. Atteso: dal più recente, ognuno col nome della
    SUA azienda, e UNA sola chiamata find_by_ids con i soli id distinti (niente N+1: non una chiamata per annuncio)."""
    a, b, c = w.company("Acme"), w.company("Beta"), w.company("Gamma")
    for cid in (a, b, a, c, b):
        w.clock.advance(minutes=1)
        w.service.publish(cid, f"annuncio-{w.clock.now().minute}", "d")
    w.lookup.calls.clear()
    views = w.service.list_public(limit=50, offset=0)
    assert len(views) == 5
    assert [v.job.created_at for v in views] == sorted((v.job.created_at for v in views), reverse=True)
    expected = {a: "Acme", b: "Beta", c: "Gamma"}
    assert all(v.company_name == expected[v.job.company_id] for v in views)
    assert w.lookup.calls == [{a, b, c}]


def test_list_public_of_an_empty_board_does_not_call_the_lookup(w):
    """JSV-09. Contesto: nessun annuncio. Atteso: lista vuota e nessuna chiamata a CompanyLookup (nulla da cercare)."""
    assert w.service.list_public(limit=50, offset=0) == []
    assert w.lookup.calls == []


def test_list_public_fails_as_a_whole_if_one_company_is_missing(w):
    """JSV-10. Contesto: tra gli annunci uno ha un'azienda inesistente. Atteso: DataInconsistency per tutto l'elenco,
    non una lista con un nome mancante o inventato."""
    a, b = w.company("Acme"), w.company("Beta")
    w.service.publish(a, "uno", "d")
    w.service.publish(b, "due", "d")
    del w.companies.items[b]
    with pytest.raises(DataInconsistency):
        w.service.list_public(limit=50, offset=0)


def test_list_public_passes_pagination_to_the_repository(w):
    """JSV-11. Contesto: 5 annunci. Input: limit=2, offset=2. Atteso: i due annunci centrali (dal più recente)."""
    a = w.company()
    titles = []
    for n in range(5):
        w.clock.advance(minutes=1)
        titles.append(w.service.publish(a, f"t{n}", "d").job.title)
    page = w.service.list_public(limit=2, offset=2)
    assert [v.job.title for v in page] == ["t2", "t1"]


def test_list_for_company_returns_only_its_own_jobs(w):
    """JSV-12. Contesto: annunci di due aziende. Input: list_for_company(A). Atteso: solo quelli di A, col nome di A;
    per un'azienda senza annunci: lista vuota."""
    a, b, c = w.company("Acme"), w.company("Beta"), w.company("Gamma")
    w.service.publish(a, "di-a", "d")
    w.service.publish(b, "di-b", "d")
    mine = w.service.list_for_company(a, limit=50, offset=0)
    assert [(v.job.title, v.company_name) for v in mine] == [("di-a", "Acme")]
    assert w.service.list_for_company(c, limit=50, offset=0) == []


def test_reads_never_commit(w):
    """JSV-13. Input: get, list_public, list_for_company. Atteso: zero commit e zero rollback (le letture non toccano
    la transazione)."""
    a = w.company()
    job_id = w.service.publish(a, "t", "d").job.id
    w.uow.commits = w.uow.rollbacks = 0
    w.service.get(job_id), w.service.list_public(50, 0), w.service.list_for_company(a, 50, 0)
    assert (w.uow.commits, w.uow.rollbacks) == (0, 0)


def test_the_creation_instant_comes_from_the_injected_clock(w):
    """JSV-14. Input: si sposta l'orologio finto tra due pubblicazioni. Atteso: gli istanti salvati sono quelli dell'orologio
    (il Service non usa l'ora di sistema)."""
    a = w.company()
    first = w.service.publish(a, "uno", "d").job.created_at
    w.clock.advance(hours=2)
    second = w.service.publish(a, "due", "d").job.created_at
    assert second - first == timedelta(hours=2)
