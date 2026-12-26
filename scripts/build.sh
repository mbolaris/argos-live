#!/bin/bash
set -euo pipefail
source "$(dirname "$0")/../versions.env"
export SOURCE_DATE_EPOCH=$(date -u -d "${DEBIAN_SNAPSHOT:0:4}-${DEBIAN_SNAPSHOT:4:2}-${DEBIAN_SNAPSHOT:6:2} ${DEBIAN_SNAPSHOT:9:2}:${DEBIAN_SNAPSHOT:11:2}:${DEBIAN_SNAPSHOT:13:2}" +%s)
src=$(realpath "$(dirname "$0")/..")
builder=/var/lib/argos-live/builder
mkdir -p /var/lib/argos-live
exec 9>/var/lib/argos-live/build-run.lock
flock -n 9 || { echo 'Another build owns this workspace.' >&2; exit 1; }
[[ -f "$builder/etc/debian_version" ]] || { echo 'Run bootstrap-builder.sh first.' >&2; exit 1; }
work="$builder/work"
[[ ! -e "$work/chroot" ]] || { echo 'Existing build found. Inspect /var/lib/argos-live/builder/work before rebuilding.' >&2; exit 1; }
mkdir -p "$work"
cp -a "$src/live/." "$work/"
mkdir -p "$work/config/includes.chroot/usr/local/bin"
cp "$src/versions.env" "$work/config/includes.chroot/usr/local/share/argos-live/versions.env"
cp "$src/runtime/argos.py" "$work/config/includes.chroot/usr/local/bin/argos"
bash "$src/scripts/install-runtime-package.sh" "$work/config/includes.chroot/usr/local/lib/argos-live"
plugin="$work/config/includes.chroot/usr/local/share/argos-live/plugins/argos-improve"
mkdir -p "$plugin"
tar -C "$src/openclaw-plugin/argos-improve" --exclude='node_modules' --exclude='runtime' \
  --exclude='__pycache__' --exclude='*.pyc' -cf - . | tar -C "$plugin" -xf -
install -D -m 644 "$src/scripts/refresh-plugin-manifest.py" \
  "$work/config/includes.chroot/usr/local/lib/argos-live/refresh-plugin-manifest.py"
install -D -m 644 "$src/scripts/patch-openclaw-liveness.mjs" \
  "$work/config/includes.chroot/usr/local/share/argos-live/patch-openclaw-liveness.mjs"
chmod +x "$work/config/includes.chroot/usr/local/bin/argos"
cp "$src/runtime/launch.sh" "$work/config/includes.chroot/usr/local/bin/argos-launch"
chmod +x "$work/config/includes.chroot/usr/local/bin/argos-launch"
cp "$src/runtime/welcome.py" "$work/config/includes.chroot/usr/local/bin/argos-welcome"
chmod +x "$work/config/includes.chroot/usr/local/bin/argos-welcome"
chmod +x "$work/config/includes.chroot/usr/local/bin/argos-get-app"
chmod +x "$work/config/hooks/live/010-argos.hook.chroot"
chmod +x "$work/config/hooks/live/020-wallpaper.hook.chroot"
chmod +x "$work/config/hooks/live/050-argos-menu.hook.binary"
chmod +x "$work/config/hooks/live/030-diagnostics.hook.chroot"
chmod +x "$work/config/includes.chroot/etc/X11/Xsession.d/90argos-display-idle-policy"
install -D -m 755 "$src/scripts/argos-collect-boot" "$work/config/includes.chroot/usr/local/sbin/argos-collect-boot"
install -D -m 755 "$src/scripts/argos-export-boot" "$work/config/includes.chroot/usr/local/sbin/argos-export-boot"
install -D -m 755 "$src/runtime/argos-refresh-runtime" "$work/config/includes.chroot/usr/local/sbin/argos-refresh-runtime"
install -D -m 755 "$src/runtime/argos-ssh-ready" "$work/config/includes.chroot/usr/local/sbin/argos-ssh-ready"
install -D -m 755 "$src/runtime/argos-ssh-status" "$work/config/includes.chroot/usr/local/sbin/argos-ssh-status"
install -D -m 755 "$src/runtime/argos-ssh-restart" "$work/config/includes.chroot/usr/local/sbin/argos-ssh-restart"
install -D -m 755 "$src/scripts/argos-start-screensaver.sh" "$work/config/includes.chroot/usr/local/sbin/argos-start-screensaver"
# Optional cached upstream archives are still hash-checked by the chroot hook.
for archive in node.tar.xz ollama.tar.zst; do
  if [[ -f /var/lib/argos-live/runtime-lock/$archive ]]; then
    install -D -m 644 "/var/lib/argos-live/runtime-lock/$archive" "$work/config/includes.chroot/opt/argos/$archive"
  fi
