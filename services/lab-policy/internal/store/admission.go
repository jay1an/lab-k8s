package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

// AdmitInput is one build intent presented by the policy bridge.
type AdmitInput struct {
	SubjectID         uuid.UUID
	WorkspaceID       uuid.UUID
	WorkspaceName     string
	TemplateID        uuid.UUID
	TemplateVersionID uuid.UUID
	Transition        string
	Spec              model.Spec
	BuildIntentID     uuid.UUID
	SourceIP          string
	Now               time.Time
}

// Admit is the authoritative gate. It locks the subject, evaluates eligibility
// and quota, and writes the reservation in one transaction. Denials are
// audited and committed; no reservation is created on deny.
func (s *PG) Admit(ctx context.Context, in AdmitInput) (*model.Reservation, engine.Decision, error) {
	if in.BuildIntentID == uuid.Nil {
		return nil, engine.Decision{}, model.NewError(model.CodeValidationFailed, "build_intent_id is required")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	defer tx.Rollback(ctx)

	var subject model.Subject
	err = tx.QueryRow(ctx, `SELECT `+subjectCols+` FROM subjects WHERE coder_user_id=$1 FOR UPDATE`, in.SubjectID).
		Scan(&subject.CoderUserID, &subject.Username, &subject.DisplayName, &subject.Tier, &subject.IsAdmin, &subject.Status)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, engine.Decision{}, model.NewError(model.CodeAccessDenied, "unknown subject").
			WithDetail("reason", "subject_not_registered")
	}
	if err != nil {
		return nil, engine.Decision{}, err
	}

	acct, err := loadAccountTx(ctx, tx, in.SubjectID)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	home, err := loadHomeTx(ctx, tx, in.SubjectID)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	grants, err := loadGrantsTx(ctx, tx, in.SubjectID)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	live, err := loadGrantLiveTx(ctx, tx, in.SubjectID)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	poolID, ok, err := poolForTemplateTx(ctx, tx, in.TemplateID)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	pools, err := loadPoolsTx(ctx, tx)
	if err != nil {
		return nil, engine.Decision{}, err
	}

	// Idempotent replay of the same build intent returns its reservation before
	// any replacement logic runs.
	var existingIntentID uuid.UUID
	if err := tx.QueryRow(ctx, `SELECT id FROM reservations WHERE build_intent_id=$1`, in.BuildIntentID).Scan(&existingIntentID); err == nil {
		r, err := getReservationTx(ctx, tx, existingIntentID)
		if err != nil {
			return nil, engine.Decision{}, err
		}
		return r, engine.Decision{Allow: true, GrantID: r.GrantID, Effective: acct}, tx.Commit(ctx)
	} else if !errors.Is(err, pgx.ErrNoRows) {
		return nil, engine.Decision{}, err
	}

	// A workspace can already hold committed capacity. Restarting or updating
	// it must not count the same workspace twice: release the live reservation
	// inside this transaction, evaluate against the freed capacity, and only
	// persist the change if the new build is admitted.
	liveRes, err := latestLiveTx(ctx, tx, in.WorkspaceID)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	effAcct := acct
	addsWorkspace := true
	if liveRes != nil {
		shadow := *acct
		if liveRes.State == model.ReservationCommitted {
			if err := shadow.ReleaseUsage(liveRes.Spec, liveRes.AddsWorkspace); err != nil {
				return nil, engine.Decision{}, err
			}
		} else if err := shadow.Release(liveRes.Spec, liveRes.AddsWorkspace); err != nil {
			return nil, engine.Decision{}, err
		}
		effAcct = &shadow
		// The new reservation takes over the workspace slot: the old one is
		// released including its slot, the new one claims it again. This keeps
		// the count at one while the workspace exists and lets a later stop
		// release it.
		addsWorkspace = liveRes.AddsWorkspace
	}

	in2 := engine.AdmissionInput{
		Subject: subject, Home: *home, Account: effAcct, Grants: grants, Pools: pools,
		TemplatePool: poolID, TemplateOK: ok, Spec: in.Spec, WorkspaceID: in.WorkspaceID,
		AddsWorkspace: addsWorkspace, GrantLive: live, Now: in.Now,
	}
	decision := engine.Evaluate(in2)
	if !decision.Allow {

		_ = appendAuditTx(ctx, tx, model.AuditEvent{
			Action: "admission.deny", ActorID: in.SubjectID, SubjectID: &in.SubjectID,
			ResourceType: "workspace", ResourceID: in.WorkspaceID.String(), Decision: "deny",
			Reason: string(decision.Err.Code), SourceIP: in.SourceIP, WorkspaceID: &in.WorkspaceID,
			NewState: map[string]any{"spec": in.Spec, "transition": in.Transition,
				"details": decision.Err.Details, "message": decision.Err.Message},
			OccurredAt: in.Now,
		})
		if err := tx.Commit(ctx); err != nil {
			return nil, engine.Decision{}, err
		}
		return nil, decision, nil
	}

	// Restart with an unchanged spec: the ledger already accounts for it, so
	// reuse the committed reservation instead of churning the counters.
	if liveRes != nil && liveRes.State == model.ReservationCommitted &&
		liveRes.Spec == in.Spec && liveRes.Pool == poolID {
		return liveRes, decision, tx.Commit(ctx)
	}
	if liveRes != nil {
		if _, err := tx.Exec(ctx, `UPDATE reservations SET state='RELEASED', released_at=$2,
			release_reason='spec_changed' WHERE id=$1`, liveRes.ID, in.Now); err != nil {
			return nil, engine.Decision{}, err
		}
	}

	// Idempotent: the same build intent returns the reservation it already made.
	var existingID uuid.UUID
	err = tx.QueryRow(ctx, `SELECT id FROM reservations WHERE build_intent_id=$1`, in.BuildIntentID).Scan(&existingID)
	if err == nil {
		r, err := getReservationTx(ctx, tx, existingID)
		if err != nil {
			return nil, engine.Decision{}, err
		}
		return r, decision, tx.Commit(ctx)
	}
	if !errors.Is(err, pgx.ErrNoRows) {
		return nil, engine.Decision{}, err
	}

	effective := effAcct
	if decision.Effective != nil {
		effective = decision.Effective
	}
	if err := effective.Reserve(in.Spec, in2.AddsWorkspace); err != nil {
		return nil, engine.Decision{}, err
	}
	r := &model.Reservation{
		ID: uuid.New(), SubjectID: in.SubjectID, WorkspaceID: in.WorkspaceID, GrantID: decision.GrantID,
		Pool: poolID, Spec: in.Spec, State: model.ReservationReserved, AddsWorkspace: addsWorkspace,
		BuildIntentID: in.BuildIntentID, CreatedAt: in.Now, ExpiresAt: in.Now.Add(10 * time.Minute),
	}
	if _, err := tx.Exec(ctx, `
		INSERT INTO reservations (id, subject_id, workspace_id, grant_id, pool_id, cpu_millicores, memory_bytes,
			gpu_standard, gpu_premium, scratch_bytes, state, adds_workspace, build_intent_id, created_at, expires_at)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,'RESERVED',$11,$12,$13,$14)`,
		r.ID, r.SubjectID, r.WorkspaceID, r.GrantID, r.Pool, r.Spec.CPUMillicores, r.Spec.MemoryBytes,
		r.Spec.GPUStandard, r.Spec.GPUPremium, r.Spec.ScratchBytes, r.AddsWorkspace, r.BuildIntentID,
		r.CreatedAt, r.ExpiresAt); err != nil {
		if isUniqueViolation(err) {
			// Concurrent duplicate intent: return the winner.
			var winner uuid.UUID
			if e2 := tx.QueryRow(ctx, `SELECT id FROM reservations WHERE build_intent_id=$1`, in.BuildIntentID).Scan(&winner); e2 == nil {
				rr, e3 := getReservationTx(ctx, tx, winner)
				return rr, decision, e3
			}
		}
		return nil, engine.Decision{}, err
	}
	if err := writeAccountTx(ctx, tx, in.SubjectID, effective); err != nil {
		return nil, engine.Decision{}, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "reservation.create", ActorID: in.SubjectID, SubjectID: &in.SubjectID,
		ResourceType: "reservation", ResourceID: r.ID.String(), Decision: "allow",
		WorkspaceID: &in.WorkspaceID, GrantID: decision.GrantID,
		NewState: map[string]any{"spec": in.Spec, "pool": poolID, "transition": in.Transition},
		SourceIP: in.SourceIP, OccurredAt: in.Now,
	}); err != nil {
		return nil, engine.Decision{}, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, engine.Decision{}, err
	}
	return r, decision, nil
}

