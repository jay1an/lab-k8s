# R30F W2 correction: observation input/atomicity

Product ref `1928338`. Additive/corrective to `contracts/r30/HANDOFF.md`.

## Input rules (W1 producer)

```json
{
  "owner_id": "uuid",
  "volume_name": "registered current Home volume",
  "backend_kind": "nfs|longhorn",
  "observed_at": "optional outer timestamp (fallback for inner times)",
  "usage": {
    "used_bytes": 0,
    "source": "project_quota|filesystem_quota",
    "project_id": 100000,
    "observed_at": "..."
  },
  "location": {
    "kind": "nfs|longhorn",
    "nodes": [{"name": "lab-control-01", "disk_path": "/data/... or null"}],
    "observed_at": "..."
  }
}
```

- `used_bytes` MUST be present and an integer; missing/null is rejected (not 0). Real 0 is
  stored/displayed as 0.
- `source` only `project_quota` or `filesystem_quota`. W1 must map its internal
  `measurement.source=quota-helper` to the measurement kind; it is not accepted raw.
- inner `usage.observed_at`/`location.observed_at` are preferred; if omitted, outer
  `observed_at` is used. At least one resulting timestamp is required; future >5m rejected.
- `disk_path:null` (or omitted) means the trusted observer knows the node but not its disk
  path; the public node renders `"disk_path":null`. Use `location.status=unavailable` with
  `nodes:[]` when the location itself is unknown.
- Whole body is validated before any write. Location+usage are committed in one transaction;
  wrong project/source/time/volume/backend or any DB error changes neither row.
- Each row remains monotonic per owner+volume; older/out-of-order samples do not replace.
- No credentials, generic exec, public write, or arbitrary owner/path.

## Public sample (quota usage, Longhorn Agent unavailable)

```json
{
  "status": "READY",
  "quota": {
    "configured": true,
    "hard_limit_bytes": 107374182400,
    "used_bytes": 0,
    "enforce": "project_quota",
    "usage_status": "fresh",
    "usage_observed_at": "2026-12-01T06:00:00Z",
    "usage_source": "project_quota"
  },
  "backend": {"volume_name": "home-..."},
  "disk_usage": {
    "status": "unavailable",
    "total_bytes": null,
    "used_bytes": null,
    "available_bytes": null,
    "observed_at": null,
    "source": "coder_agent"
  },
  "storage_location": {
    "status": "fresh",
    "kind": "nfs",
    "nodes": [{"name": "lab-control-01", "disk_path": "/data/lab-storage-platform/users/..."}],
    "observed_at": "2026-12-01T06:00:00Z"
  }
}
```

W4 must read quota usage fields under `home.quota`, never `home.updated_at`. When
`disk_usage` is unavailable, its coder_agent null sample must not mask the valid quota
usage/source. Admin target detail uses the same target owner's persisted rows only.
