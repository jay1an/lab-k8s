package store

import (
	"context"
	"errors"
	"strings"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

func (s *PG) ClaimHomeBackup(ctx context.Context, workerID, backendKind string, now time.Time) (*HomeBackup, error) {
	workerID = strings.TrimSpace(workerID)
	if workerID == "" {
		return nil, model.NewError(model.CodeValidationFailed, "worker_id is required")
	}
	if backendKind == "" {
		backendKind = "longhorn"
	}
	if backendKind != "longhorn" {
		return nil, model.NewError(model.CodeValidationFailed, "Home backup supports only longhorn")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	// An expired attempt rejoins at its lease deadline. Pending owners
	// already waiting then go first, even after a controller restart.
	var id uuid.UUID
	var claim, volume string
	err = tx.QueryRow(ctx, `SELECT b.backup_id,h.claim,h.volume_name
		FROM home_backups b JOIN homes h ON h.coder_user_id = b.owner_id
		WHERE h.backend_kind='longhorn' AND b.backend_kind=$1
		  AND (b.status='PENDING' OR (b.status='RUNNING' AND b.lease_until <= $2))
		ORDER BY COALESCE(b.lease_until,b.created_at), b.created_at, b.backup_id
		LIMIT 1 FOR UPDATE OF b SKIP LOCKED`, backendKind, now).Scan(&id, &claim, &volume)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	task, err := scanHomeBackup(tx.QueryRow(ctx, `UPDATE home_backups
		SET status='RUNNING',attempt=attempt+1,lease_id=$2,lease_until=$3,worker_id=$4,updated_at=$1
		WHERE backup_id=$5 RETURNING `+backupColumns,
		now, uuid.New(), now.Add(10*time.Minute), workerID, id))
	if err != nil {
		return nil, err
	}
	task.Claim, task.Volume = claim, volume
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return task, nil
}
