# R49 independent exchange storage candidates

This directory is a new, isolated candidate package. It does not execute cluster, NAS, sudo,
identity or production operations. No `/exchange` mount is installed by this package.

- `contract.py`: validates the shared storage binding contract (`storage_id` 32 lowercase hex,
  `coder_uuid`, `nc_uid`, `posix_uid`, `enabled`, `generation`) and generates one static
  prebound PV/PVC per binding. Ordinary UIDs 64001/64002 (or another approved distinct UID pair)
  are preserved; UID 0, 99 and duplicate UID/coder/UUID/Nextcloud bindings are rejected.
- Candidate PV/PVC:
  - PV/PVC names are derived from storage_id; `storageClassName: ""`; PV `claimRef` statically
    prebinds the exact namespace/name; `persistentVolumeReclaimPolicy: Retain`; ReadWriteMany;
    NFS v4.1 with `nosuid,nodev,noexec`.
  - NFS path must be exactly `<export-root>/<storage_id>` where export-root is a dedicated
    `/exports/exchange`-style root. `/nas`, `/mnt/nas`, `/exports` root and parent/traversal
    paths are refused. Only one storage_id child is exported per PV; there is no parent bypass.
  - NAS export must use `root_squash` (never `all_squash`, which merges ordinary UIDs; no
    `no_root_squash`) and an explicit client allowlist of the approved T4 nodes.
  - Candidate output defaults to `enabled: false` and annotation
    `lab.apple1ab.site/exchange-enabled: false`. `--enable` is an explicit local toggle for
    verified staging; it is not a publish operation.
- `verify.py` consumes a candidate plus an evidence object and returns per-check
  `verified`/`unverified`/`failed` and `publishable`. Checks with no evidence are `unverified`
  and block publication; a `failed` check blocks publication; candidate disabled also blocks.
  Required evidence is NAS export/path/client/root-squash/UID preservation, two-UID identity
  probes, node scope, workspace-to-NFS 111/2049 network policy, quota, ENOSPC/full-disk,
  backup/restore digest and wrong-person/overwrite checks, and single-user backup deletion.
  This local verifier validates evidence structure and consistency; it does not itself prove an
  external NAS probe or an independent off-site backup.
- `backup.py` provides an isolated per-binding backup vault: streaming copy, manifest SHA-256,
  restore only to the matching binding (wrong-person/target-overwrite refused), digest readback,
  and deletion only by the owning binding. It has no production target or encryption key.
- `cli.py` generates candidate JSON; `--evidence` attaches verifier output. Default is disabled.
- `CHECKLIST.md` lists field checks, mounts, minimum permissions, backup/retention and rollback.

Tests run from this directory:

```sh
cd deploy/platform/exchange
python3 -IB -m unittest discover -s tests -v
python3 -IB cli.py --bindings fixture-bindings.json --server 192.168.1.201 --clients lab-t4-01 lab-t4-02
```

## Deployment prerequisites and limits

W2 binding output must supply the contract fields and a unique `storage_id`; this package uses
only synthetic bindings in tests. Before enabling a candidate, the coordinator must collect
the `CHECKLIST.md` evidence on an independent NAS export and a disposable test Pod pair; any
unverified check must leave the feature disabled and must not publish PV/PVC. The final NAS
must have independent quota, snapshot/off-site backup policy, per-user restore proof and
network policy blocking workspace direct access to NFS ports. The current `/nas` export and
workspace read-only public mounts are not modified, and no parent export may be used as a
shortcut. Real NFS UID/root-squash behavior, quota/full-disk behavior, network isolation and
off-site restore remain field work.

## R49-02 hardening

- Verifier now requires `status == "verified"` for every evidence item; `unverified`, missing,
  malformed or failed data always blocks publication. It regenerates/compares the complete
  static PV/PVC/claimRef/namespace/Retain/generation structure, so mutated `pvc.spec.volumeName`,
  claim name, namespace or storage fields cannot be published.
- Every PVC namespace and PV `claimRef.namespace` is `coder-u-<coder_uuid>`; a shared
  `coder-exchange` namespace is never emitted. Claim names remain `exchange-<storage_id>`.
- Backup metadata is stored beside the payload (`<snapshot>.manifest.json`), not inside the
  user payload tree. A user file named `backup-manifest.json` is restored unchanged. Restore
  validates relative paths, no cross-root/symlink entry, digest/size, wrong binding and
  overwrite; backup walk errors are not silently skipped. Distinct snapshots can each be
  restored independently.
