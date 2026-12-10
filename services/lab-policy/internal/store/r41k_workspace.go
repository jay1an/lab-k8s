package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
)

type WorkspaceExtraLease struct {
	BaseCards  int
	Cards      int
	ValidUntil *time.Time
	State      string
}

// WorkspaceExtraLease returns the GPU allocation attached to the current build,
// split into base and borrowed cards. Base-only builds return Extra=0/nil until.
func (s *PG) WorkspaceExtraLease(ctx context.Context, workspace, owner uuid.UUID, now time.Time) (*WorkspaceExtraLease, error) {
	var out WorkspaceExtraLease
	var total, extra int
	var state string
	var until *time.Time
	err := s.pool.QueryRow(ctx, `SELECT r.gpu_standard+r.gpu_premium,r.extra_gpu_cards,r.state,g.valid_until
		FROM reservations r
		JOIN workspace_bindings b ON b.workspace_id=r.workspace_id AND b.coder_user_id=r.subject_id
		  AND b.build_id=r.build_id
		LEFT JOIN grants g ON g.id=r.grant_id AND g.gpu_scope='tier_extra'
		WHERE r.workspace_id=$1 AND r.subject_id=$2 AND r.state IN ('RESERVED','COMMITTED')
		ORDER BY b.spec_revision DESC, r.created_at DESC LIMIT 1`, workspace, owner).Scan(&total, &extra, &state, &until)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	out.Cards, out.BaseCards, out.ValidUntil = extra, total-extra, until
	if out.Cards > 0 {
		switch {
		case state != "RESERVED" && state != "COMMITTED":
			out.State = "released"
		case until != nil && now.Before(*until):
			out.State = "active"
		default:
			out.State = "expired"
		}
	}
	return &out, nil
}
