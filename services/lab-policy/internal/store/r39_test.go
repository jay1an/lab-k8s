package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func r39Grant(t *testing.T, st *store.PG, admin, gpuTpl uuid.UUID, requested, approved int) (uuid.UUID, *model.Grant) {
	t.Helper()
	ctx := context.Background()
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "r39-"+u.String()[:8], ""); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE budgets SET gpu_standard=4 WHERE coder_user_id=$1`, u); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	req, _, err := st.CreateRequest(ctx, store.CreateRequestInput{SubjectID: u, Pool: model.PoolGPUStandard,
		Spec: model.Spec{GPUStandard: requested}, GPUScope: "tier", DurationSeconds: 3600, Reason: "r39", Now: time.Now().UTC()})
	if err != nil {
		t.Fatal(err)
	}
	_, g, err := st.ApproveRequest(ctx, store.ApproveInput{RequestID: req.ID, GPUCount: approved, ActorID: admin,
		ValidFrom: time.Now().UTC(), ValidUntil: time.Now().UTC().Add(time.Hour), Reason: "ok", Now: time.Now().UTC()})
	if err != nil {
		t.Fatal(err)
	}
	return u, g
}

func TestR39MultiCardGrantAllocation(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	admin, gpuTpl := uuid.New(), uuid.UUID{}
	_, gpuTpl, _ = seedPools(t, st)
	if _, err := st.EnsureSubject(ctx, admin, "r39-admin", ""); err != nil {
		t.Fatal(err)
	}
	now := time.Now().UTC()
	labels, devs := r35Good(now, 4)
	if _, err := st.RefreshGPUFromSnapshot(ctx, r35Snapshot(now, labels, devs), now); err != nil {
		t.Fatal(err)
	}

	// Two workspaces each take one of a two-card grant; a third is rejected.
	u, g := r39Grant(t, st, admin, gpuTpl, 2, 2)
	if g.MaxSpec.GPUStandard != 2 || g.MaxUses < 2 || g.MaxConcurrent != 2 {
		t.Fatalf("grant count: %+v", g)
	}
	gpu1 := model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "tesla-t4-16gb"}
	r1, d1 := admitFull(t, st, u, uuid.New(), gpuTpl, gpu1, uuid.New(), "create")
	if !d1.Allow {
		t.Fatal(d1.Err)
	}
	r2, d2 := admitFull(t, st, u, uuid.New(), gpuTpl, gpu1, uuid.New(), "create")
	if !d2.Allow {
		t.Fatal(d2.Err)
	}
	if _, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu1, uuid.New(), "create"); d.Allow {
		t.Fatal("third card admitted")
	}

	if _, err := st.ReleaseReservation(ctx, r1.ID, model.ReleaseStopped, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	if _, err := st.ReleaseReservation(ctx, r2.ID, model.ReleaseStopped, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}

	// A second active tier grant for the same subject/pool cannot stack.
	dupReq, _, err := st.CreateRequest(ctx, store.CreateRequestInput{SubjectID: u, Pool: model.PoolGPUStandard,
		Spec: model.Spec{GPUStandard: 1}, GPUScope: "tier", DurationSeconds: 3600, Reason: "dup", Now: time.Now().UTC()})
	if err != nil {
		t.Fatal(err)
	}
	if _, _, err := st.ApproveRequest(ctx, store.ApproveInput{RequestID: dupReq.ID, ActorID: admin,
		ValidFrom: time.Now().UTC(), ValidUntil: time.Now().UTC().Add(time.Hour), Reason: "dup", Now: time.Now().UTC()}); err == nil {
		t.Fatal("duplicate active tier grant approved")
	}

	if _, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu1, uuid.New(), "create"); !d.Allow {
		t.Fatalf("released tier card not reusable: %v", d.Err)
	}

	// Approval may reduce the requested count.
	u2, g2 := r39Grant(t, st, admin, gpuTpl, 2, 1)
	if g2.MaxSpec.GPUStandard != 1 {
		t.Fatalf("reduced grant: %+v", g2)
	}
	if _, d := admitFull(t, st, u2, uuid.New(), gpuTpl, gpu1, uuid.New(), "create"); !d.Allow {
		t.Fatal(d.Err)
	}
	if _, d := admitFull(t, st, u2, uuid.New(), gpuTpl, gpu1, uuid.New(), "create"); d.Allow {
		t.Fatal("second card on one-card grant")
	}

	// One workspace may use both cards in a single reservation.
	u3, g3 := r39Grant(t, st, admin, gpuTpl, 2, 2)
	if g3.MaxSpec.GPUStandard != 2 {
		t.Fatalf("two-card grant: %+v", g3)
	}
	two := model.Spec{CPUMillicores: 2000, MemoryBytes: 2 << 30, GPUStandard: 2, GPUTypeID: "tesla-t4-16gb"}
	if _, d := admitFull(t, st, u3, uuid.New(), gpuTpl, two, uuid.New(), "create"); !d.Allow {
		t.Fatal(d.Err)
	}

	// Tier grant never raises CPU/RAM headroom.
	u4, _ := r39Grant(t, st, admin, gpuTpl, 1, 1)
	over := model.Spec{CPUMillicores: 999999, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "tesla-t4-16gb"}
	if _, d := admitFull(t, st, u4, uuid.New(), gpuTpl, over, uuid.New(), "create"); d.Allow {
		t.Fatal("CPU over-budget admitted")
	}
}

func TestR39RuntimeQuotaUsesBudgetNotTierGrant(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	admin, gpuTpl := uuid.New(), uuid.UUID{}
	_, gpuTpl, _ = seedPools(t, st)
	if _, err := st.EnsureSubject(ctx, admin, "r39q-admin", ""); err != nil {
		t.Fatal(err)
	}
	u, _ := r39Grant(t, st, admin, gpuTpl, 3, 3)
	snap, err := st.DesiredStateSnapshot(ctx)
	if err != nil {
		t.Fatal(err)
	}
	found := false
	for _, user := range snap.Users {
		if user.UserID == u {
			found = true
			if user.Quota.GPUStandard != 4 || user.Quota.GPUTotal != 4 {
				t.Fatalf("runtime quota added tier grant: %+v", user.Quota)
			}
		}
	}
	if !found {
		t.Fatal("user missing from desired state")
	}
}
