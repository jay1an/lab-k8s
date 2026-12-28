package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// SubjectPatch is a partial administrator update of a previously read member.
type SubjectPatch struct {
	ExpectedRevision string
	Tier             *model.Tier
	Status           *model.AccountStatus
	Limits           model.BudgetEdit
	Reason           string
}

func equalGPUQuota(a, b *int) bool {
	return a == b || a != nil && b != nil && *a == *b
}

// UpdateSubject serializes the comparison, disk scheduling, account edit and
// audit in a single transaction. No activity or ledger revision is used as
// a substitute for the version the administrator actually saw.
func (s *PG) UpdateSubject(ctx context.Context, id, actor uuid.UUID, p SubjectPatch, now time.Time) error {
	if p.ExpectedRevision == "" {
		return model.NewError(model.CodeConflict, "reload the member settings before editing").
			WithDetail("reason", "settings_revision_required")
	}
	if (p.Limits != nil && len(p.Limits) == 0) || (p.Limits == nil && p.Tier == nil && p.Status == nil) {
		return model.NewError(model.CodeValidationFailed, "missing settings to update")
	}
	if p.Tier != nil && !p.Tier.Valid() {
		return model.NewError(model.CodeValidationFailed, "invalid tier")
	}
	if p.Status != nil && *p.Status != model.AccountActive && *p.Status != model.AccountSuspended {
		return model.NewError(model.CodeValidationFailed, "invalid status")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	sub, err := scanSubject(tx.QueryRow(ctx, `SELECT `+subjectReadCols+` FROM subjects s WHERE s.coder_user_id=$1 FOR UPDATE OF s`, id))
	if err != nil {
		return err
	}
	control, err := readStudentControl(ctx, tx, id)
	if err != nil {
		return err
	}
	if control.retiring {
		return studentConflict("student_retired")
	}
	var before model.Budget
	err = tx.QueryRow(ctx, `SELECT `+budgetReadCols+` FROM budgets b JOIN ledger l USING (coder_user_id)
        WHERE b.coder_user_id=$1 FOR UPDATE OF l,b`, id).Scan(budgetFields(&before)...)
	if errors.Is(err, pgx.ErrNoRows) {
		return ErrNotFound
	}
	if err != nil {
		return err
	}
	revision, err := settingsRevision(*sub, before, control.managed)
	if err != nil {
		return err
	}
	if p.ExpectedRevision != revision {
		return model.NewError(model.CodeConflict, "member settings changed").
			WithDetail("reason", "settings_changed")
	}
	after, err := p.Limits.Apply(before)
	if err != nil {
		return err
	}
	// Only the student-services editor can modify managed GPU entitlements.
	if control.managed && ((p.Tier != nil && *p.Tier != sub.Tier) ||
		!equalGPUQuota(before.GPUStandard, after.GPUStandard) || !equalGPUQuota(before.GPUPremium, after.GPUPremium)) {
		return studentConflict("student_changed")
	}
	old := map[string]any{"tier": sub.Tier, "status": sub.Status}
	if p.Tier != nil {
		sub.Tier = *p.Tier
	}
	if p.Status != nil {
		if control.managed && *p.Status != sub.Status && *p.Status == model.AccountSuspended {
			var activity StudentActivity
			if err = tx.QueryRow(ctx, `SELECT `+studentActivity+` FROM student_services p WHERE p.owner_id=$1`, id).Scan(
				&activity.Workspace, &activity.Training, &activity.GPUHeld); err != nil {
				return err
			}
			if activity.busy() {
				return studentConflict("student_busy")
			}
		}
		sub.Status = *p.Status
	}
	if _, err := tx.Exec(ctx, `UPDATE subjects SET tier=$2, status=$3, updated_at=$4 WHERE coder_user_id=$1`,
		id, sub.Tier, sub.Status, now); err != nil {
		return err
	}

	newState := map[string]any{"tier": sub.Tier, "status": sub.Status}
	action := "user.tier.update"
	if p.Limits != nil {
		action = "user.budget.update"
		if _, edited := p.Limits["home_bytes"]; edited {
			task, err := editHomeTarget(ctx, tx, id, before.HomeBytes, &after, now)
			if err != nil {
				return err
			}
			if task != nil {
				action = "home.resize.request"
				newState["home_task_id"] = task
				newState["home_target_bytes"] = after.HomeBytes
			}
		}
		if _, err := tx.Exec(ctx, `UPDATE budgets SET cpu_millicores=$2, memory_bytes=$3, gpu_standard=$4,
			gpu_premium=$5, max_workspaces=$6, scratch_bytes=$7, home_bytes=$8, updated_at=$9
			WHERE coder_user_id=$1`,
			id, after.CPUMillicores, after.MemoryBytes, after.GPUStandard, after.GPUPremium,
			after.MaxWorkspaces, after.ScratchBytes, after.HomeBytes, now); err != nil {
			return err
		}
		old["budget"] = before
		newState["budget"] = after
	}
	tag, err := tx.Exec(ctx, `UPDATE ledger SET revision=revision+1, updated_at=$2 WHERE coder_user_id=$1`, id, now)
	if err != nil {
		return err
	}
	if tag.RowsAffected() != 1 {
		return ErrNotFound
	}
	if p.Status != nil {
		action = "user.status.update"
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: action, ActorID: actor, SubjectID: &id, ResourceType: "subject",
		ResourceID: id.String(), Decision: "info", Reason: p.Reason,
		OldState: old, NewState: newState, OccurredAt: now,
	}); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

func editHomeTarget(ctx context.Context, tx pgx.Tx, id uuid.UUID, previous *int64, after *model.Budget, now time.Time) (*uuid.UUID, error) {
	home, err := loadHomeTx(ctx, tx, id)
	if err != nil {
		return nil, err
	}
	// A null target must never remove an existing disk's configured limit.
	if home.Configured() && after.HomeBytes == nil {
		after.HomeBytes = previous
		if after.HomeBytes == nil {
			after.HomeBytes = home.HardLimitBytes
		}
	}
	target := after.HomeBytes
	if target == nil || (previous != nil && *target == *previous && home.Status != model.HomeFailed) {
		return nil, nil
	}
	return scheduleHomeTx(ctx, tx, home, target, false, now)
}
