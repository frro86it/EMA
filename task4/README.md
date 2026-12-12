# Guida museale AI-assisted (MVP demo)

App Flutter per iOS e Android. I **curatori** digitalizzano le schede delle opere e generano un QR da mettere accanto a ciascuna. I **visitatori**, senza account, inquadrano il QR, leggono la scheda e fanno domande a un chatbot (Groq) che risponde **solo** con i contenuti della scheda.

Stack: Flutter/Dart · Supabase (auth, database, storage immagini) · Groq (`openai/gpt-oss-20b`).

> ⚠️ **Versione demo, senza sicurezza.** Le tabelle sono aperte a chiunque abbia la chiave pubblica dell'app e la chiave Groq è dentro l'app, come nel progetto d'esempio del prof. La sicurezza si affronta nelle iterazioni successive (vedi in fondo).

## Avvio passo per passo

### 1. Supabase
1. Crea un progetto su [supabase.com](https://supabase.com) (piano gratuito).
2. **SQL Editor → New query**: incolla tutto `supabase/setup.sql` ed esegui con **Run**. Lo script crea le tabelle `opere`, `valutazioni_scheda` e `domande`, oltre al bucket `immagini`.
3. **Authentication → Sign In / Providers → Email**: disattiva **Confirm email**. Così dopo la registrazione si accede subito, come nello scenario S1.
4. **Project Settings → API Keys**: copia il Project URL e la chiave *publishable* (o la *anon* legacy).

### 2. Groq
Crea una API key su [console.groq.com](https://console.groq.com). Inizia con `gsk_`.

### 3. Chiavi nell'app
Apri `lib/config.dart` e sostituisci i tre segnaposto.

### 4. Dipendenze
Le cartelle `android/` e `ios/` sono già nel repository, con i permessi necessari (Internet, fotocamera, foto) e il codice nativo per salvare file in Download su Android.

```bash
flutter pub get
```

Solo se le cartelle native mancassero (per esempio in una copia del solo codice Dart), si rigenerano con `bash setup_piattaforme.sh` (macOS / Linux). Dopo averlo eseguito, su Android va riportato il salvataggio in Download in `MainActivity.kt`, come nel repository.

### 5. Esecuzione
```bash
flutter devices        # elenca telefono/simulatore collegati
flutter run            # oppure flutter run -d <id-dispositivo>
```
- **Android:** attiva *Opzioni sviluppatore → Debug USB* sul telefono.
- **iOS (serve un Mac con Xcode):** apri `ios/Runner.xcworkspace` in Xcode. In *Runner → Signing & Capabilities* scegli il tuo *Team* (va bene l'Apple ID gratuito) e, se serve, cambia il Bundle Identifier. Sul telefono abilita la *Modalità sviluppatore* e, al primo avvio, autorizza lo sviluppatore in *Impostazioni → Generali → VPN e gestione dispositivi*.
- Sul **simulatore iOS** e sull'**emulatore Android** non c'è una fotocamera utile: usa il pulsante **"Simula la scansione"**.
- Il salvataggio diretto in Download su Android richiede **Android 10 o superiore**.

## Come provare gli scenari

**S1 – Curatore: digitalizzare un'opera e generare il QR**
C1 "Registra il museo" → C2 compila i campi e "Crea account" → si torna a C1 → "Accedi" → C3 "+ Nuova opera" → C5 compila la scheda, carica l'immagine e "Salva scheda" → l'opera compare in C3 → apri l'opera → C4 "QR code" → C6 "Scarica PNG" o "Stampa PDF". Su Android il PNG va in Download, con un pulsante CONDIVIDI; su iOS si apre il menu di condivisione.

**S2 – Visitatore: scansionare e chiedere al chatbot**
C1 "Apri la guida e scansiona un QR" → V1 inquadra il QR (oppure "Simula la scansione") → V2 scheda, "Utile" → "Chiedi al chatbot" → V3 domanda presente nella scheda, poi "Utile" → domanda NON presente nella scheda: il chatbot risponde che l'informazione non è presente.

> Per la demo conviene stampare il PDF del QR o mostrarlo sullo schermo di un secondo telefono e inquadrarlo.

**S3 – Curatore: consultare, aggiornare e uscire**
C3 apri l'opera → C4: percentuali, domande frequenti con riassunto (generate da Groq) e storico delle domande, a pagine da 20, con filtri (Tutte, Info mancante, Non utili, Non valutate), ordine dal più o meno recente ed esportazione in CSV. Le domande fuori scheda sono segnate in arancione con "Informazione mancante" → "Modifica scheda" → aggiungi l'informazione mancante e "Salva scheda" → torna a C3 e tocca "Esci" → si torna a C1.

## Struttura

| File | Contenuto |
|---|---|
| `lib/main.dart` | Avvio, tema, `AuthGate` (C1 senza sessione, C3 con sessione) |
| `lib/curatore.dart` | C1 Accesso, C2 Registrazione, C3 Catalogo, C4 Analisi, C5 Scheda, C6 QR |
| `lib/visitatore.dart` | V1 Scansione, V2 Scheda, V3 Chatbot |
| `lib/groq.dart` | Prompt del chatbot (solo scheda) e analisi delle domande frequenti |
| `lib/common.dart` | Client Supabase e widget condivisi |
| `lib/config.dart` | Chiavi Supabase e Groq (segnaposto da sostituire) |
| `android/.../MainActivity.kt` | Codice nativo Android: salva PNG e CSV in Download |
| `supabase/setup.sql` | Tabelle, permessi e bucket immagini |

**Scelte di semplificazione:**
- Il QR contiene solo l'id (uuid) dell'opera.
- Nome e città del museo sono salvati nei metadati dell'utente Supabase.
- La scheda viene sovrascritta a ogni modifica (`updated_at`), senza storico delle versioni.
- Il chatbot riceve una domanda alla volta e non ricorda le precedenti.
- L'esportazione CSV usa il separatore `;` e contiene tutte le domande del filtro attivo.
- Le domande frequenti vengono ricalcolate con Groq ogni volta che si apre C4 (pulsante ↻ per aggiornare).

## Problemi comuni
- **Errore Groq 401**: la chiave in `config.dart` è sbagliata. **429**: troppe richieste, aspetta qualche secondo.
- **Non riesco ad accedere dopo la registrazione**: la conferma email è ancora attiva (passo 1.3).
- **Errori "permission denied" / RLS**: lo script `setup.sql` non è stato eseguito per intero.
- **iOS: errore sulla versione minima durante `pod install`**: in Xcode imposta *Minimum Deployments* a iOS 15.5 (lo script lo fa già).
- **Android: errore su `minSdk`**: in `android/app/build.gradle.kts` sostituisci `minSdk = flutter.minSdkVersion` con `minSdk = 24`.

## Prossime iterazioni (fuori dalla demo)
- Chiamata a Groq spostata in una Supabase Edge Function, con la chiave lato server.
- Policy RLS vere: il curatore modifica solo le proprie opere e il visitatore può solo leggere e votare.
- Accesso anonimo di Supabase per il visitatore (sessione, niente voti doppi, metriche per sessione).
- R15 lingua del visitatore, R16 metriche chiave.
