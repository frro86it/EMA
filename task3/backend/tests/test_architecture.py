"""Test dei CONFINI di architettura: chi può importare chi (scansione degli import con `ast`).

Che cosa prova: che i livelli e i moduli non si mescolino. Le regole (R-01..R-17, in ARCHITECTURE_RULES.md)
valgono per OGNI cartella in app/modules, quindi proteggono anche i moduli futuri (jobs, applications...).
Il motore che legge gli import è tests/architecture_rules.py.
Come sono fatti i test:
  1. sul codice VERO: ogni regola deve essere rispettata (a parte il "debito noto" sotto, che si riduce);
  2. su alberi di prova INVENTATI con una violazione per volta: ogni regola deve accorgersene.
     Senza questi, un errore nello scanner (per esempio non leggere gli import relativi) farebbe
     passare tutto a vuoto.
Livello: boundary. Scenari: ARCH-01..14 (R-13 orologio, R-14 public puri). R-01: il dominio importa solo la libreria standard.
Fase B (ADR 0006): ARCH-15 R-14 stretta (nessun import dal proprio modulo), ARCH-16 R-15 guardie HTTP,
ARCH-17 R-16 composition root e file intermedi in app/, ARCH-18 R-17 __init__.py, ARCH-19 R-08 esteso al
package root, ARCH-20 nomi di file non riconosciuti, ARCH-21 cicli, ARCH-22 cose lecite, ARCH-23 lista chiusa.
Limiti: lo scanner legge solo gli import STATICI (vedi ARCHITECTURE_RULES.md, sezione "Limiti dello scanner").
Come eseguirlo:  pytest tests/test_architecture.py -v
"""
from pathlib import Path

import pytest

from tests.architecture_rules import APP_ROOT_ALLOWED, Violation, imports_of, modules_of, scan

APP = Path(__file__).resolve().parent.parent / "app"
RULES = [f"R-{n:02d}" for n in range(1, 18)]

# Debito noto: violazioni che esistono già e che un intervento in corso elimina. Deve SOLO ridursi: un test
# sotto controlla che ogni voce sia ancora vera, così il debito non può nascondere violazioni nuove né restare
# in elenco quando è stato pagato. Storia: l'intervento 5 (porte PasswordHasher/TokenProvider/Clock) ha
# eliminato le 4 voci iniziali (jwt, app.core.security, app.core.config nel service; jwt in deps).
KNOWN_DEBT: set[tuple[str, str, str]] = set()   # oggi vuoto: l'intervento 5 ha eliminato le 4 violazioni di auth


def key(v: Violation) -> tuple[str, str, str]:
    return (v.rule, v.file, v.imported)


# =========================== 1. codice vero ===========================
def test_modules_are_discovered():
    """ARCH-01. Atteso: lo scanner trova almeno il modulo auth. Se non trovasse nessun modulo le regole
    per modulo non controllerebbero niente."""
    assert "auth" in modules_of(APP)


@pytest.mark.parametrize("rule", RULES)
def test_rule_holds_in_real_code(rule):
    """ARCH-02. Per ciascuna regola R-01..R-11: nel codice vero non ci sono violazioni nuove, cioè
    oltre al debito noto. In caso di errore il messaggio dice quale file importa cosa."""
    new = [v for v in scan(APP) if v.rule == rule and key(v) not in KNOWN_DEBT]
    assert new == [], "\n" + "\n".join(str(v) for v in new)


def test_known_debt_is_still_real():
    """ARCH-03. Atteso: ogni voce del debito noto è ancora una violazione vera. Quando un intervento la
    risolve, la voce va tolta dall'elenco (il debito si paga, non resta nascosto)."""
    current = {key(v) for v in scan(APP)}
    stale = KNOWN_DEBT - current
    assert stale == set(), f"voci di debito già pagate, da togliere: {sorted(stale)}"


# =========================== 2. alberi di prova ===========================
CLEAN = {
    "core/clock.py": "",
    "core/config.py": "",
    "main.py": "from app.modules.a import sql_models\nfrom app.modules.a.router import router\n",
    "modules/a/domain.py": "from dataclasses import dataclass\nfrom datetime import datetime\n",
    "modules/a/repository.py": "from typing import Protocol\nfrom app.modules.a.domain import X\n",
    "modules/a/ports.py": "from typing import Protocol\nfrom app.modules.a.domain import X\n",
    "modules/a/service.py": "from app.modules.a.domain import X\nfrom app.modules.a.repository import Y\n",
    "modules/a/schemas.py": "from pydantic import BaseModel\n",
    "modules/a/router.py": "from fastapi import APIRouter\nfrom app.modules.a.deps import get\n"
                           "from app.modules.a.schemas import S\n",
    "modules/a/deps.py": "from fastapi import Depends\nfrom sqlmodel import Session\n"
                         "from app.core.config import settings\n"
                         "from app.modules.a.sql_repository import Repo\n",
    "modules/a/sql_models.py": "from sqlmodel import SQLModel\n",
    "modules/a/sql_repository.py": "from sqlmodel import Session\nfrom app.modules.a.sql_models import Row\n"
                                   "from app.modules.a.domain import X\n",
    "modules/a/public.py": "",
    "modules/a/guards.py": "from fastapi import Depends\nfrom app.modules.a.deps import get\n"
                           "from app.modules.a.public import P\n",
    "composition.py": "from app.modules.a.deps import get\nfrom app.modules.a.router import router\n",
    "modules/b/domain.py": "",
    "modules/b/service.py": "from app.modules.a.public import Thing\n",
}