// CommitReservation converts a reservation into usage. Reserved and used are
// moved in the same statement pair, inside one transaction.
func (s *PG) CommitReservation(ctx context.Context, id uuid.UUID, buildID, workspaceID uuid.UUID, now time.Time) (*model.Reservation, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	r, err := getReservationTx(ctx, tx, id)
	if err != nil {
		return nil, err
	}
	if r.WorkspaceID != workspaceID {
		return nil, model.NewError(model.CodeAccessDenied, "reservation does not belong to this workspace")
	}
	switch r.State {
	case model.ReservationCommitted:
		return r, tx.Commit(ctx)
	case model.ReservationReleased, model.ReservationExpired:
		return nil, model.NewError(model.CodeConflict, "reservation is no longer active").
			WithDetail("state", string(r.State))
	}
	acct, err := loadAccountTx(ctx, tx, r.SubjectID)
	if err != nil {
		return nil, err
	}
	if err := acct.Commit(r.Spec, r.AddsWorkspace); err != nil {
		return nil, err
	}
	if err := writeAccountTx(ctx, tx, r.SubjectID, acct); err != nil {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE reservations SET state='COMMITTED', committed_at=$2 WHERE id=$1`, id, now); err != nil {
		return nil, err
	}
	if r.GrantID != nil {
		if _, err := tx.Exec(ctx, `UPDATE grants SET uses_consumed = uses_consumed + 1 WHERE id=$1`, *r.GrantID); err != nil {
			return nil, err
		}
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "reservation.commit", ActorID: r.SubjectID, SubjectID: &r.SubjectID,
		ResourceType: "reservation", ResourceID: id.String(), Decision: "allow",
		NewState:    map[string]any{"state": "COMMITTED", "build_id": buildID},
		WorkspaceID: &r.WorkspaceID, GrantID: r.GrantID, OccurredAt: now,
	}); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetReservation(ctx, id)
}

// ReleaseReservation drops a RESERVED reservation. Committed capacity is
// released by the workload stop path, never here.
func (s *PG) ReleaseReservation(ctx context.Context, id uuid.UUID, reason model.ReleaseReason, now time.Time) (*model.Reservation, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	r, err := getReservationTx(ctx, tx, id)
	if err != nil {
		return nil, err
	}
	switch r.State {
	case model.ReservationReleased, model.ReservationExpired:
		return r, tx.Commit(ctx)
	case model.ReservationCommitted:
		return nil, model.NewError(model.CodeConflict, "a committed reservation cannot be released; stop the workspace instead")
	}
	acct, err := loadAccountTx(ctx, tx, r.SubjectID)
	if err != nil {
		return nil, err
	}
	if err := acct.Release(r.Spec, r.AddsWorkspace); err != nil {
		return nil, err
	}
	if err := writeAccountTx(ctx, tx, r.SubjectID, acct); err != nil {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE reservations SET state='RELEASED', released_at=$2, release_reason=$3 WHERE id=$1`,
		id, now, reason); err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "reservation.release", ActorID: r.SubjectID, SubjectID: &r.SubjectID,
		ResourceType: "reservation", ResourceID: id.String(), Decision: "info", Reason: string(reason),
		NewState: map[string]any{"state": "RELEASED"}, WorkspaceID: &r.WorkspaceID, OccurredAt: now,
	}); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetReservation(ctx, id)
}

