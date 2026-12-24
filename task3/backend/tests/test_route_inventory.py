"""INVENTARIO DELLE ROTTE: ogni endpoint dell'app è elencato e classificato come pubblico o riservato.

Perché esiste: lo scanner di architettura vede gli import, NON vede se una rotta è davvero protetta. Questo test
colma il vuoto. (1) L'elenco delle rotte deve coincidere ESATTAMENTE con quello atteso: una rotta nuova non classificata
fa fallire il test, così nessun endpoint nasce 'per sbaglio' pubblico. (2) Una rotta è riservata se e solo se lo schema
OpenAPI (API pubblica di FastAPI, stabile tra le versioni) le attribuisce un requisito di sicurezza, che nasce dalla
dipendenza dalla guardia di autenticazione. (3) Ogni rotta riservata, chiamata senza token o con un token spazzatura,
risponde 401 (verifica a runtime, la più forte). (4) Nessuna rotta è nascosta dallo schema (`include_in_schema=False`),
altrimenti sfuggirebbe a questo inventario.
Perché OpenAPI e non `app.routes`: dalla versione 0.164 FastAPI racchiude i router inclusi in oggetti interni; leggerli
significherebbe dipendere da dettagli privati. Limite: una rotta che il framework non esporta nello schema si scopre solo
col controllo (4).
Limiti: né OpenAPI né lo scanner AST sono una garanzia assoluta contro rotte nascoste, dinamiche o duplicate
(es. una rotta aggiunta a runtime con `app.add_api_route` dopo l'avvio, o una `Mount`/sub-applicazione: INV-02 copre solo
l'ultimo caso a primo livello). Questo test controlla l'AUTENTICAZIONE (chi sei), non l'AUTORIZZAZIONE sulle singole
risorse (che cosa puoi vedere): quella ha test propri per ogni modulo (es. isolamento tra aziende).
Livello: sicurezza/architettura. Scenari: INV-01..07. Come eseguirlo:  pytest tests/test_route_inventory.py -v
"""
import ast
from pathlib import Path

import pytest
from fastapi.routing import APIRoute

from app.main import app

# (metodo, percorso) -> riservata?  True = serve un access token valido
EXPECTED = {
    ("GET", "/api/health"): False,
    ("POST", "/api/auth/register"): False,
    ("POST", "/api/auth/login"): False,
    ("POST", "/api/auth/refresh"): False,      # usa il refresh token nel body, non un Bearer
    ("POST", "/api/auth/logout"): False,       # idem; è idempotente
    ("GET", "/api/auth/me"): True,
    ("POST", "/api/jobs"): True,
    ("GET", "/api/jobs"): False,               # bacheca pubblica (R5)
    ("GET", "/api/jobs/mine"): True,
    ("GET", "/api/jobs/{job_id}"): False,      # dettaglio pubblico (R5)
    ("POST", "/api/jobs/{job_id}/applications"): False,                # il candidato non ha account (R6); limiti di dimensione e formato
    ("GET", "/api/company/jobs/{job_id}/applications"): True,          # candidature ricevute (R7)
    ("GET", "/api/company/applications/{application_id}"): True,       # dettaglio di una candidatura (R7)
    ("GET", "/api/company/applications/{application_id}/cv"): True,    # download autenticato del curriculum (R7)
}
FRAMEWORK_ROUTES = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}   # documentazione generata da FastAPI
APP_DIR = Path(__file__).resolve().parent.parent / "app"
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}


def operations() -> dict[tuple[str, str], dict]:
    """(METODO, percorso) -> operazione OpenAPI, per tutte le rotte esposte dallo schema."""
    schema = app.openapi()
    return {(method.upper(), path): operation
            for path, item in schema["paths"].items()
            for method, operation in item.items() if method in HTTP_METHODS}


def test_the_set_of_routes_is_exactly_the_expected_one():
    """INV-01. Atteso: le rotte dell'app sono esattamente quelle dell'inventario. Una rotta nuova (o sparita) fa fallire
    il test finché non la si classifica qui: è il punto in cui si decide, di proposito, se è pubblica o riservata."""
    assert set(operations()) == set(EXPECTED)


def test_only_documentation_routes_exist_besides_the_api_routes():
    """INV-02. Atteso: le rotte di primo livello che non sono endpoint API sono solo quelle della documentazione generata da
    FastAPI. Un Mount (file statici, applicazioni montate) o una rotta Starlette semplice farebbe fallire il test."""
    top_level = {r.path for r in app.routes if hasattr(r, "path") and not isinstance(r, APIRoute)}
    assert top_level == FRAMEWORK_ROUTES


@pytest.mark.parametrize("key,protected", sorted(EXPECTED.items()), ids=[f"{m} {p}" for (m, p) in sorted(EXPECTED)])
def test_protection_matches_the_inventory(key, protected):
    """INV-03. Input: ogni rotta. Atteso: lo schema OpenAPI dichiara un requisito di sicurezza (Bearer) se e solo se la rotta è
    classificata come riservata. Il requisito deriva dalla dipendenza dalla guardia: una rotta riservata senza guardia, o
    una pubblica che ne dipende, fa fallire il test."""
    assert ("security" in operations()[key]) is protected


