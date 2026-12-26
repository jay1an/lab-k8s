package store

import (
	"context"
	"fmt"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
)

// AuditFilter narrows an audit query.
type AuditFilter struct {
	ListFilter
	ActorID   *uuid.UUID
	SubjectID *uuid.UUID
	Actions   []string
	From, To  *time.Time
}

// ListAudit returns a page of audit events, newest first.
func (s *PG) ListAudit(ctx context.Context, f AuditFilter) ([]model.AuditEvent, string, error) {
	limit := clampLimit(f.Limit)
	args := []any{}
	where := []string{"1=1"}
	add := func(v any) string { args = append(args, v); return fmt.Sprintf("$%d", len(args)) }
	if f.ActorID != nil {
		where = append(where, "actor_id = "+add(*f.ActorID))
	}
	if f.SubjectID != nil {
		where = append(where, "subject_id = "+add(*f.SubjectID))
	}
	if len(f.Actions) > 0 {
		where = append(where, "action = ANY("+add(f.Actions)+")")
	}
	if f.From != nil {
		where = append(where, "occurred_at >= "+add(*f.From))
	}
	if f.To != nil {
		where = append(where, "occurred_at <= "+add(*f.To))
	}
	if f.Cursor != "" {
		t, id, err := decodeCursor(f.Cursor)
		if err != nil {
			return nil, "", model.NewError(model.CodeValidationFailed, "invalid cursor")
		}
		where = append(where, fmt.Sprintf("(occurred_at, id) < (%s, %s)", add(t), add(id)))
	}
	// The public list is an event index. Keep the internal state snapshots
	// in PostgreSQL, including when the caller is a platform administrator.
	sql := `SELECT id, action, actor_id, subject_id, resource_type, resource_id, decision, reason,
		correlation_id, source_ip, workspace_id, grant_id, occurred_at
		FROM audit_events WHERE ` + joinAnd(where) +
		` ORDER BY occurred_at DESC, id DESC LIMIT ` + add(limit+1)
	rows, err := s.pool.Query(ctx, sql, args...)
	if err != nil {
		return nil, "", err
	}
	defer rows.Close()
	var out []model.AuditEvent
	for rows.Next() {
		var e model.AuditEvent
		if err := rows.Scan(&e.ID, &e.Action, &e.ActorID, &e.SubjectID, &e.ResourceType, &e.ResourceID,
			&e.Decision, &e.Reason, &e.CorrelationID, &e.SourceIP,
			&e.WorkspaceID, &e.GrantID, &e.OccurredAt); err != nil {
			return nil, "", err
		}
		out = append(out, e)
	}
	if err := rows.Err(); err != nil {
		return nil, "", err
	}
	next := ""
	if len(out) > limit {
		out = out[:limit]
		last := out[len(out)-1]
		next = encodeCursor(last.OccurredAt, last.ID)
	}
	return out, next, nil
}
