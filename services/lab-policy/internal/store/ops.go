package store

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"

	"lab.internal/lab-policy/internal/model"
)

// CreateRequestInput is a submitted application.
type CreateRequestInput struct {
	SubjectID       uuid.UUID
	Pool            model.PoolID
	Spec            model.Spec
	GPUScope        string
	DurationSeconds int64
	Reason          string
	WorkspaceID     *uuid.UUID
	Now             time.Time
}

// CreateRequest stores a PENDING application. A duplicate pending application
// for the same subject, pool and use returns the original row. A training
// approval cannot replace a workspace approval, even for identical cards.
func (s *PG) CreateRequest(ctx context.Context, in CreateRequestInput) (*model.AccessRequest, bool, error) {
	if in.GPUScope == model.TrainingGrant {
		if err := validateTrainingRequest(in); err != nil {
			return nil, false, err
		}
	} else if in.GPUScope == "tier" || in.GPUScope == "tier_extra" {
		if in.Spec.GPUStandard+in.Spec.GPUPremium < 1 || in.Spec.GPUStandard+in.Spec.GPUPremium > 16 || in.Spec.GPUTypeID != "" ||
			in.Spec.CPUMillicores < 0 || in.Spec.MemoryBytes < 0 || in.Spec.ScratchBytes != 0 {
			return nil, false, model.NewError(model.CodeValidationFailed, "tier request requires a whole-card count without a fixed model or scratch space")
		}
	} else if err := in.Spec.Validate(); err != nil {
		return nil, false, model.NewError(model.CodeValidationFailed, "%s", err.Error())
	}
	if pool, err := model.PoolFor(in.Spec); err != nil || pool != in.Pool || (in.Spec.GPUTypeID != "" && pool == model.PoolCPU) {
		return nil, false, model.NewError(model.CodeValidationFailed, "requested resources must match the selected pool")
	}
	if in.DurationSeconds <= 0 {
		return nil, false, model.NewError(model.CodeValidationFailed, "duration_seconds must be positive")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, false, err
	}
	defer tx.Rollback(ctx)

	var status model.AccountStatus
	err = tx.QueryRow(ctx, `SELECT status FROM subjects WHERE coder_user_id=$1 FOR UPDATE`, in.SubjectID).Scan(&status)
	if err != nil {
		return nil, false, err
	}
	if err = checkRequestAccess(ctx, tx, in.SubjectID, status, in.GPUScope); err != nil {
		return nil, false, err
	}

	var existing uuid.UUID
	err = tx.QueryRow(ctx, `SELECT id FROM access_requests
        WHERE subject_id=$1 AND pool_id=$2 AND status='PENDING' AND (gpu_scope='training')=$3`,
		in.SubjectID, in.Pool, in.GPUScope == model.TrainingGrant).Scan(&existing)
	if err == nil {
		r, err := getRequestTx(ctx, tx, existing)
		return r, false, err
	}
	if !errors.Is(err, pgx.ErrNoRows) {
		return nil, false, err
	}

	if err := checkGPUModel(ctx, tx, in.Pool, in.Spec); err != nil {
		return nil, false, err
	}
	if in.GPUScope == "tier_extra" {
		if err := checkExtraCapacity(ctx, tx, in.SubjectID, in.Pool, in.Spec.GPUStandard+in.Spec.GPUPremium); err != nil {
			return nil, false, err
		}
	}

	id := uuid.New()
	created, err := scanRequest(tx.QueryRow(ctx, `
        INSERT INTO access_requests (id, subject_id, status, pool_id, cpu_millicores, memory_bytes,
			gpu_standard, gpu_premium, gpu_type_id, scratch_bytes, duration_seconds, reason, workspace_id, created_at, updated_at, gpu_scope)
		VALUES ($1,$2,'PENDING',$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$13,$14) RETURNING `+requestCols,
		id, in.SubjectID, in.Pool, in.Spec.CPUMillicores, in.Spec.MemoryBytes, in.Spec.GPUStandard,
		in.Spec.GPUPremium, in.Spec.GPUTypeID, in.Spec.ScratchBytes, in.DurationSeconds, in.Reason, in.WorkspaceID, in.Now, in.GPUScope))
	if err != nil {
		return nil, false, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "request.create", ActorID: in.SubjectID, SubjectID: &in.SubjectID,
		ResourceType: "access_request", ResourceID: id.String(), Decision: "info",
		NewState:   map[string]any{"pool": in.Pool, "spec": in.Spec, "status": "PENDING"},
		OccurredAt: in.Now,
	}); err != nil {
		return nil, false, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, false, err
	}
	return created, true, nil
}

