# Longhorn import materials (R21J)

## Files (built from the accepted cached layouts; no re-download)

- Init image archive: `/home/jay1an/coder/target-r15k/cpu-dev.oci.tar`
  - full ref: `lab.local/cpu-dev@sha256:2bfaec204cfe83e0b8bf8bdb451a0ebbb8660c93221189bc4535d3959421db76`
- Longhorn archives (13) under `/home/jay1an/coder/target/longhorn-r21/archives/`:
  `longhorn-engine_v1.13.0.tar`, `longhorn-manager_v1.13.0.tar`, `longhorn-ui_v1.13.0.tar`,
  `longhorn-instance-manager_v1.13.0.tar`, `longhorn-share-manager_v1.13.0.tar`,
  `backing-image-manager_v1.13.0.tar`, `support-bundle-kit_v0.0.98.tar`,
  `csi-attacher_v4.13.0.tar`, `csi-provisioner_v6.3.0.tar`,
  `csi-node-driver-registrar_v2.18.0.tar`, `csi-resizer_v2.2.1.tar`,
  `csi-snapshotter_v8.6.0.tar`, `livenessprobe_v2.20.0.tar`
- Copy to **both** compute nodes: 13 archives (~1.4GB) + init archive (~1.7GB).

## Import (operator, per compute node; no cluster write here)

```sh
for f in /path/longhorn-archives/*.tar /path/cpu-dev.oci.tar; do
  sudo ctr -n k8s.io images import --digests "$f"
done
sudo ctr -n k8s.io images ls -q | grep -E 'longhornio|lab.local/cpu-dev'
sudo ctr -n k8s.io images inspect docker.io/longhornio/longhorn-manager:v1.13.0 | head
```

Archives are OCI layouts with full `docker.io/longhornio/<image>:<tag>` annotations; no manual
tagging needed for Longhorn images. The init image keeps
`lab.local/cpu-dev@sha256:2bfaec…` (tag it as needed for the init container).

## Minimal node check/prepare (approval only)

```sh
apt-cache policy open-iscsi nfs-common util-linux coreutils
apt-get install --no-install-recommends open-iscsi nfs-common util-linux coreutils
systemctl enable --now iscsid
modprobe iscsi_tcp && lsmod | grep iscsi_tcp
findmnt -J -T /data -o TARGET,UUID,FSTYPE,OPTIONS   # UUID e69e…/c3e7…
sudo install -d -m 0755 /data/longhorn               # only inside verified mount
kubectl get nodes -l lab.example/role=compute
```

Control temporary NAS (separate from compute): create `/data/lab-longhorn-backup` and
`/data/lab-public`, install `exports-fragment.example`, `exportfs -ra`, `exportfs -v`.
Keep Home/NFS/DB untouched.

## After import

Deploy chart/StorageClass per `HOST-PREP.md`; use Kubernetes label `lab.example/role=compute` for
`shareManagerNodeSelector` (control is `management`); verify data-plane pods only on compute.
