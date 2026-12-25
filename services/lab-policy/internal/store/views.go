package store

import (
	"context"
	"errors"
	"fmt"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

// RegisterBindingInput is a workspace binding proposed by the bridge. The
// namespace is derived server side; a mismatching value is rejected.
type RegisterBindingInput struct {
	WorkspaceID       uuid.UUID
	WorkspaceName     string
	SubjectID         uuid.UUID
	TemplateID        uuid.UUID
	TemplateVersionID uuid.UUID
	Namespace         string
	Pool              model.PoolID
	Spec              model.Spec
	ReservationID     uuid.UUID
	BuildID           *uuid.UUID
	Now               time.Time
}

// RegisterBinding records the immutable workspace link. Re-registering an
// identical binding is idempotent; a conflict is a security signal.
func (s *PG) RegisterBinding(ctx context.Context, in RegisterBindingInput) (*model.WorkspaceBinding, error) {
	want := model.NamespaceFor(in.SubjectID)
	if in.Namespace != "" && in.Namespace != want {
		return nil, model.NewError(model.CodeAccessDenied, "namespace does not match the server derivation").
			WithDetail("reason", "namespace_mismatch").
			WithDetail("expected", want)
	}
	b := &model.WorkspaceBinding{
		WorkspaceID: in.WorkspaceID, WorkspaceName: in.WorkspaceName, CoderUserID: in.SubjectID,
		TemplateID: in.TemplateID, TemplateVersionID: in.TemplateVersionID, Namespace: want,
		Pool: in.Pool, Spec: in.Spec, ReservationID: in.ReservationID, BuildID: in.BuildID,
		RegisteredAt: in.Now,
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)

	var existing model.WorkspaceBinding
	err = tx.QueryRow(ctx, `SELECT workspace_id, workspace_name, coder_user_id, template_id, template_version_id,
		namespace, pool_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium, scratch_bytes,
		reservation_id, build_id, registered_at FROM workspace_bindings WHERE workspace_id=$1`, in.WorkspaceID).
		Scan(&existing.WorkspaceID, &existing.WorkspaceName, &existing.CoderUserID, &existing.TemplateID,
			&existing.TemplateVersionID, &existing.Namespace, &existing.Pool, &existing.Spec.CPUMillicores,
			&existing.Spec.MemoryBytes, &existing.Spec.GPUStandard, &existing.Spec.GPUPremium,
			&existing.Spec.ScratchBytes, &existing.ReservationID, &existing.BuildID, &existing.RegisteredAt)
	if err == nil {
		if existing.CoderUserID == b.CoderUserID && existing.TemplateID == b.TemplateID &&
			existing.Spec == b.Spec && existing.Namespace == b.Namespace {
			return &existing, tx.Commit(ctx)
		}
		_ = appendAuditTx(ctx, tx, model.AuditEvent{
			Action: "binding.conflict", ActorID: uuid.Nil, SubjectID: &in.SubjectID,
			ResourceType: "workspace_binding", ResourceID: in.WorkspaceID.String(), Decision: "deny",
			Reason: "binding_mismatch", WorkspaceID: &in.WorkspaceID, OccurredAt: in.Now,
		})
		if err := tx.Commit(ctx); err != nil {
			return nil, err
		}
		return nil, model.NewError(model.CodeConflict, "workspace already bound to a different owner or spec").
			WithDetail("reason", "binding_mismatch")
	}
	if !errors.Is(err, pgx.ErrNoRows) {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `INSERT INTO workspace_bindings (workspace_id, workspace_name, coder_user_id,
		template_id, template_version_id, namespace, pool_id, cpu_millicores, memory_bytes, gpu_standard,
		gpu_premium, gpu_type_id, scratch_bytes, reservation_id, build_id, registered_at)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16)`,
		b.WorkspaceID, b.WorkspaceName, b.CoderUserID, b.TemplateID, b.TemplateVersionID, b.Namespace,
		b.Pool, b.Spec.CPUMillicores, b.Spec.MemoryBytes, b.Spec.GPUStandard, b.Spec.GPUPremium,
		b.Spec.GPUTypeID, b.Spec.ScratchBytes, b.ReservationID, b.BuildID, b.RegisteredAt); err != nil {
		if isUniqueViolation(err) {
			return nil, model.NewError(model.CodeConflict, "namespace already bound to another workspace").
				WithDetail("reason", "namespace_taken")
		}
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "binding.register", ActorID: uuid.Nil, SubjectID: &in.SubjectID,
		ResourceType: "workspace_binding", ResourceID: b.WorkspaceID.String(), Decision: "info",
		NewState:    map[string]any{"namespace": b.Namespace, "spec": b.Spec, "pool": b.Pool},
		WorkspaceID: &b.WorkspaceID, OccurredAt: in.Now,
	}); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return b, nil
}

