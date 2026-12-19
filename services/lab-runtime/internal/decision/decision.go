// Package decision is the client for W2's frozen v1.1 read-only admission
// endpoint (`POST /internal/v1/admission/decide`, role bearer "runtime").
//
// Admission never reserves, deducts or mutates policy state: the same
// workspace is checked once per Deployment, once per ReplicaSet and once per
// Pod, and none of those checks may consume quota.
package decision

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strings"
	"time"
)

// Business error codes shared with CONTRACT.md. They are transport values, not
// user-facing strings.
const (
	CodeAccessDenied      = "ACCESS_DENIED"
	CodeApprovalRequired  = "APPROVAL_REQUIRED"
	CodeQuotaExceeded     = "QUOTA_EXCEEDED"
	CodeHomeNotReady      = "HOME_NOT_READY"
	CodeGrantExpired      = "GRANT_EXPIRED"
	CodeStorageUnavail    = "STORAGE_UNAVAILABLE"
	CodeNoCapacity        = "NO_CAPACITY"
	CodePolicyUnavailable = "POLICY_UNAVAILABLE"
	CodeSecurityRule      = "SECURITY_RULE"
)

// Subject is the trusted identity derived from the namespace, never from the
// workload object.
type Subject struct {
	UserID      string `json:"user_id"`
	Namespace   string `json:"namespace"`
	WorkspaceID string `json:"workspace_id,omitempty"`
	// Round four: the exact admitted instance. A request that names a stale
	// build or revision must not be allowed to keep consuming capacity.
	BuildID       string `json:"build_id,omitempty"`
	ReservationID string `json:"reservation_id,omitempty"`
	SpecRevision  int64  `json:"spec_revision,omitempty"`
}

// Request is the resource shape admission extracted from the workload.
type Request struct {
	UID              string            `json:"uid"`
	Operation        string            `json:"operation"`
	Kind             string            `json:"kind"`
	Name             string            `json:"name"`
	Pool             string            `json:"pool"`
	CPU              int64             `json:"cpu_millicores"`
	Memory           int64             `json:"memory_bytes"`
	EphemeralStorage int64             `json:"ephemeral_storage_bytes"`
	GPU              int               `json:"gpu_count"`
	GPUModel         string            `json:"gpu_model,omitempty"`
	Containers       int               `json:"containers"`
	InitContainers   int               `json:"init_containers"`
	PodLabels        map[string]string `json:"pod_labels,omitempty"`
}

// SSDMount is the trusted, server-side description of one owner's SSD space.
type SSDMount struct {
	OwnerID   string `json:"owner_id"`
	Claim     string `json:"claim"`
	PV        string `json:"pv"`
	NFSServer string `json:"nfs_server"`
	NFSPath   string `json:"nfs_path"`
	UID       int64  `json:"uid"`
	GID       int64  `json:"gid"`
	Status    string `json:"status,omitempty"`
	Ready     bool   `json:"ready"`
}

// ExchangeMount is the trusted exchange allocation constraint.
type ExchangeMount struct {
	StorageID     string `json:"storage_id"`
	Claim         string `json:"claim"`
	PosixUID      int64  `json:"posix_uid"`
	CapacityBytes int64  `json:"capacity_bytes"`
	Generation    int64  `json:"generation"`
	Phase         string `json:"phase"`
	PVCUID        string `json:"pvc_uid"`
	VolumeHandle  string `json:"volume_handle"`
}

