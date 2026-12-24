"""Test del solo ROUTER di Applications (app/modules/applications/router.py): il service è una controfigura.

Che cosa prova ciò che il router fa da solo: tradurre multipart/form-data in una chiamata al service, scegliere gli status code
(201, 404, 413, 415, 422, 503), trasformare gli errori di dominio in errori HTTP con messaggi fissi (senza percorsi né dati
personali), non far uscire campi fuori dai DTO (la risposta pubblica non contiene email né dati del candidato), usare come
azienda SOLO quella del contesto autenticato, rifiutare le richieste troppo grandi PRIMA di chiamare il service, e servire il
curriculum con le intestazioni di riservatezza (no-store, nosniff, attachment).
Il database e il filesystem non esistono. La protezione con token vero è in test_applications_api.py e test_route_inventory.py.
Livello: R (router). Scenari: R6/R7 (APR-01..20). Come eseguirlo:  pytest tests/test_applications_router.py -v
"""
import io
import logging
import traceback
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.modules.applications.domain import (
    Application, ApplicationNotFound, CvUnavailable, DataInconsistency, InvalidApplication, JobNotFound, OutcomeUncertain,
    UnsupportedFileType,
)
from app.modules.applications.ports import FileTooLarge, StorageUnavailable
from app.modules.applications.router import build_router
from app.modules.auth.guards import require_company
from app.modules.auth.public import AuthenticatedCompany

NOW = datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc)
PDF = b"%PDF-1.4\n1 0 obj\n<< >>\nendobj\ntrailer\n<< >>\n%%EOF\n"
FIELDS = {"first_name": "Mario", "last_name": "Rossi", "email": "mario@example.com"}
LIMIT = 50_000


def application(application_id="a-1", job_id="j-1") -> Application:
    return Application(application_id, job_id, "Mario", "Rossi", "mario@example.com", "k" * 32, len(PDF), NOW)


