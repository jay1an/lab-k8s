package store

import (
	"context"
	"fmt"
	"time"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

// SubjectFilter narrows a subject list.
type SubjectFilter struct {
	ListFilter
	Query  string
	Tier   *model.Tier
	Status *model.AccountStatus
}

// SubjectRow contains everything needed to render an admin roster item.
// RegisteredRole is a fallback display label, never an authorization input.
type SubjectRow struct {
	Subject        model.Subject
	Account        engine.Account
	Home           model.Home
	RegisteredRole string
}

const subjectViewCols = homeReadCols + `, ` + subjectReadCols + `, ` + accountReadCols + `, COALESCE(m.academic_role,'')`

const subjectViewFrom = `FROM subjects s
    JOIN budgets b USING (coder_user_id)
    JOIN ledger l USING (coder_user_id)
    LEFT JOIN homes h USING (coder_user_id)
    LEFT JOIN member_registrations m USING (coder_user_id)`

func (r *SubjectRow) destinations() []any {
	fields := homeFields(&r.Home)
	fields = append(fields, subjectFields(&r.Subject)...)
	fields = append(fields, accountFields(&r.Account)...)
	return append(fields, &r.RegisteredRole)
}

// ListSubjects reads one page in one snapshot. Each joined table is unique by
// coder_user_id, so registration status cannot shift a cursor or duplicate a row.
func (s *PG) ListSubjects(ctx context.Context, f SubjectFilter) ([]SubjectRow, string, error) {
	limit := clampLimit(f.Limit)
	args := []any{}
	where := []string{"1=1"}
	add := func(v any) string { args = append(args, v); return fmt.Sprintf("$%d", len(args)) }
	if f.Query != "" {
		q := add("%" + f.Query + "%")
		where = append(where, "(s.username ILIKE "+q+" OR s.display_name ILIKE "+q+")")
	}
	if f.Tier != nil {
		where = append(where, "s.tier = "+add(string(*f.Tier)))
	}
	if f.Status != nil {
		where = append(where, "s.status = "+add(string(*f.Status)))
	}
	if f.Cursor != "" {
		t, id, err := decodeCursor(f.Cursor)
		if err != nil {
			return nil, "", model.NewError(model.CodeValidationFailed, "invalid cursor")
		}
		where = append(where, fmt.Sprintf("(s.created_at, s.coder_user_id) < (%s, %s)", add(t), add(id)))
	}
	sql := `SELECT ` + subjectViewCols + `, s.created_at ` + subjectViewFrom + `
        WHERE ` + joinAnd(where) + ` ORDER BY s.created_at DESC, s.coder_user_id DESC LIMIT ` + add(limit+1)
	rows, err := s.pool.Query(ctx, sql, args...)
	if err != nil {
		return nil, "", err
	}
	defer rows.Close()
	var out []SubjectRow
	var created time.Time
	var next string
	for rows.Next() {
		if len(out) == limit {
			next = encodeCursor(created, out[len(out)-1].Subject.CoderUserID)
			break
		}
		// Keep a broken home visible as an error, as GetHome did. An inner
		// join would silently drop the owner and could hide missing storage.
		if rows.RawValues()[0] == nil {
			return nil, "", ErrNotFound
		}
		var r SubjectRow
		dest := append(r.destinations(), &created)
		if err := rows.Scan(dest...); err != nil {
			return nil, "", err
		}
		out = append(out, r)
	}
	rows.Close()
	if err := rows.Err(); err != nil {
		return nil, "", err
	}
	return out, next, nil
}
