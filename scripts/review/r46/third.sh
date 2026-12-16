#!/usr/bin/env bash
set -euo pipefail
export R46_ROUND=3 W2_REF="${W2_REF:-9270bc64}" W4_REF="${W4_REF:-877e6466}"
exec bash "$(dirname "$0")/second.sh"
