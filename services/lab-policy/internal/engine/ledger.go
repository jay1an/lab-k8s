// Package engine contains the policy decision and the quota ledger. It is pure
// Go with no I/O: the store hands it an Account and the caller persists the
// result inside one transaction. All arithmetic is per dimension and never
// accumulates floating point.
package engine

import (
	"fmt"

	"lab.internal/lab-policy/internal/model"
)

// Account is the per-user ledger: a ceiling, what is already committed, and
// what is reserved but not yet committed. Admission checks the combined
// total against the applicable limits, including any temporary approval.
// Existing holds can exceed a subsequently lowered base limit.
type Account struct {
	Limits   model.Budget
	Usage    model.Counters
	Reserved model.Counters
	Revision int64
}

// GPUCards keeps the permanent allowance separate from temporary approvals.
// Both running and reserved cards count against the same pool.
type GPUCards struct {
	Base     int
	Used     int
	Reserved int
}

func (c GPUCards) Held() int { return c.Used + c.Reserved }

func (a *Account) GPUCards(pool model.PoolID) GPUCards {
	switch pool {
	case model.PoolGPUStandard:
		return GPUCards{
			Base:     limitOrZero(a.Limits.GPUStandard),
			Used:     int(a.Usage.GPUStandard),
			Reserved: int(a.Reserved.GPUStandard),
		}
	case model.PoolGPUPremium:
		return GPUCards{
			Base:     limitOrZero(a.Limits.GPUPremium),
			Used:     int(a.Usage.GPUPremium),
			Reserved: int(a.Reserved.GPUPremium),
		}
	default:
		return GPUCards{}
	}
}

// Effective returns the remaining allowance, clamping at zero for display.
func (a *Account) Effective() model.Counters {
	return model.Counters{
		CPUMillicores: max(0, limitOrZero(a.Limits.CPUMillicores)-a.Usage.CPUMillicores-a.Reserved.CPUMillicores),
		MemoryBytes:   max(0, limitOrZero(a.Limits.MemoryBytes)-a.Usage.MemoryBytes-a.Reserved.MemoryBytes),
		GPUStandard:   max(0, int64(limitOrZero(a.Limits.GPUStandard))-a.Usage.GPUStandard-a.Reserved.GPUStandard),
		GPUPremium:    max(0, int64(limitOrZero(a.Limits.GPUPremium))-a.Usage.GPUPremium-a.Reserved.GPUPremium),
		Workspaces:    max(0, int64(limitOrZero(a.Limits.MaxWorkspaces))-a.Usage.Workspaces-a.Reserved.Workspaces),
		ScratchBytes:  max(0, limitOrZero(a.Limits.ScratchBytes)-a.Usage.ScratchBytes-a.Reserved.ScratchBytes),
	}
}

// OverBudget reports whether committed usage alone already breaks the ceiling,
// which happens after an administrator lowers a budget. Reads must still work.
func (a *Account) OverBudget() (string, bool) {
	return a.Usage.Exceeds(a.Limits)
}

// WithHeadroom returns a copy of the account whose ceilings are raised by one
// grant's max spec. A grant therefore makes an approved workspace possible for
// a tier whose default budget has no GPUs, without making the tier unlimited:
// usage and reservations are still summed against the raised ceiling.
func (a *Account) WithHeadroom(s model.Spec) *Account {
	c := a.WithGPUHeadroom(s)
	c.Limits.CPUMillicores = raisedLimit(a.Limits.CPUMillicores, s.CPUMillicores)
	c.Limits.MemoryBytes = raisedLimit(a.Limits.MemoryBytes, s.MemoryBytes)
	c.Limits.ScratchBytes = raisedLimit(a.Limits.ScratchBytes, s.ScratchBytes)
	return c
}

// WithGPUHeadroom adds only GPU cards from a temporary approval.
func (a *Account) WithGPUHeadroom(s model.Spec) *Account {
	c := *a
	c.Limits.GPUStandard = raisedLimit(a.Limits.GPUStandard, s.GPUStandard)
	c.Limits.GPUPremium = raisedLimit(a.Limits.GPUPremium, s.GPUPremium)
	return &c
}

// A running training task can carry GPU usage above the interactive quota.
// CPU work must still be able to start. This adjustment never admits a GPU
// request and never changes persistent budgets or the displayed free count.
func (a *Account) LimitsFor(spec model.Spec) model.Budget {
	limits := a.Limits
	if spec.GPUStandard == 0 && spec.GPUPremium == 0 {
		standard := a.GPUCards(model.PoolGPUStandard).Held()
		premium := a.GPUCards(model.PoolGPUPremium).Held()
		if limits.GPUStandard != nil && standard > *limits.GPUStandard {
			limits.GPUStandard = &standard
		}
		if limits.GPUPremium != nil && premium > *limits.GPUPremium {
			limits.GPUPremium = &premium
		}
	}
	return limits
}

