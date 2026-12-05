# R37 single-T4 pool/approval interface (W2)

Product `1e53613`.

## W3 interface

`python3 services/lab-policy/scripts/gpu-pilot-r33/r37_t4_pool.py \
  --config <private r37-t4-pool.json> --mode contract`

returns:

```json
{
  "pool": {"id":"gpu-standard","open":true,"gpu_model":"Tesla T4",
           "max_lease_seconds":86400,"requires_approval_for":["basic"]},
  "gpu_type": {"type_id":"tesla-t4-16gb","tier":"standard","whole_card":true,
               "memory_bytes":16106127360,"nominal_memory_bytes":17179869184},
  "template": {"name":"lab-gpu-t4","template_id":"<real UUID>",
               "template_version_id":"<real UUID>","pool":"gpu-standard"},
  "request": {"pool":"gpu-standard","cpu_millicores":1000,"memory_bytes":2147483648,
              "gpu_standard":1,"gpu_type_id":"tesla-t4-16gb","max_gpu_per_workspace":1},
  "grant": {"max_cpu_millicores":1000,"max_memory_bytes":2147483648,
            "max_gpu_standard":1,"gpu_type_id":"tesla-t4-16gb"}
}
```

Fill real template UUID/version; placeholder values are refused. Existing catalog type
`tesla-t4-16gb` is standard/whole-card; no new type needed.

## Enable

1. Fill the private config and run `--mode enable`; feed emitted SQL through the existing
   candidate seed review/apply flow (pool + `pool_templates` only).
2. Refresh trusted GPU inventory; require `node_selectors_verified=true` and known T4 capacity.
3. Create/approve a normal GPU access request for the pilot member (max one T4), not SQL.
4. Create the `lab-gpu-t4` workspace only after the grant is active; verify one card.

## Disable

Run `--mode disable` for pool close/unmap through the same candidate flow; revoke pilot grants
through the existing admin API; stop/delete pilot workspaces normally. Never delete PVCs,
personal data, or raw quota rows. Existing CPU `lab-cpu-small` and its direct-create path are
unchanged.

## Tests

`go test ./internal/store -run TestR37 -count=1 -v` covers:

- unapproved member GPU admission denied;
- approved grant allows exactly one T4 when one card exists; second denied;
- release/stop restores the card for reuse;
- CPU direct-create still allowed.

Config script placeholder refusal and real-UUID contract/enable/disable outputs were run
locally without a database.
