package store

import (
	"context"
	"github.com/google/uuid"
)

func (s *PG) ListHomeBackups(ctx context.Context, owner uuid.UUID) ([]HomeBackup, error) {
	rows, err := s.pool.Query(ctx, `SELECT backup_id,owner_id,status,trigger,generation,consistency_mode,source_snapshot_at,
		completed_at,files,bytes,error_code,error_message,created_at,updated_at,attempt,lease_id,worker_id,lease_until FROM home_backups
		WHERE owner_id=$1 ORDER BY created_at DESC LIMIT 50`, owner)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []HomeBackup{}
	for rows.Next() {
		var b HomeBackup
		if err := rows.Scan(&b.BackupID, &b.OwnerID, &b.Status, &b.Trigger, &b.Generation, &b.ConsistencyMode, &b.SourceSnapshotAt,
			&b.CompletedAt, &b.Files, &b.Bytes, &b.ErrorCode, &b.ErrorMessage, &b.CreatedAt, &b.UpdatedAt,
			&b.Attempt, &b.LeaseID, &b.WorkerID, &b.LeaseUntil); err != nil {
			return nil, err
		}
		out = append(out, b)
	}
	return out, rows.Err()
}
