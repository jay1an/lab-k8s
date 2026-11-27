# R24 template package and existing-workspace upgrade handoff (prepare only)

Current template `68050cc3-94a0-4f31-95ba-8cefacb957fd`; old active/rollback
`e4438569-...`; already-approved newer version `2a17498c-04fe-49b9-8f38-2e0090779614`.
Keep all three identities separate. Do not stop/delete a1/a2 or edit their Pods/Home.

## New tar (this source)

`/home/jay1an/coder/target/r24-w3-template/workspace-template.tar` is built from the current
`deploy/coder-pilot/workspace` source. It has directory entries first, no `.terraform/` or
tfstate, includes `scripts/personal_disk_usage.sh`, the new Chinese parameter copy, no
`data.coder_parameter.scratch_gib`, no `/scratch` volume/mount, and the
`personal_disk_usage_v1` metadata. It is not uploaded and does not reuse an old file_id.

Verify before upload:

```sh
tar -tf /home/jay1an/coder/target/r24-w3-template/workspace-template.tar | head
tar -tf ... | grep scripts/personal_disk_usage.sh
tar -xOf ... ./main.tf | grep -E 'personal_disk_usage_v1|scratch_gib|CPU（'
```

## Publish/Policy order

1. Upload the new tar via official `POST /api/v2/files`; create a **new templateversion tied to
   `68050cc3-...`** (same image catalog/environment/variables, gateway `.205`), poll provisioner
   `succeeded`, read back fields: no Scratch parameter, Chinese display/validation, metadata.
2. Keep the existing approved template-to-CPU mapping and official build/version validation.
   This deployment has no editable static version whitelist: do not invent a database update.
   Verify the new version belongs to the same approved template before switching active.
3. Switch only this template's active version via the controlled
   `PATCH /api/v2/templates/{id}/versions` / approved UI action; read back active version and ACL.
   New workspace creation uses the new version; old versions remain for rollback.

## Existing workspace safe upgrade

For each existing a1/a2 (e443 or 2a17498c), in an approved user/coordinator window:

- record current template/version/build and Home PVC/PV IDs; do not delete anything;
- use the normal Coder update/restart-to-new-build path only after the reviewed version is active
  on the approved template; never patch the live Pod directly;
- after the new build verify Agent connected, `/home/<short>` is the same Home volume, files
  persist, `personal_disk_usage_v1` reports the same mount, no `/scratch`, and UID/GID unchanged;
- failure: switch template active version back to e443 (or previous approved version) and
  rebuild normally; Home/PVC/PV and user files remain.

## Evidence/holds

CPU image OCI config (cached): `WorkingDir=/home/dev`, `User=1000`; the init Pod now sets
container `workingDir: "/"` and creates/removes a probe **directory** as the registered numeric
UID/GID, leaving existing files untouched. Production root `/home` mode 0777 is **not** claimed
as fixed isolation; any later narrowing is a separate administrator action limited to this
PVC/path, with risk review, not performed here.

This handoff performs no upload, version creation, active switch, Policy whitelist change,
workspace update or Pod edit.
