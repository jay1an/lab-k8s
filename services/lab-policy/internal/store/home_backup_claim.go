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
	var id uuid.UUID
	err = tx.QueryRow(ctx, `SELECT b.backup_id FROM home_backups b JOIN homes h ON h.coder_user_id = b.owner_id
		WHERE h.backend_kind='longhorn' AND b.backend_kind=$1
		  AND (b.status='PENDING' OR (b.status='RUNNING' AND b.lease_until < $2))
		ORDER BY b.created_at LIMIT 1 FOR UPDATE OF b SKIP LOCKED`, backendKind, now).Scan(&id)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	lease := uuid.New()
	until := now.Add(10 * time.Minute)
	if _, err := tx.Exec(ctx, `UPDATE home_backups SET status='RUNNING',attempt=attempt+1,lease_id=$2,lease_until=$3,
		worker_id=$4,updated_at=$1 WHERE backup_id=$5`, now, lease, until, workerID, id); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetHomeBackup(ctx, id)
}
