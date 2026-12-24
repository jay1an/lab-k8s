package store

import (
	"context"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

func gpuBase(acct *engine.Account, pool model.PoolID) (limit, used int) {
	if pool == model.PoolGPUPremium {
		if acct.Limits.GPUPremium != nil {
			limit = *acct.Limits.GPUPremium
		}
		used = int(acct.Usage.GPUPremium + acct.Reserved.GPUPremium)
	} else {
		if acct.Limits.GPUStandard != nil {
			limit = *acct.Limits.GPUStandard
		}
		used = int(acct.Usage.GPUStandard + acct.Reserved.GPUStandard)
	}
	return
}

// A grant pays only for cards above the base. The owner lock serializes
// workspace and training admission against this same combined ledger.
func extraCardsTx(ctx context.Context, tx pgx.Tx, acct *engine.Account, owner uuid.UUID, pool model.PoolID, spec model.Spec) (int, error) {
	limit, used := gpuBase(acct, pool)
	var priorExtra int
	if err := tx.QueryRow(ctx, `SELECT COALESCE(SUM(extra_gpu_cards),0) FROM live_card_holds
        WHERE subject_id=$1 AND pool_id=$2`, owner, pool).Scan(&priorExtra); err != nil {
		return 0, err
	}
	remaining := max(0, limit-max(0, used-priorExtra))
	return max(0, spec.GPUStandard+spec.GPUPremium-remaining), nil
}
