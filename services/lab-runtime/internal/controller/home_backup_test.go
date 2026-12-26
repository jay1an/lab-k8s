package controller

import (
	"fmt"
	"slices"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/policy"
)

const (
	lhAPI      = "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/"
	snapPath   = lhAPI + "snapshots/home-snap-b1"
	backupPath = lhAPI + "backups/home-backup-b1"
	volumePath = lhAPI + "volumes/vol-home"
)

type backupFixture struct {
	ctrl    *Controller
	api     *fakeKube
	service *fakePolicy
	now     time.Time
	writes  []string
}

func newBackupFixture(t *testing.T) *backupFixture {
	t.Helper()
	state := homeTaskState()
	state.Users[0].Home.Volume = "pv-home"
	claim := policy.HomeClaimFor(testUser)
	objects := homeTaskObjects(testUser, 1<<30, "Bound")
	pvc := objects["/api/v1/namespaces/"+testNS+"/persistentvolumeclaims/"+claim]
	meta := nestedMap(pvc, "metadata")
	meta["name"], meta["namespace"] = claim, testNS
	pv := objects["pv/pv-home"]
	pv["metadata"] = map[string]any{"name": "pv-home"}
	pv["status"] = map[string]any{"phase": "Bound"}
	spec := nestedMap(pv, "spec")
	spec["storageClassName"] = "lab-home-longhorn"
	nestedMap(spec, "claimRef")["namespace"] = testNS
	objects[volumePath] = map[string]any{
		"metadata": map[string]any{"name": "vol-home"},
		"spec":     map[string]any{"backupTargetName": "nas-main"},
		"status":   map[string]any{"kubernetesStatus": map[string]any{"namespace": testNS, "pvcName": claim, "pvName": "pv-home"}},
	}
	f := &backupFixture{
		api:     &fakeKube{applies: map[string]map[string]any{}, getObjects: objects},
		service: &fakePolicy{state: state},
		now:     time.Date(2026, 11, 24, 0, 8, 0, 0, time.UTC),
	}
	// Longhorn does not create a usable snapshot without createSnapshot.
	// A new Backup remains in progress until the test simulates its receipt.
	f.api.applyHook = func(path string, body map[string]any) {
		switch path {
		case snapPath:
			if nestedMap(body, "spec")["createSnapshot"] == true {
				body["status"] = map[string]any{"readyToUse": true, "creationTime": "2026-11-24T00:00:00Z"}
			}
		case backupPath:
			body["status"] = map[string]any{"state": "InProgress", "progress": float64(10)}
		default:
			return
		}
		f.writes = append(f.writes, path)
	}
	f.ctrl = newController(t, f.api, f.service)
	f.ctrl.StoragePolicy = f.ctrl.Policy
	f.ctrl.WorkerID = "w3"
	f.ctrl.Now = func() time.Time { return f.now }
	f.assign(1)
	return f
}

func (f *backupFixture) assign(attempt int) {
	until := f.now.Add(10 * time.Minute)
	f.service.homeBackupTask = &policy.HomeBackupTask{BackupID: "b1", OwnerID: testUser,
		Claim: policy.HomeClaimFor(testUser), Volume: "pv-home", Attempt: attempt,
		LeaseID: fmt.Sprintf("lease-%d", attempt), WorkerID: "w3", LeasedUntil: &until}
}

func (f *backupFixture) reconcile(t *testing.T) {
	t.Helper()
	if _, err := f.ctrl.Reconcile(t.Context()); err != nil {
		t.Fatal(err)
	}
}

func (f *backupFixture) complete(t *testing.T) {
	t.Helper()
	backup := f.api.getObjects[backupPath]
	if backup == nil {
		t.Fatal("expected backup to have been created")
	}
	backup["status"] = map[string]any{
		"state": "Completed", "progress": float64(100), "snapshotName": "home-snap-b1",
		"snapshotCreatedAt": "2026-11-24T00:00:30Z", "backupCreatedAt": "2026-11-24T00:05:00Z",
		"lastSyncedAt": "2026-11-24T00:05:10Z", "volumeName": "vol-home", "backupTargetName": "nas-main",
		"labels": map[string]any{"lab.example/backup-id": "b1"},
	}
}

func (f *backupFixture) report(t *testing.T, status string) map[string]any {
	t.Helper()
	reports := f.service.homeBackupReports
	if len(reports) != 1 || reports[0]["status"] != status {
		t.Fatalf("want one %s report, got %+v", status, reports)
	}
	return reports[0]
}

func (f *backupFixture) createdOnce(t *testing.T) {
	t.Helper()
	if !slices.Equal(f.writes, []string{snapPath, backupPath}) {
		t.Fatalf("unexpected object writes: %v", f.writes)
	}
}

func TestHomeBackupObservesLonghornCompleted(t *testing.T) {
	f := newBackupFixture(t)
	f.reconcile(t)
	f.reconcile(t)
	if len(f.service.homeBackupReports) != 0 {
		t.Fatal("reported an in-progress backup")
	}
	f.complete(t)
	f.reconcile(t)
	r := f.report(t, "READY")
	if r["generation"] != "longhorn/home-backup-b1" || r["consistency_mode"] != "snapshot" {
		t.Fatalf("report: %+v", r)
	}
	f.createdOnce(t)
}

func TestHomeBackupReportsFailure(t *testing.T) {
	f := newBackupFixture(t)
	f.reconcile(t)
	nestedMap(f.api.getObjects[backupPath], "status")["error"] = "target unavailable"
	f.reconcile(t)
	if f.report(t, "FAILED")["error_code"] != "backup_failed" {
		t.Fatal("missing backup error code")
	}
}

func TestHomeBackupReportCarriesLeaseAndSnapshotTime(t *testing.T) {
	f := newBackupFixture(t)
	f.assign(3)
	f.reconcile(t)
	f.complete(t)
	f.reconcile(t)
	r := f.report(t, "READY")
	if r["attempt"] != float64(3) || r["lease_id"] != "lease-3" || r["worker_id"] != "w3" ||
		r["source_snapshot_at"] != "2026-11-24T00:00:00Z" || r["completed_at"] != "2026-11-24T00:05:00Z" {
		t.Fatalf("report lost assignment or snapshot evidence: %+v", r)
	}
}
