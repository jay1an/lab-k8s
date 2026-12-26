package store

import (
	"context"
	"errors"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

// MemberNameChange pins the registration, the previous version and the desired
// display name. Owner may appear between steps on first login, so each step
// reads the linked subject again under the same row lock used by LinkMember.
type MemberNameChange struct {
	Member Registration
	Actor  uuid.UUID
	Name   string
}

type NameStep string

const (
	NameRequested NameStep = "member.name.request"
	NameConfirmed NameStep = "member.name.updated"
	NameRejected  NameStep = "member.name.rejected"
)

// RecordNameChange checkpoints the external write. On an ambiguous response
// the request stays pending. Only verified readback can publish a new name.
func (s *PG) RecordNameChange(ctx context.Context, change MemberNameChange, step NameStep) error {
	before := change.Member
	if change.Name == "" || change.Name == before.Name || before.NameRevision < 1 {
		return ErrConflict
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	m, err := scanRegistration(tx.QueryRow(ctx, `SELECT `+memberColumns+` FROM member_registrations
        WHERE request_id=$1 AND binding=$2 AND idp_id=$3 AND username=$4 AND name_revision=$5
        AND EXISTS (SELECT FROM platform_admins JOIN subjects USING(coder_user_id)
                    WHERE coder_user_id=$6 AND status='active') FOR UPDATE`,
		before.RequestID, before.Binding, before.IDP, before.Username, before.NameRevision, change.Actor))
	if errors.Is(err, ErrNotFound) {
		return ErrConflict
	}
	if err != nil {
		return err
	}
	if m.Owner == change.Actor || m.Name != before.Name || m.Role != before.Role {
		return ErrConflict
	}
	allowed, err := memberEligible(ctx, tx, m)
	if err != nil {
		return err
	}
	if !allowed {
		return ErrConflict
	}
	if m.PendingName != "" && m.PendingName != change.Name {
		return ErrConflict
	}
	if step != NameRequested && m.PendingName == "" {
		return ErrConflict
	}

	revision := m.NameRevision
	switch step {
	case NameRequested:
		if m.PendingName == change.Name {
			return tx.Commit(ctx)
		}
		_, err = tx.Exec(ctx, `UPDATE member_registrations SET pending_display_name=$2
            WHERE request_id=$1`, m.RequestID, change.Name)
	case NameRejected:
		// A definitive rejection leaves the original name and revision intact.
		_, err = tx.Exec(ctx, `UPDATE member_registrations SET pending_display_name=NULL
            WHERE request_id=$1`, m.RequestID)
	case NameConfirmed:
		revision++
		if m.Owner != uuid.Nil {
			tag, e := tx.Exec(ctx, `UPDATE subjects SET display_name=$2,updated_at=now()
                WHERE coder_user_id=$1 AND username=$3 AND status='active' AND NOT is_admin
                AND NOT EXISTS(SELECT FROM platform_admins WHERE coder_user_id=$1)`, m.Owner, change.Name, m.Username)
			if e != nil {
				return e
			}
			if tag.RowsAffected() != 1 {
				return ErrConflict
			}
		}
		_, err = tx.Exec(ctx, `UPDATE member_registrations
            SET initial_display_name=coalesce(initial_display_name,display_name),
                display_name=pending_display_name,pending_display_name=NULL,name_revision=$2
            WHERE request_id=$1`, m.RequestID, revision)
	default:
		return ErrConflict
	}
	if err != nil {
		return err
	}
	event := model.AuditEvent{Action: string(step), ActorID: change.Actor,
		ResourceType: "member", ResourceID: m.RequestID.String(), Decision: "info",
		NewState: map[string]any{"revision": revision}}
	if m.Owner != uuid.Nil {
		event.SubjectID = &m.Owner
	}
	if err := appendAuditTx(ctx, tx, event); err != nil {
		return err
	}
	return tx.Commit(ctx)
}
