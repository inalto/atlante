#!/usr/bin/env bash
# Renders the full UI screenshot matrix with the headless `--shot` mode.
#
#   tools/shots-matrix.sh [output-dir] [filter]
#
# Output: build-data/ui-shots/final/<size>_<theme>_<name>.png
# Sizes: phone 390x844 pt @2x, tablet 820x1180 @1x, desk 1440x900 @1x.
# `filter` (optional) is a substring: only shots whose name contains it run.
# Needs a release build: cargo build --release -p atlante-app
# ATLANTE_BIN=<path> uses another binary (e.g. a build in a separate
# CARGO_TARGET_DIR while target/release/atlante.exe is running).
set -u
cd "$(dirname "$0")/.."
OUT="${1:-build-data/ui-shots/final}"
FILTER="${2:-}"
BIN="${ATLANTE_BIN:-target/release/atlante}"
[ -x "$BIN.exe" ] && BIN="$BIN.exe"
mkdir -p "$OUT"
FAILS=0

# shot <name> <size> <theme> [env assignments...] -- [atlante args...]
shot() {
  local name="$1" size="$2" theme="$3"; shift 3
  local envs=()
  while [ "$#" -gt 0 ] && [ "$1" != "--" ]; do envs+=("$1"); shift; done
  [ "$#" -gt 0 ] && shift
  local file="${size}_${theme}_${name}"
  if [ -n "$FILTER" ] && [[ "$file" != *"$FILTER"* ]]; then return; fi
  local geo
  case "$size" in
    phone) geo=(--size 780x1688 --scale 2) ;;
    tablet) geo=(--size 820x1180 --scale 1) ;;
    desk) geo=(--size 1440x900 --scale 1) ;;
  esac
  if ! env "${envs[@]}" "$BIN" --shot "$OUT/$file.png" "${geo[@]}" --theme "$theme" "$@" >/dev/null; then
    echo "ERRORE: $file" >&2
    FAILS=$((FAILS + 1))
  else
    echo "ok $file"
  fi
}

# Quiz to the final score: 10 questions, alternating first and second option.
QUIZ_ALL="start:a"
for i in 1 2 3 4 5 6 7 8 9 10; do QUIZ_ALL="$QUIZ_ALL;pick:$((i % 2));verify;next"; done

for size in phone tablet desk; do
  for theme in dark light; do
    shot explore "$size" "$theme" --
    shot muscolo "$size" "$theme" -- --select "biceps brachii"
    shot isolato_inserzioni "$size" "$theme" -- --select "biceps brachii" --script "isolate;attachments:on;focus"
    shot movimento "$size" "$theme" -- --script "movement:elbow/elbow_flexion"
    shot cerca "$size" "$theme" -- --script "search:bicip"
    shot profondo_diaframma "$size" "$theme" -- --script "open:diaphragm;wait:30"
    shot senza_modello "$size" "$theme" -- --script "open:psoas minor;wait:10"
    shot cerca_vuoto "$size" "$theme" -- --script "search:xyzqw"
    shot sfoglia_sistemi "$size" "$theme" ATLANTE_SFOGLIA="sistemi:Muscoli" -- --screen sfoglia
    shot sfoglia_regioni "$size" "$theme" -- --script "tab:regioni"
    shot sfoglia_articolazione "$size" "$theme" ATLANTE_SFOGLIA="movimenti:elbow" -- --script "tab:movimenti"
    shot sfoglia_movimento "$size" "$theme" ATLANTE_SFOGLIA="movimenti:elbow/elbow_flexion" -- --script "tab:movimenti"
    shot preferiti_vuoto "$size" "$theme" -- --script "tab:preferiti"
    shot preferiti "$size" "$theme" -- --script "select:biceps brachii;fav;select:deltoid;fav;select:gluteus maximus;fav;select:diaphragm;fav;select:gastrocnemius;fav;tab:preferiti"
    shot quiz_livello "$size" "$theme" ATLANTE_STUDIO_DEMO="level:i" -- --script "tab:quiz"
    shot quiz_domanda "$size" "$theme" ATLANTE_STUDIO_DEMO="start:a" -- --script "tab:quiz"
    shot quiz_risposta "$size" "$theme" ATLANTE_STUDIO_DEMO="start:a;pick:1;verify" -- --script "tab:quiz"
    shot quiz_punteggio "$size" "$theme" ATLANTE_STUDIO_DEMO="$QUIZ_ALL" -- --script "tab:quiz;wait:40"
    shot altro_impostazioni "$size" "$theme" -- --script "tab:impostazioni"
    shot altro_glossario "$size" "$theme" -- --script "tab:glossario"
    shot altro_crediti "$size" "$theme" -- --script "tab:crediti"
    # Structures added from open data (split parts, capsules, organ groups).
    shot nuovo_interossei_mano "$size" "$theme" -- --script "open:dorsal interossei muscles of hand;isolate;select:first dorsal interosseous of hand;focus;wait:30"
    shot nuovo_capsula_mcf "$size" "$theme" -- --script "open:articular capsule of metacarpophalangeal joint of index finger;wait:30"
    shot nuovo_lungo_collo "$size" "$theme" -- --script "open:longus colli;isolate;select:vertical part of longus colli;wait:30"
    shot nuovo_ginocchio_legamenti "$size" "$theme" ATLANTE_SFOGLIA="movimenti:knee" -- --script "tab:movimenti"
    shot nuovo_cuore "$size" "$theme" -- --script "open:heart;wait:30"
  done
done
for theme in dark light; do
  shot caricamento phone "$theme" -- --loading
  shot testo200_muscolo phone "$theme" -- --select "biceps brachii" --script "textscale:2;sheet:full"
  shot testo200_sfoglia phone "$theme" ATLANTE_SFOGLIA="movimenti:elbow/elbow_flexion" -- --script "textscale:2;tab:movimenti"
  shot testo200_impostazioni phone "$theme" -- --script "textscale:2;tab:impostazioni"
  shot testo200_esplora phone "$theme" -- --script "textscale:2"
  shot testo200_quiz_livello phone "$theme" ATLANTE_STUDIO_DEMO="level:i" -- --script "textscale:2;tab:quiz"
  shot testo200_cerca phone "$theme" -- --script "textscale:2;search:bicip"
  shot testo200_crediti phone "$theme" ATLANTE_CREDITI=licenze -- --script "textscale:2;tab:crediti"
done
echo "errori: $FAILS"
exit "$FAILS"
