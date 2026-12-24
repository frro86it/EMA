"""Motore delle regole architetturali: legge gli import del codice (con `ast`) e segnala le violazioni.

Non contiene test: lo usa tests/test_architecture.py, sia sul codice vero sia su alberi di prova
con violazioni inventate (così si dimostra che le regole non passano "a vuoto").
Le regole sono descritte in ARCHITECTURE_RULES.md. Valgono per OGNI cartella in app/modules.

Uso:  scan(Path("app"))  ->  lista di Violation (vuota = tutto a posto)
"""
import ast
import re
import sys
from dataclasses import dataclass
from pathlib import Path

STDLIB = set(sys.stdlib_module_names)

# Ruoli dei file di un modulo (nome del file senza .py)
INNER = {"domain", "repository", "ports", "service"}   # cuore: nessuna libreria esterna
EDGE = {"schemas", "router"}                           # bordo HTTP
ROOT = {"deps"}                                        # composition root del modulo
PUBLIC = {"public", "contracts"}                       # contratti puri importabili da altri moduli
GUARDS = {"guards"}                                    # guardie HTTP pubbliche: importabili solo da router/deps
KNOWN_ROLES = INNER | EDGE | ROOT | PUBLIC | GUARDS | {"__init__"}

# Librerie esterne ammesse per ruolo (le interne: nessuna, a parte la stdlib)
EDGE_LIBS = {"fastapi", "starlette", "pydantic"}
ROOT_LIBS = {"fastapi", "starlette", "sqlmodel", "sqlalchemy"}
GUARDS_LIBS = {"fastapi", "starlette"}                 # una guardia è un adapter HTTP: niente SQL, JWT, pydantic
INNER_APP_UNITS = {"domain", "repository", "ports"}    # ciò che il cuore può importare del proprio modulo
GUARDS_OWN_UNITS = {"public", "deps"}                  # ciò che un guards.py può importare del proprio modulo
GUARDS_IMPORTERS = {"router", "deps"}                  # chi può importare un guards.py (adapter HTTP e wiring del modulo)
CLOCK_ONLY_PORT = "Clock"                              # dell'orologio il cuore conosce solo la porta
CLOCK_FORBIDDEN_NAMES = {"SystemClock", "utcnow"}      # implementazione e funzione che legge l'ora

# R-16. LISTA CHIUSA dei file di app/ (fuori da core/ e modules/) che possono importare file dei moduli, e quali.
# Un file non elencato qui non può importare NESSUN file di un modulo: così non si aggira un confine con un
# "file intermedio" in app/. Allargare la lista è una scelta da motivare (vedi test ARCH-23 e ADR 0006).
APP_ROOT_ALLOWED: dict[str, frozenset[str]] = {
    "composition.py": frozenset({"deps", "router"}),     # collega provider e router: nessuna logica
    "main.py": frozenset({"router", "sql_models"}),      # monta le rotte e crea le tabelle
}
APP_ENTRYPOINTS = {"app.composition", "app.main"}      # i moduli non devono mai importarli (dipendenza al contrario)
_MODULE_ROOT = re.compile(r"app\.modules\.[^.]+")


@dataclass(frozen=True)
class Violation:
    rule: str       # es. "R-02"
    file: str       # percorso relativo ad app/, es. "modules/auth/service.py"
    imported: str   # cosa importa, es. "jwt"

    def __str__(self) -> str:
        return f"{self.rule}  {self.file}  importa  {self.imported}"


# ------------------------------------------------------------------ lettura degli import
def _dotted(root: Path, file: Path) -> str:
    rel = file.relative_to(root.parent).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _package_of(root: Path, file: Path) -> str:
    dotted = _dotted(root, file)
    return dotted if file.name == "__init__.py" else dotted.rpartition(".")[0]


def _internal_exists(root: Path, dotted: str) -> bool:
    base = root.parent / dotted.replace(".", "/")
    return base.with_suffix(".py").is_file() or base.is_dir()


def _from_base(package: str, node: ast.ImportFrom) -> str:
    """Nome puntato assoluto del modulo da cui si importa (risolve gli import relativi)."""
    if node.level == 0:
        return node.module or ""
    up = package.split(".")
    up = up[: len(up) - (node.level - 1)]
    return ".".join(up + ([node.module] if node.module else []))


