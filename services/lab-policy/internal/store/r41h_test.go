package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestR41HSameBatchKeepsOneInBase(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	admin, gpuTpl := uuid.New(), uuid.UUID{}
	_, gpuTpl, _ = seedPools(t, st)
	if _, err := st.EnsureSubject(ctx, admin, "r41h-admin", ""); err != nil {
		t.Fatal(err)
	}
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "r41h-member", ""); err != nil {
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
	base, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu, uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	req, _, err := st.CreateRequest(ctx, store.CreateRequestInput{SubjectID: u, Pool: model.PoolGPUStandard, Spec: model.Spec{GPUStandard: 2}, GPUScope: "tier_extra", DurationSeconds: 3600, Reason: "two", Now: now})
	if err != nil {
		t.Fatal(err)
	}
	_, grant, err := st.ApproveRequest(ctx, store.ApproveInput{RequestID: req.ID, ActorID: admin, GPUCount: 2, ValidFrom: now, ValidUntil: now.Add(time.Hour), Reason: "ok", Now: now})
	if err != nil {
		t.Fatal(err)
	}
	// Keep the base occupied while both extra reservations are created.
	a, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu, uuid.New(), "create")
	if !d.Allow || a.ExtraGPUCards != 1 {
		t.Fatalf("a: %v %+v", d.Err, a)
	}
	b, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu, uuid.New(), "create")
	if !d.Allow || b.ExtraGPUCards != 1 {
		t.Fatalf("b: %v %+v", d.Err, b)
	}
	if _, err := st.ReleaseReservation(ctx, base.ID, model.ReleaseStopped, now); err != nil {
		t.Fatal(err)
	}
	for _, r := range []*model.Reservation{a, b} {
		if _, err := st.RegisterBindingRevision(ctx, model.WorkspaceBinding{WorkspaceID: r.WorkspaceID, CoderUserID: u,
			TemplateID: gpuTpl, TemplateVersionID: uuid.New(), Namespace: model.NamespaceFor(u), Pool: model.PoolGPUStandard,
			Spec: gpu, ReservationID: r.ID, BuildID: r.BuildID, RegisteredAt: now, SpecRevision: r.SpecRevision}); err != nil {
			t.Fatal(err)
		}
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE grants SET valid_from=$2::timestamptz-interval '1 hour', valid_until=$2 WHERE id=$1`, grant.ID, now.Add(-time.Minute)); err != nil {
		t.Fatal(err)
	}
	check := func(r *model.Reservation) *store.ExtraLeaseCheck {
		c, err := st.VerifyExtraLease(ctx, u, r.WorkspaceID, grant.ID, store.ExtraLeaseExpectation{ExpiresAt: time.Time{}}, now)
		if err != nil {
			t.Fatal(err)
		}
		return c
	}
	firstA, firstB := check(a), check(b)
	if firstA.Action == firstB.Action {
		t.Fatalf("same action for both: %+v %+v", firstA, firstB)
	}
	if firstA.Action != "no_op" && firstB.Action != "no_op" {
		t.Fatalf("no retained: %+v %+v", firstA, firstB)
	}
	if firstA.Action != "stop" && firstB.Action != "stop" {
		t.Fatalf("no stop: %+v %+v", firstA, firstB)
	}
	// Reverse/order-independent and repeatable.
	againA, againB := check(a), check(b)
	if againA.Action != firstA.Action || againB.Action != firstB.Action {
		t.Fatalf("order-dependent: %+v %+v -> %+v %+v", firstA, firstB, againA, againB)
	}
}
