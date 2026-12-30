package store

import (
	"context"
	"errors"
	"strings"
	"unicode"
	"unicode/utf8"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"

	"lab.internal/lab-policy/internal/model"
)

// DefaultMonthlyCredits is only a reference for the shadow ledger. Neither
// this baseline nor an individual override belongs in an admission decision.
const DefaultMonthlyCredits = 60

type TemplateRef struct {
	ID       uuid.UUID `json:"id"`
	Revision int64     `json:"revision"`
}

func (r *TemplateRef) Valid() bool {
	return r != nil && r.ID != uuid.Nil && r.Revision > 0
}

func (r *TemplateRef) columns() (any, any) {
	if r == nil {
		return nil, nil
	}
	return r.ID, r.Revision
}

type TemplateSpec struct {
	Name           string `json:"name"`
	Cores          int    `json:"cores"`
	MemoryGiB      int    `json:"memory_gib"`
	Workspaces     int    `json:"workspaces"`
	HomeGiB        int    `json:"home_gib"`
	GPUs           int    `json:"gpus"`
	Training       string `json:"training"`
	MonthlyCredits int    `json:"monthly_credits"`
}

func validCredits(n int) bool { return n >= 0 && n <= 1_000_000 }

func (t TemplateSpec) validate() error {
	_, gpuOK := model.StudentChoice(t.GPUs, t.Training)
	if t.Name == "" || utf8.RuneCountInString(t.Name) > 48 || strings.IndexFunc(t.Name, func(r rune) bool {
		return unicode.IsControl(r) || unicode.Is(unicode.Cf, r)
	}) >= 0 || t.Cores < 1 || t.Cores > 1024 || t.MemoryGiB < 1 || t.MemoryGiB > 16384 ||
		t.Workspaces < 1 || t.Workspaces > 100 || t.HomeGiB < 1 || t.HomeGiB > 65536 || !validCredits(t.MonthlyCredits) || !gpuOK {
		return model.NewError(model.CodeValidationFailed, "invalid resource template")
	}
	if t.Name == "入门开发" || t.Name == "日常科研" {
		return templateConflict("template_name")
	}
	return nil
}

type ResourceTemplate struct {
	TemplateRef
	TemplateSpec
}

const templateCols = `template_id,revision,name,cores,memory_gib,workspaces,home_gib,gpus,training,monthly_credits`

func scanTemplate(row pgx.Row) (ResourceTemplate, error) {
	var t ResourceTemplate
	err := row.Scan(&t.ID, &t.Revision, &t.Name, &t.Cores, &t.MemoryGiB, &t.Workspaces, &t.HomeGiB, &t.GPUs, &t.Training, &t.MonthlyCredits)
	return t, err
}

func (s *PG) ResourceTemplates(ctx context.Context) ([]ResourceTemplate, error) {
	rows, err := s.pool.Query(ctx, `SELECT `+templateCols+` FROM resource_template_versions WHERE retired_at IS NULL ORDER BY lower(name),template_id`)
	if err != nil {
		return nil, err
	}
	return pgx.CollectRows(rows, func(r pgx.CollectableRow) (ResourceTemplate, error) { return scanTemplate(r) })
}

func templateConflict(reason string) error {
	return model.NewError(model.CodeConflict, "resource template conflict").WithDetail("reason", reason)
}

// Only the deferred first login of an accepted registration may resolve a
// retired version. New assignments lock the active revision through commit.
func loadTemplate(ctx context.Context, tx pgx.Tx, ref *TemplateRef, accepted bool) (ResourceTemplate, error) {
	if !ref.Valid() {
		return ResourceTemplate{}, model.NewError(model.CodeValidationFailed, "template and revision are required")
	}
	t, err := scanTemplate(tx.QueryRow(ctx, `SELECT `+templateCols+` FROM resource_template_versions
        WHERE template_id=$1 AND revision=$2 AND ($3 OR retired_at IS NULL) FOR SHARE`, ref.ID, ref.Revision, accepted))
	if errors.Is(err, pgx.ErrNoRows) {
		return t, templateConflict("template_changed")
	}
	return t, err
}

func requireActiveAdminTx(ctx context.Context, tx pgx.Tx, actor uuid.UUID) error {
	var admin uuid.UUID
	err := tx.QueryRow(ctx, `SELECT coder_user_id FROM subjects JOIN platform_admins USING(coder_user_id)
        WHERE coder_user_id=$1 AND status='active' FOR SHARE`, actor).Scan(&admin)
	if errors.Is(err, pgx.ErrNoRows) {
		return model.NewError(model.CodeAccessDenied, "active administrator required")
	}
	return err
}

// A missing spec retires a template. An existing ID cannot be recycled, even
// after archival. Neither operation updates accounts or pending registrations.
func (s *PG) ChangeResourceTemplate(ctx context.Context, actor uuid.UUID, ref TemplateRef, spec *TemplateSpec) (*ResourceTemplate, error) {
	if ref.ID == uuid.Nil || ref.Revision < 0 || (spec == nil && ref.Revision == 0) {
		return nil, model.NewError(model.CodeValidationFailed, "invalid template revision")
	}
	var next *ResourceTemplate
	if spec != nil {
		next = &ResourceTemplate{TemplateRef: TemplateRef{ID: ref.ID, Revision: ref.Revision + 1}, TemplateSpec: *spec}
		next.Name = strings.TrimSpace(next.Name)
		if err := next.validate(); err != nil {
			return nil, err
		}
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	if err = requireActiveAdminTx(ctx, tx, actor); err != nil {
		return nil, err
	}

	event := model.AuditEvent{Action: "resource_template.create", ActorID: actor, ResourceType: "resource_template", ResourceID: ref.ID.String(), Decision: "info"}
	if ref.Revision > 0 {
		old, err := scanTemplate(tx.QueryRow(ctx, `UPDATE resource_template_versions SET retired_at=now()
            WHERE template_id=$1 AND revision=$2 AND retired_at IS NULL RETURNING `+templateCols, ref.ID, ref.Revision))
		if errors.Is(err, pgx.ErrNoRows) {
			return nil, templateConflict("template_changed")
		}
		if err != nil {
			return nil, err
		}
		event.Action = "resource_template.update"
		event.OldState = map[string]any{"template": old}
	}
	if next == nil {
		event.Action = "resource_template.archive"
	} else {
		_, err = tx.Exec(ctx, `INSERT INTO resource_template_versions(`+templateCols+`,created_by)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)`, next.ID, next.Revision, next.Name, next.Cores, next.MemoryGiB,
			next.Workspaces, next.HomeGiB, next.GPUs, next.Training, next.MonthlyCredits, actor)
		var pg *pgconn.PgError
		if errors.As(err, &pg) && pg.Code == "23505" {
			if pg.ConstraintName == "resource_template_name" {
				return nil, templateConflict("template_name")
			}
			return nil, templateConflict("template_changed")
		}
		if err != nil {
			return nil, err
		}
		event.NewState = map[string]any{"template": next}
	}
	if err = appendAuditTx(ctx, tx, event); err != nil {
		return nil, err
	}
	return next, tx.Commit(ctx)
}