def imports_of(root: Path, file: Path) -> set[str]:
    """Moduli importati dal file, come nomi puntati assoluti. Gli import RELATIVI vengono risolti
    (`from . import x` in app.modules.auth.service -> app.modules.auth.x).
    Per `from m import n` si aggiunge anche `m.n` solo se è davvero un sottomodulo dell'app."""
    package = _package_of(root, file)
    found: set[str] = set()
    for node in ast.walk(ast.parse(file.read_text())):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = _from_base(package, node)
            if not base:
                continue
            found.add(base)
            for alias in node.names:
                candidate = f"{base}.{alias.name}"
                if base.split(".")[0] == "app" and _internal_exists(root, candidate):
                    found.add(candidate)
    return found


def package_root_imports(root: Path, file: Path) -> set[str]:
    """Import del PACKAGE ROOT di un modulo (`app.modules.<m>`), non di un suo file.

    Sono tali: `import app.modules.a`, `from app.modules import a` e `from app.modules.a import X` quando X
    NON è un file del modulo (è quindi un nome definito o riesportato nell'__init__.py). Importare un file
    (`from app.modules.a import public`) NON è un import del package root. Serve a R-08/R-15/R-16: un
    __init__.py potrebbe riesportare oggetti privati, e passare da lì aggirerebbe le regole sui file."""
    package = _package_of(root, file)
    found: set[str] = set()
    for node in ast.walk(ast.parse(file.read_text())):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names if _MODULE_ROOT.fullmatch(a.name))
        elif isinstance(node, ast.ImportFrom):
            base = _from_base(package, node)
            if base == "app.modules":
                found.update(f"{base}.{a.name}" for a in node.names
                             if a.name != "*" and _internal_exists(root, f"{base}.{a.name}"))
            elif _MODULE_ROOT.fullmatch(base):
                if any(a.name == "*" or not _internal_exists(root, f"{base}.{a.name}") for a in node.names):
                    found.add(base)
    return found


def _is_third_party(name: str) -> bool:
    top = name.split(".")[0]
    return top not in STDLIB and top != "app"


# ------------------------------------------------------------------ classificazione dei file
@dataclass(frozen=True)
class FileInfo:
    path: Path
    rel: str                   # "modules/auth/service.py"
    module: str | None         # "auth" se il file sta in modules/auth/
    unit: str | None           # "service" (file) o nome della sottocartella, dentro il modulo

    @property
    def role(self) -> str:
        if self.module is None:
            return "other"
        if self.unit in INNER:
            return "inner"
        if self.unit in EDGE:
            return "edge"
        if self.unit in ROOT:
            return "root"
        if self.unit in PUBLIC:
            return "public"
        if self.unit in GUARDS:
            return "guards"
        if self.unit == "__init__":
            return "init"
        return "concrete"      # sql_models, sql_repository, adapter... tutto il resto


def _classify(root: Path, file: Path) -> FileInfo:
    rel = file.relative_to(root)
    parts = rel.parts
    if len(parts) >= 3 and parts[0] == "modules":
        unit = parts[2] if len(parts) > 3 else Path(parts[2]).stem
        return FileInfo(file, rel.as_posix(), parts[1], unit)
    return FileInfo(file, rel.as_posix(), None, None)


def modules_of(root: Path) -> list[str]:
    mdir = root / "modules"
    if not mdir.is_dir():
        return []
    return sorted(d.name for d in mdir.iterdir()
                  if d.is_dir() and not d.name.startswith(("_", ".")))


def _target(name: str) -> tuple[str | None, str | None]:
    """'app.modules.auth.sql_models.X' -> ('auth', 'sql_models'). Altrimenti (None, None)."""
    parts = name.split(".")
    if parts[:2] == ["app", "modules"] and len(parts) >= 3:
        return parts[2], (parts[3] if len(parts) >= 4 else None)
    return None, None


