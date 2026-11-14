package store

import (
	"context"
	"errors"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// latestLiveTx returns the newest reservation that still holds capacity for a
// workspace, whether it is only reserved or already committed. A workspace can
// hold one at a time; a superseded attempt is released when a new build takes
// over.
func latestLiveTx(ctx context.Context, tx pgx.Tx, workspaceID uuid.UUID) (*model.Reservation, error) {
	var id uuid.UUID
	err := tx.QueryRow(ctx, `SELECT id FROM reservations
		WHERE workspace_id=$1 AND state IN ('RESERVED','COMMITTED')
		ORDER BY created_at DESC LIMIT 1 FOR UPDATE`, workspaceID).Scan(&id)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	return getReservationTx(ctx, tx, id)
}
