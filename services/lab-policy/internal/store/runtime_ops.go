package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// DesiredStateUser is one user's projection in the batch snapshot.
type HomeProjection struct {
	Claim           string     `json:"claim"`
	Volume          string     `json:"volume"`
	Ready           bool       `json:"ready"`
	Namespace       string     `json:"namespace"`
	HardLimitBytes  *int64     `json:"hard_limit_bytes"`
	UsedBytes       *int64     `json:"used_bytes"`
	Enforce         string     `json:"enforce"`
	BackendKind     string     `json:"backend_kind,omitempty"`
	StorageClass    string     `json:"storage_class,omitempty"`
	CSIDriver       string     `json:"csi_driver,omitempty"`
	RequestedBytes  *int64     `json:"requested_bytes,omitempty"`
	Initialized     bool       `json:"initialized"`
	BackupEnabled   bool       `json:"backup_enabled"`
	BackupFrequency string     `json:"backup_frequency"`
	UID             *int       `json:"uid"`
	GID             *int       `json:"gid"`
	ProjectID       *int       `json:"project_id"`
	RegisteredAt    *time.Time `json:"registered_at"`
}

type DesiredStateUser struct {
	UserID             uuid.UUID           `json:"user_id"`
	ManagedStudent     bool                `json:"managed_student,omitempty"`
	ManagedTraining    bool                `json:"managed_training,omitempty"`
	ProjectViewID      string              `json:"project_view_id,omitempty"`
	CloudMode          string              `json:"student_cloud,omitempty"`
	Username           string              `json:"username"`
	Status             model.AccountStatus `json:"status"`
	Tier               model.Tier          `json:"tier"`
	Namespace          string              `json:"namespace"`
	OwnerLabel         string              `json:"owner_label"`
	Quota              QuotaProjection     `json:"quota"`
	Home               HomeProjection      `json:"home"`
	Workspaces         []WorkspaceView     `json:"workspaces"`
	Revision           int64               `json:"revision"`
	NamespaceReady     bool                `json:"namespace_ready"`
	PublicVolumeClaims []string            `json:"public_volume_claims"`
	SSD                *SSDProjection      `json:"ssd,omitempty"`
	Exchange           *ExchangeProjection `json:"exchange,omitempty"`
}

type SSDProjection struct {
	SpaceID       uuid.UUID `json:"space_id"`
	OwnerID       uuid.UUID `json:"owner_id"`
	Status        string    `json:"status"`
	BackendReady  bool      `json:"backend_ready"`
	BindingReady  bool      `json:"binding_ready"`
	Namespace     string    `json:"namespace"`
	Claim         string    `json:"claim"`
	PV            string    `json:"pv"`
	NFSServer     string    `json:"nfs_server"`
	NFSPath       string    `json:"nfs_path"`
	UID           *int      `json:"uid"`
	GID           *int      `json:"gid"`
	ProjectID     *int      `json:"project_id"`
	DesiredBytes  *int64    `json:"desired_bytes"`
	CapacityBytes *int64    `json:"effective_bytes"`
	Revision      int64     `json:"revision"`
}

// QuotaProjection always carries every dimension. A zero is a real ceiling of
// zero, never an omitted field that would read as unlimited.
type QuotaProjection struct {
	CPUMillicores int64 `json:"cpu_millicores"`
	MemoryBytes   int64 `json:"memory_bytes"`
	GPUTotal      int64 `json:"gpu_total"`
	GPUStandard   int64 `json:"gpu_standard"`
	GPUPremium    int64 `json:"gpu_premium"`
	Pods          int64 `json:"pods"`
	// EphemeralStorage is the system overhead a template needs to schedule at
	// all (image layers, logs). It is not Scratch and must not be zero merely
	// because the user asked for no scratch.
	EphemeralStorage int64 `json:"ephemeral_storage_bytes"`
	ScratchBytes     int64 `json:"scratch_bytes"`
	// HomeStorageBytes is the PVC request W3 projects. It is at least the
	// target and the last bound actual during an adjustment; never hardcoded.
	HomeStorageBytes int64 `json:"home_storage_bytes"`
}

// SystemEphemeralBytes is the floor for required node ephemeral storage.
const SystemEphemeralBytes = int64(128) << 20