def _write_tree(tmp_path: Path, files: dict[str, str]) -> Path:
    """Scrive su disco i file indicati (percorso relativo -> contenuto) sotto `tmp_path/app`."""
    root = tmp_path / "app"
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        init = path.parent / "__init__.py"
        if not init.exists():
            init.write_text("")
    (root / "__init__.py").write_text("")
    return root


def tree(tmp_path: Path, **changes: str) -> Path:
    """Crea una cartella `app` di prova: la base pulita, più le modifiche indicate (percorso -> contenuto).
    I percorsi nelle chiavi usano '/' ; nei nomi dei parametri si usa '__' al posto di '/' e '_dot_' per il punto."""
    files = dict(CLEAN)
    for name, content in changes.items():
        files[name.replace("__", "/").replace("_dot_", ".")] = content
    return _write_tree(tmp_path, files)


def tree_files(tmp_path: Path, changes: dict[str, str]) -> Path:
    """Come `tree`, ma con i percorsi scritti per esteso (serve per i file con '__' nel nome, come __init__.py)."""
    files = dict(CLEAN)
    files.update(changes)
    return _write_tree(tmp_path, files)


def rules_found(root: Path) -> set[str]:
    return {v.rule for v in scan(root)}


def test_clean_tree_has_no_violations(tmp_path):
    """ARCH-04. Atteso: l'albero di prova di partenza non ha violazioni. È la base di tutti i test
    seguenti: se qui ne trovasse, i test sintetici non proverebbero niente."""
    assert scan(tree(tmp_path)) == []


