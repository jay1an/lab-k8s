# R35G internal gpu_pods + no synthetic external occupancy (W2)

Product `6523f0e`, additive to R35F.

- `gpu_pods` remains accepted in the internal Resources snapshot used by GPU refresh
  (`/internal/v1/gpu-types/refresh` path), but the public
  `GET /api/v2/lab/platform/resources/snapshot` response strips `gpu_pods` from every node
  after validation. Ordinary members get 200 with the normal node-aggregate shape only.
- Capacity accounting no longer invents an external card for an unmatched COMMITTED
  reservation. `external = max(node_allocated - matched_current_gpu_pods, 0)`; active
  RESERVED/COMMITTED reservations still subtract once.
- Consequences: 4 cards, node allocated=0, one COMMITTED reservation -> 3; old committed
  missing evidence + one real external allocated card -> 2; matched managed running card ->
  3; stopped/released -> 4.
