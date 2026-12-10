package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestR41KMixedBuildStopsEvenWhenBaseFrees(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	admin, gpuTpl := uuid.New(), uuid.UUID{}
	_, gpuTpl, _ = seedPools(t, st)
	if _, err := st.EnsureSubject(ctx, admin, "r41k-admin", ""); err != nil {
		t.Fatal(err)
	}
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "r41k-member", ""); err != nil {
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
	req, _, err := st.CreateRequest(ctx, store.CreateRequestInput{SubjectID: u, Pool: model.PoolGPUStandard, Spec: model.Spec{GPUStandard: 1}, GPUScope: "tier_extra", DurationSeconds: 3600, Reason: "extra", Now: now})
	if err != nil {
		t.Fatal(err)
	}
	_, grant, err := st.ApproveRequest(ctx, store.ApproveInput{RequestID: req.ID, ActorID: admin, GPUCount: 1, ValidFrom: now, ValidUntil: now.Add(time.Hour), Reason: "ok", Now: now})
	if err != nil {
		t.Fatal(err)
	}
	b, d := admitFull(t, st, u, uuid.New(), gpuTpl, two, uuid.New(), "create")
	if !d.Allow || b.ExtraGPUCards != 1 {
		t.Fatalf("b: %v %+v", d.Err, b)
	}
	if _, err := st.RegisterBindingRevision(ctx, model.WorkspaceBinding{WorkspaceID: b.WorkspaceID, CoderUserID: u,
		TemplateID: gpuTpl, TemplateVersionID: uuid.New(), Namespace: model.NamespaceFor(u), Pool: model.PoolGPUStandard,
		Spec: two, ReservationID: b.ID, BuildID: b.BuildID, RegisteredAt: now, SpecRevision: b.SpecRevision}); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE grants SET valid_from=$2::timestamptz-interval '1 hour', valid_until=$2 WHERE id=$1`, grant.ID, now.Add(-time.Minute)); err != nil {
		t.Fatal(err)
	}
	if _, err := st.ReleaseReservation(ctx, a.ID, model.ReleaseStopped, now); err != nil {
		t.Fatal(err)
	}
	c, err := st.VerifyExtraLease(ctx, u, b.WorkspaceID, grant.ID, store.ExtraLeaseExpectation{ExpiresAt: time.Time{}}, now)
	if err != nil {
		t.Fatal(err)
	}
	if c.Action != "stop" || !c.DependsOnExtra || c.GPUCards != 1 {
		t.Fatalf("mixed build: %+v", c)
	}
	lease, err := st.WorkspaceExtraLease(ctx, b.WorkspaceID, u, *b.BuildID, now)
	if err != nil || lease == nil || lease.BaseCards != 1 || lease.Cards != 1 || lease.State != "expired" {
		t.Fatalf("workspace lease: %+v %v", lease, err)
	}
}
