# R50 exchange pilot admission candidate (disabled by default)

This directory is **not** referenced by `deploy/lab-runtime/kustomization.yaml`.
Applying it is a joint-acceptance step; no real cluster was changed by W3.

`webhook.yaml` adds only the exchange PVC/PV objects. The existing workspace
webhook still handles Pods/Deployments/ReplicaSets and the scheduler-only
binding rule. The PV webhook is cluster-scoped and therefore has **no
namespaceSelector**; `matchConditions` restrict it to the dedicated class,
`exchange-*` claimRef or name. Ordinary home/public PVs are not selected.

`rbac.yaml` is the minimal publisher example: per-user namespace PVC and Pod
lifecycle only. It grants no `persistentvolumes` write and no binding
permission. Longhorn's PV creation remains with the exact CSI identity
`system:serviceaccount:longhorn-system:longhorn-csi-service-account`.

## Runtime configuration required before enabling

The admission handler defaults the exchange publisher and image settings to
empty. Production must set all four explicitly (flags or environment):

- `LAB_EXCHANGE_PUBLISHER_NAMESPACE` / `LAB_EXCHANGE_PUBLISHER_SERVICE_ACCOUNT`
  (synthetic tests use `lab-publisher` / `exchange`)
- `LAB_EXCHANGE_BOOTSTRAP_IMAGE`
  (offline tests use `lab.local/lab-exchange-bootstrap@sha256:` + 64 `a`)
- `LAB_EXCHANGE_DAV_IMAGE`
  (offline tests use `lab.local/lab-exchange-dav@sha256:` + 64 `b`)
- optionally `LAB_EXCHANGE_PROVISIONER_NAMESPACE` and
  `LAB_EXCHANGE_PROVISIONER_SERVICE_ACCOUNT` to override the exact default
  `longhorn-system` / `longhorn-csi-service-account`

The central `scripts/review/r50/combined.go.txt` must set `ExchangeDAVImage`
(and the bootstrap image if it covers that path) when it is promoted from the
single local fixture test; otherwise the image/args checks are intentionally
skipped for legacy unit fixtures. Do not use the synthetic `a`/`b` digests in
a real deployment.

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