// WorkspaceView is the minimal workspace projection.
type WorkspaceView struct {
	ID            uuid.UUID    `json:"id"`
	State         string       `json:"state"`
	SpecRevision  int64        `json:"spec_revision"`
	Pool          model.PoolID `json:"pool"`
	Spec          model.Spec   `json:"spec"`
	BuildID       string       `json:"build_id,omitempty"`
	ReservationID string       `json:"reservation_id"`
}

// DesiredState is the batch snapshot W3 projects.
type DesiredState struct {
	Revision int64              `json:"revision"`
	Users    []DesiredStateUser `json:"users"`
}

// DesiredState builds the batch snapshot. Every quota field is present even
// when zero, so an omitted field can never become an unlimited ceiling.
func (s *PG) DesiredStateSnapshot(ctx context.Context) (*DesiredState, error) {
	rows, err := s.pool.Query(ctx, `
		SELECT s.coder_user_id, s.username, s.status, s.tier,
		       b.cpu_millicores, b.memory_bytes, b.gpu_standard, b.gpu_premium,
		       b.max_workspaces, b.scratch_bytes, b.home_bytes, l.revision,
		       h.status, h.hard_limit_bytes, h.used_bytes, h.enforce, h.volume_name,
		       h.uid, h.gid, h.project_id, h.registered_at,
		       h.initialized, COALESCE(bs.enabled,false), COALESCE(bs.frequency,'manual'), h.backend_kind, h.storage_class, h.csi_driver, COALESCE((SELECT t.quota_bytes FROM storage_tasks t WHERE t.coder_user_id=h.coder_user_id
			   AND t.status IN ('PENDING','LEASED') ORDER BY t.created_at DESC LIMIT 1), h.requested_bytes), h.namespace, h.claim,
		       COALESCE(ns.ready, false), EXISTS (SELECT FROM student_enrollments se WHERE se.owner_id=s.coder_user_id),
               t.owner_id IS NOT NULL, COALESCE(t.mode,''),
               CASE WHEN s.status='active' AND h.status='READY' AND h.initialized AND v.posix_uid=h.uid AND v.volume_name=h.volume_name
                     AND e.enabled IS NOT TRUE AND p.retirement<>'retiring' THEN v.view_id ELSE '' END,
               CASE WHEN p.owner_id IS NULL OR e.storage_id IS NULL THEN ''
                    WHEN e.phase<>'ready' OR p.observed->>'exchange' IS DISTINCT FROM 'true' THEN 'none'
                    WHEN p.observed->>'projects'='true' THEN 'projects' ELSE 'exchange' END,
		       e.storage_id, e.claim, e.posix_uid, e.capacity_bytes, e.generation, e.phase, e.pvc_uid, e.volume_handle, e.revision, e.identity_active
		FROM subjects s
		JOIN budgets b USING (coder_user_id)
		JOIN ledger l USING (coder_user_id)
		JOIN homes h USING (coder_user_id)
		LEFT JOIN namespace_status ns USING (coder_user_id)
		LEFT JOIN exchange_bindings e ON e.coder_user_id = s.coder_user_id
        LEFT JOIN student_services p ON p.owner_id=s.coder_user_id
        LEFT JOIN student_project_views v ON v.student_id=p.id AND v.owner_id=s.coder_user_id
        LEFT JOIN student_training_permissions t ON t.owner_id=s.coder_user_id
		LEFT JOIN home_backup_settings bs ON bs.owner_id = h.coder_user_id
		ORDER BY s.created_at`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	ds := &DesiredState{}
	for rows.Next() {
		var u DesiredStateUser
		var homeStatus model.HomeStatus
		var homeLimit, homeUsed *int64
		var enforce, volume string
		var homeUID, homeGID, homeProject *int
		var homeRegistered *time.Time
		var homeInitialized, backupEnabled bool
		var backupFrequency, trainingMode string
		var backendKind, storageClass, csiDriver, homeNamespace, homeClaim string
		var requestedBytes *int64
		var exStorageID, exClaim, exPhase, exPVC, exHandle *string
		var exPosix, exCapacity, exGen, exRev *int64
		var exActive *bool
		var hb model.Budget
		if err := rows.Scan(&u.UserID, &u.Username, &u.Status, &u.Tier,
			&hb.CPUMillicores, &hb.MemoryBytes, &hb.GPUStandard, &hb.GPUPremium, &hb.MaxWorkspaces,
			&hb.ScratchBytes, &hb.HomeBytes, &u.Revision,
			&homeStatus, &homeLimit, &homeUsed, &enforce, &volume,
			&homeUID, &homeGID, &homeProject, &homeRegistered,
			&homeInitialized, &backupEnabled, &backupFrequency, &backendKind, &storageClass, &csiDriver, &requestedBytes, &homeNamespace, &homeClaim,
			&u.NamespaceReady, &u.ManagedStudent, &u.ManagedTraining, &trainingMode, &u.ProjectViewID, &u.CloudMode, &exStorageID, &exClaim, &exPosix, &exCapacity, &exGen, &exPhase, &exPVC, &exHandle, &exRev, &exActive); err != nil {
			return nil, err
		}
		u.Quota = QuotaProjection{
			CPUMillicores: hb.CPUMillicoresValue(), MemoryBytes: hb.MemoryBytesValue(),
			GPUTotal: hb.GPUValue(), GPUStandard: intOrZero(hb.GPUStandard),
			GPUPremium: intOrZero(hb.GPUPremium), Pods: intOrZero(hb.MaxWorkspaces),
			EphemeralStorage: SystemEphemeralBytes * intOrZero(hb.MaxWorkspaces),
			ScratchBytes:     hb.ScratchBytesValue(),
		}
		homeStorage := int64(0)
		if homeStatus == model.HomeReady {
			if homeLimit != nil && *homeLimit > 0 {
				homeStorage = *homeLimit
			}
		} else {
			if homeLimit != nil && *homeLimit > 0 {
				homeStorage = *homeLimit
			}
			if requestedBytes != nil && *requestedBytes > homeStorage {
				homeStorage = *requestedBytes
			}
		}
		u.Quota.HomeStorageBytes = homeStorage
		u.Namespace = model.NamespaceFor(u.UserID)
		u.OwnerLabel = model.OwnerLabel(u.UserID)
		claim := homeClaim
		if claim == "" {
			claim = model.HomeClaim(u.UserID)
		}
		namespace := homeNamespace
		if namespace == "" {
			namespace = model.NamespaceFor(u.UserID)
		}
		if enforce == "" && backendKind == "longhorn" {
			enforce = "longhorn"
		}
		u.Home = HomeProjection{Claim: claim, Volume: volume,
			Ready:     homeStatus == model.HomeReady && homeLimit != nil && *homeLimit > 0,
			Namespace: namespace, HardLimitBytes: homeLimit, UsedBytes: homeUsed,
			Enforce: enforce, BackendKind: backendKind, StorageClass: storageClass, CSIDriver: csiDriver,
			RequestedBytes: requestedBytes, Initialized: homeInitialized, BackupEnabled: backupEnabled, BackupFrequency: backupFrequency, UID: homeUID, GID: homeGID, ProjectID: homeProject, RegisteredAt: homeRegistered}
		grants, err := s.GrantsForSubject(ctx, u.UserID)
		if err != nil {
			return nil, err
		}
		holds, err := s.GrantLiveCards(ctx, u.UserID)
		if err != nil {
			return nil, err
		}
		var jobStandard, jobPremium int64
		if allowance := model.JobAllowance(trainingMode); allowance != nil {
			jobStandard = int64(allowance.StandardCards)
		}
		now := time.Now().UTC()
		for _, g := range grants {
			_, current := holds[g.ID]
			if g.GPUScope == model.TrainingGrant {
				if current || g.StateAt(now) == model.GrantActive {
					jobStandard = max(jobStandard, int64(g.MaxSpec.GPUStandard))
					jobPremium = max(jobPremium, int64(g.MaxSpec.GPUPremium))
				}
				continue
			}
			if g.GPUScope == "tier" {
				// R40 total tier grants do not raise the account quota.
				continue
			}
			if g.GPUScope == "tier_extra" {
				// Extra cards add only GPU headroom while the lease is active.
				// Expired grants leave running usage visible but add no new capacity.
				if g.StateAt(now) == model.GrantActive {
					u.Quota.GPUStandard += int64(g.MaxSpec.GPUStandard)
					u.Quota.GPUPremium += int64(g.MaxSpec.GPUPremium)
					u.Quota.GPUTotal += int64(g.MaxSpec.GPUStandard + g.MaxSpec.GPUPremium)
				}
				continue
			}
			if g.StateAt(now) == model.GrantActive || (current && grantTimeValid(g, now)) {
				u.Quota.CPUMillicores += g.MaxSpec.CPUMillicores
				u.Quota.MemoryBytes += g.MaxSpec.MemoryBytes
				u.Quota.GPUStandard += int64(g.MaxSpec.GPUStandard)
				u.Quota.GPUPremium += int64(g.MaxSpec.GPUPremium)
				u.Quota.GPUTotal += int64(g.MaxSpec.GPUStandard + g.MaxSpec.GPUPremium)
				u.Quota.ScratchBytes += g.MaxSpec.ScratchBytes
			}
		}
		// Kubernetes enforces the combined ceiling. Admission separately checks
		// the purpose of each grant; a training grant never raises workspace access.
		u.Quota.GPUStandard = max(u.Quota.GPUStandard, jobStandard)
		u.Quota.GPUPremium = max(u.Quota.GPUPremium, jobPremium)
		u.Quota.GPUTotal = u.Quota.GPUStandard + u.Quota.GPUPremium
		ws, err := s.runtimeWorkspaceViews(ctx, u.UserID)
		if err != nil {
			return nil, err
		}
		u.Workspaces = ws
		var ssd SSDProjection
		var found bool
		if err := s.pool.QueryRow(ctx, `SELECT s.space_id,s.owner_id,s.status,s.backend_ready,s.binding_ready,
			s.namespace,s.claim,s.pv_name,COALESCE(b.nfs_server,''),s.storage_path,
			s.uid,s.gid,s.project_id,s.desired_bytes,s.effective_bytes,s.revision
			FROM ssd_spaces s LEFT JOIN ssd_backends b USING (backend_id) WHERE s.owner_id=$1`, u.UserID).
			Scan(&ssd.SpaceID, &ssd.OwnerID, &ssd.Status, &ssd.BackendReady, &ssd.BindingReady, &ssd.Namespace,
				&ssd.Claim, &ssd.PV, &ssd.NFSServer, &ssd.NFSPath, &ssd.UID, &ssd.GID, &ssd.ProjectID,
				&ssd.DesiredBytes, &ssd.CapacityBytes, &ssd.Revision); err == nil {
			found = true
		}
		if found {
			u.SSD = &ssd
		}
		if exStorageID != nil && *exStorageID != "" {
			ex := &ExchangeProjection{StorageID: *exStorageID, Claim: derefString(exClaim), PosixUID: int(derefInt64(exPosix)), CapacityBytes: derefInt64(exCapacity), Generation: derefInt64(exGen), Phase: derefString(exPhase), PVCUID: derefString(exPVC), VolumeHandle: derefString(exHandle), FullAccountDisabled: exActive != nil && !*exActive}
			u.Exchange = ex
			if exRev != nil && *exRev > ds.Revision {
				ds.Revision = *exRev
			}
		}
		ds.Users = append(ds.Users, u)
		if u.Revision > ds.Revision {
			ds.Revision = u.Revision
		}
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	if ds.Users == nil {
		ds.Users = []DesiredStateUser{}
	}
	return ds, nil
}

// runtimeWorkspaceViews is the Runtime-only projection. It excludes a binding
// only when that binding's exact reservation is explicitly RELEASED/EXPIRED.
// RESERVED (even past expires_at) and COMMITTED remain visible so Runtime can
// observe/release them; missing reservation rows are not hidden.
func (s *PG) runtimeWorkspaceViews(ctx context.Context, id uuid.UUID) ([]WorkspaceView, error) {
	rows, err := s.pool.Query(ctx, `
		WITH latest AS (
			SELECT DISTINCT ON (workspace_id) workspace_id, pool_id, cpu_millicores,
			       memory_bytes, gpu_standard, gpu_premium, scratch_bytes, spec_revision,
			       build_id, reservation_id
			FROM workspace_bindings
			WHERE coder_user_id=$1
			ORDER BY workspace_id, spec_revision DESC
		)
		SELECT wb.workspace_id, wb.pool_id, wb.cpu_millicores,
		       wb.memory_bytes, wb.gpu_standard, wb.gpu_premium, wb.scratch_bytes, wb.spec_revision,
		       COALESCE(wb.build_id::text, ''), wb.reservation_id
		FROM latest wb
		LEFT JOIN reservations r ON r.id = wb.reservation_id
		WHERE r.id IS NULL OR r.state NOT IN ('RELEASED','EXPIRED')
		ORDER BY wb.workspace_id`, id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []WorkspaceView{}
	for rows.Next() {
		var w WorkspaceView
		if err := rows.Scan(&w.ID, &w.Pool, &w.Spec.CPUMillicores, &w.Spec.MemoryBytes,
			&w.Spec.GPUStandard, &w.Spec.GPUPremium, &w.Spec.ScratchBytes, &w.SpecRevision,
			&w.BuildID, &w.ReservationID); err != nil {
			return nil, err
		}
		w.State = "unknown"
		out = append(out, w)
	}
	return out, rows.Err()
}

func (s *PG) workspaceViews(ctx context.Context, id uuid.UUID) ([]WorkspaceView, error) {
	rows, err := s.pool.Query(ctx, `
		SELECT DISTINCT ON (workspace_id) workspace_id, pool_id, cpu_millicores, memory_bytes,
		       gpu_standard, gpu_premium, scratch_bytes, spec_revision,
		       COALESCE(build_id::text, ''), reservation_id
		FROM workspace_bindings WHERE coder_user_id=$1
		ORDER BY workspace_id, spec_revision DESC`, id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []WorkspaceView
	for rows.Next() {
		var w WorkspaceView
		if err := rows.Scan(&w.ID, &w.Pool, &w.Spec.CPUMillicores, &w.Spec.MemoryBytes,
			&w.Spec.GPUStandard, &w.Spec.GPUPremium, &w.Spec.ScratchBytes, &w.SpecRevision,
			&w.BuildID, &w.ReservationID); err != nil {
			return nil, err
		}
		w.State = "unknown"
		out = append(out, w)
	}
	if out == nil {
		out = []WorkspaceView{}
	}
	return out, rows.Err()
}

// RegisterBindingRevision appends a spec revision for a workspace after
// checking that the reservation, owner and spec all agree. A new build may
// legitimately change the spec; it never overwrites history.
func (s *PG) RegisterBindingRevision(ctx context.Context, b model.WorkspaceBinding) (*model.WorkspaceBinding, error) {
	want := model.NamespaceFor(b.CoderUserID)
	if b.Namespace != want {
		return nil, model.NewError(model.CodeAccessDenied,
			"the namespace does not match the server derivation").
			WithDetail("reason", "namespace_mismatch").WithDetail("expected", want)
	}
	if b.OwnerLabel != "" && b.OwnerLabel != model.OwnerLabel(b.CoderUserID) {
		return nil, model.NewError(model.CodeAccessDenied, "the owner label does not match the subject").
			WithDetail("reason", "owner_label_mismatch")
	}
	if b.HomeClaim != "" && b.HomeClaim != model.HomeClaim(b.CoderUserID) {
		return nil, model.NewError(model.CodeAccessDenied, "the home claim does not match the subject").
			WithDetail("reason", "home_claim_mismatch")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)

	// Replaying the same build must be idempotent, not append a revision.
	if b.BuildID != nil {
		var prev model.WorkspaceBinding
		err := tx.QueryRow(ctx, `SELECT workspace_id, coder_user_id, template_id, template_version_id,
			namespace, pool_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium, gpu_type_id, scratch_bytes,
			reservation_id, build_id, registered_at, spec_revision
			FROM workspace_bindings WHERE workspace_id=$1 AND build_id=$2`, b.WorkspaceID, *b.BuildID).
			Scan(&prev.WorkspaceID, &prev.CoderUserID, &prev.TemplateID, &prev.TemplateVersionID,
				&prev.Namespace, &prev.Pool, &prev.Spec.CPUMillicores, &prev.Spec.MemoryBytes,
				&prev.Spec.GPUStandard, &prev.Spec.GPUPremium, &prev.Spec.GPUTypeID, &prev.Spec.ScratchBytes,
				&prev.ReservationID, &prev.BuildID, &prev.RegisteredAt, &prev.SpecRevision)
		if err == nil {
			if prev.Spec != b.Spec || prev.CoderUserID != b.CoderUserID {
				return nil, model.NewError(model.CodeConflict,
					"the same build was registered with a different owner or spec").
					WithDetail("reason", "binding_replay_conflict")
			}
			if err := tx.Commit(ctx); err != nil {
				return nil, err
			}
			return &prev, nil
		}
		if !errors.Is(err, pgx.ErrNoRows) {
			return nil, err
		}
	}

	r, err := getReservationTx(ctx, tx, b.ReservationID)
	if errors.Is(err, ErrNotFound) {
		return nil, model.NewError(model.CodeValidationFailed, "the reservation does not exist")
	}
	if err != nil {
		return nil, err
	}
	if r.WorkspaceID != b.WorkspaceID || r.SubjectID != b.CoderUserID {
		return nil, model.NewError(model.CodeAccessDenied,
			"the reservation does not belong to this workspace and subject").
			WithDetail("reason", "reservation_mismatch")
	}
	if !b.Spec.Fits(r.Spec) && !(b.Spec == r.Spec) {
		return nil, model.NewError(model.CodeValidationFailed,
			"the binding spec does not match the reservation").
			WithDetail("reason", "spec_mismatch")
	}

	next := b.SpecRevision
	if next <= 0 {
		if err := tx.QueryRow(ctx, `SELECT COALESCE(MAX(spec_revision),0)+1 FROM workspace_bindings
			WHERE workspace_id=$1`, b.WorkspaceID).Scan(&next); err != nil {
			return nil, err
		}
	}
	selector := b.GPUNodeSelector
	if selector == nil {
		selector = map[string]string{}
	}
	if _, err := tx.Exec(ctx, `INSERT INTO workspace_bindings (workspace_id, workspace_name,
		coder_user_id, template_id, template_version_id, namespace, pool_id, cpu_millicores,
		memory_bytes, gpu_standard, gpu_premium, gpu_type_id, scratch_bytes, reservation_id, build_id,
		registered_at, spec_revision, owner_label, home_claim, gpu_node_selector, gpu_visible_memory_bytes, gpu_nominal_memory_bytes, gpu_whole_card, gpu_mixed_card_node)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21,$22,$23,$24)`,
		b.WorkspaceID, b.WorkspaceName, b.CoderUserID, b.TemplateID, b.TemplateVersionID,
		b.Namespace, b.Pool, b.Spec.CPUMillicores, b.Spec.MemoryBytes, b.Spec.GPUStandard,
		b.Spec.GPUPremium, b.Spec.GPUTypeID, b.Spec.ScratchBytes, b.ReservationID, b.BuildID, b.RegisteredAt,
		next, model.OwnerLabel(b.CoderUserID), model.HomeClaim(b.CoderUserID), selector, b.GPUVisibleMemoryBytes, b.GPUNominalMemoryBytes, b.GPUWholeCard, b.GPUMixedCardNode); err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "binding.register", ActorID: uuid.Nil, SubjectID: &b.CoderUserID,
		ResourceType: "workspace_binding", ResourceID: b.WorkspaceID.String(), Decision: "info",
		NewState:    map[string]any{"namespace": b.Namespace, "spec": b.Spec, "spec_revision": next},
		WorkspaceID: &b.WorkspaceID, OccurredAt: b.RegisteredAt,
	}); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	b.SpecRevision = next
	b.Namespace = want
	return &b, nil
}

func maxInt(a, b int) int {
	if a > b {
		return a
	}
	return b
}

func intOrZero(v *int) int64 {
	if v == nil {
		return 0
	}
	return int64(*v)
}

func derefString(v *string) string {
	if v == nil {
		return ""
	}
	return *v
}
func derefInt64(v *int64) int64 {
	if v == nil {
		return 0
	}
	return *v
}
