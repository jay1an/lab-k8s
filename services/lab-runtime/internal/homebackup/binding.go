package homebackup

import (
	"fmt"

	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

const backupTarget = "nas-main"
const homeClass = "lab-home-longhorn"

// A claim name survives a replacement. The live UID, PV, CSI handle and
// Longhorn's copy of the binding must all refer to the same Home before a
// manual snapshot starts or the daily observer attributes a receipt.
func checkHomeBinding(target ScanTarget, pvc, pv, volume map[string]any) error {
	if err := checkHomeIdentity(target, pvc, pv, volume); err != nil {
		return err
	}
	if stringAt(volume, "spec", "backupTargetName") != backupTarget {
		return fmt.Errorf("Home backup target does not match")
	}
	return nil
}

// A location is a property of the current replica, independent of the
// schedule, last backup, attachment node and filesystem usage.
func checkHomeIdentity(target ScanTarget, pvc, pv, volume map[string]any) error {
	for _, obj := range []map[string]any{pvc, pv, volume} {
		if nestedValue(obj, "metadata", "deletionTimestamp") != nil {
			return fmt.Errorf("Home binding is being retired")
		}
	}
	ns, claim := target.Namespace, target.Claim
	uid := stringAt(pvc, "metadata", "uid")
	name := stringAt(pvc, "spec", "volumeName")
	if target.OwnerID == "" || ns != policy.NamespaceFor(target.OwnerID) || claim != policy.HomeClaimFor(target.OwnerID) ||
		uid == "" || name == "" || stringAt(pvc, "metadata", "namespace") != ns || stringAt(pvc, "metadata", "name") != claim ||
		stringAt(pvc, "metadata", "labels", project.OwnerIDLabel) != target.OwnerID ||
		stringAt(pvc, "spec", "storageClassName") != homeClass || stringAt(pvc, "status", "phase") != "Bound" {
		return fmt.Errorf("Home claim identity or binding differs")
	}

	handle := stringAt(pv, "spec", "csi", "volumeHandle")
	if stringAt(pv, "metadata", "name") != name || stringAt(pv, "spec", "storageClassName") != homeClass ||
		stringAt(pv, "spec", "claimRef", "uid") != uid || stringAt(pv, "spec", "claimRef", "name") != claim ||
		stringAt(pv, "spec", "claimRef", "namespace") != ns || stringAt(pv, "status", "phase") != "Bound" ||
		stringAt(pv, "spec", "csi", "driver") != "driver.longhorn.io" || handle == "" {
		return fmt.Errorf("PV does not refer to the current Home claim")
	}

	owner := stringAt(volume, "metadata", "labels", project.OwnerIDLabel)
	if (owner != "" && owner != target.OwnerID) || stringAt(volume, "metadata", "name") != handle ||
		stringAt(volume, "status", "kubernetesStatus", "namespace") != ns ||
		stringAt(volume, "status", "kubernetesStatus", "pvcName") != claim ||
		stringAt(volume, "status", "kubernetesStatus", "pvName") != name {
		return fmt.Errorf("Longhorn volume does not match Home")
	}
	return nil
}
