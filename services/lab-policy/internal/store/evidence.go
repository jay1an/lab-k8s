package store

import (
	"context"
	"errors"
	"fmt"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// Observation is one reported object. Every field in the frozen schema is part
// of the identity check; nothing is inferred from "latest".
type Observation struct {
	WorkspaceID   uuid.UUID `json:"workspace_id"`
	CoderUserID   uuid.UUID `json:"coder_user_id"`
	Namespace     string    `json:"namespace"`
	BuildID       uuid.UUID `json:"build_id"`
	ReservationID uuid.UUID `json:"reservation_id"`
	SpecRevision  int64     `json:"spec_revision"`
	Kind          string    `json:"kind"`
	Name          string    `json:"name"`
	ObjectUID     string    `json:"uid"`
	State         string    `json:"state"`
	CPU           int64     `json:"cpu_millicores"`
	Memory        int64     `json:"memory_bytes"`
	GPUStandard   int       `json:"gpu_standard"`
	GPUPremium    int       `json:"gpu_premium"`
	Source        string    `json:"source"`
	ObservedAt    time.Time `json:"observed_at"`
	ScanID        uuid.UUID `json:"scan_id"`
	ListComplete  bool      `json:"list_complete"`
}

// Rejection explains why an observation was not applied.
type Rejection struct {
	WorkspaceID uuid.UUID `json:"workspace_id"`
	UID         string    `json:"uid,omitempty"`
	Reason      string    `json:"reason"`
	Detail      string    `json:"detail,omitempty"`
}

// Serialize lifecycle changes with admission using the same subject-first
// lock order, then re-read the reservation. Duplicate observations must never
// move another workspace's reserved capacity into usage.
func lockedReservationTx(ctx context.Context, tx pgx.Tx, id uuid.UUID) (*model.Reservation, error) {
	var owner uuid.UUID
	if err := tx.QueryRow(ctx, `SELECT subject_id FROM reservations WHERE id=$1`, id).Scan(&owner); err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	if err := tx.QueryRow(ctx, `SELECT coder_user_id FROM subjects WHERE coder_user_id=$1 FOR UPDATE`, owner).Scan(&owner); err != nil {
		return nil, err
	}
	return scanReservation(tx.QueryRow(ctx, `SELECT `+reservationCols+` FROM reservations WHERE id=$1 FOR UPDATE`, id))
}

func hasLiveObjectTx(ctx context.Context, tx pgx.Tx, id uuid.UUID) (bool, error) {
	var live bool
	err := tx.QueryRow(ctx, `SELECT EXISTS (SELECT 1 FROM observations WHERE reservation_id=$1
		AND kind='pod' AND state IN ('pending','running','unknown'))`, id).Scan(&live)
	return live, err
}

// RecordObservations validates each observation against the exact reservation
// and binding before it can change the ledger. A failed commit is an error, not
// an "accepted".
func (s *PG) RecordObservations(ctx context.Context, in []Observation) (int, []Rejection, []Drift, error) {
	accepted := 0
	var rejected []Rejection
	var drifts []Drift
	for _, o := range in {
		ok, rej, err := s.applyObservation(ctx, o)
		if err != nil {
			return accepted, rejected, drifts, err
		}
		if !ok {
			rejected = append(rejected, *rej)
			continue
		}
		accepted++
		if o.State == "running" && o.Kind == "pod" {
			drifts = append(drifts, Drift{WorkspaceID: o.WorkspaceID, Kind: "spec_mismatch",
				Detail: "observation accepted"})
		}
	}
	// Only report real drift kinds; the marker above is filtered out.
	filtered := drifts[:0]
	for _, d := range drifts {
		if d.Detail != "observation accepted" {
			filtered = append(filtered, d)
		}
	}
	return accepted, rejected, filtered, nil
}

func (s *PG) applyObservation(ctx context.Context, o Observation) (bool, *Rejection, error) {
	rej := func(reason, detail string) (bool, *Rejection, error) {
		return false, &Rejection{WorkspaceID: o.WorkspaceID, UID: o.ObjectUID, Reason: reason, Detail: detail}, nil
	}
	if o.Kind != "pod" {
		return rej("unsupported_kind", "only pod evidence is accepted")
	}
	if o.WorkspaceID == uuid.Nil || o.CoderUserID == uuid.Nil || o.BuildID == uuid.Nil ||
		o.ReservationID == uuid.Nil || o.Name == "" || o.ObjectUID == "" || o.ObservedAt.IsZero() {
		return rej("incomplete_identity", "the observation must carry the full frozen identity")
	}
	if o.Namespace != model.NamespaceFor(o.CoderUserID) {
		return rej("namespace_mismatch", "the namespace does not belong to the user")
	}
	if o.ScanID == uuid.Nil {
		return rej("missing_scan", "a scan id is required")
	}
	if o.State == "missing" && !o.ListComplete {
		return rej("incomplete_list", "a missing object is only evidence when the LIST completed")
	}

	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return false, nil, err
	}
	defer tx.Rollback(ctx)

	r, err := lockedReservationTx(ctx, tx, o.ReservationID)
	if errors.Is(err, ErrNotFound) {
		return rej("unknown_reservation", "no such reservation")
	}
	if err != nil {
		return false, nil, err
	}
	if r.WorkspaceID != o.WorkspaceID || r.SubjectID != o.CoderUserID {
		return rej("reservation_mismatch", "the reservation belongs to another workspace or user")
	}
	if r.State != model.ReservationReserved && r.State != model.ReservationCommitted {
		return rej("inactive_reservation", "the reservation is not live")
	}
	if r.BuildID != nil && *r.BuildID != o.BuildID {
		return rej("stale_build", "the observation belongs to a different build")
	}
	if o.ObservedAt.Before(r.CreatedAt) {
		return rej("out_of_order", "the observation predates the reservation")
	}
	var bindingRev int64
	err = tx.QueryRow(ctx, `SELECT spec_revision FROM workspace_bindings
		WHERE workspace_id=$1 AND build_id=$2 ORDER BY spec_revision DESC LIMIT 1`,
		o.WorkspaceID, o.BuildID).Scan(&bindingRev)
	if errors.Is(err, pgx.ErrNoRows) {
		return rej("unknown_binding", "no binding for this build")
	}
	if err != nil {
		return false, nil, err
	}
	if bindingRev != o.SpecRevision {
		return rej("revision_mismatch", fmt.Sprintf("binding revision is %d", bindingRev))
	}

	// Ignore out-of-order rows: a newer scan already told us the truth.
	var newer bool
	if err := tx.QueryRow(ctx, `SELECT EXISTS (SELECT 1 FROM observations
		WHERE workspace_id=$1 AND kind='pod' AND name=$2 AND observed_at > $3)`,
		o.WorkspaceID, o.Name, o.ObservedAt).Scan(&newer); err != nil {
		return false, nil, err
	}
	if newer {
		return rej("out_of_order", "a newer observation already exists for this object")
	}

	if _, err := tx.Exec(ctx, `INSERT INTO observations
		(workspace_id, coder_user_id, namespace, kind, name, object_uid, state,
		 cpu_millicores, memory_bytes, gpu_standard, gpu_premium, source, observed_at,
		 build_id, reservation_id, spec_revision, scan_id, list_complete)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18)
		ON CONFLICT (workspace_id, kind, name) DO UPDATE SET
		 coder_user_id=$2, namespace=$3, object_uid=$6, state=$7, cpu_millicores=$8,
		 memory_bytes=$9, gpu_standard=$10, gpu_premium=$11, source=$12, observed_at=$13,
		 build_id=$14, reservation_id=$15, spec_revision=$16, scan_id=$17, list_complete=$18`,
		o.WorkspaceID, o.CoderUserID, o.Namespace, o.Kind, o.Name, o.ObjectUID, o.State,
		o.CPU, o.Memory, o.GPUStandard, o.GPUPremium, o.Source, o.ObservedAt,
		o.BuildID, o.ReservationID, o.SpecRevision, o.ScanID, o.ListComplete); err != nil {
		return false, nil, err
	}

	if o.State == "running" && r.State == model.ReservationReserved {
		if err := commitReservationTx(ctx, tx, r, o.BuildID, o.WorkspaceID, o.ObservedAt); err != nil {
			// The commit failure must not be hidden behind accepted=true.
			return false, nil, err
		}
	}
	if err := tx.Commit(ctx); err != nil {
		return false, nil, err
	}
	return true, nil, nil
}

