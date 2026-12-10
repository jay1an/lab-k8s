package store

import (
	"context"
	"time"

	"github.com/google/uuid"
)

type ExtraLeaseExpectation struct {
	BuildID       uuid.UUID
	ReservationID uuid.UUID
	SpecRevision  int64
	Namespace     string
	ExpiresAt     time.Time
}

type ExtraLeaseCheck struct {
	OwnerID        uuid.UUID `json:"owner_id"`
	WorkspaceID    uuid.UUID `json:"workspace_id"`
	BuildID        uuid.UUID `json:"build_id"`
	ReservationID  uuid.UUID `json:"reservation_id"`
	GrantID        uuid.UUID `json:"grant_id"`
	Pool           string    `json:"pool"`
	DependsOnExtra bool      `json:"depends_on_extra"`
	GPUCards       int       `json:"gpu_cards"`
	BaseLimit      int       `json:"base_limit_cards"`
	BaseUsedOther  int       `json:"base_used_other_cards"`
	ExtraCards     int       `json:"extra_cards"`
	SpecRevision   int64     `json:"spec_revision"`
	Namespace      string    `json:"namespace"`
	ExpiresAt      time.Time `json:"expires_at"`
	Action         string    `json:"action"`
	Reason         string    `json:"reason"`
}

// VerifyExtraLease is the read-only second check before W3 stops a workspace.
func (s *PG) VerifyExtraLease(ctx context.Context, owner, workspace, grantID uuid.UUID, exp ExtraLeaseExpectation, now time.Time) (*ExtraLeaseCheck, error) {
	var c ExtraLeaseCheck
	var state string
	var revoked *time.Time
	var extra, totalCards int
	err := s.pool.QueryRow(ctx, `SELECT r.subject_id,r.workspace_id,r.build_id,r.id,g.id,g.pool_id,r.state,
		g.valid_until,g.revoked_at,b.spec_revision,b.namespace,r.extra_gpu_cards,r.gpu_standard+r.gpu_premium,
		CASE WHEN g.pool_id='gpu-premium'
		  THEN COALESCE((SELECT gpu_premium FROM budgets WHERE coder_user_id=r.subject_id),0)
		  ELSE COALESCE((SELECT gpu_standard FROM budgets WHERE coder_user_id=r.subject_id),0) END
		FROM reservations r JOIN grants g ON g.id=r.grant_id
		JOIN workspace_bindings b ON b.workspace_id=r.workspace_id AND b.coder_user_id=r.subject_id AND b.build_id=r.build_id
		WHERE r.subject_id=$1 AND r.workspace_id=$2 AND g.id=$3
		ORDER BY b.spec_revision DESC LIMIT 1`, owner, workspace, grantID).
		Scan(&c.OwnerID, &c.WorkspaceID, &c.BuildID, &c.ReservationID, &c.GrantID, &c.Pool, &state,
			&c.ExpiresAt, &revoked, &c.SpecRevision, &c.Namespace, &extra, &totalCards, &c.BaseLimit)
	if err != nil {
		return nil, err
	}
	c.GPUCards, c.ExtraCards = extra, extra
	c.Action = "no_op"
	if state != "RESERVED" && state != "COMMITTED" {
		c.Reason = "reservation_not_live"
		return &c, nil
	}
	if revoked != nil {
		c.Reason = "grant_revoked"
		return &c, nil
	}
	if exp.BuildID != uuid.Nil && exp.BuildID != c.BuildID || exp.ReservationID != uuid.Nil && exp.ReservationID != c.ReservationID ||
		exp.SpecRevision != 0 && exp.SpecRevision != c.SpecRevision || exp.Namespace != "" && exp.Namespace != c.Namespace {
		c.Action, c.Reason = "stale", "candidate_stale"
		return &c, nil
	}
	if !exp.ExpiresAt.IsZero() && !exp.ExpiresAt.Equal(c.ExpiresAt) {
		if c.ExpiresAt.After(exp.ExpiresAt) {
			c.Action, c.Reason = "renewed", "grant_renewed"
		} else {
			c.Action, c.Reason = "stale", "expiry_changed"
		}
		return &c, nil
	}
	if now.Before(c.ExpiresAt) {
		c.Reason = "grant_not_expired"
		return &c, nil
	}
	var used int
	if err := s.pool.QueryRow(ctx, `SELECT COALESCE(SUM(CASE WHEN $3='gpu-premium' THEN gpu_premium ELSE gpu_standard END),0)
		FROM reservations WHERE subject_id=$1 AND state IN ('RESERVED','COMMITTED') AND id<>$2`, owner, c.ReservationID, c.Pool).Scan(&used); err != nil {
		return nil, err
	}
	c.BaseUsedOther = used
	retained, err := s.retainInBaseBatch(ctx, owner, c.Pool, c.BaseLimit, c.ReservationID, totalCards, c.GPUCards)
	if err != nil {
		return nil, err
	}
	c.DependsOnExtra = c.GPUCards > 0 && !retained
	if c.DependsOnExtra {
		c.Action, c.Reason = "stop", "depends_on_extra"
	} else {
		c.Reason = "base_capacity_available"
	}
	return &c, nil
}

