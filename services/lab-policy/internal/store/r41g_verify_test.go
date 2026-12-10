package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestR41GVerifyUsesOnlyOwnPoolBase(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	admin0, gpuTpl, _ := seedPools(t, st)
	_ = admin0
	admin, u := uuid.New(), uuid.New()
	if _, err := st.EnsureSubject(ctx, admin, "r41g-admin", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := st.EnsureSubject(ctx, u, "r41g-member", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE budgets SET gpu_standard=1,gpu_premium=1,max_workspaces=4 WHERE coder_user_id=$1`, u); err != nil {
		t.Fatal(err)
	}
	now := time.Now().UTC()
	labels, devs := r35Good(now, 4)
	if _, err := st.RefreshGPUFromSnapshot(ctx, r35Snapshot(now, labels, devs), now); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	gpu := model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "tesla-t4-16gb"}
	baseRes, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu, uuid.New(), "create")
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
	extraRes, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu, uuid.New(), "create")
	if !d.Allow || extraRes.ExtraGPUCards != 1 {
		t.Fatalf("extra: %v %+v", d.Err, extraRes)
	}
	if _, err := st.ReleaseReservation(ctx, baseRes.ID, model.ReleaseStopped, now); err != nil {
		t.Fatal(err)
	}
	if _, err := st.RegisterBindingRevision(ctx, model.WorkspaceBinding{WorkspaceID: extraRes.WorkspaceID, CoderUserID: u,
		TemplateID: gpuTpl, TemplateVersionID: uuid.New(), Namespace: model.NamespaceFor(u), Pool: model.PoolGPUStandard,
		Spec: gpu, ReservationID: extraRes.ID, BuildID: extraRes.BuildID, RegisteredAt: now, SpecRevision: extraRes.SpecRevision}); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE grants SET valid_from=$2::timestamptz - interval '1 hour', valid_until=$2 WHERE id=$1`, grant.ID, now.Add(-time.Minute)); err != nil {
		t.Fatal(err)
	}
	check, err := st.VerifyExtraLease(ctx, u, extraRes.WorkspaceID, grant.ID, store.ExtraLeaseExpectation{}, now)
	if err != nil {
		t.Fatal(err)
	}
	if check.Action != "stop" || !check.DependsOnExtra || check.BaseUsedOther != 0 {
		t.Fatalf("verify: %+v", check)
	}
}
