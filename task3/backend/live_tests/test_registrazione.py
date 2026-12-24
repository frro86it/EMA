"""R1 - REGISTRAZIONE azienda, provata a SERVER ACCESO (HTTP vero, database vero del server).

Livello: L (live). Scenari: R1-01/02/03/04/06/07/08/09/11/12. Ogni test usa un'email diversa
(timestamp), quindi si può rilanciare senza pulire il database.
Come eseguirlo (server acceso in un altro terminale):  pytest live_tests/test_registrazione.py -v
Un altro server?   BASE_URL=http://172.20.10.10:8000/api pytest live_tests/test_registrazione.py -v
"""
import os
import uuid

import httpx2 as httpx

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000/api")
REGISTER = BASE_URL + "/auth/register"

# Email casuale a ogni esecuzione, così il test si può rilanciare anche subito
EMAIL = f"test{uuid.uuid4().hex[:12]}@acme.it"


def test_registrazione_corretta():
    """R1-01. Input: nome, email e password validi. Atteso: 201, email restituita, nessun campo password nel corpo."""
    r = httpx.post(REGISTER, json={
        "company_name": "Acme", "email": EMAIL, "password": "password123"})

    print(r.status_code, r.json())          # lo vedi con: pytest -s
    assert r.status_code == 201, r.text
    assert r.json()["email"] == EMAIL
    assert "password" not in r.json()       # la password non deve mai tornare


def test_email_gia_registrata():
    """R1-03. Contesto: azienda già registrata. Input: stessa email. Atteso: 409."""
    httpx.post(REGISTER, json={
        "company_name": "Acme", "email": "doppia" + EMAIL, "password": "password123"})
    r = httpx.post(REGISTER, json={
        "company_name": "Altra", "email": "doppia" + EMAIL, "password": "password123"})

    assert r.status_code == 409, r.text


def test_email_maiuscola_e_la_stessa_email():
    """R1-04. Input: stessa email in MAIUSCOLO dopo una registrazione. Atteso: 409."""
    httpx.post(REGISTER, json={
        "company_name": "Acme", "email": "case" + EMAIL, "password": "password123"})
    r = httpx.post(REGISTER, json={
        "company_name": "Acme", "email": ("case" + EMAIL).upper(), "password": "password123"})

    assert r.status_code == 409, r.text


def test_email_non_valida():
    """R1-06 / R2-07. Input: email senza chiocciola. Atteso: 422."""
    r = httpx.post(REGISTER, json={
        "company_name": "Acme", "email": "non-una-email", "password": "password123"})

    assert r.status_code == 422, r.text


def test_password_troppo_corta():
    """R1-07. Input: password di 5 caratteri. Atteso: 422."""
    r = httpx.post(REGISTER, json={
        "company_name": "Acme", "email": "corta" + EMAIL, "password": "corta"})

    assert r.status_code == 422, r.text


def test_manca_il_nome_azienda():
    """R1-06. Input: body senza company_name. Atteso: 422."""
    r = httpx.post(REGISTER, json={"email": "senza" + EMAIL, "password": "password123"})

    assert r.status_code == 422, r.text


def test_nome_di_soli_spazi_e_rifiutato():
    """R1-09. Input: nome '   '. Atteso: 422."""
    r = httpx.post(REGISTER, json={
        "company_name": "   ", "email": "spazi" + EMAIL, "password": "password123"})

    assert r.status_code == 422, r.text


def test_testo_ostile_nel_nome_viene_salvato_come_testo():
    """R1-11. Input: nome con SQL ostile. Atteso: 201 e nome restituito identico (query parametrizzate)."""
    nome = "Acme'; DROP TABLE companies;--"
    r = httpx.post(REGISTER, json={
        "company_name": nome, "email": "ostile" + EMAIL, "password": "password123"})

    assert r.status_code == 201, r.text
    assert r.json()["name"] == nome


def test_body_non_json():
    """R1-12. Input: body '{rotto' con content-type JSON. Atteso: 422."""
    r = httpx.post(REGISTER, content="{rotto", headers={"content-type": "application/json"})

    assert r.status_code == 422, r.text


def test_password_ai_limiti():
    """R1-07. Input: password di 8 e di 7 caratteri. Atteso: 201 per 8, 422 per 7."""
    ok = httpx.post(REGISTER, json={
        "company_name": "Acme", "email": "otto" + EMAIL, "password": "p" * 8})
    corta = httpx.post(REGISTER, json={
        "company_name": "Acme", "email": "sette" + EMAIL, "password": "p" * 7})

    assert ok.status_code == 201, ok.text
    assert corta.status_code == 422, corta.text
