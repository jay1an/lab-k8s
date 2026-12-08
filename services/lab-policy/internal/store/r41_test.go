package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func r41ExtraGrant(t *testing.T, st *store.PG, admin, gpuTpl uuid.UUID, base, extra int) (uuid.UUID, *model.Grant) {
	t.Helper()
	ctx := context.Background()
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "r41-"+u.String()[:8], ""); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE budgets SET gpu_standard=$2,max_workspaces=4 WHERE coder_user_id=$1`, u, base); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	req, _, err := st.CreateRequest(ctx, store.CreateRequestInput{SubjectID: u, Pool: model.PoolGPUStandard,
		Spec: model.Spec{GPUStandard: extra}, GPUScope: "tier_extra", DurationSeconds: 3600, Reason: "extra", Now: time.Now().UTC()})
	if err != nil {
		t.Fatal(err)
	}
	_, g, err := st.ApproveRequest(ctx, store.ApproveInput{RequestID: req.ID, GPUCount: extra, ActorID: admin,
		ValidFrom: time.Now().UTC(), ValidUntil: time.Now().UTC().Add(time.Hour), Reason: "ok", Now: time.Now().UTC()})
	if err != nil {
		t.Fatal(err)
	}
	return u, g
}

func TestR41BasePlusExtraGrant(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	admin, gpuTpl := uuid.New(), uuid.UUID{}
	_, gpuTpl, _ = seedPools(t, st)
	if _, err := st.EnsureSubject(ctx, admin, "r41-admin", ""); err != nil {
		t.Fatal(err)
	}
	now := time.Now().UTC()
	labels, devs := r35Good(now, 8)
	if _, err := st.RefreshGPUFromSnapshot(ctx, r35Snapshot(now, labels, devs), now); err != nil {
		t.Fatal(err)
	}
	u, g := r41ExtraGrant(t, st, admin, gpuTpl, 1, 2)
	gpu := model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "tesla-t4-16gb"}
	// Base allowance alone works without consuming the extra grant.
	baseRes, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu, uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	if baseRes.GrantID != nil {
		t.Fatal("base card consumed extra grant")
	}
	// Extra grant allows two more cards within account base1 + extra2.
	extra1, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu, uuid.New(), "create")
	if !d.Allow || extra1.GrantID == nil || extra1.ExtraGPUCards != 1 {
		t.Fatalf("extra1: %v %+v", d.Err, extra1)
	}
	extra2, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu, uuid.New(), "create")
	if !d.Allow || extra2.ExtraGPUCards != 1 {
		t.Fatalf("extra2: %v %+v", d.Err, extra2)
	}
	if _, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu, uuid.New(), "create"); d.Allow {
		t.Fatal("fourth card admitted")
	}
	if g.MaxSpec.GPUStandard != 2 || g.GPUScope != "tier_extra" {
		t.Fatalf("extra grant: %+v", g)
	}

	// Runtime quota is base1 + extra2 = 3, not 1 and not 5.
	snap, err := st.DesiredStateSnapshot(ctx)
	if err != nil {
		t.Fatal(err)
	}
	for _, user := range snap.Users {
		if user.UserID == u && (user.Quota.GPUStandard != 3 || user.Quota.GPUTotal != 3) {
			t.Fatalf("runtime quota: %+v", user.Quota)
		}
	}
	if _, err := st.RegisterBindingRevision(ctx, model.WorkspaceBinding{WorkspaceID: extra1.WorkspaceID, CoderUserID: u,
		TemplateID: gpuTpl, TemplateVersionID: uuid.New(), Namespace: model.NamespaceFor(u), Pool: model.PoolGPUStandard,
		Spec: gpu, ReservationID: extra1.ID, BuildID: extra1.BuildID, RegisteredAt: time.Now().UTC(), SpecRevision: extra1.SpecRevision}); err != nil {
		t.Fatal(err)
	}
	cands, err := st.ExtraExpirationCandidates(ctx, time.Now().UTC().Add(2*time.Hour))
	if err != nil {
		t.Fatal(err)
	}
	if len(cands) != 1 || cands[0].GrantID != g.ID || cands[0].WorkspaceID == uuid.Nil || cands[0].ExpiresAt.IsZero() {
		t.Fatalf("expiration candidates: %+v", cands)
	}

	// Stop/release both extra reservations and restore the base-only capacity.
	for _, r := range []*model.Reservation{baseRes, extra1} {
		if _, err := st.ReleaseReservation(ctx, r.ID, model.ReleaseStopped, time.Now().UTC()); err != nil {
			t.Fatal(err)
		}
	}
	// Release the third extra reservation too, if it exists.
	var third uuid.UUID
	_ = st.Pool().QueryRow(ctx, `SELECT id FROM reservations WHERE subject_id=$1 AND state IN ('RESERVED','COMMITTED') LIMIT 1`, u).Scan(&third)
	if third != uuid.Nil {
		_, _ = st.ReleaseReservation(ctx, third, model.ReleaseStopped, time.Now().UTC())
	}
}
