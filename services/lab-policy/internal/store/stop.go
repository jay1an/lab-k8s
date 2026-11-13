package store

import (
	"context"
	"errors"
	"time"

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

// ReleaseWorkspace returns the committed capacity of a stopped or deleted
// workspace. It never touches the reservation ledger of other workspaces and
// never deletes data: Home, PVC and the binding stay.
func (s *PG) ReleaseWorkspace(ctx context.Context, workspaceID uuid.UUID, reason model.ReleaseReason, now time.Time) (*model.Reservation, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)

	r, err := latestLiveTx(ctx, tx, workspaceID)
	if err != nil {
		return nil, err
	}
	if r == nil || r.State != model.ReservationCommitted {
		return nil, ErrNotFound
	}
	acct, err := loadAccountTx(ctx, tx, r.SubjectID)
	if err != nil {
		return nil, err
	}
	if err := acct.ReleaseUsage(r.Spec, r.AddsWorkspace); err != nil {
		return nil, err
	}
	if err := writeAccountTx(ctx, tx, r.SubjectID, acct); err != nil {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE reservations SET state='RELEASED', released_at=$2,
		release_reason=$3 WHERE id=$1`, r.ID, now, reason); err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "reservation.release", ActorID: r.SubjectID, SubjectID: &r.SubjectID,
		ResourceType: "reservation", ResourceID: r.ID.String(), Decision: "info",
		Reason: string(reason), NewState: map[string]any{"state": "RELEASED", "spec": r.Spec},
		WorkspaceID: &r.WorkspaceID, OccurredAt: now,
	}); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	r.State = model.ReservationReleased
	r.ReleasedAt = &now
	r.ReleaseReason = reason
	return r, nil
}