done
if [[ -d /var/lib/argos-live/seed-model ]]; then
  bash "$src/scripts/stage-seed-model.sh" "$work/config/includes.chroot/usr/local/share/argos-live/seed-model"
else
  echo 'Run fetch-seed-model.py /var/lib/argos-live/seed-model first.' >&2
  exit 1
fi
mount --bind /dev "$builder/dev"
mount -t proc proc "$builder/proc"
mount -t sysfs sysfs "$builder/sys"
snapshot_proxy_pid=
snapshot_proxy_port_file=
snapshot_proxy_log=
live_build_log=
cleanup_build() {
  status=$?
  trap - EXIT
  if [[ -n ${snapshot_proxy_pid:-} ]]; then
    kill "$snapshot_proxy_pid" 2>/dev/null || true
    wait "$snapshot_proxy_pid" 2>/dev/null || true
  fi
  [[ -z ${snapshot_proxy_port_file:-} ]] || rm -f -- "$snapshot_proxy_port_file"
  [[ -z ${snapshot_proxy_log:-} ]] || rm -f -- "$snapshot_proxy_log"
  [[ -z ${live_build_log:-} ]] || rm -f -- "$live_build_log"
  umount "$builder/sys" 2>/dev/null || true
  umount "$builder/proc" 2>/dev/null || true
  umount "$builder/dev" 2>/dev/null || true
  exit "$status"
}
trap cleanup_build EXIT
# Debootstrap needs the uncompressed Packages index. Snapshot stores it, while
# current Debian mirrors often publish only compressed indexes. The loopback
# proxy recovers an index only after verifying the pinned InRelease signature
# and exact hash, then forwards every other request to its original Snapshot URL.
snapshot_proxy_port_file=$(mktemp /tmp/argos-snapshot-proxy-port.XXXXXX)
snapshot_proxy_log=$(mktemp /tmp/argos-snapshot-proxy-log.XXXXXX)
python3 "$src/scripts/snapshot-index-proxy.py" \
  --debian-snapshot "$DEBIAN_SNAPSHOT" \
  --security-snapshot "$DEBIAN_SECURITY_SNAPSHOT" \
  --keyring "$builder/usr/share/keyrings/debian-archive-keyring.gpg" \
  --port-file "$snapshot_proxy_port_file" >"$snapshot_proxy_log" 2>&1 &
snapshot_proxy_pid=$!
for _ in {1..50}; do
  [[ -s "$snapshot_proxy_port_file" ]] && break
  kill -0 "$snapshot_proxy_pid" 2>/dev/null || break
  sleep 0.1
done
if [[ ! -s "$snapshot_proxy_port_file" ]]; then
  cat "$snapshot_proxy_log" >&2
  echo 'Pinned Snapshot index proxy failed to start.' >&2
  exit 1
