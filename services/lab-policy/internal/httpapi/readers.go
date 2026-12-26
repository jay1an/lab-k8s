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
	"lab.internal/lab-policy/internal/coderaccess"
	"lab.internal/lab-policy/internal/model"
)

// ResourceSnapshotReader is implemented by the lab resources service client.
type ResourceSnapshotReader interface {
	Snapshot(ctx context.Context) (json.RawMessage, error)
}

// WorkspaceAccessReader is implemented by the W3 Coder access adapter.
type WorkspaceAccessReader interface {
	ListOwn(ctx context.Context, ownerID uuid.UUID, limit int, cursor string) (json.RawMessage, error)
	ConnectionsOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) (json.RawMessage, error)
}

// AgentMetadataReader is optional; production coderaccess.Client implements it
// with the same read-only official scopes as the workspace list.
type AgentMetadataReader interface {
	AgentMetadataOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) (json.RawMessage, error)
}

// WorkspaceBuildInfoReader is optional; it supplies the official current build
// and template version without widening the frozen workspace-list JSON.
type WorkspaceBuildInfoReader interface {
	WorkspaceBuildInfoOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) (buildID, templateVersionID uuid.UUID, outdated *bool, err error)
}

// WorkspaceBuildStateReader optionally exposes the latest Coder build's
// transition/status so a confirmed stop can be mapped to its start binding.
type WorkspaceBuildHistoryReader interface {
	WorkspaceBuildHistoryOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) ([]coder.Build, error)
}

type WorkspaceBuildStateReader interface {
	WorkspaceBuildStateOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) (buildID, templateVersionID uuid.UUID, transition, status string, err error)
}

const (
	maxUpstreamBody = 2 << 20
	// maxSafeInteger keeps every number inside the JavaScript safe range.
	maxSafeInteger = int64(9007199254740991)
)

var errBadUpstream = errors.New("upstream response is not usable")

