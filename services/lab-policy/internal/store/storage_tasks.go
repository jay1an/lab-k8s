package store

import (
	"context"
	"errors"
	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"lab.internal/lab-policy/internal/model"
	"time"
)

// ClaimStorageTask leases one pending home task. The lease makes duplicate
// executors safe: a second claim waits for expiry.
func (s *PG) ClaimStorageTask(ctx context.Context, workerID string, now time.Time) (*model.StorageTask, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var t model.StorageTask
	err = tx.QueryRow(ctx, `
		SELECT t.task_id, t.coder_user_id, s.username, t.namespace, t.quota_bytes, t.attempt
		FROM storage_tasks t
		JOIN subjects s USING (coder_user_id)
		JOIN namespace_status ns USING (coder_user_id)
		WHERE (t.status='PENDING' OR (t.status='LEASED' AND t.lease_until < $1))
		  AND ns.ready = true
		ORDER BY t.created_at
		LIMIT 1 FOR UPDATE OF t SKIP LOCKED`, now).
		Scan(&t.TaskID, &t.CoderUserID, &t.Username, &t.Namespace, &t.QuotaBytes, &t.Attempt)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	t.Attempt++
	lease := now.Add(5 * time.Minute)
	t.LeasedUntil = &lease
	if _, err := tx.Exec(ctx, `UPDATE storage_tasks SET status='LEASED', attempt=$2,
		lease_until=$3, updated_at=$1 WHERE task_id=$4`, now, t.Attempt, lease, t.TaskID); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return &t, nil
}

