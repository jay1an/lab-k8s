package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// HomeProjection describes the user volume and backup policy.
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

// DesiredState is the batch snapshot projected by Runtime.
type DesiredState struct {
	Revision int64              `json:"revision"`
	Users    []DesiredStateUser `json:"users"`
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
