package engine

import (
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
)

// PolicyVersion identifies the default budget table below. Changing a default
// must bump this string so audits and pages can explain a decision.
const PolicyVersion = "2026-12-30.1"

const (
	GiB = int64(1) << 30
)

// InitialBudget is copied once when a previously unseen identity signs in.
// Existing accounts always use their stored limits and explicit grants.
func InitialBudget() model.Budget {
	return model.Budget{
		CPUMillicores: i64(8000), MemoryBytes: i64(32 * GiB),
		GPUStandard: i(0), GPUPremium: i(0), MaxWorkspaces: i(2),
		ScratchBytes: i64(20 * GiB), HomeBytes: i64(10 * GiB),
	}
}

// DirectAccess describes permanent eligibility, not remaining capacity. Holds,
// resource limits, per-model placement and temporary grants are checked later.
func (a *Account) DirectAccess(pool model.PoolID) bool {
	return pool == model.PoolCPU || a.GPUCards(pool).Base > 0
}

// AdmissionInput is everything the decision needs. The store loads it inside
// the same transaction that will write the reservation.
type AdmissionInput struct {
	Subject       model.Subject
	Home          model.Home
	Account       *Account
	Grants        []model.Grant
	Pools         map[model.PoolID]model.Pool
	TemplatePool  model.PoolID
	TemplateOK    bool
	Spec          model.Spec
	WorkspaceID   uuid.UUID
	AddsWorkspace bool
	// GrantLive maps grant id to the number of live reservations and committed
	// builds currently consuming it.
	GrantLive map[uuid.UUID]int
	Now       time.Time
}

// Decision is the outcome of an admission check.
type Decision struct {
	Allow    bool
	GrantID  *uuid.UUID
	Err      *model.Error
	Warnings []string
	// Effective is the ledger view the decision was made against. When a grant
	// applies it carries the grant's headroom, so the caller must reserve
	// against this account rather than the raw one.
	Effective *Account
}

// WorkspaceReadiness must hold for both new starts and retries of a known build.
// The latter do not compete again for already reserved capacity.
func WorkspaceReadiness(subject model.Subject, home model.Home) *model.Error {
	if subject.Status != model.AccountActive {
		return model.NewError(model.CodeAccessDenied,
			"the account is suspended").
			WithDetail("reason", "account_suspended")
	}
	if home.Status != model.HomeReady || !home.Configured() {
		e := model.NewError(model.CodeHomeNotReady,
			"the personal home is not ready for workspace start")
		switch {
		case home.Status == model.HomeNotConfigured:
			e.Details = map[string]any{"reason": "not_configured"}
		case home.Status == model.HomeProvisioning:
			e.Details = map[string]any{"reason": "provisioning"}
		case home.Status == model.HomeFailed:
			e.Details = map[string]any{"reason": "failed"}
			e.Retryable = true
		case home.Status == model.HomeSuspended:
			e.Details = map[string]any{"reason": "suspended"}
		default:
			e.Details = map[string]any{"reason": "quota_not_configured"}
		}
		return e
	}
	return nil
}

// Evaluate applies the contract formula:
//
//	authenticated ∧ active ∧ home ready ∧ pool open ∧ (base ∨ grant) ∧ quota ∧ bounds
//
// The order is deliberate: it produces the most useful error first (storage
// before approval, approval before quota) so the UI can explain what to fix.
func Evaluate(in AdmissionInput) Decision {
	if !in.TemplateOK {
		return deny(model.NewError(model.CodeAccessDenied,
			"this template is not approved for lab workspaces").
			WithDetail("reason", "template_not_allowed"))
	}
	if err := WorkspaceReadiness(in.Subject, in.Home); err != nil {
		return deny(err)
	}
	pool, ok := in.Pools[in.TemplatePool]
	if !ok {
		return deny(model.NewError(model.CodeValidationFailed,
			"the workspace maps to an unknown pool").
			WithDetail("pool", string(in.TemplatePool)))
	}
	if err := in.Spec.Validate(); err != nil {
		return deny(model.NewError(model.CodeValidationFailed, "%s", err.Error()))
	}
	derived, err := model.PoolFor(in.Spec)
	if err != nil {
		return deny(model.NewError(model.CodeValidationFailed, "%s", err.Error()))
	}
	if derived != in.TemplatePool {
		return deny(model.NewError(model.CodeValidationFailed,
			"the requested spec does not belong to the template pool").
			WithDetail("pool", string(in.TemplatePool)).
			WithDetail("derived_pool", string(derived)))
	}
	if !pool.Open {
		e := model.NewError(model.CodeNoCapacity, "resource pool %s is not open", pool.ID)
		if pool.ClosedReason != "" {
			e.WithDetail("closed_reason", pool.ClosedReason)
		}
		return deny(e)
	}

	// Use the permanent budget first. Legacy absolute pool grants cap total
	// concurrency. Model-specific and extra grants need not be consumed when
	// the requested allocation fits without them.
	warnings := []string{}
	direct := in.Account.DirectAccess(in.TemplatePool)
	baseFits := direct && in.Account.CheckReserve(in.Spec, in.AddsWorkspace) == nil
	grantID, grantSpec, tierGrant, extraGrant, gerr := selectGrant(in, &warnings, baseFits)
	if !direct && grantID == nil {
		if gerr != nil {
			return deny(gerr)
		}
		return deny(model.NewError(model.CodeApprovalRequired,
			"an approved grant is required for pool %s", in.TemplatePool).
			WithDetail("reason", "no_grant").
			WithDetail("pool", string(in.TemplatePool)))
	}

	// A grant raises the ceiling by its own max spec for the duration of the
	// grant; it never raises it to infinity.
	acct := in.Account
	if grantID != nil && extraGrant {
		acct = in.Account.WithGPUHeadroom(grantSpec)
	} else if grantID != nil && !tierGrant {
		// Legacy type-specific grants keep their historical full-spec headroom.
		acct = in.Account.WithHeadroom(grantSpec)
	}
	if err := acct.CheckReserve(in.Spec, in.AddsWorkspace); err != nil {
		return deny(err)
	}
	if err := acct.checkInvariant(); err != nil {
		return deny(err)
	}

	if grantID != nil {
		if e := checkGrantConcurrency(*grantID, in); e != nil {
			return deny(e)
		}
	}
	return Decision{Allow: true, GrantID: grantID, Warnings: warnings, Effective: acct}
}

