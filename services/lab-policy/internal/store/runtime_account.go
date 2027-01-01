package store

import (
	"time"

	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// The anchor query has one row per member. The optional mounts and grants
// are joined to this roster by owner, never by username or result order.
const runtimeAccounts = `
        SELECT s.coder_user_id, s.username, s.status, s.tier,
               b.cpu_millicores, b.memory_bytes, b.gpu_standard, b.gpu_premium,
               b.max_workspaces, b.scratch_bytes, b.home_bytes, l.revision,
               h.status, h.hard_limit_bytes, h.used_bytes, h.enforce, h.volume_name,
               h.uid, h.gid, h.project_id, h.registered_at,
               h.initialized, COALESCE(bs.enabled,false), COALESCE(bs.frequency,'manual'),
               h.backend_kind, h.storage_class, h.csi_driver,
               COALESCE((SELECT task.quota_bytes FROM storage_tasks task
                         WHERE task.coder_user_id=h.coder_user_id AND task.status IN ('PENDING','LEASED')
                         ORDER BY task.created_at DESC LIMIT 1), h.requested_bytes),
               h.namespace, h.claim, COALESCE(ns.ready, false),
               EXISTS (SELECT FROM student_enrollments se WHERE se.owner_id=s.coder_user_id),
               t.owner_id IS NOT NULL, COALESCE(t.mode,''),
               CASE WHEN s.status='active' AND h.status='READY' AND h.initialized
                     AND v.posix_uid=h.uid AND v.volume_name=h.volume_name
                     AND e.enabled IS NOT TRUE AND p.retirement<>'retiring' THEN v.view_id ELSE '' END,
               CASE WHEN p.owner_id IS NULL OR e.storage_id IS NULL THEN ''
                    WHEN e.phase<>'ready' OR p.observed->>'exchange' IS DISTINCT FROM 'true' THEN 'none'
                    WHEN p.observed->>'projects'='true' THEN 'projects' ELSE 'exchange' END,
               COALESCE(e.storage_id,''), COALESCE(e.claim,''), COALESCE(e.posix_uid,0),
               COALESCE(e.capacity_bytes,0), COALESCE(e.generation,0), COALESCE(e.phase,''),
               COALESCE(e.pvc_uid,''), COALESCE(e.volume_handle,''), COALESCE(e.revision,0),
               e.identity_active IS FALSE
        FROM subjects s
        JOIN budgets b USING (coder_user_id)
        JOIN ledger l USING (coder_user_id)
        JOIN homes h USING (coder_user_id)
        LEFT JOIN namespace_status ns USING (coder_user_id)
        LEFT JOIN exchange_bindings e ON e.coder_user_id = s.coder_user_id
        LEFT JOIN student_services p ON p.owner_id=s.coder_user_id
        LEFT JOIN student_project_views v ON v.student_id=p.id AND v.owner_id=s.coder_user_id
        LEFT JOIN account_training_permissions t ON t.owner_id=s.coder_user_id
        LEFT JOIN home_backup_settings bs ON bs.owner_id = h.coder_user_id
        ORDER BY s.created_at, s.coder_user_id`

type runtimeAccount struct {
	user                              DesiredStateUser
	exchangeRevision                  int64
	trainingStandard, trainingPremium int64
}

func scanRuntimeAccount(row pgx.Row) (*runtimeAccount, error) {
	a := new(runtimeAccount)
	u := &a.user
	h := &u.Home
	var b model.Budget
	var ex ExchangeProjection
	var status model.HomeStatus
	var trainingMode string
	if err := row.Scan(&u.UserID, &u.Username, &u.Status, &u.Tier,
		&b.CPUMillicores, &b.MemoryBytes, &b.GPUStandard, &b.GPUPremium,
		&b.MaxWorkspaces, &b.ScratchBytes, &b.HomeBytes, &u.Revision,
		&status, &h.HardLimitBytes, &h.UsedBytes, &h.Enforce, &h.Volume,
		&h.UID, &h.GID, &h.ProjectID, &h.RegisteredAt,
		&h.Initialized, &h.BackupEnabled, &h.BackupFrequency,
		&h.BackendKind, &h.StorageClass, &h.CSIDriver, &h.RequestedBytes, &h.Namespace, &h.Claim,
		&u.NamespaceReady, &u.ManagedStudent, &u.ManagedTraining, &trainingMode, &u.ProjectViewID, &u.CloudMode,
		&ex.StorageID, &ex.Claim, &ex.PosixUID, &ex.CapacityBytes, &ex.Generation, &ex.Phase,
		&ex.PVCUID, &ex.VolumeHandle, &a.exchangeRevision, &ex.FullAccountDisabled); err != nil {
		return nil, err
	}

	u.Namespace = model.NamespaceFor(u.UserID)
	u.OwnerLabel = model.OwnerLabel(u.UserID)
	u.Workspaces = []WorkspaceView{}
	if ex.StorageID != "" {
		u.Exchange = &ex
	}
	if h.Namespace == "" {
		h.Namespace = u.Namespace
	}
	if h.Claim == "" {
		h.Claim = model.HomeClaim(u.UserID)
	}
	if h.Enforce == "" && h.BackendKind == "longhorn" {
		h.Enforce = "longhorn"
	}
	h.Ready = status == model.HomeReady && h.HardLimitBytes != nil && *h.HardLimitBytes > 0
	u.Quota = QuotaProjection{
		CPUMillicores:    b.CPUMillicoresValue(),
		MemoryBytes:      b.MemoryBytesValue(),
		GPUStandard:      intOrZero(b.GPUStandard),
		GPUPremium:       intOrZero(b.GPUPremium),
		Pods:             intOrZero(b.MaxWorkspaces),
		EphemeralStorage: SystemEphemeralBytes * intOrZero(b.MaxWorkspaces),
		ScratchBytes:     b.ScratchBytesValue(),
	}
	// A shrink only lowers the ceiling once the old actual size is gone.
	if h.HardLimitBytes != nil {
		u.Quota.HomeStorageBytes = max(0, *h.HardLimitBytes)
	}
	if status != model.HomeReady && h.RequestedBytes != nil {
		u.Quota.HomeStorageBytes = max(u.Quota.HomeStorageBytes, *h.RequestedBytes)
	}
	if allowance := model.JobAllowance(trainingMode); allowance != nil {
		a.trainingStandard = int64(allowance.StandardCards)
	}
	return a, nil
}

// addGrant keeps job-only cards separate from concurrent workspace limits.
// A live hold keeps an in-flight job covered until the allocation is released.
func (a *runtimeAccount) addGrant(g model.Grant, held bool, now time.Time) {
	active := g.StateAt(now) == model.GrantActive
	standard, premium := int64(g.MaxSpec.GPUStandard), int64(g.MaxSpec.GPUPremium)
	q := &a.user.Quota
	switch g.GPUScope {
	case model.TrainingGrant:
		if active || held {
			a.trainingStandard = max(a.trainingStandard, standard)
			a.trainingPremium = max(a.trainingPremium, premium)
		}
		return
	case "tier":
		return // An older total grant caps access but never raises the budget.
	case "tier_extra":
		if !active {
			return
		}
	default:
		if !active && !(held && grantTimeValid(g, now)) {
			return
		}
		q.CPUMillicores += g.MaxSpec.CPUMillicores
		q.MemoryBytes += g.MaxSpec.MemoryBytes
		q.ScratchBytes += g.MaxSpec.ScratchBytes
	}
	q.GPUStandard += standard
	q.GPUPremium += premium
}

func (a *runtimeAccount) projection() DesiredStateUser {
	// Admission checks the purpose of each grant. Kubernetes only needs
	// the larger ceiling, never the sum of a job and a workspace grant.
	u := a.user
	q := &u.Quota
	q.GPUStandard = max(q.GPUStandard, a.trainingStandard)
	q.GPUPremium = max(q.GPUPremium, a.trainingPremium)
	q.GPUTotal = q.GPUStandard + q.GPUPremium
	return u
}

func intOrZero(v *int) int64 {
	if v == nil {
		return 0
	}
	return int64(*v)
}
