package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

type HomeMigrationTarget struct {
	Claim        string `json:"claim"`
	Volume       string `json:"volume"`
	StorageClass string `json:"storage_class"`
	CSIDriver    string `json:"csi_driver"`
	DesiredBytes int64  `json:"desired_bytes"`
}

type HomeMigration struct {
	OwnerID    uuid.UUID           `json:"owner_id"`
	State      string              `json:"state"`
	Old        model.Home          `json:"old_home"`
	Target     HomeMigrationTarget `json:"target"`
	Revision   int64               `json:"revision"`
	Note       string              `json:"note"`
	CreatedAt  time.Time           `json:"created_at"`
	SwitchedAt *time.Time          `json:"switched_at"`
	UpdatedAt  time.Time           `json:"updated_at"`
}

func (t HomeMigrationTarget) Valid() bool {
	return t.Claim != "" && t.Volume != "" && t.StorageClass == "lab-home-longhorn" &&
		t.CSIDriver == "driver.longhorn.io" && t.DesiredBytes > 0
}

func (s *PG) GetHomeMigration(ctx context.Context, owner uuid.UUID) (*HomeMigration, error) {
	return readMigration(ctx, s.pool, owner)
}

func readMigration(ctx context.Context, db rowReader, owner uuid.UUID) (*HomeMigration, error) {
	var m HomeMigration
	var switched *time.Time
	err := db.QueryRow(ctx, `SELECT owner_id,state,
		old_backend_kind,old_namespace,old_claim,old_volume,old_storage_class,old_csi_driver,
		old_uid,old_gid,old_project_id,old_hard_limit_bytes,old_enforce,old_status,
		target_claim,target_volume,target_storage_class,target_csi_driver,target_desired_bytes,
		revision,note,created_at,switched_at,updated_at FROM home_migrations WHERE owner_id=$1`, owner).
		Scan(&m.OwnerID, &m.State, &m.Old.BackendKind, &m.Old.Namespace, &m.Old.Claim, &m.Old.VolumeName,
			&m.Old.StorageClass, &m.Old.CSIDriver, &m.Old.UID, &m.Old.GID, &m.Old.ProjectID,
			&m.Old.HardLimitBytes, &m.Old.Enforce, &m.Old.Status, &m.Target.Claim, &m.Target.Volume,
			&m.Target.StorageClass, &m.Target.CSIDriver, &m.Target.DesiredBytes, &m.Revision, &m.Note,
			&m.CreatedAt, &switched, &m.UpdatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	m.SwitchedAt = switched
	return &m, err
}

func commitWithMigration(ctx context.Context, tx pgx.Tx, owner uuid.UUID) (*HomeMigration, error) {
	m, err := readMigration(ctx, tx, owner)
	if err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return m, nil
}

// PlanHomeMigration is read-only: it checks the legacy Home and busy state.
func (s *PG) PlanHomeMigration(ctx context.Context, owner uuid.UUID) (map[string]any, error) {
	home, err := s.GetHome(ctx, owner)
	if err != nil {
		return nil, err
	}
	sub, err := s.GetSubject(ctx, owner)
	if err != nil {
		return nil, err
	}
	isAdmin, err := s.IsAdmin(ctx, owner)
	if err != nil {
		return nil, err
	}
	var busy, openTask bool
	if err := s.pool.QueryRow(ctx, `SELECT EXISTS (SELECT 1 FROM reservations WHERE subject_id=$1 AND state IN ('RESERVED','COMMITTED'))`, owner).Scan(&busy); err != nil {
		return nil, err
	}
	if err := s.pool.QueryRow(ctx, `SELECT EXISTS (SELECT 1 FROM storage_tasks WHERE coder_user_id=$1 AND status IN ('PENDING','LEASED'))`, owner).Scan(&openTask); err != nil {
		return nil, err
	}
	mig, _ := s.GetHomeMigration(ctx, owner)
	legacy := home.BackendKind == "" || home.BackendKind == "nfs"
	return map[string]any{
		"owner_id": owner, "username": sub.Username, "is_admin": isAdmin,
		"home_status": home.Status, "backend_kind": home.BackendKind, "volume": home.VolumeName,
		"claim": home.Claim, "uid": home.UID, "gid": home.GID, "hard_limit_bytes": home.HardLimitBytes,
		"legacy_nfs": legacy, "active_reservations": busy, "open_storage_task": openTask,
		"migration": mig, "ready_to_begin": legacy && home.Status == model.HomeReady && !busy && !openTask,
	}, nil
}

func (s *PG) BeginHomeMigrationAudited(ctx context.Context, owner uuid.UUID, target HomeMigrationTarget, actor uuid.UUID, note string, now time.Time) (*HomeMigration, error) {
	if !target.Valid() {
		return nil, model.NewError(model.CodeValidationFailed, "invalid migration target")
	}
	if target.Claim != model.HomeClaim(owner) {
		return nil, model.NewError(model.CodeConflict, "target claim must equal this owner's canonical Home claim")
	}
	if actor == uuid.Nil {
		actor = owner
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	if _, err := lockSubjectTx(ctx, tx, owner); err != nil {
		return nil, err
	}
	home, err := readHome(ctx, tx, owner)
	if err != nil {
		return nil, err
	}
	if home.BackendKind != "" && home.BackendKind != "nfs" {
		return nil, model.NewError(model.CodeConflict, "home is not legacy NFS")
	}
	if home.Status != model.HomeReady {
		return nil, model.NewError(model.CodeConflict, "home is not ready")
	}
	if home.HardLimitBytes == nil || *home.HardLimitBytes != target.DesiredBytes {
		return nil, model.NewError(model.CodeConflict, "migration target must preserve the registered Home capacity")
	}
	var busy, open bool
	if err := tx.QueryRow(ctx, `SELECT EXISTS (SELECT 1 FROM reservations WHERE subject_id=$1 AND state IN ('RESERVED','COMMITTED'))`, owner).Scan(&busy); err != nil {
		return nil, err
	}
	if busy {
		return nil, model.NewError(model.CodeConflict, "active reservations must be stopped before migration")
	}
	if err := tx.QueryRow(ctx, `SELECT EXISTS (SELECT 1 FROM storage_tasks WHERE coder_user_id=$1 AND status IN ('PENDING','LEASED'))`, owner).Scan(&open); err != nil {
		return nil, err
	}
	if open {
		return nil, model.NewError(model.CodeConflict, "an open storage task blocks migration")
	}
	var state string
	err = tx.QueryRow(ctx, `SELECT state FROM home_migrations WHERE owner_id=$1 FOR UPDATE`, owner).Scan(&state)
	if err == nil {
		if state != "CANCELLED" {
			return nil, model.NewError(model.CodeConflict, "a migration is already in progress")
		}
		if _, err := tx.Exec(ctx, `DELETE FROM home_migrations WHERE owner_id=$1`, owner); err != nil {
			return nil, err
		}
	} else if !errors.Is(err, pgx.ErrNoRows) {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `INSERT INTO home_migrations
		(owner_id,state,old_backend_kind,old_namespace,old_claim,old_volume,old_storage_class,old_csi_driver,
		 old_uid,old_gid,old_project_id,old_hard_limit_bytes,old_enforce,old_status,
		 target_claim,target_volume,target_storage_class,target_csi_driver,target_desired_bytes,created_at,updated_at)
		VALUES ($1,'COPYING',$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$19)`,
		owner, home.BackendKind, home.Namespace, home.Claim, home.VolumeName, home.StorageClass, home.CSIDriver,
		home.UID, home.GID, home.ProjectID, home.HardLimitBytes, home.Enforce, home.Status,
		target.Claim, target.Volume, target.StorageClass, target.CSIDriver, target.DesiredBytes, now); err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{Action: "home.migration.begin", ActorID: actor,
		SubjectID: &owner, ResourceType: "home", ResourceID: owner.String(), Decision: "info",
		Reason: note, NewState: map[string]any{"state": "COPYING", "claim": target.Claim,
			"volume": target.Volume, "desired_bytes": target.DesiredBytes}, OccurredAt: now}); err != nil {
		return nil, err
	}
	return commitWithMigration(ctx, tx, owner)
}

func (s *PG) SwitchHomeMigrationAudited(ctx context.Context, owner uuid.UUID, target HomeMigrationTarget, actor uuid.UUID, note string, now time.Time) (*model.Home, error) {
	if !target.Valid() {
		return nil, model.NewError(model.CodeValidationFailed, "invalid migration target")
	}
	if target.Claim != model.HomeClaim(owner) {
		return nil, model.NewError(model.CodeConflict, "target claim must equal this owner's canonical Home claim")
	}
	if actor == uuid.Nil {
		actor = owner
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	if _, err := lockSubjectTx(ctx, tx, owner); err != nil {
		return nil, err
	}
	var state string
	var t HomeMigrationTarget
	if err := tx.QueryRow(ctx, `SELECT state,target_claim,target_volume,target_storage_class,target_csi_driver,target_desired_bytes
		FROM home_migrations WHERE owner_id=$1 FOR UPDATE`, owner).Scan(&state, &t.Claim, &t.Volume, &t.StorageClass, &t.CSIDriver, &t.DesiredBytes); err != nil {
		return nil, err
	}
	if state != "COPYING" {
		return nil, model.NewError(model.CodeConflict, "migration is not in COPYING state")
	}
	if t != target {
		return nil, model.NewError(model.CodeConflict, "target does not match the begun migration")
	}
	task := uuid.New()
	if _, err := tx.Exec(ctx, `INSERT INTO storage_tasks
		(task_id,coder_user_id,namespace,quota_bytes,operation,status,created_at,updated_at)
		VALUES ($1,$2,$3,$4,'provision','PENDING',$5,$5)`,
		task, owner, model.NamespaceFor(owner), target.DesiredBytes, now); err != nil {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE homes SET backend_kind='longhorn',namespace=$2,claim=$3,volume_name=$4,
		storage_class=$5,csi_driver=$6,status='PROVISIONING',enforce='longhorn',requested_bytes=$7,
		project_id=NULL,backup_generation='',backup_consistency='',last_backup_success_at=NULL,
		provision_task_id=$9,last_error_code='',last_error_msg='',updated_at=$8
		WHERE coder_user_id=$1`, owner, model.NamespaceFor(owner), target.Claim, target.Volume,
		target.StorageClass, target.CSIDriver, target.DesiredBytes, now, task); err != nil {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE home_migrations SET state='SWITCHED',switched_at=$2,revision=revision+1,updated_at=$2 WHERE owner_id=$1`, owner, now); err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{Action: "home.migration.switch", ActorID: actor,
		SubjectID: &owner, ResourceType: "home", ResourceID: owner.String(), Decision: "info",
		Reason: note, NewState: map[string]any{"state": "SWITCHED", "task_id": task,
			"claim": target.Claim, "volume": target.Volume, "class": target.StorageClass,
			"csi": target.CSIDriver, "desired_bytes": target.DesiredBytes}, OccurredAt: now}); err != nil {
		return nil, err
	}
	return commitWithHome(ctx, tx, owner)
}

func (s *PG) AbortHomeMigrationAudited(ctx context.Context, owner uuid.UUID, reason string, actor uuid.UUID, now time.Time) (*HomeMigration, error) {
	if actor == uuid.Nil {
		actor = owner
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	if _, err := lockSubjectTx(ctx, tx, owner); err != nil {
		return nil, err
	}
	var state string
	var old model.Home
	if err := tx.QueryRow(ctx, `SELECT state,old_backend_kind,old_namespace,old_claim,old_volume,
		old_storage_class,old_csi_driver,old_uid,old_gid,old_project_id,old_hard_limit_bytes,old_enforce,old_status
		FROM home_migrations WHERE owner_id=$1 FOR UPDATE`, owner).
		Scan(&state, &old.BackendKind, &old.Namespace, &old.Claim, &old.VolumeName, &old.StorageClass,
			&old.CSIDriver, &old.UID, &old.GID, &old.ProjectID, &old.HardLimitBytes, &old.Enforce, &old.Status); err != nil {
		return nil, err
	}
	if state == "SWITCHED" {
		var current model.HomeStatus
		var migrationTask *uuid.UUID
		if err := tx.QueryRow(ctx, `SELECT status,provision_task_id FROM homes WHERE coder_user_id=$1 FOR UPDATE`, owner).Scan(&current, &migrationTask); err != nil {
			return nil, err
		}
		if current == model.HomeReady {
			return nil, model.NewError(model.CodeConflict, "the new home is already READY; abort would discard confirmed data")
		}
		if migrationTask != nil {
			if _, err := tx.Exec(ctx, `UPDATE storage_tasks SET status='FAILED', error_code='MIGRATION_ABORTED',
				error_message='migration aborted; old Home restored', lease_until=NULL, updated_at=$2
				WHERE task_id=$1 AND coder_user_id=$3 AND operation='provision' AND status IN ('PENDING','LEASED')`,
				*migrationTask, now, owner); err != nil {
				return nil, err
			}
		}
		if _, err := tx.Exec(ctx, `UPDATE homes SET backend_kind=$2,namespace=$3,claim=$4,volume_name=$5,
			storage_class=$6,csi_driver=$7,uid=$8,gid=$9,project_id=$10,hard_limit_bytes=$11,
			enforce=$12,status=$13,requested_bytes=NULL,provision_task_id=NULL,updated_at=$14 WHERE coder_user_id=$1`,
			owner, old.BackendKind, old.Namespace, old.Claim, old.VolumeName, old.StorageClass,
			old.CSIDriver, old.UID, old.GID, old.ProjectID, old.HardLimitBytes, old.Enforce, old.Status, now); err != nil {
			return nil, err
		}
	} else if state != "COPYING" {
		return nil, model.NewError(model.CodeConflict, "migration cannot be aborted in its current state")
	}
	if _, err := tx.Exec(ctx, `UPDATE home_migrations SET state='CANCELLED',note=$2,revision=revision+1,updated_at=$3 WHERE owner_id=$1`, owner, reason, now); err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{Action: "home.migration.abort", ActorID: actor,
		SubjectID: &owner, ResourceType: "home", ResourceID: owner.String(), Decision: "info",
		Reason: reason, NewState: map[string]any{"state": "CANCELLED", "previous": state}, OccurredAt: now}); err != nil {
		return nil, err
	}
	return commitWithMigration(ctx, tx, owner)
}

// Backward-compatible wrappers used by older callers/tests. They are audited
// with the owner as actor and an empty note.
func (s *PG) BeginHomeMigration(ctx context.Context, owner uuid.UUID, target HomeMigrationTarget, now time.Time) (*HomeMigration, error) {
	return s.BeginHomeMigrationAudited(ctx, owner, target, owner, "", now)
}
func (s *PG) SwitchHomeMigration(ctx context.Context, owner uuid.UUID, target HomeMigrationTarget, now time.Time) (*model.Home, error) {
	return s.SwitchHomeMigrationAudited(ctx, owner, target, owner, "", now)
}
func (s *PG) AbortHomeMigration(ctx context.Context, owner uuid.UUID, reason string, now time.Time) (*HomeMigration, error) {
	return s.AbortHomeMigrationAudited(ctx, owner, reason, owner, now)
}

func (s *PG) HomeMigrationBlocksAdmit(ctx context.Context, owner uuid.UUID) (bool, error) {
	var state string
	err := s.pool.QueryRow(ctx, `SELECT state FROM home_migrations WHERE owner_id=$1`, owner).Scan(&state)
	if errors.Is(err, pgx.ErrNoRows) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	return state == "COPYING", nil
}