fi
snapshot_proxy_port=$(cat "$snapshot_proxy_port_file")
[[ "$snapshot_proxy_port" =~ ^[0-9]+$ ]] || { echo 'Snapshot proxy returned an invalid port.' >&2; exit 1; }
debian_mirror="http://127.0.0.1:$snapshot_proxy_port/archive/debian/$DEBIAN_SNAPSHOT/"
security_mirror="http://127.0.0.1:$snapshot_proxy_port/archive/debian-security/$DEBIAN_SECURITY_SNAPSHOT/"
# Let the bounded outer loop below retry transient package failures. Debian APT 3.0.3
# can spin and grow memory while retrying delayed items (Debian bug #1152704);
# Acquire::Retries=0 avoids that inner retry loop while cached packages survive each attempt.
chroot "$builder" /bin/bash -c "cd /work && lb config --mode debian --distribution $DEBIAN_SUITE --architectures amd64 --binary-images iso-hybrid --archive-areas 'main contrib non-free non-free-firmware' --mirror-bootstrap $debian_mirror --mirror-chroot $debian_mirror --mirror-binary $debian_mirror --mirror-chroot-security $security_mirror --mirror-binary-security $security_mirror --security true --updates true --apt-source-archives false --apt-options '--yes -o Acquire::Check-Valid-Until=false -o Acquire::Languages=none -o Acquire::Queue-Mode=host -o Acquire::https::Pipeline-Depth=0 -o Acquire::http::Pipeline-Depth=0 -o Acquire::https::Timeout=15 -o Acquire::http::Timeout=15 -o Acquire::Retries=0' --debian-installer false --bootappend-live 'boot=live components persistence persistence-encryption=luks persistence-media=removable-usb username=argos hostname=argos-live console=tty0 usb-storage.quirks=0bda:9201:u'"
# Import only cached Debian package archives from prior interrupted hosted builds.
# APT still validates selected package hashes against the signed snapshot indexes.
if [[ -n ${ARGOS_LIVE_BUILD_CACHE_DIR:-} ]]; then
  expected_cache_dir="$src/.argos-live-package-cache"
  [[ "$ARGOS_LIVE_BUILD_CACHE_DIR" == "$expected_cache_dir" ]] || {
    echo 'Unexpected live-build package cache path.' >&2
    exit 1
  }
  for package_cache in packages.bootstrap packages.chroot packages.binary; do
    source_cache="$ARGOS_LIVE_BUILD_CACHE_DIR/$package_cache"
    target_cache="$work/cache/$package_cache"
    mkdir -p "$target_cache"
    if [[ -d "$source_cache" ]]; then
      find "$source_cache" -maxdepth 1 -type f -name '*.deb' -exec cp -an -- {} "$target_cache/" \;
    fi
  done
fi
live_build_log=$(mktemp /var/lib/argos-live/live-build.XXXXXX)
max_live_build_attempts=${ARGOS_LIVE_BUILD_ATTEMPTS:-5}
for ((attempt=1; attempt<=max_live_build_attempts; attempt++)); do
  chroot "$builder" /bin/bash -c 'cd /work && lb build' >"$live_build_log" 2>&1 &
  live_build_pid=$!
  (
    while kill -0 "$live_build_pid" 2>/dev/null; do
      sleep 45
      if kill -0 "$live_build_pid" 2>/dev/null; then
        bytes=$(wc -c < "$live_build_log")
        echo "Pinned live-build attempt $attempt remains active; captured $bytes log bytes."
        if python3 "$src/scripts/report-iso-build.py" --scan-log-tail "$live_build_log"; then
          tail -n 8 "$live_build_log"
        else
          echo 'Pinned live-build progress tail suppressed by the credential scan.'
        fi
      fi
    done
  ) &
  heartbeat_pid=$!
  if wait "$live_build_pid"; then
    status=0
  else
    status=$?
  fi
  kill "$heartbeat_pid" 2>/dev/null || true
  wait "$heartbeat_pid" 2>/dev/null || true
  python3 "$src/scripts/report-iso-build.py" --scan-log "$live_build_log"
  tail -n 80 "$live_build_log"
  if [[ -s "$snapshot_proxy_log" ]]; then
    cat "$snapshot_proxy_log"
  fi
  if (( status == 0 )); then
    break
  fi
  if ! grep -Eqi "Couldn't download|TooManyRequests| 503 | 504 |Gateway Timeout|Connection (failed|timed out)|Temporary failure resolving|Could not connect" "$live_build_log"; then
    echo 'Live-build failed for a non-transient reason; stopping without retry.' >&2
    exit "$status"
  fi
  # Snapshot's CDN can return persistent 5xx responses for a single package while
  # the byte-identical package remains available from Debian's current mirror.
  # Only inject fallback bytes after matching package identity and SHA-256 against
  # the package record from the already trusted Snapshot indexes in the built chroot.
  python3 "$src/scripts/rescue-snapshot-package-cache.py" \
    "$live_build_log" "$work/chroot" "$work/cache"
  if (( attempt == max_live_build_attempts )); then
    echo "Pinned live-build failed after $attempt transient-download attempts." >&2
    exit "$status"
  fi
  delay=$((30 * attempt))
  if (( delay > 120 )); then delay=120; fi
  echo "Pinned live-build attempt $attempt hit a transient download error; retrying in ${delay}s with the existing stage cache." >&2
  sleep "$delay"
done
mkdir -p "$src/artifacts"
cp "$work/live-image-amd64.hybrid.iso" "$src/artifacts/argos-live-amd64.iso"
cd "$src/artifacts"
sha256sum argos-live-amd64.iso > SHA256SUMS
cp "$work/live-image-amd64.packages" packages.txt
