package engine_test

import (
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

func budget() model.Budget {
	return model.Budget{
		CPUMillicores: i64(8000), MemoryBytes: i64(32 << 30), GPUStandard: p(0), GPUPremium: p(0),
		MaxWorkspaces: p(2), ScratchBytes: i64(20 << 30),
	}
}

func p[T any](v T) *T { return &v }

func i64(v int64) *int64 { return &v }

func TestReserveCommitReleaseAreExclusive(t *testing.T) {
	a := &engine.Account{Limits: budget()}
	spec := model.Spec{CPUMillicores: 2000, MemoryBytes: 4 << 30, ScratchBytes: 1 << 30}

	if err := a.Reserve(spec, true); err != nil {
		t.Fatalf("reserve: %v", err)
	}
	if a.Reserved.CPUMillicores != 2000 || a.Usage.CPUMillicores != 0 {
		t.Fatalf("reservation must not count as usage: %+v", a)
	}
	if err := a.Commit(spec, true); err != nil {
		t.Fatalf("commit: %v", err)
	}
	if a.Reserved.CPUMillicores != 0 || a.Usage.CPUMillicores != 2000 {
		t.Fatalf("commit must move reserved to usage exactly once: %+v", a)
	}
	if a.Usage.Workspaces != 1 {
		t.Fatalf("workspace count = %d, want 1", a.Usage.Workspaces)
	}
}

func TestQuotaIsEnforcedAcrossReservations(t *testing.T) {
	a := &engine.Account{Limits: budget()}
	spec := model.Spec{CPUMillicores: 5000, MemoryBytes: 8 << 30}
	if err := a.Reserve(spec, true); err != nil {
		t.Fatalf("first reserve: %v", err)
	}
	// 5000 + 4000 > 8000
	e := a.Reserve(model.Spec{CPUMillicores: 4000, MemoryBytes: 8 << 30}, true)
	if e == nil || e.Code != model.CodeQuotaExceeded {
		t.Fatalf("want QUOTA_EXCEEDED, got %v", e)
	}
	if a.Reserved.CPUMillicores != 5000 {
		t.Fatalf("failed reserve must not change the ledger: %+v", a)
	}
}

func TestUnconfiguredBudgetDoesNotMeanUnlimited(t *testing.T) {
	a := &engine.Account{Limits: model.Budget{}}
	e := a.Reserve(model.Spec{CPUMillicores: 100, MemoryBytes: 1 << 20}, true)
	if e == nil || e.Code != model.CodeQuotaExceeded {
		t.Fatalf("unconfigured budget must deny, got %v", e)
	}
}

func TestReleaseDoesNotTouchUsage(t *testing.T) {
	a := &engine.Account{Limits: budget()}
	spec := model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30}
	if err := a.Reserve(spec, true); err != nil {
		t.Fatal(err)
	}
	if err := a.Release(spec, true); err != nil {
		t.Fatal(err)
	}
	if a.Reserved.CPUMillicores != 0 || a.Usage.CPUMillicores != 0 || a.Reserved.Workspaces != 0 {
		t.Fatalf("release must zero the reservation only: %+v", a)
	}
}

func TestOverCommitAfterDowngradeIsReported(t *testing.T) {
	a := &engine.Account{Limits: budget()}
	spec := model.Spec{CPUMillicores: 6000, MemoryBytes: 8 << 30}
	if err := a.Reserve(spec, true); err != nil {
		t.Fatal(err)
	}
	if err := a.Commit(spec, true); err != nil {
		t.Fatal(err)
	}
	// Administrator lowers the ceiling below current usage.
	a.Limits.CPUMillicores = i64(2000)
	if dim, over := a.OverBudget(); !over || dim != "cpu_millicores" {
		t.Fatalf("want over budget on cpu_millicores, got %q %v", dim, over)
	}
	// New work is still refused, but reads must not crash.
	e := a.Reserve(model.Spec{CPUMillicores: 100, MemoryBytes: 1 << 20}, false)
	if e == nil || e.Code != model.CodeQuotaExceeded {
		t.Fatalf("want QUOTA_EXCEEDED after downgrade, got %v", e)
	}
}

func TestWorkspaceConcurrency(t *testing.T) {
	a := &engine.Account{Limits: budget()}
	for i := 0; i < 2; i++ {
		if err := a.Reserve(model.Spec{CPUMillicores: 100, MemoryBytes: 1 << 20}, true); err != nil {
			t.Fatalf("reserve %d: %v", i, err)
		}
	}
	e := a.Reserve(model.Spec{CPUMillicores: 100, MemoryBytes: 1 << 20}, true)
	if e == nil || e.Code != model.CodeQuotaExceeded {
		t.Fatalf("third workspace must be refused, got %v", e)
	}
}

func TestReleaseUsageReturnsCapacity(t *testing.T) {
	a := &engine.Account{Limits: budget()}
	spec := model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30}
	_ = a.Reserve(spec, true)
	_ = a.Commit(spec, true)
	if err := a.ReleaseUsage(spec, true); err != nil {
		t.Fatalf("release usage: %v", err)
	}
	if a.Usage.CPUMillicores != 0 || a.Usage.Workspaces != 0 {
		t.Fatalf("usage not released: %+v", a)
	}
	if err := a.ReleaseUsage(spec, true); err == nil {
		t.Fatal("double release must fail")
	}
}

func TestEffectiveNeverGoesNegative(t *testing.T) {
	a := &engine.Account{Limits: budget()}
	spec := model.Spec{CPUMillicores: 9000, MemoryBytes: 40 << 30}
	a.Usage = a.Usage.AddSpec(spec) // simulate a downgrade scenario
	eff := a.Effective()
	if eff.CPUMillicores < 0 || eff.MemoryBytes < 0 {
		t.Fatalf("effective must clamp at zero: %+v", eff)
	}
	_ = uuid.Nil
}

func TestTemporaryHeadroomLeavesBaseIntact(t *testing.T) {
	a := &engine.Account{Limits: model.Budget{CPUMillicores: i64(1200), GPUStandard: p(1), MaxWorkspaces: p(3)}}
	increment := model.Spec{GPUStandard: 2, GPUPremium: 1, CPUMillicores: 400, MemoryBytes: 1024, ScratchBytes: 512}
	gpu, legacy := a.WithGPUHeadroom(increment), a.WithHeadroom(increment)
	for _, credit := range []*engine.Account{gpu, legacy} {
		if *credit.Limits.GPUStandard != 3 || *credit.Limits.GPUPremium != 1 || *credit.Limits.MaxWorkspaces != 3 {
			t.Fatalf("unexpected raised budget: %+v", credit.Effective())
		}
	}
	if *gpu.Limits.CPUMillicores != 1200 || gpu.Limits.MemoryBytes != nil || gpu.Limits.ScratchBytes != nil {
		t.Error("temporary GPU approval changed other dimensions")
	}
	if *legacy.Limits.CPUMillicores != 1600 || *legacy.Limits.MemoryBytes != 1024 || *legacy.Limits.ScratchBytes != 512 {
		t.Error("model grant did not include full spec")
	}
	*gpu.Limits.GPUStandard = 0
	*legacy.Limits.CPUMillicores = 0
	if *a.Limits.GPUStandard != 1 || *legacy.Limits.GPUStandard != 3 || a.Limits.GPUPremium != nil || *a.Limits.CPUMillicores != 1200 {
		t.Error("modified permanent budget or sibling authorization")
	}
}
