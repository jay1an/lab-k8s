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
	Claim         string `json:"claim"`
	Volume        string `json:"volume"`
	Ready         bool   `json:"ready"`
	HardLimitByte int64  `json:"hard_limit_bytes"`
	UsedBytes     int64  `json:"used_bytes"`
	Enforce       string `json:"enforce"`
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

// User is one account in the bulk snapshot.
type User struct {
	UserID     string                `json:"user_id"`
	Username   string                `json:"username"`
	Status     string                `json:"status"`
	Tier       string                `json:"tier"`
	Namespace  string                `json:"namespace"`
	OwnerLabel string                `json:"owner_label"`
	Quota      QuotaProjection       `json:"quota"`
	Home       HomeProjection        `json:"home"`
	Scratch    ScratchProjection     `json:"scratch"`
	Workspaces []WorkspaceProjection `json:"workspaces"`
	Revision   int64                 `json:"revision"`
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
	for i, user := range s.Users {
		if err := user.Validate(); err != nil {
			return fmt.Errorf("users[%d]: %w", i, err)
		}
		if seen[user.UserID] {
			return fmt.Errorf("duplicate user %s", user.UserID)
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
	for _, ws := range u.Workspaces {
		if ws.ID == "" {
			return fmt.Errorf("workspace entries need an id")
		}
	}
	return nil
}

// NamespaceFor is the frozen namespace derivation.
func NamespaceFor(userID string) string { return "coder-u-" + userID }

// HomeClaimFor is the frozen claim derivation: home-<uuid32>.
func HomeClaimFor(userID string) string {
	return "home-" + strings.ReplaceAll(userID, "-", "")
}
