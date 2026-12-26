package store

import (
	"context"
	"errors"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

func loadAccountTx(ctx context.Context, tx pgx.Tx, id uuid.UUID) (*engine.Account, error) {
	var a engine.Account
	err := tx.QueryRow(ctx, `
		SELECT b.cpu_millicores, b.memory_bytes, b.gpu_standard, b.gpu_premium, b.max_workspaces,
		       b.scratch_bytes, b.home_bytes,
		       l.used_cpu, l.used_memory, l.used_gpu_standard, l.used_gpu_premium, l.used_workspaces, l.used_scratch,
		       l.reserved_cpu, l.reserved_memory, l.reserved_gpu_standard, l.reserved_gpu_premium,
		       l.reserved_workspaces, l.reserved_scratch, l.revision
		FROM budgets b JOIN ledger l USING (coder_user_id)
		WHERE b.coder_user_id=$1 FOR UPDATE OF l`, id).Scan(
		&a.Limits.CPUMillicores, &a.Limits.MemoryBytes, &a.Limits.GPUStandard, &a.Limits.GPUPremium,
		&a.Limits.MaxWorkspaces, &a.Limits.ScratchBytes, &a.Limits.HomeBytes,
		&a.Usage.CPUMillicores, &a.Usage.MemoryBytes, &a.Usage.GPUStandard, &a.Usage.GPUPremium,
		&a.Usage.Workspaces, &a.Usage.ScratchBytes,
		&a.Reserved.CPUMillicores, &a.Reserved.MemoryBytes, &a.Reserved.GPUStandard, &a.Reserved.GPUPremium,
		&a.Reserved.Workspaces, &a.Reserved.ScratchBytes, &a.Revision)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	return &a, err
}

func writeAccountTx(ctx context.Context, tx pgx.Tx, id uuid.UUID, a *engine.Account) error {
	_, err := tx.Exec(ctx, `
		UPDATE ledger SET used_cpu=$2, used_memory=$3, used_gpu_standard=$4, used_gpu_premium=$5,
			used_workspaces=$6, used_scratch=$7, reserved_cpu=$8, reserved_memory=$9,
			reserved_gpu_standard=$10, reserved_gpu_premium=$11, reserved_workspaces=$12,
			reserved_scratch=$13, revision=revision+1, updated_at=now()
		WHERE coder_user_id=$1`,
		id, a.Usage.CPUMillicores, a.Usage.MemoryBytes, a.Usage.GPUStandard, a.Usage.GPUPremium,
		a.Usage.Workspaces, a.Usage.ScratchBytes, a.Reserved.CPUMillicores, a.Reserved.MemoryBytes,
		a.Reserved.GPUStandard, a.Reserved.GPUPremium, a.Reserved.Workspaces, a.Reserved.ScratchBytes)
	return err
}

func loadHomeTx(ctx context.Context, tx pgx.Tx, id uuid.UUID) (*model.Home, error) {
	var h model.Home
	err := tx.QueryRow(ctx, `SELECT coder_user_id, status, hard_limit_bytes, used_bytes, enforce,
		backend_kind, volume_name, uid, gid, project_id, registered_at, last_error_code, last_error_msg,
		last_error_at, last_error_retryable, provision_task_id, namespace, claim, storage_class, csi_driver,
		requested_bytes, backup_generation, backup_consistency, last_backup_success_at, updated_at FROM homes WHERE coder_user_id=$1`, id).
		Scan(&h.CoderUserID, &h.Status, &h.HardLimitBytes, &h.UsedBytes, &h.Enforce, &h.BackendKind,
			&h.VolumeName, &h.UID, &h.GID, &h.ProjectID, &h.RegisteredAt, &h.LastErrorCode, &h.LastErrorMsg,
			&h.LastErrorAt, &h.LastErrorRetry, &h.ProvisionTaskID, &h.Namespace, &h.Claim, &h.StorageClass, &h.CSIDriver,
			&h.RequestedBytes, &h.BackupGeneration, &h.BackupConsistency, &h.LastBackupSuccessAt, &h.UpdatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	return &h, err
}

func loadGrantsTx(ctx context.Context, tx pgx.Tx, id uuid.UUID) ([]model.Grant, error) {
	rows, err := tx.Query(ctx, `SELECT `+grantColumns+` FROM grants WHERE subject_id=$1 ORDER BY created_at ASC`, id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	return scanGrants(rows)
}

func loadGrantLiveCardsTx(ctx context.Context, tx pgx.Tx, id uuid.UUID) (map[uuid.UUID]int, error) {
	rows, err := tx.Query(ctx, `SELECT grant_id, COALESCE(SUM(gpu_standard+gpu_premium),0) FROM live_card_holds
		WHERE subject_id=$1 AND grant_id IS NOT NULL
		GROUP BY grant_id`, id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := map[uuid.UUID]int{}
	for rows.Next() {
		var gid uuid.UUID
		var n int
		if err := rows.Scan(&gid, &n); err != nil {
			return nil, err
		}
		out[gid] = n
	}
	return out, rows.Err()
}

func loadGrantLiveTx(ctx context.Context, tx pgx.Tx, id uuid.UUID) (map[uuid.UUID]int, error) {
	rows, err := tx.Query(ctx, `SELECT grant_id, count(*) FROM live_card_holds
		WHERE subject_id=$1 AND grant_id IS NOT NULL
		GROUP BY grant_id`, id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := map[uuid.UUID]int{}
	for rows.Next() {
		var gid uuid.UUID
		var n int
		if err := rows.Scan(&gid, &n); err != nil {
			return nil, err
		}
		out[gid] = n
	}
	return out, rows.Err()
}

func poolForTemplateTx(ctx context.Context, tx pgx.Tx, templateID uuid.UUID) (model.PoolID, bool, error) {
	var pool model.PoolID
	err := tx.QueryRow(ctx, `SELECT pool_id FROM pool_templates WHERE template_id=$1`, templateID).Scan(&pool)
	if errors.Is(err, pgx.ErrNoRows) {
		return "", false, nil
	}
	return pool, err == nil, err
}

func loadPoolsTx(ctx context.Context, tx pgx.Tx) (map[model.PoolID]model.Pool, error) {
	rows, err := tx.Query(ctx, `SELECT id, display_name, open, closed_reason, gpu_model,
		gpu_count_total, gpu_count_allocated, max_lease_seconds, requires_approval_for FROM resource_pools`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := map[model.PoolID]model.Pool{}
	for rows.Next() {
		var p model.Pool
		var approvals []string
		if err := rows.Scan(&p.ID, &p.DisplayName, &p.Open, &p.ClosedReason, &p.GPUModel,
			&p.GPUCountTotal, &p.GPUCountAllocated, &p.MaxLeaseSeconds, &approvals); err != nil {
			return nil, err
		}
		for _, a := range approvals {
			p.RequiresApprovalFor = append(p.RequiresApprovalFor, model.Tier(a))
		}
		out[p.ID] = p
	}
	return out, rows.Err()
}

func codeOf(err error) model.Code {
	var me *model.Error
	if errors.As(err, &me) {
		return me.Code
	}
	return ""
}
