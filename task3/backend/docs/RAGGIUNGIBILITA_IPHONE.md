# Raggiungibilità del server dall'iPhone (verifica anticipata)

Scopo: scoprire PRIMA di scrivere l'app Flutter se l'iPhone riesce a parlare con il server sul Mac. Se qualcosa non va, meglio saperlo ora.

## Procedura (da fare sul tuo Mac e sul tuo iPhone)
1. Mac e iPhone sulla **stessa rete Wi-Fi** (non una rete ospiti con "isolamento client" e non due reti diverse).
2. Sul Mac, nella cartella del backend, con `.env` configurato (vedi `README.md`):
   `uvicorn app.main:app --host 0.0.0.0 --port 8000`
   (`--host 0.0.0.0` è indispensabile: senza, il server ascolta solo `localhost` e dall'iPhone non si raggiunge.)
3. Trova l'IP del Mac: *Impostazioni di Sistema → Wi-Fi → Dettagli* (oppure `ipconfig getifaddr en0`). Esempio: `192.168.1.20`.
4. Dal browser **Safari dell'iPhone** apri `http://192.168.1.20:8000/api/health`. Atteso: `{"status":"ok"}`. Poi `http://192.168.1.20:8000/api/jobs` (atteso `[]` o l'elenco).
5. Se non risponde: firewall di macOS (consenti le connessioni in ingresso per Python), VPN attive, rete con isolamento dei dispositivi.

## Prova dell'invio di un PDF (Fase D, da fare PRIMA della Fase E)
L'invio di un curriculum e' una richiesta `multipart/form-data` piu' pesante delle precedenti: conviene provarla dall'iPhone prima di scrivere l'app.
1. Avvia il server con dati temporanei: `DATABASE_URL=sqlite:///./live.db UPLOAD_DIR=./live_uploads uvicorn app.main:app --host 0.0.0.0 --port 8000`.
2. Pubblica un annuncio (dal Mac, dalla pagina `http://<IP-del-Mac>:8000/docs`, con `Authorize` dopo la registrazione e il login).
3. Dall'iPhone apri `http://<IP-del-Mac>:8000/docs` in Safari, scegli `POST /api/jobs/{job_id}/applications`, `Try it out`, compila nome, cognome, email e scegli un **PDF fittizio** dall'app File, poi `Execute`. Atteso: 201.
4. Prova anche un file non PDF (atteso 415) e un PDF oltre `MAX_CV_BYTES` (atteso 413).
5. Sul Mac controlla che il file sia in `live_uploads/` (un solo file per candidatura) e che il download dalla pagina `/docs` con il token dell'azienda restituisca il PDF.
Se Safari non riesce a scegliere il file o l'invio non parte, annota il messaggio: e' un'informazione preziosa per la Fase E.

## Cosa non fare
- **Non disattivare in blocco App Transport Security (ATS)** di iOS (`NSAllowsArbitraryLoads`). Se l'app Flutter su iPhone deve usare HTTP in chiaro verso il Mac, aggiungi in `ios/Runner/Info.plist` solo un'eccezione limitata a rete locale, per esempio `NSAppTransportSecurity` con `NSAllowsLocalNetworking = true` (consente le connessioni a indirizzi IP e a `.local`, lasciando ATS attivo per il resto). Verifica sulla documentazione Apple aggiornata prima di consegnare.
- Non esporre il server su Internet. HTTP in chiaro solo in ambiente didattico controllato, con **dati e curriculum fittizi**: password e token viaggiano non cifrati.
- Non pubblicare `.env`, `JWT_SECRET`, `bacheca.db` o i file caricati.

## Verificato dallo studente sulla versione CONSOLIDATA (`ema_fase_d_final`, Mac con Python 3.14.6)
- Test automatici offline e live tutti superati.
- Registrazione e login di un'azienda fittizia e pubblicazione di un annuncio (con `scripts/prepara_prova.py`).
- Server avviato con `--host 0.0.0.0`; **Safari su iPhone reale** raggiunge il server e invia un PDF dalla pagina `/docs`: risposta **201**.
- Curriculum salvato con nome generato dal server, permessi **0600**, dimensione **185520 byte**; cartella dei curriculum creata dal server con permessi **0700**.
- **Rifiuto D1 in prova manuale**: un secondo server con la stessa base dati e una cartella preesistente con permessi **0755** risponde **503** alla candidatura, scrive nel log il motivo e il rimedio (`chmod 700`), non modifica la cartella e non scrive alcun file.
- **Download autorizzato** dal Mac con risposta **200** e intestazioni del download verificate (`content-type`, `content-length`, `content-disposition: attachment`, `cache-control: no-store`, `x-content-type-options: nosniff`).

## Verificato dallo studente sulla versione PRECEDENTE (`ema_fase_d`)
- Invio di un PDF da Safari su iPhone (201), salvataggio con permessi 0600 e dimensione 185520 byte, download autorizzato con 200 e intestazioni corrette; Foreign Key SQLite e `PRAGMA foreign_key_check` senza violazioni (verifica manuale non ripetuta sulla versione consolidata).

## Politica sui permessi della cartella dei curriculum (macOS e Linux)
Il server accetta `UPLOAD_DIR` solo se: non è un collegamento simbolico, è una cartella, appartiene all'utente che esegue il server e il proprietario deve avere rwx (lettura, scrittura, attraversamento) e gruppo e altri nessun accesso, cioè in pratica esattamente 0700. Altrimenti risponde 503 e scrive il motivo nel log; non modifica mai i permessi di una cartella esistente (correggi tu: `chmod 700 <cartella>`). Su Windows i permessi POSIX non hanno significato e non vengono controllati.

- **Safari non è l'app Flutter**: queste prove NON dimostrano il funzionamento dell'app, di ATS né di una connessione HTTP dall'app. I rifiuti 415 e 413 dall'iPhone non sono stati provati a mano (solo test automatici).

## Cosa è stato verificato davvero e cosa no
- **Verificato (nel sandbox di sviluppo, Linux)**: avviato con `--host 0.0.0.0`, il server risponde con 200 su `/api/health` e `[]` su `/api/jobs` quando lo si chiama dall'indirizzo di rete della macchina (non da `localhost`); avviato **senza** `--host`, la stessa chiamata non si connette.
- **NON verificato**: app Flutter, App Transport Security (ATS) e HTTP in chiaro dall'app, firewall e isolamento dei dispositivi su reti diverse da quella di prova, rifiuti 415 e 413 dall'iPhone, e la versione con le correzioni D1-D5 (sia sul Mac sia dall'iPhone). Nel sandbox l'invio è provato solo con un client HTTP, non con un telefono.
