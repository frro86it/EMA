"""R2/R3 - SESSIONE: /auth/me, refresh con rotazione, riuso (furto), LOGOUT, a SERVER ACCESO.

Livello: L (live). Scenari: R2-10/11/15/16/17, R3-01..08/10. Ogni test parte da un login NUOVO
(fixture 'tokens'), quindi i test non si influenzano.
Come eseguirlo (server acceso in un altro terminale):  pytest live_tests/test_sessione.py -v
Solo il logout:   pytest live_tests/test_sessione.py -k logout -v
"""
import os
import uuid

import httpx2 as httpx
import pytest

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000/api")
REGISTER = BASE_URL + "/auth/register"
LOGIN = BASE_URL + "/auth/login"
REFRESH = BASE_URL + "/auth/refresh"
LOGOUT = BASE_URL + "/auth/logout"
ME = BASE_URL + "/auth/me"

EMAIL = f"sessione{uuid.uuid4().hex[:12]}@acme.it"
PASSWORD = "password123"


@pytest.fixture(scope="module", autouse=True)
def azienda_registrata():
    r = httpx.post(REGISTER, json={
        "company_name": "Acme", "email": EMAIL, "password": PASSWORD})
    assert r.status_code == 201, r.text


@pytest.fixture
def tokens():
    """Un login NUOVO per ogni test: ogni test parte con la sua coppia di token."""
    r = httpx.post(LOGIN, json={"email": EMAIL, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()


def con_token(token):
    return {"Authorization": f"Bearer {token}"}


# ---------- /auth/me (endpoint protetto) ----------

def test_me_senza_token(tokens):
    """R2-10. Input: GET /auth/me senza header. Atteso: 401."""
    r = httpx.get(ME)

    assert r.status_code == 401, r.text


def test_me_con_token_spazzatura(tokens):
    """R2-10. Input: token 'abc.def.ghi'. Atteso: 401."""
    r = httpx.get(ME, headers=con_token("abc.def.ghi"))

    assert r.status_code == 401, r.text


def test_me_con_refresh_token_al_posto_dell_access(tokens):
    """R2-11. Input: refresh token usato come access. Atteso: 401."""
    r = httpx.get(ME, headers=con_token(tokens["refresh_token"]))

    assert r.status_code == 401, r.text


def test_me_con_access_token(tokens):
    """R2-09. Input: access token valido. Atteso: 200 con l'email dell'azienda."""
    r = httpx.get(ME, headers=con_token(tokens["access_token"]))

    assert r.status_code == 200, r.text
    assert r.json()["email"] == EMAIL


# ---------- refresh con rotazione ----------

def test_refresh_con_token_spazzatura(tokens):
    """R2-17. Input: 'abc' come refresh token. Atteso: 401."""
    r = httpx.post(REFRESH, json={"refresh_token": "abc"})

    assert r.status_code == 401, r.text


def test_refresh_con_un_access_token(tokens):
    """R2-11. Input: access token nel body di /refresh. Atteso: 401."""
    r = httpx.post(REFRESH, json={"refresh_token": tokens["access_token"]})

    assert r.status_code == 401, r.text


def test_refresh_corretto_da_nuovi_token(tokens):
    """R2-15. Input: refresh valido. Atteso: 200 e refresh token diverso (rotazione)."""
    r = httpx.post(REFRESH, json={"refresh_token": tokens["refresh_token"]})

    assert r.status_code == 200, r.text
    nuovi = r.json()
    assert nuovi["refresh_token"] != tokens["refresh_token"]    # rotazione
    # Nota: l'access token NON si controlla. Contiene solo sub, tenant_id, type, iat (in
    # secondi) ed exp: se login e refresh avvengono nello stesso secondo, è identico.
    # Il refresh token invece ha un jti casuale, quindi cambia sempre.


def test_il_nuovo_access_token_funziona(tokens):
    """R2-15. Atteso: il nuovo access token apre /auth/me (200)."""
    nuovi = httpx.post(REFRESH, json={"refresh_token": tokens["refresh_token"]}).json()

    r = httpx.get(ME, headers=con_token(nuovi["access_token"]))

    assert r.status_code == 200, r.text


def test_il_vecchio_refresh_token_non_vale_piu(tokens):
    """R2-16. Input: stesso refresh usato due volte. Atteso: la seconda volta 401."""
    httpx.post(REFRESH, json={"refresh_token": tokens["refresh_token"]})   # lo "consuma"

    r = httpx.post(REFRESH, json={"refresh_token": tokens["refresh_token"]})

    assert r.status_code == 401, r.text


# ---------- riuso = furto sospetto ----------

def test_riuso_del_vecchio_token_annulla_anche_il_nuovo(tokens):
    """R2-16. Input: riuso del vecchio token dopo una rotazione. Atteso: 401 e anche il token nuovo diventa 401 (furto sospetto)."""
    nuovi = httpx.post(REFRESH, json={"refresh_token": tokens["refresh_token"]}).json()

    # Qualcuno ripresenta il VECCHIO token: il server lo considera un furto...
    riuso = httpx.post(REFRESH, json={"refresh_token": tokens["refresh_token"]})
    assert riuso.status_code == 401, riuso.text

    # ...e annulla anche il token nuovo, che prima era valido
    r = httpx.post(REFRESH, json={"refresh_token": nuovi["refresh_token"]})
    assert r.status_code == 401, r.text


# ---------- logout ----------

def test_logout(tokens):
    """R3-01. Input: logout con refresh token valido. Atteso: 204."""
    r = httpx.post(LOGOUT, json={"refresh_token": tokens["refresh_token"]})

    assert r.status_code == 204, r.text


def test_dopo_il_logout_il_refresh_non_funziona(tokens):
    """R3-02. Input: refresh dopo il logout. Atteso: 401."""
    httpx.post(LOGOUT, json={"refresh_token": tokens["refresh_token"]})

    r = httpx.post(REFRESH, json={"refresh_token": tokens["refresh_token"]})

    assert r.status_code == 401, r.text


def test_logout_ripetuto_non_da_errore(tokens):
    """R3-03. Input: logout due volte. Atteso: 204 entrambe."""
    httpx.post(LOGOUT, json={"refresh_token": tokens["refresh_token"]})

    r = httpx.post(LOGOUT, json={"refresh_token": tokens["refresh_token"]})

    assert r.status_code == 204, r.text


def test_dopo_il_logout_l_access_token_vale_ancora_fino_a_scadenza(tokens):
    """R3-07. Limite noto dei JWT. Atteso: /auth/me con l'access token dopo il logout dà ancora 200."""
    # Limite noto dei JWT: l'access token non si può revocare prima della scadenza (1 ora)
    httpx.post(LOGOUT, json={"refresh_token": tokens["refresh_token"]})

    r = httpx.get(ME, headers=con_token(tokens["access_token"]))

    assert r.status_code == 200, r.text


# ---------- credenziali sbagliate e logout: casi aggiunti con R2/R3 ----------

def test_me_con_schema_basic_invece_di_bearer(tokens):
    """R2-10. Input: header 'Authorization: Basic <token valido>'. Atteso: 401 con 'WWW-Authenticate: Bearer'."""
    r = httpx.get(ME, headers={"Authorization": f"Basic {tokens['access_token']}"})

    assert r.status_code == 401, r.text
    assert r.headers["www-authenticate"] == "Bearer"


def test_me_con_firma_alterata(tokens):
    """R2-10. Input: access token valido con l'ultimo carattere della firma cambiato. Atteso: 401."""
    t = tokens["access_token"]
    alterato = t[:-1] + ("A" if t[-1] != "A" else "B")

    r = httpx.get(ME, headers=con_token(alterato))

    assert r.status_code == 401, r.text


def test_logout_con_token_spazzatura_da_204(tokens):
    """R3-04. Input: logout con 'abc'. Atteso: 204 (non si rivela nulla) e la sessione vera resta valida."""
    r = httpx.post(LOGOUT, json={"refresh_token": "abc"})
    ancora = httpx.post(REFRESH, json={"refresh_token": tokens["refresh_token"]})

    assert r.status_code == 204, r.text
    assert ancora.status_code == 200, ancora.text


def test_il_logout_chiude_solo_quella_sessione(tokens):
    """R3-06. Contesto: due sessioni della stessa azienda. Input: logout della prima.
    Atteso: la prima dà 401 al refresh, la seconda 200."""
    seconda = httpx.post(LOGIN, json={"email": EMAIL, "password": PASSWORD}).json()
    httpx.post(LOGOUT, json={"refresh_token": tokens["refresh_token"]})

    # Prima la seconda sessione: provare il refresh della prima (revocata) scatenerebbe la revoca di massa R3-10.
    altra = httpx.post(REFRESH, json={"refresh_token": seconda["refresh_token"]})
    prima = httpx.post(REFRESH, json={"refresh_token": tokens["refresh_token"]})

    assert prima.status_code == 401, prima.text
    assert altra.status_code == 200, altra.text


def test_logout_senza_il_campo_refresh_token(tokens):
    """R3-08. Input: body vuoto {}. Atteso: 422."""
    r = httpx.post(LOGOUT, json={})

    assert r.status_code == 422, r.text


def test_logout_non_richiede_l_header_authorization(tokens):
    """R3-09. Input: logout con il solo refresh token nel body, nessun header. Atteso: 204."""
    r = httpx.post(LOGOUT, json={"refresh_token": tokens["refresh_token"]})

    assert r.status_code == 204, r.text


def test_refresh_con_token_gia_uscito_annulla_tutte_le_sessioni(tokens):
    """R3-10 (decisione documentata). Contesto: due sessioni; la prima fa logout. Input: refresh con il token
    della prima. Atteso OGGI: 401 e cade anche la seconda sessione (un token revocato che ricompare vale come furto)."""
    seconda = httpx.post(LOGIN, json={"email": EMAIL, "password": PASSWORD}).json()
    httpx.post(LOGOUT, json={"refresh_token": tokens["refresh_token"]})

    primo = httpx.post(REFRESH, json={"refresh_token": tokens["refresh_token"]})
    altro = httpx.post(REFRESH, json={"refresh_token": seconda["refresh_token"]})

    assert primo.status_code == 401, primo.text
    assert altro.status_code == 401, altro.text


def test_otto_refresh_simultanei_con_lo_stesso_token_ne_riesce_uno_solo(tokens):
    """R2-18. Input: 8 richieste di refresh contemporanee con lo STESSO refresh token (thread paralleli).
    Atteso: esattamente una risponde 200, le altre 7 rispondono 401 (mai 500). Senza la revoca atomica
    due o più potevano riuscire insieme, creando più sessioni da un solo token."""
    from concurrent.futures import ThreadPoolExecutor

    def prova(_):
        return httpx.post(REFRESH, json={"refresh_token": tokens["refresh_token"]}).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        esiti = list(pool.map(prova, range(8)))

    assert esiti.count(200) == 1, esiti
    assert esiti.count(401) == 7, esiti
