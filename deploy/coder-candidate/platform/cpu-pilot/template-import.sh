#!/bin/sh
# Import/register the trusted CPU template through the official API.
#
# Default is plan-only; --apply really uploads the archive, creates a template
# version, waits for the provisioner job, creates the template and reads it back
# (the work is done by the verified deploy/candidate-config/identity/publisher).
#
#   sh template-import.sh --coder-url https://coder-candidate.lab.internal \
#     --admin-token-file /secure/admin.token --member-token-file /secure/member.token \
#     --org <org-uuid> --template lab-cpu-small \
#     --var-file deploy/coder-pilot/workspace/profiles/cpu-small.tfvars \
#     --members ef9e04e7-5ecd-4248-8d0f-00eaf4a11286,913005cc-de2e-4ecc-a987-8dd770bcaf98 \
#     --outdir target/r13f-publish [--apply]
#
# Tokens are read from files into the environment and never printed. The
# template ACL uses the real API's role list (member); the two-account limit is
# enforced server-side by the Policy owner/template/version whitelist, which is
# part of the gate this template already calls.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repo=$(CDPATH= cd -- "$here/../../../.." && pwd)

coder_url=""
admin_token_file=""
member_token_file=""
org=""
template=""
var_file=""
members=""
outdir=""
apply=0
ca_file=""
joint_inputs=""
mode=""
image_catalog=""
default_environment=""

while [ $# -gt 0 ]; do
  case "$1" in
    --coder-url) coder_url=$2; shift 2 ;;
    --admin-token-file) admin_token_file=$2; shift 2 ;;
    --member-token-file) member_token_file=$2; shift 2 ;;
    --ca-file) ca_file=$2; shift 2 ;;
    --joint-inputs) joint_inputs=$2; shift 2 ;;
    --mode) mode=$2; shift 2 ;;
    --image-catalog) image_catalog=$2; shift 2 ;;
    --default-environment) default_environment=$2; shift 2 ;;
    --org) org=$2; shift 2 ;;
    --template) template=$2; shift 2 ;;
    --var-file) var_file=$2; shift 2 ;;
    --members) members=$2; shift 2 ;;
    --outdir) outdir=$2; shift 2 ;;
    --apply) apply=1; shift ;;
    -h|--help) sed -n '2,22p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

fail=0
case "$coder_url" in
  https://?*) : ;;
  http://127.0.0.1:*|http://localhost:*) : ;;   # local isolated review only
  *) echo "blocked: --coder-url must be https (loopback allowed only for local review)" >&2; fail=1 ;;
esac
[ -n "$admin_token_file" ] && [ -r "$admin_token_file" ] || { echo "blocked: --admin-token-file unreadable" >&2; fail=1; }
[ -n "$member_token_file" ] && [ -r "$member_token_file" ] || { echo "blocked: --member-token-file unreadable" >&2; fail=1; }
[ -n "$org" ] || { echo "blocked: --org is required" >&2; fail=1; }
[ -n "$template" ] || { echo "blocked: --template is required" >&2; fail=1; }
[ -n "$var_file" ] && [ -f "$var_file" ] || { echo "blocked: --var-file missing" >&2; fail=1; }
[ -n "$outdir" ] || { echo "blocked: --outdir is required" >&2; fail=1; }
case "$coder_url" in
  https://?*) [ -n "$mode" ] || { echo "blocked: --mode acl|free-gate is required for a real https run" >&2; fail=1; }
             [ -n "$joint_inputs" ] && [ -f "$joint_inputs" ] || { echo "blocked: --joint-inputs (trusted personal_homes + CA ConfigMap) is required for a real https run" >&2; fail=1; } ;;
  *) [ -n "$joint_inputs" ] && [ ! -f "$joint_inputs" ] && { echo "blocked: --joint-inputs not found" >&2; fail=1; } ;;
esac
count=$(printf '%s' "$members" | tr ',' '\n' | grep -c . || true)
[ "$count" -eq 2 ] || { echo "blocked: exactly two verified member UUIDs are required" >&2; fail=1; }
[ "$fail" -eq 0 ] || exit 1

# Template variables actually come from the profile; nothing is invented here.
profile_vars=$(grep -E '^[a-z_]+\s*=' "$var_file" | sed 's/ *= */=/; s/^/  /')
cat <<YAML
# Generated publish plan (not a secret). The publisher consumes this config.
templates:
  "$(uuidgen 2>/dev/null || echo "$template")":
    name: "$template"
    pool: "cpu"
    publish: true
    editable_by_members: false
    allowed_member_roles: ["member"]
    members: [$(printf '%s' "$members" | sed 's/,/, /g')]
YAML

echo "profile ($var_file):"
printf '%s\n' "$profile_vars"
echo "publisher: python3 $repo/deploy/candidate-config/identity/publish_template.py <config> --coder-url $coder_url --org-id $org --outdir $outdir --template-dir $repo/deploy/coder-pilot/workspace"

if [ "$apply" -eq 0 ]; then
  echo "plan-only: pass --apply to upload and register through the official API" >&2
  exit 0
fi

config="$outdir/template-publish.yaml"
mkdir -p "$outdir"
chmod 700 "$outdir"
cat > "$config" <<YAML
templates:
  "$org":
    name: "$template"
    pool: "cpu"
    publish: true
    editable_by_members: false
    allowed_member_roles: ["member"]
YAML

set -- --coder-url "$coder_url" --org-id "$org" --outdir "$outdir" \
  --template-dir "$repo/deploy/coder-pilot/workspace" \
  --var-file "$var_file" --members "$members" --mode "${mode:-free-gate}"
[ -n "$ca_file" ] && set -- "$@" --ca-file "$ca_file"
[ -n "$image_catalog" ] && set -- "$@" --image-catalog "$image_catalog"
[ -n "$default_environment" ] && set -- "$@" --default-environment "$default_environment"
[ -n "$joint_inputs" ] && set -- "$@" --variants-file "$joint_inputs"

CODER_ADMIN_TOKEN=$(cat "$admin_token_file") \
CODER_MEMBER_TOKEN=$(cat "$member_token_file") \
python3 "$repo/deploy/candidate-config/identity/publish_template.py" "$config" "$@" --apply
