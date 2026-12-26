# R33 single-T4 pilot wiring (W2)

Inputs: `inputs.example.json` is a template only; every null UUID must be filled from the
actual centrally-created Coder template/user. Never use it as a production Grant or READY.

## Trusted server path

1. Admin/runtime refreshes trusted GPU inventory from the Resources snapshot:
   `POST /internal/v1/gpu-types/refresh` (runtime role). Only ready/uncordoned/eligible
   compute nodes with complete devices count; actual `tesla-t4-16gb` visible memory is
   16106127360 and nominal 17179869184. Never infer from model labels or utilization 0.
2. Admin maps the independent GPU template/version to `gpu-standard` using the existing
   template→pool mapping; do not edit the CPU template `68050cc3...` variables/default.
3. Trial workspace specification: 1000m CPU / 2GiB memory / 1 standard GPU; grant max
   `max_cpu=1000,max_memory=2GiB,max_gpu_standard=1,gpu_type_id=tesla-t4-16gb`.
   Preserve the member's existing CPU/memory/Home/workspace budgets. For the pilot,
   read the complete current budget and change only the standard-GPU allowance to 1
   through the normal administrator API; do not replace it with the workspace spec.
   Use normal `POST /api/v2/lab/platform/requests` + admin approve, not SQL.
4. `POST /internal/v1/workspaces/admit` for the exact workspace/build/reservation and
   template spec. The admit response freezes the top-level `gpu` object:
   `type_id/count/node_selector/visible_memory_bytes/nominal_memory_bytes/whole_card/
   mixed_card_node`; machine-readable example is `admit-response.example.json`.
5. Helper reads that response and emits only strings:
   `gpu_type_id`, `gpu_count`, `gpu_node_selector_json`, `gpu_visible_memory_bytes`,
   `gpu_nominal_memory_bytes`, `gpu_whole_card`, `gpu_mixed_card_node`.
   The template must map selector to `nodeSelector` and request exactly one
   `nvidia.com/gpu`; do not set `NVIDIA_VISIBLE_DEVICES=all`.
   Runtime admission is a separate channel: `POST /internal/v1/admission/decide`
   returns flat `constraints.gpu_type_id/gpu_count/gpu_node_selector/...` alongside
   the complete trusted Home constraints. Do not substitute the helper fixture for
   this real HTTP response.
6. Stop/release only through the trusted Runtime observation path; a UI button cannot release
   the reservation early. Same build/intent replay returns the same reservation and does not
   deduct a second card.

## Current source/call points

- inventory: `internal/store/gpu_snapshot.go`, `internal/httpapi/gpu_refresh.go`
- type/capacity admission: `internal/store/gpu_inventory.go` (`gpu_types ... FOR UPDATE`)
- constraints/Decision: `internal/store/runtime.go` (`GPUModels/GPUTypeID/...`)
- helper: `cmd/lab-policy-helper/main.go`
- existing isolated coverage: `internal/store/gpu_inventory_test.go`
  (last-card race, same-build replay, unknown capacity), `cmd/lab-policy-helper/helper_gpu_test.go`.

## Boundaries

Do not create a real Grant/template/budget or change current r22b. The pilot member is r22a
only after the admin approves one T4. Real cluster/GPU/UUID/Secret and deploy remain central.