func decodeStrict(raw json.RawMessage, out any) error {
	if len(raw) == 0 || len(raw) > maxUpstreamBody {
		return fmt.Errorf("%w: size %d", errBadUpstream, len(raw))
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	if err := dec.Decode(out); err != nil {
		return fmt.Errorf("%w: %v", errBadUpstream, err)
	}
	var extra any
	if err := dec.Decode(&extra); err != io.EOF {
		return fmt.Errorf("%w: trailing data", errBadUpstream)
	}
	return nil
}

// objectKeys decodes a JSON object into raw fields and returns
// its members, so required fields can be distinguished from zero values.
func objectKeys(raw json.RawMessage, ctx string) (map[string]json.RawMessage, error) {
	var m map[string]json.RawMessage
	if err := json.Unmarshal(raw, &m); err != nil {
		return nil, fmt.Errorf("%w: %s is not an object", errBadUpstream, ctx)
	}
	return m, nil
}

func requireKeys(m map[string]json.RawMessage, ctx string, keys ...string) error {
	for _, k := range keys {
		if _, ok := m[k]; !ok {
			return fmt.Errorf("%w: %s is missing %q", errBadUpstream, ctx, k)
		}
	}
	return nil
}

func requireObject(m map[string]json.RawMessage, ctx, key string) (map[string]json.RawMessage, error) {
	raw, ok := m[key]
	if !ok {
		return nil, fmt.Errorf("%w: %s is missing %q", errBadUpstream, ctx, key)
	}
	return objectKeys(raw, ctx+"."+key)
}

func isNull(raw json.RawMessage) bool { return string(bytes.TrimSpace(raw)) == "null" }

func isNumber(raw json.RawMessage) bool {
	if isNull(raw) {
		return false
	}
	var n json.Number
	return json.Unmarshal(raw, &n) == nil
}

func isString(raw json.RawMessage) bool {
	if isNull(raw) {
		return false
	}
	var v string
	return json.Unmarshal(raw, &v) == nil
}

func isBool(raw json.RawMessage) bool {
	if isNull(raw) {
		return false
	}
	var v bool
	return json.Unmarshal(raw, &v) == nil
}

// requireNumbers rejects a missing, null or non-numeric value. A key being
// present is not enough: null must never decode into a zero amount.
func requireNumbers(m map[string]json.RawMessage, ctx string, keys ...string) error {
	for _, k := range keys {
		raw, ok := m[k]
		if !ok {
			return fmt.Errorf("%w: %s is missing %q", errBadUpstream, ctx, k)
		}
		if !isNumber(raw) {
			return fmt.Errorf("%w: %s.%s is not a number", errBadUpstream, ctx, k)
		}
	}
	return nil
}

// requireVector checks an object vector; nullable allows the whole object to be
// null, but never lets a present object omit or null an inner amount.
func requireVector(m map[string]json.RawMessage, ctx, key string, nullable bool) error {
	raw, ok := m[key]
	if !ok {
		return fmt.Errorf("%w: %s is missing %q", errBadUpstream, ctx, key)
	}
	if isNull(raw) {
		if nullable {
			return nil
		}
		return fmt.Errorf("%w: %s.%s must not be null", errBadUpstream, ctx, key)
	}
	obj, err := objectKeys(raw, ctx+"."+key)
	if err != nil {
		return err
	}
	return requireNumbers(obj, ctx+"."+key, "cpu_millis", "memory_bytes", "gpu_cards")
}

func requireArray(m map[string]json.RawMessage, ctx, key string) ([]json.RawMessage, error) {
	raw, ok := m[key]
	if !ok {
		return nil, fmt.Errorf("%w: %s is missing %q", errBadUpstream, ctx, key)
	}
	var arr []json.RawMessage
	if err := json.Unmarshal(raw, &arr); err != nil {
		return nil, fmt.Errorf("%w: %s.%s is not an array", errBadUpstream, ctx, key)
	}
	return arr, nil
}

// --- resource snapshot DTOs ---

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
	Details            *model.GPUDetails `json:"details,omitempty"`
	Index              int               `json:"index"`
	UUID               *string           `json:"uuid,omitempty"`
	WorkspaceName      *string           `json:"workspace_name,omitempty"`
	Model              *string           `json:"model"`
	MemoryTotalBytes   *int64            `json:"memory_total_bytes"`
	MemoryUsedBytes    *int64            `json:"memory_used_bytes"`
	UtilizationPercent *float64          `json:"utilization_percent"`
	Allocation         string            `json:"allocation"`
	PoolID             *string           `json:"pool_id"`
	PermissionLabel    *string           `json:"permission_label"`
}

type resourceNode struct {
	Name               string            `json:"name"`
	Labels             map[string]string `json:"labels,omitempty"`
	Role               string            `json:"role"`
	RoleNote           *string           `json:"role_note"`
	Ready              *bool             `json:"ready"`
	Cordoned           bool              `json:"cordoned"`
	WorkspaceEligible  *bool             `json:"workspace_eligible"`
	Capacity           *resourceVector   `json:"capacity"`
	Allocatable        *resourceVector   `json:"allocatable"`
	Allocated          *resourceVector   `json:"allocated"`
	Remaining          *resourceVector   `json:"remaining"`
	Usage              *nodeUsage        `json:"usage"`
	PhysicalGPUCount   *int64            `json:"physical_gpu_count"`
	GPUDevicesComplete bool              `json:"gpu_devices_complete"`
	GPUPods            []json.RawMessage `json:"gpu_pods,omitempty"`
	GPUAssignment      json.RawMessage   `json:"gpu_assignment,omitempty"`
	GPUDevices         []gpuDevice       `json:"gpu_devices"`
	Sources            sources           `json:"sources"`
}

