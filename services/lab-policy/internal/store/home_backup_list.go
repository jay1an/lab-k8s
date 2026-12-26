package store

import (
	"context"
	"errors"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
)

const backupColumns = `backup_id,owner_id,status,trigger,generation,consistency_mode,
	source_snapshot_at,completed_at,files,bytes,error_code,error_message,
	created_at,updated_at,attempt,lease_id,worker_id,lease_until`

func scanHomeBackup(row pgx.Row) (*HomeBackup, error) {
	var b HomeBackup
	err := row.Scan(&b.BackupID, &b.OwnerID, &b.Status, &b.Trigger, &b.Generation, &b.ConsistencyMode,
		&b.SourceSnapshotAt, &b.CompletedAt, &b.Files, &b.Bytes, &b.ErrorCode, &b.ErrorMessage,
		&b.CreatedAt, &b.UpdatedAt, &b.Attempt, &b.LeaseID, &b.WorkerID, &b.LeaseUntil)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &b, nil
}

func (s *PG) GetHomeBackup(ctx context.Context, id uuid.UUID) (*HomeBackup, error) {
	return scanHomeBackup(s.pool.QueryRow(ctx, `SELECT `+backupColumns+` FROM home_backups WHERE backup_id=$1`, id))
}

func (s *PG) ListHomeBackups(ctx context.Context, owner uuid.UUID) ([]HomeBackup, error) {
	rows, err := s.pool.Query(ctx, `SELECT `+backupColumns+` FROM home_backups
		WHERE owner_id=$1 ORDER BY created_at DESC, backup_id LIMIT 50`, owner)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []HomeBackup{}
	for rows.Next() {
		b, err := scanHomeBackup(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, *b)
	}
	return out, rows.Err()
}