// GetBinding loads a workspace binding.
func (s *PG) GetBinding(ctx context.Context, ws uuid.UUID) (*model.WorkspaceBinding, error) {
	var b model.WorkspaceBinding
	err := s.pool.QueryRow(ctx, `SELECT workspace_id, workspace_name, coder_user_id, template_id,
		template_version_id, namespace, pool_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium,
		scratch_bytes, reservation_id, build_id, registered_at FROM workspace_bindings WHERE workspace_id=$1`, ws).
		Scan(&b.WorkspaceID, &b.WorkspaceName, &b.CoderUserID, &b.TemplateID, &b.TemplateVersionID,
			&b.Namespace, &b.Pool, &b.Spec.CPUMillicores, &b.Spec.MemoryBytes, &b.Spec.GPUStandard,
			&b.Spec.GPUPremium, &b.Spec.ScratchBytes, &b.ReservationID, &b.BuildID, &b.RegisteredAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	return &b, err
}

// Snapshot is the read-only admission view for W3. It never writes.
func (s *PG) Snapshot(ctx context.Context, id uuid.UUID) (*model.PolicySnapshot, error) {
	sub, err := s.GetSubject(ctx, id)
	if err != nil {
		return nil, err
	}
	acct, err := s.GetAccount(ctx, id)
	if err != nil {
		return nil, err
	}
	home, err := s.GetHome(ctx, id)
	if err != nil {
		return nil, err
	}
	grants, err := s.GrantsForSubject(ctx, id)
	if err != nil {
		return nil, err
	}
	now := time.Now().UTC()
	var active []model.Grant
	var allowed []model.PoolID
	for _, g := range grants {
		if g.StateAt(now) == model.GrantActive {
			active = append(active, g)
		}
	}
	for _, p := range []model.PoolID{model.PoolCPU, model.PoolGPUStandard, model.PoolGPUPremium} {
		if engine.TierAllows(sub.Tier, p) {
			allowed = append(allowed, p)
		}
	}
	for _, g := range active {
		found := false
		for _, p := range allowed {
			if p == g.Pool {
				found = true
			}
		}
		if !found {
			allowed = append(allowed, g.Pool)
		}
	}
	return &model.PolicySnapshot{
		Subject: *sub, Limits: acct.Limits, Usage: acct.Usage, Reserved: acct.Reserved,
		EffectiveGrants: active, HomeReady: home.Status == model.HomeReady && home.Configured(),
		PoolsAllowed: allowed, Revision: acct.Revision, ObservedAt: now,
	}, nil
}

// UpdateHome replaces the storage record (called by the storage executor).
func (s *PG) UpdateHome(ctx context.Context, h model.Home, actor uuid.UUID) (*model.Home, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	if _, err := tx.Exec(ctx, `UPDATE homes SET status=$2, hard_limit_bytes=$3, used_bytes=$4, enforce=$5,
		backend_kind=$6, volume_name=$7, uid=$8, gid=$9, project_id=$10, registered_at=$11,
		last_error_code=$12, last_error_msg=$13, last_error_at=$14, last_error_retryable=$15,
		provision_task_id=$16, updated_at=now() WHERE coder_user_id=$1`,
		h.CoderUserID, h.Status, h.HardLimitBytes, h.UsedBytes, h.Enforce, h.BackendKind, h.VolumeName,
		h.UID, h.GID, h.ProjectID, h.RegisteredAt, h.LastErrorCode, h.LastErrorMsg, h.LastErrorAt,
		h.LastErrorRetry, h.ProvisionTaskID); err != nil {
		return nil, err
	}
	action := "home.provision.ready"
	if h.Status == model.HomeFailed {
		action = "home.provision.fail"
	}
	if _, err := tx.Exec(ctx, `UPDATE ledger SET revision=revision+1, updated_at=now()
		WHERE coder_user_id=$1`, h.CoderUserID); err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: action, ActorID: actor, SubjectID: &h.CoderUserID, ResourceType: "home",
		ResourceID: h.CoderUserID.String(), Decision: "info", Reason: h.LastErrorCode,
		NewState:   map[string]any{"status": h.Status, "hard_limit_bytes": h.HardLimitBytes},
		OccurredAt: time.Now().UTC(),
	}); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetHome(ctx, h.CoderUserID)
}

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

