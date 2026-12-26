package store

import (
	"context"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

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
