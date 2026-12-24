"""Test dell'API INTERA del modulo auth: HTTP -> router -> dipendenze -> service -> SQL (DB in memoria).

Che cosa prova: il comportamento visto da fuori, gli stessi scenari che vede l'app Flutter, con tutti
gli strati veri collegati (mapper e dipendenze compresi). Il database è nuovo per ogni test.
Gli errori imprevisti del server diventano risposte 500 e fanno fallire il test (non eccezioni).
Livello: A (API). Scenari: R1-01..12, R2-01..13/15..17, R3-01..09/10, S2-04..06 (guardia = porta AccessTokenValidator).
Come eseguirlo:  pytest tests/test_auth_api.py -v
                 pytest tests/test_auth_api.py -k "R3 or logout" -v    # solo il logout
"""
import pytest

from app.modules.auth.ports import AuthenticatedIdentity, ExpiredToken, InvalidToken
from tests.fakes import FakeAccessTokenValidator, FakeClock
from tests.helpers import (
    OTHER_SECRET, access_payload, alg_none, make_provider, refresh_payload, signed,
    with_altered_payload, with_altered_signature,
)

REG = {"company_name": "Acme Srl", "email": "HR@Acme.it", "password": "password123"}


def register_and_login(client, reg=REG):
    """Registra un'azienda e fa login: restituisce il JSON con i due token."""
    assert client.post("/api/auth/register", json=reg).status_code == 201
    r = client.post("/api/auth/login",
                    json={"email": reg["email"].lower(), "password": reg["password"]})
    assert r.status_code == 200
    return r.json()


def login_again(client, email="hr@acme.it", password="password123"):
    """Un altro login della stessa azienda (un altro dispositivo)."""
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200
    return r.json()


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def refresh(client, token):
    return client.post("/api/auth/refresh", json={"refresh_token": token})


def logout(client, token):
    return client.post("/api/auth/logout", json={"refresh_token": token})


def test_health(client):
    """Sistema. Input: GET /api/health. Atteso: 200 {'status': 'ok'} (l'app lo usa per provare il server)."""
    assert client.get("/api/health").json() == {"status": "ok"}


# =============================== R1 - registrazione ===============================
def test_register_returns_only_public_fields_and_no_tokens(client):
    """R1-01/02/10. Input: registrazione con email 'HR@Acme.it'.
    Atteso: 201, corpo con solo id, name, email (email in minuscolo); nessuna password, hash o token."""
    r = client.post("/api/auth/register", json=REG)
    assert r.status_code == 201
    assert set(r.json()) == {"id", "name", "email"}
    assert "password" not in r.text and "argon2" not in r.text
    assert r.json()["email"] == "hr@acme.it"


def test_register_duplicate_email(client):
    """R1-03. Contesto: azienda già registrata. Input: stessa email. Atteso: 409."""
    client.post("/api/auth/register", json=REG)
    r = client.post("/api/auth/register", json={**REG, "email": "hr@acme.it"})
    assert r.status_code == 409


def test_register_same_email_with_different_case_is_a_duplicate(client):
    """R1-04. Input: stessa email con maiuscole diverse ('hr@ACME.IT'). Atteso: 409."""
    client.post("/api/auth/register", json=REG)
    r = client.post("/api/auth/register", json={**REG, "email": "hr@ACME.IT"})
    assert r.status_code == 409


def test_register_validation(client):
    """R1-06/07. Input: password di 5 caratteri. Atteso: 422."""
    r = client.post("/api/auth/register", json={**REG, "password": "corta"})
    assert r.status_code == 422


def test_register_invalid_email_is_422(client):
    """R1-06. Input: email senza chiocciola. Atteso: 422."""
    assert client.post("/api/auth/register", json={**REG, "email": "non-una-email"}).status_code == 422


