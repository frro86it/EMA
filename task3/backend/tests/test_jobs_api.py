"""Test dell'API INTERA di Jobs (HTTP -> guardia -> service -> SQL), come la vede l'app Flutter.

Che cosa prova: lo scenario S1 (registrazione, login, pubblicazione) e S2 fino al dettaglio (R5), con token veri,
database SQL e orologio controllato. In particolare: chi non è autenticato non pubblica e non vede l'area privata;
chiunque vede elenco e dettaglio; il nome azienda c'è sempre e l'id azienda non esce; ogni azienda vede solo i propri
annunci; il proprietario è quello del token e non quello scritto nel body; i dati sono persistenti; un'incoerenza dei
dati dà un 500 generico senza inventare nulla.
Livello: A (API). Scenari: S1, S2, R4, R5 (JAP-01..20). Come eseguirlo:  pytest tests/test_jobs_api.py -v
"""
import json

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.db import get_session
from app.main import app
from tests.helpers import make_provider

ACME = {"company_name": "Acme Srl", "email": "hr@acme.it", "password": "password123"}
BETA = {"company_name": "Beta SpA", "email": "hr@beta.it", "password": "password123"}
JOB = {"title": "Sviluppatore Python", "description": "Backend con FastAPI e SQLite"}


def login(client, reg) -> dict:
    """Registra l'azienda, fa il login e restituisce {headers, company_id, refresh}."""
    assert client.post("/api/auth/register", json=reg).status_code == 201
    pair = client.post("/api/auth/login", json={"email": reg["email"], "password": reg["password"]}).json()
    return {"headers": {"Authorization": f"Bearer {pair['access_token']}"},
            "company_id": pair["company"]["id"], "refresh": pair["refresh_token"]}


def publish(client, who, **overrides):
    return client.post("/api/jobs", json={**JOB, **overrides}, headers=who["headers"])


def test_s1_a_company_registers_logs_in_and_publishes_and_the_job_is_on_the_board(client):
    """JAP-01. Scenario S1 (R1, R2, R4) + R5. Contesto: l'azienda non ha un account. Passi: registrazione, login,
    POST /api/jobs con titolo e descrizione. Atteso: 201 con il nome dell'azienda; poi l'annuncio compare nell'elenco
    pubblico (senza token) e nel dettaglio."""
    acme = login(client, ACME)
    r = publish(client, acme)
    assert r.status_code == 201
    job = r.json()
    assert (job["title"], job["description"], job["company_name"]) == (JOB["title"], JOB["description"], "Acme Srl")
    board = client.get("/api/jobs")                                  # nessun token: è la bacheca pubblica
    assert board.status_code == 200 and [j["id"] for j in board.json()] == [job["id"]]
    assert client.get(f"/api/jobs/{job['id']}").json() == job


def test_publishing_requires_a_valid_access_token(client):
    """JAP-02. Input: POST /api/jobs senza token, con token non valido, con token alterato, col refresh token al posto
    dell'access. Atteso: sempre 401 (come /auth/me), nulla viene salvato."""
    acme = login(client, ACME)
    good = acme["headers"]["Authorization"].split()[1]
    attempts = [{}, {"Authorization": "Bearer spazzatura"}, {"Authorization": f"Bearer {good[:-4]}AAAA"},
                {"Authorization": f"Bearer {acme['refresh']}"}, {"Authorization": "Basic abc"}]
    for headers in attempts:
        r = client.post("/api/jobs", json=JOB, headers=headers)
        assert r.status_code == 401, headers
    assert client.get("/api/jobs").json() == []


def test_expired_token_cannot_publish(client, clock):
    """JAP-03. Contesto: l'access token vale 1 h. Input: l'orologio avanza di 2 ore, poi POST. Atteso: 401."""
    acme = login(client, ACME)
    clock.advance(hours=2)
    assert publish(client, acme).status_code == 401


def test_the_private_list_requires_authentication(client):
    """JAP-04. Input: GET /api/jobs/mine senza token e con token non valido. Atteso: 401 (non 404: 'mine' non è un id)."""
    assert client.get("/api/jobs/mine").status_code == 401
    assert client.get("/api/jobs/mine", headers={"Authorization": "Bearer x"}).status_code == 401


def test_board_and_detail_are_public(client):
    """JAP-05. Contesto: un annuncio pubblicato. Input: elenco e dettaglio SENZA token. Atteso: 200 per entrambi
    (il candidato non si registra e non fa login)."""
    acme = login(client, ACME)
    job_id = publish(client, acme).json()["id"]
    assert client.get("/api/jobs").status_code == 200
    assert client.get(f"/api/jobs/{job_id}").status_code == 200


