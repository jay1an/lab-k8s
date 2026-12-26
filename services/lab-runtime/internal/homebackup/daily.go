package homebackup

import (
	"encoding/json"
	"fmt"
	"strconv"
	"strings"
	"time"

	"lab.example.org/lab-runtime/internal/project"
)

const dailyGroup = project.HomeDailyGroup
const dailyJob = dailyGroup + "-daily"

// The lab-wide job uses one group across users. Its name is NOT evidence
// of ownership. Check both ends of the live binding and require the exact
// namespace, claim and PV in the backup's own KubernetesStatus below.
func checkDailyBinding(target ScanTarget, pvc, pv, volume, job map[string]any) error {
	ns, claim := target.Namespace, target.Claim
	name := stringAt(pvc, "spec", "volumeName")
	if ns != "coder-u-"+target.OwnerID || claim != "home-"+strings.ReplaceAll(target.OwnerID, "-", "") ||
		stringAt(pvc, "metadata", "namespace") != ns || stringAt(pvc, "metadata", "name") != claim ||
		stringAt(pvc, "spec", "storageClassName") != "lab-home-longhorn" ||
		stringAt(pv, "spec", "storageClassName") != "lab-home-longhorn" ||
		stringAt(pv, "metadata", "name") != name || stringAt(pv, "spec", "claimRef", "namespace") != ns ||
		stringAt(pv, "status", "phase") != "Bound" || stringAt(pv, "spec", "csi", "volumeHandle") != stringAt(volume, "metadata", "name") ||
		stringAt(volume, "spec", "backupTargetName") != "nas-main" ||
		stringAt(volume, "status", "kubernetesStatus", "namespace") != ns ||
		stringAt(volume, "status", "kubernetesStatus", "pvcName") != claim ||
		stringAt(volume, "status", "kubernetesStatus", "pvName") != name {
		return fmt.Errorf("daily backup requires exact current Home volume binding")
	}
	for _, obj := range []map[string]any{pvc, pv, volume, job} {
		if nestedValue(obj, "metadata", "deletionTimestamp") != nil {
			return fmt.Errorf("daily backup binding is being retired")
		}
	}
	if stringAt(job, "metadata", "name") != dailyJob || stringAt(job, "spec", "name") != dailyJob ||
		stringAt(job, "spec", "task") != "backup-force-create" || stringAt(job, "spec", "cron") != "5 18 * * *" ||
		stringAt(job, "spec", "labels", "lab.example/purpose") != dailyJob {
		return fmt.Errorf("unexpected daily recurring job")
	}
	return nil
}

// Longhorn records byte counts as decimal strings.
func volumeBytes(value string) (int64, bool) {
	n, err := strconv.ParseInt(value, 10, 64)
	return n, err == nil && n > 0 && strconv.FormatInt(n, 10) == value
}

// Shared job backups normally have no explicit owner label. Attribute a
// record only after checking both stored copies of the binding. An incomplete
// record for this job and volume must not promote an older success to current.
func dailyBackup(obj, volume map[string]any, target ScanTarget, pv string) (Backup, bool, error) {
	b := longhornBackup(obj, target.ObservedAt)
	if b.VolumeName != stringAt(volume, "metadata", "name") {
		return Backup{}, false, nil
	}
	spec, status := stringMapAt(obj, "spec", "labels"), stringMapAt(obj, "status", "labels")
	if spec["RecurringJob"] != dailyJob && status["RecurringJob"] != dailyJob {
		return Backup{}, false, nil
	}
	for _, labels := range []map[string]string{spec, status} {
		var binding struct {
			Namespace string `json:"namespace"`
			Claim     string `json:"pvcName"`
			PV        string `json:"pvName"`
		}
		owner := labels[project.OwnerIDLabel]
		if (owner != "" && owner != target.OwnerID) || labels["RecurringJob"] != dailyJob || labels["lab.example/purpose"] != dailyJob ||
			json.Unmarshal([]byte(labels["KubernetesStatus"]), &binding) != nil ||
			binding.Namespace != target.Namespace || binding.Claim != target.Claim || binding.PV != pv {
			return Backup{}, false, fmt.Errorf("daily backup binding evidence mismatch")
		}
	}
	if b.OwnerID != "" && b.OwnerID != target.OwnerID || stringAt(obj, "status", "backupTargetName") != "nas-main" ||
		stringAt(obj, "status", "volumeName") != b.VolumeName || nestedValue(obj, "metadata", "deletionTimestamp") != nil {
		return Backup{}, false, fmt.Errorf("daily backup identity mismatch")
	}
	if isCompleted(b.State) {
		current, currentOK := volumeBytes(stringAt(volume, "spec", "size"))
		size, sizeOK := volumeBytes(stringAt(obj, "status", "volumeSize"))
		snapshot, err := time.Parse(time.RFC3339, stringAt(obj, "status", "snapshotCreatedAt"))
		completed, cerr := time.Parse(time.RFC3339, b.BackupCreatedAt)
		if err != nil || cerr != nil || snapshot.After(completed) || completed.After(target.ObservedAt) ||
			b.SnapshotName == "" || stringAt(obj, "spec", "snapshotName") != b.SnapshotName ||
			stringAt(obj, "status", "snapshotName") != b.SnapshotName ||
			fmt.Sprint(nestedValue(obj, "status", "progress")) != "100" ||
			b.Name == "" || b.UID == "" || !currentOK || !sizeOK || size > current {
			return Backup{}, false, fmt.Errorf("daily backup completion evidence is incomplete")
		}
		// Expansion preserves the binding and previous restore points. An older
		// smaller point must neither invalidate its successor nor qualify as a
		// current-size success. Keep the timestamp in the normal run ordering.
		if size < current {
			b.State = StateUnknown
		}
	}
	b.OwnerID = target.OwnerID
	return b, true, nil
}
