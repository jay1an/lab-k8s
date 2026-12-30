package engine_test

import (
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

func baseInput() engine.AdmissionInput {
	id := uuid.MustParse("11111111-1111-1111-1111-111111111111")
	ws := uuid.MustParse("22222222-2222-2222-2222-222222222222")
	pools := map[model.PoolID]model.Pool{
		model.PoolCPU:         {ID: model.PoolCPU, Open: true},
		model.PoolGPUStandard: {ID: model.PoolGPUStandard, Open: true},
		model.PoolGPUPremium:  {ID: model.PoolGPUPremium, Open: false, ClosedReason: "no premium hardware"},
	}
	return engine.AdmissionInput{
		Subject: model.Subject{CoderUserID: id, Tier: model.TierBasic, Status: model.AccountActive},
		Home:    model.Home{CoderUserID: id, Status: model.HomeReady, HardLimitBytes: p(int64(10 << 30))},
		Account: &engine.Account{Limits: engine.InitialBudget()},
		Pools:   pools, TemplatePool: model.PoolCPU, TemplateOK: true,
		Spec:        model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30},
		WorkspaceID: ws, AddsWorkspace: true,
		Now: time.Date(2026, 11, 13, 12, 0, 0, 0, time.UTC),
	}
}

func TestAccessUsesLimitsIndependentlyOfLegacyLabels(t *testing.T) {
	for _, old := range []model.Tier{model.TierBasic, model.TierGPU, model.TierAdvanced, ""} {
		in := baseInput()
		in.Subject.Tier = old
		in.TemplatePool = model.PoolGPUStandard
		in.Spec.GPUStandard = 1
		if d := engine.Evaluate(in); d.Allow || d.Err.Code != model.CodeApprovalRequired {
			t.Fatalf("legacy label %q changed an account with no GPU allowance", old)
		}
		in.Account.Limits.GPUStandard = p(1)
		if d := engine.Evaluate(in); !d.Allow || d.GrantID != nil {
			t.Fatalf("base quota not usable for %q: %+v", old, d)
		}
		in.Account.Reserved.GPUStandard = 1
		if d := engine.Evaluate(in); d.Allow || d.Err.Code != model.CodeQuotaExceeded {
			t.Fatalf("occupied allowance bypassed for %q: %+v", old, d)
		}
		if in.Account.DirectAccess(model.PoolGPUPremium) || !in.Account.DirectAccess(model.PoolCPU) {
			t.Fatal("pool limits are independent")
		}
	}
}

func TestBasicCPUIsAllowed(t *testing.T) {
	d := engine.Evaluate(baseInput())
	if !d.Allow {
		t.Fatalf("basic cpu should be allowed: %v", d.Err)
	}
}

func TestBasicStandardGPURequiresGrant(t *testing.T) {
	in := baseInput()
	in.TemplatePool = model.PoolGPUStandard
	in.Spec = model.Spec{CPUMillicores: 4000, MemoryBytes: 16 << 30, GPUStandard: 1}
	d := engine.Evaluate(in)
	if d.Allow || d.Err.Code != model.CodeApprovalRequired {
		t.Fatalf("want APPROVAL_REQUIRED, got %v", d.Err)
	}
}

func TestHomeNotReadyBlocks(t *testing.T) {
	in := baseInput()
	in.Home.Status = model.HomeProvisioning
	d := engine.Evaluate(in)
	if d.Allow || d.Err.Code != model.CodeHomeNotReady {
		t.Fatalf("want HOME_NOT_READY, got %v", d.Err)
	}
	if d.Err.Details["reason"] != "provisioning" {
		t.Fatalf("reason = %v", d.Err.Details["reason"])
	}
}

func TestHomeWithoutConfiguredQuotaBlocks(t *testing.T) {
	in := baseInput()
	in.Home.HardLimitBytes = nil
	d := engine.Evaluate(in)
	if d.Allow || d.Err.Code != model.CodeHomeNotReady {
		t.Fatalf("want HOME_NOT_READY, got %v", d.Err)
	}
}

func TestUnknownTemplateFailsClosed(t *testing.T) {
	in := baseInput()
	in.TemplateOK = false
	d := engine.Evaluate(in)
	if d.Allow || d.Err.Code != model.CodeAccessDenied {
		t.Fatalf("want ACCESS_DENIED, got %v", d.Err)
	}
}

func TestClosedPoolIsNoCapacity(t *testing.T) {
	in := baseInput()
	in.Subject.Tier = model.TierAdvanced
	in.TemplatePool = model.PoolGPUPremium
	in.Spec = model.Spec{CPUMillicores: 4000, MemoryBytes: 16 << 30, GPUPremium: 1}
	d := engine.Evaluate(in)
	if d.Allow || d.Err.Code != model.CodeNoCapacity {
		t.Fatalf("want NO_CAPACITY, got %v", d.Err)
	}
}

func TestSpecMustMatchPool(t *testing.T) {
	in := baseInput()
	in.TemplatePool = model.PoolCPU
	in.Spec = model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1}
	d := engine.Evaluate(in)
	if d.Allow || d.Err.Code != model.CodeValidationFailed {
		t.Fatalf("want VALIDATION_FAILED, got %v", d.Err)
	}
}

