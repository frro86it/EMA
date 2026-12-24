"""R2 - LOGIN azienda, provato a SERVER ACCESO (HTTP vero, database vero del server).

Livello: L (live). Scenari: R2-01/02/03/04/06/07. Un fixture registra una volta un'azienda per tutto il file.
Come eseguirlo (server acceso in un altro terminale):  pytest live_tests/test_login.py -v
Un altro server?   BASE_URL=http://172.20.10.10:8000/api pytest live_tests/test_login.py -v
"""
import os
import uuid

import httpx2 as httpx
import pytest

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000/api")
REGISTER = BASE_URL + "/auth/register"
LOGIN = BASE_URL + "/auth/login"

EMAIL = f"login{uuid.uuid4().hex[:12]}@acme.it"
PASSWORD = "password123"


@pytest.fixture(scope="module", autouse=True)
def azienda_registrata():
    """Prima dei test di questo file registra un'azienda: serve per poter fare login."""
    r = httpx.post(REGISTER, json={
        "company_name": "Acme", "email": EMAIL, "password": PASSWORD})
    assert r.status_code == 201, r.text


def test_login_corretto():
    """R2-01. Input: credenziali giuste. Atteso: 200 con access_token, refresh_token, expires_in 3600, email dell'azienda."""
    r = httpx.post(LOGIN, json={"email": EMAIL, "password": PASSWORD})

    assert r.status_code == 200, r.text
    dati = r.json()
    assert dati["access_token"]
    assert dati["refresh_token"]
    assert dati["expires_in"] == 3600                  # l'access token dura 1 ora
    assert dati["company"]["email"] == EMAIL


def test_i_due_token_sono_diversi():
    """R2-01. Atteso: access token e refresh token sono due stringhe diverse."""
    dati = httpx.post(LOGIN, json={"email": EMAIL, "password": PASSWORD}).json()

    assert dati["access_token"] != dati["refresh_token"]


def test_password_sbagliata():
    """R2-03. Input: password sbagliata. Atteso: 401."""
    r = httpx.post(LOGIN, json={"email": EMAIL, "password": "sbagliata99"})

    assert r.status_code == 401, r.text


def test_email_inesistente():
    """R2-03. Input: email non registrata. Atteso: 401."""
    r = httpx.post(LOGIN, json={"email": "nessuno@x.it", "password": PASSWORD})

    assert r.status_code == 401, r.text


def test_stesso_messaggio_per_password_ed_email_sbagliate():
    """R2-04. Atteso: i due errori hanno lo stesso identico corpo, così non si capisce quali email esistono."""
    # Il server non deve rivelare se un'email è registrata o no
    r1 = httpx.post(LOGIN, json={"email": EMAIL, "password": "sbagliata99"})
    r2 = httpx.post(LOGIN, json={"email": "nessuno@x.it", "password": PASSWORD})

    assert r1.json() == r2.json()


def test_email_in_maiuscolo_fa_login():
    """R2-02. Input: email in MAIUSCOLO. Atteso: 200."""
    r = httpx.post(LOGIN, json={"email": EMAIL.upper(), "password": PASSWORD})

    assert r.status_code == 200, r.text


def test_email_non_valida():
    """R1-06 / R2-07. Input: email senza chiocciola. Atteso: 422."""
    r = httpx.post(LOGIN, json={"email": "non-una-email", "password": PASSWORD})

    assert r.status_code == 422, r.text


def test_manca_la_password():
    """R2-07. Input: body senza password. Atteso: 422."""
    r = httpx.post(LOGIN, json={"email": EMAIL})

    assert r.status_code == 422, r.text


def test_due_login_danno_due_sessioni_diverse():
    """R2-06. Input: due login della stessa azienda (due dispositivi). Atteso: due refresh token diversi."""
    a = httpx.post(LOGIN, json={"email": EMAIL, "password": PASSWORD}).json()
    b = httpx.post(LOGIN, json={"email": EMAIL, "password": PASSWORD}).json()

    assert a["refresh_token"] != b["refresh_token"]


def test_password_vuota_e_401():
    """R2-03. Input: password ''. Atteso: 401 (la verifica fallisce, non c'è un limite di lunghezza al login)."""
    r = httpx.post(LOGIN, json={"email": EMAIL, "password": ""})

    assert r.status_code == 401, r.text
