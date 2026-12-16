#!/usr/bin/env bash
set -euo pipefail
here="$(cd -- "$(dirname -- "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)" # deploy/coder-candidate/r45/thesis/lab_papers
central="/home/jay1an/coder/development"
review="$central/target/review-r45.Q8MXYK2w"
if [ ! -x "$review/php" ]; then
  echo "central target/review-r45.Q8MXYK2w/php.sh runtime is not prepared" >&2
  exit 2
fi
# preparation/extraction is the documented isolated flow; php.sh is the
# source of the PHP runtime used by prep.sh. Keep all writes in a temp dir.
exec python3 "$here/run.py" "$root" "$review"
