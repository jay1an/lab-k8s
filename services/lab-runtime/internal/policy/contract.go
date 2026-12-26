// Package policy is the W3 client for W2's frozen v1.1 internal API.
//
// Contract: contracts/FREEZE-v1.1.md and contracts/lab-platform.v1.1.openapi.yaml.
// The internal listener is separate from the public one and authenticates with a
// role bearer token ("runtime"). There is no HMAC, no single-user snapshot and
// no user-supplied account list: the runtime pulls one bulk desired state.
package policy

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"time"

	"lab.example.org/lab-runtime/internal/id"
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
type ExchangeProjection struct {
	StorageID     string `json:"storage_id"`
	Claim         string `json:"claim"`
	PosixUID      int64  `json:"posix_uid"`
	CapacityBytes int64  `json:"capacity_bytes"`
	Generation    int64  `json:"generation"`
	Phase         string `json:"phase"`
	PVCUID        string `json:"pvc_uid"`
	VolumeHandle  string `json:"volume_handle"`
	// FullAccountDisabled is an explicit identity fact; absent/legacy remains
	// false and must never be inferred from phase or group membership.
	FullAccountDisabled bool `json:"full_account_disabled,omitempty"`
}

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

// NamespaceStatus is one row of the NamespaceReady report.
type NamespaceStatus struct {
	UserID    string `json:"user_id"`
	Namespace string `json:"namespace"`
	Tier      string `json:"tier,omitempty"`
	Suspended bool   `json:"suspended,omitempty"`
	Ready     bool   `json:"ready"`
	Applied   int    `json:"applied"`
	Revision  int64  `json:"revision,omitempty"`
	Message   string `json:"message,omitempty"`
}

// ReportAck is the answer to a namespace report.
type ReportAck struct {
	Accepted int   `json:"accepted"`
	Rejected int   `json:"rejected"`
	Revision int64 `json:"revision"`
}

// Observation is one real Kubernetes object, reported as evidence.
//
// Round four requires the full trusted identity on every observation, plus a
// scan id per successful listing. A missing object keeps the name and UID it had
// when it was last seen: the server must be able to tell "this exact instance
// disappeared" from "I never saw one".
type Observation struct {
	WorkspaceID   string    `json:"workspace_id"`
	CoderUserID   string    `json:"coder_user_id"`
	Namespace     string    `json:"namespace"`
	BuildID       string    `json:"build_id"`
	ReservationID string    `json:"reservation_id"`
	SpecRevision  int64     `json:"spec_revision"`
	Kind          string    `json:"kind"`
	Name          string    `json:"name"`
	UID           string    `json:"uid"`
	State         string    `json:"state"`
	CPU           int64     `json:"cpu_millicores,omitempty"`
	Memory        int64     `json:"memory_bytes,omitempty"`
	GPUStandard   int       `json:"gpu_standard,omitempty"`
	GPUPremium    int       `json:"gpu_premium,omitempty"`
	ObservedAt    time.Time `json:"observed_at"`
	Source        string    `json:"source"`
	ScanID        string    `json:"scan_id"`
	ListComplete  bool      `json:"list_complete"`
}

// ObservationAck returns the drifts W2 derived.
type ObservationAck struct {
	Accepted int     `json:"accepted"`
	Drifts   []Drift `json:"drifts"`
	Rejected []struct {
		WorkspaceID string `json:"workspace_id"`
		Reason      string `json:"reason"`
	} `json:"rejected"`
}

// Drift is one ledger/object mismatch.
type Drift struct {
	WorkspaceID string `json:"workspace_id"`
	Kind        string `json:"kind"`
	Detail      string `json:"detail,omitempty"`
}

// Client calls the internal listener with the runtime bearer token.
type Client struct {
	BaseURL string
	Token   string
	HTTP    *http.Client
}

// New builds a runtime client.
func New(baseURL, token string) *Client {
	return &Client{
		BaseURL: strings.TrimSuffix(baseURL, "/"),
		Token:   token,
		HTTP:    &http.Client{Timeout: 15 * time.Second},
	}
}

