"""Test dell'API INTERA di Applications (HTTP -> guardia -> service -> SQL + archivio su disco), come la vede l'app Flutter.

Che cosa prova, con token veri, database SQL, cartella dei curriculum temporanea (tmp_path) e orologio controllato: lo scenario
completo S2 (il candidato vede gli annunci, si candida con un PDF) e S3 (l'azienda vede le candidature e scarica il curriculum);
i rifiuti (annuncio inesistente, formato, dimensione del file, dimensione della richiesta, dati non validi) senza effetti
persistenti né file residui; l'ISOLAMENTO tra aziende (conoscere un id non basta); nomi di file malevoli; file non raggiungibili
con URL statici; un guasto del database dopo il salvataggio del file (compensazione); un archivio non disponibile.
Tutti i dati sono FITTIZI. Livello: A (API). Scenari: S2, S3, R6, R7 (APA-01..20). Come eseguirlo:  pytest tests/test_applications_api.py -v
"""
import io
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, func, select

from app.composition import build_api_router
from app.core.config import settings
from app.core.db import get_session
from app.modules.applications.sql_models import ApplicationRow
from app.modules.applications.sql_repository import SQLApplicationRepository

ACME = {"company_name": "Acme Srl", "email": "hr@acme.it", "password": "password123"}
BETA = {"company_name": "Beta SpA", "email": "hr@beta.it", "password": "password123"}
JOB = {"title": "Sviluppatore Python", "description": "Backend con FastAPI e SQLite"}
PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n"
FIELDS = {"first_name": "Mario", "last_name": "Rossi", "email": "mario.rossi@example.com"}


@pytest.fixture()
def uploads(tmp_path, monkeypatch):
    """Cartella dei curriculum di prova: temporanea, separata dal resto di tmp_path per poter controllare cosa c'è fuori."""
    folder = tmp_path / "area" / "uploads"
    monkeypatch.setattr(settings, "upload_dir", str(folder))
    return folder


def stored_files(folder: Path) -> list[Path]:
    return sorted(folder.iterdir()) if folder.exists() else []


def count_rows(engine) -> int:
    with Session(engine) as s:
        return s.exec(select(func.count()).select_from(ApplicationRow)).one()


def login(client, reg) -> dict:
    assert client.post("/api/auth/register", json=reg).status_code == 201
    pair = client.post("/api/auth/login", json={"email": reg["email"], "password": reg["password"]}).json()
    return {"headers": {"Authorization": f"Bearer {pair['access_token']}"}, "refresh": pair["refresh_token"]}


def publish(client, who, **overrides) -> str:
    r = client.post("/api/jobs", json={**JOB, **overrides}, headers=who["headers"])
    assert r.status_code == 201
    return r.json()["id"]


def apply(client, job_id, content=PDF, filename="cv.pdf", content_type="application/pdf", **overrides):
    data = {**FIELDS, **overrides}
    return client.post(f"/api/jobs/{job_id}/applications", data=data, files={"cv": (filename, content, content_type)})


@pytest.fixture()
def two_companies(client, uploads, clock):
    """Acme e Beta, ciascuna con un annuncio e una candidatura ricevuta."""
    w = type("W", (), {})()
    w.a, w.b = login(client, ACME), login(client, BETA)
    w.job_a, w.job_b = publish(client, w.a, title="Annuncio di Acme"), publish(client, w.b, title="Annuncio di Beta")
    clock.advance(minutes=1)
    w.app_a = apply(client, w.job_a, first_name="Anna", content=PDF + b"A").json()["id"]
    clock.advance(minutes=1)
    w.app_b = apply(client, w.job_b, first_name="Bruno", content=PDF + b"B").json()["id"]
    return w


