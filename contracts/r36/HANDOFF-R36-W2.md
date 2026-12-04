# R36 W2 per-GPU visibility contract

Product `29925e4`.

Internal Resources node evidence (optional, never public):

```json
"gpu_assignment": {
  "observed_at":"RFC3339", "status":"fresh|stale|unknown",
  "items":[{"gpu_uuid":"GPU-...","allocation":"allocated|unallocated|unknown",
            "pod":{"namespace":"...","name":"...","uid":"...","container":"..."}}]
}
```

- Fresh + <120s evidence is applied per UUID; duplicate UUID, malformed item, duplicate pod
  mapping or stale/unknown source makes affected cards `allocation=unknown`.
- Public `gpu_devices[].allocation` is retained. `workspace_name` is optional and appears only
  when the requester is the binding owner or a Lab admin, and the Pod UID -> `gpu_pods`
  (same node/namespace/workspace/build) -> current `workspace_bindings` chain is exact.
- Public response strips `gpu_assignment`, `gpu_pods`, Pod UID/namespace/container.
- `permission_label` is generated from the GPU type catalog (`standard` -> 标准,
  `premium` -> 高性能, unregistered -> 未分类); it is display-only.
- Missing `gpu_assignment`/old snapshots keep previous allocation and 200; no raw evidence.
