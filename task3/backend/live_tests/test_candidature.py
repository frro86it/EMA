"""R6/R7 - CANDIDATURE E CURRICULUM, a SERVER ACCESO: invio con PDF (candidato), consultazione e download (azienda), isolamento.

Livello: L (live). Scenari: S2 (candidatura), S3 (consultazione), R6, R7. Dati e curriculum FITTIZI (un PDF minimo costruito
qui, non un documento vero). Il server resta acceso tra un test e l'altro: ogni test usa annunci propri e cerca SOLO i propri.
Consiglio: avvia il server con database e cartella dei curriculum TEMPORANEI, così non si mischiano ai tuoi dati:
    DATABASE_URL=sqlite:///./live.db UPLOAD_DIR=./live_uploads uvicorn app.main:app --host 0.0.0.0 --port 8000
Come eseguirlo (in un altro terminale):  pytest live_tests/test_candidature.py -v
"""
import os
import uuid

import httpx2 as httpx
import pytest

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000/api")
REGISTER, LOGIN, JOBS = BASE_URL + "/auth/register", BASE_URL + "/auth/login", BASE_URL + "/jobs"
PASSWORD = "password123"
PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n"
CANDIDATO = {"first_name": "Mario", "last_name": "Rossi", "email": "mario.rossi@example.com"}


def nuova_azienda(nome: str) -> dict:
    email = f"cand{uuid.uuid4().hex[:12]}@acme.it"
    assert httpx.post(REGISTER, json={"company_name": nome, "email": email, "password": PASSWORD}).status_code == 201
    pair = httpx.post(LOGIN, json={"email": email, "password": PASSWORD}).json()
    return {"headers": {"Authorization": f"Bearer {pair['access_token']}"}, "refresh": pair["refresh_token"]}


def pubblica(azienda: dict) -> str:
    r = httpx.post(JOBS, json={"title": f"Annuncio {uuid.uuid4().hex[:8]}", "description": "Descrizione di prova"}, headers=azienda["headers"])
    assert r.status_code == 201, r.text
    return r.json()["id"]


def candidati(job_id: str, contenuto: bytes = PDF, nome_file: str = "cv.pdf", tipo: str = "application/pdf", **campi):
    return httpx.post(f"{JOBS}/{job_id}/applications", data={**CANDIDATO, **campi}, files={"cv": (nome_file, contenuto, tipo)})


@pytest.fixture(scope="module")
def acme():
    return nuova_azienda(f"Acme {uuid.uuid4().hex[:6]}")


@pytest.fixture(scope="module")
def beta():
    return nuova_azienda(f"Beta {uuid.uuid4().hex[:6]}")


def test_percorso_completo_candidatura_consultazione_download(acme):
    """CL-01. S2+S3. Passi: l'azienda pubblica; il candidato (senza token) trova l'annuncio nella bacheca pubblica e si candida con
    un PDF; l'azienda vede la candidatura, ne apre il dettaglio e scarica il curriculum. Atteso: 201 con conferma minima; il PDF
    scaricato è identico; intestazioni di riservatezza presenti."""
    job_id = pubblica(acme)
    assert job_id in [j["id"] for j in httpx.get(JOBS).json()]
    ricevuta = candidati(job_id)
    assert ricevuta.status_code == 201 and set(ricevuta.json()) == {"id", "job_id", "created_at"}
    application_id = ricevuta.json()["id"]
    elenco = httpx.get(f"{BASE_URL}/company/jobs/{job_id}/applications", headers=acme["headers"])
    assert elenco.status_code == 200 and [a["id"] for a in elenco.json()] == [application_id]
    dettaglio = httpx.get(f"{BASE_URL}/company/applications/{application_id}", headers=acme["headers"]).json()
    assert dettaglio["email"] == CANDIDATO["email"] and dettaglio["cv_size_bytes"] == len(PDF)
    cv = httpx.get(f"{BASE_URL}/company/applications/{application_id}/cv", headers=acme["headers"])
    assert cv.status_code == 200 and cv.content == PDF
    assert cv.headers["content-type"] == "application/pdf" and cv.headers["cache-control"] == "no-store"
    assert cv.headers["x-content-type-options"] == "nosniff" and cv.headers["content-disposition"].startswith("attachment;")


def test_annuncio_inesistente_e_dati_non_validi(acme):
    """CL-02. Input: candidatura a un annuncio inesistente; email non valida; nome vuoto. Atteso: 404; 422; 422."""
    job_id = pubblica(acme)
    assert candidati("annuncio-che-non-esiste").status_code == 404
    assert candidati(job_id, email="non-una-email").status_code == 422
    assert candidati(job_id, first_name="").status_code == 422


