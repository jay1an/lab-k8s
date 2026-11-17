package main

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

func TestCollectorSampleIsReadableByResources(t *testing.T) {
	sampleJSON := `{"observedAt":"` + time.Now().UTC().Add(-5*time.Second).Format(time.RFC3339) +
		`","gpus":[{"index":0,"uuid":"GPU-1","model":"Tesla T4","utilization":0,"memoryUsedMiB":0,"memoryTotalMiB":15360,"allocation":"unknown"},` +
		`{"index":1,"uuid":"GPU-2","model":"Tesla T4","utilization":42,"memoryUsedMiB":2048,"memoryTotalMiB":15360,"allocation":"unknown"}]}`
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/api/v1/nodes":
			_, _ = w.Write([]byte(`{"items":[{"metadata":{"name":"lab-t4-01","creationTimestamp":"2026-11-01T00:00:00Z","labels":{"lab.example/role":"compute","lab.example/gpu-model":"Tesla-T4"}},"spec":{},"status":{"capacity":{"cpu":"8000m","memory":"32Gi","nvidia.com/gpu":"2"},"allocatable":{"cpu":"8000m","memory":"32Gi","nvidia.com/gpu":"2"},"conditions":[{"type":"Ready","status":"True"}]}}]}`))
		case "/api/v1/pods":
			_, _ = w.Write([]byte(`{"items":[]}`))
		case "/apis/metrics.k8s.io/v1beta1/nodes":
			_, _ = w.Write([]byte(`{"items":[]}`))
		case "/api/v1/namespaces/lab-resources/configmaps":
			payload, _ := json.Marshal(map[string]any{"items": []any{map[string]any{
				"metadata": map[string]any{"name": "lab-t4-01"},
				"data":     map[string]any{"sample": sampleJSON}}}})
			_, _ = w.Write(payload)
		}
	}))
	defer server.Close()
	cfg := testConfig(server.URL)
	cfg.telemetryNS = "lab-resources"
	snapshot, err := buildSnapshot(context.Background(), clientFor(t, server.URL), cfg, time.Now().UTC())
	if err != nil {
		t.Fatal(err)
	}
	node := snapshot.Nodes[0]
	if !node.GPUDevicesComplete || len(node.GPUDevices) != 2 {
		t.Fatalf("devices: %+v", node.GPUDevices)
	}
	if node.GPUDevices[0].Model == nil || *node.GPUDevices[0].Model != "Tesla T4" ||
		node.GPUDevices[0].MemoryTotalBytes == nil || *node.GPUDevices[0].MemoryTotalBytes != 15360*1024*1024 {
		t.Fatalf("card 0: %+v", node.GPUDevices[0])
	}
	if node.GPUDevices[0].Allocation != "unknown" {
		t.Fatalf("allocation should stay unknown: %+v", node.GPUDevices[0])
	}
}
