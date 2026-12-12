#!/usr/bin/env bash
# Genera le cartelle ios/ e android/ e aggiunge i permessi che servono all'app.
# Uso (macOS o Linux, dalla cartella del progetto):  bash setup_piattaforme.sh
# Su Windows: esegui solo "flutter create" e fai a mano i passi del README.
set -e
cd "$(dirname "$0")"

echo "==> flutter create (crea solo i file mancanti, non tocca lib/)"
flutter create --org it.ema --project-name guida_museale --platforms=ios,android .

# Il test di esempio creato da Flutter si riferisce a una MyApp che non esiste
if [ -f test/widget_test.dart ] && grep -q "MyApp" test/widget_test.dart; then
  rm test/widget_test.dart
fi

# ---------------- Android ----------------
MANIFEST=android/app/src/main/AndroidManifest.xml
if ! grep -q "android.permission.INTERNET" "$MANIFEST"; then
  echo "==> Android: permesso INTERNET (serve anche in release)"
  perl -0pi -e 's/(\n\s*<application)/\n    <uses-permission android:name="android.permission.INTERNET"\/>$1/' "$MANIFEST"
fi
# La fotocamera la dichiara gia' il pacchetto mobile_scanner.

# ---------------- iOS ----------------
PLIST=ios/Runner/Info.plist
add_plist_key () {
  local key="$1"; local value="$2"
  if ! grep -q "<key>$key</key>" "$PLIST"; then
    echo "==> iOS: $key"
    perl -0pi -e "s#</dict>\s*</plist>#\t<key>$key</key>\n\t<string>$value</string>\n</dict>\n</plist>#" "$PLIST"
  fi
}
add_plist_key NSCameraUsageDescription "Serve per inquadrare il QR code accanto alle opere."
add_plist_key NSPhotoLibraryUsageDescription "Serve per scegliere l'immagine dell'opera."
add_plist_key NSPhotoLibraryAddUsageDescription "Serve per salvare il QR code nelle foto."

# mobile_scanner 7 richiede una versione minima di iOS piu' alta del default
echo "==> iOS: deployment target 15.5"
perl -pi -e 's/IPHONEOS_DEPLOYMENT_TARGET = [0-9.]+;/IPHONEOS_DEPLOYMENT_TARGET = 15.5;/g' ios/Runner.xcodeproj/project.pbxproj
if [ -f ios/Podfile ]; then
  perl -pi -e "s/^#?\s*platform :ios, '[0-9.]+'/platform :ios, '15.5'/" ios/Podfile
fi

echo "==> flutter pub get"
flutter pub get

echo
echo "Fatto. Ora inserisci le chiavi in lib/config.dart e lancia: flutter run"
