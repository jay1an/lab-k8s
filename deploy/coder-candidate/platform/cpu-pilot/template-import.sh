#!/bin/sh
# Import/register the trusted CPU template through the official API.
#
# This script refuses to act without an explicit https Coder URL, an admin token
# from a file, the template source and the two verified member UUIDs. It never
# publishes to all users: the version is restricted to the two pilot accounts.
#
#   sh template-import.sh --coder-url https://coder-candidate.lab.internal \
#     --token-file /secure/admin.token --source deploy/coder-pilot/workspace \
#     --var-file deploy/coder-pilot/workspace/profiles/cpu-small.tfvars \
#     --org <org-id> --template <template-id-or-name> \
#     --member ef9e04e7-... --member 913005cc-...
#
# Without --apply it prints the exact plan (tar + API calls) and exits 0.
set -eu

coder_url=""
token_file=""
source=""
var_file=""
org=""
template=""
members=""
apply=0

while [ $# -gt 0 ]; do
  case "$1" in
    --coder-url) coder_url=$2; shift 2 ;;
    --token-file) token_file=$2; shift 2 ;;
    --source) source=$2; shift 2 ;;
    --var-file) var_file=$2; shift 2 ;;
    --org) org=$2; shift 2 ;;
    --template) template=$2; shift 2 ;;
    --member) members="$members $2"; shift 2 ;;
    --apply) apply=1; shift ;;
    -h|--help) sed -n '2,18p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

fail=0
case "$coder_url" in
  https://?*) : ;;
  *) echo "blocked: --coder-url must be https" >&2; fail=1 ;;
esac
[ -n "$token_file" ] && [ -r "$token_file" ] || { echo "blocked: --token-file missing/unreadable" >&2; fail=1; }
[ -n "$source" ] && [ -d "$source" ] || { echo "blocked: --source must be the template directory" >&2; fail=1; }
[ -n "$var_file" ] && [ -f "$var_file" ] || { echo "blocked: --var-file missing" >&2; fail=1; }
[ -n "$org" ] || { echo "blocked: --org is required" >&2; fail=1; }
[ -n "$template" ] || { echo "blocked: --template is required" >&2; fail=1; }
count=$(printf '%s\n' $members | grep -c . || true)
[ "$count" -eq 2 ] || { echo "blocked: exactly two verified member UUIDs are required" >&2; fail=1; }
for member in $members; do
  case "$member" in
    [0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-*) : ;;
    *) echo "blocked: bad member UUID $member" >&2; fail=1 ;;
  esac
done
[ "$fail" -eq 0 ] || exit 1

# The runtime pack carries the official CLI; never a locally compiled fork.
coder_bin=${CODER_BIN:-/data/lab-candidate-r8/runtime-pack/bin/coder}
[ -x "$coder_bin" ] || { echo "blocked: official coder CLI not found at $coder_bin" >&2; exit 1; }

echo "plan:"
echo "  1. tar the template source: $source"
echo "  2. $coder_bin login --url $coder_url (token from $token_file)"
echo "  3. create template '$template' in org $org if absent"
echo "  4. push a version with --var-file $var_file (cpu-small profile)"
echo "  5. restrict the version to members:$(printf ' %s' $members)"
echo "  6. publish to those members only after namespace/Home/admission are Ready"

if [ "$apply" -eq 1 ]; then
  echo "apply requested, but member ACL + publish are a joint step: run with the operator during the window" >&2
  exit 1
fi
exit 0
