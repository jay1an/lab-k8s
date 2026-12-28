package store

import (
	"context"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
)

func (s *PG) ReportHomeInit(ctx context.Context, taskID, ownerID string, attempt int, leaseID, pvcUID string, uid, gid *int, now time.Time) (*model.Home, error) {
	owner, err := uuid.Parse(ownerID)
	if err != nil {
		return nil, model.NewError(model.CodeValidationFailed, "invalid owner_id")
	}
	lease, err := uuid.Parse(leaseID)
	if err != nil {
		return nil, model.NewError(model.CodeValidationFailed, "invalid lease_id")
	}
	if attempt < 1 || pvcUID == "" || uid == nil || gid == nil {
		return nil, model.NewError(model.CodeValidationFailed, "attempt, lease, pvc_uid, uid and gid are required")
	}
	task, err := uuid.Parse(taskID)
	if err != nil {
		return nil, model.NewError(model.CodeValidationFailed, "invalid task id")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	taskOwner, err := lockTaskOwner(ctx, tx, task)
	if err != nil {
		return nil, err
	}
	var taskAttempt int
	var taskLease *uuid.UUID
	var until *time.Time
	var status string
	if err := tx.QueryRow(ctx, `SELECT attempt,lease_id,lease_until,status FROM storage_tasks WHERE task_id=$1 AND coder_user_id=$2 FOR UPDATE`, task, taskOwner).
		Scan(&taskAttempt, &taskLease, &until, &status); err != nil {
		return nil, err
	}
	if status != "LEASED" || taskOwner != owner || taskAttempt != attempt || taskLease == nil || *taskLease != lease || until == nil || !now.Before(*until) {
		return nil, model.NewError(model.CodeConflict, "stale or mismatched Home initialization lease")
	}
	var identityUID, identityGID int
	if err := tx.QueryRow(ctx, `SELECT uid,gid FROM home_identities WHERE owner_id=$1`, owner).Scan(&identityUID, &identityGID); err != nil {
		return nil, model.NewError(model.CodeConflict, "Home identity is not registered")
	}
	if *uid != identityUID || *gid != identityGID {
		return nil, model.NewError(model.CodeConflict, "initialized uid/gid do not match the registered identity")
	}
	tag, err := tx.Exec(ctx, `UPDATE homes SET initialized=true,initialized_at=$2,init_pvc_uid=$3,init_uid=$4,init_gid=$5
		WHERE coder_user_id=$1 AND provision_task_id=$6 AND backend_kind='longhorn' AND status='PROVISIONING'
		AND (NOT initialized OR init_pvc_uid=$3)`, owner, now, pvcUID, *uid, *gid, task)
	if err != nil {
		return nil, err
	}
	if tag.RowsAffected() != 1 {
		return nil, model.NewError(model.CodeConflict, "the initialization does not match the current home")
	}
	return commitWithHome(ctx, tx, owner)
}