const requestCols = `id, subject_id, status, pool_id, cpu_millicores, memory_bytes, gpu_standard,
	gpu_premium, gpu_type_id, scratch_bytes, duration_seconds, reason, workspace_id, decision_actor, decision_reason,
	decided_at, grant_id, created_at, updated_at, gpu_scope`

func scanRequest(row pgx.Row) (*model.AccessRequest, error) {
	var r model.AccessRequest
	err := row.Scan(&r.ID, &r.SubjectID, &r.Status, &r.Pool, &r.Spec.CPUMillicores, &r.Spec.MemoryBytes,
		&r.Spec.GPUStandard, &r.Spec.GPUPremium, &r.Spec.GPUTypeID, &r.Spec.ScratchBytes, &r.DurationSeconds, &r.Reason,
		&r.WorkspaceID, &r.DecisionActorID, &r.DecisionReason, &r.DecidedAt, &r.GrantID, &r.CreatedAt, &r.UpdatedAt, &r.GPUScope)
	r.GPUTier = model.GPUTierForPool(r.Pool)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	return &r, err
}

// Quota changes, dispatch and graduation all take the owner lock first.
// Lock the application in a separate statement so a late cancellation cannot
// overwrite an approval, including when the second writer waited on the owner.
func lockRequest(ctx context.Context, tx pgx.Tx, id uuid.UUID) (*model.Subject, *model.AccessRequest, error) {
	subject, err := scanSubject(tx.QueryRow(ctx, `SELECT `+subjectReadCols+` FROM subjects s
		WHERE s.coder_user_id=(SELECT subject_id FROM access_requests WHERE id=$1) FOR UPDATE OF s`, id))
	if err != nil {
		return nil, nil, err
	}
	r, err := getRequestTx(ctx, tx, id)
	return subject, r, err
}

func checkRequestAccess(ctx context.Context, tx pgx.Tx, owner uuid.UUID, status model.AccountStatus, scope string) error {
	if status != model.AccountActive {
		return model.NewError(model.CodeAccessDenied, "inactive account")
	}
	var blocked bool
	err := tx.QueryRow(ctx, `SELECT EXISTS(SELECT FROM student_services WHERE owner_id=$1 AND
       (retirement<>'' OR ($2='training' AND NOT EXISTS(SELECT FROM active_student_training WHERE owner_id=$1))))`, owner, scope).Scan(&blocked)
	if err != nil {
		return err
	}
	if blocked {
		return studentConflict("student_changed")
	}
	return nil
}

func getRequestTx(ctx context.Context, tx pgx.Tx, id uuid.UUID) (*model.AccessRequest, error) {
	return scanRequest(tx.QueryRow(ctx, `SELECT `+requestCols+` FROM access_requests WHERE id=$1 FOR UPDATE`, id))
}

// GetRequest loads one application.
func (s *PG) GetRequest(ctx context.Context, id uuid.UUID) (*model.AccessRequest, error) {
	return scanRequest(s.pool.QueryRow(ctx, `SELECT `+requestCols+` FROM access_requests WHERE id=$1`, id))
}

// RequestFilter narrows a request list.
type RequestFilter struct {
	ListFilter
	SubjectID *uuid.UUID
	Statuses  []model.RequestStatus
	Pool      *model.PoolID
}

