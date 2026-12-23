package controller

import (
	"strconv"

	"lab.example.org/lab-runtime/internal/project"
)

// objectWorkspaceID reads the trusted workspace label from a pod or from the
// controller's Pod template. The real template puts app/workspace at the top
// level and keeps lab.example/workspace-id in spec.template.metadata.labels.
func objectWorkspaceID(object map[string]any) string {
	spec := nestedMap(object, "spec")
	jobTemplate := nestedMap(nestedMap(nestedMap(spec, "jobTemplate"), "spec"), "template")
	paths := []map[string]any{
		nestedMap(nestedMap(object, "metadata"), "labels"),
		nestedMap(nestedMap(nestedMap(spec, "template"), "metadata"), "labels"),
		nestedMap(nestedMap(jobTemplate, "metadata"), "labels"),
	}
	found := ""
	for _, labels := range paths {
		id, _ := labels[project.WorkspaceIDLabel].(string)
		if id == "" {
			continue
		}
		if found != "" && found != id {
			// Conflicting trusted labels cannot be attributed; treat as unknown.
			return ""
		}
		found = id
	}
	return found
}

// identity is the trusted build identity carried on a managed pod.
type identity struct {
	BuildID       string
	ReservationID string
	SpecRevision  int64
}

// identityFromLabels reads and validates the protected labels. A pod that lacks
// them predates round four or was created outside the gate; it is not evidence.
func identityFromLabels(labels map[string]any) (identity, bool) {
	buildID, _ := labels["lab.example/build-id"].(string)
	reservationID, _ := labels["lab.example/reservation-id"].(string)
	revisionRaw, _ := labels["lab.example/spec-revision"].(string)
	if buildID == "" || reservationID == "" || revisionRaw == "" {
		return identity{}, false
	}
	revision, err := strconv.ParseInt(revisionRaw, 10, 64)
	if err != nil || revision < 1 {
		return identity{}, false
	}
	return identity{BuildID: buildID, ReservationID: reservationID, SpecRevision: revision}, true
}

func podState(pod map[string]any) string {
	meta := nestedMap(pod, "metadata")
	if meta["deletionTimestamp"] != nil {
		return "running" // terminating pods still hold capacity
	}
	phase, _ := nestedMap(pod, "status")["phase"].(string)
	switch phase {
	case "Running":
		return "running"
	case "Pending":
		return "pending"
	case "Succeeded":
		return "succeeded"
	case "Failed":
		return "failed"
	case "":
		return "unknown"
	default:
		return "unknown"
	}
}

func podCPU(pod map[string]any) int64 {
	return sumContainers(pod, func(requests map[string]any) int64 {
		value, _ := project.ParseMilliCPU(stringOf(requests["cpu"]))
		return value
	})
}

func podMemory(pod map[string]any) int64 {
	return sumContainers(pod, func(requests map[string]any) int64 {
		value, _ := project.ParseMemoryBytes(stringOf(requests["memory"]))
		return value
	})
}

func podGPU(pod map[string]any) int {
	spec := nestedMap(pod, "spec")
	total := 0
	for _, item := range asSlice(spec["containers"]) {
		container, ok := item.(map[string]any)
		if !ok {
			continue
		}
		limits := nestedMap(nestedMap(container, "resources"), "limits")
		total += intOf(limits["nvidia.com/gpu"])
	}
	return total
}

func sumContainers(pod map[string]any, value func(map[string]any) int64) int64 {
	spec := nestedMap(pod, "spec")
	var total int64
	for _, item := range asSlice(spec["containers"]) {
		container, ok := item.(map[string]any)
		if !ok {
			continue
		}
		total += value(nestedMap(nestedMap(container, "resources"), "requests"))
	}
	return total
}

func asSlice(v any) []any {
	items, _ := v.([]any)
	return items
}

func stringOf(v any) string {
	s, _ := v.(string)
	return s
}

func intOf(v any) int {
	switch value := v.(type) {
	case string:
		parsed, err := strconv.Atoi(value)
		if err != nil {
			return 0
		}
		return parsed
	case float64:
		return int(value)
	}
	return 0
}

func nestedMap(obj map[string]any, key string) map[string]any {
	if v, ok := obj[key].(map[string]any); ok {
		return v
	}
	return map[string]any{}
}