// ReportStorageTask applies an idempotent executor report.
func (s *PG) ReportStorageTask(ctx context.Context, taskID uuid.UUID, r model.StorageTaskReport, now time.Time) (*model.Home, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var userID uuid.UUID
	var status string
	err = tx.QueryRow(ctx, `SELECT coder_user_id, status FROM storage_tasks WHERE task_id=$1 FOR UPDATE`, taskID).
		Scan(&userID, &status)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	if status == "READY" || status == "FAILED" {
		// A retried identical report is idempotent; a different outcome for the
		// same task is a conflict, not a silent overwrite.
		var prev string
		_ = tx.QueryRow(ctx, `SELECT status FROM storage_tasks WHERE task_id=$1`, taskID).Scan(&prev)
		if prev != r.Status {
			return nil, model.NewError(model.CodeConflict,
				"the task already finished with a different outcome").
				WithDetail("reason", "stale_or_conflicting_report")
		}
		if err := tx.Commit(ctx); err != nil {
			return nil, err
		}
		return s.GetHome(ctx, userID)
	}
	// Fencing: a report from a superseded attempt must not win.
	var attempt int
	if err := tx.QueryRow(ctx, `SELECT attempt FROM storage_tasks WHERE task_id=$1`, taskID).Scan(&attempt); err != nil {
		return nil, err
	}
	if r.Attempt != 0 && r.Attempt != attempt {
		return nil, model.NewError(model.CodeConflict, "the report comes from a stale attempt").
			WithDetail("reason", "stale_attempt").WithDetail("current_attempt", attempt)
	}
	home, err := loadHomeTx(ctx, tx, userID)
	if err != nil {
		return nil, err
	}
	if r.Status == "READY" {
		if r.HardLimitBytes == nil || *r.HardLimitBytes <= 0 || r.Enforce == "" || r.Enforce == "unknown" {
			return nil, model.NewError(model.CodeValidationFailed,
				"a READY report must carry an enforced hard limit").
				WithDetail("reason", "unenforced_quota")
		}
		var quota int64
		if err := tx.QueryRow(ctx, `SELECT quota_bytes FROM storage_tasks WHERE task_id=$1`, taskID).Scan(&quota); err != nil {
			return nil, err
		}
		if *r.HardLimitBytes != quota {
			return nil, model.NewError(model.CodeConflict,
				"the reported capacity does not match the approved quota").
				WithDetail("reason", "quota_mismatch")
		}
		if r.Claim != "" && r.Claim != model.HomeClaim(userID) {
			return nil, model.NewError(model.CodeAccessDenied,
				"the reported claim does not belong to this user").
				WithDetail("reason", "claim_mismatch")
		}
		if r.NamespaceReady != nil && !*r.NamespaceReady {
			return nil, model.NewError(model.CodeConflict,
				"the namespace is not ready; refusing to mark home ready").
				WithDetail("reason", "namespace_not_ready")
		}
		if r.ExportVerified != nil && !*r.ExportVerified {
			return nil, model.NewError(model.CodeConflict,
				"the export was not verified; refusing to mark home ready").
				WithDetail("reason", "export_unverified")
		}
		home.Status = model.HomeReady
		home.HardLimitBytes = r.HardLimitBytes
		home.Enforce = r.Enforce
		home.VolumeName = r.Volume
		home.UID, home.GID, home.ProjectID = r.UID, r.GID, r.ProjectID
		home.LastErrorCode, home.LastErrorMsg = "", ""
		if _, err := tx.Exec(ctx, `UPDATE storage_tasks SET status='READY', updated_at=$2 WHERE task_id=$1`, taskID, now); err != nil {
			return nil, err
		}
	} else {
		home.Status = model.HomeFailed
		home.LastErrorCode, home.LastErrorMsg, home.LastErrorRetry = r.ErrorCode, r.ErrorMessage, r.Retryable
		if _, err := tx.Exec(ctx, `UPDATE storage_tasks SET status='FAILED', error_code=$2,
			error_message=$3, updated_at=$4 WHERE task_id=$1`, taskID, r.ErrorCode, r.ErrorMessage, now); err != nil {
			return nil, err
		}
	}
	if _, err := tx.Exec(ctx, `UPDATE homes SET status=$2, hard_limit_bytes=$3, enforce=$4,
		volume_name=$5, uid=$6, gid=$7, project_id=$8, last_error_code=$9, last_error_msg=$10,
		last_error_retryable=$11, updated_at=$12 WHERE coder_user_id=$1`,
		userID, home.Status, home.HardLimitBytes, home.Enforce, home.VolumeName, home.UID, home.GID,
		home.ProjectID, home.LastErrorCode, home.LastErrorMsg, home.LastErrorRetry, now); err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "home.provision.ready", ActorID: uuid.Nil, SubjectID: &userID, ResourceType: "home",
		ResourceID: userID.String(), Decision: "info", Reason: r.Status,
		NewState:   map[string]any{"status": home.Status, "hard_limit_bytes": home.HardLimitBytes},
		OccurredAt: now,
	}); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetHome(ctx, userID)
}

// RequestHomeProvision marks the home as provisioning and records the task.
// The storage executor (W1) performs the privileged work and reports back
// through UpdateHome.
func (s *PG) RequestHomeProvision(ctx context.Context, id, actor uuid.UUID, requested *int64, now time.Time) (*model.Home, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	home, err := loadHomeTx(ctx, tx, id)
	if err != nil {
		return nil, err
	}
	acct, err := loadAccountTx(ctx, tx, id)
	if err != nil {
		return nil, err
	}
	limit := acct.Limits.HomeBytes
	if requested != nil {
		limit = requested
	}
	if limit == nil || *limit <= 0 {
		return nil, model.NewError(model.CodeValidationFailed,
			"home_bytes is not configured for this user").
			WithDetail("reason", "quota_not_configured")
	}
	if home.Status == model.HomeReady {
		return home, tx.Commit(ctx)
	}
	task := uuid.New()
	if _, err := tx.Exec(ctx, `UPDATE homes SET status='PROVISIONING', hard_limit_bytes=$2,
		provision_task_id=$3, last_error_code='', last_error_msg='', updated_at=$4 WHERE coder_user_id=$1`,
		id, *limit, task, now); err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "home.provision.request", ActorID: actor, SubjectID: &id, ResourceType: "home",
		ResourceID: id.String(), Decision: "info",
		NewState:   map[string]any{"status": "PROVISIONING", "hard_limit_bytes": *limit, "task_id": task},
		OccurredAt: now,
	}); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetHome(ctx, id)
}
