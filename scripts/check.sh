#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m unittest discover -s tests -v
python3 scripts/shakedown-check-exam.py
python3 scripts/shakedown-check-exam.py --kind reasoning
for f in scripts/*.sh runtime/*.sh live/config/hooks/live/* live/config/includes.chroot/usr/local/share/argos-live/*.sh; do bash -n "$f"; done