def test_each_company_sees_only_its_own_jobs_in_the_private_list(client, clock):
    """JAP-06. Contesto: A pubblica 2 annunci, B ne pubblica 1. Atteso: /mine di A dà i 2 di A, /mine di B il suo; nessuno
    vede quelli dell'altro. Un'azienda senza annunci riceve []."""
    a, b = login(client, ACME), login(client, BETA)
    a1 = publish(client, a, title="A1").json()["id"]
    clock.advance(minutes=1)
    a2 = publish(client, a, title="A2").json()["id"]
    b1 = publish(client, b, title="B1").json()["id"]
    assert [j["id"] for j in client.get("/api/jobs/mine", headers=a["headers"]).json()] == [a2, a1]
    assert [j["id"] for j in client.get("/api/jobs/mine", headers=b["headers"]).json()] == [b1]
    c = login(client, {"company_name": "Gamma", "email": "g@x.it", "password": "password123"})
    assert client.get("/api/jobs/mine", headers=c["headers"]).json() == []


def test_the_owner_is_the_token_not_the_body(client):
    """JAP-07 (rivisto in Fase D, correzione C1). Input: A pubblica con nel body il company_id di B e un nome azienda
    diverso. Atteso: 422 e NESSUN annuncio salvato né per A né per B. Prima della revisione indipendente il test
    si aspettava 201 con i campi in più ignorati (comportamento predefinito di Pydantic): non era una falla, perché
    il proprietario veniva già dal token, ma contraddiceva la decisione approvata di RIFIUTARE i campi estranei.
    Ora un client che prova a decidere il proprietario riceve un errore esplicito invece di un silenzio."""
    a, b = login(client, ACME), login(client, BETA)
    r = client.post("/api/jobs", headers=a["headers"],
                    json={**JOB, "company_id": b["company_id"], "company_name": "Beta SpA"})
    assert r.status_code == 422
    assert client.get("/api/jobs/mine", headers=a["headers"]).json() == []
    assert client.get("/api/jobs/mine", headers=b["headers"]).json() == []
    assert client.get("/api/jobs").json() == []


@pytest.mark.parametrize("extra", [{"company_id": "x"}, {"company_name": "Beta SpA"}, {"id": "forzato"},
                                    {"created_at": "2000-01-01T00:00:00Z"}, {"qualunque": 1}])
def test_extra_body_fields_are_rejected_and_nothing_is_saved(client, extra):
    """JAP-21 (C1). Input: titolo e descrizione validi PIÙ un campo estraneo (company_id, company_name, id, created_at,
    un nome qualsiasi). Atteso: 422 e nessun annuncio persistito. Un body valido, senza campi in più, resta accettato
    (201) e il proprietario è l'azienda del token."""
    a = login(client, ACME)
    assert client.post("/api/jobs", headers=a["headers"], json={**JOB, **extra}).status_code == 422
    assert client.get("/api/jobs").json() == []
    ok = client.post("/api/jobs", headers=a["headers"], json=JOB)
    assert ok.status_code == 201 and ok.json()["company_name"] == "Acme Srl"


def test_every_job_shows_the_name_of_its_own_company(client, clock):
    """JAP-08. Contesto: annunci di due aziende. Atteso: nell'elenco pubblico ogni annuncio porta il nome della propria
    azienda (non scambiati), anche con più annunci per azienda."""
    a, b = login(client, ACME), login(client, BETA)
    for who, title in ((a, "A1"), (b, "B1"), (a, "A2")):
        clock.advance(minutes=1)
        publish(client, who, title=title)
    names = {j["title"]: j["company_name"] for j in client.get("/api/jobs").json()}
    assert names == {"A1": "Acme Srl", "B1": "Beta SpA", "A2": "Acme Srl"}


def test_public_responses_leak_no_private_data(client):
    """JAP-09. Input: elenco, dettaglio, pubblicazione e /mine. Atteso: nelle risposte non compaiono l'id dell'azienda, la sua
    email, l'hash della password né la password. Il nome dell'azienda sì."""
    a = login(client, ACME)
    created = publish(client, a)
    job_id = created.json()["id"]
    texts = [created.text, client.get("/api/jobs").text, client.get(f"/api/jobs/{job_id}").text,
             client.get("/api/jobs/mine", headers=a["headers"]).text]
    for text in texts:
        assert "Acme Srl" in text
        for secret in (a["company_id"], ACME["email"], "password", "$argon2"):
            assert secret not in text, secret


