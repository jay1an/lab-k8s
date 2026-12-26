package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
)

// NeverCreatedReleaseRequest releases one RESERVED instance that never produced
// a trusted Pod observation. Runtime must have confirmed consecutive
// complete inventories without a Pod, controller or job.
type NeverCreatedReleaseRequest struct {
	WorkspaceID         uuid.UUID `json:"workspace_id"`
	CoderUserID         uuid.UUID `json:"coder_user_id"`
	Namespace           string    `json:"namespace"`
	BuildID             uuid.UUID `json:"build_id"`
	ReservationID       uuid.UUID `json:"reservation_id"`
	SpecRevision        int64     `json:"spec_revision"`
	ScanID              uuid.UUID `json:"scan_id"`
	ListComplete        bool      `json:"list_complete"`
	Pods                *[]string `json:"pods"`
	Controllers         *[]string `json:"controllers"`
	Jobs                *[]string `json:"jobs"`
	ObservedAt          time.Time `json:"observed_at"`
	WorkspaceTerminated bool      `json:"workspace_terminated,omitempty"`
}

func (s *PG) ReleaseNeverCreated(ctx context.Context, req NeverCreatedReleaseRequest, now time.Time) (bool, *model.Reservation, error) {
	if req.ReservationID == uuid.Nil || req.BuildID == uuid.Nil || req.ScanID == uuid.Nil ||
		req.SpecRevision < 1 || req.ObservedAt.IsZero() || !req.ListComplete ||
		req.Pods == nil || req.Controllers == nil || req.Jobs == nil ||
		len(*req.Pods) != 0 || len(*req.Controllers) != 0 || len(*req.Jobs) != 0 {
		return false, nil, model.NewError(model.CodeValidationFailed,
			"complete empty pod/controller/job lists and a scan are required").
			WithDetail("reason", "incomplete_never_created_evidence")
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

	if r.State == model.ReservationReleased && r.ReleaseReason == model.ReleaseNeverCreated {
		return true, r, tx.Commit(ctx)
	}
	if r.State != model.ReservationReserved {
		return false, nil, model.NewError(model.CodeConflict,
			"only a RESERVED instance that never produced a Pod is eligible").
			WithDetail("reason", "not_reserved")
	}
	var observed bool
	if err := tx.QueryRow(ctx, `SELECT EXISTS (SELECT 1 FROM observations WHERE reservation_id=$1)`,
		req.ReservationID).Scan(&observed); err != nil {
		return false, nil, err
	}
	if observed {
		return false, nil, model.NewError(model.CodeConflict,
			"this reservation already has trusted object evidence; use the normal release path").
			WithDetail("reason", "object_evidence_exists")
	}
	return finishRelease(ctx, tx, r, now, releaseEvidence{reason: model.ReleaseNeverCreated, scan: req.ScanID})
}
