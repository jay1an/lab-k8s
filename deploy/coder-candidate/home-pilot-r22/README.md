# R22 Longhorn Home pilot execution package (W3)

**Default read-only. Nothing here was applied or executed against a cluster, IdP, DB, Secret,
NAS or user file.** Real identities and the `nas-main` target must come from W2/W1 execution;
this package refuses missing or template inputs.

## Inputs and hard preflight

- `inputs/r22-input.template.json` is INCOMPLETE and always refused.
- Operator fills real admin + A/B Coder UUID, UID, GID and short Linux name; A budget
  2000m/4GiB total (2x1000m/2GiB)/GPU0/scratch0/Home 1GiB, B 1000m/2GiB/1ws/GPU0/scratch0/Home 2GiB.
  Old two users and their 100GiB Home budgets stay untouched.
- Run only the local validation:
  `python3 bin/preflight.py <real-input.json> --current-owners <oldA>,<oldB>`
  It performs no network request. Exit 2/REFUSED means **stop**; never substitute example
  UUID/UID/GID, all-group selector, SQL/DB edit, or hand-written READY/initialized.

## Stage 0 — read-only baseline (operator)

Record before any change: current Runtime owners, old Home/PVC/PV and 100GiB budgets, current
`lab-home-longhorn` class, Longhorn Volume/BackupTarget `nas-main` state, default target URL.
Stop if old users/volumes, legacy `10.0.0.179` compatibility or old backup history would change.

## Stage 1 — create the two OIDC identities and fill real inputs

Use W2's `services/lab-policy/scripts/pilot/RUNBOOK.md` with the real input: create the two
**new** OIDC members, allow normal login so Policy `EnsureSubject` sees them, record their
real Coder UUIDs, and obtain their trusted POSIX UID/GID/short names. Do not submit budgets,
Home, or any workspace yet. Fill the input file and run `bin/preflight.py`; REFUSED means stop.
A budget is total 2000m/4GiB for two workspaces (each 1000m/2GiB), B is 1000m/2GiB for one;
GPU0/scratch0; Home 1GiB/2GiB. Old users and their 100GiB Homes remain unchanged.

## Stage 2 — append the admission protection and Runtime scope

The live protection is **not** just `--pilot-owners`: the three webhooks in
`lab-runtime-workspace` and both VAP `matchConstraints` (`lab-runtime-static-pod`,
`lab-runtime-static-workload`) select namespaces by `managed-by=lab-runtime` and
`owner-id In <old-1>,<old-2>`. Export those exact live objects (never hand-write selectors):

```sh
mkdir -p selector-snapshot
kubectl get validatingwebhookconfiguration lab-runtime-workspace -o yaml > selector-snapshot/webhook.yaml
kubectl get validatingadmissionpolicy lab-runtime-static-pod -o yaml > selector-snapshot/static-pod.yaml
kubectl get validatingadmissionpolicy lab-runtime-static-workload -o yaml > selector-snapshot/static-workload.yaml
python3 bin/render-selector-union.py --snapshot selector-snapshot \
  --old-owners <old-1>,<old-2> --new-owners <A>,<B> --out rendered-selectors
```

The operator refuses missing/duplicate/invalid UUIDs, missing old owners, a non-In owner
constraint, a wildcard, or a missing webhook/VAP; it preserves every other field, expression,
CA, failurePolicy and rule, and only appends A/B to the existing owner In list. In the approval
window apply the three generated JSON patches **first**, then append the same A/B to Runtime:

```sh
cd rendered-selectors && cat apply-commands.txt   # kubectl patch ... --type=json
python3 ../bin/check-owner-append.py --current <old-1>,<old-2> --append <A>,<B>
# patch only --pilot-owners in deploy/lab-runtime/deployment.yaml with that exact output
```

Do not remove the old owners, replace the selector with an all-namespace one, edit only a
VAPBinding, or create a workspace before both the selectors and Runtime scope are updated.
Offline matrix (5 scopes x 7 namespace classes) must show old-1/old-2/A/B true and
other/no-owner/infra false; the script refuses otherwise.

## Stage 3 — W2 quotas/identity/Home after protection is live

