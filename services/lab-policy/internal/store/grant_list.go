package store

import (
	"context"
	"fmt"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
)

// GrantFilter narrows a grant list.
type GrantFilter struct {
	At time.Time
	ListFilter
	SubjectID *uuid.UUID
	States    []model.GrantState
}

// ListGrants returns grants, optionally for one subject. Filter before slicing
// the page, using the same instant and precedence as model.Grant.StateAt.
func (s *PG) ListGrants(ctx context.Context, f GrantFilter) ([]model.Grant, string, error) {
	limit := clampLimit(f.Limit)
	args := []any{}
	where := []string{"1=1"}
	add := func(v any) string { args = append(args, v); return fmt.Sprintf("$%d", len(args)) }
	if f.SubjectID != nil {
		where = append(where, "subject_id = "+add(*f.SubjectID))
	}
	if len(f.States) > 0 {
		if f.At.IsZero() {
			f.At = time.Now().UTC()
		}
		states := make([]string, 0, len(f.States))
		for _, v := range f.States {
			states = append(states, string(v))
		}
		at := add(f.At)
		where = append(where, "(CASE WHEN revoked_at IS NOT NULL THEN 'REVOKED' "+
			"WHEN "+runDeadline+" IS NOT NULL THEN 'IN_USE' "+
			"WHEN valid_from > "+at+" THEN 'SCHEDULED' WHEN valid_until <= "+at+" THEN 'EXPIRED' "+
			"WHEN uses_consumed >= max_uses THEN 'EXHAUSTED' ELSE 'ACTIVE' END) = ANY("+add(states)+"::text[])")
	}
	if f.Cursor != "" {
		t, id, err := decodeCursor(f.Cursor)
		if err != nil {
			return nil, "", model.NewError(model.CodeValidationFailed, "invalid cursor")
		}
		where = append(where, fmt.Sprintf("(created_at, id) < (%s, %s)", add(t), add(id)))
	}
	sql := `SELECT ` + grantColumns + ` FROM grants WHERE ` + joinAnd(where) + ` ORDER BY created_at DESC, id DESC LIMIT ` + add(limit+1)
	rows, err := s.pool.Query(ctx, sql, args...)
	if err != nil {
		return nil, "", err
	}
	defer rows.Close()
	out, err := scanGrants(rows)
	if err != nil {
		return nil, "", err
	}
	next := ""
	if len(out) > limit {
		out = out[:limit]
		last := out[len(out)-1]
		next = encodeCursor(last.CreatedAt, last.ID)
	}
	return out, next, nil
}
