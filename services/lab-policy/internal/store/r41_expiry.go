package store

import (
	"context"
	"time"

	"github.com/google/uuid"
)

type ExtraExpirationCandidate struct {
	OwnerID       uuid.UUID `json:"owner_id"`
	WorkspaceID   uuid.UUID `json:"workspace_id"`
	WorkspaceName string    `json:"workspace_name,omitempty"`
	BuildID       uuid.UUID `json:"build_id"`
	ReservationID uuid.UUID `json:"reservation_id"`
	GrantID       uuid.UUID `json:"grant_id"`
	SpecRevision  int64     `json:"spec_revision"`
	Namespace     string    `json:"namespace"`
	GPUCards      int       `json:"gpu_cards"`
	ExpiresAt     time.Time `json:"expires_at"`
}

// ExtraExpirationCandidates is the read-only snapshot W3 uses to find running
// instances whose tier_extra lease is ending. It never stops anything itself.
func (s *PG) ExtraExpirationCandidates(ctx context.Context, before time.Time) ([]ExtraExpirationCandidate, error) {
	rows, err := s.pool.Query(ctx, `SELECT r.subject_id,r.workspace_id,b.workspace_name,r.build_id,r.id,g.id,b.spec_revision,b.namespace,r.extra_gpu_cards,g.valid_until
		FROM reservations r JOIN grants g ON g.id=r.grant_id
		JOIN workspace_bindings b ON b.workspace_id=r.workspace_id AND b.coder_user_id=r.subject_id AND b.build_id=r.build_id
		WHERE r.state IN ('RESERVED','COMMITTED') AND g.gpu_scope='tier_extra'
		  AND g.revoked_at IS NULL AND g.valid_until <= $1
		ORDER BY g.valid_until, r.subject_id, r.workspace_id`, before)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []ExtraExpirationCandidate{}
	for rows.Next() {
		var c ExtraExpirationCandidate
		if err := rows.Scan(&c.OwnerID, &c.WorkspaceID, &c.WorkspaceName, &c.BuildID, &c.ReservationID, &c.GrantID, &c.SpecRevision, &c.Namespace, &c.GPUCards, &c.ExpiresAt); err != nil {
			return nil, err
		}
		out = append(out, c)
	}
	return out, rows.Err()
}