def test_un_file_non_pdf_e_rifiutato_anche_se_si_dichiara_pdf(acme):
    """CL-03. Input: HTML con nome 'cv.pdf' e tipo 'application/pdf'. Atteso: 415. Un PDF vero con nome .txt e tipo text/plain: 201."""
    job_id = pubblica(acme)
    assert candidati(job_id, b"<html>ciao</html>").status_code == 415
    assert candidati(job_id, PDF, nome_file="curriculum.txt", tipo="text/plain").status_code == 201


def test_curriculum_troppo_grande(acme):
    """CL-04. Input: PDF valido da 3 MB (oltre il limite predefinito di 2 MiB per curriculum, ma sotto i 20 MB di prova).
    Atteso: 413 (dal limite del file o da quello dell'intera richiesta). Se il server ha limiti più alti questo test va adattato."""
    job_id = pubblica(acme)
    grande = PDF[:-6] + b"x" * (3 * 1024 * 1024) + b"\n%%EOF\n"
    assert candidati(job_id, grande).status_code == 413


def test_richiesta_enorme_e_fermata_a_meta(acme):
    """CL-05. Input: invio a pezzi (chunked, senza Content-Length) di circa 8 MB. Atteso: 413; il server resta vivo e risponde
    a una richiesta successiva."""
    job_id = pubblica(acme)
    boundary = "LIVEBOUNDARY"

    def corpo():
        yield (f"--{boundary}\r\nContent-Disposition: form-data; name=\"cv\"; filename=\"a.pdf\"\r\nContent-Type: application/pdf\r\n\r\n").encode()
        for _ in range(8):
            yield b"y" * (1024 * 1024)
        yield f"\r\n--{boundary}--\r\n".encode()

    r = httpx.post(f"{JOBS}/{job_id}/applications", content=corpo(), headers={"content-type": f"multipart/form-data; boundary={boundary}"})
    assert r.status_code == 413
    assert httpx.get(f"{BASE_URL}/health").status_code == 200


def test_nomi_di_file_malevoli_non_fanno_danni(acme):
    """CL-06. Input: nomi come '../../evil.pdf' e un percorso assoluto. Atteso: 201 (il nome non conta) e il curriculum si scarica
    sempre con il nome scelto dal server, 'curriculum-<id>.pdf'."""
    job_id = pubblica(acme)
    for nome in ("../../evil.pdf", "/etc/passwd"):
        application_id = candidati(job_id, nome_file=nome).json()["id"]
        cv = httpx.get(f"{BASE_URL}/company/applications/{application_id}/cv", headers=acme["headers"])
        assert cv.headers["content-disposition"] == f'attachment; filename="curriculum-{application_id}.pdf"'


def test_isolamento_tra_aziende(acme, beta):
    """CL-07. Contesto: Acme e Beta hanno un annuncio e una candidatura ciascuna. Input: Beta usa job_id e application_id di Acme
    (ora li conosce). Atteso: 404 su elenco, dettaglio e download, senza dati di Acme; ognuna vede le proprie."""
    job_acme, job_beta = pubblica(acme), pubblica(beta)
    app_acme = candidati(job_acme, first_name="Anna").json()["id"]
    app_beta = candidati(job_beta, first_name="Bruno").json()["id"]
    for url in (f"/company/jobs/{job_acme}/applications", f"/company/applications/{app_acme}", f"/company/applications/{app_acme}/cv"):
        r = httpx.get(BASE_URL + url, headers=beta["headers"])
        assert r.status_code == 404 and "Anna" not in r.text and b"%PDF" not in r.content, url
    assert httpx.get(f"{BASE_URL}/company/applications/{app_beta}", headers=beta["headers"]).json()["first_name"] == "Bruno"
    assert httpx.get(f"{BASE_URL}/company/applications/{app_acme}", headers=acme["headers"]).json()["first_name"] == "Anna"


def test_aree_riservate_senza_access_token(acme):
    """CL-08. Input: i tre endpoint riservati senza token, con spazzatura e con un REFRESH token. Atteso: 401 sempre."""
    job_id = pubblica(acme)
    application_id = candidati(job_id).json()["id"]
    for url in (f"/company/jobs/{job_id}/applications", f"/company/applications/{application_id}", f"/company/applications/{application_id}/cv"):
        for headers in ({}, {"Authorization": "Bearer spazzatura"}, {"Authorization": f"Bearer {acme['refresh']}"}):
            assert httpx.get(BASE_URL + url, headers=headers).status_code == 401, (url, headers)


def test_nessun_url_statico_serve_i_curriculum(acme):
    """CL-09. Input: percorsi plausibili di file statici con l'id della candidatura. Atteso: 404."""
    job_id = pubblica(acme)
    application_id = candidati(job_id).json()["id"]
    root = BASE_URL.removesuffix("/api")
    for path in (f"/uploads/{application_id}", f"/static/{application_id}.pdf", f"/api/uploads/{application_id}", f"/files/{application_id}"):
        assert httpx.get(root + path).status_code == 404, path
