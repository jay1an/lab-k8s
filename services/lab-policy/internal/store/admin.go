package store

import (
	"context"
	"errors"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// BootstrapAdmin grants platform administrator to one configured subject. It
// is the only path that creates the first administrator: there is no
// "first caller wins" rule.
func (s *PG) BootstrapAdmin(ctx context.Context, id uuid.UUID, username string) error {
	sub, err := s.GetSubject(ctx, id)
	if errors.Is(err, ErrNotFound) {
		sub, err = s.EnsureSubject(ctx, id, username, "")
	}
	if err != nil {
		return err
	}
	_, err = s.pool.Exec(ctx, `INSERT INTO platform_admins (coder_user_id, source)
		VALUES ($1, 'bootstrap') ON CONFLICT (coder_user_id) DO NOTHING`, sub.CoderUserID)
	return err
}

// IsAdmin reports whether the subject holds the Lab platform administrator
// permission. The Coder owner role is deliberately not consulted.
func (s *PG) IsAdmin(ctx context.Context, id uuid.UUID) (bool, error) {
	var ok bool
	err := s.pool.QueryRow(ctx, `SELECT EXISTS (SELECT 1 FROM platform_admins WHERE coder_user_id=$1)`, id).Scan(&ok)
	return ok, err
}

// GrantAdmin adds an administrator and audits the change.
func (s *PG) GrantAdmin(ctx context.Context, id, actor uuid.UUID) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	if _, err := tx.Exec(ctx, `INSERT INTO platform_admins (coder_user_id, granted_by, source)
		VALUES ($1,$2,'admin-api') ON CONFLICT (coder_user_id) DO NOTHING`, id, actor); err != nil {
		return err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "user.admin.grant", ActorID: actor, SubjectID: &id,
		ResourceType: "platform_admin", ResourceID: id.String(), Decision: "allow",
	}); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

// RevokeAdmin removes an administrator.
func (s *PG) RevokeAdmin(ctx context.Context, id, actor uuid.UUID) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	if _, err := tx.Exec(ctx, `DELETE FROM platform_admins WHERE coder_user_id=$1`, id); err != nil {
		return err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "user.admin.revoke", ActorID: actor, SubjectID: &id,
		ResourceType: "platform_admin", ResourceID: id.String(), Decision: "deny",
	}); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

// SubjectByID returns a subject or ErrNotFound.
func (s *PG) SubjectByID(ctx context.Context, id uuid.UUID) (*model.Subject, error) {
	return scanSubject(s.pool.QueryRow(ctx, `SELECT `+subjectCols+` FROM subjects WHERE coder_user_id=$1`, id))
}

var _ = errors.Is
var _ = pgx.ErrNoRows