type computeSummary struct {
	Scope             string          `json:"scope"`
	NodeCount         int64           `json:"node_count"`
	ReadyNodeCount    int64           `json:"ready_node_count"`
	EligibleNodeCount *int64          `json:"eligible_node_count"`
	PhysicalGPUCount  *int64          `json:"physical_gpu_count"`
	Capacity          *resourceVector `json:"capacity"`
	Allocatable       *resourceVector `json:"allocatable"`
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
	nodeRoles = map[string]bool{"compute": true, "control": true, "storage": true, "other": true}
	srcStates = map[string]bool{"fresh": true, "stale": true, "unavailable": true, "unknown": true}
	gpuAllocs = map[string]bool{"allocated": true, "unallocated": true, "unknown": true}
	poolIDs   = map[string]bool{"gpu-standard": true, "gpu-premium": true}
	srcReason = map[string]bool{"not_collected": true, "expired": true, "source_error": true,
		"incomplete": true, "invalid_sample": true, "not_applicable": true}
)

func checkSourcesPresence(m map[string]json.RawMessage, ctx string) error {
	if err := requireKeys(m, ctx, "inventory", "allocations", "metrics", "gpu_telemetry"); err != nil {
		return err
	}
	for _, k := range []string{"inventory", "allocations", "metrics", "gpu_telemetry"} {
		src, err := requireObject(m, ctx, k)
		if err != nil {
			return err
		}
		if err := requireKeys(src, ctx+"."+k, "status", "observed_at", "fresh_until", "reason_code"); err != nil {
			return err
		}
		if !isString(src["status"]) {
			return fmt.Errorf("%w: %s.%s.status type", errBadUpstream, ctx, k)
		}
		for _, f := range []string{"observed_at", "fresh_until", "reason_code"} {
			if !isNull(src[f]) && !isString(src[f]) {
				return fmt.Errorf("%w: %s.%s.%s type", errBadUpstream, ctx, k, f)
			}
		}
	}
	return nil
}