// ListRequests returns a page of applications plus the next cursor.
func (s *PG) ListRequests(ctx context.Context, f RequestFilter) ([]model.AccessRequest, string, error) {
	limit := clampLimit(f.Limit)
	args := []any{}
	where := []string{"1=1"}
	add := func(v any) string { args = append(args, v); return fmt.Sprintf("$%d", len(args)) }
	if f.SubjectID != nil {
		where = append(where, "subject_id = "+add(*f.SubjectID))
	}
	if f.Pool != nil {
		where = append(where, "pool_id = "+add(*f.Pool))
	}
	if len(f.Statuses) > 0 {
		ss := make([]string, len(f.Statuses))
		for i, st := range f.Statuses {
			ss[i] = string(st)
		}
		where = append(where, "status = ANY("+add(ss)+")")
	}
	if f.Cursor != "" {
		t, id, err := decodeCursor(f.Cursor)
		if err != nil {
			return nil, "", model.NewError(model.CodeValidationFailed, "invalid cursor")
		}
		where = append(where, fmt.Sprintf("(created_at, id) < (%s, %s)", add(t), add(id)))
	}
	sql := `SELECT ` + requestCols + ` FROM access_requests WHERE ` + joinAnd(where) +
		` ORDER BY created_at DESC, id DESC LIMIT ` + add(limit+1)
	rows, err := s.pool.Query(ctx, sql, args...)
	if err != nil {
		return nil, "", err
	}
	defer rows.Close()
	var out []model.AccessRequest
	for rows.Next() {
		r, err := scanRequest(rows)
		if err != nil {
			return nil, "", err
		}
		out = append(out, *r)
	}
	if err := rows.Err(); err != nil {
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

// CancelRequest withdraws a pending application owned by subject.
func (s *PG) CancelRequest(ctx context.Context, id, subject uuid.UUID, reason string, now time.Time) (*model.AccessRequest, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	_, r, err := lockRequest(ctx, tx, id)
	if err != nil {
		return nil, err
	}
	if r.SubjectID != subject {
		return nil, ErrNotFound
	}
	if r.Status != model.RequestPending {
		return nil, model.NewError(model.CodeConflict, "only a pending request can be cancelled").
			WithDetail("status", string(r.Status))
	}
	updated, err := scanRequest(tx.QueryRow(ctx, `UPDATE access_requests SET status='CANCELLED',
        decision_reason=$2, decided_at=$3, updated_at=$3 WHERE id=$1 RETURNING `+requestCols,
		id, reason, now))
	if err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "request.cancel", ActorID: subject, SubjectID: &subject, ResourceType: "access_request",
		ResourceID: id.String(), Decision: "info", Reason: reason,
		OldState: map[string]any{"status": "PENDING"}, NewState: map[string]any{"status": "CANCELLED"},
		OccurredAt: now,
	}); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return updated, nil
}

// RejectRequest closes a pending application.
func (s *PG) RejectRequest(ctx context.Context, id, actor uuid.UUID, reason string, now time.Time) (*model.AccessRequest, error) {
	if reason == "" {
		return nil, model.NewError(model.CodeValidationFailed, "reason is required")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	_, r, err := lockRequest(ctx, tx, id)
	if err != nil {
		return nil, err
	}
	if r.Status != model.RequestPending {
		return nil, model.NewError(model.CodeConflict, "request is not pending")
	}
	updated, err := scanRequest(tx.QueryRow(ctx, `UPDATE access_requests SET status='REJECTED', decision_actor=$2,
        decision_reason=$3, decided_at=$4, updated_at=$4 WHERE id=$1 RETURNING `+requestCols,
		id, actor, reason, now))
	if err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "request.reject", ActorID: actor, SubjectID: &r.SubjectID, ResourceType: "access_request",
		ResourceID: id.String(), Decision: "deny", Reason: reason,
		OldState: map[string]any{"status": "PENDING"}, NewState: map[string]any{"status": "REJECTED"},
		OccurredAt: now,
	}); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return updated, nil
}