def test_unknown_or_strange_job_ids_are_404_not_500(client):
    """JAP-10. Input: id inesistente, molto lungo, con apice SQL, con tentativo di path traversal. Atteso: sempre 404, mai 500;
    per gli id che arrivano al service il messaggio è quello fisso (un id con '/' non corrisponde a nessuna rotta)."""
    for job_id in ("non-esiste", "x" * 500, "%27%20OR%201%3D1%20--", "00000000-0000-0000-0000-000000000000"):
        r = client.get(f"/api/jobs/{job_id}")
        assert r.status_code == 404 and r.json() == {"detail": "Annuncio non trovato"}, job_id
    assert client.get("/api/jobs/..%2F..%2Fetc%2Fpasswd").status_code == 404


def test_board_is_newest_first_and_paginated(client, clock):
    """JAP-11. Contesto: 5 annunci a minuti diversi. Atteso: l'elenco è dal più recente; limit=2 con offset 0, 2, 4
    dà 2 + 2 + 1 annunci senza ripetizioni; la stessa paginazione vale per /mine."""
    a = login(client, ACME)
    for n in range(5):
        clock.advance(minutes=1)
        publish(client, a, title=f"t{n}")
    assert [j["title"] for j in client.get("/api/jobs").json()] == ["t4", "t3", "t2", "t1", "t0"]
    pages = [[j["title"] for j in client.get(f"/api/jobs?limit=2&offset={o}").json()] for o in (0, 2, 4)]
    assert pages == [["t4", "t3"], ["t2", "t1"], ["t0"]]
    mine = [j["title"] for j in client.get("/api/jobs/mine?limit=2&offset=2", headers=a["headers"]).json()]
    assert mine == ["t2", "t1"]


def test_validation_errors_are_422_and_save_nothing(client):
    """JAP-12. Input: titolo vuoto, descrizione di soli spazi, titolo di 121 caratteri, body non JSON. Atteso: 422 e la
    bacheca resta vuota."""
    a = login(client, ACME)
    assert publish(client, a, title="").status_code == 422
    assert publish(client, a, description="   ").status_code == 422
    assert publish(client, a, title="t" * 121).status_code == 422
    assert client.post("/api/jobs", content="non json", headers={**a["headers"], "Content-Type": "application/json"}).status_code == 422
    assert client.get("/api/jobs").json() == []


def test_text_is_stored_literally_and_round_trips(client):
    """JAP-13. Input: titolo con apice e comando SQL, descrizione con accenti, emoji, a-capo e HTML. Atteso: salvati e
    restituiti identici (query parametrizzate, nessuna interpretazione); la tabella continua a funzionare."""
    a = login(client, ACME)
    title, description = "'; DROP TABLE jobs; --", "Città àèìòù 🚀\nRiga 2 <script>alert(1)</script>"
    job = publish(client, a, title=title, description=description).json()
    assert (job["title"], job["description"]) == (title, description)
    assert client.get(f"/api/jobs/{job['id']}").json()["title"] == title
    assert len(client.get("/api/jobs").json()) == 1


def test_created_at_has_the_same_format_when_created_and_when_read_back(client):
    """JAP-14. Atteso: la data nella risposta di creazione è identica (come testo) a quella letta poi dal database:
    stesso fuso e stesso formato, così il client non vede due date diverse per lo stesso annuncio."""
    a = login(client, ACME)
    created = publish(client, a).json()
    assert client.get(f"/api/jobs/{created['id']}").json()["created_at"] == created["created_at"]
    assert created["created_at"].endswith(("Z", "+00:00"))


def test_data_survives_a_restart_of_the_application(file_engine, clock):
    """JAP-15. Requisito: i dati devono restare dopo la chiusura. Contesto: DB su file. Passi: un'istanza dell'app registra
    e pubblica; si crea una NUOVA istanza del client con sessioni nuove sullo stesso file. Atteso: l'annuncio e il suo nome azienda ci sono."""
    def override():
        with Session(file_engine) as s:
            yield s

    app.dependency_overrides[get_session] = override
    try:
        with TestClient(app, raise_server_exceptions=False) as first:
            job_id = publish(first, login(first, ACME)).json()["id"]
        with TestClient(app, raise_server_exceptions=False) as second:
            r = second.get(f"/api/jobs/{job_id}")
            assert r.status_code == 200 and r.json()["company_name"] == "Acme Srl"
    finally:
        app.dependency_overrides.clear()


