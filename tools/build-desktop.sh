#!/usr/bin/env bash
# Atlante - build desktop (Linux e macOS): binario release + pack + licenze in dist-open/<piattaforma>/.
# Uso: tools/build-desktop.sh [--target TRIPLA]
# NON TESTATO su Linux/macOS (sviluppato su Windows). Vedi README.md per i pacchetti di sistema.
set -euo pipefail

RADICE="$(cd "$(dirname "$0")/.." && pwd)"
cd "$RADICE"

TARGET=""
if [ "${1:-}" = "--target" ]; then TARGET="${2:?manca la tripla}"; fi

case "$(uname -s)" in
  Linux)  PIATTAFORMA="linux-$(uname -m)" ;;
  Darwin) PIATTAFORMA="macos-$(uname -m)" ;;
  *) echo "Sistema non supportato da questo script: $(uname -s)" >&2; exit 1 ;;
esac

[ -f assets/atlante.pack ] || { echo "Errore: assets/atlante.pack mancante (vedi README.md)." >&2; exit 1; }
command -v cargo >/dev/null || { echo "Errore: cargo non trovato (https://rustup.rs)." >&2; exit 1; }

if [ -n "$TARGET" ]; then
  cargo build --release -p atlante-app --bin atlante --target "$TARGET"
  BIN="target/$TARGET/release/atlante"
else
  cargo build --release -p atlante-app --bin atlante
  BIN="target/release/atlante"
fi

OUT="dist-open/$PIATTAFORMA"
rm -rf "$OUT"
mkdir -p "$OUT"
cp "$BIN" "$OUT/atlante"
cp assets/atlante.pack "$OUT/atlante.pack"      # ha la precedenza sul pack incorporato
cp LICENSE-DATA.md README.md "$OUT/"
mkdir -p "$OUT/licenze"
cp assets/fonts/*-OFL.txt "$OUT/licenze/"
cp data/curated/credits.json "$OUT/licenze/credits.json"
[ -f LICENSE ] && cp LICENSE "$OUT/" || true

if [ "$(uname -s)" = "Linux" ]; then
  cp packaging/linux/atlante.desktop "$OUT/"
fi

echo "Pronto: $OUT"
ls -lh "$OUT"