// CheckReserve validates that spec still fits.
func (a *Account) CheckReserve(spec model.Spec, addsWorkspace bool) *model.Error {
	if err := spec.Validate(); err != nil {
		return model.NewError(model.CodeValidationFailed, "%s", err.Error())
	}
	need := a.Reserved.AddSpec(spec)
	if addsWorkspace {
		need.Workspaces++
	}
	total := a.Usage
	total.CPUMillicores += need.CPUMillicores
	total.MemoryBytes += need.MemoryBytes
	total.GPUStandard += need.GPUStandard
	total.GPUPremium += need.GPUPremium
	total.ScratchBytes += need.ScratchBytes
	total.Workspaces += need.Workspaces

	if dim, over := total.Exceeds(a.LimitsFor(spec)); over {
		e := model.NewError(model.CodeQuotaExceeded,
			"request would exceed the %s quota", dim).
			WithDetail("dimension", dim).
			WithDetail("requested", spec).
			WithDetail("limits", a.Limits)
		if !addsWorkspace {
			e.Details["workspace_delta"] = 0
		}
		return e
	}
	return nil
}

// Reserve moves spec into Reserved. It does not touch Usage, so a reservation
// is never double counted.
func (a *Account) Reserve(spec model.Spec, addsWorkspace bool) *model.Error {
	if err := a.CheckReserve(spec, addsWorkspace); err != nil {
		return err
	}
	a.Reserved = a.Reserved.AddSpec(spec)
	if addsWorkspace {
		a.Reserved.Workspaces++
	}
	return a.checkInvariant()
}

// Commit converts a reservation into usage. Reserved and Usage move in the same
// operation, which is what keeps the ledger from double counting.
func (a *Account) Commit(spec model.Spec, addsWorkspace bool) *model.Error {
	var ok bool
	a.Reserved, ok = a.Reserved.SubSpec(spec)
	if !ok {
		return model.NewError(model.CodeConflict, "reservation accounting underflow")
	}
	if addsWorkspace {
		if a.Reserved.Workspaces == 0 {
			return model.NewError(model.CodeConflict, "workspace reservation accounting underflow")
		}
		a.Reserved.Workspaces--
	}
	a.Usage = a.Usage.AddSpec(spec)
	if addsWorkspace {
		a.Usage.Workspaces++
	}
	return a.checkInvariant()
}

// Release drops a reservation without ever touching usage.
func (a *Account) Release(spec model.Spec, addsWorkspace bool) *model.Error {
	var ok bool
	a.Reserved, ok = a.Reserved.SubSpec(spec)
	if !ok {
		return model.NewError(model.CodeConflict, "reservation accounting underflow")
	}
	if addsWorkspace {
		if a.Reserved.Workspaces == 0 {
			return model.NewError(model.CodeConflict, "workspace reservation accounting underflow")
		}
		a.Reserved.Workspaces--
	}
	return a.checkInvariant()
}

// ReleaseUsage returns committed capacity when a workspace stops or is deleted.
func (a *Account) ReleaseUsage(spec model.Spec, removesWorkspace bool) *model.Error {
	var ok bool
	a.Usage, ok = a.Usage.SubSpec(spec)
	if !ok {
		return model.NewError(model.CodeConflict, "usage accounting underflow")
	}
	if removesWorkspace {
		if a.Usage.Workspaces == 0 {
			return model.NewError(model.CodeConflict, "workspace usage accounting underflow")
		}
		a.Usage.Workspaces--
	}
	return a.checkInvariant()
}

// checkInvariant enforces structural integrity only. It deliberately does not
// compare against Limits: an approved grant legitimately raises the ceiling,
// and an administrator may lower a budget below current usage. Allocation is
// bounded where it happens, in CheckReserve, against the effective limits.
func (a *Account) checkInvariant() *model.Error {
	if a.Usage.CPUMillicores < 0 || a.Usage.MemoryBytes < 0 || a.Usage.GPUStandard < 0 ||
		a.Usage.GPUPremium < 0 || a.Usage.Workspaces < 0 || a.Usage.ScratchBytes < 0 {
		return model.NewError(model.CodeConflict, "ledger invariant violated: negative usage")
	}
	if a.Reserved.CPUMillicores < 0 || a.Reserved.MemoryBytes < 0 || a.Reserved.GPUStandard < 0 ||
		a.Reserved.GPUPremium < 0 || a.Reserved.Workspaces < 0 || a.Reserved.ScratchBytes < 0 {
		return model.NewError(model.CodeConflict, "ledger invariant violated: negative reservation")
	}
	return nil
}

// String is used in audit payloads and tests.
func (a *Account) String() string {
	return fmt.Sprintf("limits=%+v usage=%+v reserved=%+v", a.Limits, a.Usage, a.Reserved)
}

func limitOrZero[N int | int64](v *N) N {
	if v == nil {
		return 0
	}
	return *v
}

// Build a new ceiling even when the base is unset. The copy must never
// mutate the permanent budget via a shared pointer.
func raisedLimit[N int | int64](v *N, extra N) *N {
	n := limitOrZero(v) + extra
	return &n
}
