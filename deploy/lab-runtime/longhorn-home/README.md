# Longhorn RWX Home (R21 deployment delta)

The original install below predates the daily observer. Current releases also
verify a [separate read-only Role](../../../scripts/operations/r71/location_access.py)
for [Home replica placement](../../../services/lab-runtime/internal/homebackup/README.md#replica-placement).
Use the Runtime release check to validate it before staging.

Runtime creates one `home-<uuid32>` **ReadWriteMany Filesystem** PVC per owner in
`coder-u-<uuid>`; it never creates a static PV and never owns the claim from a workspace.
The class is `lab-home-longhorn` (source: W1 `deploy/longhorn-pilot/storageclass.yaml`,
Longhorn v1.13.0 handoff):

- provisioner `driver.longhorn.io`, Retain, allowVolumeExpansion, Immediate;
- `numberOfReplicas=1`, `dataLocality=disabled`, `fsType=ext4` for the pilot;
- compute-only replicas/share-manager, `/data/longhorn` inside the verified mounts;
- control `/data` is the temporary backup target, never a replica target.

Apply the class only after Longhorn 1.13.0 and its CSI/resizer are installed and the same
`lab-home-longhorn` class is present; Runtime does not install Longhorn. Existing workspaces
keep their old Home backend until W2 marks the new backend; the Runtime PVC is created even
while Home is not READY so the provider can bind and report the observed capacity/UID/GID.
No `project_id` or NFS export is required for this backend.

The template mounts the trusted helper's `home_claim` at `/home/<short-name>`; the
`fsGroup`/UID/GID come from the gate identity. Backup goes through standard Longhorn
`Backup`/`RecurringJob` objects; `internal/longhorn` only reads their `status` (state/progress/
lastSyncedAt), and never treats snapshot usage as user file usage.

## R21H operator inputs (narrow pilot)

- Runtime `LAB_HOME_INIT_IMAGE` is the W1-provided fixed init image
  `lab.local/cpu-dev@sha256:2bfaec204cfe83e0b8bf8bdb451a0ebbb8660c93221189bc4535d3959421db76`;
  an empty value still disables init (`init_image_missing`, no READY) but is not the pilot default.
- Runtime storage role: Secret `lab-runtime-storage` with the storage token; only this
  client claims Home/backup tasks. Do not put the runtime token there.
- Policy startup needs `LAB_HOME_BACKUP_TARGET` (control temporary NAS target); empty makes
  backup settings `UNAVAILABLE` and manual backup 503. This is Policy config, not a client field.
- Only the two pilot owner namespaces (`coder-u-<uuid>`) are in scope; Longhorn data plane
  (manager/engine/replica/share-manager) stays on compute nodes, control `/data` only backup.
- Admission allows the init Pod only for the Runtime service account, with the fixed image,
  owner claim/PVC UID, registered UID/GID and restricted PodSpec; ordinary users and the
  shared provisioner remain denied. Namespace ResourceQuota adds 1 pod/50m CPU/64Mi only for
  Longhorn Homes so init can run without opening user CPU/GPU entitlement; normal workspace
  pods still require the policy decision.
- Real RWX write/ACL/EDQUOT/share-manager NFS and the single T4 acceptance stay in the joint
  field window; this artifact does not install Longhorn or import images.
