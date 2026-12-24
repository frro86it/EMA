"""Esecutore delle mutation check (riproducibile). Non è codice dell'applicazione.

Uso, dalla radice del progetto:   python mutation_checks/mutate_<gruppo>.py

Per ogni mutazione: (1) verifica che il codice originale superi i test pertinenti; (2) altera UN controllo (uno o più
file coinvolti dalla stessa mutazione); (3) esegue i test pertinenti con `-x`; (4) ripristina i file in un blocco
`finally`; (5) alla fine riesegue l'intera suite. Una mutazione è CATTURATA solo se i test falliscono per un'asserzione
(non per un errore di sintassi o di import: in quel caso l'esito è INVALIDA e il gruppo fallisce).
Scrive anche un file JSON con gli esiti reali, da cui si genera docs/mutation_checks.md.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable


def run_tests(tests, extra=()):
    return subprocess.run([PY, "-m", "pytest", *tests, "-q", "--tb=short", "-p", "no:cacheprovider", *extra],
                          cwd=ROOT, capture_output=True, text=True)


def run_group(title, tests, mutations, extra_edits=None, out_name=None):
    """mutations: lista di (nome, file, vecchio, nuovo). extra_edits: {nome: [(file, vecchio, nuovo), ...]}."""
    extra_edits = extra_edits or {}
    base = run_tests(tests, ("-x",))
    if base.returncode != 0:
        print("IL CODICE ORIGINALE NON SUPERA I TEST:\n", base.stdout[-1500:])
        sys.exit(2)
    print(f"[{title}] codice originale: {base.stdout.strip().splitlines()[-1]}")
    results, all_ok = [], True
    for name, rel, old, new in mutations:
        edits = [(rel, old, new)] + extra_edits.get(name, [])
        originals = {}
        for e_rel, _, _ in edits:
            originals.setdefault(e_rel, (ROOT / e_rel).read_text())
        try:
            for e_rel, e_old, e_new in edits:
                f = ROOT / e_rel
                cur = f.read_text()
                if cur.count(e_old) != 1:
                    raise SystemExit(f"pattern non univoco o assente in {e_rel} ({cur.count(e_old)}): {name}")
                f.write_text(cur.replace(e_old, e_new))
            r = run_tests(tests, ("-x",))
        finally:
            for e_rel, text in originals.items():
                (ROOT / e_rel).write_text(text)
        out = r.stdout
        invalid = r.returncode != 0 and ("SyntaxError" in out or "ImportError" in out or "ModuleNotFoundError" in out
                                         or "NameError" in out) and "AssertionError" not in out
        # solo le righe del riepilogo di pytest ("FAILED tests/..." o "ERROR tests/..."), non le righe di log catturate
        failed = [ln for ln in out.splitlines() if re.match(r"(FAILED|ERROR) tests/", ln)]
        caught = r.returncode != 0 and not invalid
        all_ok &= caught
        first = failed[0].split(" ", 1)[1].split(" - ")[0].split("::", 1)[-1] if failed else ""
        # motivo: la prima riga "E ..." del traceback del primo test fallito (l'asserzione o l'errore che ha fatto fallire il test)
        reason = next((ln.strip()[1:].strip()[:150] for ln in out.splitlines() if ln.startswith("E ") and ln.strip()[1:].strip()), "")
        reason = re.sub(r"eyJ[A-Za-z0-9_\-\.]{10,}\.{0,3}[A-Za-z0-9_\-\.]*", "<token-di-prova-omesso>", reason)   # mai token nei file prodotti
        status = "catturata" if caught else ("INVALIDA" if invalid else "NON CATTURATA")
        print(f"{status:14}{name}\n{'':14}-> {first[:110]} {('| ' + reason) if reason else ''}")
        results.append({"name": name, "file": rel, "test": first, "reason": reason, "status": status})
    after = run_tests(["tests"], ("-W", "error"))
    last = after.stdout.strip().splitlines()[-1]
    print(f"RIPRISTINO (suite completa, -W error): {last}")
    if out_name:
        (ROOT / "mutation_checks" / f"{out_name}.json").write_text(
            json.dumps({"title": title, "results": results, "restore": last}, ensure_ascii=False, indent=1))
    sys.exit(0 if all_ok and after.returncode == 0 else 1)