# ---------------------------------------------------------------- scenario completo
def test_s2_s3_the_candidate_applies_and_the_company_reads_the_application_and_the_cv(client, uploads):
    """APA-01. Scenario S2 + S3 (R5, R6, R7). Passi: l'azienda pubblica un annuncio; il candidato, senza token, lo trova
    nell'elenco pubblico (con il nome dell'azienda), si candida con nome, cognome, email e PDF e riceve la conferma (201); l'azienda
    vede la candidatura nell'elenco, ne apre il dettaglio e scarica il curriculum. Atteso: i byte scaricati sono quelli inviati."""
    acme = login(client, ACME)
    job_id = publish(client, acme)
    board = client.get("/api/jobs").json()
    assert [(j["id"], j["company_name"]) for j in board] == [(job_id, "Acme Srl")]
    receipt = apply(client, job_id)
    assert receipt.status_code == 201 and receipt.json()["job_id"] == job_id
    application_id = receipt.json()["id"]
    listed = client.get(f"/api/company/jobs/{job_id}/applications", headers=acme["headers"])
    assert listed.status_code == 200 and [a["id"] for a in listed.json()] == [application_id]
    assert (listed.json()[0]["first_name"], listed.json()[0]["email"]) == ("Mario", "mario.rossi@example.com")
    assert client.get(f"/api/company/applications/{application_id}", headers=acme["headers"]).json() == listed.json()[0]
    cv = client.get(f"/api/company/applications/{application_id}/cv", headers=acme["headers"])
    assert cv.status_code == 200 and cv.content == PDF and cv.headers["content-type"] == "application/pdf"
    assert cv.headers["cache-control"] == "no-store" and cv.headers["x-content-type-options"] == "nosniff"
    assert cv.headers["content-disposition"] == f'attachment; filename="curriculum-{application_id}.pdf"'


def test_the_public_receipt_leaks_nothing_and_the_company_view_has_no_internal_data(client, uploads):
    """APA-02. Atteso: la conferma pubblica ha solo id, job_id e data (niente email o nome del candidato, niente percorsi);
    la vista dell'azienda ha i dati del candidato ma non la chiave interna del file né il percorso della cartella."""
    acme = login(client, ACME)
    job_id = publish(client, acme)
    receipt = apply(client, job_id)
    assert set(receipt.json()) == {"id", "job_id", "created_at"}
    assert "mario" not in receipt.text.lower() and str(uploads) not in receipt.text
    key = stored_files(uploads)[0].name
    private = client.get(f"/api/company/applications/{receipt.json()['id']}", headers=acme["headers"])
    assert set(private.json()) == {"id", "job_id", "first_name", "last_name", "email", "cv_size_bytes", "created_at"}
    assert key not in private.text and str(uploads) not in private.text


# ---------------------------------------------------------------- rifiuti senza effetti
def test_unknown_job_is_404_and_nothing_is_stored(client, uploads, memory_engine):
    """APA-03. Input: candidatura a un annuncio inesistente. Atteso: 404; nessun file nella cartella, nessuna riga."""
    r = apply(client, "annuncio-che-non-esiste")
    assert r.status_code == 404 and r.json() == {"detail": "Annuncio non trovato"}
    assert stored_files(uploads) == [] and count_rows(memory_engine) == 0


@pytest.mark.parametrize("field,value", [
    ("first_name", "Ma\x00rio"), ("last_name", "Ros\x00si"), ("email", "mario\x00@example.com"), ("first_name", "Ma\nrio"),
])
def test_control_characters_in_the_form_are_422_and_nothing_is_stored(client, uploads, memory_engine, field, value):
    """APA-21. Input: un NUL (o un a capo) in nome, cognome o email nel modulo, con un PDF valido. Atteso: 422 senza
    ripetere il valore ricevuto; nessun file nella cartella, nessuna riga (il rifiuto avviene PRIMA di salvare il file)."""
    job_id = publish(client, login(client, ACME))
    r = apply(client, job_id, **{field: value})
    assert r.status_code == 422 and "\x00" not in r.text
    assert stored_files(uploads) == [] and count_rows(memory_engine) == 0


@pytest.mark.parametrize("name", ["José María", "D'Angelo", "O\u2019Brien", "山田", "Çelik"])
def test_international_names_survive_the_whole_trip_unchanged(client, uploads, name):
    """APA-22. Input: una candidatura con un nome internazionale. Atteso: 201 e, letta dall'azienda, il nome è identico."""
    reg = login(client, ACME)
    job_id = publish(client, reg)
    created = apply(client, job_id, first_name=name, last_name=name)
    assert created.status_code == 201
    detail = client.get(f"/api/company/applications/{created.json()['id']}", headers=reg["headers"])
    assert detail.json()["first_name"] == name and detail.json()["last_name"] == name


@pytest.mark.parametrize("content", [b"<html><script>alert(1)</script></html>", b"MZ\x90\x00%%EOF", b"%PDF-1.4 troncato", b""])
def test_a_file_that_is_not_a_pdf_is_415_even_if_it_claims_to_be_one(client, uploads, memory_engine, content):
    """APA-04. Input: HTML, eseguibile, PDF troncato, file vuoto: tutti con nome 'cv.pdf' e tipo 'application/pdf' dichiarati.
    Atteso: 415 (si guarda il contenuto); nessun file, nessuna riga."""
    job_id = publish(client, login(client, ACME))
    r = apply(client, job_id, content=content, filename="cv.pdf", content_type="application/pdf")
    assert r.status_code == 415 and r.json() == {"detail": "Il curriculum deve essere un file PDF"}
    assert stored_files(uploads) == [] and count_rows(memory_engine) == 0


