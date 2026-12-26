// Package policy implements Runtime's clients for the internal Policy API.
// The runtime and storage roles use separate credentials. See
// contracts/lab-platform.v1.1.openapi.yaml for the shared envelope.
package policy

import (
	"context"
	"fmt"
	"net/http"
	"strconv"
	"time"

	"lab.example.org/lab-runtime/internal/exchangevolume/binding"
)

// APIVersion and Kind are the frozen envelope values.
const (
	APIVersion = "lab.internal/v1"
	KindWant   = "DesiredState"
)

// QuotaProjection is the hard ceiling projected into one user namespace. Every
// field is mandatory: 0 means "none of this resource", never "unlimited".
type QuotaProjection struct {
	CPUMillicores        int64 `json:"cpu_millicores"`
	MemoryBytes          int64 `json:"memory_bytes"`
	GPUTotal             int   `json:"gpu_total"`
	GPUStandard          int   `json:"gpu_standard"`
	GPUPremium           int   `json:"gpu_premium"`
	Pods                 int   `json:"pods"`
	EphemeralStorageByte int64 `json:"ephemeral_storage_bytes"`
	// HomeStorageBytes is the storage budget for the single Home claim. Omitting
	// this field silently dropped the producer's quota.home_storage_bytes.
	HomeStorageBytes int64 `json:"home_storage_bytes"`
}

// HomeProjection is the trusted home claim and its readiness.
type HomeProjection struct {
	Namespace       string `json:"namespace,omitempty"`
	Claim           string `json:"claim"`
	Volume          string `json:"volume"`
	Ready           bool   `json:"ready"`
	HardLimitBytes  *int64 `json:"hard_limit_bytes"`
	UsedBytes       *int64 `json:"used_bytes"`
	Enforce         string `json:"enforce"`
	BackendKind     string `json:"backend_kind,omitempty"`
	StorageClass    string `json:"storage_class,omitempty"`
	CSIDriver       string `json:"csi_driver,omitempty"`
	RequestedBytes  *int64 `json:"requested_bytes,omitempty"`
	UID             *int64 `json:"uid,omitempty"`
	GID             *int64 `json:"gid,omitempty"`
	Initialized     bool   `json:"initialized,omitempty"`
	BackupEnabled   bool   `json:"backup_enabled,omitempty"`
	BackupFrequency string `json:"backup_frequency,omitempty"`
}

// ExchangeProjection is the optional per-user Longhorn experiment-exchange
// allocation. Absence means the legacy protocol and no exchange entitlement.
type ExchangeProjection = binding.Exchange

// ScratchProjection is disabled until the supply chain is verified.
type ScratchProjection struct {
	Enabled      bool   `json:"enabled"`
	StorageClass string `json:"storage_class"`
	MaxGiB       int    `json:"max_gib"`
}

// WorkspaceProjection is one workspace the backend knows about.
type WorkspaceProjection struct {
	ID            string `json:"id"`
	State         string `json:"state"`
	SpecRevision  int64  `json:"spec_revision"`
	BuildID       string `json:"build_id,omitempty"`
	ReservationID string `json:"reservation_id,omitempty"`
	Pool          string `json:"pool"`
	CPUMillicores int64  `json:"cpu_millicores"`
	MemoryBytes   int64  `json:"memory_bytes"`
	GPUStandard   int    `json:"gpu_standard"`
	GPUPremium    int    `json:"gpu_premium"`
}

// SSDProjection is the trusted per-owner SSD space in the desired state. Absence
// means the owner has no SSD.
type SSDProjection struct {
	SpaceID      string `json:"space_id,omitempty"`
	OwnerID      string `json:"owner_id,omitempty"`
	Status       string `json:"status,omitempty"`
	BackendReady bool   `json:"backend_ready,omitempty"`
	BindingReady bool   `json:"binding_ready,omitempty"`
	Namespace    string `json:"namespace,omitempty"`
	Claim        string `json:"claim,omitempty"`
	PV           string `json:"pv,omitempty"`
	NFSServer    string `json:"nfs_server,omitempty"`
	NFSPath      string `json:"nfs_path,omitempty"`
	UID          *int64 `json:"uid,omitempty"`
	GID          *int64 `json:"gid,omitempty"`
	ProjectID    *int   `json:"project_id,omitempty"`
	DesiredBytes *int64 `json:"desired_bytes,omitempty"`
	Capacity     *int64 `json:"effective_bytes,omitempty"`
	Revision     int64  `json:"revision,omitempty"`
}

// User is one account in the bulk snapshot.
type User struct {
	NamespaceReady     bool                  `json:"namespace_ready,omitempty"`
	ManagedStudent     bool                  `json:"managed_student,omitempty"`
	ManagedTraining    bool                  `json:"managed_training,omitempty"`
	ProjectViewID      string                `json:"project_view_id,omitempty"`
	CloudMode          string                `json:"student_cloud,omitempty"`
	UserID             string                `json:"user_id"`
	Username           string                `json:"username"`
	Status             string                `json:"status"`
	Tier               string                `json:"tier"`
	Namespace          string                `json:"namespace"`
	OwnerLabel         string                `json:"owner_label"`
	Quota              QuotaProjection       `json:"quota"`
	Home               HomeProjection        `json:"home"`
	Scratch            ScratchProjection     `json:"scratch"`
	SSD                *SSDProjection        `json:"ssd,omitempty"`
	Exchange           *ExchangeProjection   `json:"exchange,omitempty"`
	Workspaces         []WorkspaceProjection `json:"workspaces"`
	Revision           int64                 `json:"revision"`
	PublicVolumeClaims []string              `json:"public_volume_claims,omitempty"`
}

// DesiredState is the whole snapshot.
type DesiredState struct {
	APIVersion  string    `json:"api_version"`
	Kind        string    `json:"kind"`
	Version     int       `json:"version"`
	GeneratedAt time.Time `json:"generated_at"`
	Revision    int64     `json:"revision"`
	Provisioner struct {
		Namespace      string `json:"namespace"`
		ServiceAccount string `json:"service_account"`
	} `json:"provisioner"`
	Coder struct {
		Namespace   string `json:"namespace"`
		ServicePort int    `json:"service_port"`
	} `json:"coder"`
	Users []User `json:"users"`
}

// DesiredState fetches the bulk snapshot.
func (c *Client) DesiredState(ctx context.Context, revisionAfter int64) (DesiredState, error) {
	path := "/internal/v1/runtime/desired-state"
	if revisionAfter > 0 {
		path += "?revision_after=" + strconv.FormatInt(revisionAfter, 10)
	}
	state := DesiredState{}
	status, err := c.do(ctx, http.MethodGet, path, nil, &state)
	if err != nil {
		if status == http.StatusNotModified {
			return state, ErrNotModified
		}
		return DesiredState{}, err
	}
	// All consumers, including backups and account retirement, must see
	// the same complete roster as the namespace controller.
	if err := state.Validate(); err != nil {
		return DesiredState{}, fmt.Errorf("invalid desired state: %w", err)
	}
	return state, nil
}

// Ready checks the same snapshot that reconciliation will consume.
func (c *Client) Ready(ctx context.Context) error {
	_, err := c.DesiredState(ctx, 0)
	return err
}