// Error is a non-2xx response.
type Error struct {
	Status int
	Body   string
}

func (e *Error) Error() string {
	body := e.Body
	if len(body) > 300 {
		body = body[:300]
	}
	return fmt.Sprintf("policy service returned %d: %s", e.Status, body)
}

// NotFound reports a 404.
func (e *Error) NotFound() bool { return e.Status == http.StatusNotFound }

// ErrNotModified means the caller already has the newest revision.
var ErrNotModified = fmt.Errorf("desired state is not newer than the applied revision")

func (c *Client) do(ctx context.Context, method, path string, body []byte, out any) (int, error) {
	u, err := url.Parse(c.BaseURL)
	if err != nil {
		return 0, fmt.Errorf("parse policy url: %w", err)
	}
	full := strings.TrimSuffix(u.Path, "/") + path
	if base, query, ok := strings.Cut(full, "?"); ok {
		u.Path, u.RawQuery = base, query
	} else {
		u.Path = full
	}
	var reader io.Reader
	if body != nil {
		reader = strings.NewReader(string(body))
	}
	req, err := http.NewRequestWithContext(ctx, method, u.String(), reader)
	if err != nil {
		return 0, err
	}
	req.Header.Set("Accept", "application/json")
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	if c.Token != "" {
		req.Header.Set("Authorization", "Bearer "+c.Token)
	}
	resp, err := c.HTTP.Do(req)
	if err != nil {
		return 0, fmt.Errorf("call policy %s %s: %w", method, path, err)
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(resp.Body, 8<<20))
	if err != nil {
		return resp.StatusCode, fmt.Errorf("read policy response: %w", err)
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return resp.StatusCode, &Error{Status: resp.StatusCode, Body: strings.TrimSpace(string(raw))}
	}
	if out != nil && len(raw) > 0 {
		if err := json.Unmarshal(raw, out); err != nil {
			return resp.StatusCode, fmt.Errorf("decode policy response: %w", err)
		}
	}
	return resp.StatusCode, nil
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
		return state, err
	}
	return state, nil
}

// ReportNamespaces reports NamespaceReady. W2 answers 202.
func (c *Client) ReportNamespaces(ctx context.Context, statuses []NamespaceStatus) (ReportAck, error) {
	ack := ReportAck{}
	body, err := json.Marshal(map[string]any{
		"api_version": APIVersion,
		"kind":        "NamespaceStatusReport",
		"reported_at": time.Now().UTC(),
		"statuses":    statuses,
	})
	if err != nil {
		return ack, err
	}
	_, err = c.do(ctx, http.MethodPost, "/internal/v1/runtime/namespaces", body, &ack)
	return ack, err
}

// ReportObservations uploads real object evidence. W2 never bills from it.
func (c *Client) ReportObservations(ctx context.Context, observations []Observation) (ObservationAck, error) {
	ack := ObservationAck{}
	body, err := json.Marshal(map[string]any{
		"api_version":  APIVersion,
		"kind":         "ObservationReport",
		"observations": observations,
	})
	if err != nil {
		return ack, err
	}
	_, err = c.do(ctx, http.MethodPost, "/internal/v1/runtime/observations", body, &ack)
	return ack, err
}

// ActivePodsRequest identifies one exact reservation generation. Every field
// is required by the internal active-pods read contract.
type ActivePodsRequest struct {
	WorkspaceID   string
	OwnerID       string
	Namespace     string
	BuildID       string
	ReservationID string
	SpecRevision  int64
}

type ActivePod struct {
	Name         string    `json:"name"`
	UID          string    `json:"uid"`
	State        string    `json:"state"`
	ObservedAt   time.Time `json:"observed_at"`
	ScanID       string    `json:"scan_id"`
	ListComplete bool      `json:"list_complete"`
}

type ActivePods struct {
	WorkspaceID      string      `json:"workspace_id"`
	BuildID          string      `json:"build_id"`
	ReservationID    string      `json:"reservation_id"`
	SpecRevision     int64       `json:"spec_revision"`
	Namespace        string      `json:"namespace"`
	ReservationState string      `json:"reservation_state"`
	Pods             []ActivePod `json:"pods"`
	PodUIDs          []string    `json:"pod_uids"`
}

