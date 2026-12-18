#!/bin/bash
set -euo pipefail
src=$(realpath "$(dirname "$0")/..")
source "$src/versions.env"
mode=${1:-}
[[ -z "$mode" || "$mode" == --check ]] || { echo 'Usage: lock-runtime.sh [--check]' >&2; exit 1; }
cache=/var/lib/argos-live/runtime-lock
mkdir -p "$cache"
cd "$cache"
curl --fail --location --retry 5 -o node.tar.xz "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-x64.tar.xz"
echo "$NODE_SHA256  node.tar.xz" | sha256sum -c -
mkdir -p node
tar -xJf node.tar.xz --strip-components=1 -C node
export PATH="$cache/node/bin:$PATH"
printf '{"name":"argos-live-runtime","version":"0.1.0","private":true,"allowScripts":{"openclaw":true},"dependencies":{"openclaw":"%s"},"overrides":{"openclaw":{"ws":"%s"}}}\n' "$OPENCLAW_VERSION" "$OPENCLAW_WS_OVERRIDE" > package.json
if [[ "$mode" == --check ]]; then
  cp "$src/live/config/includes.chroot/usr/local/share/argos-live/package-lock.json" .
  EXPECTED="$OPENCLAW_INTEGRITY" PIN="$OPENCLAW_VERSION" WS="$OPENCLAW_WS_OVERRIDE" node -e 'const l=require("./package-lock.json"); const p=l.packages["node_modules/openclaw"]; if(l.packages[""].dependencies.openclaw !== process.env.PIN || p.version !== process.env.PIN || p.integrity !== process.env.EXPECTED || p.dependencies.ws !== "8.23.0" || l.packages["node_modules/ws"].version !== process.env.WS) process.exit(1)'
  npm ci --ignore-scripts --no-audit --fund=false
else
  npm install --package-lock-only --ignore-scripts
fi
# OpenClaw 2026.12.14 asks for exactly ws 8.23.0, the patched release that the
# override used to supply for 2026.12.5's 8.22.0. Keep the override at the same
# version and refuse an upstream ws change so it is reviewed with the next candidate.
EXPECTED="$OPENCLAW_INTEGRITY" WS="$OPENCLAW_WS_OVERRIDE" node -e 'const l=require("./package-lock.json"); const p=l.packages["node_modules/openclaw"]; if(p.integrity !== process.env.EXPECTED || p.dependencies.ws !== "8.23.0" || l.packages["node_modules/ws"].version !== process.env.WS) process.exit(1)'
if [[ "$mode" != --check ]]; then
  cp package-lock.json "$src/live/config/includes.chroot/usr/local/share/argos-live/package-lock.json"
fi
