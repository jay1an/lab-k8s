# workspace-status (R31F canonical)

Non-root CLI emitting the fixed `workspace_runtime_v1` metadata shape. W3 injects
`CODER_OWNER_ID`, `CODER_WORKSPACE_ID`, `POD_NAME`, `WORKSPACE_HOME_VOLUME`, `EXPECTED_GPUS`.

```sh
python3 workspace-status.py                 # JSON once
python3 workspace-status.py --format text
python3 workspace-status.py --watch --period 5
python3 workspace-status.py --expected-gpus 1 --volume home-<uuid32>
```

Sample JSON:

```json
{"schema_version":1,
 "owner_id":"...","workspace_id":"...","pod_name":"...",
 "cpu":{"status":"fresh","limit_vcpu":1.5,"usage_vcpu":0.1,"usage_percent_of_limit":6.67},
 "memory":{"status":"fresh","limit_bytes":17179869184,"used_bytes":244318208,
           "includes_cache":true,"cache_bytes":524288},
 "gpus_status":"none","gpus":[],
 "disk":{"status":"fresh","path":"/home/user","volume":"home-...",
         "total_bytes":105607331840,"used_bytes":16777216,"available_bytes":105590554624}}
```

- CPU usage is derived from two `cpu.stat` samples divided by **actual monotonic elapsed time**;
  `cpu.max=max` is `unlimited`; malformed/missing is `unknown`; counter reset is `unknown`.
- `memory.used_bytes` includes page cache (`includes_cache=true`); `max` is unlimited.
- GPU rows use bytes (`MiB * 1024 * 1024`), `N/A` → null/`unknown`, and `gpus_status` is
  `none|fresh|unavailable|mismatch`; a sub-source failure never changes CPU/memory/disk status.
- Disk `used_bytes = total_bytes - available_bytes`; `volume` is the trusted fixed Home volume.
- GPU subprocess budget is 4s, below the W3 metadata budget; no host device/socket access.
