# Candidate PostgreSQL persistence for the Coder pilot (review material)

Status: **candidate, not applied.** This package moves the Coder database off
`emptyDir` without changing accounts, templates, workspaces or workspace IDs,
and it adds an independent restore check. Switching the running Coder to this
database is an integration step for the coordinator, not for this worker.

## What is here

| File | Purpose |
| --- | --- |
| `platform-postgres.yaml` | Namespace `lab-platform`, static local PV + PVC on the control-node data disk, single-replica StatefulSet, Service, NetworkPolicy, backup CronJob |
| `db-verify.py` | Read-only dump inspection plus an explicit, isolated restore comparison |

The database pod itself is stateless; only `/var/lib/postgresql` lives on the
Retain PV. `PGDATA` is `/var/lib/postgresql/18/docker` to match the pinned
`postgres:18.6` image.

## Facts this package is built on (read 2026-11-13)

- Coder `v2.38.7+lab.local.password` uses a PostgreSQL 18.6 pod with
  `emptyDir` (2 GiB) in `lab-coder-pilot`; 7 users, 53 workspaces, 154
  workspace builds and 11 templates were present; database size 26 MB.
- The control node `/data` is ext4 on `/dev/sda1`
  (UUID `885c6f80-ad07-4926-a066-46a997e380d8`, `prjquota`), 759 GiB free.
- `local` PVs on `/data` are already used by the older `lab-portal` stack and
  are proven to survive pod replacement. No StorageClass object exists in the
  cluster, so this package uses a pre-bound static PV with an empty class.
- A logical dump from the handover archive (`coder-postgres.dump`) parses with
  `pg_restore --list`; see `docs/reports/W1.md` for the recorded output.

## Operator prerequisites (coordinator)

1. Create the database directory on the control node, owned by `999:999`,
   mode `0700`: `/data/lab-platform/postgres` (the PV path below).
2. Create the secret in `lab-platform` with the keys this manifest reads:
   `POSTGRES_USER`, `POSTGRES_DB`, `POSTGRES_PASSWORD`, and a full
   `CODER_PG_CONNECTION_URL`. Do not reuse the pilot password.
3. Render a review copy and run a **server dry-run** before creating anything.
   The namespace and the PV are cluster-scoped changes owned by integration.
4. Leave the running Coder untouched until a restore of the current dump into
   this StatefulSet has been verified side by side.

## Cutover outline (performed by the coordinator)

The order matters. The current pilot injects the Coder binary, Terraform and
the provider mirror into an `emptyDir`; scaling it down and letting the Pod be
replaced **destroys those files**. Therefore the rebuildable runtime comes
first, and the old Pod is never used as the recovery source for its own runtime.

1. Build and import the official runtime image from
   `deploy/platform/runtime` (pinned digest), and confirm it starts as UID 1000
   with `coder version` and `terraform version`. Do not touch the pilot yet.
2. Create the candidate PostgreSQL (`deploy/platform/postgres`), restore the
   latest logical dump into it, and run `db-verify.py --execute` to compare row
   counts for users, workspaces, workspace_builds, templates, template_versions
   and files.
3. Deploy the **official Coder candidate** from Helm
   (`clusters/pilot/coder`) into `lab-coder-official`, pointing at the candidate
   database. Verify login, templates and workspace Start/Stop there.
4. Only after steps 1–3 pass, plan the switch of the real entry: gateway
   upstream, DNS and the `CODER_ACCESS_URL`. The running pilot keeps serving
   until the candidate is proven.
5. Take a fresh dump immediately before the switch and keep it with the
   candidate database. Do not delete the old Deployment, its `emptyDir` or the
   old Secret until the acceptance window closes.

## Rollback

- Before the Coder secret is changed: delete the new StatefulSet and PVC, keep
  the Retain PV and the directory, and keep the old pod.
- After the secret is changed: scale Coder to zero, restore the previous
  `CODER_PG_CONNECTION_URL` value from the saved Secret, scale the old database
  back up, then scale Coder back up. The old data was never removed, so this
  preserves accounts, templates, workspaces and IDs.
- Never delete the Retain PV, the `/data/lab-platform/postgres` directory or the
  backup PVC to "clean up" a failed attempt.

## Backup and restore verification

The CronJob writes `pg_dump --format=custom --no-owner --no-acl`, a SHA-256
sidecar and a small manifest, keeps 7 days, and never touches the database
volume. It is not encryption: encrypt at rest on the backup volume or with the
site's key-management tooling if backup media leaves the host.

`db-verify.py` has three modes:

```sh
# read-only: parse the dump TOC through the pinned postgres image (no writes)
python3 deploy/platform/postgres/db-verify.py --dump backups/coder.dump --pod postgres-0 --namespace lab-platform

# explicit: restore into a scratch database, compare counts, drop it again
python3 deploy/platform/postgres/db-verify.py --dump backups/coder.dump --pod postgres-0 \
  --namespace lab-platform --compare-with coder --execute
```

`--execute` creates and drops a temporary database; it is deliberately not run
by this worker. The read-only mode was executed on the handover dump.

## Deliberate limits

- Single replica on one control node: this is not high availability. A real
  control-plane plan is a separate deliverable.
- The PV is node-pinned to `lab-control-01`; a NAS-backed PV would lift that
  restriction once the NAS is available.
- No automatic failover, PITR or WAL archiving in this phase. Those need a
  separate design and a second storage location.
