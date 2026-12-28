package store_test

import (
	"context"
	"fmt"
	"testing"
	"time"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
	"lab.internal/lab-policy/internal/testdb"
)

// Arrange both writers behind the same task. Completing the first resize
// while the second request waits must not copy the old 32 MiB confirmation
// into the next task. That task could never report READY.
func TestHomeResizeDuringPreviousReceipt(t *testing.T) {
	for _, route := range []string{"quota", "provision"} {
		t.Run(route, func(t *testing.T) {
			st := newStore(t)
			owner := storageUserWithBudget(t, st)
			ctx, cancel := context.WithTimeout(t.Context(), 10*time.Second)
			defer cancel()
			now := time.Now().UTC()
			first, next := int64(64<<20), int64(128<<20)
			readyStorageHome(t, st, owner, 32<<20, 1<<20, now)
			if err := patchHome(t, st, owner, &first, now.Add(3*time.Second)); err != nil {
				t.Fatal(err)
			}
			version := settingsVersion(t, st, owner)
			claim := func(elapsed time.Duration) *model.StorageTask {
				t.Helper()
				task, err := st.ClaimStorageTask(ctx, "worker-1", now.Add(elapsed))
				if err != nil || task == nil {
					t.Fatalf("claim: %v %v", task, err)
				}
				return task
			}
			report := func(task *model.StorageTask, quota int64, elapsed time.Duration) error {
				r := storageReport(owner, task.TaskID, task.Attempt, task.LeaseID, homeVolume(owner), "READY")
				r.HardLimitBytes = &quota
				result, err := st.ReportStorageTask(ctx, task.TaskID, r, now.Add(elapsed))
				if err == nil && (result.Status != model.HomeReady || result.ProvisionTaskID == nil || *result.ProvisionTaskID != task.TaskID) {
					return fmt.Errorf("another task appeared on receipt for %s", task.TaskID)
				}
				return err
			}
			active := claim(4 * time.Second)
			tx, err := st.Pool().Begin(ctx)
			if err != nil {
				t.Fatal(err)
			}
			defer tx.Rollback(context.Background())
			if _, err := tx.Exec(ctx, "SELECT 1 FROM storage_tasks WHERE task_id=$1 FOR UPDATE", active.TaskID); err != nil {
				t.Fatal(err)
			}
			receipt, request := make(chan error, 1), make(chan error, 1)
			go func() { receipt <- report(active, first, 5*time.Second) }()
			if err := testdb.WaitForBlocked(ctx, tx); err != nil {
				t.Fatal(err)
			}
			go func() {
				at := now.Add(6 * time.Second)
				if route == "quota" {
					request <- st.UpdateSubject(ctx, owner, owner, store.SubjectPatch{
						ExpectedRevision: version, Limits: model.BudgetEdit{"home_bytes": &next}, Reason: "grow again",
					}, at)
				} else {
					_, err := st.RequestHomeProvision(ctx, owner, owner, &next, at)
					request <- err
				}
			}()
			if err := testdb.WaitForWaiters(ctx, tx, 2); err != nil {
				t.Fatal(err)
			}
			if err := tx.Commit(ctx); err != nil {
				t.Fatal(err)
			}
			ack, edit := <-receipt, <-request
			if ack != nil || edit != nil {
				t.Fatalf("first receipt %v, next edit %v", ack, edit)
			}
			pending := claim(7 * time.Second)
			if pending.PreviousQuotaBytes == nil {
				t.Fatalf("missing previous quota for %s", pending.Operation)
			}
			t.Logf("second task previous %d MiB, target %d MiB", *pending.PreviousQuotaBytes>>20, pending.QuotaBytes>>20)
			if err := report(pending, next, 8*time.Second); err != nil {
				t.Fatalf("second receipt: %v", err)
			}
			home, err := st.GetHome(ctx, owner)
			if err != nil || *pending.PreviousQuotaBytes != first || home.Status != model.HomeReady || home.HardLimitBytes == nil || *home.HardLimitBytes != next {
				t.Fatalf("expected 64 -> 128 MiB, got %+v, err %v", home, err)
			}
		})
	}
}
