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

const (
	PlatformDailyJob     = "coder-home-daily"
	BackupReasonSuccess  = "longhorn_backup_completed"
	BackupReasonFailed   = "longhorn_backup_failed"
	BackupReasonNoChange = "longhorn_reports_no_new_data"
	BackupReasonUnknown  = "unknown"
)

type HomeBackupScheduled struct {
	OwnerID       uuid.UUID  `json:"owner_id"`
	RunID         string     `json:"run_id"`
	JobName       string     `json:"job_name"`
	PVCUID        string     `json:"pvc_uid"`
	Volume        string     `json:"volume"`
	State         string     `json:"state"`
	ReasonCode    string     `json:"reason_code"`
	ObservedAt    time.Time  `json:"observed_at"`
	CompletedAt   *time.Time `json:"completed_at"`
	BackupUID     string     `json:"backup_uid"`
	BackupName    string     `json:"backup_name"`
	LastSuccessAt *time.Time `json:"last_success_at"`
	UpdatedAt     time.Time  `json:"updated_at"`
}

type HomeBackupSnapshotInput struct {
	OwnerID     uuid.UUID
	RunID       string
	JobName     string
	PVCUID      string
	Volume      string
	State       string
	ReasonCode  string
	ObservedAt  time.Time
	CompletedAt *time.Time
	BackupUID   string
	BackupName  string
}

func validSnapshotState(state, reason string) bool {
	switch state {
	case "success":
		return reason == BackupReasonSuccess
	case "failed":
		return reason == BackupReasonFailed
	case "no_new_data":
		return reason == BackupReasonNoChange
	case "unknown":
		return reason == BackupReasonUnknown
	}
	return false
}

func sameSnapshot(a, b *HomeBackupScheduled) bool {
	if a == nil || b == nil {
		return false
	}
	return a.RunID == b.RunID && a.State == b.State && a.ReasonCode == b.ReasonCode &&
		equalTime(a.CompletedAt, b.CompletedAt) && a.BackupUID == b.BackupUID && a.BackupName == b.BackupName
}

func equalTime(a, b *time.Time) bool {
	if a == nil || b == nil {
		return a == nil && b == nil
	}
	return a.Equal(*b)
}