# (descrizione, file da cambiare, contenuto, regola attesa)
VIOLATIONS = [
    ("domain importa fastapi", "modules/a/domain.py", "import fastapi\n", "R-01"),
    ("domain importa SQL", "modules/a/domain.py", "from sqlmodel import SQLModel\n", "R-01"),
    ("domain importa un altro livello", "modules/a/domain.py", "from app.modules.a.service import S\n", "R-01"),
    ("domain importa la sicurezza del core", "modules/a/domain.py", "from app.core.security import x\n", "R-01"),
    ("domain importa l'orologio (lo riceve da chi lo chiama)", "modules/a/domain.py", "from app.core.clock import utcnow\n", "R-01"),
    ("domain importa pydantic", "modules/a/domain.py", "from pydantic import BaseModel\n", "R-01"),
    ("service importa jwt", "modules/a/service.py", "import jwt\n", "R-02"),
    ("service importa un SDK kafka", "modules/a/service.py", "from kafka import KafkaProducer\n", "R-02"),
    ("service importa un SDK azure", "modules/a/service.py", "from azure.servicebus import X\n", "R-02"),
    ("service importa SQL", "modules/a/service.py", "from sqlalchemy import select\n", "R-02"),
    ("service importa l'adapter SQL", "modules/a/service.py", "from app.modules.a.sql_repository import R\n", "R-02"),
    ("service importa il router", "modules/a/service.py", "from app.modules.a.router import router\n", "R-02"),
    ("repository importa fastapi", "modules/a/repository.py", "import fastapi\n", "R-02"),
    ("ports importa httpx", "modules/a/ports.py", "import httpx\n", "R-02"),
    ("service importa la configurazione", "modules/a/service.py", "from app.core.config import settings\n", "R-03"),
    ("service importa pwdlib", "modules/a/service.py", "from pwdlib import PasswordHash\n", "R-02"),
    ("service importa il vecchio security del core", "modules/a/service.py", "from app.core.security import hash_password\n", "R-02"),
    ("un adapter importa la configurazione", "modules/a/jwt_provider.py", "from app.core.config import settings\n", "R-03"),
    ("router importa SQL", "modules/a/router.py", "from sqlmodel import Session\n", "R-04"),
    ("router importa l'adapter SQL", "modules/a/router.py", "from app.modules.a.sql_repository import R\n", "R-04"),
    ("schemas importa jwt", "modules/a/schemas.py", "import jwt\n", "R-04"),
    ("un file fuori dal modulo importa l'adapter SQL", "main.py", "from app.modules.a.sql_repository import R\n", "R-05"),
    ("il core importa l'adapter di un modulo", "core/db.py", "from app.modules.a.sql_repository import R\n", "R-05"),
    ("il router importa le righe SQL", "modules/a/router.py", "from app.modules.a.sql_models import Row\n", "R-06"),
    ("deps importa le righe SQL", "modules/a/deps.py", "from app.modules.a.sql_models import Row\n", "R-06"),
    ("il core importa un modulo", "core/db.py", "from app.modules.a.domain import X\n", "R-07"),
    ("un modulo importa l'interno di un altro", "modules/b/service.py", "from app.modules.a.service import S\n", "R-08"),
    ("un modulo importa il dominio di un altro", "modules/b/domain.py", "from app.modules.a.domain import X\n", "R-08"),
    ("un modulo importa le righe SQL di un altro", "modules/b/service.py", "from app.modules.a.sql_models import R\n", "R-08"),
    ("un finto nel codice di produzione (classe)", "modules/a/sql_repository.py", "class FakeRepo: ...\n", "R-10"),
    ("un finto nel codice di produzione (file)", "modules/a/fakes.py", "x = 1\n", "R-10"),
    ("deps importa jwt", "modules/a/deps.py", "import jwt\n", "R-11"),
    ("deps importa un SDK azure", "modules/a/deps.py", "from azure.storage.blob import B\n", "R-11"),
    # import RELATIVI: devono contare come quelli assoluti (R-12)
    ("relativo: service importa l'adapter SQL", "modules/a/service.py", "from . import sql_repository\n", "R-02"),
    ("relativo: service importa da un file concreto", "modules/a/service.py", "from .sql_repository import R\n", "R-02"),
    ("relativo: router importa un adapter", "modules/a/router.py", "from .sql_repository import R\n", "R-04"),
    ("relativo: domain importa il service", "modules/a/domain.py", "from .service import S\n", "R-01"),
    ("relativo: domain importa un altro modulo", "modules/a/domain.py", "from ..b import domain\n", "R-01"),
    ("relativo: un modulo importa l'interno di un altro", "modules/b/service.py", "from ..a import service\n", "R-08"),
    ("relativo: un modulo importa l'interno di un altro (da)", "modules/b/service.py", "from ..a.service import S\n", "R-08"),
    ("relativo: il core importa un modulo", "core/db.py", "from ..modules.a import domain\n", "R-07"),
    ("relativo: le righe SQL dal router", "modules/a/router.py", "from . import sql_models\n", "R-06"),
    # R-13: il cuore riceve l'orologio (porta Clock), non lo crea né legge l'ora da solo
    ("service importa SystemClock", "modules/a/service.py", "from app.core.clock import SystemClock\n", "R-13"),
    ("service importa SystemClock con alias", "modules/a/service.py", "from app.core.clock import SystemClock as C\n", "R-13"),
    ("service importa utcnow", "modules/a/service.py", "from app.core.clock import utcnow\n", "R-13"),
    ("service usa app.core.clock.SystemClock senza importarlo per nome", "modules/a/service.py",
     "import app.core.clock\nclock = app.core.clock.SystemClock()\n", "R-13"),
    ("service importa SystemClock con import relativo-assoluto misto", "modules/a/service.py",
     "from app.core import clock\nx = clock.SystemClock()\n", "R-13"),
    ("ports importa SystemClock", "modules/a/ports.py", "from app.core.clock import SystemClock\n", "R-13"),
    ("repository importa utcnow", "modules/a/repository.py", "from app.core.clock import utcnow\n", "R-13"),
    # R-14: public.py / contracts.py espongono solo contratti puri
    ("public importa jwt", "modules/a/public.py", "import jwt\n", "R-14"),
    ("public usa un import wildcard dal public di un altro modulo", "modules/a/public.py", "from app.modules.b.public import *\n", "R-14"),
    ("public usa un import wildcard dalla libreria standard", "modules/a/public.py", "from typing import *\n", "R-14"),
    ("public importa fastapi", "modules/a/public.py", "from fastapi import Depends\n", "R-14"),
    ("public importa sqlmodel", "modules/a/public.py", "from sqlmodel import Session\n", "R-14"),
    ("public importa l'adapter SQL del proprio modulo", "modules/a/public.py", "from app.modules.a.sql_repository import R\n", "R-14"),
    ("public importa il service del proprio modulo", "modules/a/public.py", "from app.modules.a.service import S\n", "R-14"),
    ("public importa il service con import relativo", "modules/a/public.py", "from .service import S\n", "R-14"),
    ("public importa la configurazione", "modules/a/public.py", "from app.core.config import settings\n", "R-14"),
    ("public importa il db del core", "modules/a/public.py", "from app.core.db import engine\n", "R-14"),
    ("contracts importa jwt", "modules/a/contracts.py", "import jwt\n", "R-14"),
    ("contracts importa il router", "modules/a/contracts.py", "from .router import router\n", "R-14"),
    # ---- Fase B / ARCH-15. R-14 stretta: un contratto pubblico non importa NIENTE dal proprio modulo
    # (nemmeno domain o ports): i DTO si definiscono nel contratto stesso, e nessuna entità privata
    # può essere riesportata, comunque sia scritto l'import.
    ("public importa il domain del proprio modulo", "modules/a/public.py",
     "from app.modules.a.domain import Company\n", "R-14"),
    ("public importa il domain con import relativo", "modules/a/public.py", "from .domain import Company\n", "R-14"),
    ("public importa il domain con 'from . import'", "modules/a/public.py", "from . import domain\n", "R-14"),
    ("public importa il domain con 'import ... as'", "modules/a/public.py",
     "import app.modules.a.domain as d\n", "R-14"),
    ("public importa il domain con alias da package root", "modules/a/public.py",
     "from app.modules.a import domain as d\n", "R-14"),
    ("public importa il domain con asterisco", "modules/a/public.py",
     "from app.modules.a.domain import *\n", "R-14"),
    ("public importa le ports del proprio modulo", "modules/a/public.py", "from app.modules.a.ports import P\n", "R-14"),
    ("public importa un oggetto dal package root del proprio modulo", "modules/a/public.py",
     "from app.modules.a import Company\n", "R-14"),
    ("public importa pydantic", "modules/a/public.py", "from pydantic import BaseModel\n", "R-14"),
    ("public importa starlette", "modules/a/public.py", "from starlette.requests import Request\n", "R-14"),
    ("contracts importa il domain del proprio modulo", "modules/a/contracts.py", "from .domain import X\n", "R-14"),
    # ---- ARCH-16. R-15: guardie HTTP pubbliche. Solo router.py e deps.py le importano; il resto no.
    ("service importa le guardie del proprio modulo", "modules/a/service.py",
     "from app.modules.a.guards import g\n", "R-15"),
    ("service di un altro modulo importa le guardie", "modules/b/service.py",
     "from app.modules.a.guards import g\n", "R-15"),
    ("domain di un altro modulo importa le guardie", "modules/b/domain.py",
     "from app.modules.a.guards import g\n", "R-15"),
    ("repository importa le guardie", "modules/b/repository.py", "from app.modules.a.guards import g\n", "R-15"),
    ("ports importa le guardie", "modules/b/ports.py", "from app.modules.a.guards import g\n", "R-15"),
    ("public di un altro modulo importa le guardie", "modules/b/public.py",
     "from app.modules.a.guards import g\n", "R-15"),
    ("schemas di un altro modulo importa le guardie", "modules/b/schemas.py",
     "from app.modules.a.guards import g\n", "R-15"),
    ("un adapter SQL di un altro modulo importa le guardie", "modules/b/sql_repository.py",
     "from app.modules.a.guards import g\n", "R-15"),
    ("relativo: service importa le guardie", "modules/a/service.py", "from . import guards\n", "R-15"),
    ("relativo: service di un altro modulo importa le guardie", "modules/b/service.py",
     "from ..a import guards\n", "R-15"),
    ("guards importa il service", "modules/a/guards.py", "from app.modules.a.service import S\n", "R-15"),
    ("guards importa il domain", "modules/a/guards.py", "from app.modules.a.domain import X\n", "R-15"),
    ("guards importa il repository", "modules/a/guards.py", "from app.modules.a.repository import R\n", "R-15"),
    ("guards importa l'adapter SQL", "modules/a/guards.py", "from app.modules.a.sql_repository import R\n", "R-15"),
    ("guards importa jwt", "modules/a/guards.py", "import jwt\n", "R-15"),
    ("guards importa sqlmodel", "modules/a/guards.py", "from sqlmodel import Session\n", "R-15"),
    ("guards importa pydantic", "modules/a/guards.py", "from pydantic import BaseModel\n", "R-15"),
    ("guards importa la configurazione", "modules/a/guards.py", "from app.core.config import settings\n", "R-15"),
    ("guards importa il db del core", "modules/a/guards.py", "from app.core.db import get_session\n", "R-15"),
    ("relativo: guards importa il service", "modules/a/guards.py", "from .service import S\n", "R-15"),
    ("guards importa un oggetto dal package root", "modules/a/guards.py",
     "from app.modules.a import Company\n", "R-15"),
    ("guards importa le guardie di un altro modulo", "modules/b/guards.py",
     "from app.modules.a.guards import g\n", "R-15"),
    # ---- B6 (revisione indipendente). Caso 1: R-14 è una LISTA CHIUSA, nemmeno l'orologio del core serve a un contratto.
    ("public importa SystemClock", "modules/a/public.py", "from app.core.clock import SystemClock\n", "R-14"),
    ("public importa la porta Clock (nessuna necessità concreta)", "modules/a/public.py",
     "from app.core.clock import Clock\n", "R-14"),
    ("public importa app.core.clock con import semplice", "modules/a/public.py", "import app.core.clock\n", "R-14"),
    ("public importa il core con 'from app.core import clock'", "modules/a/public.py",
     "from app.core import clock\n", "R-14"),
    ("contracts importa SystemClock", "modules/a/contracts.py", "from app.core.clock import SystemClock\n", "R-14"),
    # ---- B6 caso 2: un public non dipende da un file qualsiasi di app/ (potrebbe portarsi dietro FastAPI)
    ("public importa un file intermedio di app/", "modules/a/public.py", "from app.helper import X\n", "R-14"),
    ("public importa un file intermedio con 'from app import'", "modules/a/public.py",
     "from app import helper\n", "R-14"),
    ("public importa un file intermedio con import semplice", "modules/a/public.py", "import app.helper\n", "R-14"),
    ("public importa un file intermedio con import relativo", "modules/a/public.py", "from .. import helper\n", "R-14"),
    ("public importa il domain di un ALTRO modulo (solo il public è ammesso)", "modules/a/public.py",
     "from app.modules.b.domain import X\n", "R-14"),
    ("public importa il package root di un ALTRO modulo", "modules/a/public.py",
     "from app.modules.b import X\n", "R-14"),
    # ---- B6 caso 3: guards usa solo public e deps del PROPRIO modulo (nemmeno il public di altri moduli)
    ("guards importa il public di un altro modulo", "modules/b/guards.py",
     "from app.modules.a.public import AuthenticatedCompany\n", "R-15"),
    ("guards importa il public di un altro modulo con import relativo", "modules/b/guards.py",
     "from ..a.public import P\n", "R-15"),
    ("guards importa il public di un altro modulo con 'from ..a import public'", "modules/b/guards.py",
     "from ..a import public\n", "R-15"),
    ("guards importa i contracts di un altro modulo", "modules/b/guards.py",
     "from app.modules.a.contracts import P\n", "R-15"),
    ("guards importa un file intermedio di app/", "modules/a/guards.py", "from app.helper import X\n", "R-15"),
    ("guards importa un file intermedio con 'from app import'", "modules/a/guards.py",
     "from app import helper\n", "R-15"),
    # ---- ARCH-17. R-16: composition root e main hanno una lista CHIUSA; nessun'altra via per aggirare i confini.
    ("composition importa il service di un modulo", "composition.py", "from app.modules.a.service import S\n", "R-16"),
    ("composition importa il domain di un modulo", "composition.py", "from app.modules.a.domain import X\n", "R-16"),
    ("composition importa il repository di un modulo", "composition.py",
     "from app.modules.a.repository import R\n", "R-16"),
    ("composition importa l'adapter SQL di un modulo", "composition.py",
     "from app.modules.a.sql_repository import R\n", "R-16"),
    ("composition importa le righe SQL di un modulo", "composition.py", "from app.modules.a.sql_models import R\n", "R-16"),
    ("composition importa le guardie di un modulo", "composition.py", "from app.modules.a.guards import g\n", "R-16"),
    ("composition importa il public di un modulo", "composition.py", "from app.modules.a.public import P\n", "R-16"),
    ("composition importa un oggetto da un package root", "composition.py", "from app.modules.a import Company\n", "R-16"),
    ("main importa le deps di un modulo", "main.py", "from app.modules.a.deps import get\n", "R-16"),
    ("main importa il service di un modulo", "main.py", "from app.modules.a.service import S\n", "R-16"),
    ("un file intermedio in app/ importa il service", "helpers.py", "from app.modules.a.service import S\n", "R-16"),
    ("un file intermedio in app/ importa il router", "wiring.py", "from app.modules.a.router import router\n", "R-16"),
    ("un file intermedio in app/ importa le deps", "wiring.py", "from app.modules.a.deps import get\n", "R-16"),
    ("un file intermedio in app/ importa il public", "helpers.py", "from app.modules.a.public import P\n", "R-16"),
    ("un file intermedio in app/ importa le guardie", "helpers.py", "from app.modules.a.guards import g\n", "R-16"),
    ("un file intermedio in app/ importa dal package root", "helpers.py", "from app.modules.a import Company\n", "R-16"),
    ("un file intermedio in app/ importa un modulo con 'from app.modules import'", "helpers.py",
     "from app.modules import a\n", "R-16"),
    ("relativo: un file intermedio in app/ importa il service", "helpers.py",
     "from .modules.a import service\n", "R-16"),
    ("un modulo importa composition", "modules/a/router.py", "from app.composition import build_api_router\n", "R-16"),
    ("un modulo importa main", "modules/a/router.py", "from app.main import app\n", "R-16"),
    ("un modulo importa main con 'from app import'", "modules/a/deps.py", "from app import main\n", "R-16"),
    ("un modulo importa composition con import semplice", "modules/a/service.py", "import app.composition\n", "R-16"),
    ("relativo: un modulo importa main", "modules/a/router.py", "from ... import main\n", "R-16"),
    ("il core importa composition", "core/db.py", "from app.composition import x\n", "R-07"),
    ("il core importa main", "core/db.py", "from app.main import app\n", "R-07"),
    ("il core riesporta il public di un modulo (il core non è un intermediario)", "core/shared.py",
     "from app.modules.a.public import T\n", "R-07"),
    # ---- ARCH-19. R-08 esteso: nemmeno dal PACKAGE ROOT di un altro modulo (un __init__ potrebbe riesportare).
    ("un modulo importa un oggetto dal package root di un altro", "modules/b/router.py",
     "from app.modules.a import Company\n", "R-08"),
    ("un modulo importa il package root con 'from app.modules import'", "modules/b/router.py",
     "from app.modules import a\n", "R-08"),
    ("un modulo importa il package root con import semplice", "modules/b/router.py",
     "import app.modules.a\n", "R-08"),
    ("un modulo importa il package root con 'import ... as'", "modules/b/router.py",
     "import app.modules.a as m\n", "R-08"),
    ("relativo: un modulo importa un oggetto dal package root di un altro", "modules/b/router.py",
     "from ..a import Company\n", "R-08"),
    ("relativo: un modulo importa il package root con 'from .. import'", "modules/b/router.py",
     "from .. import a\n", "R-08"),
    ("un modulo importa il domain di un altro con alias", "modules/b/router.py",
     "from app.modules.a import domain as d\n", "R-08"),
    ("un modulo importa il repository privato di un altro", "modules/b/service.py",
     "from app.modules.a.repository import R\n", "R-08"),
    ("un modulo importa l'adapter SQL privato di un altro", "modules/b/deps.py",
     "from app.modules.a.sql_repository import R\n", "R-08"),
    ("un modulo importa le ports private di un altro", "modules/b/service.py",
     "from app.modules.a.ports import P\n", "R-08"),
    ("un modulo importa le deps di un altro", "modules/b/router.py", "from app.modules.a.deps import get\n", "R-08"),
    # ---- ARCH-20. Un file con un nome non riconosciuto NON è un'esenzione: valgono comunque i confini.
    ("file con nome non riconosciuto importa l'interno di un altro modulo", "modules/a/utils.py",
     "from app.modules.b.service import S\n", "R-08"),
    ("file con nome non riconosciuto importa il repository di un altro modulo", "modules/a/helpers.py",
     "from app.modules.b.repository import R\n", "R-08"),
    ("file con nome non riconosciuto in sottocartella importa l'interno di un altro modulo",
     "modules/a/adapters/x.py", "from app.modules.b.service import S\n", "R-08"),
    ("file con nome non riconosciuto importa la configurazione", "modules/a/utils.py",
     "from app.core.config import settings\n", "R-03"),
    ("file con nome non riconosciuto importa un file di un altro modulo con import relativo", "modules/a/utils.py",
     "from ..b import service\n", "R-08"),
    ("il service importa un file con nome non riconosciuto", "modules/a/service.py",
     "from app.modules.a.helpers import h\n", "R-02"),
]