// ExpireReservations sweeps reservations that were never committed. It is the
// compensation path for a bridge crash between reserve and commit.
func (s *PG) ExpireReservations(ctx context.Context, now time.Time, limit int) (int, error) {
	if limit <= 0 {
		limit = 100
	}
	rows, err := s.pool.Query(ctx, `SELECT r.id FROM reservations r
		WHERE r.state='RESERVED' AND r.expires_at < $1
		  AND NOT EXISTS (
		    SELECT 1 FROM observations o WHERE o.workspace_id = r.workspace_id
		      AND o.state IN ('running','pending') AND o.observed_at >= r.created_at)
		LIMIT $2`, now, limit)
	if err != nil {
		return 0, err
	}
	var ids []uuid.UUID
	for rows.Next() {
		var id uuid.UUID
		if err := rows.Scan(&id); err != nil {
			return 0, err
		}
		ids = append(ids, id)
	}
	rows.Close()
	expired := 0
	for _, id := range ids {
		if err := s.expireOne(ctx, id, now); err != nil {
			if errors.Is(err, ErrNotFound) || model.CodeConflict == codeOf(err) {
				continue
			}
			return expired, err
		}
		expired++
	}
	return expired, nil
}

func (s *PG) expireOne(ctx context.Context, id uuid.UUID, now time.Time) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	r, err := getReservationTx(ctx, tx, id)
	if err != nil {
		return err
	}
	if r.State != model.ReservationReserved {
		return model.NewError(model.CodeConflict, "not reserved")
	}
	acct, err := loadAccountTx(ctx, tx, r.SubjectID)
	if err != nil {
		return err
	}
	if err := acct.Release(r.Spec, r.AddsWorkspace); err != nil {
		return err
	}
	if err := writeAccountTx(ctx, tx, r.SubjectID, acct); err != nil {
		return err
	}
	if _, err := tx.Exec(ctx, `UPDATE reservations SET state='EXPIRED', released_at=$2, release_reason='timed_out' WHERE id=$1`, id, now); err != nil {
		return err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "reservation.expire", ActorID: uuid.Nil, SubjectID: &r.SubjectID,
		ResourceType: "reservation", ResourceID: id.String(), Decision: "info", Reason: "timed_out",
		NewState: map[string]any{"state": "EXPIRED"}, WorkspaceID: &r.WorkspaceID, OccurredAt: now,
	}); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