def test_a_real_pdf_is_accepted_whatever_name_and_declared_type_it_has(client, uploads):
    """APA-05. Input: PDF vero con estensione .txt e tipo 'text/plain'. Atteso: 201 (conta solo il contenuto)."""
    job_id = publish(client, login(client, ACME))
    assert apply(client, job_id, filename="curriculum.txt", content_type="text/plain").status_code == 201


def test_a_cv_over_the_cv_limit_is_413_and_leaves_nothing(client, uploads, memory_engine, monkeypatch):
    """APA-06. Contesto: limite del singolo curriculum abbassato a 1000 byte (la richiesta intera resta sotto il suo limite).
    Input: PDF valido da 3000 byte. Atteso: 413; nessun file residuo, nessuna riga. Con un PDF da 900 byte: 201."""
    monkeypatch.setattr(settings, "max_cv_bytes", 1000)
    job_id = publish(client, login(client, ACME))
    big = PDF[:-6] + b"x" * 3000 + b"\n%%EOF\n"
    r = apply(client, job_id, content=big)
    assert r.status_code == 413 and r.json() == {"detail": "Curriculum troppo grande"}
    assert stored_files(uploads) == [] and count_rows(memory_engine) == 0
    assert apply(client, job_id, content=PDF + b"x" * 800).status_code == 201


def test_a_request_over_the_total_limit_is_413_before_anything_is_read_or_stored(memory_engine, uploads):
    """APA-07. Contesto: app costruita con la composition root vera ma limite complessivo di 20 KB. Input: invio di 200 KB.
    Atteso: 413; nulla in cartella, nulla nel database. Con un file piccolo la stessa app accetta (201)."""
    app = FastAPI()
    app.include_router(build_api_router(max_request_bytes=20_000))

    def override():
        with Session(memory_engine) as s:
            yield s

    app.dependency_overrides[get_session] = override
    with TestClient(app, raise_server_exceptions=False) as client:
        job_id = publish(client, login(client, ACME))
        assert apply(client, job_id, content=PDF[:-6] + b"x" * 200_000 + b"\n%%EOF\n").status_code == 413
        assert stored_files(uploads) == [] and count_rows(memory_engine) == 0
        assert apply(client, job_id).status_code == 201


@pytest.mark.parametrize("override", [{"email": "non-una-email"}, {"first_name": ""}, {"last_name": "x" * 81}])
def test_invalid_data_is_422_and_leaves_nothing(client, uploads, memory_engine, override):
    """APA-08. Input: email non valida, nome vuoto, cognome troppo lungo. Atteso: 422; nessun file, nessuna riga."""
    job_id = publish(client, login(client, ACME))
    assert apply(client, job_id, **override).status_code == 422
    assert stored_files(uploads) == [] and count_rows(memory_engine) == 0


def test_a_burst_of_rejected_requests_has_no_persistent_effect(client, uploads, memory_engine):
    """APA-09. Input: una serie di richieste tutte rifiutate (annuncio inesistente, non PDF, dati non validi, body non
    multipart). Atteso: cartella vuota e tabella vuota alla fine: i rifiuti non lasciano residui."""
    job_id = publish(client, login(client, ACME))
    apply(client, "x")
    apply(client, job_id, content=b"testo")
    apply(client, job_id, email="no")
    client.post(f"/api/jobs/{job_id}/applications", json={"first_name": "a"})
    client.post(f"/api/jobs/{job_id}/applications", content=b"zzz", headers={"content-type": "multipart/form-data; boundary=x"})
    assert stored_files(uploads) == [] and count_rows(memory_engine) == 0


# ---------------------------------------------------------------- file e percorsi
@pytest.mark.parametrize("filename", ["../../evil.pdf", "..\\..\\evil.pdf", "/etc/passwd", "a\x00b.pdf", "x" * 400 + ".pdf",
                                       "cv\r\nContent-Type: text/html.pdf", "..", "perché.pdf"])
