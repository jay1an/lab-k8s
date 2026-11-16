# Joint acceptance commands (explicit; writes only after operator approval)

Pilot Home quota is an explicit input (`candidate.inputs.json`, default 10240 MiB).
Any EDQUOT test uses a fill cap at least the approved quota plus one MiB.

```sh
# 0. render inputs (plan is readable without root; executable needs registry readback)
python3 deploy/platform/new-pilot/render_candidate.py \
  --inputs deploy/platform/new-pilot/candidate.inputs.json --output target/pilot-r8/plan.json
# exit 3 => PLAN_ONLY: uid/project_id must come from the root-owned registry read

# 1. read-only storage preflight
python3 scripts/storage/portal-storage.py host-preflight --mountpoint /data
python3 scripts/storage/portal-storage.py preflight --config target/pilot-r8/storage.json \
  --helper /opt/lab-storage/releases/current/quota-helper

# 2. prepare the two homes (operator, no --execute in review)
python3 scripts/storage/portal-storage.py prepare --config target/pilot-r8/storage.json \
  --helper /opt/lab-storage/releases/current/quota-helper
# operator window only:
python3 scripts/storage/portal-storage.py prepare --config target/pilot-r8/out/storage.json \
  --helper /opt/lab-storage/releases/current/quota-helper --execute

# 3. export only the two home paths, then read back
python3 scripts/storage/nfs_export.py plan --exports-file /etc/exports.d/lab-pilot-r8.exports \
  --config target/pilot-r8/out/executor.json
python3 scripts/storage/nfs_export.py apply --exports-file /etc/exports.d/lab-pilot-r8.exports \
  --config target/pilot-r8/out/executor.json --execute
python3 scripts/storage/nfs_export.py verify --exports-file /etc/exports.d/lab-pilot-r8.exports \
  --config target/pilot-r8/out/executor.json

# 4. quota/UID/read-only/rebuild acceptance (two synthetic UUIDs)
python3 scripts/storage/accept-nfs.py write --config target/pilot-r8/acceptance.json \
  --home-a /mnt/check/home-a --home-b /mnt/check/home-b \
  --datasets /mnt/check/datasets --models /mnt/check/models \
  --receipt /var/tmp/r8-acceptance.json --max-write-mib 10241
python3 scripts/storage/accept-nfs.py verify --config target/pilot-r8/acceptance.json \
  --home-a /mnt/check/home-a --home-b /mnt/check/home-b \
  --datasets /mnt/check/datasets --models /mnt/check/models \
  --receipt /var/tmp/r8-acceptance.json

# 5. candidate databases (new instance only; never the live one)
#    apply the generated SQL from plan.json "databases.sql" as a new role owner
#    then restore only synthetic dumps and compare:
python3 deploy/platform/postgres/db-verify.py --fingerprint --psql <pg16-psql> \
  --dsn-a <candidate-source> --dsn-b <restored-candidate>
```

Scratch remains disabled (`deploy/storage/scratch/capabilities.json`).
