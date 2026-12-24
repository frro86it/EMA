"""Prepara i dati per provare l'invio di un PDF dall'iPhone: azienda finta, login, annuncio, PDF finto."""
import json
import random
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://localhost:8000/api"
EMAIL = f"prova{random.randint(1000, 99999)}@example.com"
PASSWORD = "passwordFinta123"
PDF_PATH = Path.home() / "Desktop" / "cv_finto.pdf"


def chiama(percorso, dati, token=None):
    """Invia una POST con JSON e restituisce la risposta come dizionario."""
    richiesta = urllib.request.Request(
        BASE + percorso,
        data=json.dumps(dati).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    if token:
        richiesta.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(richiesta) as risposta:
            return json.load(risposta)
    except urllib.error.HTTPError as errore:
        sys.exit(f"ERRORE {errore.code} su {percorso}: {errore.read().decode()}")
    except urllib.error.URLError as errore:
        sys.exit(f"Server non raggiungibile ({errore.reason}). Hai avviato uvicorn?")


print(f"1. Registro l'azienda finta {EMAIL}")
chiama("/auth/register", {"company_name": "Azienda Prova", "email": EMAIL, "password": PASSWORD})

print("2. Login")
token = chiama("/auth/login", {"email": EMAIL, "password": PASSWORD})["access_token"]

print("3. Pubblico un annuncio")
annuncio = chiama(
    "/jobs",
    {"title": "Annuncio di prova", "description": "Annuncio finto per provare l'invio dal telefono"},
    token,
)

print("4. Creo il PDF finto")
PDF_PATH.write_bytes(
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\n"
    b"trailer<</Root 1 0 R>>\n%%EOF\n"
)

print("\n" + "=" * 50)
print("job_id (da usare nello Swagger dell'iPhone):")
print(annuncio["id"])
print(f"\nPDF finto creato in: {PDF_PATH}  (mandalo all'iPhone con AirDrop)")
print(f"\nAzienda: {EMAIL}   Password: {PASSWORD}")
print("\nToken (valido 1 ora) da incollare in Authorize nello Swagger del Mac:")
print(token)
print("=" * 50)
