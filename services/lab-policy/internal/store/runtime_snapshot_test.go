package store_test

import (
	"context"
	"fmt"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

// The reconciler, readiness probe and backup loop may all read a snapshot
// at once. None should need a second connection or leak one on error.
func TestRuntimeSnapshotWithOneConnection(t *testing.T) {
	st := newStore(t)
	reader := singleConnection(t, st)
	ctx := t.Context()
	empty, err := reader.DesiredStateSnapshot(ctx)
	if err != nil || empty.Revision <= 0 || empty.Users == nil || len(empty.Users) != 0 {
		t.Fatalf("empty roster: %+v, %v", empty, err)
	}
	users := make(map[uuid.UUID]uuid.UUID)
	for i := 0; i < 16; i++ {
		owner := uuid.New()
		if _, err := st.EnsureSubject(ctx, owner, fmt.Sprintf("member-%d", i), ""); err != nil {
			t.Fatal(err)
		}
		users[owner] = uuid.Nil
		if i%2 == 0 {
			space := uuid.New()
			if _, err := st.Pool().Exec(ctx, `INSERT INTO ssd_spaces (space_id,owner_id) VALUES($1,$2)`, space, owner); err != nil {
				t.Fatal(err)
			}
			users[owner] = space
		}
	}
	ctx, cancel := context.WithTimeout(ctx, 2*time.Second)
	defer cancel()
	before := reader.Pool().Stat().AcquireCount()
	ds, err := reader.DesiredStateSnapshot(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if used := reader.Pool().Stat().AcquireCount() - before; used != 1 {
		t.Fatalf("needed %d connections for one snapshot", used)
	}
	for _, u := range ds.Users {
		space, ok := users[u.UserID]
		if !ok || u.Workspaces == nil || len(u.Workspaces) != 0 || u.Namespace != model.NamespaceFor(u.UserID) {
			t.Fatal("missing, duplicate or malformed user")
		}
		if space == uuid.Nil {
			if u.SSD != nil {
				t.Fatal("unexpected SSD")
			}
		} else if u.SSD == nil || u.SSD.SpaceID != space || u.SSD.OwnerID != u.UserID {
			t.Fatal("SSD associated with the wrong member")
		}
		delete(users, u.UserID)
	}
	if len(users) != 0 {
		t.Fatalf("missing %d members", len(users))
	}
}

func TestRuntimeSnapshotRejectsIncompleteStorageRead(t *testing.T) {
	st := newStore(t)
	storageUserWithBudget(t, st)
	// Break just the SSD read in this test's disposable schema. Projecting
	// absence would be indistinguishable from removing the allocated space.
	if _, err := st.Pool().Exec(t.Context(), "ALTER TABLE ssd_spaces RENAME COLUMN pv_name TO unavailable"); err != nil {
		t.Fatal(err)
	}
	ds, err := st.DesiredStateSnapshot(t.Context())
	if err == nil || ds != nil {
		t.Fatalf("incomplete snapshot must not be published: %v", err)
	}
	if st.Pool().Stat().AcquiredConns() != 0 {
		t.Fatal("reader still holds a connection")
	}
}

// Simulate a quota change and a new disk committed together during a read.
// Stop only this fixture's SSD query, after the budget has already been read.
func TestRuntimeSnapshotSeesOneGeneration(t *testing.T) {
	st := newStore(t)
	owner := storageUserWithBudget(t, st)
	reader := singleConnection(t, st)
	ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
	defer cancel()
	tx, err := st.Pool().Begin(ctx)
	if err != nil {
		t.Fatal(err)
	}
	defer tx.Rollback(ctx)
	if _, err := tx.Exec(ctx, "LOCK TABLE ssd_spaces IN ACCESS EXCLUSIVE MODE"); err != nil {
		t.Fatal(err)
	}
	if _, err := tx.Exec(ctx, "UPDATE budgets SET gpu_standard=3 WHERE coder_user_id=$1", owner); err != nil {
		t.Fatal(err)
	}
	if _, err := tx.Exec(ctx, "INSERT INTO ssd_spaces(space_id,owner_id) VALUES ($1,$2)", uuid.New(), owner); err != nil {
		t.Fatal(err)
	}

	type result struct {
		ds  *store.DesiredState
		err error
	}
	done := make(chan result, 1)
	go func() {
		ds, err := reader.DesiredStateSnapshot(ctx)
		done <- result{ds, err}
	}()
	tick := time.NewTicker(5 * time.Millisecond)
	defer tick.Stop()
	for {
		select {
		case <-ctx.Done():
			t.Fatal(ctx.Err())
		case out := <-done:
			t.Fatalf("read did not reach SSD barrier: %v", out.err)
		case <-tick.C:
		}
		var waiting bool
		if err := tx.QueryRow(ctx, `SELECT EXISTS(
                SELECT FROM pg_locks
                WHERE relation='ssd_spaces'::regclass AND NOT granted AND pid<>pg_backend_pid()
                  AND database=(SELECT oid FROM pg_database WHERE datname=current_database())
            )`).Scan(&waiting); err != nil {
			t.Fatal(err)
		}
		if waiting {
			break
		}
	}
	if err := tx.Commit(ctx); err != nil {
		t.Fatal(err)
	}
	before := <-done
	if before.err != nil {
		t.Fatal(before.err)
	}
	if row := before.ds.Users[0]; row.SSD != nil || row.Quota.GPUStandard != 0 {
		t.Fatal("mixed generations")
	}
	after, err := reader.DesiredStateSnapshot(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if row := after.Users[0]; row.SSD == nil || row.Quota.GPUStandard != 3 {
		t.Fatal("committed allocation not visible on next read")
	}
}