// checkSnapshotPresence enforces the frozen required fields on the raw object
// before decoding, so a missing capacity cannot silently become zero.
func checkSnapshotPresence(raw json.RawMessage) error {
	m, err := objectKeys(raw, "snapshot")
	if err != nil {
		return err
	}
	if err := requireKeys(m, "snapshot", "generated_at", "sources", "summary", "nodes"); err != nil {
		return err
	}
	if !isString(m["generated_at"]) {
		return fmt.Errorf("%w: generated_at type", errBadUpstream)
	}
	srcObj, err := requireObject(m, "snapshot", "sources")
	if err != nil {
		return err
	}
	if err := checkSourcesPresence(srcObj, "snapshot.sources"); err != nil {
		return err
	}
	sum, err := requireObject(m, "snapshot", "summary")
	if err != nil {
		return err
	}
	if err := requireKeys(sum, "summary", "scope", "node_count", "ready_node_count", "eligible_node_count",
		"physical_gpu_count", "capacity", "allocatable", "allocated", "remaining", "usage"); err != nil {
		return err
	}
	if !isString(sum["scope"]) {
		return fmt.Errorf("%w: summary.scope is not a string", errBadUpstream)
	}
	if err := requireNumbers(sum, "summary", "node_count", "ready_node_count"); err != nil {
		return err
	}
	for _, k := range []string{"eligible_node_count", "physical_gpu_count"} {
		if !isNull(sum[k]) && !isNumber(sum[k]) {
			return fmt.Errorf("%w: summary.%s is not a number or null", errBadUpstream, k)
		}
	}
	if err := requireVector(sum, "summary", "capacity", false); err != nil {
		return err
	}
	if err := requireVector(sum, "summary", "allocatable", false); err != nil {
		return err
	}
	for _, k := range []string{"allocated", "remaining"} {
		if err := requireVector(sum, "summary", k, true); err != nil {
			return err
		}
	}
	if raw, ok := sum["usage"]; !ok {
		return fmt.Errorf("%w: summary is missing %q", errBadUpstream, "usage")
	} else if !isNull(raw) {
		obj, err := objectKeys(raw, "summary.usage")
		if err != nil {
			return err
		}
		if err := requireNumbers(obj, "summary.usage", "cpu_millis", "memory_bytes"); err != nil {
			return err
		}
	}
	nodes, err := requireArray(m, "snapshot", "nodes")
	if err != nil {
		return err
	}
	for i, nraw := range nodes {
		n, err := objectKeys(nraw, fmt.Sprintf("nodes[%d]", i))
		if err != nil {
			return err
		}
		if err := requireKeys(n, "node", "name", "role", "role_note", "ready", "cordoned",
			"workspace_eligible", "capacity", "allocatable", "allocated", "remaining", "usage",
			"physical_gpu_count", "gpu_devices_complete", "gpu_devices", "sources"); err != nil {
			return err
		}
		if !isString(n["name"]) || !isString(n["role"]) {
			return fmt.Errorf("%w: node name/role type", errBadUpstream)
		}
		// Older Resources snapshots omit labels. They remain readable; GPU
		// verification simply cannot use them until a newer snapshot arrives.
		if raw, ok := n["labels"]; ok && !isNull(raw) {
			labels, err := requireObject(n, "node", "labels")
			if err != nil {
				return err
			}
			for k, v := range labels {
				if k == "" || !isString(v) || len(k) > 253 {
					return fmt.Errorf("%w: node labels", errBadUpstream)
				}
			}
		}
		for _, k := range []string{"role_note"} {
			if !isNull(n[k]) && !isString(n[k]) {
				return fmt.Errorf("%w: node.%s type", errBadUpstream, k)
			}
		}
		for _, k := range []string{"ready", "workspace_eligible"} {
			if !isNull(n[k]) && !isBool(n[k]) {
				return fmt.Errorf("%w: node.%s type", errBadUpstream, k)
			}
		}
		if !isBool(n["cordoned"]) || !isBool(n["gpu_devices_complete"]) {
			return fmt.Errorf("%w: node boolean type", errBadUpstream)
		}
		if !isNull(n["physical_gpu_count"]) && !isNumber(n["physical_gpu_count"]) {
			return fmt.Errorf("%w: node physical_gpu_count type", errBadUpstream)
		}
		if err := requireVector(n, "node", "capacity", false); err != nil {
			return err
		}
		if err := requireVector(n, "node", "allocatable", false); err != nil {
			return err
		}
		for _, k := range []string{"allocated", "remaining"} {
			if err := requireVector(n, "node", k, true); err != nil {
				return err
			}
		}
		if raw, ok := n["usage"]; !ok {
			return fmt.Errorf("%w: node is missing %q", errBadUpstream, "usage")
		} else if !isNull(raw) {
			obj, err := objectKeys(raw, "node.usage")
			if err != nil {
				return err
			}
			if err := requireNumbers(obj, "node.usage", "cpu_millis", "memory_bytes"); err != nil {
				return err
			}
		}
		nodeSrc, err := requireObject(n, "node", "sources")
		if err != nil {
			return err
		}
		if err := checkSourcesPresence(nodeSrc, "node.sources"); err != nil {
			return err
		}
		devices, err := requireArray(n, "node", "gpu_devices")
		if err != nil {
			return err
		}
		for j, draw := range devices {
			d, err := objectKeys(draw, fmt.Sprintf("gpu_devices[%d]", j))
			if err != nil {
				return err
			}
			if err := requireKeys(d, "gpu_device", "index", "model", "memory_total_bytes",
				"memory_used_bytes", "utilization_percent", "allocation", "pool_id", "permission_label"); err != nil {
				return err
			}
			if !isNumber(d["index"]) || !isString(d["allocation"]) {
				return fmt.Errorf("%w: gpu_device index/allocation type", errBadUpstream)
			}
			for _, k := range []string{"memory_total_bytes", "memory_used_bytes", "utilization_percent"} {
				if !isNull(d[k]) && !isNumber(d[k]) {
					return fmt.Errorf("%w: gpu_device.%s type", errBadUpstream, k)
				}
			}
			if raw, ok := d["uuid"]; ok && !isNull(raw) && !isString(raw) {
				return fmt.Errorf("%w: gpu_device.uuid type", errBadUpstream)
			}
			for _, k := range []string{"model", "pool_id", "permission_label"} {
				if !isNull(d[k]) && !isString(d[k]) {
					return fmt.Errorf("%w: gpu_device.%s type", errBadUpstream, k)
				}
			}
		}
	}
	return nil
}