@pytest.mark.parametrize("description,path,content,expected", VIOLATIONS, ids=[v[0] for v in VIOLATIONS])
def test_scanner_detects_each_violation(tmp_path, description, path, content, expected):
    """ARCH-05/12. Input: l'albero pulito con UNA modifica che viola una regola (vedi la descrizione).
    Atteso: lo scanner segnala proprio la regola prevista. Le righe 'relativo:' provano che gli import
    relativi (from . import x, from ..b import y) sono letti e risolti come quelli assoluti."""
    root = tree(tmp_path, **{path.replace("/", "__").replace(".", "_dot_"): content})
    found = rules_found(root)
    assert expected in found, f"{description}: attese {expected}, trovate {sorted(found)}"


def test_public_cannot_reach_fastapi_through_an_intermediate_file(tmp_path):
    """ARCH-24 (B6, caso 2 della revisione). Input: app/helper.py importa fastapi; modules/a/public.py importa da
    app.helper. Atteso: R-14 sul public (la lista dei contratti puri è chiusa: stdlib e public di altri moduli).
    Prova che la dipendenza indiretta da FastAPI non passa. L'helper da solo non viola nulla (non è un modulo)."""
    root = tree_files(tmp_path, {
        "helper.py": "import fastapi\nX = fastapi.FastAPI\n",
        "modules/a/public.py": "from app.helper import X\n",
    })
    found = [v for v in scan(root) if v.file == "modules/a/public.py"]
    assert [v.rule for v in found] == ["R-14"], found


