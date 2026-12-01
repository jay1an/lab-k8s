# R31F W2 correction: usage status, flat metadata, public claims

Product ref (report). Adds/updates `contracts/r31/HANDOFF.md`; no new endpoint.

## Workspace usage response

Keep `workspace_id/build_id/agent_id/status/collected_at/source/spec`, flat CPU fields, and
`memory.usage_includes_cache` (maps producer `includes_cache`). Add:

```json
"gpus_status": "none|fresh|stale|unavailable"
```

- `gpus` remains an array. `gpus_status=none` is the only way to mean "confirmed zero";
  an empty array with missing/unavailable status is unavailable, not zero.
- Every sub-source (`cpu/memory/disk`) has its own status. `unavailable`/`unknown` clears
  numeric fields; numbers are never promoted to fresh. `limit_vcpu` must be >0; 0 is invalid.
- `gpus_status` mismatch/invalid rows -> unavailable and invalid GPU rows have null values.
  A valid GPU row inherits its actual observed status; never fall back to node-wide cards.
- Bytes are numeric bytes (NVIDIA MiB × 1024²); bytes/percent/limits validated and
  relationships enforced.
- Current build/agent must both be present, valid and exactly associated; otherwise
  unavailable. First build read + metadata share one 5s total context; no list N+1.
- Outer `collected_at` only from official metadata result; >120s stale, never request time.

## Agent metadata `workspace_runtime_v1` (flat)

```json
{"schema_version":1,"owner_id":"uuid","workspace_id":"uuid","pod_name":"pod",
 "cpu":{"status":"fresh","limit_vcpu":8,"usage_vcpu":0.1,"usage_percent_of_limit":1.25},
 "memory":{"status":"fresh","limit_bytes":17179869184,"used_bytes":244318208,"includes_cache":true},
 "gpus_status":"none","gpus":[],
 "disk":{"status":"fresh","path":"/home/user","volume":"registered-volume",
         "total_bytes":105607331840,"used_bytes":16777216,"available_bytes":105590554624}}
```

No nested identity/CPU usage object; producer maps its internal values to this flat shape.

## Public claims in Decision

`constraints.public_volume_claims` is always present for an allowed decision; default `[]`.
It comes only from server config `LAB_PUBLIC_VOLUME_CLAIMS`, a JSON map:

```json
{"<coder-user-uuid>":["models"],"<another-uuid>":["datasets","models"]}
```

Only `models`/`datasets` accepted; invalid UUID/claim fails startup. No public/template input
can add a claim. `volume_claims` no longer includes `datasets`/`models`; it has Home/SSD only.
A decision without this field must deny public claims; W3 must not treat the old broad list as
approval. Approved claims are read-only fixed PVCs; no whole NAS/backup/other Home.

## Runtime/W3 contract

- Owner approved for `models`: `public_volume_claims=["models"]`; unapproved owner `[]`.
- Wrong claim in config rejected at startup; user request cannot change it.
- Home claim remains in `volume_claims`; its existing behavior is unchanged.
- `/models` and `/datasets` only; claimRefs are fixed to owner namespace/claim.
