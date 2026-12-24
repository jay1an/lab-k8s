package main

import (
	"lab.internal/lab-resources/internal/hardware"
	"time"
)

type Vector struct {
	CPUMillis   int64 `json:"cpu_millis"`
	MemoryBytes int64 `json:"memory_bytes"`
	GPUCards    int64 `json:"gpu_cards"`
}

type Usage struct {
	CPUMillis   int64 `json:"cpu_millis"`
	MemoryBytes int64 `json:"memory_bytes"`
}

type GPUAllocation struct {
	TrainingID    string `json:"training_id,omitempty"`
	Node          string `json:"node"`
	PodUID        string `json:"pod_uid"`
	Namespace     string `json:"namespace"`
	WorkspaceID   string `json:"workspace_id"`
	BuildID       string `json:"build_id"`
	ReservationID string `json:"reservation_id"`
	SpecRevision  string `json:"spec_revision"`
	GPUCards      int64  `json:"gpu_cards"`
}

type GPUDevice struct {
	Details          *hardware.Details `json:"details,omitempty"`
	Index            int               `json:"index"`
	UUID             string            `json:"uuid,omitempty"`
	Model            *string           `json:"model"`
	MemoryTotalBytes *int64            `json:"memory_total_bytes"`
	MemoryUsedBytes  *int64            `json:"memory_used_bytes"`
	Utilization      *float64          `json:"utilization_percent"`
	Allocation       string            `json:"allocation"`
	PoolID           *string           `json:"pool_id"`
	PermissionLabel  *string           `json:"permission_label"`
}

type SourceStatus struct {
	Status     string  `json:"status"`
	ObservedAt *string `json:"observed_at"`
	FreshUntil *string `json:"fresh_until"`
	ReasonCode *string `json:"reason_code"`
}

type Sources struct {
	Inventory    SourceStatus `json:"inventory"`
	Allocations  SourceStatus `json:"allocations"`
	Metrics      SourceStatus `json:"metrics"`
	GPUTelemetry SourceStatus `json:"gpu_telemetry"`
}

type GPUAssignmentPod struct {
	Namespace string `json:"namespace"`
	Name      string `json:"name"`
	UID       string `json:"uid"`
	Container string `json:"container"`
}

type GPUAssignmentItem struct {
	GPUUUID    string            `json:"gpu_uuid"`
	Allocation string            `json:"allocation"`
	Pod        *GPUAssignmentPod `json:"pod,omitempty"`
}

type GPUAssignment struct {
	ObservedAt *string             `json:"observed_at"`
	Status     string              `json:"status"`
	Items      []GPUAssignmentItem `json:"items"`
}

type Node struct {
	Name               string            `json:"name"`
	Role               string            `json:"role"`
	RoleNote           *string           `json:"role_note"`
	Labels             map[string]string `json:"labels"`
	Ready              *bool             `json:"ready"`
	Cordoned           bool              `json:"cordoned"`
	WorkspaceEligible  *bool             `json:"workspace_eligible"`
	Capacity           Vector            `json:"capacity"`
	Allocatable        Vector            `json:"allocatable"`
	Allocated          *Vector           `json:"allocated"`
	Remaining          *Vector           `json:"remaining"`
	Usage              *Usage            `json:"usage"`
	PhysicalGPUCount   *int              `json:"physical_gpu_count"`
	GPUDevicesComplete bool              `json:"gpu_devices_complete"`
	GPUPods            []GPUAllocation   `json:"gpu_pods,omitempty"`
	GPUDevices         []GPUDevice       `json:"gpu_devices"`
	GPUAssignment      *GPUAssignment    `json:"gpu_assignment,omitempty"`
	Sources            Sources           `json:"sources"`
}

type Summary struct {
	Scope             string  `json:"scope"`
	NodeCount         int     `json:"node_count"`
	ReadyNodeCount    int     `json:"ready_node_count"`
	EligibleNodeCount *int    `json:"eligible_node_count"`
	PhysicalGPUCount  *int    `json:"physical_gpu_count"`
	Capacity          Vector  `json:"capacity"`
	Allocatable       Vector  `json:"allocatable"`
	Allocated         *Vector `json:"allocated"`
	Remaining         *Vector `json:"remaining"`
	Usage             *Usage  `json:"usage"`
}

type Snapshot struct {
	GeneratedAt string  `json:"generated_at"`
	Sources     Sources `json:"sources"`
	Summary     Summary `json:"summary"`
	Nodes       []Node  `json:"nodes"`
}

func rfc3339(t time.Time) *string {
	if t.IsZero() {
		return nil
	}
	value := t.UTC().Format(time.RFC3339)
	return &value
}

func fresh(observed, nodeCreated, now time.Time, window time.Duration) bool {
	if observed.IsZero() {
		return false
	}
	if !nodeCreated.IsZero() && observed.Before(nodeCreated) {
		return false
	}
	return !observed.Before(now.Add(-window)) && !observed.After(now.Add(5*time.Second))
}

func status(state string, observed *time.Time, until *time.Time, reason string) SourceStatus {
	result := SourceStatus{Status: state}
	if observed != nil {
		result.ObservedAt = rfc3339(*observed)
	}
	if until != nil {
		result.FreshUntil = rfc3339(*until)
	}
	if reason != "" {
		result.ReasonCode = &reason
	}
	return result
}
