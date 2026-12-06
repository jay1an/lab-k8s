# R39 W2 multi-card tier grant handoff

Product `32eb6fd` (+ MaxUses fix).

## Request

`POST /api/v2/lab/platform/requests`:

```json
{"pool":"gpu-standard","gpu_tier":"standard","gpu_count":2,
 "duration_seconds":3600,"reason":"two T4"}
```

- `gpu_count` optional, default 1, 1..16; server writes `spec.gpu_standard` (or premium)
  and keeps CPU/RAM zero; `spec` is not required.
- Old typed requests with `gpu_type_id` remain; old clients omitting `gpu_count` get 1.
- Response includes `gpu_tier=standard`, `gpu_scope=tier`, status PENDING, count.

## Approval

`POST /admin/requests/{id}/approve` accepts optional `gpu_count`:

```json
{"gpu_count":1,"valid_from":"...","valid_until":"...","reason":"one card"}
```

It must be 1..requested count. A tier grant stores the approved count in
`max_spec.gpu_standard/premium`, `max_concurrent=count`, a large lifetime-use bound (validity
and live-card count are the real limits). Grant response includes `spec.gpu_tier`,
`spec.max_spec`, `valid_from/until`.

- Concurrent approvals are serialized on the subject; a second active tier grant for the same
  subject/pool is rejected with `CONFLICT` (do not stack duplicate requests).
- Old type/untyped grants keep strict type/spec+validity/uses/concurrency semantics.

## Creation

Admission checks trusted `gpu_type_id` in the same pool, card availability, CPU/RAM/workspace
account quota and live cards under the grant:
- grant2 + one workspace with 2 cards: one reservation;
- grant2 + two workspaces with 1 card each: two reservations;
- third card denied (`QUOTA_EXCEEDED`, reason `grant_concurrency`);
- released card remains reusable until grant expiry;
- expired grant blocks new starts; running instances keep normal stop/release.