func amountOK(v int64) bool { return v >= 0 && v <= maxSafeInteger }

func vectorOK(v resourceVector) bool {
	return amountOK(v.CPUMillis) && amountOK(v.MemoryBytes) && amountOK(v.GPUCards)
}

func (s *Server) validateSnapshot(v *resourceSnapshot) error {
	if !validRFC3339(v.GeneratedAt) || v.Summary.Scope != "compute" {
		return fmt.Errorf("%w: generated_at or summary scope", errBadUpstream)
	}
	if len(v.Nodes) > 200 {
		return fmt.Errorf("%w: too many nodes", errBadUpstream)
	}
	if v.Summary.NodeCount < 0 || v.Summary.ReadyNodeCount < 0 ||
		(v.Summary.EligibleNodeCount != nil && !amountOK(*v.Summary.EligibleNodeCount)) ||
		(v.Summary.PhysicalGPUCount != nil && !amountOK(*v.Summary.PhysicalGPUCount)) {
		return fmt.Errorf("%w: summary counts", errBadUpstream)
	}
	if v.Summary.Capacity == nil || v.Summary.Allocatable == nil ||
		!vectorOK(*v.Summary.Capacity) || !vectorOK(*v.Summary.Allocatable) {
		return fmt.Errorf("%w: summary vectors", errBadUpstream)
	}
	for _, vec := range []*resourceVector{v.Summary.Allocated, v.Summary.Remaining} {
		if vec != nil && !vectorOK(*vec) {
			return fmt.Errorf("%w: summary vector", errBadUpstream)
		}
	}
	if v.Summary.Usage != nil && (!amountOK(v.Summary.Usage.CPUMillis) || !amountOK(v.Summary.Usage.MemoryBytes)) {
		return fmt.Errorf("%w: summary usage", errBadUpstream)
	}
	if err := validateSources(v.Sources); err != nil {
		return err
	}

	seen := map[string]bool{}
	for i := range v.Nodes {
		n := &v.Nodes[i]
		if n.Name == "" || seen[n.Name] || !nodeRoles[n.Role] {
			return fmt.Errorf("%w: node %d", errBadUpstream, i)
		}
		seen[n.Name] = true
		if n.Capacity == nil || n.Allocatable == nil ||
			!vectorOK(*n.Capacity) || !vectorOK(*n.Allocatable) {
			return fmt.Errorf("%w: node vectors", errBadUpstream)
		}
		for _, vec := range []*resourceVector{n.Allocated, n.Remaining} {
			if vec != nil && !vectorOK(*vec) {
				return fmt.Errorf("%w: node vector", errBadUpstream)
			}
		}
		if n.Usage != nil && (!amountOK(n.Usage.CPUMillis) || !amountOK(n.Usage.MemoryBytes)) {
			return fmt.Errorf("%w: node usage", errBadUpstream)
		}
		if n.PhysicalGPUCount != nil && !amountOK(*n.PhysicalGPUCount) {
			return fmt.Errorf("%w: physical gpu count", errBadUpstream)
		}
		if err := validateSources(n.Sources); err != nil {
			return err
		}
		if len(n.GPUDevices) > 64 {
			return fmt.Errorf("%w: too many gpu devices", errBadUpstream)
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
			for _, mem := range []*int64{d.MemoryTotalBytes, d.MemoryUsedBytes} {
				if mem != nil && !amountOK(*mem) {
					return fmt.Errorf("%w: gpu memory", errBadUpstream)
				}
			}
			if d.Model != nil && (len(*d.Model) == 0 || len(*d.Model) > 200) {
				return fmt.Errorf("%w: gpu model", errBadUpstream)
			}
		}
	}
	return nil
}

