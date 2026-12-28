package store

import (
	"context"
	"errors"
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
	if attempt < 1 || !canonicalClaimUID(pvcUID) || uid == nil || gid == nil || !validStorageID(*uid) || !validStorageID(*gid) {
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
	identity, err := readHomeIdentity(ctx, tx, owner)
	if errors.Is(err, ErrNotFound) {
		return nil, model.NewError(model.CodeConflict, "Home identity is not registered")
	}
	if err != nil {
		return nil, err
	}
	if *uid != identity.UID || *gid != identity.GID {
		return nil, model.NewError(model.CodeConflict, "initialized uid/gid do not match the registered identity")
	}
	if err := checkHomeVolume(ctx, tx, owner, pvcUID, ""); err != nil {
		return nil, err
	}
	tag, err := tx.Exec(ctx, `UPDATE homes SET initialized=true,initialized_at=CASE WHEN initialized THEN initialized_at ELSE $2 END,init_pvc_uid=$3,init_uid=$4,init_gid=$5
		WHERE coder_user_id=$1 AND provision_task_id=$6 AND backend_kind='longhorn' AND status='PROVISIONING'
		AND (uid IS NULL OR uid=$4) AND (gid IS NULL OR gid=$5)
		AND (NOT initialized OR (init_pvc_uid=$3 AND init_uid=$4 AND init_gid=$5))`, owner, now, pvcUID, *uid, *gid, task)
	if err != nil {
		return nil, err
	}
	if tag.RowsAffected() != 1 {
		return nil, model.NewError(model.CodeConflict, "the initialization does not match the current home")
	}
	return commitWithHome(ctx, tx, owner)
}
