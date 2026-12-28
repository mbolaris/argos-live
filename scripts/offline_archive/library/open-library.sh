#!/usr/bin/env bash
# Open the Argos Library, starting the book server and the library if needed.
# Use --no-open to start them without a browser window.
set -euo pipefail
ARCHIVE=/mnt/argos-archive
URL=http://127.0.0.1:8090/
STATE="${XDG_STATE_HOME:-$HOME/.local/state}/argos-live/library"

fail() {
  echo "$1" >&2
  if [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]] && command -v zenity >/dev/null; then
    zenity --error --title='Argos Library' --text="$1" || true
  fi
  exit 1
}
answers() { /usr/bin/curl -fsS --noproxy '*' --max-time 3 -o /dev/null "$1" 2>/dev/null; }
start() { # name, address, command...
  local name=$1 address=$2
  shift 2
  answers "$address" && return
  setsid nohup "$@" >>"$STATE/$name.log" 2>&1 </dev/null &
  for _ in $(seq 1 60); do
    sleep 0.5
    if answers "$address"; then return; fi
  done
  fail "The $name did not start. Details are in $STATE/$name.log"
}

mountpoint -q "$ARCHIVE" || fail 'The archive drive is not connected.'
mkdir -p "$STATE"
# Kiwix lists its books once, when it starts. Restart it if a newer book has arrived,
# or if the second drive was connected or removed since.
BOOKS=$(pgrep -o -u "$(id -u)" -f '^/usr/bin/kiwix-serve .*--port 8080 ' || true)
if [[ -n "$BOOKS" ]]; then
  SINCE=$(($(date +%s) - $(ps -o etimes= -p "$BOOKS")))
  FOLDERS=()
  for folder in "$ARCHIVE/zim" "$ARCHIVE/maps" /mnt/argos-archive2/zim; do
    if [[ -d "$folder" ]]; then FOLDERS+=("$folder"); fi
  done
  loaded() { tr '\0' '\n' <"/proc/$BOOKS/cmdline" | grep '\.zim$' | sort; }
  if [[ -n "$(find "${FOLDERS[@]}" -name '*.zim' -newerct "@$SINCE" -print -quit 2>/dev/null)" ]] ||
    ! cmp -s <(loaded) <(find "${FOLDERS[@]}" -type f -name '*.zim' -print 2>/dev/null | sort); then
    kill "$BOOKS"
    while kill -0 "$BOOKS" 2>/dev/null; do sleep 0.2; done
  fi
fi
start 'book server' http://127.0.0.1:8080/catalog/v2/entries "$ARCHIVE/software/start-kiwix-archive.sh"
start 'library' "$URL" /usr/bin/python3 -B "$ARCHIVE/software/library/argos_library.py"
[[ "${1:-}" == --no-open ]] || exec /usr/bin/firefox --new-tab "$URL"