class StubService:
    """Controfigura di ApplicationService: registra le chiamate e può sollevare errori a comando."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.errors: dict[str, Exception] = {}
        self.cv = PDF
        self.closed = False

    def _call(self, name, *args):
        self.calls.append((name, *args))
        if name in self.errors:
            raise self.errors[name]

    def submit(self, job_id, first_name, last_name, email, cv):
        self._call("submit", job_id, first_name, last_name, email, cv.read())
        return application(job_id=job_id)

    def list_for_job(self, company_id, job_id, limit, offset):
        self._call("list_for_job", company_id, job_id, limit, offset)
        return [application("a-2", job_id), application("a-1", job_id)]

    def get(self, company_id, application_id):
        self._call("get", company_id, application_id)
        return application(application_id)

    def open_cv(self, company_id, application_id):
        self._call("open_cv", company_id, application_id)
        stub = self

        class Stream(io.BytesIO):
            def close(self_inner):
                stub.closed = True
                super().close()

        return application(application_id), Stream(self.cv)


@pytest.fixture()
def env():
    service = StubService()
    app = FastAPI()
    app.include_router(build_router(lambda: service, max_request_bytes=LIMIT), prefix="/api")
    app.dependency_overrides[require_company] = lambda: AuthenticatedCompany("c-1")
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, service


def send(client, job_id="j-1", content=PDF, filename="cv.pdf", content_type="application/pdf", **overrides):
    data = {**FIELDS, **overrides}
    data = {k: v for k, v in data.items() if v is not None}
    return client.post(f"/api/jobs/{job_id}/applications", data=data, files={"cv": (filename, content, content_type)})


# ---------------------------------------------------------------- invio pubblico
def test_a_valid_submission_returns_201_with_a_minimal_receipt(env):
    """APR-01. Input: multipart con nome, cognome, email e PDF. Atteso: 201 con SOLO id, job_id e data della candidatura (la
    conferma); nessun dato del candidato (email, nome) viene rimandato indietro; il service riceve i dati e i byte del file."""
    client, service = env
    r = send(client)
    assert r.status_code == 201
    assert set(r.json()) == {"id", "job_id", "created_at"} and r.json()["job_id"] == "j-1"
    assert service.calls == [("submit", "j-1", "Mario", "Rossi", "mario@example.com", PDF)]
    assert "mario@example.com" not in r.text and "Rossi" not in r.text


def test_the_filename_and_declared_type_are_ignored(env):
    """APR-02. Input: un PDF vero con nome malevolo e tipo dichiarato 'text/plain'. Atteso: 201 (conta il contenuto), e il nome non
    arriva al service: la firma di submit non lo prevede (è impossibile usarlo per costruire un percorso)."""
    client, service = env
    r = send(client, filename="../../etc/passwd", content_type="text/plain")
    assert r.status_code == 201 and service.calls[0][5] == PDF


@pytest.mark.parametrize("missing", ["first_name", "last_name", "email"])
def test_missing_text_fields_are_422_without_calling_the_service(env, missing):
    """APR-03. Input: multipart senza uno dei campi di testo. Atteso: 422, service non chiamato."""
    client, service = env
    assert send(client, **{missing: None}).status_code == 422 and service.calls == []


def test_a_missing_cv_is_422_without_calling_the_service(env):
    """APR-04. Input: multipart con i soli campi di testo. Atteso: 422, service non chiamato."""
    client, service = env
    assert client.post("/api/jobs/j-1/applications", data=FIELDS).status_code == 422 and service.calls == []


def test_the_cv_sent_as_plain_text_instead_of_a_file_is_422(env):
    """APR-05. Input: il campo 'cv' inviato come testo semplice (senza nome file). Atteso: 422, service non chiamato."""
    client, service = env
    r = client.post("/api/jobs/j-1/applications", data={**FIELDS, "cv": "%PDF-1.4 finto"})
    assert r.status_code == 422 and service.calls == []


@pytest.mark.parametrize("kwargs", [{"json": {**FIELDS}}, {"content": b"non e' un multipart", "headers": {"content-type": "text/plain"}},
                                     {"content": b"--x\r\ngarbage", "headers": {"content-type": "multipart/form-data; boundary=x"}},
                                     {"content": b"", "headers": {"content-type": "multipart/form-data"}}])
def test_malformed_requests_are_client_errors_never_500(env, kwargs):
    """APR-06. Input: JSON al posto del multipart, corpo non multipart, multipart rotto, multipart senza boundary. Atteso: 4xx
    (mai 500), service non chiamato."""
    client, service = env
    r = client.post("/api/jobs/j-1/applications", **kwargs)
    assert 400 <= r.status_code < 500 and service.calls == []


@pytest.mark.parametrize("error,status,detail", [
    (InvalidApplication("l'email non è valida"), 422, "l'email non è valida"),
    (JobNotFound("j-1"), 404, "Annuncio non trovato"),
    (UnsupportedFileType("non pdf"), 415, "Il curriculum deve essere un file PDF"),
    (FileTooLarge(100), 413, "Curriculum troppo grande"),
    (StorageUnavailable("cartella"), 503, "Archivio dei curriculum non disponibile, riprova più tardi"),
])
def test_domain_errors_become_http_errors_with_fixed_messages(env, error, status, detail):
    """APR-07. Contesto: il service solleva un errore di dominio. Atteso: lo status previsto e un messaggio fisso (i dettagli
    interni, come percorsi, non escono)."""
    client, service = env
    service.errors["submit"] = error
    r = send(client)
    assert r.status_code == status and r.json() == {"detail": detail}


def test_data_inconsistency_is_a_generic_500_and_the_detail_goes_only_to_the_log(env, caplog):
    """APR-08. Contesto: il service segnala un'incoerenza. Atteso: 500 con {'detail': 'Errore interno'}; il dettaglio solo nel log."""
    client, service = env
    service.errors["submit"] = DataInconsistency("dettaglio-segreto")
    with caplog.at_level(logging.ERROR):
        r = send(client)
    assert r.status_code == 500 and r.json() == {"detail": "Errore interno"} and "dettaglio-segreto" not in r.text
    assert any("dettaglio-segreto" in rec.getMessage() or "dettaglio-segreto" in str(rec.exc_info) for rec in caplog.records)


def test_a_request_over_the_total_limit_is_413_and_never_reaches_the_service(env):
    """APR-09. Input: richiesta più grande del limite complessivo (con Content-Length dichiarato). Atteso: 413 e service non
    chiamato: il rifiuto avviene prima che il file venga letto dal service."""
    client, service = env
    r = send(client, content=PDF + b"x" * (LIMIT + 1))
    assert r.status_code == 413 and service.calls == []


