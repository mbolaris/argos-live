#!/usr/bin/env bash
set -euo pipefail
ROOT=/mnt/argos-archive
SECOND=/mnt/argos-archive2
if ! mountpoint -q "$ROOT"; then
  echo "Archive SSD is not mounted at $ROOT" >&2
  exit 1
fi
FOLDERS=("$ROOT/zim" "$ROOT/maps")
# The second drive only adds books, so the archive still opens without it.
if mountpoint -q "$SECOND" && [[ -d "$SECOND/zim" ]]; then
  FOLDERS+=("$SECOND/zim")
fi
mapfile -t ZIMS < <(find "${FOLDERS[@]}" -type f -name '*.zim' -print | sort)
if ((${#ZIMS[@]} == 0)); then
  echo "No checksum-verified ZIM files are ready yet." >&2
  exit 1
fi
echo "Serving ${#ZIMS[@]} verified ZIM archive file(s) at http://127.0.0.1:8080"
echo "Press Ctrl+C to stop the local read-only server."
exec /usr/bin/kiwix-serve --address 127.0.0.1 --port 8080 --threads 2 "${ZIMS[@]}"
