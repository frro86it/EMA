"""Test della GUARDIA HTTP PUBBLICA di auth (app/modules/auth/guards.py): `require_company`.

Che cosa prova: che la guardia (1) RIUSA `get_current_company` senza duplicarne la logica, (2) restituisce
solo il DTO pubblico minimo `AuthenticatedCompany` e non le entità private, (3) lascia passare gli errori 401
dell'autenticazione, (4) prende il company_id SOLO dal contesto autenticato, mai dal client.
La sostituzione di `get_current_company` avviene con `dependency_overrides` su una app di prova creata qui:
FastAPI risolve le dipendenze per identità di funzione al momento della definizione della rotta, quindi un
monkeypatch del modulo dopo la definizione non avrebbe effetto e non si usa. Il comportamento con token VERI
(firma, scadenza, azienda inesistente...) è in test_auth_guards_http.py.
Livello: router/guardia. Scenari: GRD-01..05. Decisione: ADR 0006 (autenticazione != autorizzazione).
Come eseguirlo:  pytest tests/test_auth_guards.py -v
"""
from types import SimpleNamespace

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.dependencies.utils import get_dependant
from fastapi.testclient import TestClient

from app.modules.auth.deps import get_current_company
from app.modules.auth.guards import require_company
from app.modules.auth.public import AuthenticatedCompany


def make_probe_app() -> FastAPI:
    """App di prova, SOLO nei test: una rotta protetta da `require_company`, come farà il router di un altro
    modulo. Restituisce quello che la guardia ha fornito, così il test vede esattamente cosa riceve il modulo."""
    probe = FastAPI()

    @probe.get("/probe")
    def probe_route(company: AuthenticatedCompany = Depends(require_company)):
        return {"received_type": type(company).__name__, "company_id": company.company_id}

    return probe


def stand_in_company(company_id: str = "c-42") -> SimpleNamespace:
    """Una "azienda" con dati sensibili riconoscibili: se la guardia li lasciasse passare, i test li vedrebbero."""
    return SimpleNamespace(id=company_id, email="segreto@example.com", password_hash="HASH-SEGRETO", name="Acme")


def test_require_company_builds_the_public_dto_from_get_current_company():
    """GRD-01. Input: chiamata diretta di require_company con l'azienda che get_current_company avrebbe
    restituito (con email e password_hash). Atteso: un AuthenticatedCompany con il solo company_id uguale
    all'id dell'azienda. Prova la proiezione minima: i dati sensibili non attraversano il confine tra moduli."""
    result = require_company(company=stand_in_company("c-42"))
    assert result == AuthenticatedCompany(company_id="c-42")
    assert type(result) is AuthenticatedCompany


def test_require_company_reuses_get_current_company_without_duplicating_it():
    """GRD-02. Atteso: la UNICA dipendenza di require_company è get_current_company (la stessa funzione usata da
    /auth/me), e sostituirla cambia ciò che la guardia restituisce. Quindi la logica di autenticazione
    (token, scadenza, issuer, azienda esistente) è scritta una volta sola. Prova strutturale + prova
    comportamentale con dependency_overrides sulla app di prova."""
    dependant = get_dependant(path="/probe", call=require_company)
    assert [d.call for d in dependant.dependencies] == [get_current_company]

    probe = make_probe_app()
    probe.dependency_overrides[get_current_company] = lambda: stand_in_company("c-from-override")
    response = TestClient(probe).get("/probe")
    assert response.status_code == 200
    assert response.json() == {"received_type": "AuthenticatedCompany", "company_id": "c-from-override"}


def test_response_through_the_guard_leaks_no_private_company_data():
    """GRD-03. Input: azienda con email e password_hash. Atteso: ciò che il modulo consumatore riceve (e quindi
    può restituire al client per errore) non contiene né l'email, né l'hash, né il nome: solo il company_id."""
    probe = make_probe_app()
    probe.dependency_overrides[get_current_company] = lambda: stand_in_company()
    body = TestClient(probe).get("/probe").text
    for secret in ("segreto@example.com", "HASH-SEGRETO", "Acme", "password_hash"):
        assert secret not in body


def test_authentication_errors_pass_through_the_guard_unchanged():
    """GRD-04. Input: get_current_company che rifiuta la richiesta con 401 e WWW-Authenticate. Atteso: la
    rotta protetta risponde 401 con la stessa intestazione e il codice della rotta NON viene eseguito.
    La guardia non trasforma né nasconde gli errori di autenticazione."""
    def reject():
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token non valido", headers={"WWW-Authenticate": "Bearer"})

    probe = make_probe_app()
    probe.dependency_overrides[get_current_company] = reject
    response = TestClient(probe).get("/probe")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {"detail": "Token non valido"}


def test_company_id_comes_only_from_the_authenticated_context_not_from_the_client():
    """GRD-05. Input: un client malevolo che prova a imporre un'altra azienda con query string, intestazione
    e cookie (company_id=evil, X-Company-Id: evil). Atteso: il modulo riceve comunque il company_id
    dell'azienda autenticata. L'identità aziendale non è mai un parametro scelto dal client."""
    probe = make_probe_app()
    probe.dependency_overrides[get_current_company] = lambda: stand_in_company("c-authenticated")
    client = TestClient(probe)
    client.cookies.set("company_id", "evil")   # il cookie si imposta sul client (per richiesta è deprecato)
    response = client.get("/probe", params={"company_id": "evil"}, headers={"X-Company-Id": "evil"})
    assert response.json()["company_id"] == "c-authenticated"