func TestGrantClockBoundary(t *testing.T) {
	now := time.Date(2026, 11, 13, 12, 0, 0, 0, time.UTC)
	id := uuid.New()
	ws := uuid.New()
	grant := model.Grant{
		ID: uuid.New(), SubjectID: id, Pool: model.PoolGPUStandard,
		MaxSpec: model.Spec{CPUMillicores: 8000, MemoryBytes: 32 << 30, GPUStandard: 2},
		MaxUses: 1, MaxConcurrent: 1, ValidFrom: now.Add(-time.Hour), ValidUntil: now,
	}
	in := baseInput()
	in.Subject.CoderUserID = id
	in.Subject.Tier = model.TierBasic
	in.TemplatePool = model.PoolGPUStandard
	in.Spec = model.Spec{CPUMillicores: 4000, MemoryBytes: 16 << 30, GPUStandard: 1}
	in.WorkspaceID = ws
	in.Grants = []model.Grant{grant}
	in.GrantLive = map[uuid.UUID]int{}
	in.Now = now.Add(-time.Second)
	if d := engine.Evaluate(in); !d.Allow {
		t.Fatalf("one second before expiry must be allowed: %v", d.Err)
	}
	in.Now = now // half-open window: exactly at valid_until is expired
	d := engine.Evaluate(in)
	if d.Allow || d.Err.Code != model.CodeGrantExpired {
		t.Fatalf("at valid_until want GRANT_EXPIRED, got %v", d.Err)
	}
}

func TestRevokedGrantCannotBeUsed(t *testing.T) {
	now := time.Now().UTC()
	id := uuid.New()
	rev := now.Add(-time.Minute)
	grant := model.Grant{
		ID: uuid.New(), SubjectID: id, Pool: model.PoolGPUStandard,
		MaxSpec: model.Spec{CPUMillicores: 8000, MemoryBytes: 32 << 30, GPUStandard: 2},
		MaxUses: 1, MaxConcurrent: 1, ValidFrom: now.Add(-time.Hour), ValidUntil: now.Add(time.Hour),
		RevokedAt: &rev,
	}
	in := baseInput()
	in.Subject.CoderUserID = id
	in.TemplatePool = model.PoolGPUStandard
	in.Spec = model.Spec{CPUMillicores: 4000, MemoryBytes: 16 << 30, GPUStandard: 1}
	in.Grants = []model.Grant{grant}
	in.Now = now
	d := engine.Evaluate(in)
	if d.Allow || d.Err.Code != model.CodeGrantRevoked {
		t.Fatalf("want GRANT_REVOKED, got %v", d.Err)
	}
}

func TestGrantSpecExpansionIsRefused(t *testing.T) {
	now := time.Now().UTC()
	id := uuid.New()
	grant := model.Grant{
		ID: uuid.New(), SubjectID: id, Pool: model.PoolGPUStandard,
		MaxSpec: model.Spec{CPUMillicores: 2000, MemoryBytes: 4 << 30, GPUStandard: 1},
		MaxUses: 1, MaxConcurrent: 1, ValidFrom: now.Add(-time.Hour), ValidUntil: now.Add(time.Hour),
	}
	in := baseInput()
	in.Subject.CoderUserID = id
	in.TemplatePool = model.PoolGPUStandard
	in.Spec = model.Spec{CPUMillicores: 6000, MemoryBytes: 16 << 30, GPUStandard: 1}
	in.Grants = []model.Grant{grant}
	in.Now = now
	d := engine.Evaluate(in)
	if d.Allow || d.Err.Code != model.CodeQuotaExceeded {
		t.Fatalf("want QUOTA_EXCEEDED for expansion, got %v", d.Err)
	}
}

func TestGrantBoundToOtherWorkspaceIsRefused(t *testing.T) {
	now := time.Now().UTC()
	id := uuid.New()
	other := uuid.New()
	grant := model.Grant{
		ID: uuid.New(), SubjectID: id, Pool: model.PoolGPUStandard, WorkspaceID: &other,
		MaxSpec: model.Spec{CPUMillicores: 8000, MemoryBytes: 32 << 30, GPUStandard: 2},
		MaxUses: 1, MaxConcurrent: 1, ValidFrom: now.Add(-time.Hour), ValidUntil: now.Add(time.Hour),
	}
	in := baseInput()
	in.Subject.CoderUserID = id
	in.TemplatePool = model.PoolGPUStandard
	in.Spec = model.Spec{CPUMillicores: 4000, MemoryBytes: 16 << 30, GPUStandard: 1}
	in.Grants = []model.Grant{grant}
	in.Now = now
	d := engine.Evaluate(in)
	if d.Allow {
		t.Fatal("grant bound to another workspace must not authorise this one")
	}
}

func TestGrantConcurrencyLimit(t *testing.T) {
	now := time.Now().UTC()
	id := uuid.New()
	grant := model.Grant{
		ID: uuid.New(), SubjectID: id, Pool: model.PoolGPUStandard,
		MaxSpec: model.Spec{CPUMillicores: 8000, MemoryBytes: 32 << 30, GPUStandard: 2},
		MaxUses: 5, MaxConcurrent: 1, ValidFrom: now.Add(-time.Hour), ValidUntil: now.Add(time.Hour),
	}
	in := baseInput()
	in.Subject.CoderUserID = id
	in.TemplatePool = model.PoolGPUStandard
	in.Spec = model.Spec{CPUMillicores: 4000, MemoryBytes: 16 << 30, GPUStandard: 1}
	in.Grants = []model.Grant{grant}
	in.GrantLive = map[uuid.UUID]int{grant.ID: 1}
	in.Now = now
	d := engine.Evaluate(in)
	if d.Allow || d.Err.Code != model.CodeQuotaExceeded {
		t.Fatalf("want QUOTA_EXCEEDED for concurrency, got %v", d.Err)
	}
}

func TestAdvancedIsNotAdmin(t *testing.T) {
	// The tier alone must never imply administrative permission.
	sub := model.Subject{Tier: model.TierAdvanced, Status: model.AccountActive}
	if sub.IsAdmin {
		t.Fatal("advanced tier must not carry admin permission")
	}
}