func commitReservationTx(ctx context.Context, tx pgx.Tx, r *model.Reservation, buildID, ws uuid.UUID, now time.Time) error {
	acct, err := loadAccountTx(ctx, tx, r.SubjectID)
	if err != nil {
		return err
	}
	if err := acct.Commit(r.Spec, r.AddsWorkspace); err != nil {
		return err
	}
	if err := writeAccountTx(ctx, tx, r.SubjectID, acct); err != nil {
		return err
	}
	if _, err := tx.Exec(ctx, `UPDATE reservations SET state='COMMITTED', committed_at=$2 WHERE id=$1`, r.ID, now); err != nil {
		return err
	}
	if r.GrantID != nil {
		if _, err := tx.Exec(ctx, `UPDATE grants SET uses_consumed = uses_consumed + 1 WHERE id=$1`, *r.GrantID); err != nil {
			return err
		}
	}
	return appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "reservation.commit", ActorID: r.SubjectID, SubjectID: &r.SubjectID,
		ResourceType: "reservation", ResourceID: r.ID.String(), Decision: "allow",
		NewState:    map[string]any{"state": "COMMITTED", "build_id": buildID},
		WorkspaceID: &ws, GrantID: r.GrantID, OccurredAt: now,
	})
}

// ExpireReservations releases capacity only on authoritative evidence: a
// completed missing scan or an explicit failed pod for that reservation. With
// no evidence the reservation stays held and the anomaly is reported.
func (s *PG) ExpireReservations(ctx context.Context, now time.Time, limit int) (int, error) {
	if limit <= 0 {
		limit = 100
	}
	rows, err := s.pool.Query(ctx, `
		SELECT r.id FROM reservations r
		WHERE r.state IN ('RESERVED','COMMITTED')
		  AND EXISTS (
		    SELECT 1 FROM observations o
		    WHERE o.reservation_id = r.id
		      AND o.build_id = r.build_id
		      AND o.observed_at >= r.created_at
		      AND o.observed_at = (
		        SELECT max(o2.observed_at) FROM observations o2
		        WHERE o2.workspace_id = r.workspace_id AND o2.kind='pod')
		      AND ((o.state='missing' AND o.list_complete) OR o.state='failed'))
		LIMIT $1`, limit)
	if err != nil {
		return 0, err
	}
	var ids []uuid.UUID
	for rows.Next() {
		var id uuid.UUID
		if err := rows.Scan(&id); err != nil {
			return 0, err
		}
		ids = append(ids, id)
	}
	rows.Close()
	released := 0
	for _, id := range ids {
		if err := s.releaseByEvidence(ctx, id, model.ReleaseReclaimed, now); err != nil {
			if errors.Is(err, ErrNotFound) || codeOf(err) == model.CodeConflict {
				continue
			}
			return released, err
		}
		released++
	}
	return released, nil
}

