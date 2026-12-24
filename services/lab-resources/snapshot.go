package main

import (
	"context"
	"encoding/json"
	"fmt"
	"sort"
	"strings"
	"time"
)

type config struct {
	listen            string
	readToken         string
	roleLabel         string
	gpuModelLabel     string
	gpuPoolLabel      string
	workspaceSelector map[string]string
	telemetryNS       string
	freshWindow       time.Duration
	timeout           time.Duration
	standardModels    map[string]bool
	premiumModels     map[string]bool
	permissionLabels  map[string]string
}

type sourceSet struct {
	nodes   nodeList
	pods    []pod
	metrics map[string]struct {
		usage Usage
		at    time.Time
	}
	telemetry    map[string]telemetrySample
	nodesErr     error
	podsErr      error
	metricsErr   error
	telemetryErr error
}

func gather(ctx context.Context, kube *kubeClient, cfg config) sourceSet {
	set := sourceSet{metrics: map[string]struct {
		usage Usage
		at    time.Time
	}{}, telemetry: map[string]telemetrySample{}}
	if nodes, err := kube.nodes(ctx); err != nil {
		set.nodesErr = err
	} else {
		set.nodes = nodes
	}
	if set.nodesErr == nil {
		if pods, err := kube.pods(ctx); err != nil {
			set.podsErr = err
		} else {
			set.pods = pods
		}
	} else {
		set.podsErr = fmt.Errorf("inventory unavailable")
	}
	var metrics metricList
	if err := kube.get(ctx, "/apis/metrics.k8s.io/v1beta1/nodes", &metrics); err != nil {
		set.metricsErr = err
	} else if metrics.Items == nil {
		set.metricsErr = fmt.Errorf("metrics list has no items field")
	} else {
		for _, item := range metrics.Items {
			cpu, okCPU := cpuMillis(item.Usage["cpu"])
			mem, okMem := memoryBytes(item.Usage["memory"])
			if !okCPU || !okMem {
				continue
			}
			set.metrics[item.Metadata.Name] = struct {
				usage Usage
				at    time.Time
			}{Usage{CPUMillis: cpu, MemoryBytes: mem}, item.Timestamp}
		}
	}
	list, err := kube.configmaps(ctx, cfg.telemetryNS)
	if err != nil {
		set.telemetryErr = err
	} else {
		for _, item := range list.Items {
			raw := item.Data["sample"]
			if len(raw) == 0 || len(raw) > 32<<10 {
				continue
			}
			var sample telemetrySample
			if json.Unmarshal([]byte(raw), &sample) != nil || len(sample.GPUs) > 64 {
				continue
			}
			set.telemetry[item.Metadata.Name] = sample
		}
	}
	return set
}

func selectorMatches(selector map[string]string, labels map[string]string) bool {
	for key, value := range selector {
		if labels[key] != value {
			return false
		}
	}
	return len(selector) > 0
}

func roleOf(labels map[string]string, label string) (string, *string) {
	switch labels[label] {
	case "compute":
		return "compute", nil
	case "control", "management":
		return "control", nil
	case "storage":
		return "storage", nil
	}
	note := "node does not declare a known lab role"
	return "other", &note
}

func isReady(conditions []struct {
	Type   string `json:"type"`
	Status string `json:"status"`
}) bool {
	for _, condition := range conditions {
		if condition.Type == "Ready" {
			return condition.Status == "True"
		}
	}
	return false
}

