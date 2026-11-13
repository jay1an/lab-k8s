package labcluster

import (
	"context"
	"encoding/json"
	"time"
)

const TelemetryNamespace = "lab-coder-telemetry"

type NodeTelemetry struct {
	ObservedAt time.Time `json:"observedAt"`
	Disks      []Disk    `json:"disks,omitempty"`
	GPUs       []GPU     `json:"gpus,omitempty"`
}

type Disk struct {
	Role           string `json:"role"`
	Medium         string `json:"medium"`
	CapacityBytes  uint64 `json:"capacityBytes"`
	UsedBytes      uint64 `json:"usedBytes"`
	AvailableBytes uint64 `json:"availableBytes"`
}

type GPU struct {
	Index       int    `json:"index"`
	Model       string `json:"model"`
	Utilization *int   `json:"utilization,omitempty"`
	MemoryUsed  uint64 `json:"memoryUsedMiB"`
	MemoryTotal uint64 `json:"memoryTotalMiB"`
	Allocation  string `json:"allocation"`
}

func fresh(observed, created, now time.Time) bool {
	return !observed.IsZero() && !observed.Before(created) &&
		!observed.Before(now.Add(-maxSampleAge)) && !observed.After(now.Add(5*time.Second))
}

func (r *Reader) telemetry(ctx context.Context) map[string]NodeTelemetry {
	list, err := fetch[struct {
		Metadata struct {
			Name string `json:"name"`
		} `json:"metadata"`
		Data map[string]string `json:"data"`
	}](ctx, r, "/api/v1/namespaces/"+TelemetryNamespace+"/configmaps?labelSelector=app%3Dcoder-node-telemetry&limit=200")
	if err != nil {
		return nil
	}
	result := make(map[string]NodeTelemetry, len(list))
	for _, item := range list {
		var sample NodeTelemetry
		if len(item.Data["sample"]) <= 32<<10 &&
			json.Unmarshal([]byte(item.Data["sample"]), &sample) == nil &&
			len(sample.Disks) <= 2 && len(sample.GPUs) <= 64 {
			result[item.Metadata.Name] = sample
		}
	}
	return result
}
