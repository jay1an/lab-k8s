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

	if in.GPUScope == "tier_extra" {
		if err := checkExtraCapacity(ctx, tx, in.SubjectID, in.Pool, in.Spec.GPUStandard+in.Spec.GPUPremium); err != nil {
			return nil, false, err
		}
	}

	id := uuid.New()
	_, err = tx.Exec(ctx, `
        INSERT INTO access_requests (id, subject_id, status, pool_id, cpu_millicores, memory_bytes,
			gpu_standard, gpu_premium, gpu_type_id, scratch_bytes, duration_seconds, reason, workspace_id, created_at, updated_at, gpu_scope)
		VALUES ($1,$2,'PENDING',$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$13,$14)`,
		id, in.SubjectID, in.Pool, in.Spec.CPUMillicores, in.Spec.MemoryBytes, in.Spec.GPUStandard,
		in.Spec.GPUPremium, in.Spec.GPUTypeID, in.Spec.ScratchBytes, in.DurationSeconds, in.Reason, in.WorkspaceID, in.Now, in.GPUScope)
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
	r, err := s.GetRequest(ctx, id)
	return r, true, err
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
	subject, err := scanSubject(tx.QueryRow(ctx, `SELECT `+subjectCols+` FROM subjects
        WHERE coder_user_id=(SELECT subject_id FROM access_requests WHERE id=$1) FOR UPDATE`, id))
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
	if _, err := tx.Exec(ctx, `UPDATE access_requests SET status='CANCELLED', decision_reason=$2, decided_at=$3, updated_at=$3 WHERE id=$1`,
		id, reason, now); err != nil {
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
	return s.GetRequest(ctx, id)
}

// ApproveInput is an administrator decision.
type GPULimitChange struct {
	Pool     model.PoolID
	Expected int
	Desired  int
}

type ApproveInput struct {
	RunSeconds     int
	RequestID      uuid.UUID
	GPUCount       int
	ActorID        uuid.UUID
	ValidFrom      time.Time
	ValidUntil     time.Time
	Reason         string
	Now            time.Time
	GPULimitChange *GPULimitChange
}

