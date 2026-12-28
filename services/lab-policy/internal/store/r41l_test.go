package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestR41LWorkspaceBuildLeases(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	admin, gpuTpl := uuid.New(), uuid.UUID{}
	_, gpuTpl, _ = seedPools(t, st)
	if _, err := st.EnsureSubject(ctx, admin, "r41l-admin", ""); err != nil {
		t.Fatal(err)
	}
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "r41l-member", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE budgets SET gpu_standard=2,max_workspaces=4 WHERE coder_user_id=$1`, u); err != nil {
		t.Fatal(err)
	}
	now := time.Now().UTC()
	labels, devs := r35Good(now, 8)
	if _, err := st.RefreshGPUFromSnapshot(ctx, r35Snapshot(now, labels, devs), now); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	one := model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "tesla-t4-16gb"}
	two := model.Spec{CPUMillicores: 2000, MemoryBytes: 2 << 30, GPUStandard: 2, GPUTypeID: "tesla-t4-16gb"}
	ws := uuid.New()
	b1, d := admitFull(t, st, u, ws, gpuTpl, one, uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	if lease, _ := st.WorkspaceExtraLease(ctx, ws, u, *b1.BuildID, now); lease == nil || lease.BaseCards != 1 || lease.Cards != 0 {
		t.Fatalf("base lease: %+v", lease)
	}
	if _, err := st.ReleaseReservation(ctx, b1.ID, model.ReleaseStopped, now); err != nil {
		t.Fatal(err)
	}
	if lease, _ := st.WorkspaceExtraLease(ctx, ws, u, *b1.BuildID, now); lease == nil || lease.BaseCards != 1 || lease.Cards != 0 {
		t.Fatalf("released base history: %+v", lease)
	}
	b2, d := admitFull(t, st, u, ws, gpuTpl, one, uuid.New(), "create")
	if !d.Allow || *b2.BuildID == *b1.BuildID {
		t.Fatalf("new build: %v %+v", d.Err, b2)
	}
	if lease, _ := st.WorkspaceExtraLease(ctx, ws, u, *b2.BuildID, now); lease == nil || lease.BaseCards != 1 || lease.Cards != 0 {
		t.Fatalf("new build lease: %+v", lease)
	}
	// Old build remains its own history.
	if lease, _ := st.WorkspaceExtraLease(ctx, ws, u, *b1.BuildID, now); lease == nil || lease.Cards != 0 {
		t.Fatalf("old build overwritten: %+v", lease)
	}

	// Mixed build: base1 + borrowed1, then release.
	req, _, err := st.CreateRequest(ctx, store.CreateRequestInput{SubjectID: u, Pool: model.PoolGPUStandard, Spec: model.Spec{GPUStandard: 1}, GPUScope: "tier_extra", DurationSeconds: 3600, Reason: "extra", Now: now})
	if err != nil {
		t.Fatal(err)
	}
	_, grant, err := st.ApproveRequest(ctx, store.ApproveInput{RequestID: req.ID, ActorID: admin, GPUCount: 1, ValidFrom: now, ValidUntil: now.Add(time.Hour), Reason: "ok", Now: now})
	if err != nil {
		t.Fatal(err)
	}
	mixedWS := uuid.New()
	m, d := admitFull(t, st, u, mixedWS, gpuTpl, two, uuid.New(), "create")
	if !d.Allow || m.ExtraGPUCards != 1 {
		t.Fatalf("mixed: %v %+v", d.Err, m)
	}
	if lease, _ := st.WorkspaceExtraLease(ctx, mixedWS, u, *m.BuildID, now); lease == nil || lease.BaseCards != 1 || lease.Cards != 1 || lease.State != "active" {
		t.Fatalf("mixed lease: %+v", lease)
	}
	checkCharge := func(want int) {
		t.Helper()
		view, err := st.GPUAuthorization(ctx, u)
		if err != nil || view.ChargedCards[grant.ID] != want {
			t.Errorf("mixed reservation should charge %d extra cards; got %d (%v)", want, view.ChargedCards[grant.ID], err)
		}
	}
	checkCharge(1)
	if _, err := st.ReleaseReservation(ctx, m.ID, model.ReleaseStopped, now); err != nil {
		t.Fatal(err)
	}
	if lease, _ := st.WorkspaceExtraLease(ctx, mixedWS, u, *m.BuildID, now); lease == nil || lease.BaseCards != 1 || lease.Cards != 1 || lease.State != "released" {
		t.Fatalf("released mixed lease: %+v", lease)
	}
	checkCharge(0)
}
