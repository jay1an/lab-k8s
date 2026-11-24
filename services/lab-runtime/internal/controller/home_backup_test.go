package controller

import (
	"context"
	"testing"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
)

func TestHomeBackupObservesLonghornCompleted(t *testing.T) {
	s := homeTaskState()
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: homeTaskObjects(testUser, 1<<30, "Bound")}
	backupPath := "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/backups/home-backup-b1"
	api.getObjects["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes/vol-home"] =
		map[string]any{"metadata": map[string]any{"name": "vol-home"}}
	api.getObjects["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/snapshots/home-snap-b1"] =
		map[string]any{"status": map[string]any{"readyToUse": true, "creationTime": "2026-11-24T00:00:00Z"}}
	api.getObjects[backupPath] = map[string]any{"status": map[string]any{"progress": float64(10)}}
	p := &fakePolicy{state: s, homeBackupTask: &policy.HomeBackupTask{BackupID: "b1", OwnerID: testUser,
		Claim: policy.HomeClaimFor(testUser), Volume: "pv-home", Attempt: 1, LeaseID: "lease-1"}}
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "w3"
	ctrl.LonghornNamespace = "longhorn-system"
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(p.homeBackupReports) != 0 {
		t.Fatalf("in-progress backup must not report: %+v", p.homeBackupReports)
	}
	if api.applied("/apis/longhorn.io/v1beta2/namespaces/longhorn-system/snapshots/home-snap-b1") == nil ||
		api.applied(backupPath) == nil {
		t.Fatal("standard Longhorn Snapshot/Backup objects were not created")
	}
	api.getObjects[backupPath] = map[string]any{"status": map[string]any{
		"lastSyncedAt": "2026-11-24T00:00:00Z", "backupCreatedAt": "2026-11-24T00:00:00Z", "progress": float64(100)}}
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(p.homeBackupReports) != 1 || p.homeBackupReports[0]["status"] != "READY" ||
		p.homeBackupReports[0]["generation"] == "" {
		t.Fatalf("completed backup report = %+v", p.homeBackupReports)
	}
}

func TestHomeBackupReportsFailure(t *testing.T) {
	s := homeTaskState()
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: homeTaskObjects(testUser, 1<<30, "Bound")}
	api.getObjects["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes/vol-home"] =
		map[string]any{"metadata": map[string]any{"name": "vol-home"}}
	api.getObjects["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/snapshots/home-snap-b1"] =
		map[string]any{"status": map[string]any{"readyToUse": true, "creationTime": "2026-11-24T00:00:00Z"}}
	api.getObjects["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/backups/home-backup-b1"] =
		map[string]any{"status": map[string]any{"error": "target unavailable"}}
	p := &fakePolicy{state: s, homeBackupTask: &policy.HomeBackupTask{BackupID: "b1", OwnerID: testUser,
		Claim: policy.HomeClaimFor(testUser), Volume: "pv-home", Attempt: 1, LeaseID: "lease-1"}}
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "w3"
	ctrl.LonghornNamespace = "longhorn-system"
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(p.homeBackupReports) != 1 || p.homeBackupReports[0]["status"] != "FAILED" {
		t.Fatalf("failed backup report = %+v", p.homeBackupReports)
	}
}

var _ = kube.Resource{}

func TestHomeBackupReportCarriesLeaseAndSnapshotTime(t *testing.T) {
	s := homeTaskState()
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: homeTaskObjects(testUser, 1<<30, "Bound")}
	api.getObjects["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes/vol-home"] =
		map[string]any{"metadata": map[string]any{"name": "vol-home"}}
	api.getObjects["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/snapshots/home-snap-b1"] =
		map[string]any{"status": map[string]any{"readyToUse": true, "creationTime": "2026-11-24T00:00:00Z"}}
	api.getObjects["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/backups/home-backup-b1"] =
		map[string]any{"status": map[string]any{"lastSyncedAt": "2026-11-24T00:05:00Z",
			"backupCreatedAt": "2026-11-24T00:05:00Z", "progress": float64(100)}}
	p := &fakePolicy{state: s, homeBackupTask: &policy.HomeBackupTask{BackupID: "b1", OwnerID: testUser,
		Claim: policy.HomeClaimFor(testUser), Attempt: 3, LeaseID: "lease-3", WorkerID: "w3"}}
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "w3"
	ctrl.LonghornNamespace = "longhorn-system"
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(p.homeBackupReports) != 1 {
		t.Fatalf("report = %+v", p.homeBackupReports)
	}
	report := p.homeBackupReports[0]
	if report["attempt"] != float64(3) || report["lease_id"] != "lease-3" ||
		report["source_snapshot_at"] == nil || report["completed_at"] == nil {
		t.Fatalf("report lost fencing/snapshot evidence: %+v", report)
	}
}