func validateSources(s sources) error {
	for _, st := range []sourceStatus{s.Inventory, s.Allocations, s.Metrics, s.GPUTelemetry} {
		if !srcStates[st.Status] {
			return fmt.Errorf("%w: source status", errBadUpstream)
		}
		if st.ReasonCode != nil && !srcReason[*st.ReasonCode] {
			return fmt.Errorf("%w: reason code", errBadUpstream)
		}
		if st.ObservedAt != nil && !validRFC3339(*st.ObservedAt) {
			return fmt.Errorf("%w: observed_at", errBadUpstream)
		}
		if st.FreshUntil != nil && !validRFC3339(*st.FreshUntil) {
			return fmt.Errorf("%w: fresh_until", errBadUpstream)
		}
		// A fresh source must say when it was observed and until when it holds;
		// a stale one must at least identify its observation.
		if st.Status == "fresh" && (st.ObservedAt == nil || st.FreshUntil == nil) {
			return fmt.Errorf("%w: fresh source without timestamps", errBadUpstream)
		}
		if st.Status == "stale" && st.ObservedAt == nil {
			return fmt.Errorf("%w: stale source without observed_at", errBadUpstream)
		}
		if st.ObservedAt != nil && st.FreshUntil != nil {
			o, _ := time.Parse(time.RFC3339, *st.ObservedAt)
			f, _ := time.Parse(time.RFC3339, *st.FreshUntil)
			if f.Before(o) {
				return fmt.Errorf("%w: fresh_until before observed_at", errBadUpstream)
			}
		}
	}
	return nil
}

func validRFC3339(v string) bool {
	_, err := time.Parse(time.RFC3339, v)
	return err == nil
}

// --- workspaces ---

type workspaceSpec struct {
	CPUMillicores int64 `json:"cpu_millicores"`
	MemoryBytes   int64 `json:"memory_bytes"`
}

type workspaceSummary struct {
	ID                  uuid.UUID      `json:"id"`
	OwnerID             uuid.UUID      `json:"owner_id"`
	OwnerName           string         `json:"owner_name"`
	Name                string         `json:"name"`
	Status              string         `json:"status"`
	AgentStatus         string         `json:"agent_status"`
	CoderURL            string         `json:"coder_url"`
	ObservedAt          string         `json:"observed_at"`
	Spec                *workspaceSpec `json:"spec,omitempty"`
	GPUReleaseSuggested bool           `json:"gpu_release_suggested,omitempty"`
	TemplateOutdated    *bool          `json:"template_outdated,omitempty"`
	TemplateVersionID   *uuid.UUID     `json:"template_version_id,omitempty"`
	ReservationID       *uuid.UUID     `json:"reservation_id,omitempty"`
	ExtraGrantID        *uuid.UUID     `json:"extra_grant_id,omitempty"`
	BaseGPUCards        *int           `json:"base_gpu_cards,omitempty"`
	ExtraGPUCards       *int           `json:"extra_gpu_cards,omitempty"`
	ExtraValidUntil     *string        `json:"extra_valid_until,omitempty"`
	ExtraState          string         `json:"extra_state,omitempty"`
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
	wsStatuses  = map[string]bool{"running": true, "starting": true, "stopping": true, "stopped": true, "failed": true, "deleting": true, "deleted": true, "unknown": true}
	agentStates = map[string]bool{"connected": true, "connecting": true, "disconnected": true, "unknown": true}
	connKinds   = []string{"terminal", "jupyterlab", "vscode_web", "vscode_desktop", "ssh", "ports"}
	connStatus  = map[string]bool{"ready": true, "starting": true, "stopped": true, "not_configured": true, "unavailable": true, "handoff": true}
	accessModes = map[string]bool{"direct": true, "coder_handoff": true, "instruction": true, "none": true}
	connReasons = map[string]bool{"workspace_stopped": true, "workspace_starting": true, "workspace_stopping": true, "workspace_unavailable": true, "agent_connecting": true, "agent_disconnected": true, "agent_selection_required": true, "app_not_configured": true, "app_starting": true, "app_unhealthy": true, "capability_unknown": true, "official_handoff_required": true, "safe_target_unavailable": true, "cli_setup_required": true}
)

