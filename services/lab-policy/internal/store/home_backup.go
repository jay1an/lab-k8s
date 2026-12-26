package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

type HomeBackupSettings struct {
	OwnerID       uuid.UUID  `json:"owner_id"`
	Enabled       bool       `json:"enabled"`
	Frequency     string     `json:"frequency"`
	LastAttemptAt *time.Time `json:"last_attempt_at"`
	LastSuccessAt *time.Time `json:"last_success_at"`
	UpdatedAt     time.Time  `json:"updated_at"`
}

type HomeBackup struct {
	BackupID         uuid.UUID  `json:"backup_id"`
	OwnerID          uuid.UUID  `json:"owner_id"`
	Claim            string     `json:"claim"`
	Volume           string     `json:"volume"`
	Attempt          int        `json:"attempt"`
	LeaseID          *uuid.UUID `json:"lease_id"`
	WorkerID         string     `json:"worker_id"`
	LeaseUntil       *time.Time `json:"leased_until"`
	Status           string     `json:"status"`
	Trigger          string     `json:"trigger"`
	Generation       string     `json:"generation"`
	ConsistencyMode  string     `json:"consistency_mode"`
	SourceSnapshotAt *time.Time `json:"source_snapshot_at"`
	CompletedAt      *time.Time `json:"completed_at"`
	Files            int64      `json:"files"`
	Bytes            int64      `json:"bytes"`
	ErrorCode        string     `json:"error_code"`
	ErrorMessage     string     `json:"error_message"`
	CreatedAt        time.Time  `json:"created_at"`
	UpdatedAt        time.Time  `json:"updated_at"`
}

func (s *PG) HomeBackupSettings(ctx context.Context, owner uuid.UUID) (*HomeBackupSettings, error) {
	var x HomeBackupSettings
	err := s.pool.QueryRow(ctx, `SELECT owner_id,enabled,frequency,last_attempt_at,last_success_at,updated_at
		FROM home_backup_settings WHERE owner_id=$1`, owner).Scan(&x.OwnerID, &x.Enabled, &x.Frequency, &x.LastAttemptAt, &x.LastSuccessAt, &x.UpdatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return &HomeBackupSettings{OwnerID: owner, Frequency: "manual"}, nil
	}
	return &x, err
}

func (s *PG) SetHomeBackupSettings(ctx context.Context, owner uuid.UUID, enabled bool, frequency string, now time.Time) (*HomeBackupSettings, error) {
	switch frequency {
	case "manual", "hourly", "daily", "weekly":
	default:
		return nil, model.NewError(model.CodeValidationFailed, "invalid backup frequency")
	}
	if _, err := s.pool.Exec(ctx, `INSERT INTO home_backup_settings (owner_id,enabled,frequency,updated_at) VALUES ($1,$2,$3,$4)
		ON CONFLICT (owner_id) DO UPDATE SET enabled=$2,frequency=$3,updated_at=$4`, owner, enabled, frequency, now); err != nil {
		return nil, err
	}
	return s.HomeBackupSettings(ctx, owner)
}

// RequestHomeBackup serializes requests for one owner. A duplicate click
// observes the existing attempt without changing its timestamp or schedule.
func (s *PG) RequestHomeBackup(ctx context.Context, owner uuid.UUID, trigger string, now time.Time) (*HomeBackup, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var status, backend, claim, volume string
	if err := tx.QueryRow(ctx, `SELECT status,backend_kind,claim,volume_name FROM homes
		WHERE coder_user_id=$1 FOR UPDATE`, owner).Scan(&status, &backend, &claim, &volume); err != nil {
		return nil, err
	}
	if status != "READY" || backend != "longhorn" || claim != model.HomeClaim(owner) || volume == "" {
		return nil, model.NewError(model.CodeConflict, "Home is not ready for a Longhorn backup")
	}
	job, err := scanHomeBackup(tx.QueryRow(ctx, `SELECT `+backupColumns+` FROM home_backups
		WHERE owner_id=$1 AND status IN ('PENDING','RUNNING') FOR UPDATE`, owner))
	if errors.Is(err, ErrNotFound) {
		job, err = scanHomeBackup(tx.QueryRow(ctx, `INSERT INTO home_backups
			(backup_id,owner_id,trigger,created_at,updated_at) VALUES ($1,$2,$3,$4,$4)
			RETURNING `+backupColumns, uuid.New(), owner, trigger, now))
		if err != nil {
			return nil, err
		}
		_, err = tx.Exec(ctx, `INSERT INTO home_backup_settings (owner_id,last_attempt_at,updated_at)
			VALUES ($1,$2,$2) ON CONFLICT (owner_id)
			DO UPDATE SET last_attempt_at=$2,updated_at=$2`, owner, now)
	}
	if err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return job, nil
}
