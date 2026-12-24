#!/usr/bin/env bash
# Configura ios/Runner/Info.plist per la comunicazione con il backend locale (E0).
#
# Aggiunge:
#   NSAppTransportSecurity > NSAllowsLocalNetworking = true
#       iOS blocca per impostazione predefinita le connessioni http:// (ATS).
#       Questa eccezione NON apre http verso Internet: vale solo per indirizzi
#       IP, nomi *.local e rete locale. Il resto resta protetto.
#   NSLocalNetworkUsageDescription
#       Testo del permesso "Rete locale" che iOS mostra al primo accesso.
#
# Uso (dalla radice del progetto Flutter):  bash scripts/configure_ios.sh
# È idempotente: si può rieseguire senza duplicare nulla.

set -euo pipefail

PLIST="ios/Runner/Info.plist"
PB="/usr/libexec/PlistBuddy"

if [ ! -f "$PLIST" ]; then
  echo "Errore: $PLIST non trovato. Esegui lo script dalla radice del progetto Flutter." >&2
  exit 1
fi
if [ ! -x "$PB" ]; then
  echo "Errore: PlistBuddy non disponibile (serve macOS)." >&2
  exit 1
fi

DESC="EMA usa la rete locale per collegarsi al server di sviluppo sul tuo Mac."

# NSAppTransportSecurity
if ! "$PB" -c "Print :NSAppTransportSecurity" "$PLIST" >/dev/null 2>&1; then
  "$PB" -c "Add :NSAppTransportSecurity dict" "$PLIST"
fi
if "$PB" -c "Print :NSAppTransportSecurity:NSAllowsLocalNetworking" "$PLIST" >/dev/null 2>&1; then
  "$PB" -c "Set :NSAppTransportSecurity:NSAllowsLocalNetworking true" "$PLIST"
else
  "$PB" -c "Add :NSAppTransportSecurity:NSAllowsLocalNetworking bool true" "$PLIST"
fi

# NSLocalNetworkUsageDescription
if "$PB" -c "Print :NSLocalNetworkUsageDescription" "$PLIST" >/dev/null 2>&1; then
  "$PB" -c "Set :NSLocalNetworkUsageDescription $DESC" "$PLIST"
else
  "$PB" -c "Add :NSLocalNetworkUsageDescription string $DESC" "$PLIST"
fi

echo "Info.plist aggiornato. Verifica:"
"$PB" -c "Print :NSAppTransportSecurity" "$PLIST"
"$PB" -c "Print :NSLocalNetworkUsageDescription" "$PLIST"
plutil -lint "$PLIST"
