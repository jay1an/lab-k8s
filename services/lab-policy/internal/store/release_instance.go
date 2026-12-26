package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// ReleasedRequest identifies exactly one instance.
type ReleasedRequest struct {
	WorkspaceID   uuid.UUID           `json:"workspace_id"`
	CoderUserID   uuid.UUID           `json:"coder_user_id"`
	Namespace     string              `json:"namespace"`
	BuildID       uuid.UUID           `json:"build_id"`
	ReservationID uuid.UUID           `json:"reservation_id"`
	SpecRevision  int64               `json:"spec_revision"`
	ObjectUID     string              `json:"object_uid"`
	Reason        model.ReleaseReason `json:"reason"`
	ObservedAt    time.Time           `json:"observed_at"`
	ScanID        uuid.UUID           `json:"scan_id"`
}

// ReleaseInstance releases the named reservation only. A missing observation
// for another object can never release the current instance, and repeating the
// same release is a successful no-op.
func (s *PG) ReleaseInstance(ctx context.Context, req ReleasedRequest, now time.Time) (bool, *model.Reservation, error) {
	if req.ReservationID == uuid.Nil || req.ObjectUID == "" || req.ScanID == uuid.Nil {
		return false, nil, model.NewError(model.CodeValidationFailed,
			"reservation_id, object_uid and scan_id are required").
			WithDetail("reason", "incomplete_release_request")
	}
	switch req.Reason {
	case model.ReleaseStopped, model.ReleaseDeleted, model.ReleaseBuildFailed, model.ReleaseReclaimed, model.ReleaseClientCancelled, model.ReleaseAdmin:
	default:
		return false, nil, model.NewError(model.CodeValidationFailed, "invalid release reason")
	}
	if req.Namespace != model.NamespaceFor(req.CoderUserID) {
		return false, nil, model.NewError(model.CodeAccessDenied, "namespace mismatch").
			WithDetail("reason", "namespace_mismatch")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return false, nil, err
	}
	defer tx.Rollback(ctx)
	r, err := lockedReservationTx(ctx, tx, req.ReservationID)
	if errors.Is(err, ErrNotFound) {
		return false, nil, model.NewError(model.CodeNotFound, "no such reservation")
	}
	if err != nil {
		return false, nil, err
	}

	if err := validateReleaseTarget(r, req.WorkspaceID, req.CoderUserID, req.BuildID, req.SpecRevision, req.ObservedAt); err != nil {
		return false, nil, err
	}

	// A newer build can have overwritten a same-name observation. In
	// that case the first explicit release still has a durable receipt.
	replay := r.State == model.ReservationReleased
	if replay {
		var confirmed bool
		err = tx.QueryRow(ctx, `SELECT EXISTS (SELECT FROM audit_events
			WHERE subject_id=$1 AND workspace_id=$2 AND resource_type='reservation' AND resource_id=$3
			AND action='reservation.release' AND new_state->>'object_uid'=$4)`,
			r.SubjectID, r.WorkspaceID, r.ID.String(), req.ObjectUID).Scan(&confirmed)
		if err != nil {
			return false, nil, err
		}
		if confirmed {
			return true, r, tx.Commit(ctx)
		}
	}
	// A sweep may have won the race before the explicit release. Only
	// the same missing Pod can be acknowledged, even on a new scan.
	var evidence bool
	err = tx.QueryRow(ctx, `SELECT EXISTS (SELECT FROM observations
		WHERE reservation_id=$1 AND build_id=$2 AND object_uid=$3 AND state='missing'
		  AND kind='pod' AND source='kubernetes' AND list_complete AND (scan_id=$4 OR $5)
		  AND observed_at>=$6 AND workspace_id=$7 AND coder_user_id=$8 AND namespace=$9 AND spec_revision=$10)`,
		r.ID, req.BuildID, req.ObjectUID, req.ScanID, replay, r.CreatedAt,
		r.WorkspaceID, r.SubjectID, req.Namespace, r.SpecRevision).Scan(&evidence)
	if err != nil {
		return false, nil, err
	}
	if !evidence {
		return false, nil, model.NewError(model.CodeConflict, "no matching missing-object evidence for this exact instance").
			WithDetail("reason", "release_evidence_missing")
	}
	if replay {
		return true, r, tx.Commit(ctx)
	}
	eligible, err := canReclaimTx(ctx, tx, r.ID)
	if err != nil {
		return false, nil, err
	}
	if !eligible {
		return false, nil, model.NewError(model.CodeConflict, "the latest observation does not confirm all objects stopped")
	}
	return finishRelease(ctx, tx, r, now, releaseEvidence{reason: req.Reason, uid: req.ObjectUID, scan: req.ScanID})
}

func validateReleaseTarget(r *model.Reservation, workspace, owner, build uuid.UUID, revision int64, observed time.Time) error {
	if r.WorkspaceID != workspace || r.SubjectID != owner {
		return model.NewError(model.CodeAccessDenied, "reservation does not match the request").
			WithDetail("reason", "reservation_mismatch")
	}
	if r.BuildID == nil || *r.BuildID != build {
		return model.NewError(model.CodeConflict, "the build does not match the reservation").
			WithDetail("reason", "stale_build")
	}
	if revision < 1 || r.SpecRevision != revision {
		return model.NewError(model.CodeConflict, "the spec revision does not match").
			WithDetail("reason", "revision_mismatch")
	}

	if observed.Before(r.CreatedAt) {
		return model.NewError(model.CodeConflict, "release observation predates the reservation").WithDetail("reason", "out_of_order")
	}
	return nil
}

func finishRelease(ctx context.Context, tx pgx.Tx, r *model.Reservation, now time.Time, proof releaseEvidence) (bool, *model.Reservation, error) {
	result, err := releaseReservationTx(ctx, tx, r, now, proof)
	if err != nil {
		return false, nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return false, nil, err
	}
	return true, result, nil
}
