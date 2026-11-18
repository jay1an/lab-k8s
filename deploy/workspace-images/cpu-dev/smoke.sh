#!/bin/sh
# Runs INSIDE a built image only. No downloads, no root, no model calls.
set -eu
echo "uid=$(id -u) gid=$(id -g) home=$HOME"
command -v python3 code-server jupyter codex claude dsh tini bash
python3 -c 'import sys, venv; print(sys.version.split()[0])'
code-server --version
codex --version
claude --version || true
dsh --version || true
# no runtime fetch: npm/npx MUST NOT be invoked here
