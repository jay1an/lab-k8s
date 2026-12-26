package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

// SubjectPatch is a partial administrator update.
type SubjectPatch struct {
	Tier   *model.Tier
	Status *model.AccountStatus
	Budget *model.Budget
	Reason string
}

func equalGPUQuota(a, b *int) bool {
	return a == b || a != nil && b != nil && *a == *b
}

// UpdateSubject applies an administrator change and audits the before/after.
func (s *PG) UpdateSubject(ctx context.Context, id, actor uuid.UUID, p SubjectPatch, now time.Time) (*model.Subject, *engine.Account, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, nil, err
	}
	defer tx.Rollback(ctx)
	var sub model.Subject
	err = tx.QueryRow(ctx, `SELECT `+subjectCols+` FROM subjects WHERE coder_user_id=$1 FOR UPDATE`, id).
		Scan(&sub.CoderUserID, &sub.Username, &sub.DisplayName, &sub.Tier, &sub.IsAdmin, &sub.Status)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil, ErrNotFound
	}
	if err != nil {
		return nil, nil, err
	}
	var home *model.Home
	control, err := readStudentControl(ctx, tx, id)
	if err != nil {
		return nil, nil, err
	}
	if control.retiring {
		return nil, nil, studentConflict("student_retired")
	}
	managed := control.managed
	var oldHomeTarget *int64
	var acct *engine.Account
	if p.Budget != nil {
		home, err = loadHomeTx(ctx, tx, id)
		if err != nil {
			return nil, nil, err
		}
		acct, err = loadAccountTx(ctx, tx, id)
		if err != nil {
			return nil, nil, err
		}
		oldHomeTarget = acct.Limits.HomeBytes
	}
	// Keep one writer for GPU entitlements. An older admin tab must not
	// accidentally replace the new selection while changing CPU or storage.
	if managed && ((p.Tier != nil && *p.Tier != sub.Tier) || (p.Budget != nil &&
		(!equalGPUQuota(p.Budget.GPUStandard, acct.Limits.GPUStandard) || !equalGPUQuota(p.Budget.GPUPremium, acct.Limits.GPUPremium)))) {
		return nil, nil, studentConflict("student_changed")
	}
	old := map[string]any{"tier": sub.Tier, "status": sub.Status}
	if p.Tier != nil {
		if !p.Tier.Valid() {
			return nil, nil, model.NewError(model.CodeValidationFailed, "invalid tier")
		}
		sub.Tier = *p.Tier
	}
	if p.Status != nil {
		if managed && *p.Status != sub.Status && *p.Status == model.AccountSuspended {
			var activity StudentActivity
			if err = tx.QueryRow(ctx, `SELECT `+studentActivity+` FROM student_services p WHERE p.owner_id=$1`, id).Scan(
				&activity.Workspace, &activity.Training, &activity.GPUHeld); err != nil {
				return nil, nil, err
			}
			if activity.busy() {
				return nil, nil, studentConflict("student_busy")
			}
		}
		if *p.Status != model.AccountActive && *p.Status != model.AccountSuspended {
			return nil, nil, model.NewError(model.CodeValidationFailed, "invalid status")
		}
		sub.Status = *p.Status
	}
	if _, err := tx.Exec(ctx, `UPDATE subjects SET tier=$2, status=$3, updated_at=$4 WHERE coder_user_id=$1`,
		id, sub.Tier, sub.Status, now); err != nil {
		return nil, nil, err
	}
	var resizeTask *uuid.UUID
	if p.Budget != nil {
		homeBytes := p.Budget.HomeBytes
		if home != nil && home.Configured() && homeBytes == nil {
			// An omitted field in a PATCH is not permission to remove the hard
			// limit; only an explicit positive target can change it.
			homeBytes = oldHomeTarget
			if homeBytes == nil {
				homeBytes = home.HardLimitBytes
			}
		}
		if home != nil && homeBytes != nil &&
			(oldHomeTarget == nil || *homeBytes != *oldHomeTarget || home.Status == model.HomeFailed) {
			resizeTask, err = prepareHomeTargetTx(ctx, tx, id, homeBytes, now)
			if err != nil {
				return nil, nil, err
			}
		}
		p.Budget.HomeBytes = homeBytes
		if _, err := tx.Exec(ctx, `UPDATE budgets SET cpu_millicores=$2, memory_bytes=$3, gpu_standard=$4,
			gpu_premium=$5, max_workspaces=$6, scratch_bytes=$7, home_bytes=$8, updated_at=$9
			WHERE coder_user_id=$1`,
			id, p.Budget.CPUMillicores, p.Budget.MemoryBytes, p.Budget.GPUStandard, p.Budget.GPUPremium,
			p.Budget.MaxWorkspaces, p.Budget.ScratchBytes, p.Budget.HomeBytes, now); err != nil {
			return nil, nil, err
		}
	}
	newState := map[string]any{"tier": sub.Tier, "status": sub.Status}
	if p.Budget != nil {
		newState["budget"] = p.Budget
	}
	if _, err := tx.Exec(ctx, `UPDATE ledger SET revision=revision+1, updated_at=$2
		WHERE coder_user_id=$1`, id, now); err != nil {
		return nil, nil, err
	}
	action := "user.tier.update"
	if p.Budget != nil {
		action = "user.budget.update"
	}
	if resizeTask != nil {
		action = "home.resize.request"
		newState["home_task_id"] = resizeTask
		newState["home_target_bytes"] = p.Budget.HomeBytes
	}
	if p.Status != nil {
		action = "user.status.update"
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: action, ActorID: actor, SubjectID: &id, ResourceType: "subject",
		ResourceID: id.String(), Decision: "info", Reason: p.Reason,
		OldState: old, NewState: newState, OccurredAt: now,
	}); err != nil {
		return nil, nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, nil, err
	}
	acct, err = s.GetAccount(ctx, id)
	return &sub, acct, err
}
