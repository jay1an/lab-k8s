# R33 single-T4 GPU pilot (candidate, not deployable)

This directory is the W3 registration/execution plan for **one** whole Tesla T4
(1 vCPU / 2 GiB / 1 GPU). It does not create a template, image, grant, quota,
PV/PVC or workspace. Placeholders must be replaced by the coordinator.

## Inputs and ownership

- W1: a verified GPU image digest + environment ID `gpu-t4-pytorch-r33`; import
  to both compute-node caches; verify CUDA/PyTorch and non-root startup.
- W2: server-side GPU type `tesla-t4-16gb`, pool `gpu-standard`, one-card
  grant/reservation and budget for the validated pilot owner; helper must emit
  `gpu_type_id`, `gpu_count=1`, `gpu_node_selector_json` with
  `lab.example/gpu-model=Tesla-T4`, `gpu_visible_memory_bytes=16106127360`,
  `gpu_whole_card=true`, `gpu_mixed_card_node=false`.
- W3 profile: `deploy/coder-pilot/workspace/profiles/gpu-t4-r33.tfvars` and
  `environment-catalog-r33-gpu.yaml`. It maps the GPU environment to Jupyter
  and grants only the synthetic/approved owner `0a985f29-...` both read-only
  public claims. Render the final owner/image with
  `python3 render_gpu_profile.py --owner <uuid> --image <digest> --out <file>`;
  the base profile's placeholder is deliberately refused by the validator.
  Current CPU profile/template version is untouched; this is a new independent
  template version, not an edit of the active CPU 68050cc3 version.
- Pilot owner: r22a (validated UUID filled by coordinator); Home stays the
  existing Longhorn RWX `/home/<short-name>`; `/models` and `/datasets` remain
  read-only; Scratch/old SSD disabled; monitor/terminal profile unchanged.

## Registration order

1. Replace the profile placeholder digest **only after** W1's image is imported
   and verified; run `python3 check_gpu_profile.py --profile ...` until it
   passes (placeholder is refused by default). Do not use the placeholder for a
   real template version.
2. W2 creates the pilot's GPU type/grant/budget and reservation through normal
   admin APIs, not SQL; ensure `gpu_count=1`, T4 model, pool `gpu-standard`.
3. Create an independent Coder template/version from this module with the GPU
   profile, environment catalog and public-claim map for only the approved
   pilot owner. Keep CPU active version/default environments unchanged.
4. Preflight the template version with a synthetic plan/import; confirm the
   helper output and admission Decision carry the binding before any real
   workspace is created.
5. Coordinator creates one temporary pilot workspace; user runs small CUDA
   tensor computation, reads back the result, checks `/models` `/datasets`
   read-only, Home writable, `workspace-status` T4 card/UUID/used/total/util,
   and VS Code/Jupyter/terminal entry.
6. Stop/delete only the temporary pilot workspace; observe GPU allocation/
   reservation release, then confirm Home files remain. Do not stop r22b or
   run historical cleanup scripts.

## Verification boundaries

- The workspace sees only its device-plugin-assigned T4; no
  `NVIDIA_VISIBLE_DEVICES=all`, privileged/hostPath/hostPID, host GPU or
  `/proc` access.
- CPU branch remains 0 GPU and existing CPU RMS unchanged.
- `nvidia-smi` is not proof of CUDA; use a small tensor op and correct readback.
- Quota/Grant is updated by Runtime/Policy reconciliation only; do not hand-patch
  ResourceQuota. Verify `persistentvolumeclaims`/`requests.storage` still include
  Home (and approved public claims), and GPU hard accounting is from W2.
- This candidate is **not deployable** until W1 digest, W2 refs and the pilot
  owner UUID are filled; report all pending values rather than treating this
  fixture as live.

## Reproduce the actual W2 decision

The captured `w2-actual-decide.json` comes from W2's actual handler in an owned
temporary copy and loopback PostgreSQL. Re-run:

```sh
python3 w2-producer/run_w2_producer.py \
  --w2 /home/jay1an/coder/worktrees/w2-round6-auth-evidence \
  --out /tmp/actual-decide.json
```

The producer copies only `services/lab-policy` to a temporary directory, adds
the QA test there, creates/cleans a random database, and never writes the W2
source tree or production data. The W3 consumer test reads this JSON via the
real HTTPProvider/StrictProvider and complete Handler.Review.
