package controller

import (
	"context"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
)

func backupReadyObjects(api *fakeKube) {
	api.getObjects["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes/vol-home"] =
		map[string]any{"metadata": map[string]any{"name": "vol-home"}}
	api.getObjects["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/snapshots/home-snap-b1"] =
		map[string]any{"status": map[string]any{"readyToUse": true, "creationTime": "2026-11-24T00:00:00Z"}}
	api.getObjects["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/backups/home-backup-b1"] =
		map[string]any{"status": map[string]any{"lastSyncedAt": "2026-11-24T00:05:00Z",
			"backupCreatedAt": "2026-11-24T00:05:00Z", "progress": float64(100)}}
}

func TestStaleBackupLeaseIsReclaimedNotHeld(t *testing.T) {
	s := homeTaskState()
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: homeTaskObjects(testUser, 1<<30, "Bound")}
	backupReadyObjects(api)
	p := &fakePolicy{state: s, homeBackupStatus: 409,
		homeBackupTask: &policy.HomeBackupTask{BackupID: "b1", OwnerID: testUser,
			Claim: policy.HomeClaimFor(testUser), Attempt: 1, LeaseID: "lease-1", WorkerID: "w3"}}
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "w3"
	ctrl.LonghornNamespace = "longhorn-system"
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if p.homeBackupReports != nil {
		t.Fatalf("stale report must not be accepted: %+v", p.homeBackupReports)
	}
	// The stale attempt was rejected and the pointer cleared; the queue offers a
	// fresh attempt/lease for the same backup id, reusing the CRs.
	p.homeBackupStatus = 0
	p.homeBackupTask = &policy.HomeBackupTask{BackupID: "b1", OwnerID: testUser,
		Claim: policy.HomeClaimFor(testUser), Attempt: 2, LeaseID: "lease-2", WorkerID: "w3"}
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(p.homeBackupReports) != 1 || p.homeBackupReports[0]["attempt"] != float64(2) {
		t.Fatalf("fresh lease report = %+v attempts=%v", p.homeBackupReports, p.homeBackupAttempts)
	}
	if len(p.homeBackupAttempts) != 2 || p.homeBackupAttempts[0] != 1 || p.homeBackupAttempts[1] != 2 {
		t.Fatalf("attempts = %v", p.homeBackupAttempts)
	}
	// Reusing the same backup id must not create a second Snapshot/Backup.
	count := 0
	for path := range api.applies {
		if path == "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/snapshots/home-snap-b1" ||
			path == "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/backups/home-backup-b1" {
			count++
		}
	}
	if count != 2 {
		t.Fatalf("backup objects applied %d times", count)
	}
}

func TestBackupRestartReclaimsExpiredTask(t *testing.T) {
	s := homeTaskState()
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: homeTaskObjects(testUser, 1<<30, "Bound")}
	backupReadyObjects(api)
	p := &fakePolicy{state: s, homeBackupTask: &policy.HomeBackupTask{BackupID: "b1", OwnerID: testUser,
		Claim: policy.HomeClaimFor(testUser), Attempt: 2, LeaseID: "lease-2", WorkerID: "w3"}}
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "w3"
	ctrl.LonghornNamespace = "longhorn-system"
	// A fresh controller has no pending task; the queue returns the expired
	// RUNNING row and the same backup id is reused.
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(p.homeBackupReports) != 1 || p.homeBackupReports[0]["status"] != "READY" {
		t.Fatalf("restart report = %+v", p.homeBackupReports)
	}
}
