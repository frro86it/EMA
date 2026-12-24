"""Politica unica di paginazione (limit/offset) condivisa dagli elenchi pubblici e privati.

Che cosa prova: i valori della politica (default 50, massimo 100, offset da 0 a 10_000) e che le due query HTTP li
applichino. Il tetto dell'offset evita valori patologici (es. 10**30, che il driver SQL non sa gestire) ma NON sostituisce
il rate limiting (Fase F): chi chiede molte pagine valide continua a poterlo fare.
Livello: U/A. Correzione C2. Come eseguirlo:  pytest tests/test_pagination.py -v
"""
import pytest
from fastapi import FastAPI, Query
from fastapi.testclient import TestClient

from app.core.pagination import DEFAULT_PAGE_SIZE, MAX_OFFSET, MAX_PAGE_SIZE, limit_query, offset_query


def test_policy_values_are_the_documented_ones():
    """PAG-01. Atteso: default 50, massimo 100, offset massimo 10_000 (cento pagine piene)."""
    assert (DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, MAX_OFFSET) == (50, 100, 10_000)


@pytest.fixture()
def client():
    app = FastAPI()

    @app.get("/x")
    def x(limit: int = limit_query(), offset: int = offset_query()):
        return {"limit": limit, "offset": offset}

    return TestClient(app)


def test_defaults_and_valid_values_including_the_boundaries(client):
    """PAG-02. Input: nessun parametro; limit 1 e 100; offset 0 e 10_000 (valori limite inclusi). Atteso: 200 con i valori."""
    assert client.get("/x").json() == {"limit": 50, "offset": 0}
    assert client.get("/x?limit=1&offset=0").json() == {"limit": 1, "offset": 0}
    assert client.get("/x?limit=100&offset=10000").json() == {"limit": 100, "offset": 10000}


@pytest.mark.parametrize("query", [
    "limit=0", "limit=101", "limit=-1", "limit=abc", "limit=1.5", "limit=",
    "offset=-1", "offset=10001", "offset=x", "offset=1.5",
    f"offset={2**63}", f"offset={2**63 - 1}0", "offset=" + "9" * 30, "offset=-" + "9" * 30,
])
def test_values_outside_the_policy_are_422(client, query):
    """PAG-03. Input: valori fuori politica: sotto il minimo, sopra il massimo (anche di UN solo punto), non numerici,
    decimali, interi enormi oltre i 64 bit. Atteso: sempre 422, mai 500."""
    assert client.get(f"/x?{query}").status_code == 422
