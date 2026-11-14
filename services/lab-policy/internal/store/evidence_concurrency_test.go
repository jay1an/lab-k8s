package store_test

import (
	"context"
	"sync"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestOldPodMissingDoesNotReleaseReplacementPod(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	template, _, _ := seedPools(t, st)
	u := uuid.New()
	_, _ = st.EnsureSubject(ctx, u, "replacement", "")
	readyHome(t, st, u)
	res, d := admitFull(t, st, u, uuid.New(), template, spec(1000, 1<<30), uuid.New(), "start")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	bindRes(t, st, res)
	now := time.Now().UTC()
	old := obsFor(res, "old-uid", "running", now, uuid.New(), true)
	old.Name = "old-pod"
	mustObserve(t, st, old)
	current := obsFor(res, "current-uid", "running", now.Add(time.Second), uuid.New(), true)
	current.Name = "current-pod"
	mustObserve(t, st, current)
	old.State, old.ObservedAt, old.ScanID = "missing", now.Add(2*time.Second), uuid.New()
	mustObserve(t, st, old)
	ok, _, err := st.ReleaseInstance(ctx, store.ReleasedRequest{WorkspaceID: res.WorkspaceID, CoderUserID: u, Namespace: model.NamespaceFor(u), BuildID: *res.BuildID, ReservationID: res.ID, SpecRevision: res.SpecRevision, ObjectUID: old.ObjectUID, ScanID: old.ScanID, ObservedAt: old.ObservedAt, Reason: model.ReleaseStopped}, now.Add(3*time.Second))
	if err == nil && ok {
		t.Fatal("old UID missing refunded a current replacement that is still running")
	}
	got, _ := st.GetReservation(ctx, res.ID)
	if got.State != model.ReservationCommitted {
		t.Fatalf("current instance state=%s", got.State)
	}
}

func TestConcurrentObservationCommitsExactlyOnce(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	template, _, _ := seedPools(t, st)
	u := uuid.New()
	_, _ = st.EnsureSubject(ctx, u, "concurrent", "")
	readyHome(t, st, u)
	res, d := admitFull(t, st, u, uuid.New(), template, spec(1000, 1<<30), uuid.New(), "start")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	bindRes(t, st, res)
	other, d := admitFull(t, st, u, uuid.New(), template, spec(1000, 1<<30), uuid.New(), "start")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	bindRes(t, st, other)
	// Hold the ledger so both reporters reach the same transition concurrently.
	lock, err := st.Pool().Begin(ctx)
	if err != nil {
		t.Fatal(err)
	}
	defer lock.Rollback(ctx)
	if _, err := lock.Exec(ctx, "SELECT 1 FROM ledger WHERE coder_user_id=$1 FOR UPDATE", u); err != nil {
		t.Fatal(err)
	}
	observation := obsFor(res, "same-uid", "running", time.Now().UTC(), uuid.New(), true)
	var wg sync.WaitGroup
	results := make(chan error, 2)
	for i := 0; i < 2; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			_, _, _, err := st.RecordObservations(ctx, []store.Observation{observation})
			results <- err
		}()
	}
	time.Sleep(100 * time.Millisecond)
	if err := lock.Commit(ctx); err != nil {
		t.Fatal(err)
	}
	wg.Wait()
	close(results)
	for err := range results {
		if err != nil {
			t.Fatalf("duplicate observation should be idempotent: %v", err)
		}
	}
	account, err := st.GetAccount(ctx, u)
	if err != nil {
		t.Fatal(err)
	}
	if account.Usage.CPUMillicores != 1000 || account.Reserved.CPUMillicores != 1000 {
		t.Fatalf("duplicate commit consumed another workspace reservation: used=%d reserved=%d", account.Usage.CPUMillicores, account.Reserved.CPUMillicores)
	}
}
