package store

import (
	"context"

	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// The caller already holds the subject and request locks. Never assume a
// workspace grant and a training approval draw on the same allowance.
func checkWorkspaceGrant(ctx context.Context, tx pgx.Tx, g *model.Grant, in ApproveInput) error {
	if g.GPUScope == model.TrainingGrant {
		return nil
	}
	if err := checkGPUModel(ctx, tx, g.Pool, g.MaxSpec); err != nil {
		return err
	}
	if g.GPUScope == "tier_extra" {
		if err := checkExtraCapacity(ctx, tx, g.SubjectID, g.Pool, g.MaxSpec.GPUStandard+g.MaxSpec.GPUPremium); err != nil {
			return err
		}
	}
	if g.GPUScope == "tier" || in.GPULimitChange != nil {
		if err := legacyApprovalLimit(ctx, tx, g, in); err != nil {
			return err
		}
	}
	if g.GPUScope != "tier" && g.GPUScope != "tier_extra" {
		return nil
	}

	var overlap bool
	err := tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM grants
       WHERE subject_id=$1 AND pool_id=$2 AND gpu_scope=$3
       AND revoked_at IS NULL AND valid_from < $5 AND valid_until > $4)`,
		g.SubjectID, g.Pool, g.GPUScope, g.ValidFrom, g.ValidUntil).Scan(&overlap)
	if err != nil {
		return err
	}
	if overlap {
		return model.NewError(model.CodeConflict, "a grant for the same scope already overlaps this validity window")
	}
	return nil
}

// Pre-registration accounts could explicitly raise a permanent GPU ceiling
// while approving a workspace. An operator-managed student has one writer for
// this limit: EditServices updates the tier, budget and service plan together.
func legacyApprovalLimit(ctx context.Context, tx pgx.Tx, g *model.Grant, in ApproveInput) error {
	change := in.GPULimitChange
	if g.GPUTier == "" || (change != nil && change.Pool != g.Pool) {
		return model.NewError(model.CodeValidationFailed, "gpu_limit_change pool does not match this GPU request")
	}
	column := "gpu_standard"
	if g.Pool == model.PoolGPUPremium {
		column = "gpu_premium"
	}
	var configured *int
	if err := tx.QueryRow(ctx, `SELECT `+column+` FROM budgets WHERE coder_user_id=$1 FOR UPDATE`, g.SubjectID).Scan(&configured); err != nil {
		return err
	}

	if configured == nil {
		return model.NewError(model.CodeConflict, "GPU account limit is not configured").WithDetail("reason", "gpu_limit_changed")
	}
	current := *configured
	required := g.MaxSpec.GPUStandard + g.MaxSpec.GPUPremium
	if change == nil && required <= current {
		return nil
	}
	conflict := func(reason, message string) *model.Error {
		return model.NewError(model.CodeConflict, "%s", message).
			WithDetail("reason", reason).WithDetail("pool", string(g.Pool)).
			WithDetail("current", current).WithDetail("required", required)
	}
	control, err := readStudentControl(ctx, tx, g.SubjectID)
	if err != nil {
		return err
	}
	if control.managed {
		return conflict("student_gpu_managed", "permanent GPU access is managed through student services")
	}
	if change == nil {
		return conflict("gpu_limit_required", "GPU account limit is insufficient; explicitly adjust the limit before approval").
			WithDetail("account_limit_cards", current).WithDetail("approved_gpu_count", required).
			WithDetail("legacy_reason", "approved_gpu_count_exceeds_account_limit")
	}
	if change.Expected != current {
		return conflict("gpu_limit_changed", "GPU account limit changed concurrently")
	}
	if change.Desired < 0 || change.Desired > model.MaxGPUCount {
		return model.NewError(model.CodeValidationFailed, "gpu_limit_change desired is out of range")
	}
	if change.Desired != max(current, required) {
		return conflict("gpu_limit_required", "gpu_limit_change must select the minimal legal new limit").WithDetail("desired", change.Desired)
	}
	if change.Desired == current {
		return nil
	}
	if _, err := tx.Exec(ctx, `UPDATE budgets SET `+column+`=$2, updated_at=$3 WHERE coder_user_id=$1`, g.SubjectID, change.Desired, in.Now); err != nil {
		return err
	}
	return appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "user.gpu_limit.update", ActorID: in.ActorID, SubjectID: &g.SubjectID,
		ResourceType: "budget", ResourceID: string(g.Pool), Decision: "allow", Reason: in.Reason,
		OldState:   map[string]any{"pool": string(g.Pool), "limit": current},
		NewState:   map[string]any{"pool": string(g.Pool), "limit": change.Desired, "required": required, "valid_until": g.ValidUntil},
		OccurredAt: in.Now,
	})
}