@pytest.mark.parametrize("length,expected", [(7, 422), (8, 201), (128, 201), (129, 422)])
def test_register_password_length_boundaries(client, length, expected):
    """R1-07. Input: password di 7, 8, 128 e 129 caratteri. Atteso: 422, 201, 201, 422 (limiti 8 e 128 inclusi)."""
    r = client.post("/api/auth/register", json={**REG, "password": "p" * length})
    assert r.status_code == expected


@pytest.mark.parametrize("name,expected", [("A", 422), ("AB", 201), ("A" * 100, 201), ("A" * 101, 422)])
def test_register_name_length_boundaries(client, name, expected):
    """R1-08. Input: nome di 1, 2, 100 e 101 caratteri. Atteso: 422, 201, 201, 422 (limiti 2 e 100 inclusi)."""
    r = client.post("/api/auth/register", json={**REG, "company_name": name})
    assert r.status_code == expected


@pytest.mark.parametrize("name", ["   ", "\t\n  ", " A ", ""])
def test_register_rejects_a_name_made_only_of_blanks(client, name):
    """R1-09. Input: nome di soli spazi, di spazi e tab, ' A ' (1 carattere utile), vuoto.
    Atteso: 422 (gli spazi ai bordi non contano nella lunghezza). Prima della correzione dava 201 con nome vuoto."""
    r = client.post("/api/auth/register", json={**REG, "company_name": name})
    assert r.status_code == 422


@pytest.mark.parametrize("missing", ["company_name", "email", "password"])
def test_register_missing_field_is_422(client, missing):
    """R1-06/07/08. Input: body senza uno dei tre campi (uno per volta). Atteso: 422."""
    body = {k: v for k, v in REG.items() if k != missing}
    assert client.post("/api/auth/register", json=body).status_code == 422


@pytest.mark.parametrize("raw", [b"{rotto", b"[]", b"null", b'"testo"'])
def test_register_malformed_body_is_422(client, raw):
    """R1-12. Input: JSON rotto, array, null, stringa. Atteso: 422."""
    r = client.post("/api/auth/register", content=raw, headers={"content-type": "application/json"})
    assert r.status_code == 422


def test_register_wrong_types_are_422(client):
    """R1-12. Input: nome numerico, password che è una lista. Atteso: 422 in entrambi i casi."""
    assert client.post("/api/auth/register", json={**REG, "company_name": 123}).status_code == 422
    assert client.post("/api/auth/register", json={**REG, "password": ["a"] * 8}).status_code == 422


def test_register_hostile_text_is_stored_as_plain_text(client):
    """R1-11. Input: nome 'Acme\\'; DROP TABLE companies;--'. Atteso: 201 e nome restituito identico;
    una seconda registrazione funziona (la tabella esiste ancora: le query sono parametrizzate)."""
    hostile = "Acme'; DROP TABLE companies;--"
    r = client.post("/api/auth/register", json={**REG, "company_name": hostile})
    assert r.status_code == 201 and r.json()["name"] == hostile
    other = client.post("/api/auth/register", json={**REG, "email": "altra@acme.it"})
    assert other.status_code == 201


# ================================== R2 - login ==================================
def test_login_returns_pair_and_me_works(client):
    """R2-01/09. Input: registrazione e login. Atteso: access e refresh token, expires_in 3600, nome
    azienda; con l'access token /auth/me risponde 200 con la stessa email."""
    pair = register_and_login(client)
    assert pair["expires_in"] == 3600 and pair["token_type"] == "bearer"
    assert pair["company"]["name"] == "Acme Srl"
    me = client.get("/api/auth/me", headers=auth(pair["access_token"]))
    assert me.status_code == 200 and me.json()["email"] == "hr@acme.it"


def test_login_email_is_case_insensitive(client):
    """R2-02. Input: login con 'HR@ACME.IT' per un'azienda registrata come 'hr@acme.it'. Atteso: 200."""
    client.post("/api/auth/register", json=REG)
    r = client.post("/api/auth/login", json={"email": "HR@ACME.IT", "password": "password123"})
    assert r.status_code == 200


