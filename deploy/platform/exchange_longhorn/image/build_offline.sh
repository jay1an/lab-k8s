#!/bin/sh
# Offline build helper: no network pull, caller supplies a local base digest and target tag.
set -eu
: "${BASE_IMAGE:?BASE_IMAGE with @sha256:<64 lowercase hex> required}"
: "${TARGET_IMAGE:?TARGET_IMAGE required}"
printf '%s' "$BASE_IMAGE" | grep -Eq '@sha256:[0-9a-f]{64}$' || { echo 'base image must use @sha256:<64 lowercase hex>' >&2; exit 1; }
docker image inspect "$BASE_IMAGE" >/dev/null
docker build --pull=false --build-arg BASE_IMAGE="$BASE_IMAGE" -t "$TARGET_IMAGE" -f "$(dirname "$0")/Dockerfile" "$(dirname "$0")/.."
