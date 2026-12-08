package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
)

type WorkspaceExtraLease struct {
	Cards      int
	ValidUntil time.Time
	State      string
}

func (s *PG) WorkspaceExtraLease(ctx context.Context, workspace, owner uuid.UUID, now time.Time) (*WorkspaceExtraLease, error) {
	var out WorkspaceExtraLease
	var state string
	err := s.pool.QueryRow(ctx, `SELECT r.extra_gpu_cards,g.valid_until,r.state
		FROM reservations r JOIN grants g ON g.id=r.grant_id
		WHERE r.workspace_id=$1 AND r.subject_id=$2 AND g.gpu_scope='tier_extra'
		ORDER BY r.created_at DESC LIMIT 1`, workspace, owner).Scan(&out.Cards, &out.ValidUntil, &state)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	if state != "RESERVED" && state != "COMMITTED" {
		out.State = "released"
	} else if now.Before(out.ValidUntil) {
		out.State = "active"
	} else {
		out.State = "expired"
	}
	return &out, nil
}