def test_public_may_import_only_stdlib_and_the_public_of_other_modules(tmp_path):
    """ARCH-25 (B6). Input: un public.py che usa stdlib e il public E il contracts di altri due moduli.
    Atteso: nessuna violazione. Evita che la lista chiusa respinga l'unico uso lecito tra moduli."""
    root = tree_files(tmp_path, {
        "modules/c/public.py": "from dataclasses import dataclass\nfrom typing import Protocol\n"
                               "from app.modules.a.public import P\nfrom app.modules.b import public as b_public\n",
        "modules/b/public.py": "from dataclasses import dataclass\n",
    })
    assert [v for v in scan(root) if v.file == "modules/c/public.py"] == []


def test_guards_may_use_only_its_own_public_and_deps(tmp_path):
    """ARCH-26 (B6). Input: guards.py con FastAPI e public+deps del proprio modulo. Atteso: nessuna violazione.
    È la forma di require_company: la lista chiusa non deve respingerla."""
    root = tree_files(tmp_path, {
        "modules/a/guards.py": "from fastapi import Depends\nfrom app.modules.a.deps import get\n"
                               "from app.modules.a.public import P\nfrom . import public\n",
    })
    assert [v for v in scan(root) if v.file == "modules/a/guards.py"] == []


def test_cycle_between_modules_is_detected(tmp_path):
    """ARCH-09. Input: a importa b.public e b importa a.public (confini rispettati, ma circolari).
    Atteso: R-09 con il ciclo indicato."""
    root = tree(tmp_path, **{
        "modules__a__service_dot_py": "from app.modules.b.public import T\n",
        "modules__b__public_dot_py": "from app.modules.a.public import U\n",
    })
    cycles = [v for v in scan(root) if v.rule == "R-09"]
    assert cycles, "ciclo non rilevato"
    assert cycles[0].imported in ("a -> b -> a", "b -> a -> b")


