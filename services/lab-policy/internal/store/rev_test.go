package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

// The projection revision must move when a budget, the home or a grant changes,
// otherwise W3 can skip a refresh and silently use stale ceilings.
func TestDesiredStateRevisionTracksChanges(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "rev-user", ""); err != nil {
		t.Fatal(err)
	}
	rev := func() int64 {
		ds, err := st.DesiredStateSnapshot(ctx)
		if err != nil {
			t.Fatal(err)
		}
		return ds.Revision
	}
	base := rev()

	acct, err := st.GetAccount(ctx, u)
	if err != nil {
		t.Fatal(err)
	}
	limits := acct.Limits
	more := int64(16000)
	limits.CPUMillicores = &more
	if _, _, err := st.UpdateSubject(ctx, u, uuid.New(), store.SubjectPatch{
		Budget: &limits, Reason: "revision test"}, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	afterBudget := rev()
	if afterBudget <= base {
		t.Fatalf("budget change did not bump revision: %d -> %d", base, afterBudget)
	}

	readyHome(t, st, u)
	afterHome := rev()
	if afterHome <= afterBudget {
		t.Fatalf("home change did not bump revision: %d -> %d", afterBudget, afterHome)
	}

	admin := uuid.New()
	if _, err := st.EnsureSubject(ctx, admin, "rev-admin", ""); err != nil {
		t.Fatal(err)
	}
	if err := st.BootstrapAdmin(ctx, admin, "rev-admin"); err != nil {
		t.Fatal(err)
	}
	req, _, err := st.CreateRequest(ctx, store.CreateRequestInput{
		SubjectID: u, Pool: model.PoolCPU, Spec: model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30},
		DurationSeconds: 3600, Reason: "revision", Now: time.Now().UTC()})
	if err != nil {
		t.Fatal(err)
	}
	beforeGrant := rev()
	if _, _, err := st.ApproveRequest(ctx, store.ApproveInput{RequestID: req.ID, ActorID: admin,
		ValidFrom: time.Now().UTC(), ValidUntil: time.Now().UTC().Add(time.Hour),
		Reason: "ok", Now: time.Now().UTC()}); err != nil {
		t.Fatal(err)
	}
	afterGrant := rev()
	if afterGrant <= beforeGrant {
		t.Fatalf("grant change did not bump revision: %d -> %d", beforeGrant, afterGrant)
	}
}
