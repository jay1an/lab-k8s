# lab-resources (W1 R5)

Read-only cluster resource service. HTTP `GET /internal/v1/resources/snapshot`
returns the frozen `ResourceSnapshot`; `/healthz` is anonymous liveness only.
Bearer read credential from Secret `lab-resources-read` key `token` (>=24 chars).

Config: `LAB_RESOURCES_LISTEN`, `LAB_RESOURCES_READ_TOKEN`, role/GPU label keys,
`LAB_RESOURCES_WORKSPACE_SELECTOR`, `LAB_RESOURCES_TELEMETRY_NAMESPACE`,
`LAB_RESOURCES_FRESH_SECONDS`, `LAB_RESOURCES_TIMEOUT_SECONDS`,
`LAB_RESOURCES_STANDARD_MODELS`, `LAB_RESOURCES_PREMIUM_MODELS`,
`LAB_RESOURCES_PERMISSION_LABELS` (node→label JSON, display only).

Failure semantics: node inventory failure → 503; pod/metrics/telemetry failure →
partial snapshot with `null` aggregates and `source_error`. No Secret/exec/write
permissions; no host socket; image digest must be pinned at deploy time.

Not applied: this is offline review material (root/cluster writes are reserved
for joint acceptance).
