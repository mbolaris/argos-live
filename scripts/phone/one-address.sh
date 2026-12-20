#!/usr/bin/env bash
# Print the steps that put Argos Library at https://<name>/library/ beside Argos.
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
# Argos Library at one address: https://$NAME/library/
# Run these on Toronado as the user that runs Argos Library. Nothing has been run.

## 0. Look first. Note what serves :443, :8443 and :8444 now.
sudo tailscale serve status

## 1. Install the Library version that understands a mount path, if it is not installed yet.
#    Copy scripts/offline_archive/library/ to /mnt/argos-archive/software/library/,
#    keeping a backup of the replaced files, and update SHA256SUMS.

## 2. Add the /library mount beside Argos on port 443. Argos at / is untouched.
sudo tailscale serve --bg --https=443 --set-path=/library http://127.0.0.1:8090

## 3. Tell the Library its new address. Book pages stay on :8444.
#    Keep the old file: cp "$STATE/remote.json" "$STATE/remote.json.8443"
#    Write this to $STATE/remote.json:
{"app": "https://$NAME/library", "pages": "https://$NAME:8444"}

## 4. Restart the Library so it reads the file.
sudo systemctl restart argos-library

## 5. On the phone, open https://$NAME/library/ and open one book page.
#    Argos stays at https://$NAME/ and its menu now has a Library link.
#    From here on the Library refuses https://$NAME:8443 (wrong Host).

## 6. When the phone works, remove the old app listener. Keep :8444.
sudo tailscale serve --https=8443 off
sudo tailscale serve status

# ---------------------------------------------------------------------------
# Roll back to the old addresses
# ---------------------------------------------------------------------------
sudo tailscale serve --bg --https=8443 http://127.0.0.1:8090
#    Put back the old file, or write:
{"app": "https://$NAME:8443", "pages": "https://$NAME:8444"}
sudo systemctl restart argos-library
sudo tailscale serve --https=443 --set-path=/library off
sudo tailscale serve status
EOF
