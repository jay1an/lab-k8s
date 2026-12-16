#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../../../../../.."
python3 -IB deploy/coder-candidate/r45/thesis/tests/r46_api/run_v2.py
python3 -IB deploy/coder-candidate/r45/thesis/tests/r46_api/run_w3_compat.py
