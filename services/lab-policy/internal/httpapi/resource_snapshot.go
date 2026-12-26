package httpapi

import (
	"context"
	"encoding/json"
	"fmt"
	"time"

	"lab.internal/lab-policy/internal/model"
)

// ResourceSnapshotReader is implemented by the lab resources service client.
type ResourceSnapshotReader interface {
	Snapshot(ctx context.Context) (json.RawMessage, error)
}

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
