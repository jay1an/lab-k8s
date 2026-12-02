package store_test

import (
	"context"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

func TestR33SingleT4RejectsForgedTypeCountAndStaleInventory(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	_, gpuTpl, _ := seedPools(t, st)
	admin := uuid.New()
	if _, err := st.EnsureSubject(ctx, admin, "r33-admin", ""); err != nil {
		t.Fatal(err)
	}
	u := gpuUserWithGrant(t, st, admin, gpuTpl, "test-t4-16gb")
	if _, err := st.Pool().Exec(ctx, `UPDATE gpu_types SET available=1 WHERE type_id='test-t4-16gb'`); err != nil {
		t.Fatal(err)
	}
	base := model.Spec{CPUMillicores: 1000, MemoryBytes: 2 << 30, GPUStandard: 1, GPUTypeID: "test-t4-16gb"}
	if _, d := admitFull(t, st, u, uuid.New(), gpuTpl, model.Spec{CPUMillicores: 1000, MemoryBytes: 2 << 30, GPUStandard: 1, GPUTypeID: "rtx-4090-24gb"}, uuid.New(), "create"); d.Allow {
		t.Fatal("forged GPU type admitted")
	}
	if _, d := admitFull(t, st, u, uuid.New(), gpuTpl, model.Spec{CPUMillicores: 1000, MemoryBytes: 2 << 30, GPUStandard: 3, GPUTypeID: "test-t4-16gb"}, uuid.New(), "create"); d.Allow {
		t.Fatal("forged GPU count admitted")
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE gpu_types SET observed_at=now()-interval '30 minutes' WHERE type_id='test-t4-16gb'`); err != nil {
		t.Fatal(err)
	}
	if _, d := admitFull(t, st, u, uuid.New(), gpuTpl, base, uuid.New(), "create"); d.Allow {
		t.Fatal("stale GPU inventory admitted")
	}
}
