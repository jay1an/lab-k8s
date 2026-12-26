package controller

import (
	"net/http"
	"slices"
	"testing"
	"time"
)

// A response can be lost after Policy has handed the job to another worker.
// The new attempt must adopt the same snapshot and backup without a rewrite.
func TestStaleBackupLeaseIsReclaimedNotHeld(t *testing.T) {
	f := newBackupFixture(t)
	f.reconcile(t)
	f.complete(t)
	f.service.homeBackupStatus = http.StatusConflict
	f.reconcile(t)
	if len(f.service.homeBackupReports) > 0 || f.ctrl.pendingBackup != nil {
		t.Fatal("stale assignment retained or reported")
	}
	f.service.homeBackupStatus = 0
	f.assign(2)
	f.reconcile(t)
	if f.report(t, "READY")["attempt"] != float64(2) || !slices.Equal(f.service.homeBackupAttempts, []int{1, 2}) {
		t.Fatalf("attempts: %v", f.service.homeBackupAttempts)
	}
	f.createdOnce(t)
}

func TestBackupRestartReclaimsExpiredTask(t *testing.T) {
	f := newBackupFixture(t)
	f.reconcile(t)
	f.complete(t)
	f.now = *f.service.homeBackupTask.LeasedUntil
	f.assign(2)
	// A restarted process has no pending task or local object cache.
	f.ctrl = newController(t, f.api, f.service)
	f.ctrl.StoragePolicy = f.ctrl.Policy
	f.ctrl.WorkerID = "w3"
	f.ctrl.Now = func() time.Time { return f.now }
	f.reconcile(t)
	f.report(t, "READY")
	f.createdOnce(t)
}

func TestBackupInProgressDropsExpiredLease(t *testing.T) {
	f := newBackupFixture(t)
	f.reconcile(t)
	if f.ctrl.pendingBackup == nil {
		t.Fatal("lease was not kept during progress")
	}
	f.now = *f.service.homeBackupTask.LeasedUntil
	f.service.homeBackupTask = nil
	f.complete(t)
	f.reconcile(t)
	if len(f.service.homeBackupAttempts) != 0 || f.ctrl.pendingBackup != nil {
		t.Fatalf("expired task still held or used: attempts %v", f.service.homeBackupAttempts)
	}
	f.assign(2)
	f.reconcile(t)
	if f.report(t, "READY")["attempt"] != float64(2) {
		t.Fatal("missing new attempt")
	}
	f.createdOnce(t)
}

func TestInvalidBackupAssignmentCannotStartSnapshot(t *testing.T) {
	for _, kind := range []string{"missing deadline", "expired", "worker", "lease", "attempt"} {
		t.Run(kind, func(t *testing.T) {
			f := newBackupFixture(t)
			task := f.service.homeBackupTask
			switch kind {
			case "missing deadline":
				task.LeasedUntil = nil
			case "expired":
				task.LeasedUntil = &f.now
			case "worker":
				task.WorkerID = "another"
			case "lease":
				task.LeaseID = ""
			case "attempt":
				task.Attempt = 0
			}
			if err := f.ctrl.processHomeBackupTask(t.Context(), f.service.state); err == nil {
				t.Fatal("invalid assignment accepted")
			}
			if len(f.writes) > 0 || f.ctrl.pendingBackup != nil {
				t.Fatal("invalid assignment used")
			}
		})
	}
}
