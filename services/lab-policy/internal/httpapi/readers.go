package httpapi

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/url"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
)

// ResourceSnapshotReader is implemented by the lab resources service client.
// RawMessage reduces coupling during parallel development; it is never passed
// to the browser unchanged.
type ResourceSnapshotReader interface {
	Snapshot(ctx context.Context) (json.RawMessage, error)
}

// WorkspaceAccessReader is implemented by the W3 Coder access adapter.
type WorkspaceAccessReader interface {
	ListOwn(ctx context.Context, ownerID uuid.UUID, limit int, cursor string) (json.RawMessage, error)
	ConnectionsOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) (json.RawMessage, error)
}

const maxUpstreamBody = 2 << 20 // 2 MiB

// errBadUpstream marks a dependency whose response is unusable. Callers map it
// to a 503 without leaking the body.
var errBadUpstream = errors.New("upstream response is not usable")

func decodeStrict(raw json.RawMessage, out any) error {
	if len(raw) == 0 || len(raw) > maxUpstreamBody {
		return fmt.Errorf("%w: size %d", errBadUpstream, len(raw))
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	dec.UseNumber()
	if err := dec.Decode(out); err != nil {
		return fmt.Errorf("%w: %v", errBadUpstream, err)
	}
	var extra any
	if err := dec.Decode(&extra); err != io.EOF {
		return fmt.Errorf("%w: trailing data", errBadUpstream)
	}
	return nil
}

// --- resource snapshot DTOs (frozen portal-resources-access v1.2) ---

type resourceVector struct {
	CPUMillis   int64 `json:"cpu_millis"`
	MemoryBytes int64 `json:"memory_bytes"`
	GPUCards    int64 `json:"gpu_cards"`
}

type nodeUsage struct {
	CPUMillis   int64 `json:"cpu_millis"`
	MemoryBytes int64 `json:"memory_bytes"`
}

type sourceStatus struct {
	Status     string  `json:"status"`
	ObservedAt *string `json:"observed_at"`
	FreshUntil *string `json:"fresh_until"`
	ReasonCode *string `json:"reason_code"`
}

type sources struct {
	Inventory    sourceStatus `json:"inventory"`
	Allocations  sourceStatus `json:"allocations"`
	Metrics      sourceStatus `json:"metrics"`
	GPUTelemetry sourceStatus `json:"gpu_telemetry"`
}

type gpuDevice struct {
	Index              int      `json:"index"`
	Model              *string  `json:"model"`
	MemoryTotalBytes   *int64   `json:"memory_total_bytes"`
	MemoryUsedBytes    *int64   `json:"memory_used_bytes"`
	UtilizationPercent *float64 `json:"utilization_percent"`
	Allocation         string   `json:"allocation"`
	PoolID             *string  `json:"pool_id"`
	PermissionLabel    *string  `json:"permission_label"`
}

type resourceNode struct {
	Name               string          `json:"name"`
	Role               string          `json:"role"`
	RoleNote           *string         `json:"role_note"`
	Ready              *bool           `json:"ready"`
	Cordoned           bool            `json:"cordoned"`
	WorkspaceEligible  *bool           `json:"workspace_eligible"`
	Capacity           resourceVector  `json:"capacity"`
	Allocatable        resourceVector  `json:"allocatable"`
	Allocated          *resourceVector `json:"allocated"`
	Remaining          *resourceVector `json:"remaining"`
	Usage              *nodeUsage      `json:"usage"`
	PhysicalGPUCount   *int64          `json:"physical_gpu_count"`
	GPUDevicesComplete bool            `json:"gpu_devices_complete"`
	GPUDevices         []gpuDevice     `json:"gpu_devices"`
	Sources            sources         `json:"sources"`
}

type computeSummary struct {
	Scope             string          `json:"scope"`
	NodeCount         int64           `json:"node_count"`
	ReadyNodeCount    int64           `json:"ready_node_count"`
	EligibleNodeCount *int64          `json:"eligible_node_count"`
	PhysicalGPUCount  *int64          `json:"physical_gpu_count"`
	Capacity          resourceVector  `json:"capacity"`
	Allocatable       resourceVector  `json:"allocatable"`
	Allocated         *resourceVector `json:"allocated"`
	Remaining         *resourceVector `json:"remaining"`
	Usage             *nodeUsage      `json:"usage"`
}

type resourceSnapshot struct {
	GeneratedAt string         `json:"generated_at"`
	Sources     sources        `json:"sources"`
	Summary     computeSummary `json:"summary"`
	Nodes       []resourceNode `json:"nodes"`
}

var (
	nodeRoles  = map[string]bool{"compute": true, "control": true, "storage": true, "other": true}
	srcStates  = map[string]bool{"fresh": true, "stale": true, "unavailable": true, "unknown": true}
	gpuAllocs  = map[string]bool{"allocated": true, "unallocated": true, "unknown": true}
	poolIDs    = map[string]bool{"gpu-standard": true, "gpu-premium": true}
	reasonCode = map[string]bool{"not_collected": true, "expired": true, "source_error": true,
		"incomplete": true, "invalid_sample": true, "not_applicable": true}
)

func (s *Server) validateSnapshot(v *resourceSnapshot) error {
	if v.Summary.Scope != "compute" {
		return fmt.Errorf("%w: summary scope", errBadUpstream)
	}
	if len(v.Nodes) > 200 {
		return fmt.Errorf("%w: too many nodes", errBadUpstream)
	}
	seen := map[string]bool{}
	for i := range v.Nodes {
		n := &v.Nodes[i]
		if n.Name == "" || seen[n.Name] || !nodeRoles[n.Role] {
			return fmt.Errorf("%w: node %d", errBadUpstream, i)
		}
		seen[n.Name] = true
		if err := validateSources(n.Sources); err != nil {
			return err
		}
		if len(n.GPUDevices) > 64 || (n.PhysicalGPUCount != nil && *n.PhysicalGPUCount < 0) {
			return fmt.Errorf("%w: gpu count", errBadUpstream)
		}
		idx := map[int]bool{}
		for j := range n.GPUDevices {
			d := &n.GPUDevices[j]
			if d.Index < 0 || d.Index > 63 || idx[d.Index] || !gpuAllocs[d.Allocation] {
				return fmt.Errorf("%w: gpu device %d", errBadUpstream, j)
			}
			idx[d.Index] = true
			if d.PoolID != nil && !poolIDs[*d.PoolID] {
				return fmt.Errorf("%w: pool id", errBadUpstream)
			}
			if d.UtilizationPercent != nil && (*d.UtilizationPercent < 0 || *d.UtilizationPercent > 100) {
				return fmt.Errorf("%w: utilization", errBadUpstream)
			}
			if (d.MemoryTotalBytes != nil && *d.MemoryTotalBytes < 0) ||
				(d.MemoryUsedBytes != nil && *d.MemoryUsedBytes < 0) {
				return fmt.Errorf("%w: gpu memory", errBadUpstream)
			}
		}
	}
	return validateSources(v.Sources)
}

func validateSources(s sources) error {
	for _, st := range []sourceStatus{s.Inventory, s.Allocations, s.Metrics, s.GPUTelemetry} {
		if !srcStates[st.Status] {
			return fmt.Errorf("%w: source status", errBadUpstream)
		}
		if st.ReasonCode != nil && !reasonCode[*st.ReasonCode] {
			return fmt.Errorf("%w: reason code", errBadUpstream)
		}
		if st.ObservedAt != nil && !validRFC3339(*st.ObservedAt) {
			return fmt.Errorf("%w: observed_at", errBadUpstream)
		}
		if st.FreshUntil != nil && !validRFC3339(*st.FreshUntil) {
			return fmt.Errorf("%w: fresh_until", errBadUpstream)
		}
	}
	return nil
}

func validRFC3339(v string) bool {
	_, err := time.Parse(time.RFC3339, v)
	return err == nil
}

// --- workspaces ---

type workspaceSummary struct {
	ID          uuid.UUID `json:"id"`
	OwnerID     uuid.UUID `json:"owner_id"`
	OwnerName   string    `json:"owner_name"`
	Name        string    `json:"name"`
	Status      string    `json:"status"`
	AgentStatus string    `json:"agent_status"`
	CoderURL    string    `json:"coder_url"`
	ObservedAt  string    `json:"observed_at"`
}

type workspaceList struct {
	Items      []workspaceSummary `json:"items"`
	NextCursor *string            `json:"next_cursor"`
}

type connection struct {
	Kind       string  `json:"kind"`
	Status     string  `json:"status"`
	AccessMode string  `json:"access_mode"`
	Href       *string `json:"href"`
	Command    *string `json:"command"`
	ReasonCode *string `json:"reason_code"`
}

type workspaceConnections struct {
	WorkspaceID     uuid.UUID    `json:"workspace_id"`
	WorkspaceStatus string       `json:"workspace_status"`
	CoderURL        string       `json:"coder_url"`
	ObservedAt      string       `json:"observed_at"`
	Items           []connection `json:"items"`
}

var (
	wsStatuses = map[string]bool{"running": true, "starting": true, "stopping": true,
		"stopped": true, "failed": true, "deleting": true, "deleted": true, "unknown": true}
	agentStates = map[string]bool{"connected": true, "connecting": true, "disconnected": true, "unknown": true}
	connKinds   = []string{"terminal", "jupyterlab", "vscode_web", "vscode_desktop", "ssh", "ports"}
	connStatus  = map[string]bool{"ready": true, "starting": true, "stopped": true,
		"not_configured": true, "unavailable": true, "handoff": true}
	accessModes = map[string]bool{"direct": true, "coder_handoff": true, "instruction": true, "none": true}
	connReasons = map[string]bool{"workspace_stopped": true, "workspace_starting": true,
		"workspace_stopping": true, "workspace_unavailable": true, "agent_connecting": true,
		"agent_disconnected": true, "agent_selection_required": true, "app_not_configured": true,
		"app_starting": true, "app_unhealthy": true, "capability_unknown": true,
		"official_handoff_required": true, "safe_target_unavailable": true, "cli_setup_required": true}
)

func (s *Server) validateWorkspaceList(v *workspaceList, owner uuid.UUID) error {
	if len(v.Items) > 100 {
		return fmt.Errorf("%w: too many workspaces", errBadUpstream)
	}
	for i := range v.Items {
		it := &v.Items[i]
		if it.OwnerID != owner {
			// The upstream returned another user's object: refuse rather than
			// pass it on.
			return fmt.Errorf("%w: foreign owner", errBadUpstream)
		}
		if it.ID == uuid.Nil || it.Name == "" || !wsStatuses[it.Status] || !agentStates[it.AgentStatus] {
			return fmt.Errorf("%w: workspace %d", errBadUpstream, i)
		}
		if err := s.validateCoderURL(it.CoderURL); err != nil {
			return err
		}
		if !validRFC3339(it.ObservedAt) {
			return fmt.Errorf("%w: observed_at", errBadUpstream)
		}
	}
	if v.NextCursor != nil && (len(*v.NextCursor) == 0 || len(*v.NextCursor) > 1024) {
		return fmt.Errorf("%w: cursor", errBadUpstream)
	}
	return nil
}

func (s *Server) validateConnections(v *workspaceConnections, owner, ws uuid.UUID) error {
	if v.WorkspaceID != ws || !wsStatuses[v.WorkspaceStatus] {
		return fmt.Errorf("%w: workspace identity", errBadUpstream)
	}
	if err := s.validateCoderURL(v.CoderURL); err != nil {
		return err
	}
	if len(v.Items) != 6 {
		return fmt.Errorf("%w: connection count", errBadUpstream)
	}
	seen := map[string]bool{}
	for i := range v.Items {
		c := &v.Items[i]
		if !connStatus[c.Status] || !accessModes[c.AccessMode] || seen[c.Kind] {
			return fmt.Errorf("%w: connection %d", errBadUpstream, i)
		}
		seen[c.Kind] = true
		if c.ReasonCode != nil && !connReasons[*c.ReasonCode] {
			return fmt.Errorf("%w: reason code", errBadUpstream)
		}
		if c.Href != nil {
			if err := s.validateCoderURL(*c.Href); err != nil {
				return err
			}
		}
		if c.Status == "ready" && c.AccessMode == "instruction" && c.Command == nil {
			return fmt.Errorf("%w: instruction without command", errBadUpstream)
		}
		if c.AccessMode == "direct" && c.Href == nil {
			return fmt.Errorf("%w: direct without href", errBadUpstream)
		}
	}
	for _, k := range connKinds {
		if !seen[k] {
			return fmt.Errorf("%w: missing connection %s", errBadUpstream, k)
		}
	}
	return nil
}

// validateCoderURL only accepts an https target on the configured official
// host or one of its subdomains. Anything else fails closed.
func (s *Server) validateCoderURL(raw string) error {
	if raw == "" || len(raw) > 4096 {
		return fmt.Errorf("%w: url", errBadUpstream)
	}
	u, err := url.Parse(raw)
	if err != nil || u.Scheme != "https" || u.User != nil || u.Host == "" {
		return fmt.Errorf("%w: url scheme", errBadUpstream)
	}
	host := strings.ToLower(u.Hostname())
	base := strings.ToLower(s.CoderPublicHost)
	if base == "" {
		return fmt.Errorf("%w: no configured public host", errBadUpstream)
	}
	if host != base && !strings.HasSuffix(host, "."+base) {
		return fmt.Errorf("%w: foreign host", errBadUpstream)
	}
	return nil
}

// mapReaderError converts an upstream failure into a safe public error.
func mapReaderError(err error) error {
	if errors.Is(err, coder.ErrNotFound) {
		return modelNotFound()
	}
	if errors.Is(err, errBadUpstream) {
		return modelUnavailable("the upstream resource data is not usable")
	}
	return modelUnavailable("the upstream service is unavailable")
}
