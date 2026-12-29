package store

import (
	"context"
	"errors"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

// Keep the same columns and scan destinations for a single account and a page.
const budgetReadCols = `b.cpu_millicores, b.memory_bytes, b.gpu_standard, b.gpu_premium,
    b.max_workspaces, b.scratch_bytes, b.home_bytes`

const accountReadCols = budgetReadCols + `,
    l.used_cpu, l.used_memory, l.used_gpu_standard, l.used_gpu_premium, l.used_workspaces, l.used_scratch,
    l.reserved_cpu, l.reserved_memory, l.reserved_gpu_standard, l.reserved_gpu_premium, l.reserved_workspaces, l.reserved_scratch,
    l.revision`

func budgetFields(b *model.Budget) []any {
	return []any{&b.CPUMillicores, &b.MemoryBytes, &b.GPUStandard, &b.GPUPremium,
		&b.MaxWorkspaces, &b.ScratchBytes, &b.HomeBytes}
}

func accountFields(a *engine.Account) []any {
	return append(budgetFields(&a.Limits),
		&a.Usage.CPUMillicores, &a.Usage.MemoryBytes, &a.Usage.GPUStandard, &a.Usage.GPUPremium,
		&a.Usage.Workspaces, &a.Usage.ScratchBytes,
		&a.Reserved.CPUMillicores, &a.Reserved.MemoryBytes, &a.Reserved.GPUStandard, &a.Reserved.GPUPremium,
		&a.Reserved.Workspaces, &a.Reserved.ScratchBytes, &a.Revision,
	)
}

// GetAccount loads the budget and ledger for a subject.
func (s *PG) GetAccount(ctx context.Context, id uuid.UUID) (*engine.Account, error) {
	var a engine.Account
	err := s.pool.QueryRow(ctx, `SELECT `+accountReadCols+`
        FROM budgets b JOIN ledger l USING (coder_user_id) WHERE b.coder_user_id=$1`, id).Scan(accountFields(&a)...)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	return &a, err
}

// The roster checks the leading non-null home owner before scanning a left join.
const homeReadCols = `h.coder_user_id, h.status, h.hard_limit_bytes, h.used_bytes, h.enforce, h.backend_kind, h.volume_name,
    h.uid, h.gid, h.project_id, h.registered_at, h.last_error_code, h.last_error_msg, h.last_error_at,
    h.last_error_retryable, h.provision_task_id, h.namespace, h.claim, h.storage_class, h.csi_driver,
    h.requested_bytes, h.backup_generation, h.backup_consistency, h.last_backup_success_at, h.updated_at,
    CASE WHEN h.initialized AND h.init_uid=h.uid AND h.init_gid=h.gid THEN COALESCE(h.init_pvc_uid,'') ELSE '' END`

func homeFields(h *model.Home) []any {
	return []any{
		&h.CoderUserID, &h.Status, &h.HardLimitBytes, &h.UsedBytes, &h.Enforce, &h.BackendKind, &h.VolumeName,
		&h.UID, &h.GID, &h.ProjectID, &h.RegisteredAt, &h.LastErrorCode, &h.LastErrorMsg, &h.LastErrorAt,
		&h.LastErrorRetry, &h.ProvisionTaskID, &h.Namespace, &h.Claim, &h.StorageClass, &h.CSIDriver,
		&h.RequestedBytes, &h.BackupGeneration, &h.BackupConsistency, &h.LastBackupSuccessAt, &h.UpdatedAt,
		&h.InitializedClaimUID,
	}
}

// GetHome loads the personal storage record.
func (s *PG) GetHome(ctx context.Context, id uuid.UUID) (*model.Home, error) {
	return readHome(ctx, s.pool, id)
}

func readHome(ctx context.Context, db rowReader, id uuid.UUID) (*model.Home, error) {
	var h model.Home
	err := db.QueryRow(ctx, `SELECT `+homeReadCols+` FROM homes h WHERE h.coder_user_id=$1`, id).Scan(homeFields(&h)...)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	return &h, err
}

// Capture the result before releasing the owner lock. Another request may
// start a resize immediately after commit, even before the worker gets a reply.
func commitWithHome(ctx context.Context, tx pgx.Tx, owner uuid.UUID) (*model.Home, error) {
	home, err := readHome(ctx, tx, owner)
	if err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return home, nil
}