// Constraints narrows what the admitted object may reference. An empty list
// means "no additional constraint from the backend"; the static rules still
// apply.
type Constraints struct {
	VolumeClaims []string `json:"volume_claims,omitempty"`
	// PublicVolumeClaims are server-approved read-only NFS claims (models/datasets).
	PublicVolumeClaims []string `json:"public_volume_claims,omitempty"`
	// PreSecurity marks the preliminary structural screen before a trusted
	// decision. It never comes from JSON and never grants final authorization.
	PreSecurity    bool     `json:"-"`
	StorageClasses []string `json:"storage_classes,omitempty"`
	GPUModels      []string `json:"gpu_models,omitempty"`
	// Trusted GPU binding from the R15 decision contract. The type id is a
	// logical identity, never a hardware label by itself.
	GPUTypeID             string            `json:"gpu_type_id,omitempty"`
	GPUCount              int               `json:"gpu_count,omitempty"`
	GPUNodeSelector       map[string]string `json:"gpu_node_selector,omitempty"`
	GPUVisibleMemoryBytes int64             `json:"gpu_visible_memory_bytes,omitempty"`
	GPUWholeCard          bool              `json:"gpu_whole_card,omitempty"`
	GPUMixedCardNode      bool              `json:"gpu_mixed_card_node,omitempty"`
	// R21 Longhorn Home. Optional for older responses; when present the webhook
	// requires the claim and the registered identity.
	HomeClaim string `json:"home_claim,omitempty"`
	HomeUID   int64  `json:"home_uid,omitempty"`
	HomeGID   int64  `json:"home_gid,omitempty"`
	HomeClass string `json:"home_class,omitempty"`
	// R16 SSD mount for the owner. Nil means no SSD is attached.
	SSD *SSDMount `json:"ssd,omitempty"`
	// R50 exchange mount constraint. Nil means no exchange entitlement.
	Exchange        *ExchangeMount `json:"exchange,omitempty"`
	Pools           []string       `json:"pools,omitempty"`
	MaxCPU          int64          `json:"max_cpu_millicores,omitempty"`
	MaxMemory       int64          `json:"max_memory_bytes,omitempty"`
	MaxGPU          int            `json:"max_gpu,omitempty"`
	ScratchMaxBytes int64          `json:"scratch_max_bytes,omitempty"`
	// Strict marks constraints that came from the trusted backend, where a
	// zero is a real ceiling (no GPU, no scratch) rather than "unset". The
	// webhook sets it; JSON never carries it.
	Strict bool `json:"-"`
}

// Decision is the backend verdict.
type Decision struct {
	Allow       bool        `json:"allow"`
	Code        string      `json:"code,omitempty"`
	Reason      string      `json:"reason,omitempty"`
	DecisionID  string      `json:"decision_id,omitempty"`
	Constraints Constraints `json:"constraints,omitempty"`
	// Top-level Home facts from the v1.1 admit response. They are folded into
	// Constraints so the webhook has one source of truth.
	HomeClaim  string         `json:"home_claim,omitempty"`
	HomeVolume string         `json:"home_volume,omitempty"`
	Exchange   *ExchangeMount `json:"exchange,omitempty"`
	UID        *int64         `json:"uid,omitempty"`
	GID        *int64         `json:"gid,omitempty"`
}

func (d Decision) Deny() bool { return !d.Allow }

// Provider resolves a decision. Implementations must be safe for concurrent use.
type Provider interface {
	Decide(ctx context.Context, subject Subject, request Request) (Decision, error)
	Name() string
}

// HTTPProvider calls the W2 internal admission endpoint.
type HTTPProvider struct {
	BaseURL string
	Token   string
	Client  *http.Client
}

func (p HTTPProvider) Name() string { return "http:" + p.BaseURL }

