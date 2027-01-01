package store

import (
	"context"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// GPULimitChange is a compare-and-set for older, manually managed accounts.
type GPULimitChange struct {
	Pool     model.PoolID
	Expected int
	Desired  int
}

type ApproveInput struct {
	RunSeconds     int
	RequestID      uuid.UUID
	GPUCount       int
	ActorID        uuid.UUID
	ValidFrom      time.Time
	ValidUntil     time.Time
	Reason         string
	Now            time.Time
	GPULimitChange *GPULimitChange
}

// ApproveRequest issues a grant in one transaction. Concurrent duplicate
// approvals cannot both win because the request row is locked and re-checked.
func (s *PG) ApproveRequest(ctx context.Context, in ApproveInput) (*model.AccessRequest, *model.Grant, error) {
	if !in.ValidUntil.After(in.ValidFrom) {
		return nil, nil, model.NewError(model.CodeValidationFailed, "valid_until must be after valid_from")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, nil, err
	}
	defer tx.Rollback(ctx)

	subject, r, err := lockRequest(ctx, tx, in.RequestID)
	if err != nil {
		return nil, nil, err
	}
	if r.Status != model.RequestPending {
		return nil, nil, model.NewError(model.CodeConflict, "request is not pending").
			WithDetail("status", string(r.Status))
	}
	if r.SubjectID == in.ActorID {
		return nil, nil, model.NewError(model.CodeAccessDenied, "administrators cannot approve their own request").
			WithDetail("reason", "self_approval")
	}
	if err := checkRequestAccess(ctx, tx, r.SubjectID, subject.Status, r.GPUScope); err != nil {
		return nil, nil, err
	}
	g, err := requestedGrant(in, r, *subject)
	if err != nil {
		return nil, nil, err
	}
	if err = checkWorkspaceGrant(ctx, tx, g, in); err != nil {
		return nil, nil, err
	}
	approved, err := recordApproval(ctx, tx, in, r, g)
	if err != nil {
		return nil, nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, nil, err
	}
	return approved, g, nil
}

// Return the persisted timestamps and request status from these same writes.
// No further read is needed once the decision has been committed.
func recordApproval(ctx context.Context, tx pgx.Tx, in ApproveInput, r *model.AccessRequest, g *model.Grant) (*model.AccessRequest, error) {
	if err := tx.QueryRow(ctx, `
		INSERT INTO grants (id, subject_id, request_id, pool_id, max_cpu, max_memory, max_gpu_standard,
			max_gpu_premium, gpu_type_id, max_scratch, max_uses, max_concurrent, workspace_id, valid_from, valid_until, created_by, created_at, gpu_scope, run_seconds)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19) RETURNING valid_from, valid_until, created_at`,
		g.ID, g.SubjectID, g.RequestID, g.Pool, g.MaxSpec.CPUMillicores, g.MaxSpec.MemoryBytes,
		g.MaxSpec.GPUStandard, g.MaxSpec.GPUPremium, g.MaxSpec.GPUTypeID, g.MaxSpec.ScratchBytes, g.MaxUses, g.MaxConcurrent,
		g.WorkspaceID, g.ValidFrom, g.ValidUntil, g.CreatedBy, g.CreatedAt, g.GPUScope, g.RunSeconds).Scan(&g.ValidFrom, &g.ValidUntil, &g.CreatedAt); err != nil {
		return nil, err
	}
	approved, err := scanRequest(tx.QueryRow(ctx, `UPDATE access_requests SET status='APPROVED', decision_actor=$2, decision_reason=$3,
		decided_at=$4, grant_id=$5, updated_at=$4 WHERE id=$1 RETURNING `+requestCols, r.ID, in.ActorID, in.Reason, in.Now, g.ID))
	if err != nil {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE ledger SET revision=revision+1, updated_at=$2
		WHERE coder_user_id=$1`, r.SubjectID, in.Now); err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "request.approve", ActorID: in.ActorID, SubjectID: &r.SubjectID, ResourceType: "access_request",
		ResourceID: r.ID.String(), Decision: "allow", Reason: in.Reason,
		OldState: map[string]any{"status": "PENDING"},
		NewState: map[string]any{"status": "APPROVED", "grant_id": g.ID, "valid_until": g.ValidUntil, "scope": g.GPUScope, "run_seconds": g.RunSeconds},
		GrantID:  &g.ID, OccurredAt: in.Now,
	}); err != nil {
		return nil, err
	}
	return approved, nil
}

// requestedGrant computes the exact spec and window once. Capacity, overlap,
// budget checks and the audit record must all use these effective values.
func requestedGrant(in ApproveInput, r *model.AccessRequest, subject model.Subject) (*model.Grant, error) {
	if r.GPUScope == model.TrainingGrant {
		if err := validateTrainingApproval(in, r, subject); err != nil {
			return nil, err
		}
	} else if in.RunSeconds != 0 {
		return nil, model.NewError(model.CodeValidationFailed, "only a training approval has a run budget")
	}
	tier := model.GPUTierForPool(r.Pool)
	extra := r.GPUScope == "tier_extra"
	if in.GPULimitChange != nil && (extra || tier == "") {
		return nil, model.NewError(model.CodeValidationFailed, "a temporary grant cannot change the permanent GPU budget")
	}
	requested := r.Spec.GPUStandard + r.Spec.GPUPremium
	count := in.GPUCount
	if count == 0 {
		count = requested
	}
	if count < 0 || count > requested || (tier != "" && count == 0) {
		return nil, model.NewError(model.CodeValidationFailed, "approved gpu_count must be between 1 and the requested count")
	}
	// A partial approval must describe an actual training shape too.
	// Two plus two cards on a certified pair does not imply three.
	if r.GPUScope == model.TrainingGrant {
		if err := supportedTrainingCount(tier, count); err != nil {
			return nil, err
		}
	}
	spec := r.Spec
	if tier != "" {
		// Also narrow older model-specific requests. Their CPU, memory
		// and GPU type are retained, not the original unapproved card count.
		spec.GPUStandard, spec.GPUPremium = 0, 0
		if r.Pool == model.PoolGPUPremium {
			spec.GPUPremium = count
		} else {
			spec.GPUStandard = count
		}
	}
	uses, concurrency := 1, 1
	if extra || r.GPUScope == "tier" {
		// Tier grants are bounded by time and live cards, not reservation count.
		uses, concurrency = 1<<30, count
	}
	until := in.ValidUntil
	if r.GPUScope != model.TrainingGrant {
		if end := in.ValidFrom.Add(time.Duration(r.DurationSeconds) * time.Second); end.Before(until) {
			until = end
		}
	}
	return &model.Grant{
		ID: uuid.New(), GPUTier: tier, SubjectID: r.SubjectID, RequestID: r.ID, Pool: r.Pool,
		MaxSpec: spec, GPUScope: r.GPUScope, MaxUses: uses, MaxConcurrent: concurrency, WorkspaceID: r.WorkspaceID,
		ValidFrom: in.ValidFrom, ValidUntil: until, CreatedBy: in.ActorID, CreatedAt: in.Now, RunSeconds: in.RunSeconds,
	}, nil
}