def test_login_wrong_password(client):
    """R2-03. Input: password sbagliata. Atteso: 401 con intestazione 'WWW-Authenticate: Bearer'."""
    client.post("/api/auth/register", json=REG)
    r = client.post("/api/auth/login", json={"email": "hr@acme.it", "password": "sbagliata1"})
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


def test_login_unknown_email_and_wrong_password_look_identical(client):
    """R2-04. Input: login con email inesistente e login con password sbagliata.
    Atteso: stesso status e stesso identico corpo: chi prova non capisce quale dato è sbagliato."""
    client.post("/api/auth/register", json=REG)
    a = client.post("/api/auth/login", json={"email": "hr@acme.it", "password": "sbagliata1"})
    b = client.post("/api/auth/login", json={"email": "nessuno@x.it", "password": "password123"})
    assert (a.status_code, a.json()) == (b.status_code, b.json())


@pytest.mark.parametrize("bad", [
    {"email": "non-una-email", "password": "password123"},
    {"password": "password123"},
    {"email": "hr@acme.it"},
    {},
])
def test_login_invalid_input_is_422(client, bad):
    """R2-07. Input: email non valida, email mancante, password mancante, body vuoto. Atteso: 422."""
    assert client.post("/api/auth/login", json=bad).status_code == 422


def test_login_with_an_empty_password_is_401(client):
    """R2-03. Input: password vuota ''. Atteso: 401 (il login non impone una lunghezza: la verifica fallisce)."""
    client.post("/api/auth/register", json=REG)
    r = client.post("/api/auth/login", json={"email": "hr@acme.it", "password": ""})
    assert r.status_code == 401


def test_two_logins_give_two_working_sessions(client):
    """R2-06. Input: due login della stessa azienda. Atteso: due refresh token diversi, entrambi utilizzabili."""
    first = register_and_login(client)
    second = login_again(client)
    assert first["refresh_token"] != second["refresh_token"]
    assert refresh(client, first["refresh_token"]).status_code == 200
    assert refresh(client, second["refresh_token"]).status_code == 200


# ============================ R2 - area riservata (/me) ============================
def test_me_without_token_is_401(client):
    """R2-10. Input: GET /auth/me senza header. Atteso: 401 'Autenticazione richiesta'."""
    r = client.get("/api/auth/me")
    assert r.status_code == 401 and r.json()["detail"] == "Autenticazione richiesta"


def test_expired_access_token_is_401(client):
    """R2-10. Input: access token scaduto da 10 secondi. Atteso: 401 'Token scaduto' (l'app a questo punto chiama /refresh)."""
    pair = register_and_login(client)
    expired = make_provider(access_ttl=-10).issue_access_token(pair["company"]["id"])
    r = client.get("/api/auth/me", headers=auth(expired))
    assert r.status_code == 401 and r.json()["detail"] == "Token scaduto"


@pytest.mark.parametrize("kind", [
    "schema_basic", "spazzatura", "firma_alterata", "payload_alterato", "altro_segreto", "alg_none",
])
def test_me_is_denied_for_every_kind_of_bad_credential(client, kind):
    """R2-10. Input: 6 modi di presentarsi male su /auth/me: schema 'Basic' invece di 'Bearer', stringa
    spazzatura, firma alterata, payload alterato (sub cambiato), firmato con un altro segreto, 'alg: none'.
    Atteso: sempre 401 con 'WWW-Authenticate: Bearer'. (Senza header e scaduto: test a parte.)"""
    pair = register_and_login(client)
    good = pair["access_token"]
    headers = {
        "schema_basic": {"Authorization": f"Basic {good}"},
        "spazzatura": auth("abc.def.ghi"),
        "firma_alterata": auth(with_altered_signature(good)),
        "payload_alterato": auth(with_altered_payload(good, sub="altra-azienda")),
        "altro_segreto": auth(signed(access_payload(sub=pair["company"]["id"]), OTHER_SECRET)),
        "alg_none": auth(alg_none(access_payload(sub=pair["company"]["id"]))),
    }[kind]
    r = client.get("/api/auth/me", headers=headers)
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