func (s *PG) RecordHomeBackupSnapshot(ctx context.Context, in HomeBackupSnapshotInput) (*HomeBackupScheduled, bool, error) {
	if !validSnapshotState(in.State, in.ReasonCode) {
		return nil, false, model.NewError(model.CodeValidationFailed, "state/reason_code is not an approved pair")
	}
	if in.JobName == "" || in.PVCUID == "" || in.Volume == "" || in.ObservedAt.IsZero() {
		return nil, false, model.NewError(model.CodeValidationFailed, "job_name, pvc_uid, volume and observed_at are required")
	}
	if in.JobName != PlatformDailyJob && in.JobName != "lab-home-"+strings.ReplaceAll(in.OwnerID.String(), "-", "") {
		return nil, false, model.NewError(model.CodeValidationFailed, "job_name does not match the owner Home task").WithDetail("reason", "job_owner_mismatch")
	}
	if in.State == "success" {
		if in.BackupUID == "" || in.BackupName == "" || in.CompletedAt == nil {
			return nil, false, model.NewError(model.CodeValidationFailed, "success requires backup_uid, backup_name and completed_at")
		}
		if in.CompletedAt.After(in.ObservedAt) {
			return nil, false, model.NewError(model.CodeValidationFailed, "completed_at is after observed_at")
		}
		if in.RunID != "scheduled:"+in.JobName+":"+in.BackupUID {
			return nil, false, model.NewError(model.CodeValidationFailed, "success run_id must be scheduled:<job_name>:<backup_uid>")
		}
	} else if in.State == "no_new_data" || in.State == "unknown" {
		if in.CompletedAt != nil || in.BackupUID != "" || in.BackupName != "" || in.RunID != "" {
			return nil, false, model.NewError(model.CodeValidationFailed, "no_new_data/unknown must not carry a run id or backup completion evidence")
		}
	} else if in.State == "failed" {
		if in.BackupUID != "" {
			if in.RunID != "scheduled:"+in.JobName+":"+in.BackupUID {
				return nil, false, model.NewError(model.CodeValidationFailed, "failed run_id must match the backup_uid")
			}
		} else if in.RunID != "" {
			return nil, false, model.NewError(model.CodeValidationFailed, "failed without backup_uid must not carry a run_id")
		}
		if in.CompletedAt != nil && in.CompletedAt.After(in.ObservedAt) {
			return nil, false, model.NewError(model.CodeValidationFailed, "completed_at is after observed_at")
		}
	}
	in.ObservedAt = in.ObservedAt.UTC().Truncate(time.Microsecond)
	if in.CompletedAt != nil {
		t := in.CompletedAt.UTC().Truncate(time.Microsecond)
		in.CompletedAt = &t
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, false, err
	}
	defer tx.Rollback(ctx)
	var status, volume, initPVC, backend string
	if err := tx.QueryRow(ctx, `SELECT status,volume_name,COALESCE(init_pvc_uid,''),COALESCE(backend_kind,'') FROM homes WHERE coder_user_id=$1 FOR UPDATE`, in.OwnerID).
		Scan(&status, &volume, &initPVC, &backend); err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return nil, false, model.NewError(model.CodeNotFound, "Home not found")
		}
		return nil, false, err
	}
	if in.JobName == PlatformDailyJob && backend != "longhorn" {
		return nil, false, model.NewError(model.CodeConflict, "platform schedule requires a Longhorn Home")
	}
	if status != "READY" {
		return nil, false, model.NewError(model.CodeConflict, "Home is not ready").WithDetail("reason", "home_not_ready")
	}
	if volume == "" || in.Volume != volume {
		return nil, false, model.NewError(model.CodeConflict, "snapshot volume does not match the Home binding").WithDetail("reason", "volume_mismatch")
	}
	if initPVC == "" {
		return nil, false, model.NewError(model.CodeConflict, "Home has no initialization PVC evidence").WithDetail("reason", "init_pvc_missing")
	}
	if in.PVCUID != initPVC {
		return nil, false, model.NewError(model.CodeConflict, "snapshot PVC does not match the initialized Home").WithDetail("reason", "pvc_uid_mismatch")
	}
	old, err := getScheduledTx(ctx, tx, in.OwnerID)
	if err != nil && !errors.Is(err, pgx.ErrNoRows) {
		return nil, false, err
	}
	if old != nil && (old.Volume != volume || old.PVCUID != initPVC) {
		// Old binding evidence never participates in the new binding's order,
		// idempotency or last-success calculation.
		old = nil
	}
	if old != nil && in.ObservedAt.Before(old.ObservedAt) {
		return nil, false, model.NewError(model.CodeConflict, "snapshot is older than the stored observation").WithDetail("reason", "stale_observation")
	}
	if old != nil && in.ObservedAt.Equal(old.ObservedAt) {
		if sameSnapshot(old, &HomeBackupScheduled{RunID: in.RunID, State: in.State, ReasonCode: in.ReasonCode,
			CompletedAt: in.CompletedAt, BackupUID: in.BackupUID, BackupName: in.BackupName}) {
			if err := tx.Commit(ctx); err != nil {
				return nil, false, err
			}
			return old, false, nil
		}
		return nil, false, model.NewError(model.CodeConflict, "conflicting snapshots at the same observed_at").WithDetail("reason", "conflicting_observation")
	}
	var lastSuccess *time.Time
	if old != nil && old.JobName == in.JobName {
		lastSuccess = old.LastSuccessAt
	}
	if in.State == "success" && (lastSuccess == nil || in.CompletedAt.After(*lastSuccess)) {
		lastSuccess = in.CompletedAt
	}
	if _, err := tx.Exec(ctx, `INSERT INTO home_backup_scheduled
		(owner_id,run_id,job_name,pvc_uid,volume,state,reason_code,observed_at,completed_at,backup_uid,backup_name,last_success_at,updated_at)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,now())
		ON CONFLICT (owner_id) DO UPDATE SET run_id=$2,job_name=$3,pvc_uid=$4,volume=$5,state=$6,
		reason_code=$7,observed_at=$8,completed_at=$9,backup_uid=$10,backup_name=$11,last_success_at=$12,updated_at=now()`,
		in.OwnerID, in.RunID, in.JobName, in.PVCUID, in.Volume, in.State, in.ReasonCode, in.ObservedAt,
		in.CompletedAt, in.BackupUID, in.BackupName, lastSuccess); err != nil {
		return nil, false, err
	}
	out := &HomeBackupScheduled{OwnerID: in.OwnerID, RunID: in.RunID, JobName: in.JobName, PVCUID: in.PVCUID,
		Volume: in.Volume, State: in.State, ReasonCode: in.ReasonCode, ObservedAt: in.ObservedAt,
		CompletedAt: in.CompletedAt, BackupUID: in.BackupUID, BackupName: in.BackupName,
		LastSuccessAt: lastSuccess, UpdatedAt: time.Now().UTC()}
	if err := tx.Commit(ctx); err != nil {
		return nil, false, err
	}
	return out, true, nil
}

func getScheduledTx(ctx context.Context, tx pgx.Tx, owner uuid.UUID) (*HomeBackupScheduled, error) {
	var x HomeBackupScheduled
	err := tx.QueryRow(ctx, `SELECT owner_id,run_id,job_name,pvc_uid,volume,state,reason_code,observed_at,completed_at,backup_uid,backup_name,last_success_at,updated_at
		FROM home_backup_scheduled WHERE owner_id=$1`, owner).Scan(&x.OwnerID, &x.RunID, &x.JobName, &x.PVCUID, &x.Volume, &x.State, &x.ReasonCode, &x.ObservedAt, &x.CompletedAt, &x.BackupUID, &x.BackupName, &x.LastSuccessAt, &x.UpdatedAt)
	return &x, err
}

func (s *PG) HomeBackupScheduled(ctx context.Context, owner uuid.UUID) (*HomeBackupScheduled, error) {
	var x HomeBackupScheduled
	err := s.pool.QueryRow(ctx, `SELECT s.owner_id,s.run_id,s.job_name,s.pvc_uid,s.volume,s.state,s.reason_code,
		s.observed_at,s.completed_at,s.backup_uid,s.backup_name,s.last_success_at,s.updated_at
		FROM home_backup_scheduled s JOIN homes h ON h.coder_user_id=s.owner_id
		WHERE s.owner_id=$1 AND h.status='READY' AND h.volume_name<>'' AND h.init_pvc_uid<>''
		  AND h.volume_name=s.volume AND h.init_pvc_uid=s.pvc_uid`, owner).Scan(&x.OwnerID, &x.RunID, &x.JobName, &x.PVCUID, &x.Volume, &x.State, &x.ReasonCode, &x.ObservedAt, &x.CompletedAt, &x.BackupUID, &x.BackupName, &x.LastSuccessAt, &x.UpdatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	return &x, err
}
