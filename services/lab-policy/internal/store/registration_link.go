package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// LinkedSubject is read-only. An incidental API call before the first portal
// visit must not add an unlinked user to the roster or schedule a disk.
func (s *PG) LinkedSubject(ctx context.Context, binding, owner uuid.UUID, username string) (*model.Subject, error) {
	return scanSubject(s.pool.QueryRow(ctx, `SELECT `+subjectReadCols+` FROM subjects s
		WHERE s.coder_user_id=$1 AND s.username=$2 AND EXISTS (
			SELECT FROM member_registrations m WHERE m.binding=$3
			AND m.coder_user_id=s.coder_user_id AND m.username=s.username AND m.activated_at IS NOT NULL
		)`, owner, username, binding))
}

// LinkMember is called with the server-verified OIDC identity. Coder creates
// its own immutable UUID on first sign-in. Serialize concurrent tabs on the
// registration and commit the name, link, audit and disk task together.
func (s *PG) LinkMember(ctx context.Context, binding, owner uuid.UUID, username string, allowEnrollment bool, now time.Time) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	m, err := scanRegistration(tx.QueryRow(ctx, `SELECT `+memberColumns+` FROM member_registrations
        WHERE binding=$1 AND username=$2 AND activated_at IS NOT NULL FOR UPDATE`, binding, username))
	if errors.Is(err, ErrNotFound) {
		return ErrConflict
	}
	if err != nil {
		return err
	}
	if m.Owner != uuid.Nil {
		if m.Owner != owner {
			return ErrConflict
		}
		return tx.Commit(ctx)
	}
	// Do not commit a subject before the registration can be linked. If the
	// directory was enabled but its acknowledgement was lost, the original
	// registration remains visible and recoverable by an administrator.
	if _, err := createSubjectTx(ctx, tx, owner, username, m.Name); err != nil {
		return err
	}
	tag, err := tx.Exec(ctx, `UPDATE subjects SET display_name=$3,updated_at=now()
        WHERE coder_user_id=$1 AND username=$2 AND status='active' AND NOT is_admin
        AND NOT EXISTS(SELECT FROM platform_admins WHERE coder_user_id=$1)`, owner, username, m.Name)
	if err != nil {
		return err
	}
	if tag.RowsAffected() != 1 {
		return ErrConflict
	}
	if _, err = tx.Exec(ctx, `UPDATE member_registrations SET coder_user_id=$1,linked_at=now() WHERE binding=$2`, owner, binding); err != nil {
		return err
	}
	setup := "none"
	if m.Profile != "none" {
		setup = "manual"
		if allowEnrollment {
			// An administrator may have left or applied custom limits since
			// registration. Keep login available, never override their changes.
			sp, err := tx.Begin(ctx)
			if err != nil {
				return err
			}
			_, err = enrollStudentTx(ctx, sp, owner, m.Actor, username, m.Profile, now)
			if err == nil {
				if err = sp.Commit(ctx); err != nil {
					return err
				}
				setup = m.Profile
			} else {
				var rejection *model.Error
				if !errors.As(err, &rejection) || (rejection.Code != model.CodeAccessDenied && rejection.Code != model.CodeConflict) {
					return err
				}
				if err = sp.Rollback(ctx); err != nil {
					return err
				}
			}
		}
	}
	if m.Role == "student" {
		if err = linkServices(ctx, tx, m, owner, setup); err != nil {
			return err
		}
	}
	if err = appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "member.link", ActorID: m.Actor, SubjectID: &owner, ResourceType: "member", ResourceID: m.RequestID.String(),
		Decision: "info", NewState: map[string]any{"role": m.Role, "setup": setup},
	}); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

func (s *PG) RegisteredRole(ctx context.Context, owner uuid.UUID) (string, error) {
	var role string
	err := s.pool.QueryRow(ctx, `SELECT academic_role FROM member_registrations WHERE coder_user_id=$1`, owner).Scan(&role)
	if errors.Is(err, pgx.ErrNoRows) {
		return "", nil
	}
	return role, err
}