// GetReservation loads one reservation.
func (s *PG) GetReservation(ctx context.Context, id uuid.UUID) (*model.Reservation, error) {
	return getReservationTx(ctx, s.pool, id)
}

const reservationCols = `id, subject_id, workspace_id, grant_id, pool_id, cpu_millicores, memory_bytes,
	gpu_standard, gpu_premium, scratch_bytes, state, adds_workspace, build_intent_id, created_at, expires_at,
	committed_at, released_at, release_reason`

func scanReservation(row pgx.Row) (*model.Reservation, error) {
	var r model.Reservation
	var releaseReason *string
	err := row.Scan(&r.ID, &r.SubjectID, &r.WorkspaceID, &r.GrantID, &r.Pool, &r.Spec.CPUMillicores,
		&r.Spec.MemoryBytes, &r.Spec.GPUStandard, &r.Spec.GPUPremium, &r.Spec.ScratchBytes, &r.State,
		&r.AddsWorkspace, &r.BuildIntentID, &r.CreatedAt, &r.ExpiresAt, &r.CommittedAt, &r.ReleasedAt,
		&releaseReason)
	if releaseReason != nil {
		r.ReleaseReason = model.ReleaseReason(*releaseReason)
	}
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	return &r, err
}

func getReservationTx(ctx context.Context, q interface {
	QueryRow(context.Context, string, ...any) pgx.Row
}, id uuid.UUID) (*model.Reservation, error) {
	return scanReservation(q.QueryRow(ctx, `SELECT `+reservationCols+` FROM reservations WHERE id=$1`, id))
}

func loadAccountTx(ctx context.Context, tx pgx.Tx, id uuid.UUID) (*engine.Account, error) {
	var a engine.Account
	err := tx.QueryRow(ctx, `
		SELECT b.cpu_millicores, b.memory_bytes, b.gpu_standard, b.gpu_premium, b.max_workspaces,
		       b.scratch_bytes, b.home_bytes,
		       l.used_cpu, l.used_memory, l.used_gpu_standard, l.used_gpu_premium, l.used_workspaces, l.used_scratch,
		       l.reserved_cpu, l.reserved_memory, l.reserved_gpu_standard, l.reserved_gpu_premium,
		       l.reserved_workspaces, l.reserved_scratch, l.revision
		FROM budgets b JOIN ledger l USING (coder_user_id)
		WHERE b.coder_user_id=$1 FOR UPDATE OF l`, id).Scan(
		&a.Limits.CPUMillicores, &a.Limits.MemoryBytes, &a.Limits.GPUStandard, &a.Limits.GPUPremium,
		&a.Limits.MaxWorkspaces, &a.Limits.ScratchBytes, &a.Limits.HomeBytes,
		&a.Usage.CPUMillicores, &a.Usage.MemoryBytes, &a.Usage.GPUStandard, &a.Usage.GPUPremium,
		&a.Usage.Workspaces, &a.Usage.ScratchBytes,
		&a.Reserved.CPUMillicores, &a.Reserved.MemoryBytes, &a.Reserved.GPUStandard, &a.Reserved.GPUPremium,
		&a.Reserved.Workspaces, &a.Reserved.ScratchBytes, &a.Revision)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	return &a, err
}

