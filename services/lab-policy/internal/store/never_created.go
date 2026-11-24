package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// NeverCreatedReleaseRequest releases one RESERVED instance that never produced
// a trusted Pod observation. The caller (W3) must additionally prove the
// official build ended and complete pod/controller lists were empty.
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
	if errors.Is(err, pgx.ErrNoRows) {
		return false, nil, model.NewError(model.CodeNotFound, "no such reservation")
	}
	if err != nil {
		return false, nil, err
	}
	if r.WorkspaceID != req.WorkspaceID || r.SubjectID != req.CoderUserID {
		return false, nil, model.NewError(model.CodeAccessDenied, "reservation does not match the request").
			WithDetail("reason", "reservation_mismatch")
	}
	if r.BuildID == nil || *r.BuildID != req.BuildID {
		return false, nil, model.NewError(model.CodeConflict, "the build does not match the reservation").
			WithDetail("reason", "stale_build")
	}
	if r.SpecRevision != req.SpecRevision {
		return false, nil, model.NewError(model.CodeConflict, "the spec revision does not match").
			WithDetail("reason", "revision_mismatch")
	}
	if r.State == model.ReservationReleased || r.State == model.ReservationExpired {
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
	if live, err := hasLiveObjectTx(ctx, tx, req.ReservationID); err != nil {
		return false, nil, err
	} else if live {
		return false, nil, model.NewError(model.CodeConflict, "a current object still holds this reservation")
	}
	acct, err := loadAccountTx(ctx, tx, r.SubjectID)
	if err != nil {
		return false, nil, err
	}
	if err := acct.Release(r.Spec, r.AddsWorkspace); err != nil {
		return false, nil, err
	}
	if err := writeAccountTx(ctx, tx, r.SubjectID, acct); err != nil {
		return false, nil, err
	}
	if err := releaseGPUTypeTx(ctx, tx, r.Spec); err != nil {
		return false, nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE reservations SET state='RELEASED', released_at=$2,
		release_reason='never_created' WHERE id=$1`, req.ReservationID, now); err != nil {
		return false, nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "reservation.release.never_created", ActorID: uuid.Nil, SubjectID: &r.SubjectID,
		ResourceType: "reservation", ResourceID: req.ReservationID.String(), Decision: "info",
		Reason: "never_created",
		NewState: map[string]any{"state": "RELEASED", "build_id": req.BuildID,
			"scan_id": req.ScanID}, WorkspaceID: &r.WorkspaceID, OccurredAt: now,
	}); err != nil {
		return false, nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return false, nil, err
	}
	r.State = model.ReservationReleased
	return true, r, nil
}