func (p HTTPProvider) Decide(ctx context.Context, subject Subject, request Request) (Decision, error) {
	payload := struct {
		APIVersion string  `json:"api_version"`
		Kind       string  `json:"kind"`
		Subject    Subject `json:"subject"`
		Request    Request `json:"request"`
	}{
		APIVersion: "lab.internal/v1",
		Kind:       "AdmissionDecisionRequest",
		Subject:    subject,
		Request:    request,
	}
	body, err := json.Marshal(payload)
	if err != nil {
		return Decision{}, fmt.Errorf("encode decision request: %w", err)
	}
	client := p.Client
	if client == nil {
		client = &http.Client{Timeout: 2 * time.Second}
	}
	url := strings.TrimSuffix(p.BaseURL, "/") + "/internal/v1/admission/decide"
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, url, bytes.NewReader(body))
	if err != nil {
		return Decision{}, err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Accept", "application/json")
	if p.Token != "" {
		req.Header.Set("Authorization", "Bearer "+p.Token)
	}
	resp, err := client.Do(req)
	if err != nil {
		return Decision{}, fmt.Errorf("policy backend: %w", err)
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if err != nil {
		return Decision{}, fmt.Errorf("policy backend: read body: %w", err)
	}
	if resp.StatusCode == http.StatusForbidden || resp.StatusCode == http.StatusUnprocessableEntity {
		// A denial is a decision, not a transport failure: keep the code so the
		// webhook can report ACCESS_DENIED / APPROVAL_REQUIRED / ... verbatim.
		var failure struct {
			Code    string `json:"code"`
			Message string `json:"message"`
		}
		if err := json.Unmarshal(raw, &failure); err != nil || failure.Code == "" {
			return Decision{}, fmt.Errorf("policy backend: %s", resp.Status)
		}
		return Decision{Allow: false, Code: failure.Code, Reason: failure.Message}, nil
	}
	if resp.StatusCode != http.StatusOK {
		return Decision{}, fmt.Errorf("policy backend: %s", resp.Status)
	}
	dec := Decision{}
	if err := json.Unmarshal(raw, &dec); err != nil {
		return Decision{}, fmt.Errorf("policy backend: decode decision: %w", err)
	}
	if dec.HomeClaim != "" && dec.Constraints.HomeClaim == "" {
		dec.Constraints.HomeClaim = dec.HomeClaim
	}
	if dec.UID != nil && dec.Constraints.HomeUID == 0 {
		dec.Constraints.HomeUID = *dec.UID
	}
	if dec.GID != nil && dec.Constraints.HomeGID == 0 {
		dec.Constraints.HomeGID = *dec.GID
	}
	if dec.Exchange != nil && dec.Constraints.Exchange == nil {
		dec.Constraints.Exchange = dec.Exchange
	}
	if dec.Allow && dec.Code != "" {
		return Decision{}, fmt.Errorf("policy backend: allow decision carries deny code %q", dec.Code)
	}
	if !dec.Allow && dec.Code == "" {
		return Decision{}, fmt.Errorf("policy backend: deny decision without a code")
	}
	return dec, nil
}

// StrictProvider enforces the "allow means usable" rule on top of any provider.
//
// A v1.1 allow must carry a decision id and a complete constraint set. If it
// does not, the object is refused: an allow without bounds would let a pod
// bypass quota, PVC ownership or the GPU ceiling.
type StrictProvider struct {
	Inner Provider
}

func (s StrictProvider) Name() string { return "strict(" + s.Inner.Name() + ")" }

func (s StrictProvider) Decide(ctx context.Context, subject Subject, request Request) (Decision, error) {
	verdict, err := s.Inner.Decide(ctx, subject, request)
	if err != nil {
		return Decision{}, err
	}
	if !verdict.Allow {
		if verdict.Code == "" {
			return Decision{}, fmt.Errorf("policy backend returned a denial without a code")
		}
		return verdict, nil
	}
	if verdict.DecisionID == "" {
		return Decision{
			Allow:  false,
			Code:   CodePolicyUnavailable,
			Reason: "the admission decision has no decision id",
		}, nil
	}
	c := verdict.Constraints
	if len(c.VolumeClaims) == 0 || len(c.Pools) == 0 || c.MaxCPU <= 0 || c.MaxMemory <= 0 {
		return Decision{
			Allow:  false,
			Code:   CodePolicyUnavailable,
			Reason: "the admission decision is missing binding constraints",
		}, nil
	}
	// An allow for a managed workspace must carry the trusted Home identity.
	// Missing/zero facts cannot mean "this workspace needs no personal disk";
	// old NFS is allowed to have an empty storage class, not an empty identity.
	if c.HomeClaim == "" || c.HomeUID <= 0 || c.HomeGID <= 0 {
		return Decision{
			Allow:  false,
			Code:   CodePolicyUnavailable,
			Reason: "the admission decision is missing the trusted Home claim/UID/GID",
		}, nil
	}
	if request.Pool != "" && !containsString(c.Pools, request.Pool) {
		return Decision{
			Allow:  false,
			Code:   CodeAccessDenied,
			Reason: "the admitted pool does not match the requested pool",
		}, nil
	}
	if c.MaxGPU < request.GPU {
		return Decision{
			Allow:  false,
			Code:   CodeQuotaExceeded,
			Reason: "the requested GPU count exceeds the admitted ceiling",
		}, nil
	}
	c.Strict = true
	verdict.Constraints = c
	return verdict, nil
}

func containsString(list []string, want string) bool {
	for _, item := range list {
		if item == want {
			return true
		}
	}
	return false
}

// StaticProvider returns one fixed verdict. It is only for local tests and
// isolated dry runs; it must be marked as such wherever it is selected.
type StaticProvider struct {
	Verdict Decision
}

func (s StaticProvider) Name() string { return "static-fixture" }

func (s StaticProvider) Decide(context.Context, Subject, Request) (Decision, error) {
	return s.Verdict, nil
}
