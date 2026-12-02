# R34 legacy NAS operator package (default check-only)

This package is a plan/check toolkit for the approved R34 cleanup. It does not
contact Kubernetes, the NAS, Coder, Policy, IdP, databases or user files. Run
only against centrally supplied metadata. No command below is executed by this
package.

## Protected scope

- Keep `r8-admin` `913005cc-de2e-4ecc-a987-8dd770bcaf98`, UID/GID 10000:10000,
  100GiB, login/role; migrate to a new **Longhorn RWX** volume and final claim
  `home-913005ccde2e4ecca9878dd770bcaf98`.
- Keep r22a/r22b current Home/workspace/CPU template; never retire protected
  claims `lab-home-0a985...` / `lab-home-ad3c...`.
- `r8-member` `ef9e04e7-5ecd-4248-8d0f-00eaf4a11286` may be retired only through
  normal Coder/IdP/Policy paths after workspace/ledger checks.
- Seven legacy NFS PVs only (exact whitelist in `legacy_plan.py`). Never delete
  a namespace wholesale.

## Phase 0 — read-only plan

```sh
python3 legacy_plan.py \
  --audit /home/jay1an/coder/development/target/review-legacy-addresses/storage-audit.json \
  --out /secure/r34-plan.json
```

The planner stops on missing admin/member, unknown NFS PVs, duplicate names or a
protected PV in the retire whitelist. It filters non-NFS Longhorn PVs into a
separate review list. Do not rename/delete anything based on a partial input.

W2 gate contract: `w2_adapter.py` accepts a small JSON status with
`owner_id/workspace_id/state/home_claim/writes_blocked/epoch` and refuses
missing fields. This is an offline stub until the actual W2 CLI is delivered;
the real command must be used in Phase 1, not this stub.

## Phase 1 — admin copy (root terminal only; not in this workspace)

1. Obtain a current read-only source inventory from the operator terminal:
   `stat` of `.../913005cc.../home`, hidden files, symlinks, file owners/modes;
   this is the one missing privileged fact if not already supplied.
2. W2 blocks new admin workspace writes and confirms the migration epoch; keep
   admin login/role and all existing workspace/Home budgets.
3. Create a **new** Longhorn RWX target PVC/PV with Retain and a pre-bound
   canonical/transition claim. Do not change the NFS PVC driver in place.
4. From a controlled root/temporary migration context, copy the source with an
   archive-preserving tool (`rsync -aHAX --numeric-ids` or equivalent), preserve
   hidden files, symlinks, modes, UID/GID and ACL/xattrs. Source remains
   mounted/retained; target must not overwrite an existing claim.
5. Verify readback: hidden paths, symlink targets, modes, ownership 10000:10000,
   short-name write, then admin login/role. Only then update the workspace to the
   canonical Longhorn claim; W2 unblocks writes.
6. Keep the old NFS PVC/PV and source data retained until a later rollback
   window. Do not delete the source in the same operation.
7. Quota: only if strictly required, raise admin PVC/storage hard to the exact
   transition count/1Gi; restore Runtime-managed hard after final claim. Never
   bypass admission or race the canonical claim creation.

`copy_verify.py` is a **small isolated fixture** for hidden/symlink/mode/readback
semantics, not a production copy. It refuses an existing target and verifies a
digest; it cannot verify UID/GID as a non-root worker.

## Phase 2 — member retirement

Use normal Coder/IdP/Policy APIs (not SQL): confirm the account/identity, stop
and delete the member workspace, verify the reservation/GPU/ledger release, then
disable/delete the account and only then retire its old PVC/PV. The old
Deployment `coder-3aaf7f16-e95f-4e45-a454-40a120aa249f` in the member namespace
is replicas=1 with no Pod; no Pod does not mean retired. Do not delete it before
the controller/account/ledger checks. Preserve a Policy audit tombstone.

## Phase 3 — seven legacy experiment claims

