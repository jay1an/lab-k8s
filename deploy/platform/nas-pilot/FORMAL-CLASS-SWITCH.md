# Formal lab-home-longhorn → nas-main switch (after round-trip passes)

The StorageClass parameters are immutable; do not delete any PVC/PV and do not move existing
volumes. Existing `lab-home-longhorn` has no `backupTargetName`; existing volumes keep the old
target/default.

1. Snapshot the current class:
   `kubectl get storageclass lab-home-longhorn -o yaml > /var/tmp/lab-home-longhorn.before.yaml`
2. Add `parameters.backupTargetName: nas-main` (keep all existing parameters, single replica,
   dataLocality disabled, Retain, expansion, shareManagerNodeSelector).
3. In the approved window: `kubectl delete storageclass lab-home-longhorn` then
   `kubectl apply -f <new-lab-home-longhorn.yaml>` (PVCs are unaffected; class name unchanged).
4. Verify: new PVC's Volume CR `.spec.backupTargetName` is `nas-main`; old PVC/PV and old
   Volume CRs are untouched; new backups point at `192.168.1.201:/nas/longhorn-backup`; old
   `default` target remains for historical restores.
5. Rollback: re-apply the saved class YAML; existing volumes and backups are not migrated or
   deleted. Runtime volume permissions stay read-only.