def test_a_streamed_request_without_content_length_is_stopped_too(env):
    """APR-10. Input: multipart inviato a pezzi (chunked, nessun Content-Length) che supera il limite. Atteso: 413 e service non
    chiamato: il limite conta i byte che arrivano davvero, non si fida dell'intestazione."""
    client, service = env
    boundary = "BOUND"

    def body():
        yield (f"--{boundary}\r\nContent-Disposition: form-data; name=\"cv\"; filename=\"a.pdf\"\r\n"
               "Content-Type: application/pdf\r\n\r\n").encode()
        for _ in range(10):
            yield b"y" * (LIMIT // 2)
        yield f"\r\n--{boundary}--\r\n".encode()

    r = client.post("/api/jobs/j-1/applications", content=body(), headers={"content-type": f"multipart/form-data; boundary={boundary}"})
    assert r.status_code == 413 and service.calls == []


def test_a_request_just_under_the_limit_is_accepted(env):
    """APR-11. Input: richiesta di poco sotto il limite complessivo. Atteso: 201 (il limite non scatta prima del dovuto)."""
    client, service = env
    assert send(client, content=PDF + b"x" * (LIMIT - 1500)).status_code == 201


# ---------------------------------------------------------------- area azienda
def test_company_listing_uses_the_authenticated_company_and_pagination(env):
    """APR-12. Input: GET /company/jobs/j-1/applications?limit=5&offset=2. Atteso: 200; il service riceve l'azienda del contesto
    ('c-1'), l'annuncio del percorso, limit e offset; ogni elemento ha la forma privata (con email) ma senza chiave del file."""
    client, service = env
    r = client.get("/api/company/jobs/j-1/applications?limit=5&offset=2")
    assert r.status_code == 200 and service.calls == [("list_for_job", "c-1", "j-1", 5, 2)]
    assert set(r.json()[0]) == {"id", "job_id", "first_name", "last_name", "email", "cv_size_bytes", "created_at"}
    assert "k" * 32 not in r.text


def test_company_listing_defaults_and_bad_pagination(env):
    """APR-13. Input: nessun parametro; poi limit=0, 101, offset=-1, 10001. Atteso: default 50 e 0; i valori fuori politica
    (la stessa di Jobs) sono 422 e il service non viene chiamato."""
    client, service = env
    client.get("/api/company/jobs/j-1/applications")
    assert service.calls == [("list_for_job", "c-1", "j-1", 50, 0)]
    service.calls.clear()
    for q in ("limit=0", "limit=101", "offset=-1", "offset=10001", "offset=" + "9" * 30):
        assert client.get(f"/api/company/jobs/j-1/applications?{q}").status_code == 422, q
    assert service.calls == []


def test_company_detail_returns_the_private_shape(env):
    """APR-14. Input: GET /company/applications/a-1. Atteso: 200 con i dati del candidato e la dimensione del curriculum, senza
    la chiave interna né percorsi."""
    client, service = env
    r = client.get("/api/company/applications/a-1")
    assert r.status_code == 200 and service.calls == [("get", "c-1", "a-1")]
    assert r.json()["email"] == "mario@example.com" and r.json()["cv_size_bytes"] == len(PDF)
    assert "cv_key" not in r.json() and "k" * 32 not in r.text


@pytest.mark.parametrize("operation,error,url,detail", [
    ("list_for_job", JobNotFound("j-x"), "/api/company/jobs/j-x/applications", "Annuncio non trovato"),
    ("get", ApplicationNotFound("a-x"), "/api/company/applications/a-x", "Candidatura non trovata"),
    ("open_cv", ApplicationNotFound("a-x"), "/api/company/applications/a-x/cv", "Candidatura non trovata"),
])
def test_not_found_is_a_404_with_a_fixed_message(env, operation, error, url, detail):
    """APR-15. Contesto: il service dice annuncio o candidatura non trovati (inesistenti O altrui: il service non distingue).
    Atteso: 404 con messaggio fisso che non ripete l'id ricevuto."""
    client, service = env
    service.errors[operation] = error
    r = client.get(url)
    assert r.status_code == 404 and r.json() == {"detail": detail} and "-x" not in r.text


def test_cv_download_headers(env):
    """APR-16. Input: GET /company/applications/a-1/cv. Atteso: 200 con i byte del file; Content-Type application/pdf;
    Content-Disposition 'attachment' con un nome generato dal server (non dal candidato); Cache-Control no-store;
    X-Content-Type-Options nosniff; Content-Length uguale alla dimensione."""
    client, service = env
    r = client.get("/api/company/applications/a-1/cv")
    assert r.status_code == 200 and r.content == PDF and service.calls == [("open_cv", "c-1", "a-1")]
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"] == 'attachment; filename="curriculum-a-1.pdf"'
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-length"] == str(len(PDF))
    assert service.closed


def test_a_missing_cv_file_is_not_a_successful_download(env, caplog):
    """APR-17. Contesto: la candidatura esiste ma il file non c'è. Atteso: 404 'Curriculum non disponibile' (non 200, non un
    corpo vuoto), senza percorsi."""
    client, service = env
    service.errors["open_cv"] = CvUnavailable("a-1")
    r = client.get("/api/company/applications/a-1/cv")
    assert r.status_code == 404 and r.json() == {"detail": "Curriculum non disponibile"}


def test_storage_unavailable_on_download_is_503(env):
    """APR-18. Contesto: l'archivio non risponde. Atteso: 503 con messaggio fisso."""
    client, service = env
    service.errors["open_cv"] = StorageUnavailable("x")
    r = client.get("/api/company/applications/a-1/cv")
    assert r.status_code == 503 and r.json() == {"detail": "Archivio dei curriculum non disponibile, riprova più tardi"}


def test_error_responses_have_no_cache_or_content_headers_of_a_file(env):
    """APR-19. Un errore sul download non deve sembrare un file: niente Content-Disposition né tipo PDF."""
    client, service = env
    service.errors["open_cv"] = ApplicationNotFound("a")
    r = client.get("/api/company/applications/a-1/cv")
    assert r.status_code == 404 and "content-disposition" not in r.headers and r.headers["content-type"].startswith("application/json")


def test_no_route_serves_files_statically():
    """APR-20. Il router non monta cartelle statiche: le uniche rotte con 'cv' nel percorso sono l'invio e il download autenticato."""
    router = build_router(lambda: StubService(), max_request_bytes=LIMIT)
    paths = sorted(r.path for r in router.routes)
    assert paths == ["/company/applications/{application_id}", "/company/applications/{application_id}/cv",
                     "/company/jobs/{job_id}/applications", "/jobs/{job_id}/applications"]


def test_an_undetermined_outcome_is_a_generic_500_and_its_cause_never_reaches_the_log_text(env, caplog):
    """APR-21. Contesto: il service segnala OutcomeUncertain, la cui causa originale (un errore del driver) contiene dati
    personali. Atteso: 500 con {'detail': 'Errore interno'}; il corpo non contiene nulla; nel log compare la CLASSE
    dell'errore e della causa ma né nome né email (la catena delle eccezioni non si stampa con i messaggi del driver)."""
    client, service = env
    try:
        try:
            raise ConnectionError("commit fallito per mario@example.com Rossi")
        except ConnectionError as cause:
            raise OutcomeUncertain("esito indeterminato") from cause
    except OutcomeUncertain as error:
        service.errors["submit"] = error
    with caplog.at_level(logging.DEBUG):
        r = send(client)
    assert r.status_code == 500 and r.json() == {"detail": "Errore interno"}
    everything = caplog.text + "".join(
        "".join(traceback.format_exception(*rec.exc_info)) for rec in caplog.records if rec.exc_info)
    assert "mario@example.com" not in everything and "Rossi" not in everything
    assert "OutcomeUncertain" in everything and "ConnectionError" in everything


def test_private_json_with_personal_data_is_never_cached(env):
    """APR-22. Input: elenco e dettaglio delle candidature (contengono nome, cognome ed email di persone). Atteso: entrambi
    rispondono 200 con 'Cache-Control: no-store'; il corpo e gli schemi sono quelli di sempre (nessun contratto REST cambiato)."""
    client, _ = env
    listing = client.get("/api/company/jobs/j-1/applications")
    detail = client.get("/api/company/applications/a-1")
    assert listing.status_code == 200 and detail.status_code == 200
    assert listing.headers["cache-control"] == "no-store" and detail.headers["cache-control"] == "no-store"
    assert [item["id"] for item in listing.json()] == ["a-2", "a-1"]
    assert set(detail.json()) == {"id", "job_id", "first_name", "last_name", "email", "cv_size_bytes", "created_at"}


def test_the_public_receipt_is_not_given_a_blanket_no_store(env):
    """APR-23. La conferma pubblica della candidatura non contiene dati personali: la politica no-store è mirata alle
    risposte riservate e non viene estesa 'a tappeto' (nessun middleware globale)."""
    client, _ = env
    assert "cache-control" not in send(client).headers