func buildSnapshot(ctx context.Context, kube *kubeClient, cfg config, now time.Time) (Snapshot, error) {
	set := gather(ctx, kube, cfg)
	if set.nodesErr != nil {
		return Snapshot{}, fmt.Errorf("node inventory: %w", set.nodesErr)
	}
	types := map[string]podResource{}
	if set.podsErr == nil {
		for _, item := range set.pods {
			if item.Spec.NodeName == "" || item.Status.Phase == "Succeeded" || item.Status.Phase == "Failed" {
				continue
			}
			requests, ok := effectiveRequests(item)
			if !ok {
				set.podsErr = fmt.Errorf("invalid requests")
				break
			}
			current := types[item.Spec.NodeName]
			types[item.Spec.NodeName] = current.add(requests)
		}
	}
	gpuPods := map[string][]GPUAllocation{}
	if set.podsErr == nil {
		for _, item := range set.pods {
			if item.Spec.NodeName == "" || item.Status.Phase == "Succeeded" || item.Status.Phase == "Failed" {
				continue
			}
			requests, ok := effectiveRequests(item)
			if !ok || requests.GPU <= 0 {
				continue
			}
			l := item.Metadata.Labels
			if l["lab.example/managed-by"] == "lab-runtime" && item.Metadata.UID != "" &&
				l["app"] == "lab-training" && l["lab.example/training-phase"] == "train" && l["lab.example/training-id"] != "" && l["lab.example/workspace-id"] == "" {
				gpuPods[item.Spec.NodeName] = append(gpuPods[item.Spec.NodeName], GPUAllocation{
					Node: item.Spec.NodeName, PodUID: item.Metadata.UID, Namespace: item.Metadata.Namespace,
					TrainingID: l["lab.example/training-id"], GPUCards: requests.GPU})
				continue
			}
			if l["lab.example/managed-by"] != "lab-runtime" || item.Metadata.UID == "" ||
				l["lab.example/workspace-id"] == "" || l["lab.example/build-id"] == "" ||
				l["lab.example/reservation-id"] == "" || l["lab.example/spec-revision"] == "" {
				continue
			}
			gpuPods[item.Spec.NodeName] = append(gpuPods[item.Spec.NodeName], GPUAllocation{
				Node: item.Spec.NodeName, PodUID: item.Metadata.UID, Namespace: item.Metadata.Namespace,
				WorkspaceID: l["lab.example/workspace-id"], BuildID: l["lab.example/build-id"],
				ReservationID: l["lab.example/reservation-id"], SpecRevision: l["lab.example/spec-revision"],
				GPUCards: requests.GPU})
		}
	}
	freshUntil := now.Add(cfg.freshWindow)
	result := Snapshot{GeneratedAt: now.UTC().Format(time.RFC3339), Nodes: []Node{}}
	compute := 0
	gpuFreshCount, gpuStaleCount := 0, 0
	metricFreshCount, metricStaleCount := 0, 0
	var gpuObserved, gpuUntil, metricObserved, metricUntil time.Time
	trackEarliest := func(target *time.Time, value time.Time) {
		if value.IsZero() {
			return
		}
		if target.IsZero() || value.Before(*target) {
			*target = value
		}
	}
	inventoryStatus := status("fresh", &now, &freshUntil, "")
	allocStatus := status("fresh", &now, &freshUntil, "")
	if set.podsErr != nil {
		allocStatus = status("unavailable", nil, nil, "source_error")
	}
	metricsStatus := status("fresh", &now, &freshUntil, "")
	if set.metricsErr != nil {
		metricsStatus = status("unavailable", nil, nil, "source_error")
	}
	telemetryStatus := status("fresh", nil, nil, "")
	if set.telemetryErr != nil {
		telemetryStatus = status("unavailable", nil, nil, "source_error")
	}
	anyFresh, anyStale := false, false
	var sumCapacity, sumAllocatable Vector
	allocatedKnown, usageKnown, physicalKnown := true, true, true
	var sumAllocated, sumUsage Vector
	var sumPhysical int

	for _, item := range set.nodes.Items {
		labels := item.Metadata.Labels
		role, roleNote := roleOf(labels, cfg.roleLabel)
		readyValue := isReady(item.Status.Conditions)
		cordoned := item.Spec.Unschedulable
		eligible := role == "compute" && selectorMatches(cfg.workspaceSelector, labels)
		node := Node{
			Name: item.Metadata.Name, Role: role, RoleNote: roleNote, Labels: labels, Ready: &readyValue,
			Cordoned: cordoned, WorkspaceEligible: &eligible, GPUDevices: []GPUDevice{},
		}
		if cpu, ok := cpuMillis(item.Status.Capacity["cpu"]); ok {
			node.Capacity.CPUMillis = cpu
		}
		if mem, ok := memoryBytes(item.Status.Capacity["memory"]); ok {
			node.Capacity.MemoryBytes = mem
		}
		if gpu, ok := parseInt(item.Status.Capacity["nvidia.com/gpu"]); ok {
			node.Capacity.GPUCards = gpu
		}
		if cpu, ok := cpuMillis(item.Status.Allocatable["cpu"]); ok {
			node.Allocatable.CPUMillis = cpu
		}
		if mem, ok := memoryBytes(item.Status.Allocatable["memory"]); ok {
			node.Allocatable.MemoryBytes = mem
		}
		if gpu, ok := parseInt(item.Status.Allocatable["nvidia.com/gpu"]); ok {
			node.Allocatable.GPUCards = gpu
		}
		if pods := gpuPods[item.Metadata.Name]; len(pods) > 0 {
			node.GPUPods = pods
		}
		node.Sources.Inventory = inventoryStatus
		node.Sources.Allocations = allocStatus
		node.Sources.Metrics = metricsStatus
		if set.podsErr == nil {
			used := types[item.Metadata.Name]
			allocated := Vector{CPUMillis: used.CPU, MemoryBytes: used.Memory, GPUCards: used.GPU}
			remaining := Vector{
				CPUMillis:   maxInt(node.Allocatable.CPUMillis-allocated.CPUMillis, 0),
				MemoryBytes: maxInt(node.Allocatable.MemoryBytes-allocated.MemoryBytes, 0),
				GPUCards:    maxInt(node.Allocatable.GPUCards-allocated.GPUCards, 0),
			}
			node.Allocated, node.Remaining = &allocated, &remaining
		}
		if set.metricsErr == nil {
			if metric, ok := set.metrics[item.Metadata.Name]; ok {
				until := metric.at.Add(cfg.freshWindow)
				if fresh(metric.at, item.Metadata.CreationTimestamp, now, cfg.freshWindow) {
					node.Usage = &metric.usage
					node.Sources.Metrics = status("fresh", &metric.at, &until, "")
				} else {
					node.Sources.Metrics = status("stale", &metric.at, nil, "expired")
				}
			} else {
				node.Sources.Metrics = status("unknown", nil, nil, "not_collected")
			}
		}
		// GPU evidence: only device telemetry proves per-card facts.
		sample, hasSample := set.telemetry[item.Metadata.Name]
		observed := sample.ObservedAt
		sampleFresh := hasSample && fresh(observed, item.Metadata.CreationTimestamp, now, cfg.freshWindow)
		gpuSource := status("unknown", nil, nil, "not_collected")
		if hasSample {
			gpuSource = status("stale", &observed, nil, "expired")
			if sampleFresh {
				until := observed.Add(cfg.freshWindow)
				gpuSource = status("fresh", &observed, &until, "")
				anyFresh = true
			} else {
				anyStale = true
			}
		} else if set.telemetryErr == nil {
			gpuSource = status("unknown", nil, nil, "not_collected")
		}
		node.Sources.GPUTelemetry = gpuSource
		if sample.GPUAssignment != nil && sample.GPUAssignment.Status != "" {
			assignment := GPUAssignment{Status: sample.GPUAssignment.Status}
			if sample.GPUAssignment.ObservedAt != "" {
				value := sample.GPUAssignment.ObservedAt
				assignment.ObservedAt = &value
			}
			seen := map[string]bool{}
			valid := true
			for _, item := range sample.GPUAssignment.Items {
				if item.GPUUUID == "" || seen[item.GPUUUID] {
					valid = false
					continue
				}
				seen[item.GPUUUID] = true
				entry := GPUAssignmentItem{GPUUUID: item.GPUUUID, Allocation: item.Allocation}
				switch item.Allocation {
				case "allocated", "unallocated":
				default:
					entry.Allocation = "unknown"
				}
				if item.Pod != nil && item.Pod.UID != "" && item.Pod.Namespace != "" && item.Pod.Name != "" && entry.Allocation == "allocated" {
					entry.Pod = &GPUAssignmentPod{Namespace: item.Pod.Namespace, Name: item.Pod.Name,
						UID: item.Pod.UID, Container: item.Pod.Container}
				} else if entry.Allocation == "allocated" {
					entry.Allocation = "unknown"
				}
				assignment.Items = append(assignment.Items, entry)
			}
			if !valid {
				assignment.Status = "unknown"
				for i := range assignment.Items {
					assignment.Items[i].Allocation = "unknown"
					assignment.Items[i].Pod = nil
				}
			}
			node.GPUAssignment = &assignment
		}
		if !sampleFresh {
			count := int(node.Allocatable.GPUCards)
			for index := 0; index < count; index++ {
				device := GPUDevice{Index: index, Allocation: "unknown"}
				if model := labels[cfg.gpuModelLabel]; model != "" {
					value := model
					device.Model = &value
				}
				device.PoolID = poolFor(device.Model, cfg, labels)
				device.PermissionLabel = permissionFor(item.Metadata.Name, cfg)
				node.GPUDevices = append(node.GPUDevices, device)
			}
			node.GPUDevicesComplete = false
			if role == "compute" {
				physicalKnown = false
			}
		} else {
			physical := len(sample.GPUs)
			seen := map[int]bool{}
			complete := true
			for _, gpu := range sample.GPUs {
				if gpu.Index < 0 || gpu.Index > 63 || seen[gpu.Index] {
					complete = false
					continue
				}
				seen[gpu.Index] = true
				device := GPUDevice{Index: gpu.Index, UUID: gpu.UUID, Details: gpu.Details.Clean()}
				model := gpu.Model
				if model == "" {
					model = labels[cfg.gpuModelLabel]
				}
				if model != "" {
					device.Model = &model
				}
				total := int64(gpu.MemoryTotal) * 1024 * 1024
				used := int64(gpu.MemoryUsed) * 1024 * 1024
				device.MemoryTotalBytes = &total
				device.MemoryUsedBytes = &used
				if gpu.Utilization != nil {
					util := float64(*gpu.Utilization)
					if util >= 0 && util <= 100 {
						device.Utilization = &util
					}
				}
				switch strings.ToLower(strings.TrimSpace(gpu.Allocation)) {
				case "allocated":
					device.Allocation = "allocated"
				case "unallocated":
					device.Allocation = "unallocated"
				default:
					device.Allocation = "unknown"
				}
				device.PoolID = poolFor(device.Model, cfg, labels)
				device.PermissionLabel = permissionFor(item.Metadata.Name, cfg)
				node.GPUDevices = append(node.GPUDevices, device)
			}
			// Physical hardware and device-plugin capacity are separate facts:
			// fewer allocatable cards (unhealthy device) must not erase a card
			// that the telemetry still reports.
			node.GPUDevicesComplete = complete && physical > 0 &&
				physical >= int(node.Allocatable.GPUCards)
			if node.GPUDevicesComplete {
				node.PhysicalGPUCount = &physical
				if role == "compute" {
					gpuFreshCount++
					trackEarliest(&gpuObserved, observed)
					trackEarliest(&gpuUntil, observed.Add(cfg.freshWindow))
				}
			} else if role == "compute" {
				physicalKnown = false
			}
		}
		result.Nodes = append(result.Nodes, node)
		if role == "compute" {
			compute++
			if node.Sources.Metrics.Status == "fresh" {
				metricFreshCount++
				if metric, ok := set.metrics[item.Metadata.Name]; ok {
					trackEarliest(&metricObserved, metric.at)
					trackEarliest(&metricUntil, metric.at.Add(cfg.freshWindow))
				}
			} else if node.Sources.Metrics.Status == "stale" {
				metricStaleCount++
				if metric, ok := set.metrics[item.Metadata.Name]; ok {
					trackEarliest(&metricObserved, metric.at)
				}
			}
			if role == "compute" && !sampleFresh && hasSample {
				gpuStaleCount++
				trackEarliest(&gpuObserved, observed)
			}
			sumCapacity = addVector(sumCapacity, node.Capacity)
			sumAllocatable = addVector(sumAllocatable, node.Allocatable)
			if node.Allocated == nil {
				allocatedKnown = false
			} else {
				sumAllocated = addVector(sumAllocated, *node.Allocated)
			}
			if node.Usage == nil {
				usageKnown = false
			} else {
				sumUsage.CPUMillis += node.Usage.CPUMillis
				sumUsage.MemoryBytes += node.Usage.MemoryBytes
			}
			if node.PhysicalGPUCount == nil {
				physicalKnown = false
			} else {
				sumPhysical += *node.PhysicalGPUCount
			}
		}
	}
	sort.Slice(result.Nodes, func(i, j int) bool { return result.Nodes[i].Name < result.Nodes[j].Name })
	if compute == 0 {
		allocatedKnown, usageKnown, physicalKnown = false, false, false
	}
	eligible := 0
	readyCount := 0
	for _, node := range result.Nodes {
		if node.Role == "compute" {
			if node.Ready != nil && *node.Ready {
				readyCount++
			}
			if node.WorkspaceEligible != nil && *node.WorkspaceEligible {
				eligible++
			}
		}
	}
	summary := Summary{Scope: "compute", NodeCount: compute, ReadyNodeCount: readyCount,
		Capacity: sumCapacity, Allocatable: sumAllocatable}
	value := eligible
	summary.EligibleNodeCount = &value
	if allocatedKnown {
		summary.Allocated = &sumAllocated
		remaining := Vector{
			CPUMillis:   maxInt(sumAllocatable.CPUMillis-sumAllocated.CPUMillis, 0),
			MemoryBytes: maxInt(sumAllocatable.MemoryBytes-sumAllocated.MemoryBytes, 0),
			GPUCards:    maxInt(sumAllocatable.GPUCards-sumAllocated.GPUCards, 0),
		}
		summary.Remaining = &remaining
	}
	if usageKnown {
		summary.Usage = &Usage{CPUMillis: sumUsage.CPUMillis, MemoryBytes: sumUsage.MemoryBytes}
	}
	if physicalKnown {
		summary.PhysicalGPUCount = &sumPhysical
	}
	switch {
	case set.telemetryErr != nil:
		telemetryStatus = status("unavailable", nil, nil, "source_error")
	case compute == 0:
		telemetryStatus = status("unknown", nil, nil, "not_applicable")
	case gpuFreshCount == compute:
		observed, until := gpuObserved, gpuUntil
		telemetryStatus = status("fresh", &observed, &until, "")
	case gpuFreshCount > 0:
		observed := gpuObserved
		telemetryStatus = status("stale", &observed, nil, "incomplete")
	case gpuStaleCount > 0:
		observed := gpuObserved
		telemetryStatus = status("stale", &observed, nil, "expired")
	default:
		telemetryStatus = status("unknown", nil, nil, "not_collected")
	}
	if set.metricsErr != nil {
		metricsStatus = status("unavailable", nil, nil, "source_error")
	} else if compute == 0 {
		metricsStatus = status("unknown", nil, nil, "not_applicable")
	} else if metricFreshCount == compute {
		observed, until := metricObserved, metricUntil
		metricsStatus = status("fresh", &observed, &until, "")
	} else if metricFreshCount > 0 {
		observed := metricObserved
		metricsStatus = status("unknown", &observed, nil, "incomplete")
	} else if metricStaleCount > 0 {
		observed := metricObserved
		metricsStatus = status("stale", &observed, nil, "expired")
	} else {
		metricsStatus = status("unknown", nil, nil, "not_collected")
	}
	_ = physicalKnown
	_ = anyFresh
	_ = anyStale
	result.Sources = Sources{Inventory: inventoryStatus, Allocations: allocStatus,
		Metrics: metricsStatus, GPUTelemetry: telemetryStatus}
	result.Summary = summary
	return result, nil
}

