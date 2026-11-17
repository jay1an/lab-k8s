#!/bin/sh
# Register/publish the CPU template after stage A/B are applied.
#   sh register-template.sh --inputs FILE --out DIR --mode acl|free-gate [--apply]
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd); repo=$(CDPATH= cd -- "$here/../../../.." && pwd)
inputs=""; out=""; mode=""; apply=""
while [ $# -gt 0 ]; do case "$1" in
  --inputs) inputs=$2; shift 2;; --out) out=$2; shift 2;;
  --mode) mode=$2; shift 2;; --apply) apply="--apply"; shift;;
  *) echo "unknown argument: $1" >&2; exit 2;; esac; done
[ -n "$mode" ] || { echo "blocked: --mode acl|free-gate is required" >&2; exit 1; }
sh "$repo/deploy/coder-candidate/platform/cpu-pilot/template-import.sh" \
  --coder-url "$(python3 -c "import yaml,sys;print((yaml.safe_load(open(sys.argv[1])) or {}).get('coderOrigin',''))" "$inputs")" \
  --admin-token-file "${ADMIN_TOKEN_FILE:?blocked: ADMIN_TOKEN_FILE is required}" \
  --member-token-file "${MEMBER_TOKEN_FILE:?blocked: MEMBER_TOKEN_FILE is required}" \
  --org "${ORG_ID:?blocked: ORG_ID is required}" \
  --template "${TEMPLATE_NAME:-lab-cpu-small}" \
  --var-file "$repo/deploy/coder-pilot/workspace/profiles/cpu-small.tfvars" \
  --members "$(python3 -c "import yaml,sys;print(','.join((yaml.safe_load(open(sys.argv[1])) or {}).get('owners',[])))" "$inputs")" \
  --joint-inputs "${JOINT_INPUTS:?blocked: JOINT_INPUTS is required}" \
  --mode "$mode" ${CA_FILE:+--ca-file "$CA_FILE"} \
  --outdir "$out/publish" $apply
