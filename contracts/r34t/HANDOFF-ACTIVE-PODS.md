# Active Pod identities for Runtime (W2 R34T)

Product `51864a7`. Internal read-only endpoint, runtime service token only:

```http
GET /internal/v1/workspaces/{workspace_id}/active-pods
  ?owner_id=<coder-user-uuid>
  &namespace=coder-u-<owner32>
  &build_id=<build-uuid>
  &reservation_id=<reservation-uuid>
  &spec_revision=<positive int>
```

All five query fields are required. Success is 200:

```json
{
  "workspace_id": "uuid",
  "build_id": "uuid",
  "reservation_id": "uuid",
  "spec_revision": 1,
  "namespace": "coder-u-...",
  "reservation_state": "COMMITTED",
  "pods": [
    {"name":"ws-...","uid":"pod-uid","state":"running",
     "observed_at":"2026-12-03T...Z","scan_id":"uuid","list_complete":true}
  ],
  "pod_uids": ["pod-uid"]
}
```

- Returns only `observations` rows with full exact match: workspace, owner, namespace,
  build, reservation, revision, kind=pod, and state in `pending/running/unknown`.
  `missing` and historical Pod names are not active identities.
- When a live reservation has already reported `succeeded`, the optional
  `succeeded_pods` field carries those same-generation identities using the
  same row format. They stay out of `pods` and `pod_uids`. Runtime tracks
  them until disappearance is confirmed so a lost local checkpoint cannot
  turn a finished Pod into an instance that was never created.
- Unknown/mismatched reservation/build/revision/owner/namespace, missing binding, or wrong
  query returns 404; malformed/missing fields 400. Never infers another owner/build.
- A non-live reservation returns its state with empty `pods`/`pod_uids`; observation history
  is not re-labelled active.
- Read-only/no-store, internal listener only; no capacity/ledger mutation.

Runtime should use this as the authoritative recovery list when its local cache has only the
latest Pod UID: keep tracking every UID in `pod_uids` for the exact current reservation/build/
revision, and do not start a new release while the response still has active Pods.
