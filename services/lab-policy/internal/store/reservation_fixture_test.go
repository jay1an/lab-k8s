package store

import (
	"context"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
)

// Used only to create intermediate ledger states in store tests. HTTP
// tests drive the full observation paths with a real workspace binding.
// CommitReservation converts a reservation into usage. Reserved and used are
// moved in the same statement pair, inside one transaction.
func (s *PG) CommitReservation(ctx context.Context, id uuid.UUID, buildID, workspaceID uuid.UUID, now time.Time) (*model.Reservation, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	r, err := lockedReservationTx(ctx, tx, id)
	if err != nil {
		return nil, err
	}
	if r.WorkspaceID != workspaceID || r.BuildID == nil || *r.BuildID != buildID {
		return nil, model.NewError(model.CodeAccessDenied, "reservation does not belong to this workspace")
	}
	switch r.State {
	case model.ReservationCommitted:
		return r, tx.Commit(ctx)
	case model.ReservationReleased, model.ReservationExpired:
		return nil, model.NewError(model.CodeConflict, "reservation is no longer active").
			WithDetail("state", string(r.State))
	}
	if err := commitReservationTx(ctx, tx, r, now); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetReservation(ctx, id)
}

// ReleaseReservation drops a RESERVED reservation. Committed capacity is
// released by the workload stop path, never here.
func (s *PG) ReleaseReservation(ctx context.Context, id uuid.UUID, reason model.ReleaseReason, now time.Time) (*model.Reservation, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	r, err := lockedReservationTx(ctx, tx, id)
	if err != nil {
		return nil, err
	}
	switch r.State {
	case model.ReservationReleased, model.ReservationExpired:
		return r, tx.Commit(ctx)
	case model.ReservationCommitted:
		return nil, model.NewError(model.CodeConflict, "a committed reservation cannot be released; stop the workspace instead")
	}
	result, err := releaseReservationTx(ctx, tx, r, now, releaseEvidence{reason: reason})
	if err != nil {
		return nil, err
	}
	return result, tx.Commit(ctx)
}
