# R22K CPU template gateway handoff (operator; prepare only)

Template ID **68050cc3-94a0-4f31-95ba-8cefacb957fd**, current active version
`e40be3c5-4e4b-4f52-982e-3b98cd16647d`, environment `cpu-vscode-web-v4-145-2`.
Keep the same template ID and keep the old version available for rollback. Do not create a
new template, do not change the image/environment, do not edit running Pods.

## Source inputs already aligned

- `deploy/coder-pilot/workspace/main.tf`: `coder_public_gateway_ip` default now `192.168.1.205`;
- `deploy/coder-pilot/workspace/profiles/cpu-small.tfvars`:
  `coder_public_gateway_ip = "192.168.1.205"`;
- Runtime deployment: `--workspace-public-gateway=192.168.1.205` and
  `LAB_WORKSPACE_PUBLIC_GATEWAY=192.168.1.205`; invalid/CIDR/empty values emit no gateway rule
  (fail closed), not a broad CIDR.

## Minimal new-version plan (same template ID)

Use the existing controlled Coder admin session and official API/provisioner path; only the
workspace source/profile from this tree is the new archive. Keep tokens in protected files; no
token/password in argv or logs.

1. Capture old state: template ID, old version ID `e40be3c5...`, ACL members, active version.
2. Build the archive from the existing `deploy/coder-pilot/workspace` source (same provider,
   cached images) with `coder_public_gateway_ip=192.168.1.205`; do not rebuild the workspace
   image.
3. Upload the archive through the existing `POST /api/v2/files` path, then create a **new
   templateversion associated with template 68050cc3...** through the same verified
   `POST /api/v2/organizations/{org}/templateversions` flow used by
   `deploy/candidate-config/identity/publish_template.py` (pass the existing template ID, not a
   new template name). Poll the provisioner job to `succeeded`; read back the new version.
4. Before switching, add the new version ID to the Policy template/version whitelist while the
   old version remains allowed. Do not widen to all versions or all organizations.
5. Switch only this template's active version with the existing controlled
   `PATCH /api/v2/templates/{id}/versions` `{"id":"<new-version>"}` flow (or the equivalent
   already-verified admin UI action); read back active version and ACL.
6. Create no new workspace until both Runtime deployment and new template version are active;
   existing stopped/old workspaces and Homes remain. Existing running Pods are not edited.
7. Rollback: switch active version back to `e40be3c5...`; the old version and old gateway
   compatibility route remain.

## Acceptance (joint window, not W3)

New workspace pod must contain
`hostAliases: coder-candidate.lab.internal -> 192.168.1.205`; Runtime-generated workspace egress
must contain exactly one `/32` TCP443 ipBlock for `192.168.1.205`, no CIDR/LAN/NAS widening.
Only then verify the Agent downloads/registers through public HTTPS and the Web Terminal/IDE
connects; Pod Running alone is not acceptance. The old `10.0.0.179` legacy route remains for old
Home NFS and is not removed.
