"""ApplicationService con repository, archivio e Unit of Work FINTI: la logica di business, senza HTTP né disco.

Che cosa prova: l'invio di una candidatura (ordine dei controlli: dati, annuncio, formato PDF, dimensione, salvataggio);
che un rifiuto non lasci né righe né file; la gestione dei guasti tra database e archivio (compensazione: il file si cancella
solo se è CERTO che la candidatura non sia stata confermata; se l'esito è incerto il file si conserva e si segnala); l'accesso
dell'azienda (solo candidature di propri annunci, deciso con JobLookup partendo dall'annuncio MEMORIZZATO, mai da un dato del client).
Livello: S (service). Scenari: R6/R7 (APS-01..24; D2 della revisione: APS-25..30, rollback fallito = esito indeterminato). Come eseguirlo:  pytest tests/test_applications_service.py -v
"""
import io
import logging
from datetime import datetime, timezone

import pytest

from app.modules.applications.domain import (
    Application, ApplicationNotFound, CvUnavailable, DataInconsistency, InvalidApplication, JobNotFound, OutcomeUncertain,
    UnsupportedFileType,
)
from app.modules.applications.ports import FileTooLarge, StorageUnavailable
from app.modules.applications.service import ApplicationService
from app.modules.auth.domain import Company
from app.modules.jobs.domain import Job
from tests.fakes import (
    FakeApplicationRepository, FakeClock, FakeCompanyRepository, FakeFileStorage, FakeJobLookup, FakeJobRepository,
    FakeUnitOfWork,
)

PDF = b"%PDF-1.4\n1 0 obj\n<< >>\nendobj\ntrailer\n<< >>\n%%EOF\n"
MAX = 10_000
DATA = dict(first_name="Mario", last_name="Rossi", email="mario@example.com")


class SpyJobLookup(FakeJobLookup):
    """Registra con quali argomenti viene interrogato il contratto pubblico di jobs."""

    def __init__(self, jobs):
        super().__init__(jobs)
        self.calls = []

    def exists(self, job_id):
        self.calls.append(("exists", job_id))
        return super().exists(job_id)

    def belongs_to_company(self, job_id, company_id):
        self.calls.append(("belongs_to_company", job_id, company_id))
        return super().belongs_to_company(job_id, company_id)


class FailingUnitOfWork(FakeUnitOfWork):
    def __init__(self):
        super().__init__()
        self.fail_commit: Exception | None = None

    def commit(self):
        if self.fail_commit is not None:
            self.commits += 1
            raise self.fail_commit
        super().commit()


@pytest.fixture()
def world():
    class W:
        pass

    w = W()
    w.companies, w.clock = FakeCompanyRepository(), FakeClock()
    w.jobs = FakeJobRepository(w.companies)
    w.acme, w.beta = (Company.create(n, f"{n}@x.it", "h", w.clock.now()) for n in ("Acme", "Beta"))
    w.companies.add(w.acme)
    w.companies.add(w.beta)
    w.job_a = Job.create(w.acme.id, "Annuncio A", "d", w.clock.now())
    w.job_b = Job.create(w.beta.id, "Annuncio B", "d", w.clock.now())
    w.jobs.add(w.job_a)
    w.jobs.add(w.job_b)
    w.repo, w.storage, w.uow = FakeApplicationRepository(w.jobs), FakeFileStorage(), FailingUnitOfWork()
    w.lookup = SpyJobLookup(w.jobs)
    w.service = ApplicationService(applications=w.repo, jobs=w.lookup, storage=w.storage, uow=w.uow,
                                   clock=w.clock, max_cv_bytes=MAX)
    return w


def submit(w, job=None, cv=PDF, **overrides):
    return w.service.submit((job or w.job_a).id, **{**DATA, **overrides}, cv=io.BytesIO(cv))


def nothing_left(w):
    return not w.repo.items and not w.storage.files