def test_allowed_things_are_not_reported(tmp_path):
    """ARCH-13. Input: cose lecite: un modulo che importa la public di un altro, il service che importa domain
    e repository del proprio modulo con import relativo, main.py che importa sql_models per creare le tabelle,
    un adapter nuovo con una libreria esterna. Atteso: nessuna violazione. Evita che le regole siano così
    rigide da respingere codice corretto."""
    root = tree(tmp_path, **{
        "modules__a__service_dot_py": "from .domain import X\nfrom . import repository\nfrom .ports import P\n",
        "modules__a__argon2_hasher_dot_py": "from pwdlib import PasswordHash\nfrom .ports import P\n",
        "modules__a__deps_dot_py": "from fastapi import Depends\nfrom .argon2_hasher import H\nfrom .sql_repository import R\n",
    })
    assert scan(root) == []


def test_allowed_public_and_clock_are_not_reported(tmp_path):
    """ARCH-14. Input: cose lecite per R-13 e R-14: un service che importa la porta Clock; un public.py che
    importa solo la libreria standard e il public di un altro modulo; un contracts.py con soli dataclass.
    Atteso: nessuna violazione. Evita che le regole nuove respingano codice corretto.
    Modificato in Fase B (ADR 0006): prima il public.py importava anche domain e ports del proprio modulo;
    la regola R-14 è stata resa più stretta (decisione approvata) e quegli import sono ora violazioni
    (ARCH-15), quindi l'esempio lecito non li contiene più. Non è un indebolimento: è la stessa prova su
    una regola più severa."""
    root = tree(tmp_path, **{
        "modules__a__service_dot_py": "from app.core.clock import Clock\nfrom .domain import X\n",
        "modules__a__public_dot_py": "from dataclasses import dataclass\nfrom typing import Protocol\n"
                                     "from app.modules.b.public import Q\n",
        "modules__b__public_dot_py": "from dataclasses import dataclass\n",
        "modules__b__service_dot_py": "",   # nella base b.service importa a.public: qui togliamo il ciclo
        "modules__b__contracts_dot_py": "from dataclasses import dataclass\nfrom datetime import datetime\n",
    })
    assert scan(root) == []


def test_the_fake_rule_ignores_normal_names(tmp_path):
    """ARCH-10. Input: classi con nomi che contengono 'fake' ma non iniziano per Fake (es. 'Unfaked').
    Atteso: nessuna violazione R-10."""
    root = tree(tmp_path, **{"modules__a__domain_dot_py": "class Unfaked: ...\n"})
    assert "R-10" not in rules_found(root)


