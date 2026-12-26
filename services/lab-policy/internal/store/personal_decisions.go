package store

import (
	"context"
	"strings"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// The first approval records the exact digest and enqueues one prepare job.
// Repeated approval may read it, but must not replace the reviewer or lease.
func (s *PG) ApprovePersonalImage(ctx context.Context, imageID, actor uuid.UUID, digest, reason string, now time.Time) (*model.PersonalImage, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	p, err := lockPersonalImage(ctx, tx, imageID)
	if err != nil {
		return nil, err
	}
	if p.Status != "pending" || p.Visibility != "private" || actor == uuid.Nil || !model.ValidImageDigest(digest) || p.Digest != digest {
		return nil, model.NewError(model.CodeConflict, "image is not a private pending artifact with matching digest")
	}
	if p.ApprovedAt != nil {
		if p.ApprovedDigest != digest || p.ApprovedBy == nil {
			return nil, imageChanged()
		}
		return p, nil
	}
	if !model.ImageChecksPassed(p.Checks) {
		return nil, model.NewError(model.CodeConflict, "personal image checks are not all passing")
	}
	p, err = scanPersonalImage(tx.QueryRow(ctx, `UPDATE personal_images
        SET approved_by=$2, approved_at=$3, approved_digest=$4, reason=$5, updated_at=$3
        WHERE id=$1 RETURNING `+personalImageCols, imageID, actor, now, digest, reason))
	if err != nil {
		return nil, err
	}
	if err = queuePersonalJob(ctx, tx, p, "prepare", now); err != nil {
		return nil, err
	}
	if err = tx.Commit(ctx); err != nil {
		return nil, err
	}
	return p, nil
}

func (s *PG) PublishPersonalImage(ctx context.Context, p *model.PersonalImage, digest, reason string, now time.Time) (*model.PersonalImage, error) {
	if !p.WorkspaceReady() || !p.AllowPublic || p.Digest != digest {
		return nil, model.NewError(model.CodeConflict, "only an approved owner-consented image with matching digest may be published")
	}
	if p.Visibility == "public" {
		return p, nil
	}
	fresh, err := scanPersonalImage(s.pool.QueryRow(ctx, `UPDATE personal_images
        SET visibility='public',published_at=$3,reason=$4,updated_at=$3
        WHERE id=$1 AND xmin::text=$2 AND status='ready' AND allow_public
        AND approved_digest=digest AND digest=$5 RETURNING `+personalImageCols, p.ID, p.RowVersion, now, reason, digest))
	if err == nil && fresh == nil {
		return nil, imageChanged()
	}
	return fresh, err
}

type ImageDecision string

const (
	WithdrawImage ImageDecision = "withdraw"
	RejectImage   ImageDecision = "reject"
	RevokeImage   ImageDecision = "revoke"
)

// ClosePersonalImage is authoritative even when the artifact service is
// unavailable. Visibility and any active worker lease retire together.
func (s *PG) ClosePersonalImage(ctx context.Context, seen *model.PersonalImage, action ImageDecision, reason string, now time.Time) (*model.PersonalImage, error) {
	if strings.TrimSpace(reason) == "" {
		return nil, model.NewError(model.CodeValidationFailed, "reason is required")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	p, err := lockPersonalImage(ctx, tx, seen.ID)
	if err != nil {
		return nil, err
	}
	status := "revoked"
	switch action {
	case WithdrawImage:
		if p.Visibility == "public" {
			return nil, model.NewError(model.CodeConflict, "public images are revoked by an administrator")
		}
	case RejectImage:
		if p.Status == "ready" || p.Status == "revoked" {
			return nil, model.NewError(model.CodeConflict, "image cannot be rejected")
		}
		status = "rejected"
	case RevokeImage:
	default:
		return nil, model.NewError(model.CodeValidationFailed, "unknown image decision")
	}
	if p.Status == status {
		return p, nil
	}
	if seen.RowVersion != p.RowVersion {
		return nil, imageChanged()
	}
	p, err = scanPersonalImage(tx.QueryRow(ctx, `UPDATE personal_images
        SET status=$2,reason=$3,updated_at=$4,visibility='private',
            revoked_at=CASE WHEN $2='revoked' THEN $4::timestamptz ELSE revoked_at END
        WHERE id=$1 RETURNING `+personalImageCols, p.ID, status, reason, now))
	if err != nil {
		return nil, err
	}
	if err = retirePersonalJob(ctx, tx, p.ID, now); err != nil {
		return nil, err
	}
	if err = tx.Commit(ctx); err != nil {
		return nil, err
	}
	return p, nil
}

func retirePersonalJob(ctx context.Context, tx pgx.Tx, id uuid.UUID, now time.Time) error {
	_, err := tx.Exec(ctx, `UPDATE personal_image_jobs
        SET status='revoked', lease_owner='',lease_id=NULL,lease_until=NULL,updated_at=$2
        WHERE image_id=$1 AND status IN ('leased','pending')`, id, now)
	return err
}
