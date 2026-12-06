# R38 W2 GPU-tier API handoff

Product `58f0108`.

## Request by tier (new; old type request remains)

```http
POST /api/v2/lab/platform/requests
{
  "pool": "gpu-standard",
  "gpu_tier": "standard",
  "duration_seconds": 3600,
  "reason": "T4 pilot",
  "spec": {"cpu_millicores": 1000, "memory_bytes": 2147483648}
}
```

- `gpu_tier` is `standard|premium` and must match `gpu-standard|gpu-premium`.
- First release forces one card; `gpu_type_id` is rejected in the tier request.
- Response includes `pool`, `gpu_tier`, `spec.gpu_standard=1` (or premium), status PENDING.
- Old typed request `{"pool":"gpu-standard","spec":{...,"gpu_standard":1,"gpu_type_id":"tesla-t4-16gb"}}`
  remains compatible.

## Approval / grant

Normal admin `POST /admin/requests/{id}/approve` issues a grant with
`spec.gpu_tier=standard|premium`, `max_spec.gpu_standard=1` (or premium), a 1-card max,
validity window, and existing `max_uses/max_concurrent`. Tier grant does **not** raise CPU/RAM
limits; only GPU headroom is added. Old type-specific grants still match their exact type and
keep old headroom semantics.

At creation, Runtime admission requires a trusted `gpu_type_id` whose catalog tier matches the
pool (standard/premium), along with CPU/RAM/workspace quota. Tier grant rejects cross-tier types,
missing type, expired/revoked/exhausted grant. Existing running reservations stay until normal
stop/release; grant expiry blocks new starts, it does not force-stop a running workspace.

Error samples: `VALIDATION_FAILED` (tier/pool mismatch, multiple cards), `APPROVAL_REQUIRED`
(no grant), `GRANT_EXPIRED`, `GRANT_REVOKED`, `QUOTA_EXCEEDED` (CPU/RAM/capacity/concurrency),
`ACCESS_DENIED` (type not in pool).

## Type/environment/availability

`GET /api/v2/lab/platform/gpu-types` returns `items` plus comparable tiers:

```json
"tiers": {
  "standard": {"registered_types":1,"capacity_known":true,"total":4,"available":3},
  "premium":  {"registered_types":0,"capacity_known":false,"total":null,"available":null}
}
```

`/environments` remains the approved image/version catalog; W3 resolves a selected environment
version to its pinned image and validates that the selected type is in the same pool. Values are
null/`capacity_known:false` when incomplete, not zero. Per-card `gpu_devices[].allocation` and
authorized `workspace_name` remain as in R36.
