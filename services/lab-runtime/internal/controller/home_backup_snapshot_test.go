package controller

import "testing"

func TestSnapshotCreateSnapshotDrivesReadyThenBackup(t *testing.T) {
	f := newBackupFixture(t)
	f.reconcile(t)
	if nestedMap(f.api.getObjects[snapPath], "spec")["createSnapshot"] != true {
		t.Fatal("snapshot creation was not requested")
	}
	f.createdOnce(t)
}

func TestBackupProofNeedsCurrentVolumeAndTerminalState(t *testing.T) {
	for _, kind := range []string{
		"different volume", "different owner", "snapshot error", "snapshot removed",
		"source changed", "wrong backup target", "different receipt", "in progress at 100",
		"marked for deletion", "incomplete sync", "missing backup state", "wrong volume claim",
		"wrong PVC instance", "wrong CSI driver", "wrong target on volume", "wrong snapshot",
		"wrong namespace", "wrong time", "new claim binding", "volume changed after claim",
	} {
		t.Run(kind, func(t *testing.T) {
			f := newBackupFixture(t)
			f.reconcile(t)
			f.complete(t)
			b := f.api.getObjects[backupPath]
			snap := f.api.getObjects[snapPath]
			pv := f.api.getObjects["pv/pv-home"]
			vol := f.api.getObjects[volumePath]
			status := nestedMap(b, "status")
			wait := false
			switch kind {
			case "different volume":
				status["volumeName"] = "another"
			case "different owner":
				nestedMap(nestedMap(b, "metadata"), "labels")["lab.example/owner-id"] = "another"
			case "snapshot error":
				nestedMap(snap, "status")["error"] = "snapshot failed"
			case "snapshot removed":
				nestedMap(snap, "status")["markRemoved"] = true
			case "source changed":
				nestedMap(snap, "spec")["volume"] = "another"
			case "wrong backup target":
				status["backupTargetName"] = "foreign"
			case "different receipt":
				nestedMap(status, "labels")["lab.example/backup-id"] = "b2"
			case "in progress at 100":
				status["state"] = "InProgress"
				wait = true
			case "marked for deletion":
				nestedMap(b, "metadata")["deletionTimestamp"] = "2026-11-24T00:05:10Z"
			case "incomplete sync":
				delete(status, "lastSyncedAt")
				wait = true
			case "missing backup state":
				delete(status, "state")
				wait = true
			case "wrong volume claim":
				nestedMap(nestedMap(vol, "status"), "kubernetesStatus")["pvcName"] = "another"
			case "wrong PVC instance":
				nestedMap(nestedMap(pv, "spec"), "claimRef")["uid"] = "another"
			case "wrong CSI driver":
				nestedMap(nestedMap(pv, "spec"), "csi")["driver"] = "other.driver"
			case "wrong target on volume":
				nestedMap(vol, "spec")["backupTargetName"] = "another"
			case "wrong snapshot":
				nestedMap(b, "spec")["snapshotName"] = "another"
			case "wrong namespace":
				nestedMap(nestedMap(pv, "spec"), "claimRef")["namespace"] = "another"
			case "wrong time":
				status["backupCreatedAt"] = "2026-11-23T00:00:00Z"
			case "new claim binding":
				f.service.state.Users[0].Home.Volume = "pv-new"
			case "volume changed after claim":
				f.ctrl.pendingBackup.Volume = "pv-old"
			}
			f.reconcile(t)
			f.createdOnce(t)
			if wait {
				if len(f.service.homeBackupReports) > 0 || f.ctrl.pendingBackup == nil {
					t.Fatal("incomplete evidence was treated as final")
				}
				return
			}
			if f.report(t, "FAILED")["error_code"] == nil {
				t.Fatal("missing failure code")
			}
		})
	}
}
