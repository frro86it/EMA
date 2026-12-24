"""R4/R5 - ANNUNCI: pubblicazione (azienda) e consultazione di bacheca e dettaglio (candidato), a SERVER ACCESO.

Livello: L (live). Scenari: S1 passi 3-4, S2 passi 1-2 (R4, R5). Il server resta acceso tra un test e l'altro e la bacheca
può contenere altri annunci: ogni test usa titoli con un codice univoco e cerca SOLO i propri annunci.
Come eseguirlo (server acceso in un altro terminale):  pytest live_tests/test_annunci.py -v
"""
import os
import uuid

import httpx2 as httpx
import pytest

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000/api")
REGISTER, LOGIN = BASE_URL + "/auth/register", BASE_URL + "/auth/login"
JOBS, MINE = BASE_URL + "/jobs", BASE_URL + "/jobs/mine"
PASSWORD = "password123"


def nuova_azienda(nome: str) -> dict:
    """Registra un'azienda con email univoca, fa il login e restituisce {headers, company_id, nome}."""
    email = f"annunci{uuid.uuid4().hex[:12]}@acme.it"
    assert httpx.post(REGISTER, json={"company_name": nome, "email": email, "password": PASSWORD}).status_code == 201
    pair = httpx.post(LOGIN, json={"email": email, "password": PASSWORD}).json()
    return {"headers": {"Authorization": f"Bearer {pair['access_token']}"}, "company_id": pair["company"]["id"], "nome": nome}


@pytest.fixture(scope="module")
def acme():
    return nuova_azienda(f"Acme {uuid.uuid4().hex[:6]}")


@pytest.fixture(scope="module")
def beta():
    return nuova_azienda(f"Beta {uuid.uuid4().hex[:6]}")


def pubblica(azienda: dict, titolo: str | None = None) -> dict:
    titolo = titolo or f"Annuncio {uuid.uuid4().hex[:10]}"
    r = httpx.post(JOBS, json={"title": titolo, "description": "Descrizione di prova"}, headers=azienda["headers"])
    assert r.status_code == 201, r.text
    return r.json()


def test_pubblicazione_annuncio(acme):
    """JL-01. S1 passi 3-4. Input: POST /jobs con titolo e descrizione, da azienda autenticata. Atteso: 201 con id, titolo,
    descrizione, data e nome dell'azienda; l'id dell'azienda non compare."""
    job = pubblica(acme, "Sviluppatore Dart")
    assert job["title"] == "Sviluppatore Dart" and job["company_name"] == acme["nome"]
    assert set(job) == {"id", "title", "description", "company_name", "created_at"}


def test_pubblicare_senza_token_e_401():
    """JL-02. Input: POST /jobs senza header e con token spazzatura. Atteso: 401 in entrambi i casi."""
    body = {"title": "t", "description": "d"}
    assert httpx.post(JOBS, json=body).status_code == 401
    assert httpx.post(JOBS, json=body, headers={"Authorization": "Bearer spazzatura"}).status_code == 401


def test_dati_non_validi_sono_422(acme):
    """JL-03. Input: titolo vuoto, descrizione di soli spazi, titolo troppo lungo. Atteso: 422."""
    for body in ({"title": "", "description": "d"}, {"title": "t", "description": "   "}, {"title": "t" * 121, "description": "d"}):
        assert httpx.post(JOBS, json=body, headers=acme["headers"]).status_code == 422, body


def test_la_bacheca_e_pubblica_e_mostra_il_nome_dell_azienda(acme):
    """JL-04. S2 passo 1. Input: GET /jobs SENZA token dopo una pubblicazione. Atteso: 200; l'annuncio è tra i primi (dal più
    recente) con il nome dell'azienda; nessun id azienda, nessuna email."""
    job = pubblica(acme)
    r = httpx.get(JOBS)
    assert r.status_code == 200
    mio = next(j for j in r.json() if j["id"] == job["id"])
    assert mio["company_name"] == acme["nome"]
    assert acme["company_id"] not in r.text and "@acme.it" not in r.text


def test_dettaglio_pubblico(acme):
    """JL-05. S2 passo 2. Input: GET /jobs/{id} senza token. Atteso: 200 con lo stesso annuncio della pubblicazione."""
    job = pubblica(acme)
    r = httpx.get(f"{JOBS}/{job['id']}")
    assert r.status_code == 200 and r.json() == job


def test_annuncio_inesistente_e_404():
    """JL-06. Input: id che non esiste. Atteso: 404."""
    assert httpx.get(f"{JOBS}/{uuid.uuid4()}").status_code == 404


def test_elenco_privato_richiede_il_token_e_contiene_solo_i_propri(acme, beta):
    """JL-07. Input: /jobs/mine senza token (401); poi A e B pubblicano e leggono /jobs/mine. Atteso: ognuna vede il proprio annuncio
    e NON quello dell'altra."""
    assert httpx.get(MINE).status_code == 401
    di_a, di_b = pubblica(acme), pubblica(beta)
    mine_a = {j["id"] for j in httpx.get(MINE, headers=acme["headers"]).json()}
    mine_b = {j["id"] for j in httpx.get(MINE, headers=beta["headers"]).json()}
    assert di_a["id"] in mine_a and di_b["id"] not in mine_a
    assert di_b["id"] in mine_b and di_a["id"] not in mine_b


def test_il_proprietario_e_il_token_non_il_body(acme, beta):
    """JL-08 (rivisto in Fase D, C1). Input: A pubblica scrivendo nel body il company_id di B. Atteso: 422 e nessun annuncio creato
    (prima i campi in più erano ignorati e il test si aspettava 201; la decisione approvata è rifiutarli). Senza il campo in più:
    201 e l'annuncio risulta di A (nome di A, in /mine di A)."""
    prima = {j["id"] for j in httpx.get(MINE, headers=acme["headers"]).json()}
    r = httpx.post(JOBS, headers=acme["headers"], json={"title": "Impersonazione", "description": "d", "company_id": beta["company_id"]})
    assert r.status_code == 422
    assert {j["id"] for j in httpx.get(MINE, headers=acme["headers"]).json()} == prima
    ok = httpx.post(JOBS, headers=acme["headers"], json={"title": "Normale", "description": "d"})
    assert ok.status_code == 201 and ok.json()["company_name"] == acme["nome"]
    assert ok.json()["id"] in {j["id"] for j in httpx.get(MINE, headers=acme["headers"]).json()}


def test_paginazione_e_limiti():
    """JL-09. Input: limit=1 e limit=101, offset=-1. Atteso: 200 con al massimo 1 elemento; 422 per i valori fuori limite."""
    r = httpx.get(JOBS, params={"limit": 1})
    assert r.status_code == 200 and len(r.json()) <= 1
    assert httpx.get(JOBS, params={"limit": 101}).status_code == 422
    assert httpx.get(JOBS, params={"offset": -1}).status_code == 422
    assert httpx.get(JOBS, params={"offset": 10001}).status_code == 422          # tetto dell'offset (C2)
    assert httpx.get(JOBS, params={"offset": "9" * 30}).status_code == 422
