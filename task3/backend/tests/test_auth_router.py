"""Test del solo ROUTER (app/modules/auth/router.py): il service è sostituito da una controfigura.

Che cosa prova: ciò che il router fa da solo: tradurre HTTP in chiamate al service, scegliere lo status
code, trasformare gli errori di dominio in errori HTTP, non far uscire campi che non sono nel DTO,
rifiutare i body non validi senza mai chiamare il service. Il database non esiste.
Livello: R (router). Scenari: R1-01/03/06/09, R2-01/03/07/15/17, R3-01/04/08.
Come eseguirlo:  pytest tests/test_auth_router.py -v
"""
import pytest
from fastapi.testclient import TestClient

from app.core.clock import utcnow
from app.main import app
from app.modules.auth.deps import get_auth_service
from app.modules.auth.domain import AuthError, AuthResult, Company, EmailAlreadyUsed

REGISTER = {"company_name": "Acme", "email": "hr@acme.it", "password": "password123"}
LOGIN = {"email": "hr@acme.it", "password": "password123"}


class StubService:
    """Controfigura del service: registra come viene chiamata e può sollevare errori a comando."""

    def __init__(self):
        self.calls = []
        self.errors = {}          # nome del metodo -> eccezione da sollevare
        self.company = Company(id="id-1", name="Acme", email="hr@acme.it",
                               password_hash="SECRET-HASH", created_at=utcnow())

    def _call(self, name, *args):
        self.calls.append((name, *args))
        if name in self.errors:
            raise self.errors[name]

    def register(self, name, email, password):
        self._call("register", name, email, password)
        return self.company

    def login(self, email, password):
        self._call("login", email, password)
        return AuthResult("ACCESS", "REFRESH", 3600, self.company)

    def refresh(self, refresh_token):
        self._call("refresh", refresh_token)
        return AuthResult("ACCESS2", "REFRESH2", 3600, self.company)

    def logout(self, refresh_token):
        self._call("logout", refresh_token)


@pytest.fixture()
def stub():
    service = StubService()
    app.dependency_overrides[get_auth_service] = lambda: service
    yield service
    app.dependency_overrides.clear()


@pytest.fixture()
def http():
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


# ============================== R1 - registrazione ==============================
def test_register_success_is_201_with_only_public_fields(stub, http):
    """R1-01/09. Contesto: il service restituisce un'azienda (con password_hash). Input: body valido.
    Atteso: 201 e corpo con solo id, name, email: l'hash del dominio non esce mai."""
    r = http.post("/api/auth/register", json=REGISTER)
    assert r.status_code == 201
    assert r.json() == {"id": "id-1", "name": "Acme", "email": "hr@acme.it"}
    assert "SECRET-HASH" not in r.text


def test_register_passes_the_data_to_the_service(stub, http):
    """R1-02. Input: nome '  Acme  ' con spazi. Atteso: il service riceve 'Acme' (spazi tolti dal DTO)."""
    http.post("/api/auth/register", json={**REGISTER, "company_name": "  Acme  "})
    assert stub.calls == [("register", "Acme", "hr@acme.it", "password123")]


def test_email_already_used_becomes_409(stub, http):
    """R1-03. Contesto: il service solleva EmailAlreadyUsed. Atteso: 409 con 'Email già registrata'."""
    stub.errors["register"] = EmailAlreadyUsed()
    r = http.post("/api/auth/register", json=REGISTER)
    assert r.status_code == 409 and r.json() == {"detail": "Email già registrata"}


@pytest.mark.parametrize("bad", [
    {**REGISTER, "email": "non-una-email"},
    {**REGISTER, "company_name": "   "},
    {**REGISTER, "password": "corta"},
    {"email": "hr@acme.it", "password": "password123"},
])
def test_register_invalid_body_is_422_and_the_service_is_never_called(stub, http, bad):
    """R1-06/08/09. Input: email non valida, nome di soli spazi, password corta, nome mancante.
    Atteso: 422 e il service non viene mai chiamato."""
    assert http.post("/api/auth/register", json=bad).status_code == 422
    assert stub.calls == []


