package store

import (
	"time"

	"github.com/google/uuid"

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
	// HomeStorageBytes is the PVC request projected by Runtime. It is at least the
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