// ApproveRequest issues a grant in one transaction. Concurrent duplicate
// approvals cannot both win because the request row is locked and re-checked.
func (s *PG) ApproveRequest(ctx context.Context, in ApproveInput) (*model.AccessRequest, *model.Grant, error) {
	if !in.ValidUntil.After(in.ValidFrom) {
		return nil, nil, model.NewError(model.CodeValidationFailed, "valid_until must be after valid_from")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, nil, err
	}
	defer tx.Rollback(ctx)

	subject, r, err := lockRequest(ctx, tx, in.RequestID)
	if err != nil {
		return nil, nil, err
	}
	if r.Status != model.RequestPending {
		return nil, nil, model.NewError(model.CodeConflict, "request is not pending").
			WithDetail("status", string(r.Status))
	}
	if r.SubjectID == in.ActorID {
		return nil, nil, model.NewError(model.CodeAccessDenied, "administrators cannot approve their own request").
			WithDetail("reason", "self_approval")
	}
	if err := checkRequestAccess(ctx, tx, r.SubjectID, subject.Status, r.GPUScope); err != nil {
		return nil, nil, err
	}
	required := in.GPUCount
	if required == 0 {
		required = r.Spec.GPUStandard + r.Spec.GPUPremium
	}
	gpuRequest := r.Spec.GPUStandard+r.Spec.GPUPremium > 0 || r.Pool == model.PoolGPUStandard || r.Pool == model.PoolGPUPremium
	if r.GPUScope == model.TrainingGrant {
		if err := validateTrainingApproval(in, r, *subject); err != nil {
			return nil, nil, err
		}
	} else if in.RunSeconds != 0 {
		return nil, nil, model.NewError(model.CodeValidationFailed, "only a training approval has a run budget")
	}
	tierRequest := r.GPUScope == "tier"
	if in.GPULimitChange != nil && (r.GPUScope == "tier_extra" || !gpuRequest) {
		return nil, nil, model.NewError(model.CodeValidationFailed, "a temporary grant cannot change the permanent GPU budget")
	}
	needsLimit := tierRequest || in.GPULimitChange != nil
	var currentLimit int
	limitColumn := ""
	if gpuRequest && needsLimit {
		switch r.Pool {
		case model.PoolGPUStandard:
			limitColumn = "gpu_standard"
		case model.PoolGPUPremium:
			limitColumn = "gpu_premium"
		}
		if limitColumn == "" {
			return nil, nil, model.NewError(model.CodeValidationFailed, "GPU request has an invalid pool")
		}
		if err := tx.QueryRow(ctx, `SELECT `+limitColumn+` FROM budgets WHERE coder_user_id=$1 FOR UPDATE`, r.SubjectID).Scan(&currentLimit); err != nil {
			return nil, nil, err
		}
	}
	if in.GPULimitChange != nil {
		ch := in.GPULimitChange
		if !gpuRequest || ch.Pool != r.Pool || (ch.Pool != model.PoolGPUStandard && ch.Pool != model.PoolGPUPremium) {
			return nil, nil, model.NewError(model.CodeValidationFailed, "gpu_limit_change pool does not match this GPU request")
		}
		needed := currentLimit
		if required > needed {
			needed = required
		}
		if ch.Expected != currentLimit {
			return nil, nil, model.NewError(model.CodeConflict, "GPU account limit changed concurrently").
				WithDetail("reason", "gpu_limit_changed").WithDetail("pool", string(r.Pool)).
				WithDetail("current", currentLimit).WithDetail("required", required)
		}
		if ch.Desired > model.MaxGPUCount || ch.Desired < 0 {
			return nil, nil, model.NewError(model.CodeValidationFailed, "gpu_limit_change desired is out of range")
		}
		if ch.Desired != needed {
			return nil, nil, model.NewError(model.CodeConflict, "gpu_limit_change must select the minimal legal new limit").
				WithDetail("reason", "gpu_limit_required").WithDetail("pool", string(r.Pool)).
				WithDetail("current", currentLimit).WithDetail("required", required).WithDetail("desired", ch.Desired)
		}
		if ch.Desired < currentLimit {
			return nil, nil, model.NewError(model.CodeConflict, "GPU account limit cannot be lowered by approval").
				WithDetail("reason", "gpu_limit_changed").WithDetail("pool", string(r.Pool)).
				WithDetail("current", currentLimit).WithDetail("required", required)
		}
		if ch.Desired != currentLimit {
			if _, err := tx.Exec(ctx, `UPDATE budgets SET `+limitColumn+`=$2, updated_at=$3 WHERE coder_user_id=$1`, r.SubjectID, ch.Desired, in.Now); err != nil {
				return nil, nil, err
			}
		}
	} else if tierRequest && gpuRequest && required > currentLimit {
		return nil, nil, model.NewError(model.CodeConflict, "GPU account limit is insufficient; explicitly adjust the limit before approval").
			WithDetail("reason", "gpu_limit_required").WithDetail("pool", string(r.Pool)).
			WithDetail("current", currentLimit).WithDetail("required", required).
			WithDetail("account_limit_cards", currentLimit).WithDetail("approved_gpu_count", required).
			WithDetail("legacy_reason", "approved_gpu_count_exceeds_account_limit")
	}
	if r.GPUScope == "tier_extra" {
		if err := checkExtraCapacity(ctx, tx, r.SubjectID, r.Pool, required); err != nil {
			return nil, nil, err
		}
		var existing int
		if err := tx.QueryRow(ctx, `SELECT count(*) FROM grants WHERE subject_id=$1 AND pool_id=$2 AND gpu_scope='tier_extra'
			AND revoked_at IS NULL AND valid_from < $4 AND valid_until > $3`, r.SubjectID, r.Pool, in.ValidFrom, in.ValidUntil).Scan(&existing); err != nil {
			return nil, nil, err
		}
		if existing > 0 {
			return nil, nil, model.NewError(model.CodeConflict, "an extra-card grant already overlaps this validity window")
		}
	}
	if r.GPUScope == "tier" {
		count := in.GPUCount
		if count == 0 {
			count = r.Spec.GPUStandard + r.Spec.GPUPremium
		}
		var limit *int
		if r.Pool == model.PoolGPUPremium {
			if err := tx.QueryRow(ctx, `SELECT gpu_premium FROM budgets WHERE coder_user_id=$1`, r.SubjectID).Scan(&limit); err != nil {
				return nil, nil, err
			}
		} else {
			if err := tx.QueryRow(ctx, `SELECT gpu_standard FROM budgets WHERE coder_user_id=$1`, r.SubjectID).Scan(&limit); err != nil {
				return nil, nil, err
			}
		}
		limitCards := 0
		if limit != nil {
			limitCards = *limit
		}
		if count > limitCards {
			return nil, nil, model.NewError(model.CodeQuotaExceeded,
				"approved GPU count exceeds the account pool limit").
				WithDetail("reason", "approved_gpu_count_exceeds_account_limit").
				WithDetail("account_limit_cards", limitCards).
				WithDetail("approved_gpu_count", count).
				WithDetail("pool", string(r.Pool))
		}
		var existing int
		if err := tx.QueryRow(ctx, `SELECT count(*) FROM grants WHERE subject_id=$1 AND pool_id=$2 AND gpu_scope='tier'
			AND revoked_at IS NULL AND valid_from < $4 AND valid_until > $3`, r.SubjectID, r.Pool, in.ValidFrom, in.ValidUntil).Scan(&existing); err != nil {
			return nil, nil, err
		}
		if existing > 0 {
			return nil, nil, model.NewError(model.CodeConflict, "a tier grant already overlaps this validity window; revoke it or choose a non-overlapping window")
		}
	}

	grantSpec := r.Spec
	count := in.GPUCount
	if count == 0 {
		count = r.Spec.GPUStandard + r.Spec.GPUPremium
	}
	if count < 0 || count > r.Spec.GPUStandard+r.Spec.GPUPremium || (r.GPUScope == "tier" || r.GPUScope == "tier_extra" || r.GPUScope == model.TrainingGrant) && count < 1 {
		return nil, nil, model.NewError(model.CodeValidationFailed, "approved gpu_count must be between 1 and the requested count")
	}
	if r.GPUScope == "tier" || r.GPUScope == "tier_extra" || r.GPUScope == model.TrainingGrant {
		grantSpec.GPUStandard, grantSpec.GPUPremium = 0, 0
		if r.Pool == model.PoolGPUPremium {
			grantSpec.GPUPremium = count
		} else {
			grantSpec.GPUStandard = count
		}
	}
	maxUses, maxConcurrent := 1, 1
	if r.GPUScope == "tier" || r.GPUScope == "tier_extra" {
		// A tier grant is bounded by its validity and live card count, not by
		// a small lifetime reservation count.
		maxUses, maxConcurrent = 1<<30, count
	}
	g := &model.Grant{
		ID: uuid.New(), GPUTier: model.GPUTierForPool(r.Pool), SubjectID: r.SubjectID, RequestID: r.ID, Pool: r.Pool,
		MaxSpec: grantSpec, GPUScope: r.GPUScope, MaxUses: maxUses, MaxConcurrent: maxConcurrent, WorkspaceID: r.WorkspaceID,
		ValidFrom: in.ValidFrom, ValidUntil: in.ValidUntil, CreatedBy: in.ActorID, CreatedAt: in.Now,
	}
	// Reuse the requested duration when the caller did not narrow the window.
	if r.GPUScope == model.TrainingGrant {
		g.RunSeconds = in.RunSeconds
	} else if in.ValidUntil.Sub(in.ValidFrom) > time.Duration(r.DurationSeconds)*time.Second {
		g.ValidUntil = in.ValidFrom.Add(time.Duration(r.DurationSeconds) * time.Second)
	}
	if _, err := tx.Exec(ctx, `
		INSERT INTO grants (id, subject_id, request_id, pool_id, max_cpu, max_memory, max_gpu_standard,
			max_gpu_premium, gpu_type_id, max_scratch, max_uses, max_concurrent, workspace_id, valid_from, valid_until, created_by, created_at, gpu_scope, run_seconds)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19)`,
		g.ID, g.SubjectID, g.RequestID, g.Pool, g.MaxSpec.CPUMillicores, g.MaxSpec.MemoryBytes,
		g.MaxSpec.GPUStandard, g.MaxSpec.GPUPremium, g.MaxSpec.GPUTypeID, g.MaxSpec.ScratchBytes, g.MaxUses, g.MaxConcurrent,
		g.WorkspaceID, g.ValidFrom, g.ValidUntil, g.CreatedBy, g.CreatedAt, g.GPUScope, g.RunSeconds); err != nil {
		return nil, nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE access_requests SET status='APPROVED', decision_actor=$2, decision_reason=$3,
		decided_at=$4, grant_id=$5, updated_at=$4 WHERE id=$1`, r.ID, in.ActorID, in.Reason, in.Now, g.ID); err != nil {
		return nil, nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE ledger SET revision=revision+1, updated_at=$2
		WHERE coder_user_id=$1`, r.SubjectID, in.Now); err != nil {
		return nil, nil, err
	}
	if in.GPULimitChange != nil && in.GPULimitChange.Desired != currentLimit {
		if err := appendAuditTx(ctx, tx, model.AuditEvent{
			Action: "user.gpu_limit.update", ActorID: in.ActorID, SubjectID: &r.SubjectID,
			ResourceType: "budget", ResourceID: string(r.Pool), Decision: "allow", Reason: in.Reason,
			OldState: map[string]any{"pool": string(r.Pool), "limit": currentLimit},
			NewState: map[string]any{"pool": string(r.Pool), "limit": in.GPULimitChange.Desired, "required": required,
				"valid_until": g.ValidUntil},
			OccurredAt: in.Now,
		}); err != nil {
			return nil, nil, err
		}
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "request.approve", ActorID: in.ActorID, SubjectID: &r.SubjectID, ResourceType: "access_request",
		ResourceID: r.ID.String(), Decision: "allow", Reason: in.Reason,
		OldState: map[string]any{"status": "PENDING"},
		NewState: map[string]any{"status": "APPROVED", "grant_id": g.ID, "valid_until": g.ValidUntil, "scope": g.GPUScope, "run_seconds": g.RunSeconds},
		GrantID:  &g.ID, OccurredAt: in.Now,
	}); err != nil {
		return nil, nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, nil, err
	}
	rr, err := s.GetRequest(ctx, r.ID)
	if err != nil {
		return nil, nil, err
	}
	return rr, g, nil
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
	if _, err := tx.Exec(ctx, `UPDATE access_requests SET status='REJECTED', decision_actor=$2,
		decision_reason=$3, decided_at=$4, updated_at=$4 WHERE id=$1`, id, actor, reason, now); err != nil {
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
	return s.GetRequest(ctx, id)
}