def test_malicious_filenames_cannot_leave_the_upload_folder(client, uploads, tmp_path, filename):
    """APA-10. Input: nomi di file con '../', percorso assoluto, byte nullo, 400 caratteri, a-capo, '..', accenti. Atteso: la
    candidatura è accettata (201: il nome non conta), nella cartella c'è UN solo file con nome generato (32 esadecimali), e in
    tutto tmp_path non esistono altri file fuori dalla cartella dei curriculum."""
    job_id = publish(client, login(client, ACME))
    assert apply(client, job_id, filename=filename).status_code == 201
    files = stored_files(uploads)
    assert len(files) == 1 and len(files[0].name) == 32 and set(files[0].name) <= set("0123456789abcdef")
    everything = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert everything == files


def test_stored_cv_is_not_reachable_through_any_static_url(client, uploads):
    """APA-11. Input: GET su percorsi plausibili di una pubblicazione statica (/uploads/<chiave>, /static/<chiave>,
    /api/uploads/<chiave>, /files/<chiave>, con e senza .pdf). Atteso: sempre 404: il curriculum esce solo dall'endpoint autenticato."""
    acme = login(client, ACME)
    apply(client, publish(client, acme))
    key = stored_files(uploads)[0].name
    for prefix in ("/uploads", "/static", "/api/uploads", "/files", "/api/files", "/media", "/cv", "/api/cv"):
        for suffix in ("", ".pdf"):
            assert client.get(f"{prefix}/{key}{suffix}").status_code == 404, prefix


# ---------------------------------------------------------------- autorizzazione
def test_company_endpoints_require_a_valid_access_token(client, uploads, two_companies):
    """APA-12. Input: i tre endpoint riservati senza token, con spazzatura e con un refresh token. Atteso: 401 sempre."""
    w = two_companies
    urls = [f"/api/company/jobs/{w.job_a}/applications", f"/api/company/applications/{w.app_a}",
            f"/api/company/applications/{w.app_a}/cv"]
    for url in urls:
        for headers in ({}, {"Authorization": "Bearer spazzatura"}, {"Authorization": f"Bearer {w.a['refresh']}"}):
            assert client.get(url, headers=headers).status_code == 401, (url, headers)


def test_a_company_cannot_read_the_applications_of_another_company(client, uploads, two_companies):
    """APA-13. Contesto: Acme e Beta hanno ciascuna una candidatura. Input: Acme usa il job_id e l'application_id di Beta
    (che ora conosce) su elenco, dettaglio e download. Atteso: 404 su tutti e tre; nessun dato di Bruno nelle risposte. Conoscere
    un identificativo non basta."""
    w = two_companies
    for url in (f"/api/company/jobs/{w.job_b}/applications", f"/api/company/applications/{w.app_b}",
                f"/api/company/applications/{w.app_b}/cv"):
        r = client.get(url, headers=w.a["headers"])
        assert r.status_code == 404, url
        assert "Bruno" not in r.text and "%PDF" not in r.text
    # controprova: ognuna vede le proprie
    assert client.get(f"/api/company/applications/{w.app_b}/cv", headers=w.b["headers"]).content == PDF + b"B"
    assert client.get(f"/api/company/applications/{w.app_a}/cv", headers=w.a["headers"]).content == PDF + b"A"


def test_other_companys_resources_look_exactly_like_missing_ones(client, uploads, two_companies):
    """APA-14. Input: Acme chiede risorse di Beta e risorse mai esistite. Atteso: stesso status e stesso corpo nei due casi
    (non si può usare la risposta per scoprire quali identificativi esistono)."""
    w = two_companies
    pairs = [(f"/api/company/applications/{w.app_b}", "/api/company/applications/inesistente"),
             (f"/api/company/applications/{w.app_b}/cv", "/api/company/applications/inesistente/cv"),
             (f"/api/company/jobs/{w.job_b}/applications", "/api/company/jobs/inesistente/applications")]
    for foreign, missing in pairs:
        a, b = client.get(foreign, headers=w.a["headers"]), client.get(missing, headers=w.a["headers"])
        assert (a.status_code, a.json()) == (b.status_code, b.json()) == (404, b.json())


def test_a_company_sees_only_its_own_applications_in_the_listing(client, uploads, two_companies):
    """APA-15. Atteso: l'elenco di ogni azienda contiene solo le candidature dei propri annunci."""
    w = two_companies
    assert [a["first_name"] for a in client.get(f"/api/company/jobs/{w.job_a}/applications", headers=w.a["headers"]).json()] == ["Anna"]
    assert [a["first_name"] for a in client.get(f"/api/company/jobs/{w.job_b}/applications", headers=w.b["headers"]).json()] == ["Bruno"]


