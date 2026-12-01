# R31 public NAS candidate (static PV/PVC, read-only)

Scope: first two verified owners only (A/B); external NAS `192.168.1.201` is never joined to
Kubernetes. Personal Home stays Longhorn; `/nas`, backup and platform dirs are not mounted.

## Render

```sh
python3 render_public_nas.py --owners <A-uuid>,<B-uuid> --out /secure/public-nas-r31.yaml
```

For each owner it emits two PVs (`lab-public-models-<uuid32>`, `lab-public-datasets-<uuid32>`)
and two PVCs named `models`/`datasets` in `coder-u-<uuid>`:
- NFS CSI `nfs.csi.k8s.io`, exact server `192.168.1.201`, shares `/nas/models` `/nas/datasets`;
- Retain, ReadOnlyMany, `mountOptions: [ro]`, `csi.readOnly: true`, no whole `/nas`;
- PVCs pin the matching PV; no dynamic provisioning, no capacity accounting for personal Home.

The template maps owners to approved claims with the admin-only
`public_volume_claims` variable (default `{}`), not the legacy global
`enable_public_volumes`; unknown owners get no mounts. W2 must include exactly the same
`models`/`datasets` claim names in the per-owner `PublicVolumeClaims` decision. Runtime admission
accepts only those claims and rejects any mount with `readOnly=false`; unrelated Home, backup
NFS, hostPath, arbitrary NFS or a removed readOnly flag are still denied.

## Preconditions / tests

- Create PV/PVC only after NFS CSI and the exact public dirs exist; do not chmod/chown NAS or
  personal volumes. 99:99 mapping is unverified; joint test must prove read-only and write
  denial, plus backup/other-owner endpoints blocked from workspaces.
- `test_render.py` checks 8 objects for A/B, exact paths/server, Retain/RO/mountOptions, and
  rejects missing/duplicate/extra owners.
- No apply/cluster/Secret/NAS access here; publishing remains central/operator work.

## Remaining dependencies

W2 public claim approval and the W3 template new version; W4 UI; actual NFS CSI/PV binding and
read/write denials; no automatic workspace update.
