package store

import (
	"context"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

// Single-use requests specify a total card count and an execution budget.
// A workspace allowance or another approval cannot be stacked on top.
func validateTrainingRequest(in CreateRequestInput) error {
	tier := model.GPUTierForPool(in.Pool)
	count := in.Spec.GPUStandard + in.Spec.GPUPremium
	charge := model.Spec{GPUStandard: count}
	if tier == "premium" {
		charge = model.Spec{GPUPremium: count}
	}
	if in.WorkspaceID != nil || charge != in.Spec || in.DurationSeconds < 60 || in.DurationSeconds > 86400 || count < 1 {
		return model.NewError(model.CodeValidationFailed, "invalid training approval request")
	}
	for _, p := range model.TrainingProfiles() {
		if tier == p.GPUTier && p.MaxCards >= count {
			return nil
		}
	}
	return model.NewError(model.CodeValidationFailed, "unsupported training hardware")
}

func validateTrainingApproval(in ApproveInput, r *model.AccessRequest, subject model.Subject) error {
	if in.GPULimitChange != nil || r.WorkspaceID != nil || in.RunSeconds < 60 || int64(in.RunSeconds) > r.DurationSeconds ||
		in.ValidUntil.Sub(in.ValidFrom) > 24*time.Hour || !in.ValidUntil.After(in.Now) || subject.Status != model.AccountActive {
		return model.NewError(model.CodeValidationFailed, "training approval requires a start window and a run budget")
	}
	return nil
}

func (s *PG) TrainingAllowance(ctx context.Context, owner uuid.UUID) (*model.TrainingAllowance, error) {
	var mode string
	err := s.pool.QueryRow(ctx, `SELECT mode FROM student_training_permissions WHERE owner_id=$1`, owner).Scan(&mode)
	if err == pgx.ErrNoRows {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	return model.JobAllowance(mode), nil
}

// Test the full duration at submission (empty ledger) and placement (live
// ledger). A queue wait cannot spend the execution budget.
func (e *trainingEnv) trainDecision(spec model.Spec, job model.TrainingSpec, now time.Time, idle bool) engine.Decision {
	pool, _ := model.PoolFor(spec)
	cards := spec.GPUStandard + spec.GPUPremium
	seconds := job.Minutes * 60
	normal := *e
	normal.grants = nil
	direct := e.allowance == nil || job.Minutes <= e.allowance.MaxMinutes
	var oneTime *model.Grant
	for i := range e.grants {
		g := &e.grants[i]
		if g.Pool != pool || g.SubjectID != e.subject.CoderUserID || g.WorkspaceID != nil {
			continue
		}
		if g.GPUScope == model.TrainingGrant {
			if job.ApprovalID != nil && *job.ApprovalID == g.ID && g.StateAt(now) == model.GrantActive &&
				g.RunSeconds >= seconds && g.MaxSpec.GPUStandard+g.MaxSpec.GPUPremium >= cards {
				oneTime = g
			}
			continue
		}
		// R79 leases have an absolute end. Never shorten a job or extend a
		// lease. New job-only students have no shared GPU grants.
		if e.allowance == nil && !now.Add(time.Duration(seconds)*time.Second).After(g.ValidUntil) {
			normal.grants = append(normal.grants, *g)
		}
	}
	decision := engine.Decision{Err: model.NewError(model.CodeApprovalRequired, "request a training run").WithDetail("reason", "training_approval")}
	if direct {
		decision = normal.evaluate(spec, now, idle)
		// Transient pressure cannot turn a regular job into a charge
		// against a more valuable single-use approval.
		if decision.Allow || (!idle && oneTime != nil && normal.evaluate(spec, now, true).Allow) {
			return decision
		}
	}
	if oneTime == nil {
		return decision
	}
	// Keep all home, pool, CPU and RAM checks. This ceiling is local to the
	// task decision. Persisting usage never writes a budget or grants a workspace.
	approved := *e.account
	if pool == model.PoolGPUPremium {
		approved.Limits.GPUPremium = &oneTime.MaxSpec.GPUPremium
	} else {
		approved.Limits.GPUStandard = &oneTime.MaxSpec.GPUStandard
	}
	normal.account = &approved
	normal.grants = nil
	decision = normal.evaluate(spec, now, idle)
	if decision.Allow {
		decision.GrantID = &oneTime.ID
	}
	return decision
}

// Lock after placement, before charging capacity. The usage update and the
// immutable workload plan commit together.
func lockTrainingGrant(ctx context.Context, tx pgx.Tx, id, owner uuid.UUID, seconds int, now time.Time) (string, error) {
	g, err := scanGrant(tx.QueryRow(ctx, `SELECT `+grantColumns+` FROM grants WHERE id=$1 AND subject_id=$2 FOR UPDATE`, id, owner))
	if err != nil {
		return "", err
	}
	if g.StateAt(now) != model.GrantActive || g.WorkspaceID != nil {
		return "", pgx.ErrNoRows
	}
	if g.GPUScope == model.TrainingGrant {
		if seconds > g.RunSeconds || g.DispatchedAt != nil {
			return "", pgx.ErrNoRows
		}
	} else if now.Add(time.Duration(seconds) * time.Second).After(g.ValidUntil) {
		return "", pgx.ErrNoRows
	}
	return g.GPUScope, nil
}

func validJobGrant(g model.Grant, p *model.TrainingPlan, now time.Time) bool {
	if g.RevokedAt != nil || g.UsesConsumed != 1 || g.DispatchedAt == nil || p.Deadline == nil ||
		g.DispatchedAt.Before(g.ValidFrom) || !g.DispatchedAt.Before(g.ValidUntil) {
		return false
	}
	latest := g.DispatchedAt.Add(time.Duration(g.RunSeconds) * time.Second)
	return g.MaxSpec.GPUStandard+g.MaxSpec.GPUPremium >= p.Spec.Cards() &&
		!p.Deadline.After(latest) && now.Before(latest)
}

// Disabling training is final for pending or unused approvals. Re-enrollment
// must never silently restore a previous request. The caller holds the owner
// lock and has already checked for running or queued work.
func withdrawTrainingApprovals(ctx context.Context, tx pgx.Tx, owner, actor uuid.UUID) error {
	if _, err := tx.Exec(ctx, `UPDATE grants SET revoked_at=now(),revoke_reason='training_access_withdrawn'
        WHERE subject_id=$1 AND gpu_scope='training' AND revoked_at IS NULL AND dispatched_at IS NULL AND valid_until>now()`, owner); err != nil {
		return err
	}
	_, err := tx.Exec(ctx, `UPDATE access_requests SET status='CANCELLED',decision_actor=$2,
        decision_reason='training_access_withdrawn',decided_at=now(),updated_at=now()
        WHERE subject_id=$1 AND status='PENDING' AND gpu_scope='training'`, owner, actor)
	return err
}
