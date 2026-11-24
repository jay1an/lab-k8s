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

func (s *PG) RequestHomeBackup(ctx context.Context, owner uuid.UUID, trigger string, now time.Time) (*HomeBackup, error) {
	var status string
	if err := s.pool.QueryRow(ctx, `SELECT status FROM homes WHERE coder_user_id=$1`, owner).Scan(&status); err != nil {
		return nil, err
	}
	if status != "READY" {
		return nil, model.NewError(model.CodeConflict, "Home is not ready")
	}
	if _, err := s.pool.Exec(ctx, `INSERT INTO home_backup_settings (owner_id,updated_at) VALUES ($1,$2) ON CONFLICT DO NOTHING`, owner, now); err != nil {
		return nil, err
	}
	if _, err := s.pool.Exec(ctx, `UPDATE home_backup_settings SET last_attempt_at=$2,updated_at=$2 WHERE owner_id=$1`, owner, now); err != nil {
		return nil, err
	}
	id := uuid.New()
	_, err := s.pool.Exec(ctx, `INSERT INTO home_backups (backup_id,owner_id,trigger,created_at,updated_at) VALUES ($1,$2,$3,$4,$4)`, id, owner, trigger, now)
	if isUniqueViolation(err) {
		var existing uuid.UUID
		if e := s.pool.QueryRow(ctx, `SELECT backup_id FROM home_backups WHERE owner_id=$1 AND status IN ('PENDING','RUNNING')`, owner).Scan(&existing); e == nil {
			return s.GetHomeBackup(ctx, existing)
		}
	}
	if err != nil {
		return nil, err
	}
	return s.GetHomeBackup(ctx, id)
}

func (s *PG) GetHomeBackup(ctx context.Context, id uuid.UUID) (*HomeBackup, error) {
	var b HomeBackup
	err := s.pool.QueryRow(ctx, `SELECT backup_id,owner_id,status,trigger,generation,consistency_mode,source_snapshot_at,completed_at,
		files,bytes,error_code,error_message,created_at,updated_at,attempt,lease_id,worker_id,lease_until FROM home_backups WHERE backup_id=$1`, id).
		Scan(&b.BackupID, &b.OwnerID, &b.Status, &b.Trigger, &b.Generation, &b.ConsistencyMode, &b.SourceSnapshotAt, &b.CompletedAt,
			&b.Files, &b.Bytes, &b.ErrorCode, &b.ErrorMessage, &b.CreatedAt, &b.UpdatedAt,
			&b.Attempt, &b.LeaseID, &b.WorkerID, &b.LeaseUntil)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	return &b, err
}

func (s *PG) ReportHomeBackup(ctx context.Context, id uuid.UUID, owner uuid.UUID, status, generation, mode string, source, completed *time.Time, files, bytes int64, code, msg string, attempt int, lease uuid.UUID, worker string, now time.Time) (*HomeBackup, error) {
	if status != "READY" && status != "FAILED" {
		return nil, model.NewError(model.CodeValidationFailed, "backup status must be READY or FAILED")
	}
	if status == "READY" && (generation == "" || (mode != "snapshot" && mode != "live_file_copy") || completed == nil || (mode == "snapshot" && source == nil)) {
		return nil, model.NewError(model.CodeValidationFailed, "READY requires a committed generation and consistency metadata")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var bOwner uuid.UUID
	var old, bWorker string
	var bAttempt int
	var bLease *uuid.UUID
	var until *time.Time
	if err := tx.QueryRow(ctx, `SELECT owner_id,status,attempt,lease_id,worker_id,lease_until FROM home_backups WHERE backup_id=$1 FOR UPDATE`, id).
		Scan(&bOwner, &old, &bAttempt, &bLease, &bWorker, &until); err != nil {
		return nil, err
	}
	if bOwner != owner {
		return nil, model.NewError(model.CodeAccessDenied, "backup belongs to another account")
	}
	if old == "PENDING" || old == "RUNNING" {
		if old != "RUNNING" || bLease == nil || *bLease != lease || bAttempt != attempt || bWorker != worker ||
			until == nil || !now.Before(*until) {
			return nil, model.NewError(model.CodeConflict, "stale or mismatched Home backup lease")
		}
	}
	if old == "READY" || old == "FAILED" {
		if old == status {
			if err := tx.Commit(ctx); err != nil {
				return nil, err
			}
			return s.GetHomeBackup(ctx, id)
		}
		return nil, model.NewError(model.CodeConflict, "backup already finished with another result")
	}
	if _, err := tx.Exec(ctx, `UPDATE home_backups SET status=$2,generation=$3,consistency_mode=$4,source_snapshot_at=$5,completed_at=$6,
		files=$7,bytes=$8,error_code=$9,error_message=$10,updated_at=$11 WHERE backup_id=$1`,
		id, status, generation, mode, source, completed, files, bytes, code, msg, now); err != nil {
		return nil, err
	}
	if status == "READY" {
		if _, err := tx.Exec(ctx, `UPDATE home_backup_settings SET last_success_at=$2,updated_at=$3 WHERE owner_id=$1`, owner, *completed, now); err != nil {
			return nil, err
		}
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetHomeBackup(ctx, id)
}