# ------------------------------------------------------------------ le regole
def scan(root: Path) -> list[Violation]:
    root = Path(root)
    out: list[Violation] = []
    files = [_classify(root, f) for f in sorted(root.rglob("*.py")) if "__pycache__" not in f.parts]
    deps_of_module: dict[str, set[str]] = {m: set() for m in modules_of(root)}

    for info in files:
        imports = imports_of(root, info.path)

        def add(rule: str, imported: str) -> None:
            out.append(Violation(rule, info.rel, imported))

        # R-10: nessun finto nel codice di produzione
        tree = ast.parse(info.path.read_text())
        if info.path.name.lower().startswith("fake"):
            add("R-10", info.path.name)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name.startswith("Fake"):
                add("R-10", node.name)

        roots = package_root_imports(root, info.path)

        # R-07: il core non dipende dai moduli né dalla composition root (non è un intermediario)
        if info.rel.startswith("core/"):
            for imp in sorted(imports):
                if (imp == "app.modules" or imp.startswith("app.modules.")
                        or any(imp == e or imp.startswith(e + ".") for e in APP_ENTRYPOINTS)):
                    add("R-07", imp)

        # R-16 (parte 1): i moduli non importano mai composition.py o main.py (la dipendenza va al contrario)
        if info.module:
            for imp in sorted(imports):
                if any(imp == e or imp.startswith(e + ".") for e in APP_ENTRYPOINTS):
                    add("R-16", imp)

        # R-08 esteso: nemmeno dal PACKAGE ROOT di un altro modulo (un __init__.py potrebbe riesportare l'interno)
        if info.module:
            for imp in sorted(roots):
                tmod, _ = _target(imp)
                if tmod and tmod != info.module:
                    deps_of_module.setdefault(info.module, set()).add(tmod)
                    add("R-08", imp)

        # R-16 (parte 2): un file di app/ fuori da core/ e modules/ importa file dei moduli solo se è nella lista chiusa
        if info.module is None and not info.rel.startswith("core/"):
            allowed_units = APP_ROOT_ALLOWED.get(info.rel, frozenset())
            for imp in sorted(imports):
                tmod, tunit = _target(imp)
                if tmod and tunit is not None and tunit not in allowed_units:
                    add("R-16", imp)
            for imp in sorted(roots):
                add("R-16", imp)

        # R-17: l'__init__.py di un modulo non importa file privati dello stesso modulo (riesportazione)
        if info.role == "init":
            for imp in sorted(imports):
                tmod, tunit = _target(imp)
                if tmod == info.module and tunit is not None and tunit not in PUBLIC:
                    add("R-17", imp)

        for imp in sorted(imports):
            tmod, tunit = _target(imp)
            same = tmod is not None and tmod == info.module

            # R-08 / R-09: confini tra moduli (di un altro modulo si importano solo public/contracts e,
            # dagli adapter HTTP, guards: quest'ultime le governa R-15)
            if info.module and tmod and tmod != info.module:
                deps_of_module.setdefault(info.module, set()).add(tmod)
                if tunit is not None and tunit not in PUBLIC and tunit not in GUARDS:
                    add("R-08", imp)

            # R-15: le guardie HTTP pubbliche le importano solo router.py e deps.py (propri o di altri moduli)
            if info.module and tmod and tunit in GUARDS and info.unit not in GUARDS_IMPORTERS:
                add("R-15", imp)

            # R-05 / R-06: chi può importare i file concreti (SQL, adapter) di un modulo.
            # (Se è un ALTRO modulo a farlo, la violazione è già R-08.)
            if tmod and tunit and tunit not in KNOWN_ROLES:
                if tunit == "sql_models":
                    ok = (info.module == tmod and info.role == "concrete") or info.rel == "main.py"
                    if not ok:
                        add("R-06", imp)
                else:
                    ok = info.module == tmod and info.role in {"root", "concrete"}
                    if not ok and info.module in (None, tmod):
                        add("R-05", imp)

        if info.role == "inner" and info.unit != "domain":
            _check_clock(info, tree, imports, add_fn=lambda r, i: out.append(Violation(r, info.rel, i)))
        if info.role == "public":
            _check_public(info, tree, add_fn=lambda r, i: out.append(Violation(r, info.rel, i)))

        if info.role == "inner":
            _check_inner(info, imports, add_fn=lambda r, i: out.append(Violation(r, info.rel, i)))
        elif info.role == "edge":
            _check_libs(info, imports, EDGE_LIBS, "R-04", out)
            _check_no_concrete(info, imports, "R-04", out)
        elif info.role == "root":
            _check_libs(info, imports, ROOT_LIBS, "R-11", out)
        elif info.role == "guards":
            _check_guards(info, tree, out)
        elif info.role == "concrete":
            for imp in sorted(imports):
                if imp == "app.core.config":
                    out.append(Violation("R-03", info.rel, imp))

    out.extend(_cycles(deps_of_module))
    return out