// SubjectPatch is a partial administrator update.
type SubjectPatch struct {
	Tier   *model.Tier
	Status *model.AccountStatus
	Budget *model.Budget
	Reason string
}

func equalGPUQuota(a, b *int) bool {
	return a == b || a != nil && b != nil && *a == *b
}

// UpdateSubject applies an administrator change and audits the before/after.
func (s *PG) UpdateSubject(ctx context.Context, id, actor uuid.UUID, p SubjectPatch, now time.Time) (*model.Subject, *engine.Account, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, nil, err
	}
	defer tx.Rollback(ctx)
	var sub model.Subject
	err = tx.QueryRow(ctx, `SELECT `+subjectCols+` FROM subjects WHERE coder_user_id=$1 FOR UPDATE`, id).
		Scan(&sub.CoderUserID, &sub.Username, &sub.DisplayName, &sub.Tier, &sub.IsAdmin, &sub.Status)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil, ErrNotFound
	}
	if err != nil {
		return nil, nil, err
	}
	var home *model.Home
	var retiring, managed bool
	if err = tx.QueryRow(ctx, `SELECT EXISTS(SELECT FROM student_services WHERE owner_id=$1 AND retirement<>''),
        EXISTS(SELECT FROM student_services WHERE owner_id=$1)`, id).Scan(&retiring, &managed); err != nil {
		return nil, nil, err
	}
	if retiring {
		return nil, nil, studentConflict("student_retired")
	}
	var oldHomeTarget *int64
	var acct *engine.Account
	if p.Budget != nil {
		home, err = loadHomeTx(ctx, tx, id)
		if err != nil {
			return nil, nil, err
		}
		acct, err = loadAccountTx(ctx, tx, id)
		if err != nil {
			return nil, nil, err
		}
		oldHomeTarget = acct.Limits.HomeBytes
	}
	// Keep one writer for GPU entitlements. An older admin tab must not
	// accidentally replace the new selection while changing CPU or storage.
	if managed && ((p.Tier != nil && *p.Tier != sub.Tier) || (p.Budget != nil &&
		(!equalGPUQuota(p.Budget.GPUStandard, acct.Limits.GPUStandard) || !equalGPUQuota(p.Budget.GPUPremium, acct.Limits.GPUPremium)))) {
		return nil, nil, studentConflict("student_changed")
	}
	old := map[string]any{"tier": sub.Tier, "status": sub.Status}
	if p.Tier != nil {
		if !p.Tier.Valid() {
			return nil, nil, model.NewError(model.CodeValidationFailed, "invalid tier")
		}
		sub.Tier = *p.Tier
	}
	if p.Status != nil {
		if managed && *p.Status != sub.Status && *p.Status == model.AccountSuspended {
			var busy bool
			if err = tx.QueryRow(ctx, `SELECT `+studentBusy+` FROM student_services p WHERE p.owner_id=$1`, id).Scan(&busy); err != nil {
				return nil, nil, err
			}
			if busy {
				return nil, nil, studentConflict("student_busy")
			}
		}
		if *p.Status != model.AccountActive && *p.Status != model.AccountSuspended {
			return nil, nil, model.NewError(model.CodeValidationFailed, "invalid status")
		}
		sub.Status = *p.Status
	}
	if _, err := tx.Exec(ctx, `UPDATE subjects SET tier=$2, status=$3, updated_at=$4 WHERE coder_user_id=$1`,
		id, sub.Tier, sub.Status, now); err != nil {
		return nil, nil, err
	}
	var resizeTask *uuid.UUID
	if p.Budget != nil {
		homeBytes := p.Budget.HomeBytes
		if home != nil && home.Configured() && homeBytes == nil {
			// An omitted field in a PATCH is not permission to remove the hard
			// limit; only an explicit positive target can change it.
			homeBytes = oldHomeTarget
			if homeBytes == nil {
				homeBytes = home.HardLimitBytes
			}
		}
		if home != nil && homeBytes != nil &&
			(oldHomeTarget == nil || *homeBytes != *oldHomeTarget || home.Status == model.HomeFailed) {
			resizeTask, err = prepareHomeTargetTx(ctx, tx, id, homeBytes, now)
			if err != nil {
				return nil, nil, err
			}
		}
		p.Budget.HomeBytes = homeBytes
		if _, err := tx.Exec(ctx, `UPDATE budgets SET cpu_millicores=$2, memory_bytes=$3, gpu_standard=$4,
			gpu_premium=$5, max_workspaces=$6, scratch_bytes=$7, home_bytes=$8, updated_at=$9
			WHERE coder_user_id=$1`,
			id, p.Budget.CPUMillicores, p.Budget.MemoryBytes, p.Budget.GPUStandard, p.Budget.GPUPremium,
			p.Budget.MaxWorkspaces, p.Budget.ScratchBytes, p.Budget.HomeBytes, now); err != nil {
			return nil, nil, err
		}
	}
	newState := map[string]any{"tier": sub.Tier, "status": sub.Status}
	if p.Budget != nil {
		newState["budget"] = p.Budget
	}
	if _, err := tx.Exec(ctx, `UPDATE ledger SET revision=revision+1, updated_at=$2
		WHERE coder_user_id=$1`, id, now); err != nil {
		return nil, nil, err
	}
	action := "user.tier.update"
	if p.Budget != nil {
		action = "user.budget.update"
	}
	if resizeTask != nil {
		action = "home.resize.request"
		newState["home_task_id"] = resizeTask
		newState["home_target_bytes"] = p.Budget.HomeBytes
	}
	if p.Status != nil {
		action = "user.status.update"
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: action, ActorID: actor, SubjectID: &id, ResourceType: "subject",
		ResourceID: id.String(), Decision: "info", Reason: p.Reason,
		OldState: old, NewState: newState, OccurredAt: now,
	}); err != nil {
		return nil, nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, nil, err
	}
	acct, err = s.GetAccount(ctx, id)
	return &sub, acct, err
}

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
	sql := `SELECT id, action, actor_id, subject_id, resource_type, resource_id, decision, reason,
		old_state, new_state, correlation_id, source_ip, workspace_id, grant_id, occurred_at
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
		var oldState, newState []byte
		if err := rows.Scan(&e.ID, &e.Action, &e.ActorID, &e.SubjectID, &e.ResourceType, &e.ResourceID,
			&e.Decision, &e.Reason, &oldState, &newState, &e.CorrelationID, &e.SourceIP,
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

// UsageEntry is one observation reported by W3/W1.
type UsageEntry struct {
	WorkspaceID uuid.UUID
	CoderUserID uuid.UUID
	Namespace   string
	Spec        model.Spec
	Source      string
	ObservedAt  time.Time
}

// Drift describes a mismatch between the ledger and observed objects.
type Drift struct {
	WorkspaceID uuid.UUID `json:"workspace_id"`
	Kind        string    `json:"kind"`
	Detail      string    `json:"detail"`
}

// ReportUsage records observations. It never changes the ledger.
func (s *PG) ReportUsage(ctx context.Context, entries []UsageEntry) (int, []Drift, error) {
	accepted := 0
	for _, e := range entries {
		_, err := s.pool.Exec(ctx, `INSERT INTO usage_reports (workspace_id, coder_user_id, namespace,
			cpu_millicores, memory_bytes, gpu_standard, gpu_premium, scratch_bytes, source, observed_at)
			VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10) ON CONFLICT DO NOTHING`,
			e.WorkspaceID, e.CoderUserID, e.Namespace, e.Spec.CPUMillicores, e.Spec.MemoryBytes,
			e.Spec.GPUStandard, e.Spec.GPUPremium, e.Spec.ScratchBytes, e.Source, e.ObservedAt)
		if err != nil {
			return accepted, nil, err
		}
		accepted++
	}
	var drifts []Drift
	rows, err := s.pool.Query(ctx, `SELECT r.workspace_id FROM reservations r
		LEFT JOIN workspace_bindings b USING (workspace_id)
		WHERE r.state='COMMITTED' AND b.workspace_id IS NULL`)
	if err != nil {
		return accepted, nil, err
	}
	for rows.Next() {
		var id uuid.UUID
		if err := rows.Scan(&id); err != nil {
			rows.Close()
			return accepted, nil, err
		}
		drifts = append(drifts, Drift{WorkspaceID: id, Kind: "ledger_without_object",
			Detail: "committed reservation has no workspace binding"})
	}
	rows.Close()
	return accepted, drifts, nil
}

// NamespaceDesired returns the projected quota for W3.
func (s *PG) NamespaceDesired(ctx context.Context, id uuid.UUID) (*model.NamespaceDesired, error) {
	sub, err := s.GetSubject(ctx, id)
	if err != nil {
		return nil, err
	}
	acct, err := s.GetAccount(ctx, id)
	if err != nil {
		return nil, err
	}
	return &model.NamespaceDesired{
		CoderUserID: id, Namespace: model.NamespaceFor(id), Revision: acct.Revision,
		Quota: acct.Limits, Labels: map[string]string{
			"lab.example/user-id": id.String(),
			"lab.example/tier":    string(sub.Tier),
		},
	}, nil
}

// IdempotencyLookup returns a stored response for a replay key. A key reused
// with a different method, path or body is a hard conflict.
func (s *PG) IdempotencyLookup(ctx context.Context, key, method, path, bodyHash string) (int, []byte, error) {
	var status int
	var body []byte
	var m, p, bh string
	err := s.pool.QueryRow(ctx, `SELECT method, path, body_hash, status, response FROM idempotency_keys WHERE key=$1`, key).
		Scan(&m, &p, &bh, &status, &body)
	if errors.Is(err, pgx.ErrNoRows) {
		return 0, nil, ErrNotFound
	}
	if err != nil {
		return 0, nil, err
	}
	if m != method || p != path || bh != bodyHash {
		return 0, nil, model.NewError(model.CodeIdempotencyMismatch,
			"this idempotency key was used for a different request")
	}
	return status, body, nil
}

// IdempotencyStore persists the first response for a replay key.
func (s *PG) IdempotencyStore(ctx context.Context, key, method, path, bodyHash string, status int, response []byte) error {
	_, err := s.pool.Exec(ctx, `INSERT INTO idempotency_keys (key, method, path, body_hash, status, response)
		VALUES ($1,$2,$3,$4,$5,$6) ON CONFLICT (key) DO NOTHING`, key, method, path, bodyHash, status, response)
	return err
}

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
	sql := `SELECT id, subject_id, request_id, pool_id, max_cpu, max_memory, max_gpu_standard,
		max_gpu_premium, gpu_type_id, max_scratch, max_uses, max_concurrent, uses_consumed, workspace_id,
		valid_from, valid_until, revoked_at, revoke_reason, created_by, created_at, gpu_scope
		FROM grants WHERE ` + joinAnd(where) + ` ORDER BY created_at DESC, id DESC LIMIT ` + add(limit+1)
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