Only after Stage 2, apply the exact A/B admin limits, register both storage identities, wait
for the normal Runtime Namespace projection (`namespace_status.ready=true`, no hand-created
namespace), then admin `POST /admin/users/<uuid>/home` with the 1GiB/2GiB Longhorn request.
Confirm desired-state has the Longhorn claim/class/CSI/requested target and
`hard_limit_bytes/used_bytes` are still null before W3 work. No SQL/READY shortcut.

## Stage 4 — W3 Home execution and real READY

Runtime claims the longhorn Home task, creates the owner's single
`home-<uuid32>` RWX PVC on `lab-home-longhorn`, runs the controlled non-root init Pod with the
registered UID/GID, posts real `pvc_uid/uid/gid` to `/storage/tasks/{id}/init`, observes
Bound/PV CSI/driver/class/capacity, then reports final READY. Evidence must name this PVC
instance; old Succeeded Pods must not be reused. `/home/<short-name>` is the mount; A's
multiple workspaces share one claim; stop/delete one does not delete/detach the volume.

Stop if: init image missing, PVC class/PV/driver mismatch, wrong/stale PVC UID, no registered
identity, quota/CPU approval missing, or any step tries to relax admission.

## Stage 5 — joint isolation/workspace checks

Create A's CPU workspace with the existing approved CPU template; start a second A workspace
on the other compute node (same Home). In both: write distinct files under `/home/<short>`,
verify both see them. Stop/rebuild one; files remain and the other still works. B must not
read A's Home via API/template/mount/NFS RPC; B's own Home works. Verify non-root UID/GID,
PVC owner labels, immutable workspace/build/reservation labels, no hostPath/privileged, and
the admission namespace selector untouched.

From a workspace, direct NAS access must fail (no `/nas` mount, no NFS RPC
`192.168.1.201:2049`); the temporary `*(rw)` NAS export is not an isolation excuse. Apply only
the minimal Runtime API egress addition in `checks/network-diff.md` in a separate approved
network window; no `192.168.1.0/24` widening and no workspace NAS egress.

## Stage 6 — backup (only after the Home Volume targets `nas-main`)

W1's `nas-main` and test class are proof only after a real round trip. For the **real Home
volume**, verify the actual CR field, not Policy env or PVC:

```sh
kubectl get pvc -n coder-u-<uuid> home-<uuid32> -o jsonpath='{.spec.volumeName}'
kubectl get pv <volumeName> -o jsonpath='{.spec.csi.volumeHandle}'
kubectl get volumes.longhorn.io -n longhorn-system <volumeHandle> \
  -o jsonpath='{.spec.backupTargetName}'   # must be nas-main
```

If it is not `nas-main`, stop and do not claim NAS backup. The approved route is the later
same-name `lab-home-longhorn` class switch only after W1's independent NAS restore passes;
do not introduce a new class name (Policy/Runtime exact checks), do not patch a live Volume,
and do not add Runtime Volume write permission.

Manual backup: use the normal portal/API `POST /me/home/backups` (no direct CR shortcut), then
observe the standard Snapshot/Backup CRs: Snapshot `readyToUse` + real creation time, Backup
`lastSyncedAt`/`progress=100`/`backupCreatedAt`, target URL containing
`192.168.1.201:/nas/longhorn-backup` and the correct volume. READY updates last success with
the actual `completed_at`; PENDING/RUNNING/FAILED must not change it. Restore to a new
independent volume and compare a marker; do not overwrite the Home.

Automatic: inspect the existing RecurringJob and its **actual volume selection relation**
(Longhorn group label on the Volume), not just that a RecurringJob object exists. If the
current Volume lacks the group label, automatic backup is **not verified**; do not claim a
success or wait for a fictional schedule. Record the blocker for W1/W2/coordinator; do not
rewrite the backup engine or add Volume writes.

## Stop conditions

- Missing/mismatched real UUID/UID/GID/short name; preflight REFUSED.
- Old owners/100GiB Home/legacy NFS source would be overwritten.
- Home class changed before the controlled same-name switch, or Volume target not `nas-main`.
- Admission/owner selector broadened, hostPath/privileged enabled, direct NAS access allowed.
- Snapshot not ready, Backup not Completed/URL wrong, failed/queued backup moves last success.
- Any step requires sudo/real Secret/cluster write outside the approved window.

## Not executed here

No account creation, CPU test pod, PVC/Home init, class rebuild, NAS target/export change,
network apply, image build/download, or real backup/restore. Those are coordinator/user window
actions after W1/W2 inputs and this package are reviewed.
