package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
)

type WorkspaceExtraLease struct {
	ReservationID uuid.UUID
	GrantID       *uuid.UUID
	BaseCards     int
	Cards         int
	ValidUntil    *time.Time
	State         string
}

// WorkspaceExtraLease reads the reservation for one verified build. Passing the
// build keeps a workspace's old and new builds separate, and released rows stay
// visible as history instead of being filtered out.
func (s *PG) WorkspaceExtraLease(ctx context.Context, workspace, owner, buildID uuid.UUID, now time.Time) (*WorkspaceExtraLease, error) {
	var out WorkspaceExtraLease
	var total, extra int
	var state string
	var until *time.Time
	err := s.pool.QueryRow(ctx, `SELECT r.id,g.id,r.gpu_standard+r.gpu_premium,r.extra_gpu_cards,r.state,g.valid_until
		FROM reservations r
		LEFT JOIN grants g ON g.id=r.grant_id AND g.gpu_scope='tier_extra'
		WHERE r.workspace_id=$1 AND r.subject_id=$2 AND r.build_id=$3
		ORDER BY r.created_at DESC LIMIT 1`, workspace, owner, buildID).Scan(&out.ReservationID, &out.GrantID, &total, &extra, &state, &until)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	out.Cards, out.BaseCards, out.ValidUntil = extra, total-extra, until
	if out.Cards > 0 {
		switch {
		case state == "RELEASED" || state == "EXPIRED":
			out.State = "released"
		case until != nil && now.Before(*until):
			out.State = "active"
		default:
			out.State = "expired"
		}
	}
	return &out, nil
}