def test_refresh_token_cannot_be_used_as_access(client):
    """R2-11. Input: il refresh token nell'header Authorization di /auth/me. Atteso: 401."""
    pair = register_and_login(client)
    r = client.get("/api/auth/me", headers=auth(pair["refresh_token"]))
    assert r.status_code == 401


def test_access_token_cannot_be_used_as_refresh(client):
    """R2-11. Input: l'access token nel body di /auth/refresh. Atteso: 401."""
    pair = register_and_login(client)
    assert refresh(client, pair["access_token"]).status_code == 401


def test_token_of_a_nonexistent_company_is_401(client):
    """R2-13. Input: access token con firma valida ma sub di un'azienda che non esiste.
    Atteso: 401 'Account inesistente'."""
    r = client.get("/api/auth/me", headers=auth(signed(access_payload(sub="azienda-mai-esistita"))))
    assert r.status_code == 401 and r.json()["detail"] == "Account inesistente"


@pytest.mark.parametrize("missing", ["sub", "exp", "iat"])
def test_me_with_signed_token_missing_a_claim_is_401(client, missing):
    """R2-12. Contesto: l'azienda esiste, quindi l'UNICO difetto è il claim mancante. Input: access token
    firmato bene ma senza sub, exp o iat. Atteso: 401 (mai 200 né 500). Senza exp il token non scadrebbe mai."""
    real_id = register_and_login(client)["company"]["id"]
    token = signed(access_payload(**{"sub": real_id, missing: None}))
    assert client.get("/api/auth/me", headers=auth(token)).status_code == 401


# =========================== R2 - refresh con rotazione ===========================
def test_refresh_rotates_tokens(client):
    """R2-15. Input: refresh con un token valido. Atteso: 200, nuovo refresh token diverso, e il nuovo
    access token apre /auth/me."""
    pair = register_and_login(client)
    r = refresh(client, pair["refresh_token"])
    assert r.status_code == 200
    new = r.json()
    assert new["refresh_token"] != pair["refresh_token"]
    assert client.get("/api/auth/me", headers=auth(new["access_token"])).status_code == 200


def test_reusing_old_refresh_token_revokes_everything(client):
    """R2-16. Input: dopo un refresh, si ripresenta il vecchio token. Atteso: 401, e anche il token
    nuovo (prima valido) ora dà 401: il riuso è trattato come un furto."""
    pair = register_and_login(client)
    new = refresh(client, pair["refresh_token"]).json()
    assert refresh(client, pair["refresh_token"]).status_code == 401
    assert refresh(client, new["refresh_token"]).status_code == 401


def test_theft_on_one_company_does_not_log_out_another(client):
    """R2-16. Contesto: due aziende con una sessione ciascuna. Input: riuso di un token vecchio dell'azienda A.
    Atteso: le sessioni di A cadono, quelle di B continuano a funzionare."""
    a = register_and_login(client)
    b = register_and_login(client, {"company_name": "Beta", "email": "b@beta.it", "password": "password123"})
    refresh(client, a["refresh_token"])
    assert refresh(client, a["refresh_token"]).status_code == 401
    assert refresh(client, b["refresh_token"]).status_code == 200


def test_garbage_refresh_token(client):
    """R2-17. Input: 'abc' come refresh token. Atteso: 401."""
    assert refresh(client, "abc").status_code == 401


def test_expired_refresh_token_is_401(client):
    """R2-17. Input: refresh token con firma valida ma scaduto da un minuto. Atteso: 401."""
    token = signed(refresh_payload(now=1_700_000_000, exp=1_700_000_060))
    assert refresh(client, token).status_code == 401


def test_refresh_with_signed_token_missing_jti_is_401(client):
    """R2-12. Input: refresh token firmato bene ma senza jti. Atteso: 401 (prima dava 500)."""
    token = signed(refresh_payload(jti=None))
    assert refresh(client, token).status_code == 401


