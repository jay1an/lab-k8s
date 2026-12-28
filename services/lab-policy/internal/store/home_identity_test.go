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

func identityOwner(t *testing.T, st *store.PG) uuid.UUID {
	t.Helper()
	id := uuid.New()
	if _, err := st.EnsureSubject(t.Context(), id, "member-"+id.String()[:8], ""); err != nil {
		t.Fatal(err)
	}
	return id
}

// Freeze both requests before the first commit. A read followed by a plain
// INSERT lets both see an empty slot, then fails one caller on uniqueness.
func TestHomeIdentityConcurrentReplay(t *testing.T) {
	st := newStore(t)
	owner := identityOwner(t, st)
	ctx, cancel := context.WithTimeout(t.Context(), 10*time.Second)
	defer cancel()
	holder, err := st.Pool().Begin(ctx)
	if err != nil {
		t.Fatal(err)
	}
	defer holder.Rollback(ctx)
	if _, err = holder.Exec(ctx, `SELECT FROM subjects WHERE coder_user_id=$1 FOR UPDATE`, owner); err != nil {
		t.Fatal(err)
	}
	type result struct {
		id  *store.HomeIdentity
		err error
	}
	done := make(chan result, 2)
	now := time.Now().UTC()
	for i := 0; i < 2; i++ {
		go func() {
			r, e := st.RegisterHomeIdentity(ctx, owner, 10101, 10102, "member", now.Add(time.Minute*time.Duration(i)))
			done <- result{r, e}
		}()
	}
	if err = testdb.WaitForWaiters(ctx, holder, 2); err != nil {
		t.Fatal(err)
	}
	if err = holder.Commit(ctx); err != nil {
		t.Fatal(err)
	}
	first, second := <-done, <-done
	if first.err != nil || second.err != nil {
		t.Fatalf("registration and replay must both succeed: %v / %v", first.err, second.err)
	}
	if first.id.OwnerID != owner || first.id.UID != 10101 || first.id.GID != 10102 || first.id.LinuxUsername != "member" || !first.id.UpdatedAt.Equal(second.id.UpdatedAt) {
		t.Fatalf("retry changed identity: %+v / %+v", first.id, second.id)
	}
}

func TestHomeIdentityUniqueNumbersAndLogin(t *testing.T) {
	st := newStore(t)
	a, b := identityOwner(t, st), identityOwner(t, st)
	ctx := t.Context()
	now := time.Now()
	if _, err := st.RegisterHomeIdentity(ctx, a, 21011, 21012, "alpha", now); err != nil {
		t.Fatal(err)
	}
	for _, r := range []struct {
		owner    uuid.UUID
		uid, gid int
		login    string
	}{
		{a, 21011, 21012, "changed"}, {a, 31000, 31001, "alpha"},
		{b, 21011, 22001, "beta"}, {b, 21012, 22001, "beta"}, {b, 22001, 21012, "beta"}, {b, 22001, 21011, "beta"},
		{b, 22001, 22001, "alpha"},
	} {
		_, err := st.RegisterHomeIdentity(ctx, r.owner, r.uid, r.gid, r.login, now)
		var me *model.Error
		if !errors.As(err, &me) || me.Code != model.CodeConflict {
			t.Errorf("duplicate %+v: expected conflict, got %v", r, err)
		}
	}
	if _, err := st.GetHomeIdentity(ctx, b); !errors.Is(err, store.ErrNotFound) {
		t.Errorf("unexpected registration: %v", err)
	}
}

func TestHomeIdentityManualAndAutomaticRace(t *testing.T) {
	st := newStore(t)
	ctx, cancel := context.WithTimeout(t.Context(), 10*time.Second)
	defer cancel()
	owner, manual, actor := identityOwner(t, st), identityOwner(t, st), uuid.New()
	if err := st.BootstrapAdmin(ctx, actor, "manager"); err != nil {
		t.Fatal(err)
	}
	// Reserve the sequence's first candidate as a *GID* in a concurrent import.
	// Both requests must not be able to win that number via different columns.
	start := make(chan struct{})
	registered, enrolled := make(chan error, 1), make(chan error, 1)
	go func() {
		<-start
		_, err := st.RegisterHomeIdentity(ctx, manual, 50000, 200000, "manual", time.Now())
		registered <- err
	}()
	go func() {
		<-start
		_, err := st.EnrollStudent(ctx, owner, actor, "member-"+owner.String()[:8], "starter", time.Now())
		enrolled <- err
	}()
	close(start)
	if err := <-enrolled; err != nil {
		t.Fatal(err)
	}
	err := <-registered
	result, getErr := st.GetHomeIdentity(ctx, owner)
	if getErr != nil {
		t.Fatal(getErr)
	}
	var business *model.Error
	switch result.UID {
	case 200000:
		if !errors.As(err, &business) || business.Code != model.CodeConflict {
			t.Fatalf("manual request must conflict: %v", err)
		}
	case 200001:
		if err != nil {
			t.Fatalf("allocator skipped candidate but registration failed: %v", err)
		}
	default:
		t.Fatalf("unexpected allocated UID %d", result.UID)
	}
}
