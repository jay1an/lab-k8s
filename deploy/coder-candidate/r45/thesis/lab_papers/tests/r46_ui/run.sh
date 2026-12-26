#!/usr/bin/env bash
set -euo pipefail
# Retain the original paper QA entry point. Both groups use the same local
# bundle, app sources, fonts and browser setup as the other review checks.
root="$(cd "$(dirname "$0")/../../../../../../.." && pwd)"
exec python3 -IBu "$root/scripts/review/check.py" --only cloud paper-roles