def _check_inner(info: FileInfo, imports: set[str], add_fn) -> None:
    """R-01 (domain) e R-02/R-03 (repository, ports, service)."""
    is_domain = info.unit == "domain"
    for imp in sorted(imports):
        if _is_third_party(imp):
            add_fn("R-01" if is_domain else "R-02", imp)
            continue
        if imp.split(".")[0] != "app":
            continue
        if (imp == "app.core.clock" or imp.startswith("app.core.clock.")) and not is_domain:
            continue
        if imp == "app.core.config" and not is_domain:
            add_fn("R-03", imp)
            continue
        tmod, tunit = _target(imp)
        if is_domain and (imp == "app.modules" or imp.startswith("app.modules.")):
            add_fn("R-01", imp)                        # il dominio non conosce nessun modulo, nemmeno pubblico
            continue
        if tmod is not None and tmod != info.module:
            continue                                   # altro modulo: se ne occupa R-08
        if tmod == info.module and not is_domain and tunit in INNER_APP_UNITS:
            continue
        if tmod == info.module and imp == f"app.modules.{info.module}":
            continue
        add_fn("R-01" if is_domain else "R-02", imp)


def _check_clock(info: FileInfo, tree: ast.AST, imports: set[str], add_fn) -> None:
    """R-13: service, ports e repository conoscono dell'orologio solo la porta `Clock`.
    `SystemClock` e `utcnow` si creano nella composition root; il cuore riceve l'orologio già pronto.
    Si guardano gli import per nome (anche con alias) e ogni uso del nome nel codice
    (così `import app.core.clock` + `app.core.clock.SystemClock()` non sfugge). Il dominio ha già R-01."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            base = _resolve_from(info, node)
            if base == "app.core.clock":
                for alias in node.names:
                    if alias.name != CLOCK_ONLY_PORT:
                        add_fn("R-13", f"app.core.clock.{alias.name}")
            elif base == "app.core":
                for alias in node.names:
                    if alias.name == "clock":
                        names = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
                        for bad in sorted(names & CLOCK_FORBIDDEN_NAMES):
                            add_fn("R-13", f"app.core.clock.{bad}")
        elif isinstance(node, ast.Name) and node.id in CLOCK_FORBIDDEN_NAMES:
            add_fn("R-13", f"app.core.clock.{node.id}")
        elif isinstance(node, ast.Attribute) and node.attr in CLOCK_FORBIDDEN_NAMES:
            add_fn("R-13", f"app.core.clock.{node.attr}")


def _resolve_from(info: FileInfo, node: ast.ImportFrom) -> str:
    if node.level == 0:
        return node.module or ""
    root = info.path
    while root.name != "app" and root.parent != root:
        root = root.parent
    up = _package_of(root, info.path).split(".")
    up = up[: len(up) - (node.level - 1)]
    return ".".join(up + ([node.module] if node.module else []))


def _import_targets(info: FileInfo, tree: ast.AST) -> list[str]:
    """Bersagli COMPLETI di ogni import del file, uno per nome importato.
    `from app.modules.b import public` -> app.modules.b.public ; `from app.modules.b import X` -> app.modules.b.X ;
    `from app import helper` -> app.helper ; `from x import *` -> x. Gli import relativi sono risolti.
    Serve alle liste chiuse (R-14, R-15): un nome importato si giudica per ciò che è, anche se il file di
    destinazione non esiste ancora o il nome è definito in un __init__.py."""
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = _resolve_from(info, node)
            if not base:
                continue
            for alias in node.names:
                found.append(base if alias.name == "*" else f"{base}.{alias.name}")
    return found


def _check_public(info: FileInfo, tree: ast.AST, add_fn) -> None:
    """R-14: public.py / contracts.py espongono solo contratti puri e SONO AUTOSUFFICIENTI: LISTA CHIUSA.
    Ammessi: la libreria standard e il `public`/`contracts` di ALTRI moduli. Tutto il resto è vietato:
    librerie esterne, `app.core.*` (nemmeno l'orologio: nessuna necessità concreta, B6), qualsiasi file di `app/`
    fuori dai moduli (un file intermedio potrebbe portarsi dietro FastAPI), qualsiasi import dal proprio modulo
    (nemmeno `domain` e `ports`, decisione di Fase B) e tutto ciò che di un altro modulo non è il suo public.
    Se un giorno servisse un'eccezione (es. la porta Clock) va aggiunta qui, motivata e testata.
    Vietati anche gli import WILDCARD (`from x import *`): un contratto pubblico deve dichiarare per nome ciò che usa,
    altrimenti la sua superficie cambierebbe in silenzio quando cambia il file importato."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and any(a.name == "*" for a in node.names):
            add_fn("R-14", f"{_resolve_from(info, node) or node.module}.*")
    for imp in sorted(set(_import_targets(info, tree))):
        if imp.split(".")[0] in STDLIB:
            continue
        if _is_third_party(imp):
            add_fn("R-14", imp)
            continue
        tmod, tunit = _target(imp)
        if tmod is not None and tmod != info.module and tunit in PUBLIC:
            continue
        add_fn("R-14", imp)


def _check_guards(info: FileInfo, tree: ast.AST, out: list[Violation]) -> None:
    """R-15: una guardia HTTP pubblica (guards.py) è un adapter HTTP sottile: LISTA CHIUSA.
    Ammessi: libreria standard, FastAPI/Starlette e, del PROPRIO modulo, solo `public` e `deps` (riusa
    l'autenticazione esistente, non la duplica). Vietati: ogni altra libreria (SQL, JWT, Pydantic...), `app.core.*`,
    qualsiasi file di `app/` fuori dal proprio modulo (anche il `public` di altri moduli e i file intermedi),
    service, domain, repository, ports, adapter e il package root. Chi usa una guardia (router/deps) non si
    porta dietro nulla di interno."""
    for imp in sorted(set(_import_targets(info, tree))):
        top = imp.split(".")[0]
        if top in STDLIB:
            continue
        if _is_third_party(imp):
            if top not in GUARDS_LIBS:
                out.append(Violation("R-15", info.rel, imp))
            continue
        tmod, tunit = _target(imp)
        if tmod is not None and tmod == info.module and tunit in GUARDS_OWN_UNITS:
            continue
        out.append(Violation("R-15", info.rel, imp))


def _check_libs(info: FileInfo, imports: set[str], allowed: set[str], rule: str, out: list[Violation]) -> None:
    for imp in sorted(imports):
        if _is_third_party(imp) and imp.split(".")[0] not in allowed:
            out.append(Violation(rule, info.rel, imp))


def _check_no_concrete(info: FileInfo, imports: set[str], rule: str, out: list[Violation]) -> None:
    for imp in sorted(imports):
        tmod, tunit = _target(imp)
        if tmod == info.module and tunit and tunit not in KNOWN_ROLES:
            out.append(Violation(rule, info.rel, imp))


def _cycles(graph: dict[str, set[str]]) -> list[Violation]:
    """R-09: cerca cicli tra moduli (a -> b -> a)."""
    found: list[Violation] = []
    seen_cycles: set[frozenset[str]] = set()

    def walk(node: str, path: list[str]) -> None:
        for nxt in sorted(graph.get(node, ())):
            if nxt in path:
                cycle = path[path.index(nxt):]
                key = frozenset(cycle)
                if key not in seen_cycles:
                    seen_cycles.add(key)
                    found.append(Violation("R-09", "modules/", " -> ".join(cycle + [nxt])))
            else:
                walk(nxt, path + [nxt])

    for start in sorted(graph):
        walk(start, [start])
    return found