func checkWorkspaceListPresence(raw json.RawMessage) error {
	m, err := objectKeys(raw, "workspace list")
	if err != nil {
		return err
	}
	if err := requireKeys(m, "workspace list", "items", "next_cursor"); err != nil {
		return err
	}
	items, err := requireArray(m, "workspace list", "items")
	if err != nil {
		return err
	}
	for i, it := range items {
		o, err := objectKeys(it, fmt.Sprintf("workspace[%d]", i))
		if err != nil {
			return err
		}
		if err := requireKeys(o, "workspace", "id", "owner_id", "owner_name", "name", "status",
			"agent_status", "coder_url", "observed_at"); err != nil {
			return err
		}
	}
	return nil
}

func (s *Server) validateWorkspaceList(v *workspaceList, owner uuid.UUID) error {
	if len(v.Items) > 100 {
		return fmt.Errorf("%w: too many workspaces", errBadUpstream)
	}
	for i := range v.Items {
		it := &v.Items[i]
		if it.GPUReleaseSuggested {
			return fmt.Errorf("%w: workspace hint must be derived locally", errBadUpstream)
		}
		if it.OwnerID != owner {
			return fmt.Errorf("%w: foreign owner", errBadUpstream)
		}
		if it.ID == uuid.Nil || it.Name == "" || it.OwnerName == "" ||
			!wsStatuses[it.Status] || !agentStates[it.AgentStatus] || !validRFC3339(it.ObservedAt) {
			return fmt.Errorf("%w: workspace %d", errBadUpstream, i)
		}
		if err := s.validateOfficialURL(it.CoderURL); err != nil {
			return err
		}
	}
	if v.NextCursor != nil && (len(*v.NextCursor) == 0 || len(*v.NextCursor) > 1024) {
		return fmt.Errorf("%w: cursor", errBadUpstream)
	}
	return nil
}

func checkConnectionsPresence(raw json.RawMessage) error {
	m, err := objectKeys(raw, "connections")
	if err != nil {
		return err
	}
	if err := requireKeys(m, "connections", "workspace_id", "workspace_status", "coder_url", "observed_at", "items"); err != nil {
		return err
	}
	items, err := requireArray(m, "connections", "items")
	if err != nil {
		return err
	}
	for i, it := range items {
		o, err := objectKeys(it, fmt.Sprintf("connection[%d]", i))
		if err != nil {
			return err
		}
		if err := requireKeys(o, "connection", "kind", "status", "access_mode", "href", "command", "reason_code"); err != nil {
			return err
		}
	}
	return nil
}

func (s *Server) validateConnections(v *workspaceConnections, owner, ws uuid.UUID) error {
	if v.WorkspaceID != ws || !wsStatuses[v.WorkspaceStatus] || !validRFC3339(v.ObservedAt) {
		return fmt.Errorf("%w: workspace identity", errBadUpstream)
	}
	if err := s.validateOfficialURL(v.CoderURL); err != nil {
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
		if err := validateConnectionShape(c); err != nil {
			return err
		}
		if c.Href != nil {
			if err := s.validateConnectionURL(*c.Href); err != nil {
				return err
			}
		}
	}
	for _, k := range connKinds {
		if !seen[k] {
			return fmt.Errorf("%w: missing connection %s", errBadUpstream, k)
		}
	}
	// A stopped workspace cannot claim any connection is ready.
	if v.WorkspaceStatus == "stopped" || v.WorkspaceStatus == "deleted" ||
		v.WorkspaceStatus == "deleting" || v.WorkspaceStatus == "failed" {
		for i := range v.Items {
			if v.Items[i].Status == "ready" || v.Items[i].Status == "handoff" {
				return fmt.Errorf("%w: ready connection on an inactive workspace", errBadUpstream)
			}
		}
	}
	return nil
}