# ---------------------------------------------------------------- invio
def test_a_valid_application_is_saved_with_its_cv_and_confirmed(world):
    """APS-01. Input: dati validi, PDF valido, annuncio esistente. Atteso: candidatura salvata con i dati ripuliti, data
    dell'orologio, chiave e dimensione del file; il file nell'archivio è IDENTICO a quello inviato; un solo commit."""
    world.clock.advance(minutes=7)
    a = submit(world, email=" Mario@Example.com ")
    saved = world.repo.get_by_id(a.id)
    assert saved == a and a.job_id == world.job_a.id and a.email == "mario@example.com"
    assert a.created_at == world.clock.now() and a.cv_size == len(PDF)
    assert world.storage.files[a.cv_key] == PDF
    assert world.uow.commits == 1 and world.uow.rollbacks == 0


@pytest.mark.parametrize("override", [{"first_name": ""}, {"last_name": "  "}, {"email": "non-una-email"}])
def test_invalid_applicant_data_is_rejected_before_touching_the_archive(world, override):
    """APS-02. Input: nome vuoto, cognome di soli spazi, email non valida. Atteso: InvalidApplication; l'archivio non è stato
    nemmeno chiamato (nessun file da cancellare); nessuna riga; nessun commit."""
    with pytest.raises(InvalidApplication):
        submit(world, **override)
    assert world.storage.save_calls == 0 and nothing_left(world) and world.uow.commits == 0


def test_an_unknown_job_is_rejected_before_touching_the_archive(world):
    """APS-03. Input: id di un annuncio che non esiste. Atteso: JobNotFound; archivio non chiamato; la verifica è stata fatta
    con JobLookup.exists."""
    with pytest.raises(JobNotFound):
        world.service.submit("non-esiste", **DATA, cv=io.BytesIO(PDF))
    assert ("exists", "non-esiste") in world.lookup.calls
    assert world.storage.save_calls == 0 and nothing_left(world)


@pytest.mark.parametrize("content", [b"", b"<html>ciao</html>", b"MZ\x90\x00 eseguibile %%EOF", b"%PDF-1.4 senza fine", b"PK\x03\x04 zip"])
def test_a_file_that_is_not_a_pdf_is_rejected_by_content(world, content):
    """APS-04. Input: file vuoto, HTML, eseguibile, PDF troncato, zip. Atteso: UnsupportedFileType; archivio non chiamato;
    nessuna riga. Il nome del file e il tipo dichiarato non esistono per il Service: conta solo il contenuto."""
    with pytest.raises(UnsupportedFileType):
        submit(world, cv=content)
    assert world.storage.save_calls == 0 and nothing_left(world)


def test_a_pdf_over_the_limit_is_rejected_and_leaves_nothing(world):
    """APS-05. Input: PDF valido ma più grande del limite. Atteso: FileTooLarge, nessuna riga, nessun file."""
    big = PDF[:-6] + b"x" * MAX + b"\n%%EOF\n"
    with pytest.raises(FileTooLarge):
        submit(world, cv=big)
    assert nothing_left(world) and world.uow.commits == 0


def test_a_pdf_exactly_at_the_limit_is_accepted(world):
    """APS-06. Input: PDF di esattamente MAX byte. Atteso: accettato (limite inclusivo)."""
    exact = PDF[:-6] + b"x" * (MAX - len(PDF) - 1) + b"\n%%EOF\n"
    assert len(exact) == MAX
    assert submit(world, cv=exact).cv_size == MAX


def test_the_whole_file_reaches_the_archive_even_after_the_format_check(world):
    """APS-07. Il controllo del formato legge l'inizio e la fine del file: poi il file va riavvolto. Input: PDF di 5 KB con
    contenuto riconoscibile. Atteso: l'archivio riceve TUTTI i byte, dal primo all'ultimo."""
    body = PDF[:-6] + bytes(range(256)) * 20 + b"\n%%EOF\n"
    a = submit(world, cv=body)
    assert world.storage.files[a.cv_key] == body


def test_the_format_check_reads_only_the_start_and_the_end(world):
    """APS-08. Input: PDF di 9 KB letto tramite un flusso che registra le letture. Atteso: prima del salvataggio il Service legge
    solo poche decine di byte all'inizio e al massimo 1 KB alla fine (non carica il file in memoria)."""
    body = PDF[:-6] + b"x" * 9000 + b"\n%%EOF\n"

    class Spy(io.BytesIO):
        reads = []

        def read(self, n=-1):
            Spy.reads.append(n)
            return super().read(n)

    world.storage.save = lambda content, max_bytes: (_ for _ in ()).throw(StorageUnavailable("fermo qui"))   # si ferma dopo il controllo
    with pytest.raises(StorageUnavailable):
        world.service.submit(world.job_a.id, **DATA, cv=Spy(body))
    assert Spy.reads and all(isinstance(n, int) and 0 < n <= 1024 for n in Spy.reads)


