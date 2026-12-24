"""Test HTTP della guardia pubblica `require_company` con token VERI, SQL vero (DB in memoria) e una "app
consumatrice" fittizia che vive SOLO in tests/: simula il router di un altro modulo (jobs, applications).

Che cosa prova: ciò che un modulo consumatore ottiene davvero quando protegge una rotta con `require_company`:
401 (con le stesse risposte di /auth/me) per ogni credenziale sbagliata, e il solo `company_id` corretto per
una credenziale valida. Il codice della rotta non viene MAI eseguito se l'autenticazione fallisce.
Non prova l'autorizzazione sulle risorse: quella spetta ai moduli che le possiedono (e ai loro test).
Livello: API (guardia). Scenari: GRH-01..10. Decisione: ADR 0006.
Come eseguirlo:  pytest tests/test_auth_guards_http.py -v
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.db import get_session
from app.modules.auth.deps import get_access_token_validator
from app.modules.auth.guards import require_company
from app.modules.auth.ports import LOCAL_ISSUER, AuthenticatedIdentity
from app.modules.auth.public import AuthenticatedCompany
from app.modules.auth.router import router as auth_router
from tests.fakes import FakeAccessTokenValidator
from tests.helpers import (
    OTHER_SECRET, access_payload, alg_none, make_provider, signed, with_altered_payload, with_altered_signature,
)

PROBE = "/api/consumer/probe"
REG = {"company_name": "Acme Srl", "email": "hr@acme.it", "password": "password123"}
BETA = {"company_name": "Beta Spa", "email": "info@beta.it", "password": "password123"}


@pytest.fixture()
def consumer(memory_engine):
    """App consumatrice di prova: espone le rotte di auth (per registrare e fare login) e UNA rotta protetta
    da require_company, come farà un altro modulo. `calls` registra quando il codice della rotta viene eseguito."""
    calls: list[str] = []
    probe = FastAPI()
    probe.include_router(auth_router, prefix="/api")

    @probe.get(PROBE)
    def probe_route(company: AuthenticatedCompany = Depends(require_company)):
        calls.append(company.company_id)
        return {"company_id": company.company_id}

    def override_session():
        with Session(memory_engine) as s:
            yield s

    probe.dependency_overrides[get_session] = override_session
    with TestClient(probe, raise_server_exceptions=False) as client:
        yield SimpleNamespace(client=client, calls=calls, app=probe)


def register_and_login(client, reg=REG) -> dict:
    assert client.post("/api/auth/register", json=reg).status_code == 201
    r = client.post("/api/auth/login", json={"email": reg["email"], "password": reg["password"]})
    assert r.status_code == 200
    return r.json()


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_without_token_is_401_and_the_route_does_not_run(consumer):
    """GRH-01. Input: rotta protetta senza header Authorization. Atteso: 401 'Autenticazione richiesta' con
    'WWW-Authenticate: Bearer', e il codice della rotta NON eseguito (nessuna operazione senza autenticazione)."""
    r = consumer.client.get(PROBE)
    assert r.status_code == 401 and r.json()["detail"] == "Autenticazione richiesta"
    assert r.headers["www-authenticate"] == "Bearer"
    assert consumer.calls == []


def test_valid_token_gives_only_the_authenticated_company_id(consumer):
    """GRH-02. Contesto: azienda registrata. Input: access token valido. Atteso: 200 e il corpo contiene SOLO il
    company_id uguale all'id dell'azienda (lo stesso che /auth/me riconosce). Nessuna email, nome o hash."""
    pair = register_and_login(consumer.client)
    r = consumer.client.get(PROBE, headers=bearer(pair["access_token"]))
    assert r.status_code == 200
    assert r.json() == {"company_id": pair["company"]["id"]}
    me = consumer.client.get("/api/auth/me", headers=bearer(pair["access_token"]))
    assert me.status_code == 200 and me.json()["id"] == r.json()["company_id"]
    assert consumer.calls == [pair["company"]["id"]]


BAD_CREDENTIALS = ["schema_basic", "spazzatura", "firma_alterata", "payload_alterato", "altro_segreto", "alg_none",
                   "senza_header"]


def bad_headers(kind: str, pair: dict) -> dict:
    good, company_id = pair["access_token"], pair["company"]["id"]
    return {
        "schema_basic": {"Authorization": f"Basic {good}"},
        "spazzatura": bearer("abc.def.ghi"),
        "firma_alterata": bearer(with_altered_signature(good)),
        "payload_alterato": bearer(with_altered_payload(good, sub="altra-azienda")),
        "altro_segreto": bearer(signed(access_payload(sub=company_id), OTHER_SECRET)),
        "alg_none": bearer(alg_none(access_payload(sub=company_id))),
        "senza_header": {},
    }[kind]


@pytest.mark.parametrize("kind", BAD_CREDENTIALS)
def test_every_bad_credential_is_401_identical_to_auth_me(consumer, kind):
    """GRH-03. Input: 7 modi di presentarsi male (schema Basic, spazzatura, firma alterata, payload alterato,
    firmato con un altro segreto, 'alg: none', nessun header) sulla rotta protetta E su /auth/me.
    Atteso: stesso status 401, stesso messaggio e stessa intestazione WWW-Authenticate su entrambe, e la rotta
    del modulo consumatore mai eseguita. Prova che la guardia non ha una propria (più debole) logica."""
    pair = register_and_login(consumer.client)
    headers = bad_headers(kind, pair)
    guarded = consumer.client.get(PROBE, headers=headers)
    me = consumer.client.get("/api/auth/me", headers=headers)
    assert guarded.status_code == 401
    assert (guarded.status_code, guarded.json(), guarded.headers["www-authenticate"]) == (
        me.status_code, me.json(), me.headers["www-authenticate"])
    assert consumer.calls == []


def test_expired_access_token_is_401(consumer):
    """GRH-04. Input: access token con firma valida ma scaduto da 10 secondi. Atteso: 401 'Token scaduto'
    (l'app a questo punto chiama /auth/refresh); la rotta non viene eseguita."""
    company_id = register_and_login(consumer.client)["company"]["id"]
    expired = make_provider(access_ttl=-10).issue_access_token(company_id)
    r = consumer.client.get(PROBE, headers=bearer(expired))
    assert r.status_code == 401 and r.json()["detail"] == "Token scaduto"
    assert consumer.calls == []


def test_refresh_token_cannot_open_a_guarded_route(consumer):
    """GRH-05. Input: il refresh token al posto dell'access token. Atteso: 401. Un refresh token, che vive
    7 giorni, non deve mai aprire le rotte riservate."""
    pair = register_and_login(consumer.client)
    r = consumer.client.get(PROBE, headers=bearer(pair["refresh_token"]))
    assert r.status_code == 401 and consumer.calls == []


def test_token_of_a_nonexistent_company_is_401(consumer):
    """GRH-06. Input: access token con firma valida ma sub di un'azienda mai esistita. Atteso: 401
    'Account inesistente'. Una firma corretta non basta: l'azienda deve esistere."""
    r = consumer.client.get(PROBE, headers=bearer(signed(access_payload(sub="azienda-mai-esistita"))))
    assert r.status_code == 401 and r.json()["detail"] == "Account inesistente"
    assert consumer.calls == []


@pytest.mark.parametrize("missing", ["sub", "exp", "iat"])
def test_signed_token_missing_a_claim_is_401(consumer, missing):
    """GRH-07. Contesto: l'azienda esiste, quindi l'UNICO difetto è il claim mancante. Input: token firmato
    bene ma senza sub, exp o iat. Atteso: 401 (mai 200 né 500). Senza exp il token non scadrebbe mai."""
    company_id = register_and_login(consumer.client)["company"]["id"]
    token = signed(access_payload(**{"sub": company_id, missing: None}))
    assert consumer.client.get(PROBE, headers=bearer(token)).status_code == 401
    assert consumer.calls == []


def test_guard_depends_only_on_the_validator_port_and_requires_the_local_issuer(consumer):
    """GRH-08. Contesto: azienda registrata. Input: un validatore FINTO al posto di quello JWT.
    (a) identità con issuer di un altro provider -> 401 anche se il subject coincide con un'azienda vera
    (in modalità locale contano solo le identità locali); (b) identità con issuer locale e subject
    dell'azienda -> 200. Prova che la guardia dipende solo dalla porta AccessTokenValidator e che l'issuer
    non è ignorato.
    LIMITE DI QUESTA PROVA (precisazione della revisione): l'issuer qui viene dal validatore FINTO, quindi il test
    verifica il comportamento della GUARDIA rispetto alla porta; NON verifica l'issuer contenuto in un JWT vero. Il
    provider locale assegna sempre LOCAL_ISSUER all'identità normalizzata (vedi test_ports_contract.py e
    test_security.py per l'adapter JWT). Non c'è OIDC né Entra in EMA."""
    company_id = register_and_login(consumer.client)["company"]["id"]
    in_an_hour = datetime.now(timezone.utc) + timedelta(hours=1)
    other = AuthenticatedIdentity(issuer="https://tenant.example/v2.0", subject=company_id, scopes=(), expires_at=in_an_hour)
    local = AuthenticatedIdentity(issuer=LOCAL_ISSUER, subject=company_id, scopes=(), expires_at=in_an_hour)

    consumer.app.dependency_overrides[get_access_token_validator] = lambda: FakeAccessTokenValidator(identity=other)
    assert consumer.client.get(PROBE, headers=bearer("qualsiasi")).status_code == 401
    assert consumer.calls == []

    consumer.app.dependency_overrides[get_access_token_validator] = lambda: FakeAccessTokenValidator(identity=local)
    r = consumer.client.get(PROBE, headers=bearer("qualsiasi"))
    assert r.status_code == 200 and r.json() == {"company_id": company_id}


def test_each_company_gets_its_own_id_never_another(consumer):
    """GRH-09. Contesto: due aziende registrate, ciascuna con il proprio token. Input: due richieste alternate.
    Atteso: ogni richiesta riceve il company_id della propria azienda. La guardia non mescola le identità."""
    a = register_and_login(consumer.client, REG)
    b = register_and_login(consumer.client, BETA)
    assert a["company"]["id"] != b["company"]["id"]
    for pair in (a, b, a, b):
        r = consumer.client.get(PROBE, headers=bearer(pair["access_token"]))
        assert r.json() == {"company_id": pair["company"]["id"]}


def test_accepted_limit_access_token_stays_valid_until_expiry_after_logout(consumer):
    """GRH-10. LIMITE ACCETTATO (come R3-07, ARCHITECTURE.md). Contesto: login, poi logout (revoca il refresh
    token). Input: lo stesso access token sulla rotta protetta. Atteso: 200 fino alla scadenza (max 1 h).
    Il test fissa il limite: se un giorno l'access token diventasse revocabile, qui lo si vedrebbe.
    Lo scenario S3 della traccia ('l'area riservata non è più accessibile dopo il logout') è garantito dal
    client, che cancella i token: va ricordato nella documentazione di consegna."""
    pair = register_and_login(consumer.client)
    assert consumer.client.post("/api/auth/logout", json={"refresh_token": pair["refresh_token"]}).status_code == 204
    assert consumer.client.get(PROBE, headers=bearer(pair["access_token"])).status_code == 200
    # ...ma il refresh token revocato non permette più di rinnovare la sessione:
    assert consumer.client.post("/api/auth/refresh", json={"refresh_token": pair["refresh_token"]}).status_code == 401
