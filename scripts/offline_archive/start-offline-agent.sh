#!/usr/bin/env bash
set -euo pipefail
ARCHIVE=/mnt/argos-archive
BASE="$ARCHIVE/software/openclaw/offline"
NODE="$ARCHIVE/software/nodejs/v26.14.0-linux-x64/node-v26.14.0-linux-x64/bin/node"
CLI="$ARCHIVE/software/openclaw/2026.12.5/node_modules/openclaw/openclaw.mjs"
if ! mountpoint -q "$ARCHIVE" || [[ ! -f "$ARCHIVE/models/ollama-store-argos-20261209/.argos-storage-id" ]]; then
  echo "Archive SSD not mounted or archive identity marker is missing." >&2; exit 1
fi
for path in "$NODE" "$CLI" "$BASE/openclaw.json" "$ARCHIVE/software/offline-kiwix-mcp.py"; do
  [[ -f "$path" ]] || { echo "Missing archive component: $path" >&2; exit 1; }
done
export OPENCLAW_HOME="$BASE/home"
export OPENCLAW_STATE_DIR="$BASE/state"
export OPENCLAW_CONFIG_PATH="$BASE/openclaw.json"
export OPENCLAW_WORKSPACE_DIR="$BASE/workspace"
export OPENCLAW_PROFILE=offline-archive
export OLLAMA_NO_CLOUD=1
export NO_PROXY=127.0.0.1,localhost
export no_proxy="$NO_PROXY"
unset HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy || true
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/argos-live/offline-archive"
LOG_DIR="$STATE_DIR/logs"
mkdir -p "$LOG_DIR"
if ! /usr/bin/curl -fsS --max-time 2 http://127.0.0.1:11435/api/tags >/dev/null; then
  nohup "$ARCHIVE/software/start-archive-ollama.sh" >>"$LOG_DIR/archive-ollama.log" 2>&1 </dev/null &
  ready=0
  for _ in $(seq 1 60); do
    if /usr/bin/curl -fsS --max-time 2 http://127.0.0.1:11435/api/tags >/dev/null; then ready=1; break; fi
    sleep 2
  done
  [[ "$ready" == 1 ]] || { echo "Local archive Ollama did not become ready; inspect $LOG_DIR/archive-ollama.log" >&2; exit 1; }
fi
if ! /usr/bin/curl -fsS --max-time 2 http://127.0.0.1:8080/catalog/v2/entries >/dev/null; then
  nohup "$ARCHIVE/software/start-kiwix-archive.sh" >>"$LOG_DIR/kiwix-archive.log" 2>&1 </dev/null &
  ready=0
  for _ in $(seq 1 30); do
    if /usr/bin/curl -fsS --max-time 2 http://127.0.0.1:8080/catalog/v2/entries >/dev/null; then ready=1; break; fi
    sleep 2
  done
  [[ "$ready" == 1 ]] || { echo "Local Kiwix did not become ready; inspect $LOG_DIR/kiwix-archive.log" >&2; exit 1; }
fi
export PATH="$(dirname "$NODE"):$PATH"
exec "$NODE" "$CLI" gateway run --bind loopback --port 18889 --auth none --tailscale off