// selectGrant finds a usable grant. When a grant exists for the pool but is
// unusable, it reports the specific reason (expired, revoked, not yet valid,
// spec too large) instead of a generic approval error.
func selectGrant(in AdmissionInput, warnings *[]string, baseFits bool) (*uuid.UUID, model.Spec, bool, bool, *model.Error) {
	var faulty *model.Error
	for _, g := range in.Grants {
		if g.SubjectID != in.Subject.CoderUserID || g.Pool != in.TemplatePool || (baseFits && g.GPUScope != "tier") {
			continue
		}
		ok, reason := g.Covers(in.Subject.CoderUserID, in.TemplatePool, in.Spec, &in.WorkspaceID, in.Now)
		if ok {
			id := g.ID
			if rem := g.ValidUntil.Sub(in.Now); rem > 0 && rem < time.Hour {
				*warnings = append(*warnings, "grant_expires_soon")
			}
			return &id, g.MaxSpec, g.GPUScope == "tier", g.GPUScope == "tier_extra", nil
		}
		switch reason {
		case "grant_expired":
			faulty = model.NewError(model.CodeGrantExpired, "the grant for this pool has expired").
				WithDetail("grant_id", g.ID.String())
		case "grant_revoked":
			faulty = model.NewError(model.CodeGrantRevoked, "the grant for this pool was revoked").
				WithDetail("grant_id", g.ID.String())
		case "grant_not_yet_valid":
			faulty = model.NewError(model.CodeApprovalRequired, "the grant is not effective yet").
				WithDetail("reason", "grant_not_yet_valid").
				WithDetail("grant_id", g.ID.String())
		case "grant_spec_exceeded":
			faulty = model.NewError(model.CodeQuotaExceeded, "the requested spec exceeds the grant").
				WithDetail("reason", "grant_spec_exceeded").
				WithDetail("grant_id", g.ID.String())
		case "grant_exhausted":
			faulty = model.NewError(model.CodeApprovalRequired, "the grant has no remaining uses").
				WithDetail("reason", "grant_exhausted").
				WithDetail("grant_id", g.ID.String())
		}
	}
	if faulty != nil {
		return nil, model.Spec{}, false, false, faulty
	}
	return nil, model.Spec{}, false, false, nil
}

// checkGrantConcurrency enforces the grant's concurrent-use bound using the
// live reservation count supplied by the store inside the same transaction.
func checkGrantConcurrency(grantID uuid.UUID, in AdmissionInput) *model.Error {
	for _, g := range in.Grants {
		if g.ID != grantID {
			continue
		}
		if g.MaxConcurrent <= 0 {
			return model.NewError(model.CodeConflict, "grant has no concurrency bound")
		}
		live := in.GrantLive[grantID]
		if g.GPUScope == "tier" {
			// A tier grant's count is the account/pool total cap, including
			// cards held by an older grant or an already-running workspace.
			used := in.Account.GPUCards(g.Pool).Held()
			if used+in.Spec.GPUStandard+in.Spec.GPUPremium > g.MaxConcurrent {
				return model.NewError(model.CodeQuotaExceeded,
					"the grant would exceed its account GPU-card limit").
					WithDetail("reason", "grant_concurrency").
					WithDetail("grant_id", grantID.String()).
					WithDetail("max_concurrent", g.MaxConcurrent).
					WithDetail("in_use", used)
			}
			return nil
		}
		if live >= g.MaxConcurrent {
			return model.NewError(model.CodeQuotaExceeded,
				"the grant has reached its concurrent workspace limit").
				WithDetail("reason", "grant_concurrency").
				WithDetail("grant_id", grantID.String()).
				WithDetail("max_concurrent", g.MaxConcurrent).
				WithDetail("in_use", live)
		}
	}
	return nil
}

func deny(e *model.Error) Decision { return Decision{Allow: false, Err: e} }

func i(v int) *int       { return &v }
func i64(v int64) *int64 { return &v }