// ReleasedRequest names one exact instance, never "the latest live one".
type ReleasedRequest struct {
	WorkspaceID   string    `json:"workspace_id"`
	CoderUserID   string    `json:"coder_user_id"`
	Namespace     string    `json:"namespace"`
	BuildID       string    `json:"build_id"`
	ReservationID string    `json:"reservation_id"`
	SpecRevision  int64     `json:"spec_revision"`
	ObjectUID     string    `json:"object_uid"`
	Reason        string    `json:"reason"`
	ObservedAt    time.Time `json:"observed_at"`
	ScanID        string    `json:"scan_id"`
}

// NeverCreatedReleaseRequest is the R15 contract for a reservation that never
// produced any trusted Pod observation. All three lists must be complete and
// empty; the Policy server independently verifies the official build state.
type NeverCreatedReleaseRequest struct {
	WorkspaceID         string    `json:"workspace_id"`
	CoderUserID         string    `json:"coder_user_id"`
	Namespace           string    `json:"namespace"`
	BuildID             string    `json:"build_id"`
	ReservationID       string    `json:"reservation_id"`
	SpecRevision        int64     `json:"spec_revision"`
	ScanID              string    `json:"scan_id"`
	ListComplete        bool      `json:"list_complete"`
	Pods                []string  `json:"pods"`
	Controllers         []string  `json:"controllers"`
	Jobs                []string  `json:"jobs"`
	ObservedAt          time.Time `json:"observed_at"`
	Reason              string    `json:"reason,omitempty"`
	WorkspaceTerminated bool      `json:"workspace_terminated,omitempty"`
}

// ReleaseNeverCreated calls the R15 endpoint. Non-2xx responses come back as
// *Error so the controller can keep its evidence and retry.
func (c *Client) ReleaseNeverCreated(ctx context.Context, workspaceID string, req NeverCreatedReleaseRequest) (bool, error) {
	body, err := json.Marshal(req)
	if err != nil {
		return false, err
	}
	out := struct {
		Released bool `json:"released"`
	}{}
	_, err = c.do(ctx, http.MethodPost,
		"/internal/v1/workspaces/"+url.PathEscape(workspaceID)+"/released-never-created", body, &out)
	if err != nil {
		return false, err
	}
	return out.Released, nil
}

// ReportSSDBinding reports the observed PV/PVC binding for one SSD space. The
// server verifies the revision and only then combines it with backend_ready.
type SSDBindingEvidence struct {
	SpaceID           string `json:"space_id,omitempty"`
	PV                string `json:"pv,omitempty"`
	Claim             string `json:"claim,omitempty"`
	PVUID             string `json:"pv_uid,omitempty"`
	PVCUID            string `json:"pvc_uid,omitempty"`
	ClaimRefName      string `json:"claim_ref_name,omitempty"`
	ClaimRefNamespace string `json:"claim_ref_namespace,omitempty"`
	ClaimRefUID       string `json:"claim_ref_uid,omitempty"`
	Server            string `json:"server,omitempty"`
	Share             string `json:"share,omitempty"`
	CapacityBytes     int64  `json:"capacity_bytes,omitempty"`
	Bound             bool   `json:"bound,omitempty"`
}

func (c *Client) ReportSSDBinding(ctx context.Context, spaceID, ownerID string, revision int64, ready bool, evidence SSDBindingEvidence) error {
	body, err := json.Marshal(map[string]any{
		"owner_id": ownerID, "revision": revision, "ready": ready, "evidence": evidence,
	})
	if err != nil {
		return err
	}
	_, err = c.do(ctx, http.MethodPost,
		"/internal/v1/runtime/ssd/spaces/"+url.PathEscape(spaceID)+"/binding-status", body, nil)
	return err
}