# =========================== 3. Fase B: regole nuove e casi particolari ===========================
INIT_VIOLATIONS = [
    ("__init__ riesporta il service", "from .service import S\n"),
    ("__init__ riesporta il domain con import assoluto", "from app.modules.a.domain import X\n"),
    ("__init__ riesporta l'adapter SQL con 'from . import'", "from . import sql_repository\n"),
    ("__init__ riesporta le guardie", "from .guards import g\n"),
    ("__init__ riesporta le righe SQL", "from app.modules.a.sql_models import Row\n"),
    ("__init__ importa il domain con import semplice", "import app.modules.a.domain\n"),
]


@pytest.mark.parametrize("description,content", INIT_VIOLATIONS, ids=[v[0] for v in INIT_VIOLATIONS])
def test_init_cannot_reexport_private_units(tmp_path, description, content):
    """ARCH-18. Input: l'__init__.py di un modulo che importa un file privato dello stesso modulo (service,
    domain, adapter, righe SQL, guardie). Atteso: R-17. Altrimenti `from app.modules.a import X` darebbe
    accesso a oggetti privati passando dal package root, aggirando R-08."""
    root = tree_files(tmp_path, {"modules/a/__init__.py": content})
    found = rules_found(root)
    assert "R-17" in found, f"{description}: attesa R-17, trovate {sorted(found)}"


def test_init_may_import_public_and_may_be_empty(tmp_path):
    """ARCH-18. Input: un __init__.py vuoto e uno che importa solo public.py. Atteso: nessuna violazione.
    Il package root può mostrare il contratto pubblico, mai l'interno."""
    root = tree_files(tmp_path, {"modules/a/__init__.py": "from .public import P\n"})
    assert scan(root) == []


def test_cycle_through_guards_is_detected(tmp_path):
    """ARCH-21. Input: a.router importa b.guards e b.deps importa a.guards (ogni import è lecito da solo).
    Atteso: R-09. Le guardie non sono una via per creare dipendenze circolari."""
    root = tree(tmp_path, **{
        "modules__b__guards_dot_py": "from fastapi import Depends\n",
        "modules__a__router_dot_py": "from fastapi import APIRouter\nfrom app.modules.b.guards import g\n",
        "modules__b__deps_dot_py": "from fastapi import Depends\nfrom app.modules.a.guards import g\n",
    })
    assert any(v.rule == "R-09" for v in scan(root)), "ciclo via guards non rilevato"


def test_cycle_with_relative_imports_is_detected(tmp_path):
    """ARCH-21. Input: lo stesso ciclo scritto con import relativi (from ..b import guards).
    Atteso: R-09. Gli import relativi contano come quelli assoluti (R-12)."""
    root = tree(tmp_path, **{
        "modules__b__guards_dot_py": "from fastapi import Depends\n",
        "modules__a__router_dot_py": "from fastapi import APIRouter\nfrom ..b import guards\n",
        "modules__b__deps_dot_py": "from fastapi import Depends\nfrom ..a import guards\n",
    })
    assert any(v.rule == "R-09" for v in scan(root)), "ciclo con import relativi non rilevato"


def test_cycle_among_three_modules_is_detected(tmp_path):
    """ARCH-21. Input: a -> b -> c -> a (tre moduli). Atteso: R-09 con il ciclo di tre moduli."""
    root = tree(tmp_path, **{
        "modules__c__public_dot_py": "from app.modules.a.public import U\n",
        "modules__b__public_dot_py": "from app.modules.c.public import V\n",
        "modules__a__public_dot_py": "from app.modules.b.public import W\n",
    })
    cycles = [v for v in scan(root) if v.rule == "R-09"]
    assert cycles and any(v.imported.count("->") >= 3 for v in cycles)


def test_acyclic_chain_like_the_real_one_is_not_a_cycle(tmp_path):
    """ARCH-21. Input: la catena prevista per EMA: applications -> jobs -> auth e applications -> auth.
    Atteso: nessun R-09. Prova che il rilevatore di cicli non segnala catene lecite."""
    root = tree(tmp_path, **{
        "modules__auth__public_dot_py": "from dataclasses import dataclass\n",
        "modules__auth__guards_dot_py": "from fastapi import Depends\n",
        "modules__jobs__public_dot_py": "from typing import Protocol\n",
        "modules__jobs__router_dot_py": "from fastapi import APIRouter\nfrom app.modules.auth.guards import g\n"
                                        "from app.modules.auth.public import P\n",
        "modules__applications__service_dot_py": "from app.modules.jobs.public import JobLookup\n",
        "modules__applications__router_dot_py": "from fastapi import APIRouter\nfrom app.modules.auth.guards import g\n",
    })
    assert not any(v.rule == "R-09" for v in scan(root))


