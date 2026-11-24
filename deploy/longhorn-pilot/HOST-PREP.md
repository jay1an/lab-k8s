# Longhorn pilot host prep (R21H)

## Init image (LAB_HOME_INIT_IMAGE)

- Full ref: `lab.local/cpu-dev@sha256:2bfaec204cfe83e0b8bf8bdb451a0ebbb8660c93221189bc4535d3959421db76`
- Archive: `/home/jay1an/coder/target-r15k/cpu-dev.oci.tar` (verified CPU image with `/bin/sh`,
  `stat`, non-root writable Home; no CUDA, no new download)
- Import on each compute node (operator):
  `ctr -n k8s.io images import --digests /path/cpu-dev.oci.tar`
  `ctr -n k8s.io images tag --force lab.local/cpu-dev:r15k <digest-ref>`
- Init probe (non-root): `/bin/sh -c 'stat /; touch "$HOME/.lab-init-probe"; test -w "$HOME"'`

## Packages / kernel (compute nodes, approval only)

```sh
apt-cache policy open-iscsi nfs-common util-linux coreutils
apt-get install --no-install-recommends open-iscsi nfs-common util-linux coreutils
systemctl enable --now iscsid
lsmod | grep iscsi_tcp || modprobe iscsi_tcp
iscsiadm --version
```

Do not format/partition or enable project quota for this path.

## Node labels / disks

- `lab.example/role=compute`, `node.longhorn.io/create-default-disk=true` on both compute nodes.
- Verify `/data` UUID: t4-01 `e69ede81-81a1-4cd4-84e8-53b8fd58148c`,
  t4-02 `c3e7aa37-0c6a-4b76-85f3-e8c98eb691c6`.
- Create `/data/longhorn` only inside the verified mount; mount loss fails, never root fallback.
- Longhorn manager/driver/UI nodeSelector compute; control has no disk. Engine/replica/
  share-manager are runtime pods: after deploy verify `kubectl get pods -n longhorn-system -o wide`
  has no control-node data-plane pod.
- In Longhorn v1.13 `shareManagerNodeSelector` **is a StorageClass parameter** using Kubernetes
  node **labels** in `key:value` form, multiple entries separated by `;` (official RWX docs).
  `lab-home-longhorn` sets `lab.example/role:compute`; both compute nodes already carry that
  label and control carries `lab.example/role=management`, so control cannot host
  share-manager pods. No Longhorn Node tag operation is needed or used.
  Keep global manager/driver/UI nodeSelector `lab.example/role=compute`; replicas additionally
  require an eligible compute disk (`/data/longhorn`). Verify with `bin/share-manager-selector.py`.

## Control temporary NAS

```sh
sudo install -d -m 0750 /data/lab-longhorn-backup
sudo install -d -m 0755 /data/lab-public
# exports-fragment.example -> /etc/exports.d/lab-longhorn-backup.exports
sudo exportfs -ra
sudo exportfs -v
```

`/data/lab-longhorn-backup` rw/no_root_squash to 10.0.0.213 and 10.0.0.110 (Longhorn writes as
root); `/data/lab-public` read-only/root_squash. Keep existing Home/NFS/DB untouched.

## Deploy (operator, after image import)

```sh
ctr -n k8s.io images import --digests <each-longhorn-oci.tar>   # 13 images, compute nodes
helm upgrade --install longhorn /home/jay1an/coder/target/longhorn-r21/chart/longhorn-1.13.0.tgz \
  --namespace longhorn-system --create-namespace -f deploy/longhorn-pilot/values.yaml
kubectl apply -f deploy/longhorn-pilot/storageclass.yaml
kubectl -n longhorn-system get pods -o wide
```

Images are cached as per-image OCI layouts under
`/home/jay1an/coder/target/longhorn-r21/images/`; create `tar -C <layout> -cf <name>.tar .` for
`ctr images import` (buildah pull on one layout succeeded).
