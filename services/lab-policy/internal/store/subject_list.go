package store

import (
	"context"
	"fmt"
	"time"

	"lab.internal/lab-policy/internal/model"
)

// SubjectFilter narrows a subject list.
type SubjectFilter struct {
	ListFilter
	Query  string
	Tier   *model.Tier
	Status *model.AccountStatus
}

// ListSubjects returns subjects with their budgets and ledgers.
func (s *PG) ListSubjects(ctx context.Context, f SubjectFilter) ([]SubjectRow, string, error) {
	limit := clampLimit(f.Limit)
	args := []any{}
	where := []string{"1=1"}
	add := func(v any) string { args = append(args, v); return fmt.Sprintf("$%d", len(args)) }
	if f.Query != "" {
		q := add("%" + f.Query + "%")
		where = append(where, "(username ILIKE "+q+" OR display_name ILIKE "+q+")")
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
	sql := `SELECT ` + subjectReadCols + `, s.created_at,
		b.cpu_millicores, b.memory_bytes, b.gpu_standard, b.gpu_premium, b.max_workspaces, b.scratch_bytes, b.home_bytes,
		l.used_cpu, l.used_memory, l.used_gpu_standard, l.used_gpu_premium, l.used_workspaces, l.used_scratch,
		l.reserved_cpu, l.reserved_memory, l.reserved_gpu_standard, l.reserved_gpu_premium,
		l.reserved_workspaces, l.reserved_scratch, l.revision
		FROM subjects s JOIN budgets b USING (coder_user_id) JOIN ledger l USING (coder_user_id)
		WHERE ` + joinAnd(where) + ` ORDER BY s.created_at DESC, s.coder_user_id DESC LIMIT ` + add(limit+1)
	rows, err := s.pool.Query(ctx, sql, args...)
	if err != nil {
		return nil, "", err
	}
	defer rows.Close()
	var out []SubjectRow
	var created []time.Time
	for rows.Next() {
		var r SubjectRow
		var created0 time.Time
		if err := rows.Scan(&r.Subject.CoderUserID, &r.Subject.Username, &r.Subject.DisplayName,
			&r.Subject.Tier, &r.Subject.IsAdmin, &r.Subject.Status, &created0,
			&r.Budget.CPUMillicores, &r.Budget.MemoryBytes, &r.Budget.GPUStandard, &r.Budget.GPUPremium,
			&r.Budget.MaxWorkspaces, &r.Budget.ScratchBytes, &r.Budget.HomeBytes,
			&r.Account.Usage.CPUMillicores, &r.Account.Usage.MemoryBytes, &r.Account.Usage.GPUStandard,
			&r.Account.Usage.GPUPremium, &r.Account.Usage.Workspaces, &r.Account.Usage.ScratchBytes,
			&r.Account.Reserved.CPUMillicores, &r.Account.Reserved.MemoryBytes, &r.Account.Reserved.GPUStandard,
			&r.Account.Reserved.GPUPremium, &r.Account.Reserved.Workspaces, &r.Account.Reserved.ScratchBytes,
			&r.Account.Revision); err != nil {
			return nil, "", err
		}
		r.Account.Limits = r.Budget
		out = append(out, r)
		created = append(created, created0)
	}
	if err := rows.Err(); err != nil {
		return nil, "", err
	}
	next := ""
	if len(out) > limit {
		out = out[:limit]
		created = created[:limit]
		last := out[len(out)-1]
		next = encodeCursor(created[len(created)-1], last.Subject.CoderUserID)
	}
	return out, next, nil
}
