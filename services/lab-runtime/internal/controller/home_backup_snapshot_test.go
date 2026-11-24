package controller

import (
	"context"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
)

func TestSnapshotCreateSnapshotDrivesReadyThenBackup(t *testing.T) {
	s := homeTaskState()
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: homeTaskObjects(testUser, 1<<30, "Bound")}
	api.getObjects["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes/vol-home"] =
		map[string]any{"metadata": map[string]any{"name": "vol-home"}}
	// This fake follows the v1.13 controller: a Snapshot becomes Ready only
	// when the request sets spec.createSnapshot=true. It never pre-seeds Ready.
	api.applyHook = func(path string, body map[string]any) {
		if strings.Contains(path, "/snapshots/") {
			spec, _ := body["spec"].(map[string]any)
			if spec["createSnapshot"] != true {
				delete(api.getObjects, path)
				return
			}
			api.getObjects[path] = map[string]any{"status": map[string]any{
				"readyToUse": true, "creationTime": "2026-11-24T00:00:00Z"}}
		}
		if strings.Contains(path, "/backups/") {
			api.getObjects[path] = map[string]any{"status": map[string]any{"progress": float64(10)}}
		}
	}
	p := &fakePolicy{state: s, homeBackupTask: &policy.HomeBackupTask{BackupID: "b1", OwnerID: testUser,
		Claim: policy.HomeClaimFor(testUser), Attempt: 1, LeaseID: "lease-1", WorkerID: "w3"}}
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "w3"
	ctrl.LonghornNamespace = "longhorn-system"
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	snapPath := "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/snapshots/home-snap-b1"
	snap := api.applied(snapPath)
	if snap == nil {
		t.Fatal("Snapshot was not applied")
	}
	if spec, _ := snap["spec"].(map[string]any); spec["createSnapshot"] != true {
		t.Fatalf("Snapshot spec must set createSnapshot=true, got %+v", snap["spec"])
	}
	if api.applied("/apis/longhorn.io/v1beta2/namespaces/longhorn-system/backups/home-backup-b1") == nil {
		t.Fatal("Backup was not started after the Snapshot became Ready")
	}
}