# ---------------------------------------------------------------- guasti e compensazione
def test_storage_failure_means_no_application_and_no_commit(world):
    """APS-09. Contesto: l'archivio non è disponibile. Atteso: StorageUnavailable; nessuna riga, nessun commit."""
    world.storage.fail_save = True
    with pytest.raises(StorageUnavailable):
        submit(world)
    assert nothing_left(world) and world.uow.commits == 0


def test_repository_failure_rolls_back_and_removes_the_file(world):
    """APS-10. Contesto: il repository fallisce con un errore imprevisto PRIMA del commit. Atteso: l'errore si propaga, rollback
    eseguito, il file già salvato è cancellato (il database certamente non ha confermato nulla)."""
    world.repo.fail_add = RuntimeError("database giù")
    with pytest.raises(RuntimeError):
        submit(world)
    assert world.uow.rollbacks == 1 and world.uow.commits == 0
    assert world.storage.deleted_keys == world.storage.saved_keys and world.storage.files == {}


def test_job_that_disappears_between_check_and_save_is_a_404_and_the_file_is_removed(world):
    """APS-11. Contesto: l'annuncio esisteva al primo controllo ma la chiave esterna rifiuta la candidatura (annuncio sparito
    nel frattempo). Atteso: JobNotFound (404, non 500); rollback; file cancellato."""
    world.repo.fail_add = DataInconsistency("fk")
    original = world.lookup.exists
    answers = iter([True, False])
    world.lookup.exists = lambda job_id: next(answers)
    with pytest.raises(JobNotFound):
        submit(world)
    assert world.uow.rollbacks == 1 and world.storage.files == {}
    world.lookup.exists = original


def test_inconsistency_with_an_existing_job_stays_an_internal_error_and_the_file_is_removed(world):
    """APS-12. Contesto: il repository segnala un'incoerenza ma l'annuncio esiste (es. chiave del curriculum duplicata).
    Atteso: DataInconsistency (500 generico a livello HTTP, non un 404 fuorviante); rollback; file cancellato."""
    world.repo.fail_add = DataInconsistency("chiave duplicata")
    with pytest.raises(DataInconsistency):
        submit(world)
    assert world.uow.rollbacks == 1 and world.storage.files == {}


def test_commit_failure_with_no_trace_of_the_application_removes_the_file(world):
    """APS-13. Contesto: il commit solleva un errore e, controllando dopo il rollback, la candidatura NON risulta salvata
    (il rollback ha annullato la riga, come fa il database). Atteso: l'errore si propaga e il file è cancellato (ora è
    certo che sia orfano)."""
    class RollbackDiscards(FailingUnitOfWork):
        def rollback(self_inner):
            super().rollback()
            world.repo.items.clear()                 # come il database: la transazione annullata non lascia righe

    world.service.uow = uow = RollbackDiscards()
    uow.fail_commit = RuntimeError("commit fallito")
    with pytest.raises(RuntimeError, match="commit fallito"):
        submit(world)
    assert uow.rollbacks == 1 and world.repo.items == {}
    assert world.storage.deleted_keys == world.storage.saved_keys and world.storage.files == {}


def test_commit_error_but_application_actually_saved_keeps_the_file_and_succeeds(world, caplog):
    """APS-14. Contesto: il commit segnala un errore ma la candidatura risulta salvata (la conferma era arrivata, è la risposta
    che si è persa). Atteso: il file NON si cancella (la candidatura lo usa), il Service restituisce la candidatura salvata
    (un errore farebbe ritentare e duplicare) e lascia un avviso nel log."""
    class CommitsThenFails(FailingUnitOfWork):
        def commit(self_inner):
            self_inner.commits += 1
            raise ConnectionError("risposta persa dopo la conferma")

    world.service.uow = CommitsThenFails()          # la riga resta nel finto: simula una conferma avvenuta
    with caplog.at_level(logging.WARNING):
        a = submit(world)
    assert world.repo.get_by_id(a.id) == a and a.cv_key in world.storage.files and world.storage.deleted_keys == []
    assert any("esito del commit" in r.getMessage() for r in caplog.records)


