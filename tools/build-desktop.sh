#!/usr/bin/env bash
# Atlante - build desktop (Linux e macOS): binario release e pacchetto da distribuire in dist-open/.
#   Linux: dist-open/linux-<arch>/ e atlante-<versione>-linux-<arch>.tar.gz
#   macOS: dist-open/macos-universal/Atlante.app (Apple Silicon + Intel) e atlante-<versione>-macos-universal.zip
# Uso: tools/build-desktop.sh
#   FIRMA="Developer ID Application: ..."  firma il bundle macOS (altrimenti firma locale "ad hoc")
#   NOTARIZZA=<profilo notarytool>         lo invia anche ad Apple; richiede FIRMA
# Pacchetti di sistema per Linux: packaging/README.md.
set -euo pipefail

RADICE="$(cd "$(dirname "$0")/.." && pwd)"
cd "$RADICE"

[ -f assets/atlante.pack ] || { echo "Errore: assets/atlante.pack mancante (vedi README.md)." >&2; exit 1; }
command -v cargo >/dev/null || { echo "Errore: cargo non trovato (https://rustup.rs)." >&2; exit 1; }
VERSIONE="$(sed -n 's/^version = "\(.*\)"/\1/p' crates/atlante-app/Cargo.toml | head -1)"

licenze() {
  mkdir -p "$1/licenze"
  cp LICENSE-DATA.md README.md "$1/"
  cp assets/fonts/*-OFL.txt data/curated/credits.json "$1/licenze/"
  if [ -f LICENSE ]; then cp LICENSE "$1/"; fi
}

linux() {
  local arch nome out
  arch="$(uname -m)"; nome="atlante-$VERSIONE-linux-$arch"; out="dist-open/linux-$arch"
  cargo build --release -p atlante-app --bin atlante
  rm -rf "$out"; mkdir -p "$out"
  cp target/release/atlante "$out/atlante"
  cp assets/atlante.pack "$out/atlante.pack"      # ha la precedenza sul pack incorporato
  cp packaging/linux/atlante.desktop packaging/linux/installa.sh "$out/"
  cp assets/branding/atlante-icon.svg "$out/atlante.svg"
  chmod 755 "$out/atlante" "$out/installa.sh"
  licenze "$out"
  tar -C dist-open --transform "s,^linux-$arch,$nome," --owner=0 --group=0 -czf "dist-open/$nome.tar.gz" "linux-$arch"
  (cd dist-open && sha256sum "$nome.tar.gz" > "$nome.tar.gz.sha256")
  echo "Pronto: dist-open/$nome.tar.gz"
}

macos() {
  local nome out app icone t
  nome="atlante-$VERSIONE-macos-universal"; out="dist-open/macos-universal"; app="$out/Atlante.app"
  export MACOSX_DEPLOYMENT_TARGET=11.0
  for t in aarch64-apple-darwin x86_64-apple-darwin; do
    cargo build --release -p atlante-app --bin atlante --target "$t"
  done
  rm -rf "$out"; mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
  lipo -create target/{aarch64,x86_64}-apple-darwin/release/atlante -output "$app/Contents/MacOS/atlante"
  sed "s/@VERSIONE@/$VERSIONE/g" packaging/macos/Info.plist > "$app/Contents/Info.plist"
  icone="$(mktemp -d)/Atlante.iconset"; mkdir -p "$icone"
  for t in 16 32 128 256 512; do
    sips -s format png -z $t $t assets/branding/atlante-icon.png --out "$icone/icon_${t}x${t}.png" >/dev/null
    sips -s format png -z $((t * 2)) $((t * 2)) assets/branding/atlante-icon.png --out "$icone/icon_${t}x${t}@2x.png" >/dev/null
  done
  iconutil -c icns "$icone" -o "$app/Contents/Resources/Atlante.icns"
  if [ -n "${FIRMA:-}" ]; then
    codesign --force --options runtime --timestamp --sign "$FIRMA" "$app"
  else
    codesign --force --sign - "$app"
  fi
  codesign --verify --strict "$app"
  if [ -n "${NOTARIZZA:-}" ]; then
    ditto -c -k --keepParent "$app" "$out/invio.zip"
    xcrun notarytool submit "$out/invio.zip" --keychain-profile "$NOTARIZZA" --wait
    xcrun stapler staple "$app"
    rm "$out/invio.zip"
  fi
  licenze "$out"
  rm -rf "dist-open/$nome"; cp -R "$out" "dist-open/$nome"
  (cd dist-open && rm -f "$nome.zip" && ditto -c -k --keepParent "$nome" "$nome.zip" && shasum -a 256 "$nome.zip" > "$nome.zip.sha256")
  rm -rf "dist-open/$nome"
  echo "Pronto: dist-open/$nome.zip"
}

case "$(uname -s)" in
  Linux)  linux ;;
  Darwin) macos ;;
  *) echo "Sistema non supportato da questo script: $(uname -s)" >&2; exit 1 ;;
esac
