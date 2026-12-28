#!/bin/bash
# Offline only. Retain the verified OCI export and release the private build store.
set -euo pipefail
cd "$(dirname "$0")/../../.."
exec python3 -IBu scripts/review/local/offline_oci.py r50-control "$@"