def test_refresh_with_an_unknown_jti_is_401(client):
    """R2-17. Input: refresh token con firma valida e jti mai emesso. Atteso: 401."""
    token = make_provider().issue_refresh_token("azienda-qualsiasi").token
    assert refresh(client, token).status_code == 401


# ================================== R3 - logout ==================================
def test_logout_revokes_refresh_token(client):
    """R3-01/02. Input: logout con il refresh token, poi refresh con lo stesso. Atteso: 204, poi 401."""
    pair = register_and_login(client)
    assert logout(client, pair["refresh_token"]).status_code == 204
    assert refresh(client, pair["refresh_token"]).status_code == 401


def test_logout_twice_is_204_both_times(client):
    """R3-03. Input: lo stesso logout due volte. Atteso: 204 entrambe (idempotente), nessun errore."""
    pair = register_and_login(client)
    assert logout(client, pair["refresh_token"]).status_code == 204
    assert logout(client, pair["refresh_token"]).status_code == 204


def test_second_logout_does_not_end_the_other_sessions(client):
    """R3-03. Contesto: due sessioni. Input: logout della prima, ripetuto. Atteso: la seconda sessione fa ancora refresh."""
    first = register_and_login(client)
    second = login_again(client)
    logout(client, first["refresh_token"])
    logout(client, first["refresh_token"])
    assert refresh(client, second["refresh_token"]).status_code == 200


@pytest.mark.parametrize("kind", ["spazzatura", "access_token", "scaduto", "jti_sconosciuto", "senza_jti"])
def test_logout_with_an_invalid_token_is_204_and_changes_nothing(client, kind):
    """R3-04/05. Input: spazzatura, access token, refresh scaduto, refresh con jti mai emesso, refresh senza jti.
    Atteso: 204 (non si rivela nulla) e la sessione vera resta valida."""
    pair = register_and_login(client)
    token = {
        "spazzatura": "abc",
        "access_token": pair["access_token"],
        "scaduto": signed(refresh_payload(now=1_700_000_000, exp=1_700_000_060)),
        "jti_sconosciuto": make_provider().issue_refresh_token("un-altro-id").token,
        "senza_jti": signed(refresh_payload(jti=None)),
    }[kind]
    assert logout(client, token).status_code == 204
    assert refresh(client, pair["refresh_token"]).status_code == 200


def test_logout_closes_only_that_session(client):
    """R3-06. Contesto: due sessioni della stessa azienda. Input: logout della prima.
    Atteso: la prima non fa più refresh (401), la seconda sì (200)."""
    first = register_and_login(client)
    second = login_again(client)
    assert logout(client, first["refresh_token"]).status_code == 204
    # Prima la seconda sessione: provare il refresh della prima (revocata) scatenerebbe la revoca di massa R3-10.
    assert refresh(client, second["refresh_token"]).status_code == 200
    assert refresh(client, first["refresh_token"]).status_code == 401


def test_access_token_still_works_after_logout(client):
    """R3-07 (limite documentato dei JWT). Input: /auth/me con l'access token dopo il logout.
    Atteso: 200 fino alla scadenza naturale (massimo 1 ora): l'access token non si può revocare."""
    pair = register_and_login(client)
    logout(client, pair["refresh_token"])
    assert client.get("/api/auth/me", headers=auth(pair["access_token"])).status_code == 200


@pytest.mark.parametrize("bad", [{}, {"refresh_token": 123}, {"refresh_token": None}])
def test_logout_invalid_body_is_422(client, bad):
    """R3-08. Input: body vuoto, refresh_token numerico, refresh_token nullo. Atteso: 422."""
    assert client.post("/api/auth/logout", json=bad).status_code == 422


def test_logout_does_not_need_the_authorization_header(client):
    """R3-09. Contesto: nessun header Authorization (access token scaduto o perso).
    Input: logout con il solo refresh token nel body. Atteso: 204 (chi ha il refresh può sempre uscire)."""
    pair = register_and_login(client)
    r = client.post("/api/auth/logout", json={"refresh_token": pair["refresh_token"]})
    assert r.status_code == 204 and "authorization" not in client.headers


