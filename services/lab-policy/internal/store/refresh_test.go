package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

func TestGPURefreshSumsCardsAndShrinkRelease(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	_, tpl, _ := seedPools(t, st)
	admin := uuid.New()
	if _, err := st.EnsureSubject(ctx, admin, "refresh-admin", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE gpu_types SET total=100,available=100 WHERE type_id='test-t4-16gb'`); err != nil {
		t.Fatal(err)
	}
	u := gpuUserWithGrant(t, st, admin, tpl, "test-t4-16gb")
	spec := model.Spec{CPUMillicores: 2000, MemoryBytes: 4 << 30, GPUStandard: 2, GPUTypeID: "test-t4-16gb"}
	res, d := admitFull(t, st, u, uuid.New(), tpl, spec, uuid.New(), "create")
	if !d.Allow {
		t.Fatalf("admit: %v", d.Err)
	}
	total := 4
	gt, err := st.RefreshGPUType(ctx, "test-t4-16gb", &total, true, time.Now().UTC())
	if err != nil {
		t.Fatal(err)
	}
	if gt.Available == nil || *gt.Available != 2 {
		t.Fatalf("available=%v, want 2", gt.Available)
	}
	zero := 0
	if _, err := st.RefreshGPUType(ctx, "test-t4-16gb", &zero, true, time.Now().UTC().Add(time.Second)); err != nil {
		t.Fatal(err)
	}
	if _, err := st.ReleaseReservation(ctx, res.ID, model.ReleaseReclaimed, time.Now().UTC().Add(2*time.Second)); err != nil {
		t.Fatalf("release after shrink: %v", err)
	}
	gt, _ = st.GetGPUType(ctx, "test-t4-16gb")
	if gt.Available == nil || *gt.Available != 0 {
		t.Fatalf("release invented capacity: %v", gt.Available)
	}
}
