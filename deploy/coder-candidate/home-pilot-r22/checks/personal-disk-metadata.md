# R23 personal disk metadata template handoff (prepare only)

Template ID **68050cc3-94a0-4f31-95ba-8cefacb957fd**, current active version
`e4438569-...`. Keep the same template ID, current environment
`cpu-vscode-web-v4-145-2`, image catalog, variables and gateway `.205`; keep the current
version available for rollback. Do not create a new template or rebuild the workspace image.

## Source that must be in the new archive

- `deploy/coder-pilot/workspace/scripts/personal_disk_usage.sh` (new real source; one-line JSON);
- `deploy/coder-pilot/workspace/main.tf` new `coder_agent.metadata` block:
  key `personal_disk_usage_v1`, interval 60, timeout 3, `templatefile()` of that script;
- profile `profiles/cpu-small.tfvars` (existing image/catalog variables plus
  `coder_public_gateway_ip = "192.168.1.205"`).

The script uses Python3 `os.statvfs(local.home_path)` only; owner/workspace come from the
official `coder_workspace_owner`/`coder_workspace` datasources and `volume_name` from the
trusted Policy gate. It never accepts a user path, never runs `du`, walks files, reads content,
uses root, installs a daemon, or reads Longhorn `actualSize`.

## Exact archive/upload/version steps (operator, not W3)

```sh
cd /home/jay1an/coder/development
tar --exclude='.terraform' --exclude='*.tfstate' --exclude='*.tfstate.backup' \
  -cf /secure/r23-workspace-template.tar -C deploy/coder-pilot/workspace .
tar -tf /secure/r23-workspace-template.tar | grep 'scripts/personal_disk_usage.sh'
# Upload this NEW tar through the official POST /api/v2/files path. Do NOT reuse the old
# source file_id 529db01a...; it does not contain the new metadata source.
```

Then use the existing verified admin version flow: create a **new templateversion associated
with template 68050cc3-...** through
`POST /api/v2/organizations/{org}/templateversions` (same template ID; current profile
variables/image catalog/gateway `.205`), poll its provisioner job to `succeeded`, read it back.
The live Policy approves this template ID for the CPU pool and validates official build/version
bindings; it has no separate editable static version whitelist. Preserve that mapping and
validation, verify the imported version belongs to this template, and do not invent a DB update.
Only then use the controlled
`PATCH /api/v2/templates/{id}/versions` / active-version action and read back active version,
ACL and variables. Do not publish to everyone or alter other templates.

Rollback is switching back to `e4438569-...`; the old version and current running a1/a2 are not
stopped, restarted or rebuilt by this handoff.

## Acceptance (joint window)

New workspace agent metadata must contain `personal_disk_usage_v1` with one-line JSON matching
the contract; collect as registered non-root UID/GID from the trusted Home mount. Missing key,
old template version, offline agent, malformed JSON, another owner or a PVC/volume mismatch
must not be treated as fresh data. This is display-only and never affects authorization,
READY, quota or release.

## Verification performed locally

```sh
python3 deploy/coder-pilot/workspace/scripts/personal_disk_usage_test.py
# one-line JSON, trusted bindings, non-root statvfs, no du/walk/read
terraform test -filter=tests/import.tftest.hcl
# metadata key/interval/timeout and .205 hostAliases assertions
```

No archive upload, template version creation, active switch, Policy whitelist change or agent
metadata collection was performed by W3.