def test_listing_is_newest_first_and_paginated(client, uploads, clock):
    """APA-16. Contesto: 5 candidature a minuti diversi. Atteso: elenco dalla più recente; limit=2 con offset 0, 2, 4 dà
    [Cinque,Quattro], [Tre,Due], [Uno]; offset oltre il tetto (10001) è 422."""
    acme = login(client, ACME)
    job_id = publish(client, acme)
    for name in ("Uno", "Due", "Tre", "Quattro", "Cinque"):
        clock.advance(minutes=1)
        assert apply(client, job_id, first_name=name).status_code == 201
    pages = [[a["first_name"] for a in client.get(f"/api/company/jobs/{job_id}/applications?limit=2&offset={o}", headers=acme["headers"]).json()]
             for o in (0, 2, 4)]
    assert pages == [["Cinque", "Quattro"], ["Tre", "Due"], ["Uno"]]
    assert client.get(f"/api/company/jobs/{job_id}/applications?offset=10001", headers=acme["headers"]).status_code == 422


# ---------------------------------------------------------------- guasti
def test_a_missing_cv_file_is_404_not_a_download(client, uploads, two_companies):
    """APA-17. Contesto: la candidatura esiste ma il file è stato perso (cancellato dal disco). Atteso: 404 'Curriculum non
    disponibile' (non 200 con corpo vuoto); i dati della candidatura restano leggibili."""
    w = two_companies
    for f in stored_files(uploads):
        f.unlink()
    r = client.get(f"/api/company/applications/{w.app_a}/cv", headers=w.a["headers"])
    assert r.status_code == 404 and r.json() == {"detail": "Curriculum non disponibile"}
    assert client.get(f"/api/company/applications/{w.app_a}", headers=w.a["headers"]).status_code == 200


def test_a_database_failure_after_the_file_is_saved_removes_the_file(client, uploads, memory_engine, monkeypatch):
    """APA-18. Contesto: il file viene salvato ma il database fallisce nello scrivere la candidatura (guasto simulato nel
    repository vero). Atteso: 500 generico, nessuna riga e NESSUN FILE rimasto (compensazione con l'archivio vero)."""
    job_id = publish(client, login(client, ACME))

    def boom(self, application):
        raise RuntimeError("database giù")

    monkeypatch.setattr(SQLApplicationRepository, "add", boom)
    r = apply(client, job_id)
    assert r.status_code == 500 and "database" not in r.text
    assert stored_files(uploads) == [] and count_rows(memory_engine) == 0


def test_an_unusable_upload_folder_is_503_without_paths(client, tmp_path, monkeypatch, memory_engine):
    """APA-19. Contesto: al posto della cartella dei curriculum c'è un file. Atteso: 503 con messaggio fisso, nessun percorso nella
    risposta, nessuna riga."""
    blocker = tmp_path / "bloccata"
    blocker.write_bytes(b"x")
    monkeypatch.setattr(settings, "upload_dir", str(blocker))
    job_id = publish(client, login(client, ACME))
    r = apply(client, job_id)
    assert r.status_code == 503 and str(tmp_path) not in r.text and count_rows(memory_engine) == 0


def test_the_same_person_can_apply_to_two_jobs_with_two_distinct_files(client, uploads):
    """APA-20. Input: stesso candidato, due annunci. Atteso: due candidature, due file con chiavi diverse (nessuna sovrascrittura)."""
    acme = login(client, ACME)
    j1, j2 = publish(client, acme, title="Uno"), publish(client, acme, title="Due")
    assert apply(client, j1).status_code == 201 and apply(client, j2).status_code == 201
    assert len(stored_files(uploads)) == 2


def test_private_applicant_data_is_no_store_while_the_public_board_is_left_alone(client, uploads):
    """APA-23. Input: l'azienda legge elenco e dettaglio delle candidature con la vera applicazione. Atteso: 'no-store' su
    entrambi (dati personali di candidati); la bacheca pubblica degli annunci NON riceve quella politica."""
    reg = login(client, ACME)
    job_id = publish(client, reg)
    application_id = apply(client, job_id).json()["id"]
    listing = client.get(f"/api/company/jobs/{job_id}/applications", headers=reg["headers"])
    detail = client.get(f"/api/company/applications/{application_id}", headers=reg["headers"])
    assert listing.headers["cache-control"] == "no-store" and detail.headers["cache-control"] == "no-store"
    assert "cache-control" not in client.get("/api/jobs").headers
