package store

import (
	"context"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

// A grant pays only for cards above the base. The owner lock serializes
// workspace and training admission against this same combined ledger.
func extraCardsTx(ctx context.Context, tx pgx.Tx, acct *engine.Account, owner uuid.UUID, pool model.PoolID, spec model.Spec) (int, error) {
	cards := acct.GPUCards(pool)
	var priorExtra int
	if err := tx.QueryRow(ctx, `SELECT COALESCE(SUM(extra_gpu_cards),0) FROM live_card_holds
        WHERE subject_id=$1 AND pool_id=$2`, owner, pool).Scan(&priorExtra); err != nil {
		return 0, err
	}
	remaining := max(0, cards.Base-max(0, cards.Held()-priorExtra))
	return max(0, spec.GPUStandard+spec.GPUPremium-remaining), nil
}
