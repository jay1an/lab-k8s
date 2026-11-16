# New pilot: separate databases, NFS Home and acceptance (joint)

All writes below are **joint steps**; W1 prepared only reviewable material.

## Databases (fresh candidate only, no production restore)

| Component | Database | Role | Ownership | Recovery |
| --- | --- | --- | --- | --- |
| Coder Server | `coder_candidate` | `coder_candidate` | Coder-owned, PG18.6 | logical dump of the **new** candidate only; never restore old emptyDir data over it |
| Lab Policy | `policy_candidate` | `policy_candidate` | W2-owned, schema migrations from common ref | logical dump + fingerprint comparison |
| IdP (Keycloak) | `keycloak_candidate` | `keycloak_candidate` | IdP-owned, existing Keycloak image | IdP export/import; do not copy live realm |

All three live in a new PostgreSQL instance/namespace with separate credentials and
Retain volumes. The R7 `start-dev`/H2 mode is not a cluster persistence plan.
Synthetic initialization only: `coder server` first-run + migrations, Policy
migrations, and an IdP realm created from scratch. Password hashes and real rows
are never printed.

## NFS Home for two new test users

- New root (example `/data/lab-storage-pilot-r8`); never reuse or chmod old pilot
  directories.
- Read the existing `.control/registry.json` and UID/project ranges first (root
  read). If unreadable, stop and list as a joint item; do not guess UIDs.
- Allocate two synthetic Coder UUIDs → uuid32 → UID/GID/project; hard block and
  inode quotas must be set and read back; Retain PV/PVC per user namespace
  `coder-u-<uuid>`; export only the two home paths to the compute /32 clients.
- PVC capacity is not a hard limit; `EDQUOT` is the acceptance evidence.

## Acceptance (joint)

1. `scratch.py`/`portal-storage.py` preflight shows a new ext4/XFS root with
   project quota; no StorageClass assumed and no dynamic provisioning.
2. Write past quota → `EDQUOT`; cross-UID read/write denied; public volumes
   server-side read-only.
3. Stop/Delete and cross-node rebuild keep the same UUID/UID/project/volume and
   file digest; Scratch stays disabled.
4. Fingerprint (`db-verify.py --fingerprint`) passes for the candidate DBs; a
   same-count UUID/association/password-hash swap fails.

## Rollback

Stop new Coder/Policy/IdP deployments, remove only the new export fragment and
reload `exportfs -ra`, keep new and old Home/PVC/registry/databases. Never delete
the old emptyDir Pod, `lab-portal`, or old PV/PVC as part of rollback.

## Generated files and consumption (R8P)

One render writes, in `--outdir`: `plan.json`, `storage.json`, `executor.json`,
`acceptance.json`, `volumes.json`, `postgres.yaml`; the first three are validated by
the existing storage/executor/accept-nfs schemas. `postgres.yaml` is generated from the
validated `databaseStorage` inputs (paths/PV/namespace), not copied. Plan-only
(registry not READ or null uid/project) writes only `plan.json` and exits 3.

Blocked placeholders (replace before execution): `executor.device`,
`executor.runner.endpoint`, token files, `kubeconfig`, `nfsExport.exportsFile`,
real uid/project registry readback. W3 consumes `postgres.yaml`
(Service `postgres.lab-candidate-r8.svc`), `plan.json`, `volumes.json`; three-DB DDL
is in `plan.json.databases.sql`; backups mount at `databaseStorage.backupPath`.
