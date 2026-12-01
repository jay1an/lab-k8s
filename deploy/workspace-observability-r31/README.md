# workspace-status (R31)

Non-root CLI for `workspace_runtime_v1`; reads the current cgroup v2, Home statvfs and only
GPUs visible in this container.

```sh
python3 workspace-status.py                 # JSON once
python3 workspace-status.py --format text
python3 workspace-status.py --watch --period 5
python3 workspace-status.py --expected-gpus 1   # template-controlled display check
```

Fields: `schema_version=1`, `kind=workspace_runtime_v1`, `collected_at`,
`identity` (owner/workspace/pod from W3 env), `cpu{cores,quota_us,period_us,usage{vcpu,
limit_cores,percent_of_limit}}`, `memory{current_bytes,limit_bytes,cache_bytes,note}`,
`gpus{status,expected,count,gpus[]}`, `disk{status,path,total_bytes,available_bytes}`.
Status values distinguish `fresh`, `unlimited`, `unknown`, `unsupported`, `none`,
`unavailable`, `mismatch`.

Notes: `memory.current` includes page cache (cache_bytes is the file component); CPU usage is
from two `cpu.stat usage_usec` samples, never a single cumulative counter; cgroup v1 is
`unsupported`; no host totals are substituted for container limits. GPU enumeration is
container-visible only (no host device/socket), and expected count mismatch is explicit.
This is observation only, not admission/authorization.