// RevokeGrant stops future use of a grant. Running workloads are not deleted
// here; that is an explicit, separately audited lifecycle action.
func (s *PG) RevokeGrant(ctx context.Context, id, actor uuid.UUID, reason string, now time.Time) (*model.Grant, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	if _, err := scanSubject(tx.QueryRow(ctx, `SELECT `+subjectCols+` FROM subjects
        WHERE coder_user_id=(SELECT subject_id FROM grants WHERE id=$1) FOR UPDATE`, id)); err != nil {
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
	if _, err := tx.Exec(ctx, `UPDATE grants SET revoked_at=$2, revoke_reason=$3 WHERE id=$1`, id, now, reason); err != nil {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE ledger SET revision=revision+1, updated_at=$2
		WHERE coder_user_id=$1`, g.SubjectID, now); err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "grant.revoke", ActorID: actor, SubjectID: &g.SubjectID, ResourceType: "grant",
		ResourceID: id.String(), Decision: "deny", Reason: reason,
		OldState: map[string]any{"state": g.StateAt(now)}, NewState: map[string]any{"state": "REVOKED"},
		GrantID: &g.ID, OccurredAt: now,
	}); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	g.RevokedAt = &now
	g.RevokeReason = reason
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

func appendAuditTx(ctx context.Context, tx execer, e model.AuditEvent) error {
	if e.ID == uuid.Nil {
		e.ID = uuid.New()
	}
	if e.OccurredAt.IsZero() {
		e.OccurredAt = time.Now().UTC()
	}
	var oldState, newState []byte
	if e.OldState != nil {
		oldState, _ = json.Marshal(e.OldState)
	}
	if e.NewState != nil {
		newState, _ = json.Marshal(e.NewState)
	}
	_, err := tx.Exec(ctx, `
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