// retainInBaseBatch deterministically assigns the remaining base budget to
// the expiring extra-card reservations in one account/pool. Reservations
// outside this expiring batch keep their actual base occupancy; batch members
// are allocated their full card count from the same budget, in stable order.
func (s *PG) retainInBaseBatch(ctx context.Context, owner uuid.UUID, pool string, limit int, current uuid.UUID, currentCards, currentExtra int) (bool, error) {
	if currentExtra == 0 {
		return true, nil
	}
	rows, err := s.pool.Query(ctx, `SELECT r.id, CASE WHEN $3='gpu-premium' THEN r.gpu_premium ELSE r.gpu_standard END, r.extra_gpu_cards
		FROM reservations r JOIN grants g ON g.id=r.grant_id
		WHERE r.subject_id=$1 AND r.pool_id=$2 AND r.state IN ('RESERVED','COMMITTED')
		  AND g.gpu_scope='tier_extra' AND g.revoked_at IS NULL AND g.valid_until <= now()
		ORDER BY r.created_at, r.id`, owner, pool, pool)
	if err != nil {
		return false, err
	}
	type candidate struct {
		id           uuid.UUID
		cards, extra int
	}
	cands := []candidate{}
	batchTotal, batchExtra, found := 0, 0, false
	for rows.Next() {
		var c candidate
		if err := rows.Scan(&c.id, &c.cards, &c.extra); err != nil {
			rows.Close()
			return false, err
		}
		cands = append(cands, c)
		batchTotal += c.cards
		batchExtra += c.extra
		if c.id == current {
			found = true
		}
	}
	if err := rows.Err(); err != nil {
		rows.Close()
		return false, err
	}
	rows.Close()
	var total, extra int
	if err := s.pool.QueryRow(ctx, `SELECT COALESCE(SUM(CASE WHEN $3='gpu-premium' THEN gpu_premium ELSE gpu_standard END),0),
		COALESCE(SUM(extra_gpu_cards),0) FROM reservations
		WHERE subject_id=$1 AND pool_id=$2 AND state IN ('RESERVED','COMMITTED')`, owner, pool, pool).Scan(&total, &extra); err != nil {
		return false, err
	}
	outsideBase := (total - batchTotal) - (extra - batchExtra)
	if outsideBase < 0 {
		outsideBase = 0
	}
	remaining := limit - outsideBase
	if remaining < 0 {
		remaining = 0
	}
	retained := false
	for _, c := range cands {
		if c.cards <= remaining {
			remaining -= c.cards
			if c.id == current {
				retained = true
			}
		}
	}
	if !found {
		return currentCards <= remaining, nil
	}
	return retained, nil
}
