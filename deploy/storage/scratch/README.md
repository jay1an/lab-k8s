# Scratch on the worker data SSD (contract and administration)

Scratch is **Pod-scoped**: it lives on a compute node's data SSD, is enforced by
a filesystem project quota, and is reclaimed when the Pod is gone. It is not a
place for the only copy of any result.

## Why not `emptyDir`

The current Coder template uses `emptyDir` (system SSD) with `sizeLimit`.
Kubelet can evict the Pod when the limit is exceeded, but a write may still
succeed before eviction, and the data lands on the 446 GiB system disk. The
requirement is a real filesystem limit on the data SSD, so this design uses
`local` PV + ext4/XFS project quota instead.

## Facts read on 2026-11-13

| Node | System disk | Data disk | Project quota |
| --- | --- | --- | --- |
| `lab-t4-01` | `/dev/sda2` 446 GiB ext4 `/` | `/dev/sdb1` 1.7 TiB ext4 `/data` | **not enabled** (`rw,relatime`) |
| `lab-t4-02` | not reachable as `jay1an` in this session (host key/auth mismatch) | reported ~916 GiB by telemetry | unknown, must be checked |

`lab-control-01` has project quota enabled on `/data` but is a control node and
must not host user scratch.

**Consequence:** the design is implemented and unit-tested, but a real Scratch
volume cannot be created until the data SSDs are checked (and possibly converted
in a maintenance window). That conversion is a root operation reserved for
joint acceptance. Until then, the pilot must keep `emptyDir` and must **not**
claim hard-limited scratch.

## Tool

`scripts/storage/scratch.py`:

```sh
# read-only host check; needs the reviewed root quota helper for the quota state
python3 scratch.py preflight --mount /data --device /dev/sdb1 --helper /opt/lab-storage/bin/quota-helper

# render a plan and the PV/PVC pair; changes nothing
python3 scratch.py allocate --root /data/lab-scratch --workspace <workspace-uuid> \
  --size-mib 200 --uid <workspace-uid> --node lab-t4-01 --namespace u-<id32> \
  --helper /opt/lab-storage/bin/quota-helper

# joint acceptance only
python3 scratch.py allocate ... --execute
python3 scratch.py reclaim --root /data/lab-scratch --workspace <workspace-uuid> --execute
```

`preflight` refuses a mount that is the system disk, lacks `prjquota`/`pquota`,
or whose device does not back the mountpoint. `allocate` reserves a project ID
in `500000..549999` inside a private registry, creates the directory `0700`,
sets project + inherit, writes and reads back the hard block/inode limit, and
only then hands the directory to the workspace UID. It refuses to adopt a
non-empty directory. `reclaim` refuses when the index references the volume, any
process holds a file open, or the `/proc` scan is incomplete; it moves the tree
to `.trash/<stamp>-<workspace>` instead of deleting it.

## Mount contract for W3

- PV `lab-scratch-<node>-<workspace>`, `local.path=/data/lab-scratch/<workspace>`,
  node affinity on `kubernetes.io/hostname`, `Delete` policy, capacity = approved
  MiB.
- PVC `scratch-<workspace>` in the user namespace, pre-bound with `volumeName`.
- Mount at `/scratch`; the quota is enforced by the filesystem, not by the PVC.
- Because the PV is node-pinned, the workspace must be scheduled to the same
  node; if the workspace is recreated elsewhere, allocate a new scratch volume.
- Do not set `fsGroup` on the Pod: it would recursively rewrite ownership.

## Orphan and node-loss handling

- A PVC/PV left behind after a Pod is deleted is found by comparing the registry
  with `kubectl get pvc` and is reclaimed through `scratch.py reclaim`.
- If a node is offline, the directory stays on its SSD; on rejoin, run
  `preflight` again and treat the contents as untrusted (verify owner/mode/limit
  before reuse). Never reuse a scratch directory across workspaces or accounts.
- `Delete` reclaim policy only removes the PV object; the directory is removed by
  `reclaim`, so a failed reclaim is visible instead of silently losing data.

## Acceptance (joint)

1. `df --output=target,source /data/lab-scratch` and `findmnt` show the data SSD.
2. `stat -f` on the scratch directory shows the project quota id; helper `get`
   shows the exact hard limits.
3. Write until the limit: `EDQUOT` must be the failure, not `ENOSPC`.
4. Delete the Pod, run `reclaim`, confirm the directory moved to trash and the
   registry marks `RECLAIMED`; the system disk usage must not change.


## Capability gate (round 2)

`deploy/storage/scratch/capabilities.json` records the verified supply state.
Today `scratchEnabled` is **false**: no dynamic provisioner with project quota
exists, `lab-t4-01` has no `prjquota` on `/data`, and `lab-t4-02` is unverified.

`scripts/storage/scratch-capability.py --capabilities ... --require` exits
non-zero while disabled. The W3 template and the Lab API must reject a Scratch
request greater than 0 in that state; the static `scratch.py` allocator is an
operator tool, not a provisioner, and must not be presented as `scratch-local`.
