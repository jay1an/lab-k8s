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

// Use an approvable count for the fixture's actual inventory. Retain two
// cards of account headroom so single-card tests exercise inventory, not a
// one-card account quota.
func gpuUserWithGrant(t *testing.T, st *store.PG, admin uuid.UUID, cards int, typ string) uuid.UUID {
	t.Helper()
	ctx := context.Background()
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "gpu-"+u.String()[:8], ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	if _, err := st.Pool().Exec(ctx, `UPDATE budgets SET gpu_standard=2 WHERE coder_user_id=$1`, u); err != nil {
		t.Fatal(err)
	}
	s := model.Spec{CPUMillicores: 2000, MemoryBytes: 4 << 30, GPUStandard: cards, GPUTypeID: typ}
	req, _, err := st.CreateRequest(ctx, store.CreateRequestInput{SubjectID: u, Pool: model.PoolGPUStandard,
		Spec: s, GPUScope: "type", DurationSeconds: 3600, Reason: "gpu", Now: time.Now().UTC()})
	if err != nil {
		t.Fatal(err)
	}
	if _, _, err := st.ApproveRequest(ctx, store.ApproveInput{RequestID: req.ID, ActorID: admin,
		ValidFrom: time.Now().UTC(), ValidUntil: time.Now().UTC().Add(time.Hour), Reason: "ok",
		Now: time.Now().UTC()}); err != nil {
		t.Fatal(err)
	}
	return u
}

func TestGPUInventoryOneCardTwoUsersAtomically(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	_, gpuTpl, _ := seedPools(t, st)
	admin := uuid.New()
	if _, err := st.EnsureSubject(ctx, admin, "gpu-admin", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE gpu_types SET available=1 WHERE type_id='test-t4-16gb'`); err != nil {
		t.Fatal(err)
	}
	a := gpuUserWithGrant(t, st, admin, 1, "test-t4-16gb")
	b := gpuUserWithGrant(t, st, admin, 1, "test-t4-16gb")
	now := time.Now().UTC()
	var wg sync.WaitGroup
	allowed := make([]bool, 2)
	for i, u := range []uuid.UUID{a, b} {
		wg.Add(1)
		go func(i int, u uuid.UUID) {
			defer wg.Done()
			_, d, err := st.ReserveForTest(context.Background(), store.AdmitInput{
				SubjectID: u, WorkspaceID: uuid.New(), TemplateID: gpuTpl, TemplateVersionID: uuid.New(),
				Transition: "create", Spec: model.Spec{CPUMillicores: 2000, MemoryBytes: 4 << 30, GPUStandard: 1, GPUTypeID: "test-t4-16gb"},
				BuildIntentID: uuid.New(), BuildID: uuid.New(), Now: time.Now().UTC()})
			allowed[i] = err == nil && d.Allow
		}(i, u)
	}
	wg.Wait()
	if allowed[0] == allowed[1] {
		t.Fatalf("exactly one should win: %v", allowed)
	}
	var active int
	if err := st.Pool().QueryRow(ctx, `SELECT count(*) FROM reservations WHERE state='RESERVED'`).Scan(&active); err != nil {
		t.Fatal(err)
	}
	if active != 1 {
		t.Fatalf("active reservations = %d", active)
	}
	_ = now
	// Release the winner and let the other user take the card.
	var winRes uuid.UUID
	if err := st.Pool().QueryRow(ctx, `SELECT id FROM reservations WHERE state='RESERVED' LIMIT 1`).Scan(&winRes); err != nil {
		t.Fatal(err)
	}
	if _, err := st.ReleaseReservation(ctx, winRes, model.ReleaseReclaimed, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	loser := a
	if allowed[0] {
		loser = b
	}
	if _, d := admitFull(t, st, loser, uuid.New(), gpuTpl, model.Spec{CPUMillicores: 2000, MemoryBytes: 4 << 30, GPUStandard: 1, GPUTypeID: "test-t4-16gb"}, uuid.New(), "create"); !d.Allow {
		t.Fatalf("released card not reusable: %v", d.Err)
	}

}

func TestGPUInventoryReplayAndUnknownCapacity(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	_, gpuTpl, _ := seedPools(t, st)
	admin := uuid.New()
	if _, err := st.EnsureSubject(ctx, admin, "gpu-admin2", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE gpu_types SET available=1 WHERE type_id='test-t4-16gb'`); err != nil {
		t.Fatal(err)
	}
	u := gpuUserWithGrant(t, st, admin, 1, "test-t4-16gb")
	ws, intent, build := uuid.New(), uuid.New(), uuid.New()
	s := model.Spec{CPUMillicores: 2000, MemoryBytes: 4 << 30, GPUStandard: 1, GPUTypeID: "test-t4-16gb"}
	request := store.AdmitInput{SubjectID: u, WorkspaceID: ws, TemplateID: gpuTpl, TemplateVersionID: uuid.New(),
		Transition: "create", Spec: s, BuildIntentID: intent, BuildID: build, Now: time.Now().UTC()}
	first, d1, err := st.AdmitWorkspace(ctx, request, nil)
	if err != nil || !d1.Allow {
		t.Fatalf("admit: %v %v", d1.Err, err)
	}
	replay, d2, err := st.AdmitWorkspace(ctx, request, nil)
	if err != nil || !d2.Allow || first.Reservation.ID != replay.Reservation.ID || first.Binding.SpecRevision != replay.Binding.SpecRevision {
		t.Fatalf("replay failed: %v %v", d2.Err, err)
	}
	var avail int
	if err := st.Pool().QueryRow(ctx, `SELECT available FROM gpu_types WHERE type_id='test-t4-16gb'`).Scan(&avail); err != nil {
		t.Fatal(err)
	}
	if avail != 0 {
		t.Fatalf("replay deducted twice: %d", avail)
	}
	// Unknown capacity is not free.
	if _, err := st.Pool().Exec(ctx, `UPDATE gpu_types SET capacity_known=false, available=NULL WHERE type_id='test-t4-16gb'`); err != nil {
		t.Fatal(err)
	}
	if _, d := admitFull(t, st, u, uuid.New(), gpuTpl, s, uuid.New(), "create"); d.Allow {
		t.Fatal("unknown capacity admitted")
	}
}
