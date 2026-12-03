# R35B selector poisoning + snapshot compatibility (W2)

Product `93c0707`, additive to `HANDOFF-GPU-TRUST.md`.

- A type selector is valid only if **every node matching that selector** is a complete,
  pure, whole-card instance of that exact type. A sibling with the same T4 label but mixed/
  unknown/duplicate/missing devices, or a T4 device under a missing/mismatched label, marks
  the type unsafe: `node_selectors_verified=false`, `capacity_known=false`, `available=NULL`.
  Existing RESERVED/COMMITTED reservations remain untouched.
- Two pure T4 nodes with the same label still produce total 4 / available 4.
- Resources snapshot HTTP validation treats `nodes[].labels` and `gpu_devices[].uuid` as
  optional for display compatibility with pre-upgrade Resources. Missing UUID devices are
  never counted as GPU authorization evidence (store still requires non-empty unique UUID).
- Pages remain 200 for old snapshots; GPU type availability may be false until new evidence.
