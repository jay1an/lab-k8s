# Trusted GPU T4 node verification (W2 R35)

Product `a5d7fb2`.

## Resources evidence (additive)

`services/lab-resources` snapshot now emits:

- each node `labels` (full Kubernetes node label map);
- each GPU device `uuid` from the trusted nvidia-smi telemetry sample.

Policy accepts a snapshot only when `labels` is an object; `uuid` is optional in the wire
schema but required for a device to be counted as a verified whole card.

## Policy verification

For every `tesla-t4-16gb` candidate node, all of these must hold:

- role `compute`, Ready true, cordoned false, `workspace_eligible` true;
- fresh inventory + allocation sources with `fresh_until > now`; stale/expired sources
  withdraw new capacity (`capacity_known=false`, `available=NULL`) but do not change any
  existing reservation;
- node labels contain **every** key/value of the server-owned `gpu_types.node_selector`
  (currently `lab.example/gpu-model=Tesla-T4`); missing/extra/mismatched labels reject;
- `physical_gpu_count > 0`, GPU device list length equals physical count, allocatable
  `nvidia.com/gpu` equals physical count;
- every device has a unique non-empty UUID, canonical model `Tesla T4`, and exactly
  16106127360 or 17179869184 bytes; mixed/unknown model, duplicate/missing UUID, or any
  non-T4 device rejects the whole node;
- `whole_card=true`, `mixed_card_node=false`.

Only after those checks does Policy set `node_selectors_verified=true` and `total/available`
for the type. A rejected/missing node sets verified false and capacity_known false; active
RESERVED/COMMITTED reservations are preserved and continue to subtract from any later
verified total.

## Registration input

`services/lab-policy/scripts/gpu-pilot-r33/seed_gpu_pool.py` consumes a private copy of
`seed-gpu-pool.example.json` (fill one real independent GPU template UUID) and emits the
repository's existing candidate seed SQL for `gpu-standard` + `pool_templates`; placeholders
or non-`gpu-standard` templates are refused. Run only through the existing candidate seed
review/apply flow, not against production.

Required pinned pool: `gpu-standard`, open, GPU model `Tesla T4`, approval for `basic`,
max lease 86400. The template UUID must be distinct from the CPU template; do not reuse
`68050cc3...` or turn on CPU template GPU options.
