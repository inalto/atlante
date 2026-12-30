#!/bin/sh
# Installa Atlante per l'utente corrente in ~/.local (nessun permesso di amministratore).
# Per toglierlo: sh installa.sh --rimuovi
set -eu
QUI="$(cd "$(dirname "$0")" && pwd)"
DATI="${XDG_DATA_HOME:-$HOME/.local/share}"
APP="$DATI/atlante"
VOCE="$DATI/applications/atlante.desktop"
ICONA="$DATI/icons/hicolor/scalable/apps/atlante.svg"
if [ "${1:-}" = "--rimuovi" ]; then
  rm -f "$APP/atlante" "$APP/atlante.pack" "$VOCE" "$ICONA"
  rmdir "$APP" 2>/dev/null || true
  echo "Atlante rimosso."
  exit 0
fi
mkdir -p "$APP" "$(dirname "$VOCE")" "$(dirname "$ICONA")"
cp "$QUI/atlante" "$QUI/atlante.pack" "$APP/"
chmod 755 "$APP/atlante"
cp "$QUI/atlante.svg" "$ICONA"
sed "s|^Exec=.*|Exec=\"$APP/atlante\"|" "$QUI/atlante.desktop" > "$VOCE"
echo "Atlante installato: cercalo nel menu delle applicazioni, oppure avvia $APP/atlante"
