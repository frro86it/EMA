# EMA frontend — Fase E0: guida operativa

Stato: **codice scritto, NON VERIFICATO** finché non esegui `flutter analyze` e `flutter test` sul tuo Mac
e incolli l'output. Il sandbox in cui scrivo non può installare Flutter (pub.dev e storage.googleapis.com
sono bloccati), quindi nessun file Dart è stato compilato da me.

## 1. Creare il progetto (una volta sola)

Fuori da cartelle sincronizzate con iCloud (Desktop/Documenti):

```bash
mkdir -p ~/dev && cd ~/dev
flutter create --org it.unisa.ema --project-name ema_frontend --platforms ios ema_frontend
cd ema_frontend
git init
```

`--project-name ema_frontend` è importante: gli `import 'package:ema_frontend/...'` del codice dipendono da questo nome.

## 2. Dipendenze E0 (solo due, più il lint)

```bash
flutter pub add dio flutter_riverpod
flutter pub add --dev flutter_lints
```

| Pacchetto | Perché in E0 | Alternativa scartata |
|---|---|---|
| `dio` | Client HTTP del progetto: timeout, query, multipart (E4) e interceptor per il refresh del token (E1). Lo introduciamo ora perché la prova di rete deve usare lo stesso client che useremo davvero. | `http`: non ha interceptor né multipart comodo. |
| `flutter_riverpod` | Gestione dello stato e iniezione delle dipendenze: nei test si sostituisce la rete con una finta senza toccare il codice. | `provider`/`bloc`: più codice per lo stesso scopo. |
| `flutter_lints` (dev) | Regole di stile e prevenzione errori per `flutter analyze`. Di solito è già nel progetto generato: il comando lo conferma. | — |

Non servono ancora: `go_router`, `flutter_secure_storage`, `file_picker`, `path_provider`, `open_filex`
(arrivano nei blocchi che ne hanno bisogno). Le versioni restano quelle scelte da `flutter pub add`
e fissate in `pubspec.lock`, che va committato.

## 3. Copiare i file

Copia nel progetto, sovrascrivendo `lib/main.dart` e `analysis_options.yaml`:

```bash
cp -R /percorso/ema_frontend_e0/lib/. lib/
cp -R /percorso/ema_frontend_e0/test/. test/
cp -R /percorso/ema_frontend_e0/scripts .
cp -R /percorso/ema_frontend_e0/docs .
cp /percorso/ema_frontend_e0/analysis_options.yaml .
rm -f test/widget_test.dart        # test di esempio generato da Flutter, non più valido
cat /percorso/ema_frontend_e0/.gitignore.append >> .gitignore
```

## 4. Verifiche automatiche

```bash
flutter pub get
flutter analyze
flutter test
```

Atteso: `No issues found!` e tutti i test verdi. **Incollami l'output di entrambi.**
Se `analysis_options.yaml` produce avvisi per le opzioni `strict-*`, incollali: li sistemo senza cambiare il comportamento.

## 5. Configurazione iOS (rete locale)

```bash
bash scripts/configure_ios.sh
```

Imposta `NSAllowsLocalNetworking` (permette `http://` solo verso IP e `.local`, non verso Internet) e
`NSLocalNetworkUsageDescription` (testo del permesso «Rete locale»). Lo script è rieseguibile.

Firma (una volta): `open ios/Runner.xcworkspace` → target **Runner** → *Signing & Capabilities* →
*Automatically manage signing* → Team = il tuo Personal Team; Bundle Identifier unico, per esempio
`it.unisa.ema.francesco`. Poi chiudi Xcode.

## 6. Avvio backend sul Mac

Dalla cartella del backend, con venv attivo e variabili `AUTH_MODE`, `JWT_SECRET`, ecc. già impostate come per i test live:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

(Usa lo stesso comando `uvicorn` che hai già usato; l'unica cosa che conta qui è `--host 0.0.0.0`,
altrimenti il server accetta solo connessioni dal Mac stesso.)

IP del Mac sulla rete dell'hotspot:

```bash
ipconfig getifaddr en0
```

Se non stampa nulla prova `bridge100` (hotspot condiviso dal Mac) o guarda *Impostazioni → Wi‑Fi* sul Mac.
Prova dal Mac: `curl http://<IP>:8000/api/health`.

## 7. Eseguire sull'iPhone

```bash
flutter devices                      # copia l'ID dell'iPhone
flutter run -d <ID_IPHONE> --dart-define=API_BASE_URL=http://<IP>:8000
```

Alla prima apertura iOS chiede il permesso **Rete locale**: tocca *Consenti*.
Se avevi rifiutato: *Impostazioni → Privacy e sicurezza → Rete locale → EMA*.
Se compare «Sviluppatore non attendibile»: *Impostazioni → Generali → VPN e gestione dispositivo*.
Developer Mode: *Impostazioni → Privacy e sicurezza → Modalità sviluppatore*.

Premi **Esegui verifica** nella schermata.

## 8. Criteri di accettazione E0

| # | Criterio | Come si verifica | Stato |
|---|---|---|---|
| A1 | `flutter analyze` senza problemi | output | NON VERIFICATO |
| A2 | `flutter test` tutto verde | output | NON VERIFICATO |
| A3 | L'app si installa e si avvia sull'iPhone | schermata visibile | NON VERIFICATO |
| A4 | `GET /api/health` mostra «OK» dall'iPhone | schermata | NON VERIFICATO |
| A5 | `GET /api/jobs` mostra «OK» con annunci (o bacheca vuota) | schermata | NON VERIFICATO |
| A6 | Senza `--dart-define` appare la spiegazione, nessun crash | avvio senza define | NON VERIFICATO |
| A7 | Con backend spento appare «ERRORE» con i controlli da fare | spegni uvicorn, ripremi | NON VERIFICATO |
| A8 | Nessun indirizzo, token o dato personale nel repository | `git grep -nE "172\.20|192\.168|Bearer"` vuoto | NON VERIFICATO |
| A9 | Backend invariato | nessuna modifica alla cartella backend | RISPETTATO (non toccato) |

## 9. Cosa rimuovere dopo E0

`lib/features/diagnostics/`, i relativi test, e in `lib/app.dart` l'import e la riga `DiagnosticScreen`.
Il resto (`core/config`, `core/network`, `core/providers.dart`) resta.