# ================================= R2 - login =================================
def test_login_success_is_200_with_a_token_pair(stub, http):
    """R2-01. Input: credenziali valide. Atteso: 200, corpo con access_token, refresh_token, token_type
    'bearer', expires_in e company (senza password_hash); il service riceve email e password."""
    r = http.post("/api/auth/login", json=LOGIN)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"access_token", "refresh_token", "token_type", "expires_in", "company"}
    assert body["token_type"] == "bearer" and body["expires_in"] == 3600
    assert set(body["company"]) == {"id", "name", "email"} and "SECRET-HASH" not in r.text
    assert stub.calls == [("login", "hr@acme.it", "password123")]


def test_login_auth_error_becomes_401_with_www_authenticate(stub, http):
    """R2-03. Contesto: il service solleva AuthError. Atteso: 401, messaggio dell'errore e
    intestazione 'WWW-Authenticate: Bearer'."""
    stub.errors["login"] = AuthError("Email o password non corretti")
    r = http.post("/api/auth/login", json=LOGIN)
    assert r.status_code == 401
    assert r.json() == {"detail": "Email o password non corretti"}
    assert r.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("bad", [
    {"email": "non-una-email", "password": "password123"},
    {"password": "password123"},
    {"email": "hr@acme.it"},
    {},
])
def test_login_invalid_body_is_422_and_the_service_is_never_called(stub, http, bad):
    """R2-07. Input: email non valida, email mancante, password mancante, body vuoto.
    Atteso: 422 e il service non viene mai chiamato."""
    assert http.post("/api/auth/login", json=bad).status_code == 422
    assert stub.calls == []


def test_refresh_success_is_200_with_a_new_pair(stub, http):
    """R2-15. Input: refresh_token qualsiasi. Atteso: 200 con la nuova coppia; il service riceve il token."""
    r = http.post("/api/auth/refresh", json={"refresh_token": "tok"})
    assert r.status_code == 200 and r.json()["refresh_token"] == "REFRESH2"
    assert stub.calls == [("refresh", "tok")]


def test_refresh_auth_error_becomes_401(stub, http):
    """R2-17. Contesto: il service solleva AuthError (token non valido, scaduto o già usato).
    Atteso: 401 con WWW-Authenticate."""
    stub.errors["refresh"] = AuthError("Refresh token già utilizzato: effettua di nuovo il login")
    r = http.post("/api/auth/refresh", json={"refresh_token": "tok"})
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


def test_refresh_without_the_token_field_is_422(stub, http):
    """R2-17. Input: body senza refresh_token. Atteso: 422, service non chiamato."""
    assert http.post("/api/auth/refresh", json={}).status_code == 422
    assert stub.calls == []


# ================================= R3 - logout =================================
def test_logout_is_204_with_an_empty_body(stub, http):
    """R3-01. Input: refresh_token. Atteso: 204 senza corpo; il service riceve il token."""
    r = http.post("/api/auth/logout", json={"refresh_token": "tok"})
    assert r.status_code == 204 and r.content == b""
    assert stub.calls == [("logout", "tok")]


def test_logout_is_204_even_for_a_garbage_token(stub, http):
    """R3-04. Input: una stringa qualunque come refresh_token (il service la ignora senza errore).
    Atteso: 204, mai 401: il logout non rivela se il token era valido."""
    assert http.post("/api/auth/logout", json={"refresh_token": "spazzatura"}).status_code == 204


@pytest.mark.parametrize("bad", [{}, {"refresh_token": 123}, {"refresh_token": None}])
def test_logout_invalid_body_is_422_and_the_service_is_never_called(stub, http, bad):
    """R3-08. Input: body vuoto, token di tipo sbagliato, token nullo. Atteso: 422, service non chiamato."""
    assert http.post("/api/auth/logout", json=bad).status_code == 422
    assert stub.calls == []
