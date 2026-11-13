#!/bin/sh
# Render the pinned official Coder chart for the pilot candidate (no cluster access).
#
#   ./render.sh                       # uses the helm.coder.com/v2 repo
#   CHART_TGZ=/path/coder_2.38.7.tgz ./render.sh   # offline, verifies sha256 first
#
# Output: target/pilot-coder/rendered.yaml (candidate manifest). Nothing is applied.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
version=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["chart"]["version"])' "$here/chart.lock.json")
digest=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["chart"]["tarballSha256"])' "$here/chart.lock.json")
values="$here/../../../helm-values/coder/values-pilot.yaml"
out=${OUT:-"$here/../../../target/pilot-coder/rendered.yaml"}
mkdir -p "$(dirname -- "$out")"

if [ -n "${CHART_TGZ:-}" ]; then
  printf '%s  %s\n' "$digest" "$CHART_TGZ" | sha256sum -c - >/dev/null
  chart="$CHART_TGZ"
  repo_args=""
else
  chart="coder/coder"
  repo_args="--repo https://helm.coder.com/v2"
fi

# shellcheck disable=SC2086
helm template coder "$chart" $repo_args --version "$version" \
  --namespace lab-coder-official --include-crds \
  -f "$values" > "$out.tagged"

# Helm 4 rejects a post-renderer path here, so pin the digest with a filter.
python3 "$here/pin-image.py" < "$out.tagged" > "$out"
rm -f "$out.tagged"

python3 "$here/check_render.py" "$out" "$here/chart.lock.json"
