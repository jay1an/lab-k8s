package store

import (
	"context"
	"errors"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"

	"lab.internal/lab-policy/internal/model"
)

// Registration is never serialized directly. The provider binding, native
// identity and creator are internal, even for administrator list responses.
type Registration struct {
	RequestID, Binding, Actor     uuid.UUID
	IDP, Owner                    uuid.UUID
	Username, Name, Role, Profile string
	Template                      *TemplateRef
	Active                        bool
	Access                        StudentOptions
	InitialName                   *string
	NameRevision                  int64
	PendingName                   string
}

// Registration replays refer to the original, immutable creation payload.
func (m Registration) CreationName() string {
	if m.InitialName != nil {
		return *m.InitialName
	}
	return m.Name
}

func (m Registration) SameRequest(other Registration) bool {
	return m.RequestID == other.RequestID && m.Username == other.Username && m.CreationName() == other.CreationName() &&
		m.Role == other.Role && m.Profile == other.Profile && equalOptional(m.Template, other.Template) && m.Access.Equal(other.Access)
}

const memberColumns = `request_id,binding,actor_id,username,display_name,academic_role,profile,
    COALESCE(idp_id,'00000000-0000-0000-0000-000000000000'::uuid),
    COALESCE(coder_user_id,'00000000-0000-0000-0000-000000000000'::uuid),activated_at IS NOT NULL, initial_access,
    initial_display_name,name_revision,coalesce(pending_display_name,''),CASE WHEN template_id IS NOT NULL THEN jsonb_build_object('id',template_id,'revision',template_revision) END`

func scanRegistration(row pgx.Row) (Registration, error) {
	var m Registration
	err := row.Scan(&m.RequestID, &m.Binding, &m.Actor, &m.Username, &m.Name, &m.Role, &m.Profile, &m.IDP, &m.Owner, &m.Active, &m.Access,
		&m.InitialName, &m.NameRevision, &m.PendingName, &m.Template)
	if errors.Is(err, pgx.ErrNoRows) {
		return m, ErrNotFound
	}
	return m, err
}

func (s *PG) Registrations(ctx context.Context) ([]Registration, error) {
	return registrations(ctx, s.pool)
}

func registrations(ctx context.Context, db rowsReader) ([]Registration, error) {
	rows, err := db.Query(ctx, `SELECT `+memberColumns+` FROM member_registrations ORDER BY created_at DESC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	return pgx.CollectRows(rows, func(r pgx.CollectableRow) (Registration, error) { return scanRegistration(r) })
}

func (s *PG) Registration(ctx context.Context, username string) (Registration, error) {
	return scanRegistration(s.pool.QueryRow(ctx, `SELECT `+memberColumns+` FROM member_registrations WHERE username=$1`, username))
}

func (s *PG) NewRegistration(ctx context.Context, m Registration) (Registration, error) {
	// Commit a recovery point before the first external write.
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return Registration{}, err
	}
	defer tx.Rollback(ctx)
	if (m.Profile == "custom") != (m.Template != nil) {
		return Registration{}, ErrStudentOptions
	}
	if m.Template != nil {
		if _, err = loadTemplate(ctx, tx, m.Template, false); err != nil {
			return Registration{}, err
		}
	}
	tid, revision := m.Template.columns()
	rec, err := scanRegistration(tx.QueryRow(ctx, `INSERT INTO member_registrations
        (request_id,binding,actor_id,username,display_name,academic_role,profile,initial_access,template_id,template_revision)
        SELECT $1,$2,$3,$4,$5,$6,$7,$8,$9,$10 WHERE NOT EXISTS(SELECT FROM subjects WHERE lower(username)=$4)
        AND EXISTS(SELECT FROM subjects JOIN platform_admins USING(coder_user_id) WHERE coder_user_id=$3 AND status='active')
        RETURNING `+memberColumns, m.RequestID, uuid.New(), m.Actor, m.Username, m.Name, m.Role, m.Profile, m.Access, tid, revision))
	var pg *pgconn.PgError
	if errors.Is(err, ErrNotFound) || errors.As(err, &pg) && pg.Code == "23505" {
		return rec, ErrConflict
	}
	if err != nil {
		return rec, err
	}
	return rec, tx.Commit(ctx)
}

func (s *PG) RecordDirectoryID(ctx context.Context, request, subject uuid.UUID) error {
	result, err := s.pool.Exec(ctx, `UPDATE member_registrations SET idp_id=$2
        WHERE request_id=$1 AND idp_id IS NULL AND activated_at IS NULL`, request, subject)
	if err == nil && result.RowsAffected() != 1 {
		return ErrConflict
	}
	return err
}

func (s *PG) ActivateRegistration(ctx context.Context, m Registration, actor uuid.UUID) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	tag, err := tx.Exec(ctx, `UPDATE member_registrations SET activated_at=now()
        WHERE request_id=$1 AND idp_id=$2 AND activated_at IS NULL`, m.RequestID, m.IDP)
	if err != nil {
		return err
	}
	if tag.RowsAffected() != 1 {
		return ErrConflict
	}
	if err = registerServices(ctx, tx, m); err != nil {
		return err
	}
	if err = appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "member.create", ActorID: actor, ResourceType: "member", ResourceID: m.RequestID.String(),
		Decision: "info", NewState: map[string]any{"username": m.Username, "role": m.Role, "profile": m.Profile, "template": m.Template, "services": m.Access},
	}); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

// MemberEligible is shared by password resets and display name changes.
// Both endpoints refuse accounts outside the ordinary managed roster.
func (s *PG) MemberEligible(ctx context.Context, m Registration) (bool, error) {
	return memberEligible(ctx, s.pool, m)
}

func memberEligible(ctx context.Context, db rowReader, m Registration) (bool, error) {
	var allowed bool
	err := db.QueryRow(ctx, `SELECT EXISTS(SELECT FROM member_registrations m
        LEFT JOIN subjects s ON s.coder_user_id=m.coder_user_id
        WHERE m.request_id=$1 AND m.idp_id=$2 AND m.activated_at IS NOT NULL
        AND NOT EXISTS(SELECT FROM student_services WHERE id=m.request_id AND retirement<>'')
        AND ((m.coder_user_id IS NULL AND NOT EXISTS(SELECT FROM subjects WHERE lower(username)=m.username))
          OR (s.status='active' AND s.username=m.username AND NOT s.is_admin
              AND NOT EXISTS(SELECT FROM platform_admins WHERE coder_user_id=m.coder_user_id))))`, m.RequestID, m.IDP).Scan(&allowed)
	return allowed, err
}

// StudentProfiles returns only the existing tested account plans.
func StudentProfiles() []StudentProfile { return append([]StudentProfile(nil), studentProfiles...) }