// validateConnectionShape enforces the status/access/href/command matrix from
// the frozen contract, so contradictory data fails closed.
func validateConnectionShape(c *connection) error {
	bad := func() error { return fmt.Errorf("%w: contradictory connection %s", errBadUpstream, c.Kind) }
	switch c.Status {
	case "ready":
		switch c.AccessMode {
		case "direct":
			if c.Href == nil || c.Command != nil {
				return bad()
			}
		case "instruction":
			if c.Command == nil || c.Href != nil || *c.Command == "" {
				return bad()
			}
		default:
			return bad()
		}
	case "handoff":
		if c.AccessMode != "coder_handoff" || c.Href == nil || c.Command != nil {
			return bad()
		}
	case "stopped", "starting", "not_configured", "unavailable":
		if c.AccessMode != "none" || c.Href != nil || c.Command != nil {
			return bad()
		}
		if c.ReasonCode == nil {
			return bad()
		}
	}
	return nil
}

// --- URL trust ---

// mainOrigin returns the configured public site and its explicit port, if any.
func (s *Server) mainOrigin() (*url.URL, bool) {
	if s.CoderAccessURL == nil || s.CoderAccessURL.Host == "" {
		return nil, false
	}
	return s.CoderAccessURL, true
}

func portMatches(got, want string) bool {
	if want == "" || want == "443" {
		return got == "" || got == "443"
	}
	return got == want
}

func hostUnder(host, base string) bool {
	host = strings.ToLower(host)
	base = strings.ToLower(base)
	return host == base || strings.HasSuffix(host, "."+base)
}

// validateOfficialURL accepts only the configured main origin.
func (s *Server) validateOfficialURL(raw string) error {
	if raw == "" || len(raw) > 4096 {
		return fmt.Errorf("%w: url", errBadUpstream)
	}
	u, err := url.Parse(raw)
	if err != nil || u.Scheme != "https" || u.User != nil || u.Host == "" {
		return fmt.Errorf("%w: url scheme", errBadUpstream)
	}
	main, ok := s.mainOrigin()
	if !ok {
		return fmt.Errorf("%w: no configured access URL", errBadUpstream)
	}
	if !strings.EqualFold(u.Hostname(), main.Hostname()) {
		return fmt.Errorf("%w: foreign host", errBadUpstream)
	}
	if !portMatches(u.Port(), main.Port()) {
		return fmt.Errorf("%w: unexpected port", errBadUpstream)
	}
	return nil
}

// validateConnectionURL accepts the main origin or an application host under
// the configured app wildcard. The app hostname is a separate, explicit trust
// root; it is never derived from the response URL.
func (s *Server) validateConnectionURL(raw string) error {
	if err := s.validateOfficialURL(raw); err == nil {
		return nil
	}
	u, err := url.Parse(raw)
	if err != nil || u.Scheme != "https" || u.User != nil || u.Host == "" {
		return fmt.Errorf("%w: url scheme", errBadUpstream)
	}
	if s.CoderAppHostname == "" {
		return fmt.Errorf("%w: no configured app hostname", errBadUpstream)
	}
	base := strings.TrimPrefix(strings.ToLower(s.CoderAppHostname), "*.")
	if !strings.HasSuffix(strings.ToLower(u.Hostname()), "."+base) || u.Hostname() == base {
		return fmt.Errorf("%w: foreign app host", errBadUpstream)
	}
	if u.Port() != "" && u.Port() != "443" {
		return fmt.Errorf("%w: unexpected app port", errBadUpstream)
	}
	return nil
}

func mapReaderError(err error) error {
	if errors.Is(err, coder.ErrNotFound) {
		return model.NewError(model.CodeNotFound, "the object was not found")
	}
	if errors.Is(err, coderaccess.ErrInvalidRequest) {
		return model.NewError(model.CodeValidationFailed, "the request input is not valid")
	}
	return modelUnavailable("the upstream resource data is unavailable")
}

// validateCoderURL keeps the earlier helper name used by review probes; it
// now applies the same main-origin plus app-wildcard rule.
func (s *Server) validateCoderURL(raw string) error {
	return s.validateConnectionURL(raw)
}