// HomeTask is one Longhorn Home provision/resize task from the storage queue.
type HomeTask struct {
	TaskID      string     `json:"task_id"`
	CoderUserID string     `json:"coder_user_id"`
	Username    string     `json:"username"`
	Namespace   string     `json:"namespace"`
	QuotaBytes  int64      `json:"quota_bytes"`
	Operation   string     `json:"operation"`
	Attempt     int        `json:"attempt"`
	LeaseID     string     `json:"lease_id"`
	WorkerID    string     `json:"worker_id"`
	LeasedUntil *time.Time `json:"leased_until"`
}

// LonghornHomeEvidence is the observed CSI/PVC result reported to Policy.
type LonghornHomeEvidence struct {
	StorageClass  string `json:"storage_class"`
	CSIDriver     string `json:"csi_driver"`
	PVCUID        string `json:"pvc_uid"`
	PVName        string `json:"pv_name"`
	AccessMode    string `json:"access_mode"`
	Bound         bool   `json:"bound"`
	CapacityBytes int64  `json:"capacity_bytes"`
	Filesystem    string `json:"filesystem"`
}

// HomeTaskReport is the fenced READY/FAILED report for a Home task.
type HomeTaskReport struct {
	TaskID         string                `json:"task_id"`
	CoderUserID    string                `json:"coder_user_id"`
	Namespace      string                `json:"namespace"`
	Attempt        int                   `json:"attempt"`
	LeaseID        string                `json:"lease_id"`
	WorkerID       string                `json:"worker_id"`
	LeasedUntil    *time.Time            `json:"leased_until,omitempty"`
	Status         string                `json:"status"`
	Claim          string                `json:"claim"`
	Volume         string                `json:"volume"`
	UID            *int64                `json:"uid"`
	GID            *int64                `json:"gid"`
	ProjectID      *int64                `json:"project_id"`
	HardLimitBytes *int64                `json:"hard_limit_bytes"`
	UsedBytes      *int64                `json:"used_bytes"`
	Enforce        string                `json:"enforce"`
	NamespaceReady *bool                 `json:"namespace_ready"`
	HomeReady      *bool                 `json:"home_ready"`
	BackendKind    string                `json:"backend_kind"`
	Longhorn       *LonghornHomeEvidence `json:"longhorn,omitempty"`
	ErrorCode      string                `json:"error_code,omitempty"`
	ErrorMessage   string                `json:"error_message,omitempty"`
	Retryable      bool                  `json:"retryable,omitempty"`
}

// ClaimHomeTask claims one longhorn storage task. A nil task means none queued.
func (c *Client) ClaimHomeTask(ctx context.Context, workerID string) (*HomeTask, error) {
	body, err := json.Marshal(map[string]any{"worker_id": workerID, "backend_kind": "longhorn"})
	if err != nil {
		return nil, err
	}
	out := struct {
		Task *HomeTask `json:"task"`
	}{}
	if _, err := c.do(ctx, http.MethodPost, "/internal/v1/storage/tasks/claim", body, &out); err != nil {
		return nil, err
	}
	return out.Task, nil
}

// ReportHomeTask sends the fenced READY/FAILED result.
func (c *Client) ReportHomeTask(ctx context.Context, report HomeTaskReport) error {
	body, err := json.Marshal(report)
	if err != nil {
		return err
	}
	_, err = c.do(ctx, http.MethodPost,
		"/internal/v1/storage/tasks/"+url.PathEscape(report.TaskID)+"/report", body, nil)
	return err
}

// HomeBackupTask is one manual/standard Longhorn Home backup job.
type HomeBackupTask struct {
	BackupID         string     `json:"backup_id"`
	OwnerID          string     `json:"owner_id"`
	Claim            string     `json:"claim"`
	Volume           string     `json:"volume"`
	Attempt          int        `json:"attempt"`
	LeaseID          string     `json:"lease_id"`
	WorkerID         string     `json:"worker_id"`
	LeasedUntil      *time.Time `json:"leased_until"`
	Status           string     `json:"status,omitempty"`
	Trigger          string     `json:"trigger,omitempty"`
	Generation       string     `json:"generation,omitempty"`
	ConsistencyMode  string     `json:"consistency_mode,omitempty"`
	SourceSnapshotAt *time.Time `json:"source_snapshot_at,omitempty"`
	CompletedAt      *time.Time `json:"completed_at,omitempty"`
}

