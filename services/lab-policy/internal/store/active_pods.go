package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// ActivePodsQuery is the exact frozen identity Runtime uses to recover the
// Pod UIDs Policy still considers active for one live workspace instance.
type ActivePodsQuery struct {
	WorkspaceID   uuid.UUID
	CoderUserID   uuid.UUID
	Namespace     string
	BuildID       uuid.UUID
	ReservationID uuid.UUID
	SpecRevision  int64
}

type ActivePod struct {
	Name         string    `json:"name"`
	UID          string    `json:"uid"`
	State        string    `json:"state"`
	ObservedAt   time.Time `json:"observed_at"`
	ScanID       uuid.UUID `json:"scan_id"`
	ListComplete bool      `json:"list_complete"`
}

type ActivePods struct {
	WorkspaceID      uuid.UUID   `json:"workspace_id"`
	BuildID          uuid.UUID   `json:"build_id"`
	ReservationID    uuid.UUID   `json:"reservation_id"`
	SpecRevision     int64       `json:"spec_revision"`
	Namespace        string      `json:"namespace"`
	ReservationState string      `json:"reservation_state"`
	Pods             []ActivePod `json:"pods"`
	// A succeeded Pod remains tracked until absence is confirmed. It
	// must not appear in the live Pods or PodUIDs response.
	SucceededPods []ActivePod `json:"succeeded_pods,omitempty"`
	PodUIDs       []string    `json:"pod_uids"`
}

// ActivePodIdentities is read-only. It only returns Pod rows whose full identity
// matches the reservation/build/revision/owner/namespace; a released reservation
// returns an empty active set (its historical rows are not live identities).
func (s *PG) ActivePodIdentities(ctx context.Context, q ActivePodsQuery) (*ActivePods, error) {
	if q.WorkspaceID == uuid.Nil || q.CoderUserID == uuid.Nil || q.BuildID == uuid.Nil ||
		q.ReservationID == uuid.Nil || q.SpecRevision < 1 || q.Namespace == "" {
		return nil, model.NewError(model.CodeValidationFailed, "complete active-pod identity is required")
	}
	if q.Namespace != model.NamespaceFor(q.CoderUserID) {
		return nil, model.NewError(model.CodeNotFound, "workspace instance not found")
	}
	var r model.Reservation
	var build *uuid.UUID
	err := s.pool.QueryRow(ctx, `SELECT id,subject_id,workspace_id,state,build_id,spec_revision
		FROM reservations WHERE id=$1`, q.ReservationID).
		Scan(&r.ID, &r.SubjectID, &r.WorkspaceID, &r.State, &build, &r.SpecRevision)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, model.NewError(model.CodeNotFound, "workspace instance not found")
	}
	if err != nil {
		return nil, err
	}
	if r.SubjectID != q.CoderUserID || r.WorkspaceID != q.WorkspaceID || build == nil ||
		*build != q.BuildID || r.SpecRevision != q.SpecRevision {
		return nil, model.NewError(model.CodeNotFound, "workspace instance not found")
	}
	var binding bool
	if err := s.pool.QueryRow(ctx, `SELECT EXISTS (SELECT 1 FROM workspace_bindings
		WHERE workspace_id=$1 AND coder_user_id=$2 AND build_id=$3 AND spec_revision=$4)`,
		q.WorkspaceID, q.CoderUserID, q.BuildID, q.SpecRevision).Scan(&binding); err != nil {
		return nil, err
	}
	if !binding {
		return nil, model.NewError(model.CodeNotFound, "workspace instance not found")
	}
	out := &ActivePods{WorkspaceID: q.WorkspaceID, BuildID: q.BuildID, ReservationID: q.ReservationID,
		SpecRevision: q.SpecRevision, Namespace: q.Namespace, ReservationState: string(r.State),
		Pods: []ActivePod{}, PodUIDs: []string{}}
	if r.State != model.ReservationReserved && r.State != model.ReservationCommitted {
		return out, nil
	}
	rows, err := s.pool.Query(ctx, `SELECT name,object_uid,state,observed_at,scan_id,list_complete
		FROM observations WHERE workspace_id=$1 AND coder_user_id=$2 AND namespace=$3
		AND kind='pod' AND reservation_id=$4 AND build_id=$5 AND spec_revision=$6
		AND state IN ('pending','running','unknown','succeeded') ORDER BY name`,
		q.WorkspaceID, q.CoderUserID, q.Namespace, q.ReservationID, q.BuildID, q.SpecRevision)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	for rows.Next() {
		var p ActivePod
		if err := rows.Scan(&p.Name, &p.UID, &p.State, &p.ObservedAt, &p.ScanID, &p.ListComplete); err != nil {
			return nil, err
		}
		if p.State == "succeeded" {
			out.SucceededPods = append(out.SucceededPods, p)
			continue
		}
		out.Pods = append(out.Pods, p)
		out.PodUIDs = append(out.PodUIDs, p.UID)
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	return out, nil
}
