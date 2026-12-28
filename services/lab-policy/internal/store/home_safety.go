package store

import (
	"context"
	"errors"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// Independent training can reference Home before it owns a GPU or workspace.
// Use the same predicates in the read-only plan and in both write paths.
type homeActivity struct {
	workspace, training, openTask, copying, switching, registered bool
}

func readHomeActivity(ctx context.Context, tx pgx.Tx, owner uuid.UUID) (homeActivity, error) {
	var a homeActivity
	err := tx.QueryRow(ctx, `SELECT
		EXISTS (SELECT FROM reservations WHERE subject_id=$1 AND state IN ('RESERVED','COMMITTED')),
		EXISTS (SELECT FROM training_jobs WHERE owner_id=$1 AND finished_at IS NULL),
		EXISTS (SELECT FROM storage_tasks WHERE coder_user_id=$1 AND status IN ('PENDING','LEASED')),
		EXISTS (SELECT FROM home_migrations WHERE owner_id=$1 AND state='COPYING'),
		EXISTS (SELECT FROM home_migrations m
			JOIN homes h ON h.coder_user_id=m.owner_id
			JOIN storage_tasks t ON t.task_id=h.provision_task_id AND t.coder_user_id=h.coder_user_id
			WHERE m.owner_id=$1 AND m.state='SWITCHED' AND t.operation='provision'
			AND t.created_at=m.switched_at AND t.status IN ('PENDING','LEASED')),
		EXISTS (SELECT FROM homes h JOIN home_identities i ON i.owner_id=h.coder_user_id
			WHERE i.owner_id=$1 AND i.uid=h.uid AND i.gid=h.gid)`, owner).
		Scan(&a.workspace, &a.training, &a.openTask, &a.copying, &a.switching, &a.registered)
	return a, err
}

func (a homeActivity) computing() bool { return a.workspace || a.training }

func (a homeActivity) checkSource(h *model.Home) error {
	if h.BackendKind != "" && h.BackendKind != "nfs" {
		return model.NewError(model.CodeConflict, "home is not legacy NFS")
	}
	if h.Status != model.HomeReady || !h.Configured() {
		return model.NewError(model.CodeConflict, "home is not ready")
	}
	if !a.registered {
		return model.NewError(model.CodeConflict, "register the source Home UID and GID before migration").WithDetail("reason", "home_identity_required")
	}
	if a.computing() {
		return model.NewError(model.CodeConflict, "workspaces and training must stop before migration").WithDetail("reason", "active_compute")
	}
	if a.openTask {
		return model.NewError(model.CodeConflict, "an open storage task blocks migration")
	}
	return nil
}

// The snapshot contains binding and quota, not changing usage samples.
func (m *HomeMigration) matchesSource(h *model.Home) bool {
	old := &m.Old
	return old.BackendKind == h.BackendKind && old.Namespace == h.Namespace && old.Claim == h.Claim &&
		old.VolumeName == h.VolumeName && old.StorageClass == h.StorageClass && old.CSIDriver == h.CSIDriver &&
		old.Enforce == h.Enforce && old.Status == h.Status && equalOptional(old.UID, h.UID) &&
		equalOptional(old.GID, h.GID) && equalOptional(old.ProjectID, h.ProjectID) &&
		equalOptional(old.HardLimitBytes, h.HardLimitBytes)
}

// SWITCHED remains the historical checkpoint even after confirmation. A
// subsequent resize can temporarily return Home to PROVISIONING or FAILED.
// Only the current, unconfirmed provision task installed in the switch
// transaction can be cancelled. A missing or different binding fails closed.
func rollbackTask(ctx context.Context, tx pgx.Tx, owner uuid.UUID) (uuid.UUID, error) {
	var task uuid.UUID
	err := tx.QueryRow(ctx, `SELECT t.task_id FROM home_migrations m
		JOIN homes h ON h.coder_user_id=m.owner_id
		JOIN storage_tasks t ON t.task_id=h.provision_task_id AND t.coder_user_id=m.owner_id
		WHERE m.owner_id=$1 AND m.state='SWITCHED'
			AND h.status IN ('PROVISIONING','FAILED') AND h.backend_kind='longhorn'
			AND h.claim=m.target_claim AND h.namespace=$2 AND h.volume_name=m.target_volume
			AND h.storage_class=m.target_storage_class AND h.csi_driver=m.target_csi_driver
			AND h.requested_bytes=m.target_desired_bytes AND h.hard_limit_bytes=m.old_hard_limit_bytes
			AND t.operation='provision' AND t.previous_quota_bytes IS NULL AND t.created_at=m.switched_at
			AND t.namespace=h.namespace AND t.quota_bytes=m.target_desired_bytes
			AND t.status IN ('PENDING','LEASED','FAILED')
		FOR UPDATE OF t,h`, owner, model.NamespaceFor(owner)).Scan(&task)
	if errors.Is(err, pgx.ErrNoRows) {
		return uuid.Nil, model.NewError(model.CodeConflict, "only the original unconfirmed migration task can be aborted").WithDetail("reason", "home_switch_changed")
	}
	return task, err
}