// ClaimHomeBackupTask claims one backup task from the storage queue.
func (c *Client) ClaimHomeBackupTask(ctx context.Context, workerID string) (*HomeBackupTask, error) {
	body, err := json.Marshal(map[string]any{"worker_id": workerID, "backend_kind": "longhorn"})
	if err != nil {
		return nil, err
	}
	out := struct {
		Task *HomeBackupTask `json:"task"`
	}{}
	if _, err := c.do(ctx, http.MethodPost, "/internal/v1/storage/home/backups/claim", body, &out); err != nil {
		return nil, err
	}
	return out.Task, nil
}

// ReportHomeBackup reports a published/standard Longhorn backup result.
func (c *Client) ReportHomeBackup(ctx context.Context, backupID string, body map[string]any) error {
	raw, err := json.Marshal(body)
	if err != nil {
		return err
	}
	_, err = c.do(ctx, http.MethodPost,
		"/internal/v1/storage/home/backups/"+url.PathEscape(backupID)+"/report", raw, nil)
	return err
}

// InitHomeTask records the observed Home initialization evidence under the
// Home task lease. It never sets initialized without a real pvc_uid/uid/gid.
func (c *Client) InitHomeTask(ctx context.Context, taskID string, body map[string]any) error {
	raw, err := json.Marshal(body)
	if err != nil {
		return err
	}
	_, err = c.do(ctx, http.MethodPost,
		"/internal/v1/storage/tasks/"+url.PathEscape(taskID)+"/init", raw, nil)
	return err
}

// ActivePods reads the server's authoritative active Pod identities for one
// exact reservation generation. A 404/error is not evidence that a cached Pod
// disappeared; callers must retain capacity and retry.
func (c *Client) ActivePods(ctx context.Context, req ActivePodsRequest) (ActivePods, error) {
	q := url.Values{}
	q.Set("owner_id", req.OwnerID)
	q.Set("namespace", req.Namespace)
	q.Set("build_id", req.BuildID)
	q.Set("reservation_id", req.ReservationID)
	q.Set("spec_revision", strconv.FormatInt(req.SpecRevision, 10))
	path := "/internal/v1/workspaces/" + url.PathEscape(req.WorkspaceID) + "/active-pods?" + q.Encode()
	out := ActivePods{}
	if _, err := c.do(ctx, http.MethodGet, path, nil, &out); err != nil {
		return ActivePods{}, err
	}
	return out, nil
}

// ReleaseWorkspace reports that one exact workspace instance disappeared.
func (c *Client) ReleaseWorkspace(ctx context.Context, req ReleasedRequest) (bool, error) {
	if req.Reason == "" {
		req.Reason = "reclaimed"
	}
	body, err := json.Marshal(req)
	if err != nil {
		return false, err
	}
	out := struct {
		Released bool `json:"released"`
	}{}
	_, err = c.do(ctx, http.MethodPost,
		"/internal/v1/workspaces/"+url.PathEscape(req.WorkspaceID)+"/released", body, &out)
	return out.Released, err
}

// Ready probes the internal listener with the cheapest signed request.
func (c *Client) Ready(ctx context.Context) error {
	_, err := c.DesiredState(ctx, 0)
	return err
}

