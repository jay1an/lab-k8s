# R31 workspace usage contract (W2)

Endpoint (public, same auth as `/workspaces`):

`GET /api/v2/lab/platform/workspaces/{workspace_id}/usage`

- anonymous 401; other owner / unknown workspace 404;
- reads current Agent metadata `workspace_runtime_v1`; no list N+1 calls, 5s total budget;
- config `spec` comes from the exact current-build binding; if build does not match, null;
- usage limit/used come only from metadata; 0 vs unknown distinct; GPU authorization never
  uses these values.

## Response

```json
{
  "workspace_id": "uuid",
  "build_id": "uuid|null",
  "agent_id": "uuid|null",
  "status": "fresh|stale|unavailable",
  "collected_at": "RFC3339|null",
  "source": "coder_agent",
  "spec": {"cpu_millicores": 8000, "memory_bytes": 17179869184},
  "cpu": {
    "status": "fresh|stale|unavailable",
    "limit_vcpu": 8,
    "usage_vcpu": 0.0078,
    "usage_percent_of_limit": 0.0975
  },
  "memory": {
    "status": "fresh|stale|unavailable",
    "limit_bytes": 17179869184,
    "used_bytes": 244318208,
    "usage_includes_cache": true
  },
  "gpus": [
    {"status":"fresh","uuid":"GPU-...","model":"...","memory_total_bytes":0,
     "memory_used_bytes":0,"utilization_percent":0}
  ],
  "disk": {
    "status": "fresh|stale|unavailable",
    "path": "/home/user",
    "volume": "home-...",
    "total_bytes": 105607331840,
    "used_bytes": 16777216,
    "available_bytes": 105590554624
  }
}
```

- Unknown metric -> null; a missing sub-source gets `status=unavailable` without turning the
  whole response into 0.
- `gpus` empty only when configuration has 0 GPUs and visibility was checked; collection
  failure must use `status=unavailable`, never node-wide cards.
- outer `collected_at` is official metadata time; >120s stale; no request time renewal.
- `memory.used_bytes` includes page cache (`usage_includes_cache=true`).
- `disk.path/volume` are from trusted metadata; never used for authorization.
- `/me`/list endpoints do not include this payload; cards fetch on demand.

## Metadata shape `workspace_runtime_v1` (W1/W3 producer)

JSON in `result.value`; server validates owner_id/workspace_id against authenticated current
workspace and checks the current build/agent association from Coder before accepting.

```json
{"schema_version":1,"owner_id":"uuid","workspace_id":"uuid",
 "cpu":{"limit_vcpu":8,"usage_vcpu":0.0078,"usage_percent_of_limit":0.0975},
 "memory":{"limit_bytes":17179869184,"used_bytes":244318208,"includes_cache":true},
 "gpus":[{"uuid":"GPU-...","model":"...","memory_total_bytes":0,"memory_used_bytes":0,
          "utilization_percent":0}],
 "disk":{"path":"/home/user","volume":"home-...","total_bytes":105607331840,
         "used_bytes":16777216,"available_bytes":105590554624}}
```

Sub-source failure can set `"status":"unavailable"` and nulls. Numeric fields must be finite,
non-negative, JS-safe; relationships (usage<=limit, used<=total, available<=total) required.

## NAS public claims (R31 boundary)

Policy currently authorizes only the fixed server-side names `datasets` and `models` in
`Constraints.VolumeClaims`; it does not accept a claim/PV/NFS path from user or template
input. W3 should register/apply only these fixed public PVCs (`/nas/datasets`,
`/nas/models`) with the approved read-only policy; no whole `/nas`, backup directory,
other owner's Home, or arbitrary NFS/hostPath. A future registration entry must be
server-side and allowlist-only; this round adds no public write or user-controlled claim.