Exact whitelist: `lab-coder-pilot-ws-{datasets,home,models}`,
`lab-coder-rollout-member-home`, `lab-datasets/home/models-585608...`.
Check controller/Pod/PV/PVC references, then retire only those names. The old
`u-585608...` StatefulSet `w-06363c304869437abc36b40b36500fe7` is replicas=0;
do not infer that it is gone. No bulk namespace deletion.

## Phase 4 — old backup/default target

`default` still points to `nfs://192.168.1.205:/data/lab-longhorn-backup`; two old
test volumes use it. Copy/restore to an **isolated** NAS subdirectory, verify a
restore/readback, then retire old target/test volumes. Do not merge blindly into
`nas-main`; keep current personal volumes on `nas-main`. Historical `fromBackup`
URLs are provenance, not live endpoints; do not rewrite immutable fields.

## Phase 5 — old address services (last)

Only after all active PV/backup/export/controller dependencies are gone:
stop `lab-nas-legacy-address.service` (control) and
`lab-nas-legacy-route.service` (compute), then remove exact old NetworkPolicy/
exports/deprecated executor entries. Do not replace all `10.0.0.0/8` private
exclusions or historical reports; protected gateway/private keys stay untouched.
If a protected file is unreadable, record one minimal operator-terminal read step
and stop, rather than bypassing it.

## Failure/rollback

- Any missing/unknown input: stop; keep all PVC/PV/source and current services.
- Copy/readback failure: keep source and NFS claim; do not switch the workspace;
  remove only the new target after preserving evidence.
- Member/ledger mismatch: keep account/PV; no deletion or SQL cleanup.
- Backup restore failure: keep old target; do not stop legacy services.
- A successful phase may write its own marker outside source data; rerunning a
  completed phase must refuse an existing target rather than overwrite it.

This package is **not a deployable release**; real UUIDs, image/CLI refs,
privileged paths and the W2 command are operator-supplied.

## Executable checkpoints (all default check-only)

```sh
# exact one-terminal read-only fact collection (no file contents/keys)
sudo sh collect_host.sh --execute > /secure/r34-host.json

# actual W2 status JSON -> normalized state; no stub in production
python3 w2_adapter.py --owner 913005cc-... < /secure/w2-status.json

# render 100GiB Retain transition + transition quota (2 PVC / 200Gi)
python3 render_target.py --owner 913005cc-de2e-4ecc-a987-8dd770bcaf98 --out /secure/r34

# copy: dry-run by default; --execute only in the protected operator terminal
python3 operator.py copy --source /mnt/source/.../home --target /mnt/target/... \
  --target-claim-uid <transition-pvc-uid> --target-volume lab-home-...-r34 \
  --checkpoint /secure/r34-copy.json
python3 operator.py copy ... --execute   # rsync -aHAX --numeric-ids --partial, source retained

# switch/abort are dry-run by default; actual calls use the private W2 CLI/DSN
python3 operator.py verify --source /mnt/source/.../home --target /mnt/target/... \
  --checkpoint /secure/r34-copy.json
# delete transition claim/PV (Retain keeps the Longhorn volume), apply canonical-pv/pvc
python3 operator.py switch --w2-cli /secure/lab-policy-home-migrate --target /secure/r34/target.json \
  --target-path /mnt/target/... --checkpoint /secure/r34-copy.json \
  --claim-uid <canonical-pvc-uid> --volume lab-home-...-r34
python3 operator.py abort --w2-cli ... --kubectl /usr/bin/kubectl --namespace coder-u-... \
  --old-claim home-... --old-pv lab-home-... --reason "copy failed"
```

`abort --execute` performs a fresh read-only `kubectl get pvc` and refuses to declare
recovery unless the old PVC is Bound to the retained old PV; a DB READY alone is not
accepted. `switch --execute` refuses unless actual W2 status is `COPYING`; after
switch Runtime must report READY normally. Copy checkpoints allow resume; a complete
checkpoint is recognized, a non-empty target without checkpoint is refused. Quota
transition is exactly 2 claims/200Gi for 100Gi source+target; restore Runtime-managed
hard after final claim.
