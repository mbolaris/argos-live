#!/usr/bin/env bash
# Print the steps that put Argos Library and the Model Arena viewer on the phone's address:
#   https://<name>/library/       -> http://127.0.0.1:8090
#   https://<name>/model-arena/   -> http://127.0.0.1:8787
#
#   scripts/phone/one-address.sh <tailnet-name>      e.g. toronado.example.ts.net
#
# It only prints. It runs nothing, writes nothing and never contacts Tailscale.
# Book pages keep their own address on port 8444: book scripts must never run on
# the address that serves Argos and the Library.
set -euo pipefail

usage() {
  echo "usage: $0 <tailnet-name>   (for example toronado.example.ts.net)" >&2
  exit 2
}

[[ $# -eq 1 ]] || usage
NAME=$1
[[ "$NAME" =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$ ]] || usage

STATE='${XDG_STATE_HOME:-$HOME/.local/state}/argos-live/library'

cat <<EOF
# Argos Library and Model Arena at one address:
#   https://$NAME/             (Argos, untouched)
#   https://$NAME/library/     (Argos Library)
#   https://$NAME/model-arena/ (Model Arena viewer, read-only)
# Run these on Toronado as the user that runs Argos Library. Nothing has been run.

## 0. Look first. Note what serves :443, :8443, :8444 and :10000 now.
sudo tailscale serve status

## 1. Install the updated Library and Model Arena viewer, if not installed yet.
#    - Copy scripts/offline_archive/library/ to /mnt/argos-archive/software/library/,
#      keeping a backup of the replaced files, and update SHA256SUMS.
#    - Copy scripts/model-arena/phone-server.py and index.html beside the existing
#      reviewed.json (keep a backup first).
#    - Copy scripts/model-arena/argos-model-arena.service to ~/.config/systemd/user/, then:
systemctl --user daemon-reload
systemctl --user enable argos-model-arena.service
systemctl --user restart argos-model-arena.service

## 2. Add the /library and /model-arena mounts beside Argos on port 443.
#    Argos at / is untouched.
sudo tailscale serve --bg --https=443 --set-path=/library http://127.0.0.1:8090
sudo tailscale serve --bg --https=443 --set-path=/model-arena http://127.0.0.1:8787

## 3. Tell the Library its new address. Book pages stay on :8444.
#    Keep the old file: cp "$STATE/remote.json" "$STATE/remote.json.8443"
#    Write this to $STATE/remote.json:
{"app": "https://$NAME/library", "pages": "https://$NAME:8444"}

## 4. Restart the Library so it reads the file.
sudo systemctl restart argos-library

## 5. On the phone, check:
#    - https://$NAME/library/ opens and loads a book page from :8444.
#    - https://$NAME/model-arena/ opens and loads its snapshot (api/snapshot).
#    - Argos stays at https://$NAME/ and its menu now has Library and Model Arena links.
#    From here on the Library refuses https://$NAME:8443 (wrong Host).

## 6. When the phone works, remove the old listeners. Keep :8444.
sudo tailscale serve --https=8443 off
sudo tailscale serve --https=10000 off
sudo tailscale serve status

# ---------------------------------------------------------------------------
# Roll back to the old addresses
# ---------------------------------------------------------------------------
sudo tailscale serve --bg --https=8443 http://127.0.0.1:8090
sudo tailscale serve --bg --https=10000 http://127.0.0.1:8787
#    Put back the old file, or write:
{"app": "https://$NAME:8443", "pages": "https://$NAME:8444"}
sudo systemctl restart argos-library
sudo tailscale serve --https=443 --set-path=/library off
sudo tailscale serve --https=443 --set-path=/model-arena off
sudo tailscale serve status
EOF
