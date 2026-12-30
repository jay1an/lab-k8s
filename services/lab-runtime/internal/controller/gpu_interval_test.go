package controller

import (
	"encoding/json"
	"testing"
)

func TestWorkspaceGPUInterval(t *testing.T) {
	var pod map[string]any
	if err := json.Unmarshal([]byte(`{"spec":{"containers":[{"name":"sidecar"},{"name":"dev","resources":{"limits":{"nvidia.com/gpu":"2"}}}]},
       "status":{"containerStatuses":[{"name":"sidecar","state":{"running":{"startedAt":"2026-12-30T01:00:00Z"}}},
       {"name":"dev","state":{"running":{"startedAt":"2026-12-30T02:00:00Z"}}}]}}`), &pod); err != nil {
		t.Fatal(err)
	}
	if v := workspaceGPUInterval(pod, 2); v == nil || v.StartedAt.Hour() != 2 || v.FinishedAt != nil {
		t.Fatal(v)
	}
	if workspaceGPUInterval(pod, 1) != nil {
		t.Fatal("wrong card count")
	}
	status := nestedMap(pod, "status")
	items := asSlice(status["containerStatuses"])
	status["containerStatuses"] = append(items, items[1])
	if workspaceGPUInterval(pod, 2) != nil {
		t.Fatal("ambiguous duplicate")
	}
	status["containerStatuses"] = items[:1]
	if workspaceGPUInterval(pod, 2) != nil {
		t.Fatal("wrong container")
	}
}
