"""Mutation check D3 (no-store sulle risposte riservate) e D5 (caratteri di controllo nei dati del candidato)."""
from runner import run_group

R = "app/modules/applications/router.py"
D = "app/modules/applications/domain.py"
TESTS = ["tests/test_applications_domain.py", "tests/test_applications_router.py", "tests/test_applications_api.py"]
M = [
 ("D3: l'elenco delle candidature non ha più Cache-Control: no-store", R,
  '            response.headers["Cache-Control"] = _PRIVATE_NO_STORE     # dati personali dei candidati: mai in cache\n', ""),
 ("D3: il dettaglio della candidatura non ha più Cache-Control: no-store", R,
  '            response.headers["Cache-Control"] = _PRIVATE_NO_STORE     # dati personali del candidato: mai in cache\n', ""),
 ("D3: la politica diventa una cache lunga invece di no-store", R,
  '_PRIVATE_NO_STORE = "no-store"', '_PRIVATE_NO_STORE = "max-age=3600"'),
 ("D3: il download del CV perde Cache-Control: no-store", R,
  '            "Cache-Control": "no-store",\n', ""),
 ("D5: nessun controllo dei caratteri di controllo", D,
  "        if any(unicodedata.category(char) in _FORBIDDEN_CATEGORIES for char in raw):", "        if False:"),
 ("D5: il controllo avviene DOPO strip() (0x1F a inizio campo sparisce in silenzio)", D,
  "for char in raw):", "for char in raw.strip()):"),
 ("D5: i caratteri di controllo (Cc) non sono più vietati", D,
  'frozenset({"Cc", "Zl", "Zp"})', 'frozenset({"Zl", "Zp"})'),
 ("D5: i separatori di riga e paragrafo (Zl, Zp) non sono più vietati", D,
  'frozenset({"Cc", "Zl", "Zp"})', 'frozenset({"Cc"})'),
 ("D5: si vietano anche i caratteri di formato (ZWNJ dei nomi persiani rifiutato)", D,
  'frozenset({"Cc", "Zl", "Zp"})', 'frozenset({"Cc", "Zl", "Zp", "Cf"})'),
 ("D5: l'email non è più controllata", D,
  '(("nome", first_name), ("cognome", last_name), ("email", email)):\n        if any', '(("nome", first_name), ("cognome", last_name)):\n        if any'),
 ("D5: il messaggio di errore ripete il valore rifiutato", D,
  'contiene caratteri di controllo non ammessi")', 'contiene caratteri di controllo non ammessi: {raw!r}")'),
]
if __name__ == "__main__":
    run_group("D3-D5", TESTS, M, out_name="e3")
