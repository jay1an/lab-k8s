package store

import (
	"context"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

// ReserveForTest lets fixtures inspect an intermediate ledger or recreate a
// legacy build that was interrupted before registration. Production callers
// must go through AdmitWorkspace, which never exposes this intermediate state.
func (s *PG) ReserveForTest(ctx context.Context, in AdmitInput) (*model.Reservation, engine.Decision, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	defer tx.Rollback(ctx)
	r, d, err := reserveTx(ctx, tx, in)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	return r, d, tx.Commit(ctx)
}
