package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestR41JBothMixedKeepsOne(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	admin, gpuTpl := uuid.New(), uuid.UUID{}
	_, gpuTpl, _ = seedPools(t, st)
	if _, err := st.EnsureSubject(ctx, admin, "r41j-admin", ""); err != nil {
		t.Fatal(err)
	}
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "r41j-member", ""); err != nil {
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
	a, d := admitFull(t, st, u, uuid.New(), gpuTpl, one, uuid.New(), "create")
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
	b, d := admitFull(t, st, u, uuid.New(), gpuTpl, two, uuid.New(), "create")
	if !d.Allow || b.ExtraGPUCards != 1 {
		t.Fatalf("b: %v %+v", d.Err, b)
	}
	if _, err := st.ReleaseReservation(ctx, a.ID, model.ReleaseStopped, now); err != nil {
		t.Fatal(err)
	}
	c, d := admitFull(t, st, u, uuid.New(), gpuTpl, two, uuid.New(), "create")
	if !d.Allow || c.ExtraGPUCards != 1 {
		t.Fatalf("c: %v %+v", d.Err, c)
	}
	for _, r := range []*model.Reservation{b, c} {
		if _, err := st.RegisterBindingRevision(ctx, model.WorkspaceBinding{WorkspaceID: r.WorkspaceID, CoderUserID: u,
			TemplateID: gpuTpl, TemplateVersionID: uuid.New(), Namespace: model.NamespaceFor(u), Pool: model.PoolGPUStandard,
			Spec: two, ReservationID: r.ID, BuildID: r.BuildID, RegisteredAt: now, SpecRevision: r.SpecRevision}); err != nil {
			t.Fatal(err)
		}
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE grants SET valid_from=$2::timestamptz-interval '1 hour', valid_until=$2 WHERE id=$1`, grant.ID, now.Add(-time.Minute)); err != nil {
		t.Fatal(err)
	}
	check := func(r *model.Reservation) *store.ExtraLeaseCheck {
		x, err := st.VerifyExtraLease(ctx, u, r.WorkspaceID, grant.ID, store.ExtraLeaseExpectation{ExpiresAt: time.Time{}}, now)
		if err != nil {
			t.Fatal(err)
		}
		return x
	}
	cb, cc := check(b), check(c)
	if cb.Action == cc.Action {
		t.Fatalf("both same: %+v %+v", cb, cc)
	}
	if cb.Action != "no_op" && cc.Action != "no_op" {
		t.Fatalf("none retained: %+v %+v", cb, cc)
	}
	if cb.Action != "stop" && cc.Action != "stop" {
		t.Fatalf("none stopped: %+v %+v", cb, cc)
	}
	if x, y := check(b), check(c); x.Action != cb.Action || y.Action != cc.Action {
		t.Fatalf("unstable")
	}
}
