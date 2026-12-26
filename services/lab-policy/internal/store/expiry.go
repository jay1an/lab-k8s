package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// The candidate query and the locked check intentionally share this predicate.
// A partial scan, an unresolved sibling (including a listed succeeded Pod), or
// a newer generation in the same workspace must hold the capacity. Do this
// before LIMIT so blocked workspaces cannot starve the rest of the queue.
const reclaimableReservation = `
	r.state IN ('RESERVED','COMMITTED')
	AND NOT EXISTS (
	    SELECT 1 FROM observations held
	    WHERE held.reservation_id=r.id AND held.kind='pod'
	      AND (held.state NOT IN ('missing','failed') OR NOT held.list_complete))
	AND EXISTS (
	    SELECT 1 FROM observations o
	    JOIN workspace_bindings b ON b.workspace_id=o.workspace_id
	      AND b.coder_user_id=o.coder_user_id AND b.namespace=o.namespace
	      AND b.reservation_id=o.reservation_id AND b.build_id=o.build_id AND b.spec_revision=o.spec_revision
	    WHERE o.reservation_id=r.id AND o.workspace_id=r.workspace_id
	      AND o.coder_user_id=r.subject_id AND o.build_id=r.build_id AND o.spec_revision=r.spec_revision
	      AND o.kind='pod' AND o.object_uid<>'' AND o.scan_id IS NOT NULL
	      AND o.state IN ('missing','failed') AND o.list_complete AND o.source='kubernetes'
	      AND o.observed_at>=r.created_at
	      AND o.observed_at=(SELECT max(o2.observed_at) FROM observations o2
	                         WHERE o2.workspace_id=r.workspace_id AND o2.kind='pod'))`

// ExpireReservations counts actual transitions only. Age alone is never
// evidence that an instance was stopped.
func (s *PG) ExpireReservations(ctx context.Context, now time.Time, limit int) (int, error) {
	if limit <= 0 {
		limit = 100
	}
	rows, err := s.pool.Query(ctx, `SELECT r.id FROM reservations r WHERE `+reclaimableReservation+`
		ORDER BY r.created_at,r.id LIMIT $1`, limit)
	if err != nil {
		return 0, err
	}
	// CollectRows checks the final reader error and closes the cursor before
	// taking any owner locks, including with a single database connection.
	ids, err := pgx.CollectRows(rows, pgx.RowTo[uuid.UUID])
	if err != nil {
		return 0, err
	}
	released := 0
	for _, id := range ids {
		changed, err := s.releaseByEvidence(ctx, id, now)
		if err != nil {
			return released, err
		}
		if changed {
			released++
		}
	}
	return released, nil
}

func canReclaimTx(ctx context.Context, tx pgx.Tx, id uuid.UUID) (bool, error) {
	var eligible bool
	err := tx.QueryRow(ctx, `SELECT EXISTS (SELECT FROM reservations r WHERE r.id=$1 AND `+reclaimableReservation+`)`, id).Scan(&eligible)
	return eligible, err
}

func (s *PG) releaseByEvidence(ctx context.Context, id uuid.UUID, now time.Time) (bool, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return false, err
	}
	defer tx.Rollback(ctx)
	r, err := lockedReservationTx(ctx, tx, id)
	if errors.Is(err, ErrNotFound) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	eligible, err := canReclaimTx(ctx, tx, id)
	if err != nil || !eligible {
		return false, err
	}
	if _, err := releaseReservationTx(ctx, tx, r, now, releaseEvidence{reason: model.ReleaseReclaimed}); err != nil {
		return false, err
	}
	if err := tx.Commit(ctx); err != nil {
		return false, err
	}
	return true, nil
}
