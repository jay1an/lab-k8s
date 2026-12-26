package store

import (
	"context"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
)

// HomeBackupReport identifies the exact attempt and its terminal result.
type HomeBackupReport struct {
	OwnerID          uuid.UUID  `json:"owner_id"`
	Status           string     `json:"status"`
	Generation       string     `json:"generation"`
	ConsistencyMode  string     `json:"consistency_mode"`
	SourceSnapshotAt *time.Time `json:"source_snapshot_at"`
	CompletedAt      *time.Time `json:"completed_at"`
	Files            int64      `json:"files"`
	Bytes            int64      `json:"bytes"`
	ErrorCode        string     `json:"error_code"`
	ErrorMessage     string     `json:"error_message"`
	Attempt          int        `json:"attempt"`
	LeaseID          uuid.UUID  `json:"lease_id"`
	WorkerID         string     `json:"worker_id"`
}

func (r HomeBackupReport) validate() error {
	if r.Status != "READY" && r.Status != "FAILED" {
		return model.NewError(model.CodeValidationFailed, "backup status must be READY or FAILED")
	}
	if r.Files < 0 || r.Bytes < 0 {
		return model.NewError(model.CodeValidationFailed, "backup counts must not be negative")
	}
	if r.Status == "READY" && (r.Generation == "" || r.CompletedAt == nil ||
		(r.ConsistencyMode != "snapshot" && r.ConsistencyMode != "live_file_copy") ||
		(r.ConsistencyMode == "snapshot" && r.SourceSnapshotAt == nil)) {
		return model.NewError(model.CodeValidationFailed, "READY requires a committed generation and consistency metadata")
	}
	return nil
}

func sameBackupTime(a, b *time.Time) bool {
	if a == nil || b == nil {
		return a == b
	}
	// PostgreSQL timestamps have microsecond precision.
	return a.Truncate(time.Microsecond).Equal(b.Truncate(time.Microsecond))
}

func (r HomeBackupReport) sameResult(saved *HomeBackup) bool {
	return saved.Status == r.Status && saved.Generation == r.Generation &&
		saved.ConsistencyMode == r.ConsistencyMode && saved.Files == r.Files && saved.Bytes == r.Bytes &&
		saved.ErrorCode == r.ErrorCode && saved.ErrorMessage == r.ErrorMessage &&
		sameBackupTime(saved.SourceSnapshotAt, r.SourceSnapshotAt) && sameBackupTime(saved.CompletedAt, r.CompletedAt)
}

func (s *PG) ReportHomeBackup(ctx context.Context, id uuid.UUID, r HomeBackupReport, now time.Time) (*HomeBackup, error) {
	if err := r.validate(); err != nil {
		return nil, err
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	b, err := scanHomeBackup(tx.QueryRow(ctx, `SELECT `+backupColumns+` FROM home_backups WHERE backup_id=$1 FOR UPDATE`, id))
	if err != nil {
		return nil, err
	}
	if b.OwnerID != r.OwnerID {
		return nil, model.NewError(model.CodeAccessDenied, "backup belongs to another account")
	}
	if b.LeaseID == nil || *b.LeaseID != r.LeaseID || b.Attempt != r.Attempt || b.WorkerID != r.WorkerID {
		return nil, model.NewError(model.CodeConflict, "mismatched Home backup lease")
	}
	if b.Status == "READY" || b.Status == "FAILED" {
		// The client may have lost the response after the first commit.
		// Only an exact replay of that attempt can outlive its deadline.
		if !r.sameResult(b) {
			return nil, model.NewError(model.CodeConflict, "backup already finished with another result")
		}
		return b, nil
	}
	if b.Status != "RUNNING" || b.LeaseUntil == nil || !now.Before(*b.LeaseUntil) {
		return nil, model.NewError(model.CodeConflict, "stale Home backup lease")
	}
	b, err = scanHomeBackup(tx.QueryRow(ctx, `UPDATE home_backups
		SET status=$2,generation=$3,consistency_mode=$4,source_snapshot_at=$5,completed_at=$6,
		files=$7,bytes=$8,error_code=$9,error_message=$10,updated_at=$11
		WHERE backup_id=$1 RETURNING `+backupColumns, id, r.Status, r.Generation, r.ConsistencyMode,
		r.SourceSnapshotAt, r.CompletedAt, r.Files, r.Bytes, r.ErrorCode, r.ErrorMessage, now))
	if err != nil {
		return nil, err
	}
	if r.Status == "READY" {
		if _, err := tx.Exec(ctx, `UPDATE home_backup_settings SET last_success_at=$2,updated_at=$3
			WHERE owner_id=$1`, r.OwnerID, r.CompletedAt, now); err != nil {
			return nil, err
		}
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return b, nil
}
