#!/bin/sh
# Validate the helper wiring against the pinned providers. No cluster, no root.
#
# Offline: point TF_CLI_CONFIG_FILE at a .terraformrc that has a
# filesystem_mirror containing coder 2.20.0 and external 2.3.4, and Terraform
# will not touch the network.
#
#   TF_CLI_CONFIG_FILE=/path/to/tfrc sh validate.sh [workdir]
set -eu
here=$(CDPATH='' cd -- "$(dirname "$0")" && pwd)
work=${1:-"$(mktemp -d)"}
terraform_bin=${TERRAFORM_BIN:-terraform}

cp -r "$here/testdata/template/." "$work/"
cd "$work"
"$terraform_bin" init -backend=false -input=false >/dev/null
"$terraform_bin" validate
"$terraform_bin" providers