def test_allowed_guards_wiring_and_package_imports_are_not_reported(tmp_path):
    """ARCH-22. Input: tutte le cose lecite introdotte in Fase B:
    - router.py e deps.py di un modulo che importano guards e public di un altro (e il submodule public
      con alias, che NON è un import del package root);
    - guards.py che usa FastAPI, public e deps del proprio modulo;
    - composition.py che importa deps e router dei moduli; main.py che importa router e sql_models;
    - un modulo che importa il proprio package root.
    Atteso: nessuna violazione. Evita che le regole nuove respingano il wiring corretto."""
    root = tree(tmp_path, **{
        "modules__b__router_dot_py": "from fastapi import APIRouter, Depends\nfrom app.modules.a.guards import require\n"
                                     "from app.modules.a import public as p\nfrom app.modules.a.public import P\n"
                                     "from app.modules.b.deps import get\n",
        "modules__b__deps_dot_py": "from fastapi import Depends\nfrom app.modules.a.guards import require\n",
        "modules__a__guards_dot_py": "from fastapi import Depends\nfrom starlette.requests import Request\n"
                                     "from app.modules.a.deps import get_current\nfrom app.modules.a.public import P\n",
        "modules__a__public_dot_py": "from dataclasses import dataclass\nfrom typing import Protocol\n",
        "composition_dot_py": "from app.modules.a.deps import get\nfrom app.modules.a.router import router\n"
                              "from app.modules.b.deps import get as gb\nfrom app.modules.b.router import router as rb\n",
        "main_dot_py": "from app.composition import build\nfrom app.modules.a import sql_models\n"
                       "from app.modules.a.router import router\n",
        "modules__a__service_dot_py": "from app.modules.a import domain\nfrom app.core.clock import Clock\n",
    })
    assert scan(root) == []


def test_closed_list_of_app_root_exceptions():
    """ARCH-23. Atteso: la lista chiusa delle eccezioni della composition root è ESATTAMENTE questa.
    Allargarla deve essere una scelta consapevole (si cambia questo test, con motivazione e ADR), non un
    effetto collaterale di un import comodo. composition.py: solo deps e router dei moduli (collega provider
    e router, non contiene logica). main.py: solo router e sql_models (creazione tabelle)."""
    assert APP_ROOT_ALLOWED == {
        "composition.py": frozenset({"deps", "router"}),
        "main.py": frozenset({"router", "sql_models"}),
    }


def test_new_rules_are_exercised_by_the_scanner_on_real_names():
    """ARCH-23. Atteso: le regole nuove R-15..R-17 sono tra quelle controllate sul codice vero (RULES).
    Se qualcuno le togliesse dall'elenco, il test sul codice vero non le verificherebbe più."""
    assert {"R-15", "R-16", "R-17"} <= set(RULES)


# =========================== Fase D: i tre moduli reali ===========================
def _real_module_graph() -> dict[str, set[str]]:
    """Da quali ALTRI moduli dipende ciascun modulo, leggendo gli import di tutti i suoi file."""
    graph: dict[str, set[str]] = {}
    for module in modules_of(APP):
        found: set[str] = set()
        for file in (APP / "modules" / module).rglob("*.py"):
            for imp in imports_of(APP, file):
                parts = imp.split(".")
                if parts[:2] == ["app", "modules"] and len(parts) > 2 and parts[2] != module:
                    found.add(parts[2])
        graph[module] = found
    return graph


def test_the_real_module_graph_is_the_expected_acyclic_one():
    """ARCH-27. Atteso: i moduli reali dipendono tra loro ESATTAMENTE così: auth da nessuno; jobs da auth; applications da auth e
    jobs. Nessun ciclo e nessuna dipendenza nuova non decisa (ADR 0006/0007). Una dipendenza in più fa fallire il test finché
    non la si decide di proposito."""
    assert _real_module_graph() == {"auth": set(), "jobs": {"auth"}, "applications": {"auth", "jobs"}}


def test_applications_uses_only_the_public_surface_of_auth_and_jobs():
    """ARCH-28. Atteso: da auth e da jobs, applications importa SOLO public.py (JobLookup) e guards.py (require_company); e nel
    suo codice non compare nessuno dei nomi privati degli altri moduli (repository SQL, righe, service)."""
    import ast
    allowed = {("auth", "public"), ("auth", "guards"), ("jobs", "public")}
    private_names = {"SQLJobRepository", "SQLJobLookup", "JobRow", "JobService", "SQLCompanyRepository", "SQLCompanyLookup",
                     "CompanyRow", "RefreshTokenRow", "AuthService"}
    for file in (APP / "modules" / "applications").rglob("*.py"):
        for imp in imports_of(APP, file):
            parts = imp.split(".")
            if parts[:2] == ["app", "modules"] and len(parts) > 3 and parts[2] != "applications":
                assert (parts[2], parts[3]) in allowed, f"{file.name} importa {imp}"
        used = {n.id for n in ast.walk(ast.parse(file.read_text())) if isinstance(n, ast.Name)}
        used |= {n.attr for n in ast.walk(ast.parse(file.read_text())) if isinstance(n, ast.Attribute)}
        used |= {a.name for n in ast.walk(ast.parse(file.read_text())) if isinstance(n, ast.ImportFrom) for a in n.names}
        assert used & private_names == set(), f"{file.name} usa nomi privati: {used & private_names}"


def test_no_code_publishes_files_as_static_content():
    """ARCH-29. Atteso: in app/ non compare StaticFiles né mount di cartelle (i curriculum escono solo dall'endpoint
    autenticato). Controllo statico che completa INV-02 (nessuna rotta Mount) e APA-11 (nessun URL statico risponde)."""
    import ast
    offenders = []
    for file in APP.rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text())):
            if (isinstance(node, ast.Name) and node.id == "StaticFiles") or (isinstance(node, ast.Attribute) and node.attr in {"StaticFiles", "mount"}):
                offenders.append(f"{file.relative_to(APP)}:{node.lineno}")
            if isinstance(node, ast.ImportFrom) and any(a.name == "StaticFiles" for a in node.names):
                offenders.append(f"{file.relative_to(APP)}:{node.lineno}")
    assert offenders == []
