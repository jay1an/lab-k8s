#!/bin/sh
set -eu

if [ "$#" -ne 2 ]; then
    echo "Usage: sh build.sh CODER_SOURCE_ARCHIVE NEW_OUTPUT_DIRECTORY" >&2
    exit 2
fi

here=$(CDPATH='' cd -- "$(dirname "$0")" && pwd)
archive=$(python3 -c 'import pathlib,sys; print(pathlib.Path(sys.argv[1]).resolve(strict=True))' "$1")
python3 - "$archive" <<'PY'
import hashlib
from pathlib import Path
import sys

digest = hashlib.sha256()
with Path(sys.argv[1]).open("rb") as source:
    for block in iter(lambda: source.read(1 << 20), b""):
        digest.update(block)
if digest.hexdigest() != "068ee020c1525aa4a26b5fc03ba3a269a386b2d38b52e5c35f93ed8aedb741a4":
    raise SystemExit("Expected the pinned Coder v2.38.7 source archive")
PY
test "$(go env GOVERSION)" = go1.26.10
test "$(node --version)" = v24.14.0
test "$(pnpm --version)" = 10.33.2
mkdir "$2"
output=$(CDPATH='' cd -- "$2" && pwd)
source_dir="$output/upstream"
mkdir "$source_dir"
tar -xzf "$archive" --strip-components=1 -C "$source_dir"
python3 "$here/integrate.py" "$source_dir"
cd "$source_dir"
git apply --unidiff-zero "$here/kubernetes-dependencies.patch"
git apply --unidiff-zero "$here/workspace-ux.patch"
git apply --unidiff-zero "$here/local-accounts.patch"
git apply --unidiff-zero "$here/password-length.patch"
export GOTOOLCHAIN=local
go test -mod=readonly ./coderd/labcluster ./coderd/userpassword
(
    cd site
    pnpm install --frozen-lockfile
    pnpm exec vitest run --project=unit src/modules/resources/useAgentLogs.test.ts \
        src/contexts/ProxyContext.test.tsx \
        src/pages/WorkspaceBuildPage/WorkspaceBuildPage.test.tsx \
        src/pages/UserSettingsPage/AccountPage/AccountForm.test.tsx \
        src/pages/LoginPage/LoginPage.test.tsx
    pnpm build
)
mkdir -p site/out/bin
touch site/out/bin/GITKEEP
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go build -mod=readonly -buildvcs=false -trimpath \
    -tags 'embed,ts_omit_aws,ts_omit_bird,ts_omit_tap,ts_omit_kube' \
    -ldflags '-s -w -X github.com/coder/coder/v2/buildinfo.tag=2.38.7+lab.local.password -X github.com/coder/coder/v2/buildinfo.agpl=true' \
    -o "$output/coder-linux-amd64" ./cmd/coder
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go build -mod=readonly -buildvcs=false -trimpath \
    -ldflags '-s -w' -o "$output/node-telemetry" ./cmd/lab-node-telemetry
