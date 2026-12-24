"""Test di RIPRODUCIBILITÀ: ogni dipendenza in requirements.txt ha una versione esatta.

Che cosa prova: che `pip install -r requirements.txt` dia a tutti (e domani a Docker e ad Azure) le stesse
versioni con cui i test passano. Una riga come `fastapi` o `fastapi>=0.100` installerebbe versioni diverse
a seconda del giorno. Il test non usa la rete.
Livello: config. Scenario: DEP-01..02.
Come eseguirlo:  pytest tests/test_requirements.py -v
"""
import re
from pathlib import Path

import pytest

REQUIREMENTS = Path(__file__).resolve().parent.parent / "requirements.txt"
PINNED = re.compile(r"^[A-Za-z0-9_.\-]+(\[[A-Za-z0-9_,.\-]+\])?==\d+(\.\d+)*((a|b|rc)\d+)?(\.post\d+)?$")


def unpinned(text: str) -> list[str]:
    """Le righe di dipendenza senza versione esatta (commenti e righe vuote si ignorano)."""
    lines = (line.split("#")[0].strip() for line in text.splitlines())
    return [line for line in lines if line and not PINNED.match(line)]


def test_every_dependency_is_pinned_to_an_exact_version():
    """DEP-01. Input: il vero requirements.txt. Atteso: nessuna riga senza `==versione`."""
    assert unpinned(REQUIREMENTS.read_text()) == []


@pytest.mark.parametrize("line", ["fastapi", "fastapi>=0.100", "fastapi~=0.164", "uvicorn[standard]", "pytest<10", "pyjwt==2.*"])
def test_the_checker_rejects_loose_versions(line):
    """DEP-02. Input: righe con versione assente o larga (nome solo, >=, ~=, <, ==2.*).
    Atteso: il controllo le segnala. Prova che il test DEP-01 non passa a vuoto."""
    assert unpinned(line) == [line]


@pytest.mark.parametrize("line", ["fastapi==0.164.0", "uvicorn[standard]==0.54.0", "pwdlib[argon2]==0.4.2", "# solo commento", ""])
def test_the_checker_accepts_exact_versions_and_comments(line):
    """DEP-02. Input: versioni esatte (anche con extra tra parentesi), commenti, righe vuote. Atteso: nessuna segnalazione."""
    assert unpinned(line) == []
