#!/usr/bin/env bash
# Atlante - build iOS (staticlib Rust + progetto Xcode generato da XcodeGen).
#
# *** NON TESTATO: durante lo sviluppo non era disponibile nessun Mac. ***
# Richiede macOS con Xcode (e licenza accettata), rustup e xcodegen (brew install xcodegen).
#
# Uso:  tools/build-ios.sh [sim|device|both]     (predefinito: both)
#       DEVELOPMENT_TEAM=XXXXXXXXXX tools/build-ios.sh device   # per firmare su dispositivo
set -euo pipefail

MODO="${1:-both}"
RADICE="$(cd "$(dirname "$0")/.." && pwd)"

errore() { echo "Errore: $*" >&2; exit 1; }

[ "$(uname -s)" = "Darwin" ] || errore "la build iOS richiede macOS con Xcode."
command -v xcodebuild >/dev/null || errore "xcodebuild non trovato: installa Xcode e le Command Line Tools."
command -v rustup >/dev/null || errore "rustup non trovato: vedi https://rustup.rs"
command -v xcodegen >/dev/null || errore "xcodegen non trovato: brew install xcodegen"

cd "$RADICE"
[ -f assets/atlante.pack ] || errore "assets/atlante.pack mancante (vedi README.md, 'Ricostruire il pack')."

rustup target add aarch64-apple-ios aarch64-apple-ios-sim

if [ "$MODO" = "sim" ] || [ "$MODO" = "both" ]; then
  echo "== cargo build: simulatore (aarch64-apple-ios-sim)"
  cargo build --release -p atlante-app --lib --target aarch64-apple-ios-sim
fi
if [ "$MODO" = "device" ] || [ "$MODO" = "both" ]; then
  echo "== cargo build: dispositivo (aarch64-apple-ios)"
  cargo build --release -p atlante-app --lib --target aarch64-apple-ios
fi

echo "== xcodegen"
( cd ios && xcodegen generate )

if [ "$MODO" = "sim" ] || [ "$MODO" = "both" ]; then
  echo "== xcodebuild: simulatore"
  xcodebuild -project ios/Atlante.xcodeproj -scheme Atlante -configuration Release \
    -sdk iphonesimulator -arch arm64 -derivedDataPath ios/build \
    CODE_SIGNING_ALLOWED=NO build
  echo "App simulatore: ios/build/Build/Products/Release-iphonesimulator/Atlante.app"
  echo "Installa e avvia:  xcrun simctl install booted <Atlante.app> && xcrun simctl launch booted app.atlante.anatomia"
fi
if [ "$MODO" = "device" ] || [ "$MODO" = "both" ]; then
  if [ -n "${DEVELOPMENT_TEAM:-}" ]; then
    echo "== xcodebuild: dispositivo"
    xcodebuild -project ios/Atlante.xcodeproj -scheme Atlante -configuration Release \
      -sdk iphoneos -derivedDataPath ios/build -allowProvisioningUpdates \
      DEVELOPMENT_TEAM="$DEVELOPMENT_TEAM" build
  else
    echo "Dispositivo: imposta DEVELOPMENT_TEAM per firmare, oppure apri ios/Atlante.xcodeproj in Xcode."
  fi
fi
