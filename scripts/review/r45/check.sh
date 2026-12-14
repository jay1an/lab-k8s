#!/usr/bin/env bash
# Read a committed worker revision without changing its checkout or the active tests.
set -euo pipefail
here="$(cd -- "$(dirname -- "$0")" && pwd)"
repo="$(git -C "$here" rev-parse --show-toplevel)"
ref="$(git -C "$repo" rev-parse --verify "${2:-HEAD}^{commit}")"
stage="$(mktemp -d "$repo/target/r45-test.XXXXXXXX")"
trap 'rm -r -- "$stage"' EXIT
export PATH="$repo/../tools/go/bin:$repo/../tools/bin:$PATH"
echo "source $ref"
case "${1:-}" in
  follower)
    git -C "$repo" archive "$ref" services/lab-runtime | tar -x -C "$stage"
    cd "$stage/services/lab-runtime"
    cp "$here/follower_test.go.txt" cmd/lab-runtime/review_follower_test.go
    # Inject only test configuration, loopback API and parent cancellation in the archive.
    python3 - <<'PYTHON'
from pathlib import Path
p = Path("cmd/lab-runtime/main.go")
s = p.read_text()
for old, new in [
    ("cfg := parseFlags()", "cfg := reviewConfig"),
    ("kube.InCluster()", 'kube.New(reviewAPI, "synthetic", nil)'),
    ("signal.NotifyContext(context.Background(),", "signal.NotifyContext(reviewParent,"),
]:
    if s.count(old) != 1:
        raise SystemExit("review fixture needs updating: " + old)
    s = s.replace(old, new)
p.write_text(s)
PYTHON
    GOPROXY=off go test -count=1 -timeout=15s -v -run '^TestR45Follower$' ./cmd/lab-runtime
    ;;
  home)
    git -C "$repo" archive "$ref" services/lab-runtime | tar -x -C "$stage"
    cd "$stage/services/lab-runtime"
    cp "$here/home_test.go.txt" internal/controller/review_r45_test.go
    GOPROXY=off go test -count=1 -run '^Test(HomeRecurringJobFollowsSettings|R45HomeScheduleSelection|R45UnrelatedPrefix|R45RetainedVolume)$' -v ./internal/controller
    ;;
  replay)
    contract="$(git -C "$repo" rev-parse --verify "${3:?pass contract revision}^{commit}")"
    echo "contract $contract"
    git -C "$repo" archive "$ref" services/lab-runtime | tar -x -C "$stage"
    git -C "$repo" archive "$contract" contracts/r45 | tar -x -C "$stage"
    python3 -B -m unittest discover -s "$stage/contracts/r45" -p 'test_*.py'
    cd "$stage/services/lab-runtime"
    cp "$here/contract_test.go.txt" internal/homebackup/review_contract_test.go
    cp -r "$stage/contracts/r45/samples" internal/homebackup/samples
    GOPROXY=off go test -count=1 -v -run '^TestR45ContractReplay$' ./internal/homebackup
    ;;
  results|collector)
    git -C "$repo" archive "$ref" services/lab-runtime | tar -x -C "$stage"
    cd "$stage/services/lab-runtime"
    cp "$here/$1_test.go.txt" internal/homebackup/review_r45_test.go
    GOPROXY=off go test -count=1 -v ./internal/homebackup
    ;;
  portal)
    git -C "$repo" archive "$ref" web/lab-portal contracts | tar -x -C "$stage"
    cd "$stage/web/lab-portal"
    cmp package-lock.json "$repo/web/lab-portal/package-lock.json"
    ln -s "$repo/web/lab-portal/node_modules" node_modules
    cp "$here/portal.test.tsx" src/tests/review-r45.test.tsx
    npm run test -- src/tests/{review-r45,guide,r26-pool,r45-cpu-entry,r45-readiness}.test.tsx
    ;;
  *) echo "usage: $0 follower|home|results|collector|portal|replay [committed revision] [contract revision for replay]" >&2; exit 2 ;;
esac
