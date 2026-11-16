# Joint acceptance commands (read-only until the window)

```sh
# 1. storage host / registry inventory (root read, joint)
python3 scripts/storage/portal-storage.py host-preflight --mountpoint /data
# existing registry read-back; stop if unreadable, do not guess IDs

# 2. render the pilot plan, then prepare with --execute in the window
python3 scripts/storage/portal-storage.py preflight --config <private>/pilot.json --helper <helper>
python3 scripts/storage/portal-storage.py prepare --config <private>/pilot.json --helper <helper> --execute

# 3. exports: only the dedicated fragment, then verify
python3 scripts/storage/nfs_export.py plan|apply|verify --config <private>/executor.json

# 4. quota/uid/read-only acceptance (two new identities)
python3 scripts/storage/accept-nfs.py write|verify ...   # EDQUOT, EACCES, EROFS, rebuild retention

# 5. databases: init synthetic candidate DBs, dump/restore, then
python3 deploy/platform/postgres/db-verify.py --fingerprint --dsn-a <source> --dsn-b <restored>
```

Scratch remains disabled (`scratchEnabled=false`).