// Validate checks the envelope before anything is projected. A snapshot that
// does not match the frozen shape is a hard error, not a partial update.
func (s DesiredState) Validate() error {
	if s.APIVersion != APIVersion || s.Kind != KindWant {
		return fmt.Errorf("unexpected desired state envelope %s/%s", s.APIVersion, s.Kind)
	}
	if s.Version != 1 {
		return fmt.Errorf("unsupported desired state version %d", s.Version)
	}
	if s.Revision <= 0 {
		return fmt.Errorf("desired state revision must be positive, got %d", s.Revision)
	}
	if s.Provisioner.Namespace == "" || s.Provisioner.ServiceAccount == "" {
		return fmt.Errorf("desired state must name the provisioner identity")
	}
	if s.Coder.Namespace == "" || s.Coder.ServicePort <= 0 {
		return fmt.Errorf("desired state must name the coder service")
	}
	seen := map[string]bool{}
	seenExchangeStorage := map[string]bool{}
	seenExchangeClaims := map[string]bool{}
	for i, user := range s.Users {
		if err := user.Validate(); err != nil {
			return fmt.Errorf("users[%d]: %w", i, err)
		}
		if seen[user.UserID] {
			return fmt.Errorf("duplicate user %s", user.UserID)
		}
		if user.Exchange != nil {
			if seenExchangeStorage[user.Exchange.StorageID] {
				return fmt.Errorf("duplicate exchange storage_id %s", user.Exchange.StorageID)
			}
			if seenExchangeClaims[user.Exchange.Claim] {
				return fmt.Errorf("duplicate exchange claim %s", user.Exchange.Claim)
			}
			seenExchangeStorage[user.Exchange.StorageID] = true
			seenExchangeClaims[user.Exchange.Claim] = true
		}
		if view := user.ProjectViewID; view != "" {
			if seenExchangeStorage[view] {
				return fmt.Errorf("reused DAV binding %s", view)
			}
			seenExchangeStorage[view] = true
		}
		seen[user.UserID] = true
	}
	return nil
}

// Validate checks one projected user.
func (u User) Validate() error {
	if u.UserID == "" || u.Namespace == "" {
		return fmt.Errorf("user id and namespace are required")
	}
	if expected := NamespaceFor(u.UserID); u.Namespace != expected {
		return fmt.Errorf("namespace %q does not match the frozen derivation %q", u.Namespace, expected)
	}
	if u.CloudMode != "" && (!u.ManagedStudent || u.Exchange == nil ||
		(u.CloudMode != "none" && u.CloudMode != "exchange" && u.CloudMode != "projects")) {
		return fmt.Errorf("invalid student Cloud observation")
	}
	if view := u.ProjectViewID; view != "" {
		volume, bound := strings.CutPrefix(u.Home.Volume, "pvc-")
		if !u.ManagedStudent || u.Status != "active" || !u.Home.Ready || !bound || !id.Valid(volume) ||
			(u.Exchange != nil && (u.Exchange.Phase != "revoked" || u.Exchange.StorageID == view ||
				u.Exchange.VolumeHandle == u.Home.Volume)) || (u.CloudMode != "" && u.CloudMode != "none") ||
			!validDAVID(view) {
			return fmt.Errorf("project views require an independent, active Home binding")
		}
	}
	if u.ManagedTraining && (!u.ManagedStudent || u.Status != "active" || !u.Home.Ready) {
		return fmt.Errorf("training entitlement requires a ready enrolled account")
	}
	if u.ManagedStudent {
		h := u.Home
		if !id.Valid(u.UserID) || h.Namespace != u.Namespace || h.Claim != HomeClaimFor(u.UserID) ||
			h.BackendKind != "longhorn" || h.StorageClass != "lab-home-longhorn" || h.CSIDriver != "driver.longhorn.io" ||
			h.UID == nil || h.GID == nil || *h.UID < 200000 || *h.UID > 999999 || *h.GID != *h.UID ||
			h.RequestedBytes == nil || *h.RequestedBytes <= 0 || u.Quota.HomeStorageBytes < *h.RequestedBytes ||
			(h.Ready && (!h.Initialized || h.Volume == "")) {
			return fmt.Errorf("managed student is missing the registered Home binding")
		}
	}
	if u.SSD != nil {
		if u.SSD.OwnerID != "" && u.SSD.OwnerID != u.UserID {
			return fmt.Errorf("ssd owner %q does not match the user", u.SSD.OwnerID)
		}
		if u.SSD.Namespace != "" && u.SSD.Namespace != u.Namespace {
			return fmt.Errorf("ssd namespace %q does not match the user namespace", u.SSD.Namespace)
		}
		switch u.SSD.Status {
		case "READY":
			if u.SSD.Claim == "" || u.SSD.UID == nil || u.SSD.GID == nil || *u.SSD.UID <= 0 || *u.SSD.GID <= 0 {
				return fmt.Errorf("ready ssd space must carry claim and registered uid/gid")
			}
		case "", "PENDING", "PROVISIONING", "FAILED", "UNAVAILABLE", "NOT_CONFIGURED":
		default:
			return fmt.Errorf("unknown ssd status %q", u.SSD.Status)
		}
	}
	q := u.Quota
	for name, value := range map[string]int64{
		"cpu_millicores": q.CPUMillicores, "memory_bytes": q.MemoryBytes,
		"ephemeral_storage_bytes": q.EphemeralStorageByte,
	} {
		if value < 0 {
			return fmt.Errorf("%s must not be negative", name)
		}
	}
	if q.GPUTotal < 0 || q.GPUStandard < 0 || q.GPUPremium < 0 || q.Pods < 0 {
		return fmt.Errorf("quota counters must not be negative")
	}
	if q.GPUTotal != q.GPUStandard+q.GPUPremium {
		return fmt.Errorf("gpu_total %d != gpu_standard+gpu_premium", q.GPUTotal)
	}
	if u.Home.Ready && u.Home.Claim == "" {
		return fmt.Errorf("a ready home must carry a claim")
	}
	if u.Home.Claim != "" && u.Home.Claim != HomeClaimFor(u.UserID) {
		return fmt.Errorf("home claim %q does not match the frozen rule", u.Home.Claim)
	}
	if u.Exchange != nil {
		if err := validateExchange(*u.Exchange, u); err != nil {
			return err
		}
	}
	for _, ws := range u.Workspaces {
		if ws.ID == "" {
			return fmt.Errorf("workspace entries need an id")
		}
	}
	return nil
}

