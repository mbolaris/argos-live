#!/bin/bash
set -euo pipefail
source "$(dirname "$0")/../../versions.env"
test "$(findmnt -no UUID -M /mnt/argos-archive)" = 392b932c-b9c0-4eca-a999-3af2b8799271
test -d /mnt/argos-archive/models/ollama-store-argos-20261209
version=$(OLLAMA_HOST=127.0.0.1:1 /usr/bin/ollama --version 2>&1)
[[ "$version" == *"client version is $OLLAMA_VERSION"* ]] || { echo 'Ollama version mismatch' >&2; exit 1; }
export OLLAMA_MODELS=/mnt/argos-archive/models/ollama-store-argos-20261209
export OLLAMA_HOST=127.0.0.1:11435 OLLAMA_NO_CLOUD=1 OLLAMA_NOPRUNE=1
export OLLAMA_CONTEXT_LENGTH=32768 OLLAMA_KEEP_ALIVE=5m
exec /usr/bin/ollama serve