// RevokeInput binds permission to interrupt a training run to its exact job.
// Nil means the caller only confirmed revocation of an unused grant.
type RevokeInput struct {
	GrantID        uuid.UUID
	ActorID        uuid.UUID
	Reason         string
	StopTrainingID *uuid.UUID
	Now            time.Time
}

// RevokeGrant takes the same owner lock as dispatch and retirement. The
// following locked read observes any job that won the race with confirmation.
func (s *PG) RevokeGrant(ctx context.Context, in RevokeInput) (*model.Grant, error) {
	id, now := in.GrantID, in.Now
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	if _, err := scanSubject(tx.QueryRow(ctx, `SELECT `+subjectReadCols+` FROM subjects s
		WHERE s.coder_user_id=(SELECT subject_id FROM grants WHERE id=$1) FOR UPDATE OF s`, id)); err != nil {
		return nil, err
	}
	g, err := scanGrant(tx.QueryRow(ctx, `SELECT `+grantColumns+` FROM grants WHERE id=$1 FOR UPDATE`, id))
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	if g.RevokedAt != nil {
		return &g, nil // idempotent
	}
	if !sameUUID(g.ActiveTrainingID, in.StopTrainingID) {
		return nil, model.NewError(model.CodeConflict, "training using this grant changed").
			WithDetail("reason", "grant_training_changed")
	}
	if _, err := tx.Exec(ctx, `UPDATE grants SET revoked_at=$2, revoke_reason=$3 WHERE id=$1`, id, now, in.Reason); err != nil {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE ledger SET revision=revision+1, updated_at=$2
		WHERE coder_user_id=$1`, g.SubjectID, now); err != nil {
		return nil, err
	}
	previous := map[string]any{"state": g.StateAt(now)}
	if g.ActiveTrainingID != nil {
		previous["training_id"] = *g.ActiveTrainingID
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "grant.revoke", ActorID: in.ActorID, SubjectID: &g.SubjectID, ResourceType: "grant",
		ResourceID: id.String(), Decision: "deny", Reason: in.Reason,
		OldState: previous, NewState: map[string]any{"state": "REVOKED"},
		GrantID: &g.ID, OccurredAt: now,
	}); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	g.RevokedAt = &now
	g.RevokeReason = in.Reason
	return &g, nil
}

func joinAnd(parts []string) string {
	out := ""
	for i, p := range parts {
		if i > 0 {
			out += " AND "
		}
		out += p
	}
	return out
}

func isUniqueViolation(err error) bool {
	var pgErr interface{ SQLState() string }
	if errors.As(err, &pgErr) {
		return pgErr.SQLState() == "23505"
	}
	return false
}

type execer interface {
	Exec(context.Context, string, ...any) (pgconn.CommandTag, error)
}

func auditSnapshot(state map[string]any) ([]byte, error) {
	if state == nil {
		return nil, nil
	}
	return json.Marshal(state)
}

func appendAuditTx(ctx context.Context, tx execer, e model.AuditEvent) error {
	if e.ID == uuid.Nil {
		e.ID = uuid.New()
	}
	if e.OccurredAt.IsZero() {
		e.OccurredAt = time.Now().UTC()
	}
	oldState, err := auditSnapshot(e.OldState)
	if err != nil {
		return err
	}
	newState, err := auditSnapshot(e.NewState)
	if err != nil {
		return err
	}
	_, err = tx.Exec(ctx, `
		INSERT INTO audit_events (id, action, actor_id, subject_id, resource_type, resource_id, decision,
			reason, old_state, new_state, correlation_id, source_ip, workspace_id, grant_id, occurred_at)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)`,
		e.ID, e.Action, e.ActorID, e.SubjectID, e.ResourceType, e.ResourceID, e.Decision, e.Reason,
		oldState, newState, e.CorrelationID, e.SourceIP, e.WorkspaceID, e.GrantID, e.OccurredAt)
	return err
}

// AppendAudit writes one audit event outside a transaction.
func (s *PG) AppendAudit(ctx context.Context, e model.AuditEvent) error {
	return appendAuditTx(ctx, s.pool, e)
}
