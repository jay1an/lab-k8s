package store

import (
	"context"
	"encoding/hex"
	"errors"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// A project-only binding exposes two restricted Home views. Combined mode
// uses the existing exchange service instead. No caller chooses a user, UID,
// namespace or volume. A new authorization gets a new endpoint and credentials.
type ProjectAction struct {
	ServiceLease
	Action string `json:"action"`
	ViewID string `json:"view_id,omitempty"`
}

type ProjectView struct {
	ID     string `json:"id"`
	Volume string `json:"volume"`
	UID    int    `json:"uid"`
}

func readProjectView(ctx context.Context, tx pgx.Tx, p StudentServices) (*ProjectView, error) {
	var v ProjectView
	var owner uuid.UUID
	err := tx.QueryRow(ctx, `SELECT owner_id,view_id,volume_name,posix_uid FROM student_project_views
        WHERE student_id=$1`, p.ID).Scan(&owner, &v.ID, &v.Volume, &v.UID)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	if p.Owner == nil || owner != *p.Owner {
		return nil, ErrConflict
	}
	return &v, nil
}

func lockStudentOwner(ctx context.Context, tx pgx.Tx, id uuid.UUID) error {
	_, err := tx.Exec(ctx, `SELECT FROM subjects WHERE coder_user_id=(SELECT owner_id FROM student_services WHERE id=$1) FOR UPDATE`, id)
	return err
}

func (s *PG) SyncStudentProjects(ctx context.Context, in ProjectAction) (*ProjectView, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	if err = lockStudentOwner(ctx, tx, in.ID); err != nil {
		return nil, err
	}
	p, err := in.lock(ctx, tx)
	if err != nil {
		return nil, err
	}
	if p.Owner == nil {
		return nil, ErrConflict
	}
	view, err := readProjectView(ctx, tx, p)
	if err != nil {
		return nil, err
	}
	desired := p.Settings.Projects && !p.Settings.Exchange
	switch in.Action {
	case "open":
		if !desired || p.Retirement != "" || in.ViewID != "" {
			return nil, ErrConflict
		}
		var v ProjectView
		err = tx.QueryRow(ctx, `SELECT h.volume_name,h.uid FROM homes h
            JOIN subjects s USING(coder_user_id)
            JOIN namespace_status ns USING(coder_user_id)
            JOIN student_enrollments e ON e.owner_id=h.coder_user_id
            WHERE h.coder_user_id=$1 AND s.status='active' AND ns.ready AND NOT ns.suspended
            AND h.status='READY' AND h.initialized AND h.backend_kind='longhorn' AND h.uid=h.gid
            AND h.uid BETWEEN 200000 AND 999999 AND h.namespace=$2 AND COALESCE(NULLIF(h.claim,''),$3)=$3 AND h.volume_name ~ '^pvc-[0-9a-f]{8}-([0-9a-f]{4}-){3}[0-9a-f]{12}$'
            AND h.storage_class='lab-home-longhorn' AND h.csi_driver='driver.longhorn.io'
            AND NOT EXISTS(SELECT FROM home_migrations WHERE owner_id=$1 AND state='COPYING')
            AND NOT EXISTS(SELECT FROM exchange_bindings WHERE coder_user_id=$1 AND enabled)
            FOR UPDATE OF h`, *p.Owner, model.NamespaceFor(*p.Owner), model.HomeClaim(*p.Owner)).Scan(&v.Volume, &v.UID)
		if errors.Is(err, pgx.ErrNoRows) {
			return nil, ErrConflict
		}
		if err != nil {
			return nil, err
		}
		if view != nil {
			if v.Volume != view.Volume || v.UID != view.UID {
				return nil, ErrConflict
			}
			return view, nil
		}
		id := uuid.New()
		v.ID = hex.EncodeToString(id[:])
		if _, err = tx.Exec(ctx, `INSERT INTO student_project_views(student_id,owner_id,view_id,volume_name,posix_uid)
            VALUES($1,$2,$3,$4,$5)`, p.ID, *p.Owner, v.ID, v.Volume, v.UID); err != nil {
			return nil, err
		}
		view = &v
	case "close":
		if p.Retirement == "checking" || (desired && p.Retirement != "retiring") || view == nil || in.ViewID != view.ID {
			return nil, ErrConflict
		}
		if _, err = tx.Exec(ctx, `DELETE FROM student_project_views WHERE student_id=$1 AND view_id=$2`, p.ID, view.ID); err != nil {
			return nil, err
		}
		view = nil
	default:
		return nil, ErrStudentOptions
	}
	// Clear the previous mode's receipts in the same transaction. A fresh
	// Cloud readback must precede any new student-facing links.
	var actor uuid.UUID
	if err = tx.QueryRow(ctx, `UPDATE student_services SET observed=observed||'{"projects":false,"exchange":false}'::jsonb WHERE id=$1 RETURNING actor_id`, p.ID).Scan(&actor); err != nil {
		return nil, err
	}
	if err = bumpExchangeLedger(ctx, tx, *p.Owner); err != nil {
		return nil, err
	}
	if err = appendAuditTx(ctx, tx, model.AuditEvent{ActorID: actor, Action: "student.projects." + in.Action, SubjectID: p.Owner, ResourceID: p.ID.String(), ResourceType: "student",
		Decision: "info", NewState: map[string]any{"revision": p.Revision}}); err != nil {
		return nil, err
	}
	return view, tx.Commit(ctx)
}
