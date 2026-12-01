# R30 storage observer operations (default plan/read-only)

Reuses frozen central source `a3e2994c…` and `target/prepare-storage-r30`.
Nothing here accesses a real Secret, account, PVC, Pod, NAS or cluster by default.

## Objects and paths

- source: central `target/prepare-storage-r30/observer-source/` (self-contained seven files);
- code: `/opt/lab-storage-observer/releases/<SOURCE_REF>` + `current` symlink;
- private config: `/etc/lab-storage-observer/` mode 0750/0600:
  `registry-nfs.json`, `registry-longhorn.json`, `observer.env`, `policy-token`,
  `longhorn-kubeconfig`, generated `nfs.json`;
- units: `/etc/systemd/system/lab-storage-observer-nfs.service` (root, quota helper/device/mount
  from existing `/etc/lab-storage/executor.json`) and
  `...-longhorn.service` (`DynamicUser`, credential kubeconfig, no cluster-admin);
- old `/opt/lab-storage`, old executor config/token/registry/units are **not** touched.
- RBAC draft `observer-rbac.yaml`: existing `lab-storage-system`, read-only PVC/PV and Longhorn
  volumes/nodes/replicas; no Secrets, writes, Pods or generic exec.

## 1. Render current targets

Input is a trusted Policy/PV export, not user parameters:

```json
{"source":"policy+current-pv","homes":[
 {"owner_id":"<uuid>","backend_kind":"nfs","volume":"<registered volume>","project_id":100000},
 {"owner_id":"<uuid>","backend_kind":"longhorn","volume":"<PV>","namespace":"coder-u-<uuid>","claim":"home-<uuid32>"}
]}
```

```sh
python3 render_targets.py --input <secure>/homes.json --outdir <secure>/observer-input
```

Only current backend/volume rows are emitted. The prepared input is **static for the current
three pilots**; it does not automatically cover future users. Old NFS bindings for A/B are
filtered out because their current backend is Longhorn; unknown/missing targets keep old
samples, no fabricated zero.

## 2. Host install (one sudo terminal, plan by default)

Prepare private files in `<secure>/observer-input`: `observer.env` with exactly
`LAB_STORAGE_SEND_URL=http://<internal-cluster-ip>:8100/internal/v1/storage/home/observations`
and `LAB_STORAGE_ORIGIN=lab-storage-observer`, plus `policy-token`, `longhorn-kubeconfig`;
the two rendered registries. Modes must be 0600. `nfs.json` is derived from the existing
trusted executor config (helper `/opt/lab-storage/releases/current/quota-helper`,
device `/dev/sda1`, mount `/data`, storage_root).

```sh
python3 install_observer.py --bundle /home/jay1an/coder/development/target/prepare-storage-r30 \
  --input-dir <secure>/observer-input                 # plan only
sudo python3 install_observer.py ... --execute        # one approved terminal; no old objects changed
```

Install is idempotent for the same SOURCE_REF; changed private config aborts without overwriting;
missing source/config aborts before switching `current`. It stages code then atomically switches
the symlink, writes only its own config/units, runs `systemctl daemon-reload`, enables units and
starts them with `--no-block` so an API still on R29 does not block the terminal. Each unit has
`Restart=on-failure/RestartSec=60/StartLimitIntervalSec=0`: logs show failures/`waiting_for_api`
until the new endpoint exists; after central publishes it, sampling starts automatically (no
fake Ready, no redirect following). Each cycle is **60s**; W2 freshness remains 120s.

## 3. Import and release Policy+Portal

```sh
sudo python3 /home/jay1an/coder/development/deploy/coder-candidate/home-pilot-r22/operator/storage_import_r29.py \
  --bundle /home/jay1an/coder/development/target/prepare-storage-r30 --role control --execute
python3 release_two_services.py prepare --bundle ... --repo /home/jay1an/coder/development
python3 release_two_services.py check   --bundle ... --repo ...
# only after private Policy backup/import marker/permission checks:
python3 release_two_services.py publish --bundle ... --repo ...
```

The wrapper pins exactly two images and delegates to the accepted R25 operator: fresh PVC/
running-Pod baseline (current 0 running Pods must be recaptured, not assumed), Deployment
identity/spec/resourceVersion, server dry-run, private Policy backup before additive migration
0026, rollout verification. It never updates Runtime/Coder/template/helper/gateway, Home/PVCs,
quotas or workspace Pods. Import success alone is not sampling success.

## 4. Verification / rollback

After API publish, observe ≥2 cycles and verify r8-admin true quota (no workspace) and A/B
Longhorn replica locations, member/admin consistency; stopping/cached expiry preserves last
time. Rollback: stop/disable the two new units, restore the two service images; observation
tables remain, PV/PVC/files/quota untouched. Do not delete the new observer config/data from
this package automatically.

## Explicit blockers / not done

Private `policy-token`, longhorn kubeconfig/SA token, internal ClusterIP URL, actual three-owner
targets and Policy backup must be filled by central; absent values make the installer/release
stop. No real import/apply/install, no Secret/account/user-file access, no Runtime/Coder edits.
