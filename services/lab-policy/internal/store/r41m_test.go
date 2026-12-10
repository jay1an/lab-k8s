package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestR41MPilotBaseAndExtraRemainingZero(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	admin, gpuTpl := uuid.New(), uuid.UUID{}
	_, gpuTpl, _ = seedPools(t, st)
	if _, err := st.EnsureSubject(ctx, admin, "r41m-admin", ""); err != nil {
		t.Fatal(err)
	}
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "r41m-member", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE budgets SET gpu_standard=1,max_workspaces=4 WHERE coder_user_id=$1`, u); err != nil {
		t.Fatal(err)
	}
	now := time.Now().UTC()
	labels, devs := r35Good(now, 4)
	if _, err := st.RefreshGPUFromSnapshot(ctx, r35Snapshot(now, labels, devs), now); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	gpu := model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "tesla-t4-16gb"}
	a, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu, uuid.New(), "create")
	if !d.Allow || a.ExtraGPUCards != 0 {
		t.Fatalf("A: %v %+v", d.Err, a)
	}
	req, _, err := st.CreateRequest(ctx, store.CreateRequestInput{SubjectID: u, Pool: model.PoolGPUStandard, Spec: model.Spec{GPUStandard: 1}, GPUScope: "tier_extra", DurationSeconds: 3600, Reason: "extra", Now: now})
	if err != nil {
		t.Fatal(err)
	}
	_, grant, err := st.ApproveRequest(ctx, store.ApproveInput{RequestID: req.ID, ActorID: admin, GPUCount: 1, ValidFrom: now, ValidUntil: now.Add(time.Hour), Reason: "ok", Now: now})
	if err != nil {
		t.Fatal(err)
	}
	b, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu, uuid.New(), "create")
	if !d.Allow || b.ExtraGPUCards != 1 {
		t.Fatalf("B: %v %+v", d.Err, b)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE grants SET valid_from=$2::timestamptz-interval '1 hour', valid_until=$2 WHERE id=$1`, grant.ID, now.Add(time.Hour)); err != nil {
		t.Fatal(err)
	}
	acct, err := st.GetAccount(ctx, u)
	if err != nil {
		t.Fatal(err)
	}
	limit := 1
	if acct.Limits.GPUStandard != nil {
		limit = *acct.Limits.GPUStandard
	}
	effective := limit + 1
	occupied := int(acct.Usage.GPUStandard + acct.Reserved.GPUStandard)
	if effective-occupied != 0 {
		t.Fatalf("pool remaining: effective=%d occupied=%d", effective, occupied)
	}
	for _, r := range []*model.Reservation{a, b} {
		lease, err := st.WorkspaceExtraLease(ctx, r.WorkspaceID, u, *r.BuildID, now)
		if err != nil || lease == nil || lease.ReservationID != r.ID {
			t.Fatalf("lease: %+v %v", lease, err)
		}
	}
	if b.GrantID == nil || *b.GrantID != grant.ID {
		t.Fatalf("B grant id: %+v", b.GrantID)
	}
}
