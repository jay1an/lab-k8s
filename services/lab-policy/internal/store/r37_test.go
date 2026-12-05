package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

func TestR37T4PilotApprovalAndRelease(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	if _, err := st.Pool().Exec(ctx, `UPDATE gpu_types SET observed_at=NULL`); err != nil {
		t.Fatal(err)
	}
	admin, gpuTpl := uuid.New(), uuid.UUID{}
	_, gpuTpl, _ = seedPools(t, st)
	if _, err := st.EnsureSubject(ctx, admin, "r37-admin", ""); err != nil {
		t.Fatal(err)
	}
	now := time.Now().UTC()
	labels, devs := r35Good(now, 1)
	if _, err := st.RefreshGPUFromSnapshot(ctx, r35Snapshot(now, labels, devs), now); err != nil {
		t.Fatal(err)
	}
	gpu := model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "tesla-t4-16gb"}

	// An unapproved ordinary member cannot start a GPU workspace.
	plain := uuid.New()
	if _, err := st.EnsureSubject(ctx, plain, "r37-plain", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, plain)
	if _, d := admitFull(t, st, plain, uuid.New(), gpuTpl, gpu, uuid.New(), "create"); d.Allow {
		t.Fatal("unapproved member admitted a T4")
	}

	// A temporary grant allows exactly one T4 while the card is available.
	u := gpuUserWithGrant(t, st, admin, gpuTpl, "tesla-t4-16gb")
	res, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu, uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	if _, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu, uuid.New(), "create"); d.Allow {
		t.Fatal("second T4 admitted with one card")
	}
	// Stop/release the first reservation restores the card for a later start.
	if _, err := st.ReleaseReservation(ctx, res.ID, model.ReleaseStopped, now.Add(time.Second)); err != nil {
		t.Fatal(err)
	}
	if _, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu, uuid.New(), "create"); !d.Allow {
		t.Fatalf("released card not reusable: %v", d.Err)
	}

	// CPU direct-create remains available under quota.
	cpuTpl, _, _ := seedPools(t, st)
	cpuUser := uuid.New()
	if _, err := st.EnsureSubject(ctx, cpuUser, "r37-cpu", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, cpuUser)
	if _, d := admitFull(t, st, cpuUser, uuid.New(), cpuTpl, model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30}, uuid.New(), "create"); !d.Allow {
		t.Fatalf("CPU create denied: %v", d.Err)
	}
}