def test_refresh_with_a_logged_out_token_revokes_all_sessions(client):
    """R3-10 (decisione documentata). Contesto: due sessioni; la prima ha fatto logout.
    Input: un client vecchio prova un refresh con il token della prima.
    Atteso OGGI: 401 e anche la seconda sessione cade (un token revocato che ricompare vale come furto).
    Se si distinguerà il motivo della revoca, questo test va riscritto."""
    first = register_and_login(client)
    second = login_again(client)
    logout(client, first["refresh_token"])
    assert refresh(client, first["refresh_token"]).status_code == 401
    assert refresh(client, second["refresh_token"]).status_code == 401


# ---------------------------------------------------------------- S2: la guardia dipende solo dalla porta
def test_guard_uses_only_the_access_token_validator_port(client):
    """S2-04. Contesto: un'azienda registrata. Input: GET /auth/me con un 'token' qualsiasi (non è un JWT), ma
    con il validatore sostituito da un finto che dichiara quell'azienda come identità autenticata.
    Atteso: 200 con quell'azienda; il finto ha visto il token. Prova che la guardia non legge JWT né segreti:
    parla solo con la porta AccessTokenValidator (quindi un adapter OIDC la sostituirà senza toccarla)."""
    from app.main import app
    from app.modules.auth.deps import get_access_token_validator
    pair = register_and_login(client)
    identity = AuthenticatedIdentity("local", pair["company"]["id"], (), FakeClock().now())
    fake = FakeAccessTokenValidator(identity)
    app.dependency_overrides[get_access_token_validator] = lambda: fake
    try:
        r = client.get("/api/auth/me", headers=auth("token-che-non-e-un-jwt"))
    finally:
        app.dependency_overrides.pop(get_access_token_validator, None)
    assert r.status_code == 200 and r.json()["email"] == REG["email"].lower()
    assert fake.seen == ["token-che-non-e-un-jwt"]


@pytest.mark.parametrize("error,detail", [(ExpiredToken("x"), "Token scaduto"), (InvalidToken("x"), "Token non valido")])
def test_guard_translates_validator_errors_to_401(client, error, detail):
    """S2-05. Input: un validatore finto che solleva ExpiredToken o InvalidToken. Atteso: 401 con il
    messaggio giusto e WWW-Authenticate: Bearer. La traduzione errore -> HTTP sta nella guardia, uguale
    per qualunque provider."""
    from app.main import app
    from app.modules.auth.deps import get_access_token_validator
    app.dependency_overrides[get_access_token_validator] = lambda: FakeAccessTokenValidator(error=error)
    try:
        r = client.get("/api/auth/me", headers=auth("qualsiasi"))
    finally:
        app.dependency_overrides.pop(get_access_token_validator, None)
    assert r.status_code == 401 and r.json()["detail"] == detail
    assert r.headers["www-authenticate"] == "Bearer"


def test_guard_rejects_an_identity_of_another_issuer(client):
    """S2-06. Input: il validatore dichiara un'identità con issuer 'altro-provider' ma subject uguale all'id
    di un'azienda vera. Atteso: 401. In modalità locale una persona di un altro provider non può
    spacciarsi per un'azienda nostra solo perché l'identificativo coincide: `issuer` fa parte dell'identità."""
    from app.main import app
    from app.modules.auth.deps import get_access_token_validator
    pair = register_and_login(client)
    identity = AuthenticatedIdentity("altro-provider", pair["company"]["id"], (), FakeClock().now())
    app.dependency_overrides[get_access_token_validator] = lambda: FakeAccessTokenValidator(identity)
    try:
        r = client.get("/api/auth/me", headers=auth("qualsiasi"))
    finally:
        app.dependency_overrides.pop(get_access_token_validator, None)
    assert r.status_code == 401
