# Candidate artifacts (W1 R6)

Read-only inventory, verification and packaging inputs for the official Coder
candidate. Nothing here builds images, installs nodes or touches the live
cluster.

## Inventory

```sh
python3 deploy/candidate-artifacts/inventory.py \
  --root /home/jay1an/coder/snapshot-2026-11-13/assets \
  --root /home/jay1an/coder/snapshot-2026-11-13/releases \
  --max-hash-bytes 134217728 \
  --output target/candidate-artifacts/inventory.json
```

Records path, size, SHA-256 (or `not_hashed_above_cap`), ELF architecture and
official/custom classification. It does not execute artifacts and refuses to
overwrite an existing output.

## Runtime pack

```sh
python3 deploy/platform/runtime/build-pack.py --candidate \
  --coder <official coder v2.38.7> --terraform <linux amd64> \
  --providers <terraform providers mirror> --output <new dir> \
  --image-ref registry.lab.internal/coder-runtime:<rev>
python3 deploy/platform/runtime/build-pack.py --verify <dir>
```

`--candidate` rejects a binary containing `+lab.` so the customized pilot build
cannot be presented as the official candidate. Provider executables keep mode
0755; lock/metadata files stay 0644. The pack contains SHA256SUMS and a manifest
with file hashes; it deliberately has **no image digest** until integration
builds and records one.

## Image candidate (not built here)

`deploy/platform/runtime/Dockerfile` plus the pack context is the complete
input. Integration must build, record the image digest separately from the file
hash, import it to the node cache and update `manifest.json`; this worker does
not use docker/containerd sockets or push images.

## Official vs custom

Candidate packs are built from the official Coder `v2.38.7` binary by pinned
SHA-256 (`--official-coder-sha256`); a stub, non-ELF, hash-mismatched or `+lab.`
binary is refused. The pack carries `bin/lab-policy-helper`, a candidate
`terraformrc` mounted at `/opt/lab/runtime/providers`, and the image Dockerfile.
Read-only consumption: mount the pack PVC at `/opt/lab/runtime` as UID 1000;
no emptyDir hand-fill and no provider download at runtime. The static Retain
PVC example lives in `deploy/candidate-artifacts/runtime-pvc.yaml`.

Official Coder `v2.38.7` artifacts (chart, image digests) are listed in
`manifest.json`. The `+lab.local.password` binary and its source archive are
recovery inputs for the live pilot only; they must never enter a candidate pack.