const ExchangeCapacityBytes int64 = 10 << 30

func validDAVID(storageID string) bool {
	if len(storageID) != 32 {
		return false
	}
	for _, c := range storageID {
		if !((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f')) {
			return false
		}
	}
	return true
}

// ValidateExchangeName checks the frozen storage/claim derivation.
func ValidateExchangeName(storageID, claim string) error {
	if !validDAVID(storageID) {
		return fmt.Errorf("exchange storage_id must be 32 lowercase hex characters")
	}
	if claim != "exchange-"+storageID {
		return fmt.Errorf("exchange claim must be exchange-%s", storageID)
	}
	return nil
}

func validateExchange(ex ExchangeProjection, u User) error {
	if err := ValidateExchangeName(ex.StorageID, ex.Claim); err != nil {
		return err
	}
	if ex.PosixUID < 1000 || ex.PosixUID > 2147483646 {
		return fmt.Errorf("exchange posix_uid is out of range")
	}
	if u.Home.UID != nil && *u.Home.UID != ex.PosixUID {
		return fmt.Errorf("exchange posix_uid does not match the Home uid")
	}
	if ex.CapacityBytes != ExchangeCapacityBytes {
		return fmt.Errorf("exchange capacity_bytes must be %d", ExchangeCapacityBytes)
	}
	if ex.Generation < 1 {
		return fmt.Errorf("exchange generation must be positive")
	}
	switch ex.Phase {
	case "pending":
		if ex.PVCUID != "" || ex.VolumeHandle != "" {
			return fmt.Errorf("pending exchange must not carry pvc_uid or volume_handle")
		}
	case "ready":
		if ex.PVCUID == "" || ex.VolumeHandle == "" {
			return fmt.Errorf("ready exchange must carry pvc_uid and volume_handle")
		}
	case "revoked":
		if (ex.PVCUID == "") != (ex.VolumeHandle == "") {
			return fmt.Errorf("revoked exchange has partial volume evidence")
		}
	default:
		return fmt.Errorf("unknown exchange phase %q", ex.Phase)
	}
	return nil
}

// NamespaceFor is the frozen namespace derivation.
func NamespaceFor(userID string) string { return "coder-u-" + userID }

// HomeClaimFor is the frozen claim derivation: home-<uuid32>.
func HomeClaimFor(userID string) string {
	return "home-" + strings.ReplaceAll(userID, "-", "")
}
