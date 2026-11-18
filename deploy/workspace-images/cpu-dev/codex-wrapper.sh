#!/bin/sh
# Per-workspace Codex mutable state. The trusted template must pass a stable
# LAB_WORKSPACE_ID; without it we refuse rather than share one SQLite/lock.
set -eu
case "${LAB_WORKSPACE_ID:-}" in
  ""|*[!A-Za-z0-9-]*) echo "LAB_WORKSPACE_ID missing/invalid (trusted template input required)" >&2; exit 2;;
esac
base="$HOME/.codex"
inst="$base/instances/$LAB_WORKSPACE_ID"
mkdir -p "$base" "$inst"
chmod 0700 "$base" "$inst"
for f in config.toml auth.json; do
  [ -e "$base/$f" ] && ln -sfn "$base/$f" "$inst/$f"
done
lock="$inst/.lock"
(
  flock -n 9 || { echo "codex state is locked by another instance" >&2; exit 75; }
  CODEX_HOME="$inst" exec /usr/local/bin/codex.real "$@"
) 9>"$lock"
