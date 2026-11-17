package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

const homeMiB = int64(1 << 20)

// prepareHomeTargetTx validates a target and creates/updates the resize task in
// the caller's transaction. It deliberately never writes hard_limit_bytes: that
// column is only the last confirmed value reported by the executor.
func prepareHomeTargetTx(ctx context.Context, tx pgx.Tx, id uuid.UUID, target *int64, now time.Time) (*uuid.UUID, error) {
	home, err := loadHomeTx(ctx, tx, id)
	if err != nil {
		return nil, err
	}
	if target == nil || *target == 0 {
		if home.VolumeName != "" || home.HardLimitBytes != nil {
			return nil, model.NewError(model.CodeValidationFailed,
				"home_bytes cannot be cleared once a home is configured").
				WithDetail("reason", "home_target_required")
		}
		return nil, nil
	}
	if *target < 0 || *target%homeMiB != 0 {
		return nil, model.NewError(model.CodeValidationFailed,
			"home_bytes must be a positive MiB-aligned value").
			WithDetail("reason", "home_target_alignment")
	}
	if home.Status == model.HomeNotConfigured && home.HardLimitBytes == nil && home.VolumeName == "" {
		// Not created yet: only persist the target budget.
		return nil, nil
	}
	if home.Status == model.HomeReady && home.HardLimitBytes != nil && *home.HardLimitBytes == *target {
		// Saving the value that is already confirmed is a no-op, even while a
		// workspace is running.
		return nil, nil
	}
	if home.UsedBytes != nil && *home.UsedBytes > *target {
		return nil, model.NewError(model.CodeConflict,
			"the new home limit is below the currently used bytes").
			WithDetail("reason", "below_used_bytes").
			WithDetail("used_bytes", *home.UsedBytes)
	}
	var busy bool
	if err := tx.QueryRow(ctx, `SELECT EXISTS (
		SELECT 1 FROM reservations WHERE subject_id=$1 AND state IN ('RESERVED','COMMITTED'))`,
		id).Scan(&busy); err != nil {
		return nil, err
	}
	if busy {
		return nil, model.NewError(model.CodeConflict,
			"stop the related workspaces before changing home capacity").
			WithDetail("reason", "active_compute")
	}
	var openID uuid.UUID
	var openStatus string
	var openQuota int64
	err = tx.QueryRow(ctx, `SELECT task_id, status, quota_bytes FROM storage_tasks
		WHERE coder_user_id=$1 AND status IN ('PENDING','LEASED') FOR UPDATE`, id).
		Scan(&openID, &openStatus, &openQuota)
	switch {
	case err == nil:
		if openQuota == *target {
			return &openID, nil
		}
		if openStatus == "LEASED" {
			return nil, model.NewError(model.CodeConflict,
				"a home adjustment is already running; retry after it finishes").
				WithDetail("reason", "home_adjustment_in_progress")
		}
		if _, err := tx.Exec(ctx, `UPDATE storage_tasks SET quota_bytes=$2, updated_at=$3
			WHERE task_id=$1`, openID, *target, now); err != nil {
			return nil, err
		}
		return &openID, nil
	case errors.Is(err, pgx.ErrNoRows):
	default:
		return nil, err
	}
	operation := "provision"
	if home.HardLimitBytes != nil {
		operation = "resize"
	}
	task := uuid.New()
	if _, err := tx.Exec(ctx, `INSERT INTO storage_tasks
		(task_id, coder_user_id, namespace, quota_bytes, operation, previous_quota_bytes,
		 status, created_at, updated_at)
		VALUES ($1,$2,$3,$4,$5,$6,'PENDING',$7,$7)`,
		task, id, model.NamespaceFor(id), *target, operation, home.HardLimitBytes, now); err != nil {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE homes SET status='PROVISIONING', provision_task_id=$2,
		last_error_code='', last_error_msg='', updated_at=$3 WHERE coder_user_id=$1`,
		id, task, now); err != nil {
		return nil, err
	}
	return &task, nil
}
