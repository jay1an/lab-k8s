package store

import (
	"context"
	"errors"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// Model-specific requests share this test at creation and approval. A
// partial decision is checked against its actual count with the owner locked.
func checkGPUModel(ctx context.Context, tx pgx.Tx, pool model.PoolID, spec model.Spec) error {
	if spec.GPUTypeID == "" {
		return nil
	}
	g, err := getGPUType(ctx, tx, spec.GPUTypeID)
	if err != nil && !errors.Is(err, ErrNotFound) {
		return err
	}
	if g == nil || !g.Schedulable || !g.WholeCard || !g.CapacityKnown || g.Available == nil ||
		*g.Available < spec.GPUStandard+spec.GPUPremium || g.Tier != model.GPUTierForPool(pool) {
		return model.NewError(model.CodeConflict, "the requested GPU type is unknown, unschedulable, or out of capacity")
	}
	return nil
}

// Check again at approval: either inventory or the member's base allowance
// may have changed while the request was pending. A partial approval can
// still fit. This is not an allocation; admission rechecks actual capacity.
func checkExtraCapacity(ctx context.Context, tx pgx.Tx, owner uuid.UUID, pool model.PoolID, count int) error {
	tier := model.GPUTierForPool(pool)
	if tier == "" || count < 1 {
		return model.NewError(model.CodeValidationFailed, "positive extra count and GPU pool required")
	}
	items, err := listGPUTypes(ctx, tx)
	if err != nil {
		return err
	}
	capacity := model.CapacityForTier(items, tier)
	// A missing inventory is not evidence of a smaller pool. Keep future
	// requests possible during observation outages, as for legacy clusters.
	if !capacity.CapacityKnown {
		return nil
	}

	var base int
	if err := tx.QueryRow(ctx, `SELECT COALESCE(CASE WHEN $2='standard' THEN gpu_standard ELSE gpu_premium END,0)
         FROM budgets WHERE coder_user_id=$1 FOR UPDATE`, owner, tier).Scan(&base); err != nil {
		return err
	}
	limit := max(0, *capacity.Total-base)
	if count > limit {
		return model.NewError(model.CodeConflict, "requested extra cards exceed installed capacity").
			WithDetail("reason", "gpu_extra_capacity").WithDetail("pool", string(pool)).
			WithDetail("max_extra", limit).WithDetail("base", base).WithDetail("total", *capacity.Total)
	}
	return nil
}