func writeAccountTx(ctx context.Context, tx pgx.Tx, id uuid.UUID, a *engine.Account) error {
	_, err := tx.Exec(ctx, `
		UPDATE ledger SET used_cpu=$2, used_memory=$3, used_gpu_standard=$4, used_gpu_premium=$5,
			used_workspaces=$6, used_scratch=$7, reserved_cpu=$8, reserved_memory=$9,
			reserved_gpu_standard=$10, reserved_gpu_premium=$11, reserved_workspaces=$12,
			reserved_scratch=$13, revision=revision+1, updated_at=now()
		WHERE coder_user_id=$1`,
		id, a.Usage.CPUMillicores, a.Usage.MemoryBytes, a.Usage.GPUStandard, a.Usage.GPUPremium,
		a.Usage.Workspaces, a.Usage.ScratchBytes, a.Reserved.CPUMillicores, a.Reserved.MemoryBytes,
		a.Reserved.GPUStandard, a.Reserved.GPUPremium, a.Reserved.Workspaces, a.Reserved.ScratchBytes)
	return err
}

func loadHomeTx(ctx context.Context, tx pgx.Tx, id uuid.UUID) (*model.Home, error) {
	var h model.Home
	err := tx.QueryRow(ctx, `SELECT coder_user_id, status, hard_limit_bytes, used_bytes, enforce,
		backend_kind, volume_name, uid, gid, project_id, registered_at, last_error_code, last_error_msg,
		last_error_at, last_error_retryable, provision_task_id, updated_at FROM homes WHERE coder_user_id=$1`, id).
		Scan(&h.CoderUserID, &h.Status, &h.HardLimitBytes, &h.UsedBytes, &h.Enforce, &h.BackendKind,
			&h.VolumeName, &h.UID, &h.GID, &h.ProjectID, &h.RegisteredAt, &h.LastErrorCode, &h.LastErrorMsg,
			&h.LastErrorAt, &h.LastErrorRetry, &h.ProvisionTaskID, &h.UpdatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	return &h, err
}

func loadGrantsTx(ctx context.Context, tx pgx.Tx, id uuid.UUID) ([]model.Grant, error) {
	rows, err := tx.Query(ctx, `SELECT id, subject_id, request_id, pool_id, max_cpu, max_memory,
		max_gpu_standard, max_gpu_premium, max_scratch, max_uses, max_concurrent, uses_consumed,
		workspace_id, valid_from, valid_until, revoked_at, revoke_reason, created_by, created_at
		FROM grants WHERE subject_id=$1`, id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	return scanGrants(rows)
}

func loadGrantLiveTx(ctx context.Context, tx pgx.Tx, id uuid.UUID) (map[uuid.UUID]int, error) {
	rows, err := tx.Query(ctx, `SELECT grant_id, count(*) FROM reservations
		WHERE subject_id=$1 AND grant_id IS NOT NULL AND state IN ('RESERVED','COMMITTED')
		GROUP BY grant_id`, id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := map[uuid.UUID]int{}
	for rows.Next() {
		var gid uuid.UUID
		var n int
		if err := rows.Scan(&gid, &n); err != nil {
			return nil, err
		}
		out[gid] = n
	}
	return out, rows.Err()
}

func poolForTemplateTx(ctx context.Context, tx pgx.Tx, templateID uuid.UUID) (model.PoolID, bool, error) {
	var pool model.PoolID
	err := tx.QueryRow(ctx, `SELECT pool_id FROM pool_templates WHERE template_id=$1`, templateID).Scan(&pool)
	if errors.Is(err, pgx.ErrNoRows) {
		return "", false, nil
	}
	return pool, err == nil, err
}

func loadPoolsTx(ctx context.Context, tx pgx.Tx) (map[model.PoolID]model.Pool, error) {
	rows, err := tx.Query(ctx, `SELECT id, display_name, open, closed_reason, gpu_model,
		gpu_count_total, gpu_count_allocated, max_lease_seconds, requires_approval_for FROM resource_pools`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := map[model.PoolID]model.Pool{}
	for rows.Next() {
		var p model.Pool
		var approvals []string
		if err := rows.Scan(&p.ID, &p.DisplayName, &p.Open, &p.ClosedReason, &p.GPUModel,
			&p.GPUCountTotal, &p.GPUCountAllocated, &p.MaxLeaseSeconds, &approvals); err != nil {
			return nil, err
		}
		for _, a := range approvals {
			p.RequiresApprovalFor = append(p.RequiresApprovalFor, model.Tier(a))
		}
		out[p.ID] = p
	}
	return out, rows.Err()
}

func codeOf(err error) model.Code {
	var me *model.Error
	if errors.As(err, &me) {
		return me.Code
	}
	return ""
}
