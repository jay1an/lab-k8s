# R30 storage location / legacy NFS usage handoff (W2)

Product ref (see report). Internal storage role only:
`POST /internal/v1/storage/home/observations`.

## Request

```json
{
  "owner_id": "uuid",
  "volume_name": "lab-home-<uuid32> or pvc-...",
  "backend_kind": "nfs|longhorn",
  "observed_at": "2026-11-29T09:00:00Z",
  "usage": {
    "used_bytes": 0,
    "source": "project_quota|filesystem_quota",
    "observed_at": "2026-11-29T09:00:00Z",
    "project_id": 100000
  },
  "location": {
    "kind": "nfs|longhorn",
    "observed_at": "2026-11-29T09:00:00Z",
    "nodes": [{"name": "lab-control-01", "disk_path": "/data/lab-storage-platform/users/<uuid32>"}]
  }
}
```

- `usage` and/or `location` required; both independently monotonic.
- `volume_name` must equal the target owner's current Home volume.
- backend must equal registered `homes.backend_kind`; legacy empty backend accepts only `nfs`.
- NFS usage requires `project_id == homes.project_id`; no total/available is implied.
- Longhorn location is the actual replica/registry disk path; do not send workspace node,
  share-manager node, `currentNodeID`, `actualSize`, snapshot size, or a whole-disk df.
- Times required, no future >5m; invalid/old sample does not replace a newer row.
- No owner/volume/node/path input comes from public users. Never send credentials/tokens.

## Public response (member `/me/home`, admin target detail)

```json
"quota": {
  "used_bytes": 0,
  "usage_status": "fresh|stale",
  "usage_observed_at": "2026-11-29T09:00:00Z",
  "usage_source": "project_quota"
},
"storage_location": {
  "status": "fresh|stale|unavailable",
  "kind": "nfs|longhorn",
  "nodes": [{"name": "lab-control-01", "disk_path": "/data/..."}],
  "observed_at": "2026-11-29T09:00:00Z"
}
```

- Missing observation: `storage_location.status=unavailable`, `nodes=[]`;
  NFS `used_bytes` stays null (not zero), no `usage_status`.
- >120s is stale; original time preserved.
- Longhorn Agent `disk_usage` remains the existing field; storage_location is separate.
- Member sees only own Home; admin may see target; cross-user still 403/404.
- Admin never calls Agent; it reads the target owner's persisted disk/location/usage only.
