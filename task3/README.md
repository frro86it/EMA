# Task 3 – Bacheca annunci di lavoro (MVP)

Autore: Francesco Rollin

Questa cartella contiene i due progetti della task:

- `backend/` – API in Python (FastAPI, SQLModel, SQLite): registrazione e login aziende, annunci, candidature con CV.
- `frontend/` – app Flutter per iOS.

## Video degli scenari

Cartella con i video (S1, S2, S3):
https://drive.google.com/drive/folders/1FHLB0CIpeSNUZWUznl9-xKEilHdVco3M?usp=sharing

## Stato attuale

- Backend: completo (14 endpoint sotto `/api`, autenticazione con JWT, dati persistenti su SQLite).
- Frontend: fondamenta tecniche (configurazione, client HTTP, schermata di diagnostica). Le schermate dei requisiti R1–R7 sono in sviluppo.

## Avvio del backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.lock

export AUTH_MODE=local
export JWT_SECRET="<stringa-casuale-di-almeno-32-caratteri>"
export DATABASE_URL="sqlite:///./ema_dev.db"
export UPLOAD_DIR="./uploads_dev"

uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Verifica: `curl http://127.0.0.1:8000/health`. Nessun segreto è presente nel repository: `JWT_SECRET` va scelto da chi avvia il backend.

## Avvio dell'app

```bash
cd frontend
flutter pub get
flutter run --dart-define=API_BASE_URL=http://<IP-del-computer>:8000
```

- Simulatore iOS: `<IP-del-computer>` può essere `127.0.0.1`.
- iPhone fisico: telefono e computer sulla stessa rete (o hotspot), indirizzo IP del computer, build `flutter run --release`; al primo avvio consentire l'accesso alla «Rete locale».
- L'indirizzo va indicato solo come origine (senza `/api`): l'app lo aggiunge da sola.

Tutti i dati usati nei test e nei video sono di fantasia.