def test_commit_failure_with_unknown_outcome_keeps_the_file_and_logs_the_key(world, caplog):
    """APS-15. Contesto: il commit fallisce e anche la verifica successiva fallisce (database irraggiungibile): non si sa se
    la candidatura sia stata confermata. Atteso: il file NON viene cancellato (potrebbe essere in uso), l'errore originale si
    propaga e nel log (livello ERROR) compare la chiave del file da controllare a mano."""
    world.uow.fail_commit = ConnectionError("rete persa")
    world.repo.get_by_id = lambda _id: (_ for _ in ()).throw(ConnectionError("ancora giù"))
    with caplog.at_level(logging.ERROR), pytest.raises(ConnectionError, match="rete persa"):
        submit(world)
    key = world.storage.saved_keys[0]
    assert world.storage.deleted_keys == [] and key in world.storage.files
    assert any(r.levelno == logging.ERROR and key in r.getMessage() for r in caplog.records)


def test_failed_cleanup_does_not_hide_the_original_error_and_is_logged(world, caplog):
    """APS-16. Contesto: il repository fallisce e poi anche la cancellazione compensativa fallisce. Atteso: l'errore che
    l'utente riceve è quello ORIGINALE (non quello della pulizia); la chiave del file orfano è nel log a livello ERROR."""
    world.repo.fail_add = RuntimeError("database giù")
    world.storage.fail_delete = True
    with caplog.at_level(logging.ERROR), pytest.raises(RuntimeError, match="database giù"):
        submit(world)
    key = world.storage.saved_keys[0]
    assert any(r.levelno == logging.ERROR and key in r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------- D2: commit e rollback falliti
PERSONAL = ("mario@example.com", "Mario", "Rossi")


class CommitAndRollbackFail(FailingUnitOfWork):
    """Il commit fallisce e anche il rollback: la sessione è in uno stato transazionale incerto. Gli errori contengono
    DATI PERSONALI, come fanno i messaggi dei driver SQL (che riportano i parametri della query)."""

    def __init__(self):
        super().__init__()
        self.fail_commit = ConnectionError("commit fallito per mario@example.com / Mario Rossi")

    def rollback(self):
        self.rollbacks += 1
        raise ConnectionError("rollback fallito per mario@example.com / Mario Rossi")


@pytest.fixture()
def undetermined(world):
    """Mondo in cui commit e rollback falliscono; qualsiasi lettura del repository fa fallire il test."""
    world.service.uow = world.uow = CommitAndRollbackFail()

    def forbidden(*args, **kwargs):
        pytest.fail("la sessione compromessa NON si deve interrogare per decidere cosa fare del file")

    world.repo.get_by_id = forbidden
    return world


def test_failed_commit_and_failed_rollback_means_undetermined_outcome_and_the_file_is_kept(undetermined):
    """APS-25. Contesto: il commit fallisce e anche il rollback. Atteso: la sessione NON viene interrogata (get_by_id
    farebbe fallire il test), il file NON si cancella (potrebbe appartenere a una candidatura registrata), l'invio NON si
    dichiara riuscito (OutcomeUncertain) e la causa originale (l'errore del commit) è conservata in __cause__."""
    w = undetermined
    with pytest.raises(OutcomeUncertain) as raised:
        submit(w)
    assert isinstance(raised.value.__cause__, ConnectionError) and "commit fallito" in str(raised.value.__cause__)
    assert w.storage.deleted_keys == [] and list(w.storage.files) == w.storage.saved_keys and len(w.storage.files) == 1
    assert w.uow.commits == 1 and w.uow.rollbacks == 1


def test_undetermined_outcome_is_logged_with_the_key_but_without_personal_data(undetermined, caplog):
    """APS-26. Contesto: come APS-25, con errori che contengono nome ed email (come i messaggi dei driver SQL). Atteso: nel
    log (ERROR) c'è l'identificativo della candidatura e la chiave del file, da controllare a mano; NON compaiono né
    nome, né cognome, né email, né nel messaggio né nella traccia; il messaggio dell'eccezione propagata è pulito."""
    with caplog.at_level(logging.DEBUG), pytest.raises(OutcomeUncertain) as raised:
        submit(undetermined)
    key = undetermined.storage.saved_keys[0]
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert errors and any(key in r.getMessage() for r in errors)
    everything = caplog.text + "".join(str(r.exc_info) for r in caplog.records)
    assert not any(item in everything for item in PERSONAL)
    assert not any(item in str(raised.value) for item in PERSONAL)


def test_a_successful_rollback_is_not_proof_that_the_commit_did_not_happen(world):
    """APS-27. Contesto: il commit segnala un errore, il rollback riesce ma NON annulla nulla (il commit era arrivato al
    database). Atteso: il rollback riuscito NON basta a cancellare il file: si verifica, la candidatura risulta salvata,
    il file resta e l'invio riesce. (Il caso opposto, riga davvero assente, è APS-13.)"""
    class CommitArrivedThenFails(FailingUnitOfWork):
        def commit(self_inner):
            self_inner.commits += 1
            raise ConnectionError("risposta persa")

    world.service.uow = uow = CommitArrivedThenFails()
    a = submit(world)
    assert uow.rollbacks == 1 and world.repo.get_by_id(a.id) == a
    assert world.storage.deleted_keys == [] and a.cv_key in world.storage.files


def test_when_the_verification_after_a_good_rollback_fails_the_log_has_no_personal_data(world, caplog):
    """APS-28. Contesto: commit fallito, rollback riuscito, ma la verifica fallisce con un errore che contiene dati
    personali. Atteso: come APS-15 (file conservato, errore originale propagato), con chiave nel log e nessun dato personale."""
    world.uow.fail_commit = ConnectionError("rete persa")
    world.repo.get_by_id = lambda _id: (_ for _ in ()).throw(ConnectionError("verifica fallita per mario@example.com Rossi"))
    with caplog.at_level(logging.DEBUG), pytest.raises(ConnectionError, match="rete persa"):
        submit(world)
    key = world.storage.saved_keys[0]
    assert world.storage.deleted_keys == [] and key in world.storage.files
    everything = caplog.text + "".join(str(r.exc_info) for r in caplog.records)
    assert key in everything and not any(item in everything for item in PERSONAL)


def test_a_failed_rollback_after_a_failure_BEFORE_the_commit_still_removes_the_file(world, caplog):
    """APS-29. Contesto: il repository fallisce PRIMA di ogni commit e anche il rollback fallisce. Atteso: qui l'esito è
    CERTO (nessun commit è mai stato tentato, la riga non può essere confermata): il file si cancella come prima, l'errore
    originale si propaga e il log non contiene dati personali. La regola dell'esito indeterminato vale solo dopo un commit."""
    class RollbackFails(FailingUnitOfWork):
        def rollback(self_inner):
            self_inner.rollbacks += 1
            raise ConnectionError("rollback fallito per mario@example.com")

    world.service.uow = RollbackFails()
    world.repo.fail_add = RuntimeError("database giù")
    with caplog.at_level(logging.DEBUG), pytest.raises(RuntimeError, match="database giù"):
        submit(world)
    assert world.storage.files == {} and world.storage.deleted_keys == world.storage.saved_keys
    everything = caplog.text + "".join(str(r.exc_info) for r in caplog.records)
    assert not any(item in everything for item in PERSONAL)


def test_the_undetermined_error_is_a_data_inconsistency_so_http_answers_a_generic_500(undetermined):
    """APS-30. OutcomeUncertain è un DataInconsistency: il router lo trasforma già in un 500 generico senza modifiche al
    contratto REST (nessun nuovo status, nessuno schema nuovo per Flutter)."""
    with pytest.raises(DataInconsistency):
        submit(undetermined)


# ---------------------------------------------------------------- lettura da parte dell'azienda
@pytest.fixture()
def received(world):
    """Una candidatura per l'annuncio di Acme e una per quello di Beta."""
    world.clock.advance(minutes=1)
    world.app_a = submit(world, job=world.job_a, first_name="Anna")
    world.clock.advance(minutes=1)
    world.app_b = submit(world, job=world.job_b, first_name="Bruno")
    world.lookup.calls.clear()
    return world


def test_a_company_lists_the_applications_of_its_own_job(received):
    """APS-17. Input: Acme chiede le candidature del proprio annuncio. Atteso: solo quella di Anna; il permesso è stato deciso
    con JobLookup.belongs_to_company(annuncio, azienda)."""
    w = received
    assert [a.id for a in w.service.list_for_job(w.acme.id, w.job_a.id, 10, 0)] == [w.app_a.id]
    assert ("belongs_to_company", w.job_a.id, w.acme.id) in w.lookup.calls


def test_a_company_cannot_list_the_applications_of_another_companys_job(received):
    """APS-18. Input: Acme chiede le candidature dell'annuncio di Beta, e di un annuncio inesistente. Atteso: in entrambi i
    casi lo STESSO errore JobNotFound (non si distingue 'non è tuo' da 'non esiste'), e nessuna lettura delle candidature."""
    w = received
    w.repo.list_by_job = lambda *a: pytest.fail("non si deve leggere nulla senza il permesso")
    for job_id in (w.job_b.id, "non-esiste"):
        with pytest.raises(JobNotFound):
            w.service.list_for_job(w.acme.id, job_id, 10, 0)


def test_listing_passes_pagination_to_the_repository(received):
    """APS-19. Input: limit e offset. Atteso: arrivano invariati al repository."""
    w = received
    calls = []
    w.repo.list_by_job = lambda job_id, limit, offset: calls.append((job_id, limit, offset)) or []
    w.service.list_for_job(w.acme.id, w.job_a.id, 7, 3)
    assert calls == [(w.job_a.id, 7, 3)]


def test_a_company_reads_the_detail_of_its_own_application(received):
    """APS-20. Input: Acme chiede la candidatura di Anna. Atteso: i dati di Anna. L'appartenenza è verificata con l'annuncio
    MEMORIZZATO nella candidatura (job_id preso dal repository, non da un parametro del chiamante)."""
    w = received
    assert w.service.get(w.acme.id, w.app_a.id) == w.app_a
    assert w.lookup.calls == [("belongs_to_company", w.job_a.id, w.acme.id)]


def test_a_company_cannot_read_another_companys_application_nor_an_unknown_one(received):
    """APS-21. Input: Acme chiede la candidatura di Bruno (annuncio di Beta) e un id inesistente. Atteso: ApplicationNotFound
    identico nei due casi: conoscere l'id di una candidatura non basta per leggerla."""
    w = received
    for application_id in (w.app_b.id, "non-esiste"):
        with pytest.raises(ApplicationNotFound):
            w.service.get(w.acme.id, application_id)


def test_the_cv_is_opened_only_after_the_authorization(received):
    """APS-22. Input: Acme chiede il curriculum di Bruno. Atteso: ApplicationNotFound e l'archivio NON è stato aperto
    (prima si autorizza, poi si tocca il file). Con il proprio curriculum: contenuto identico a quello inviato."""
    w = received
    w.storage.open = lambda key: pytest.fail("file aperto senza autorizzazione")
    with pytest.raises(ApplicationNotFound):
        w.service.open_cv(w.acme.id, w.app_b.id)
    del w.storage.open
    application, stream = w.service.open_cv(w.acme.id, w.app_a.id)
    with stream:
        assert application == w.app_a and stream.read() == PDF


def test_a_missing_cv_file_is_reported_not_served(received):
    """APS-23. Contesto: la candidatura esiste ma il suo file non c'è più nell'archivio. Atteso: CvUnavailable (non un
    download riuscito, non un errore generico)."""
    w = received
    w.storage.files.clear()
    with pytest.raises(CvUnavailable):
        w.service.open_cv(w.acme.id, w.app_a.id)


def test_storage_failure_while_opening_the_cv_is_propagated(received):
    """APS-24. Contesto: l'archivio non risponde mentre si apre il file. Atteso: StorageUnavailable (503 a livello HTTP)."""
    w = received
    w.storage.fail_open = True
    with pytest.raises(StorageUnavailable):
        w.service.open_cv(w.acme.id, w.app_a.id)