def test_a_missing_company_gives_a_generic_500_and_never_an_invented_name(client, memory_engine):
    """JAP-16. Contesto: l'incoerenza che le chiavi esterne dovrebbero impedire; la si crea APPOSTA spegnendo il PRAGMA e
    cancellando l'azienda. Input: GET dell'elenco e del dettaglio. Atteso: 500 con corpo fisso {'detail': 'Errore interno'};
    nessun nome vuoto o di ripiego nella risposta, nessun dettaglio interno."""
    a = login(client, ACME)
    job_id = publish(client, a).json()["id"]
    with memory_engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.exec_driver_sql("DELETE FROM companies")
        connection.commit()
    for url in ("/api/jobs", f"/api/jobs/{job_id}"):
        r = client.get(url)
        assert r.status_code == 500 and r.json() == {"detail": "Errore interno"}, url
        assert a["company_id"] not in r.text


def test_foreign_keys_are_enforced_at_the_database_level(memory_engine):
    """JAP-17. Contesto: il database di prova ha il PRAGMA acceso, come la produzione. Input: inserimento diretto di un
    annuncio con company_id inesistente, e cancellazione di un'azienda che ha un annuncio. Atteso: IntegrityError in entrambi
    i casi (nessun annuncio orfano, nessuna azienda cancellata sotto i piedi degli annunci)."""
    from sqlalchemy.exc import IntegrityError
    from sqlmodel import text
    with memory_engine.connect() as connection:
        with pytest.raises(IntegrityError):
            connection.execute(text("INSERT INTO jobs VALUES ('j', 'azienda-inesistente', 't', 'd', '2026-01-01 00:00:00')"))
        connection.rollback()
        connection.execute(text("INSERT INTO companies VALUES ('c', 'Acme', 'a@x.it', 'h', '2026-01-01 00:00:00')"))
        connection.execute(text("INSERT INTO jobs VALUES ('j', 'c', 't', 'd', '2026-01-01 00:00:00')"))
        connection.commit()
        with pytest.raises(IntegrityError):
            connection.execute(text("DELETE FROM companies WHERE id='c'"))
        connection.rollback()


def test_logout_revokes_the_session_but_the_posted_jobs_stay(client):
    """JAP-18. S3 passo 3: l'azienda esce. Atteso: dopo il logout il refresh token non vale più, ma gli annunci già
    pubblicati restano in bacheca (appartengono all'azienda, non alla sessione)."""
    a = login(client, ACME)
    job_id = publish(client, a).json()["id"]
    assert client.post("/api/auth/logout", json={"refresh_token": a["refresh"]}).status_code == 204
    assert client.post("/api/auth/refresh", json={"refresh_token": a["refresh"]}).status_code == 401
    assert [j["id"] for j in client.get("/api/jobs").json()] == [job_id]


def test_two_companies_with_the_same_job_text_stay_separate(client):
    """JAP-19. Input: A e B pubblicano annunci con testo identico. Atteso: due annunci con id diversi, ognuno col proprio nome azienda."""
    a, b = login(client, ACME), login(client, BETA)
    ja, jb = publish(client, a).json(), publish(client, b).json()
    assert ja["id"] != jb["id"] and (ja["company_name"], jb["company_name"]) == ("Acme Srl", "Beta SpA")


def test_pagination_limits_are_enforced_over_http(client):
    """JAP-20. Input: limit=0, 101, offset=-1 sull'elenco pubblico e su /mine. Atteso: 422 (nessuna richiesta di tutta la bacheca in un colpo)."""
    a = login(client, ACME)
    for url in ("/api/jobs?limit=0", "/api/jobs?limit=101", "/api/jobs?offset=-1", "/api/jobs/mine?limit=101"):
        assert client.get(url, headers=a["headers"]).status_code == 422, url


def test_offset_has_an_upper_bound_over_http(client):
    """JAP-22 (C2). Input: offset=10000 (massimo), 10001, 2**63, un intero di 30 cifre, sull'elenco pubblico e su /mine.
    Atteso: il massimo dà 200 e lista vuota; sopra il massimo sempre 422 (mai 500 per un overflow del driver SQL)."""
    a = login(client, ACME)
    publish(client, a)
    for base in ("/api/jobs", "/api/jobs/mine"):
        assert client.get(f"{base}?offset=10000", headers=a["headers"]).json() == []
        for bad in ("10001", str(2**63), "9" * 30, "-1"):
            r = client.get(f"{base}?offset={bad}", headers=a["headers"])
            assert r.status_code == 422, (base, bad)