func (s *PG) releaseByEvidence(ctx context.Context, resID uuid.UUID, reason model.ReleaseReason, now time.Time) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	r, err := lockedReservationTx(ctx, tx, resID)
	if err != nil {
		return err
	}
	if r.State == model.ReservationReleased || r.State == model.ReservationExpired {
		return tx.Commit(ctx)
	}
	if live, err := hasLiveObjectTx(ctx, tx, resID); err != nil {
		return err
	} else if live {
		return model.NewError(model.CodeConflict, "a current object still holds this reservation")
	}
	acct, err := loadAccountTx(ctx, tx, r.SubjectID)
	if err != nil {
		return err
	}
	if r.State == model.ReservationCommitted {
		if err := acct.ReleaseUsage(r.Spec, r.AddsWorkspace); err != nil {
			return err
		}
	} else if err := acct.Release(r.Spec, r.AddsWorkspace); err != nil {
		return err
	}
	if err := writeAccountTx(ctx, tx, r.SubjectID, acct); err != nil {
		return err
	}
	if err := releaseGPUTypeTx(ctx, tx, r.Spec); err != nil {
		return err
	}
	if _, err := tx.Exec(ctx, `UPDATE reservations SET state='RELEASED', released_at=$2, release_reason=$3 WHERE id=$1`,
		resID, now, reason); err != nil {
		return err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "reservation.release", ActorID: uuid.Nil, SubjectID: &r.SubjectID,
		ResourceType: "reservation", ResourceID: resID.String(), Decision: "info",
		Reason: string(reason), NewState: map[string]any{"state": "RELEASED"},
		WorkspaceID: &r.WorkspaceID, OccurredAt: now,
	}); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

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
	if r.WorkspaceID != req.WorkspaceID || r.SubjectID != req.CoderUserID {
		return false, nil, model.NewError(model.CodeAccessDenied, "reservation does not match the request").
			WithDetail("reason", "reservation_mismatch")
	}
	if r.BuildID != nil && *r.BuildID != req.BuildID {
		return false, nil, model.NewError(model.CodeConflict, "the build does not match the reservation").
			WithDetail("reason", "stale_build")
	}
	if req.SpecRevision < 1 || r.SpecRevision != req.SpecRevision {
		return false, nil, model.NewError(model.CodeConflict, "the spec revision does not match").
			WithDetail("reason", "revision_mismatch")
	}
	if r.State == model.ReservationReleased || r.State == model.ReservationExpired {
		// Same instance retry is confirmed; a different one is not.
		return true, r, tx.Commit(ctx)
	}
	var evidence bool
	err = tx.QueryRow(ctx, `SELECT EXISTS (SELECT 1 FROM observations
		WHERE reservation_id=$1 AND build_id=$2 AND object_uid=$3 AND state='missing'
		  AND list_complete = true AND scan_id=$4 AND observed_at >= $5)`,
		req.ReservationID, req.BuildID, req.ObjectUID, req.ScanID, r.CreatedAt).Scan(&evidence)
	if err != nil {
		return false, nil, err
	}
	if !evidence {
		return false, nil, model.NewError(model.CodeConflict,
			"no matching missing-object evidence for this exact instance").
			WithDetail("reason", "release_evidence_missing")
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
	if r.State == model.ReservationCommitted {
		if err := acct.ReleaseUsage(r.Spec, r.AddsWorkspace); err != nil {
			return false, nil, err
		}
	} else if err := acct.Release(r.Spec, r.AddsWorkspace); err != nil {
		return false, nil, err
	}
	if err := writeAccountTx(ctx, tx, r.SubjectID, acct); err != nil {
		return false, nil, err
	}
	if err := releaseGPUTypeTx(ctx, tx, r.Spec); err != nil {
		return false, nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE reservations SET state='RELEASED', released_at=$2, release_reason=$3 WHERE id=$1`,
		req.ReservationID, now, req.Reason); err != nil {
		return false, nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "reservation.release", ActorID: uuid.Nil, SubjectID: &r.SubjectID,
		ResourceType: "reservation", ResourceID: req.ReservationID.String(), Decision: "info",
		Reason: string(req.Reason), NewState: map[string]any{"state": "RELEASED", "object_uid": req.ObjectUID},
		WorkspaceID: &r.WorkspaceID, OccurredAt: now,
	}); err != nil {
		return false, nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return false, nil, err
	}
	r.State = model.ReservationReleased
	return true, r, nil
}