func addVector(a, b Vector) Vector {
	return Vector{CPUMillis: a.CPUMillis + b.CPUMillis, MemoryBytes: a.MemoryBytes + b.MemoryBytes, GPUCards: a.GPUCards + b.GPUCards}
}

func poolFor(model *string, cfg config, labels map[string]string) *string {
	if label := labels[cfg.gpuPoolLabel]; label == "gpu-premium" || label == "gpu-standard" {
		return &label
	}
	if model == nil {
		return nil
	}
	if cfg.standardModels[*model] {
		value := "gpu-standard"
		return &value
	}
	if cfg.premiumModels[*model] {
		value := "gpu-premium"
		return &value
	}
	return nil
}

func permissionFor(node string, cfg config) *string {
	if value, ok := cfg.permissionLabels[node]; ok && value != "" && len(value) <= 40 {
		return &value
	}
	return nil
}

func parseSelector(raw string) (map[string]string, error) {
	result := map[string]string{}
	for _, part := range strings.Split(raw, ",") {
		part = strings.TrimSpace(part)
		if part == "" {
			continue
		}
		key, value, ok := strings.Cut(part, "=")
		key, value = strings.TrimSpace(key), strings.TrimSpace(value)
		if !ok || key == "" || value == "" || len(result) >= 16 {
			return nil, fmt.Errorf("workspace selector must be k=v pairs")
		}
		result[key] = value
	}
	if len(result) == 0 {
		return nil, fmt.Errorf("workspace selector must not be empty")
	}
	return result, nil
}
