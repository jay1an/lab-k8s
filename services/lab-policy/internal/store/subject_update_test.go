package store_test

import (
	"context"
	"errors"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
	"lab.internal/lab-policy/internal/testdb"
)

func settingsVersion(t *testing.T, st *store.PG, id uuid.UUID) string {
	t.Helper()
	v, err := st.AccountDetails(t.Context(), id)
	if err != nil {
		t.Fatal(err)
	}
	revision, err := v.SettingsRevision()
	if err != nil {
		t.Fatal(err)
	}
	return revision
}

// A budget change may commit between opening the editor and acquiring the
// budget lock. In particular, the edit must not schedule a disk change on
// the strength of a comparison made before waiting for that lock.
func TestSubjectUpdateComparesLockedBudget(t *testing.T) {
	st := newStore(t)
	owner := storageUserWithBudget(t, st)
	now := time.Now().UTC()
	readyStorageHome(t, st, owner, 32<<20, 1<<20, now)
	home := int64(64 << 20)
	patch := store.SubjectPatch{
		ExpectedRevision: settingsVersion(t, st, owner),
		Limits:           model.BudgetEdit{"home_bytes": &home},
		Reason:           "disk change while approval updates CPU",
	}
	ctx, cancel := context.WithTimeout(t.Context(), 8*time.Second)
	defer cancel()
	tx, err := st.Pool().Begin(ctx)
	if err != nil {
		t.Fatal(err)
	}
	defer tx.Rollback(context.Background())
	if _, err := tx.Exec(ctx, "UPDATE budgets SET cpu_millicores=cpu_millicores+1000 WHERE coder_user_id=$1", owner); err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() { done <- st.UpdateSubject(ctx, owner, uuid.New(), patch, now) }()
	if err := testdb.WaitForBlocked(ctx, tx); err != nil {
		t.Fatal(err)
	}
	if err := tx.Commit(ctx); err != nil {
		t.Fatal(err)
	}
	var conflict *model.Error
	if err := <-done; !errors.As(err, &conflict) || conflict.Code != model.CodeConflict || conflict.Details["reason"] != "settings_changed" {
		t.Fatalf("expected a stale settings rejection, got %v", err)
	}
	var budget int64
	var tasks, audits int
	if err := st.Pool().QueryRow(ctx, `SELECT home_bytes,
	   (SELECT count(*) FROM storage_tasks WHERE coder_user_id=$1 AND operation='resize'),
	   (SELECT count(*) FROM audit_events WHERE subject_id=$1 AND action='home.resize.request')
	   FROM budgets WHERE coder_user_id=$1`, owner).Scan(&budget, &tasks, &audits); err != nil {
		t.Fatal(err)
	}
	if budget != 32<<20 || tasks != 0 || audits != 0 {
		t.Fatalf("stale write left target %d tasks %d events %d", budget, tasks, audits)
	}
}