@pytest.mark.parametrize("key", sorted(k for k, protected in EXPECTED.items() if protected),
                         ids=lambda k: f"{k[0]} {k[1]}")
def test_every_protected_route_answers_401_without_a_token(client, key):
    """INV-04. Input: ogni rotta riservata chiamata senza Authorization (con un body valido dove serve). Atteso: 401 e
    l'intestazione WWW-Authenticate: Bearer."""
    method, path = key
    body = {"title": "t", "description": "d"} if path == "/api/jobs" else None
    response = client.request(method, path, json=body)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


PROTECTED = sorted(k for k, protected in EXPECTED.items() if protected)


def _call(client, key, headers):
    """Chiama la rotta con un body valido dove serve (così un 401 non può essere scambiato con un 422)."""
    method, path = key
    body = {"title": "t", "description": "d"} if path == "/api/jobs" else None
    return client.request(method, path, json=body, headers=headers)


def _register_and_login(client) -> dict:
    """Azienda fittizia: registrazione + login. Restituisce la coppia di token VERI emessi dal backend."""
    client.post("/api/auth/register", json={"company_name": "Acme Srl", "email": "hr@acme.it", "password": "password123"})
    return client.post("/api/auth/login", json={"email": "hr@acme.it", "password": "password123"}).json()


@pytest.mark.parametrize("key", PROTECTED, ids=lambda k: f"{k[0]} {k[1]}")
def test_every_protected_route_rejects_garbage_and_malformed_credentials(client, key):
    """INV-05a. Input: ogni rotta riservata con un Bearer spazzatura, con uno schema diverso da Bearer e con un token
    reale ma alterato. Atteso: sempre 401 (nessuna rotta riservata si accontenta di un qualunque header)."""
    good = _register_and_login(client)["access_token"]
    for headers in ({"Authorization": "Bearer spazzatura"}, {"Authorization": "Basic abc"},
                    {"Authorization": f"Bearer {good[:-4]}AAAA"}):
        assert _call(client, key, headers).status_code == 401, headers


@pytest.mark.parametrize("key", PROTECTED, ids=lambda k: f"{k[0]} {k[1]}")
def test_every_protected_route_rejects_a_real_refresh_token_used_as_access_token(client, key):
    """INV-05b (C3). Input: ogni rotta riservata chiamata con il REFRESH token vero emesso dal login (firmato col segreto
    giusto, quindi valido come JWT) usato come se fosse un access token. Atteso: 401. Prova che la distinzione tra i due tipi
    di token vale su OGNI rotta riservata, non solo su una. Controprova: lo stesso client con l'access token vero NON dà 401."""
    pair = _register_and_login(client)
    assert _call(client, key, {"Authorization": f"Bearer {pair['refresh_token']}"}).status_code == 401
    assert _call(client, key, {"Authorization": f"Bearer {pair['access_token']}"}).status_code != 401


@pytest.mark.parametrize("key", PROTECTED, ids=lambda k: f"{k[0]} {k[1]}")
def test_every_protected_route_rejects_an_expired_access_token(client, clock, key):
    """INV-05c (C3). Input: ogni rotta riservata con un access token vero ma scaduto (l'orologio controllato avanza oltre la
    durata di 1 ora). Atteso: 401; prima della scadenza lo stesso token era accettato (controprova)."""
    pair = _register_and_login(client)
    headers = {"Authorization": f"Bearer {pair['access_token']}"}
    assert _call(client, key, headers).status_code != 401
    clock.advance(hours=2)
    assert _call(client, key, headers).status_code == 401


def test_mine_is_declared_before_the_detail_route():
    """INV-06. Atteso: '/api/jobs/mine' compare PRIMA di '/api/jobs/{job_id}' nell'ordine delle rotte (altrimenti 'mine' verrebbe
    letto come un id). Il test a runtime JAP-04 prova lo stesso fatto dal lato del comportamento."""
    paths = list(app.openapi()["paths"])
    assert paths.index("/api/jobs/mine") < paths.index("/api/jobs/{job_id}")


def test_no_route_is_hidden_from_the_schema():
    """INV-07. Input: il codice sorgente di app/. Atteso: nessun uso di `include_in_schema=False`. Una rotta nascosta dallo
    schema non comparirebbe in INV-01 e potrebbe essere pubblica senza che nessun test lo noti. (Controllo statico, di
    proporzione: non vede rotte aggiunte dinamicamente a runtime.)"""
    offenders = []
    for file in APP_DIR.rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text())):
            if isinstance(node, ast.keyword) and node.arg == "include_in_schema":
                offenders.append(f"{file.relative_to(APP_DIR)}:{node.value.lineno}")
    assert offenders == []
