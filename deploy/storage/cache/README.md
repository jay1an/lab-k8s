# Node shared cache: versioned, read-only, node-local

The first phase deliberately implements a **manual** cache: an administrator
pre-warms a reviewed source tree onto a compute node's data SSD, publishes it
as an immutable version with checksums, and Pods mount that version read-only.
There is no automatic prefetch, eviction or cache-aware scheduling in this
phase, and the UI must not claim cache hits that were not observed.

## Publish contract

```
/data/lab-cache/<resource>/<revision>/
    manifest.json          version 1, per-file sha256, total bytes, manifestSha256
    <files...>             mode 0444, directories 0555, root-owned
/data/lab-cache/index.json state, references, publish time
/data/lab-cache/.trash/    retired versions, private, recoverable
```

- Resource and revision must be lowercase `[a-z0-9][a-z0-9._-]{0,63}`.
- Publishing a version that already exists is refused: versions are immutable.
- The build happens in `.staging/<random>`, is fsynced, and is moved with
  `rename(2)`, so a reader sees either nothing or a complete version.
- Symlinks, devices and other non-regular files in the source are refused.
- `verify` recomputes every hash and the manifest hash.
- `retire` refuses a version that the index references or that any process has
  open, and refuses when the `/proc` scan is incomplete (non-root). A retired
  version is moved to `.trash/`, never deleted in place.

```sh
# plan (no change)
python3 scripts/storage/cache.py publish --source /data/lab-assets/models/qwen-7b \
  --root /data/lab-cache --resource qwen-7b --revision rev-001

# joint acceptance
python3 scripts/storage/cache.py publish ... --execute
python3 scripts/storage/cache.py verify --root /data/lab-cache
python3 scripts/storage/cache.py reference --root /data/lab-cache \
  --resource qwen-7b --revision rev-001 --namespace u-<id32> --claim cache --action add --execute
```

## Mount contract for W3

`cache.py render` prints a pre-bound `local` PV + ROX PVC:

- PV `cache-<resource>-<revision>`, `local.path=/data/lab-cache/<resource>/<revision>`,
  node affinity on `kubernetes.io/hostname`, `Retain`, `mountOptions: ["ro"]`,
  capacity = bytes + 1 MiB.
- PVC `<same name>` in the user namespace, `volumeName` pre-bound.
- Mount at `/cache/<resource>/<revision>` (or `/cache/<resource>` with a
  versionless symlink owned by root — not implemented in phase one).
- The Pod must not receive `fsGroup`; the mount is read-only and the tree is
  root-owned `0555`, so writes fail even if a mount option were dropped.

## In-use protection and retirement

Before retiring, an operator records the PVC reference with `reference add`.
`retire` then refuses while the reference exists. Removing the reference is a
deliberate act after the workspace is deleted. The `/proc` open-file scan is a
second guard for the case where a Pod still holds the mount without an index
entry. Neither guard can prove "no reader anywhere" on a node the operator
cannot inspect; that is why retirement moves to `.trash` instead of deleting.

## What must be verified at acceptance

1. Two workspaces on the same node read the same version; the second start does
   not re-copy the data.
2. Writes fail from a normal user Pod, and `mount | grep /cache` shows `ro`.
3. `verify` passes before and after a copy; a deliberate bit-flip is detected.
4. A retired version is refused while referenced, and `retire --execute` on an
   unused version leaves the data recoverable in `.trash`.
5. Deleting and recreating a workspace does not remove the cache directory.
