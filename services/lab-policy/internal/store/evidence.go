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
	GPUInterval   *model.GPUInterval `json:"gpu_interval,omitempty"`
	WorkspaceID   uuid.UUID          `json:"workspace_id"`
	CoderUserID   uuid.UUID          `json:"coder_user_id"`
	Namespace     string             `json:"namespace"`
	BuildID       uuid.UUID          `json:"build_id"`
	ReservationID uuid.UUID          `json:"reservation_id"`
	SpecRevision  int64              `json:"spec_revision"`
	Kind          string             `json:"kind"`
	Name          string             `json:"name"`
	ObjectUID     string             `json:"uid"`
	State         string             `json:"state"`
	CPU           int64              `json:"cpu_millicores"`
	Memory        int64              `json:"memory_bytes"`
	GPUStandard   int                `json:"gpu_standard"`
	GPUPremium    int                `json:"gpu_premium"`
	Source        string             `json:"source"`
	ObservedAt    time.Time          `json:"observed_at"`
	ScanID        uuid.UUID          `json:"scan_id"`
	ListComplete  bool               `json:"list_complete"`
}

// Rejection explains why an observation was not applied.
type Rejection struct {
	WorkspaceID uuid.UUID `json:"workspace_id"`
	UID         string    `json:"uid,omitempty"`
	Reason      string    `json:"reason"`
	Detail      string    `json:"detail,omitempty"`
}

// RecordObservations validates each observation against the exact reservation
// and binding before it can change the ledger. A failed commit is an error, not
// an "accepted".
func (s *PG) RecordObservations(ctx context.Context, in []Observation) (int, []Rejection, error) {
	accepted := 0
	var rejected []Rejection
	for _, o := range in {
		ok, rej, err := s.applyObservation(ctx, o)
		if err != nil {
			return accepted, rejected, err
		}
		if !ok {
			rejected = append(rejected, *rej)
			continue
		}
		accepted++
	}
	return accepted, rejected, nil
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
	if o.Source != "kubernetes" || o.CPU < 0 || o.Memory < 0 || o.GPUStandard < 0 || o.GPUPremium < 0 {
		return rej("invalid_observation", "invalid source or resource values")
	}
	switch o.State {
	case "pending", "running", "unknown", "succeeded", "failed", "missing":
	default:
		return rej("invalid_state", "unknown pod state")
	}
	if (o.State == "missing" || o.State == "failed") && !o.ListComplete {
		return rej("incomplete_list", "terminal evidence requires a complete inventory")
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
	if r.BuildID == nil || *r.BuildID != o.BuildID {
		return rej("stale_build", "the observation belongs to a different build")
	}
	if o.ObservedAt.Before(r.CreatedAt) {
		return rej("out_of_order", "the observation predates the reservation")
	}
	var bindingRev int64
	err = tx.QueryRow(ctx, `SELECT spec_revision FROM workspace_bindings
		WHERE workspace_id=$1 AND build_id=$2 AND reservation_id=$3 AND coder_user_id=$4 AND namespace=$5`,
		o.WorkspaceID, o.BuildID, r.ID, r.SubjectID, o.Namespace).Scan(&bindingRev)
	if errors.Is(err, pgx.ErrNoRows) {
		return rej("unknown_binding", "no binding for this build")
	}
	if err != nil {
		return false, nil, err
	}
	if bindingRev != o.SpecRevision || r.SpecRevision != o.SpecRevision || o.SpecRevision < 1 {
		return rej("revision_mismatch", fmt.Sprintf("binding revision is %d", bindingRev))
	}

	// Kubernetes may reuse a name. A late terminal message from a
	// previous UID cannot replace the row for its successor, even if
	// the old message has a later timestamp. Equal-time replays must
	// identify the same event.
	written, err := tx.Exec(ctx, `INSERT INTO observations
		(workspace_id, coder_user_id, namespace, kind, name, object_uid, state,
		 cpu_millicores, memory_bytes, gpu_standard, gpu_premium, source, observed_at,
		 build_id, reservation_id, spec_revision, scan_id, list_complete)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18)
		ON CONFLICT (workspace_id, kind, name) DO UPDATE SET
		 coder_user_id=$2, namespace=$3, object_uid=$6, state=$7, cpu_millicores=$8,
		 memory_bytes=$9, gpu_standard=$10, gpu_premium=$11, source=$12, observed_at=$13,
		 build_id=$14, reservation_id=$15, spec_revision=$16, scan_id=$17, list_complete=$18
		 WHERE (observations.observed_at<$13 OR
		        (observations.observed_at=$13 AND observations.object_uid=$6
		         AND observations.state=$7 AND observations.scan_id=$17))
		   AND ($7 NOT IN ('missing','failed') OR observations.reservation_id<>$15
		        OR observations.object_uid=$6 OR observations.state IN ('missing','failed'))`,
		o.WorkspaceID, o.CoderUserID, o.Namespace, o.Kind, o.Name, o.ObjectUID, o.State,
		o.CPU, o.Memory, o.GPUStandard, o.GPUPremium, o.Source, o.ObservedAt,
		o.BuildID, o.ReservationID, o.SpecRevision, o.ScanID, o.ListComplete)
	if err != nil {
		return false, nil, err
	}

	if written.RowsAffected() != 1 {
		return rej("out_of_order", "a newer or different object already holds this name")
	}

	if o.State == "running" && r.State == model.ReservationReserved {
		if err := commitReservationTx(ctx, tx, r, o.ObservedAt); err != nil {
			// The commit failure must not be hidden behind accepted=true.
			return false, nil, err
		}
	}
	captureWorkspace(ctx, tx, r, o)
	if err := tx.Commit(ctx); err != nil {
		return false, nil, err
	}
	return true, nil, nil
}
