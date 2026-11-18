#!/bin/sh
# Runs INSIDE a built image only. No downloads, no root, no model calls.
set -eu
echo "uid=$(id -u) gid=$(id -g) home=$HOME"
command -v python3 code-server jupyter codex claude dsh tini bash
python3 -c 'import sys, venv; print(sys.version.split()[0])'
code-server --version
codex --version
claude --version
dsh --version
# per-workspace Codex state (trusted template env)
A="${LAB_SMOKE_WS_A:-11111111-1111-4111-8111-111111111111}"
B="${LAB_SMOKE_WS_B:-22222222-2222-4222-8222-222222222222}"
LAB_WORKSPACE_ID="$A" codex --version
LAB_WORKSPACE_ID="$B" codex --version
[ -d "$HOME/.codex/instances/$A" ] && [ -d "$HOME/.codex/instances/$B" ]
[ "$HOME/.codex/instances/$A" != "$HOME/.codex/instances/$B" ]
# no runtime fetch: npm/npx MUST NOT be invoked here
