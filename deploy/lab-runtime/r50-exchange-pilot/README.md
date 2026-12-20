# R50 exchange pilot admission candidate (disabled by default)

This directory is **not** referenced by `deploy/lab-runtime/kustomization.yaml`.
Applying it is a joint-acceptance step; no real cluster was changed by W3.

`webhook.yaml` adds only the exchange PVC/PV objects. The existing workspace
webhook still handles Pods/Deployments/ReplicaSets and the scheduler-only
binding rule. The PV webhook is cluster-scoped and therefore has **no
namespaceSelector**; `matchConditions` restrict it to the dedicated class,
`exchange-*` claimRef or name. Ordinary home/public PVs are not selected.

`rbac.yaml` contains two separate, default-disabled identities:

- `lab-exchange-publisher` (`lab-publisher/exchange`) is the bootstrap/W1
  identity: per-user namespace PVC create/read, Pod create/read, and delete
  only the rendered `exchange-bootstrap-<storage_id>` Pod. It has no PVC
  delete, no `persistentvolumes`, and no DAV Deployment access.
- `lab-exchange-dav-publisher` (`lab-publisher/exchange-dav`) is the separate
  DAV identity: it may create a Deployment (admission restricts type/name
  `exchange-dav-<storage_id>`) and update/patch/delete only that named
  Deployment. It has no PVC/PV writes, generic Pod write/delete, arbitrary
  Secret reads, or user workspace permissions. Auth/TLS Secrets are prepared
  by the independent credential-management workflow.

Longhorn's PV creation remains with the exact CSI identity
`system:serviceaccount:longhorn-system:longhorn-csi-service-account`.

## Runtime configuration required before enabling

The admission handler defaults all exchange identity/image settings to empty.
Production must set the two distinct publisher identities and both images
explicitly (flags or environment); a missing, shared or unknown identity
cannot gain DAV publishing, and an unconfigured DAV image denies DAV:

- `LAB_EXCHANGE_PUBLISHER_NAMESPACE` / `LAB_EXCHANGE_PUBLISHER_SERVICE_ACCOUNT`
  (synthetic bootstrap tests use `lab-publisher` / `exchange`)
- `LAB_EXCHANGE_DAV_PUBLISHER_NAMESPACE` /
  `LAB_EXCHANGE_DAV_PUBLISHER_SERVICE_ACCOUNT`
  (synthetic DAV tests use `lab-publisher` / `exchange-dav`)
- `LAB_EXCHANGE_BOOTSTRAP_IMAGE`
  (offline tests use `lab.local/lab-exchange-bootstrap@sha256:` + 64 `a`)
- `LAB_EXCHANGE_DAV_IMAGE`
  (offline tests use `lab.local/lab-exchange-dav@sha256:` + 64 `b`)
- optionally `LAB_EXCHANGE_PROVISIONER_NAMESPACE` and
  `LAB_EXCHANGE_PROVISIONER_SERVICE_ACCOUNT` to override the exact default
  `longhorn-system` / `longhorn-csi-service-account`

The bootstrap and DAV identities must be different ServiceAccounts; the
runtime service account is never a regular exchange publisher. The central
scripts that still use one synthetic identity must be switched by the
coordinator before acceptance; do not use the synthetic `a`/`b` digests in a
real deployment.

## R50-06 RBAC and webhook notes

The bootstrap publisher Role intentionally has no PVC delete permission. Its
only Pod delete rule is rendered with `resourceNames` for
`exchange-bootstrap-<storage_id>`; it cannot delete user workspace Pods or
home PVCs. Dynamic PVs remain owned by the exact Longhorn CSI service account
and the publisher has no `persistentvolumes` write permission.

DAV publishing needs a **separate** controlled ServiceAccount (not the
bootstrap publisher) and a per-namespace Role restricted to the named DAV
Deployment/Secret lifecycle needed for `exchange-dav-<storage_id>`; it must
not gain PV/PVC delete, arbitrary Pod delete, user service-account or
workspace write permissions. Actual credentials and bindings are configured
by the coordinator, never committed as live credentials.

The PVC/PV `matchConditions` evaluate both `object` and `oldObject` for
CREATE, UPDATE and DELETE. `oldObject` is essential for DELETE (and for an
UPDATE that moves an exchange object); they intentionally use
`object != null` / `oldObject != null` with `has()` only on fields.

## Offboard executor wiring (default off)

The single-account exchange revocation executor is off unless
`LAB_EXCHANGE_OFFBOARD_ENABLED=1` (flag `--exchange-offboard-enabled`). Before
enabling it, configure one owner and one storage binding plus a **dedicated**
Coder write-token file; never use a builder, expiry, or shared admin token:

- `LAB_EXCHANGE_OFFBOARD_OWNER` / `LAB_EXCHANGE_OFFBOARD_STORAGE_ID`
- `LAB_EXCHANGE_OFFBOARD_CODER_URL`
- `LAB_EXCHANGE_OFFBOARD_CODER_TOKEN_FILE`

It runs only inside the existing controller leader loop (the existing Lease
prevents overlapping writers across replicas) and persists retry/stopped
state in ConfigMap `lab-runtime-exchange-offboard` in the runtime namespace.
It needs only the existing runtime read access to namespaces/Pods and the
existing configmap permissions, plus Coder's official workspace stop and
UUID status-suspend API with the dedicated token. It does not delete PVC/PV/
Home, edit the shared builder RoleBinding, or suspend an account unless Policy
reports the whole account suspended. DAV/bootstrap leftovers are reported,
not stopped. Do not enable it for a production student account before the
single dedicated pilot account has been approved and its token scope checked.

The executor requires the Policy `exchange.full_account_disabled` boolean for
account-wide suspension; user.status alone is reported as global-suspended and
does not trigger a suspend call. Before every suspend/stop write it re-reads
Policy, the live admission annotations, and the real PVC/PV UID, claimRef,
owner, generation and CSI handle, and refuses uncertain targets on any
missing/conflicting evidence or lost lease. It still deletes no PVC/PV/Home or
DAV/bootstrap objects.

## Minimum LimitRange resources (R50-14)

The live workspace LimitRange requires at least `cpu: 100m` and
`memory: 128Mi` per container. Bootstrap and the single DAV Pod therefore use
the same management reservation: requests `cpu 100m / memory 128Mi /
ephemeral-storage 64Mi`, limits `cpu 250m / memory 256Mi /
ephemeral-storage 128Mi`. The Runtime adds exactly one such management Pod to
the owner's existing quota; it does not reduce the workspace/Home/GPU budget.
Bootstrap must finish and its Pod be cleaned up before the DAV Pod is
started, because the two share that one management slot.
