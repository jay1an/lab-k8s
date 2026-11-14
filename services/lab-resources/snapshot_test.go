package main

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strconv"
	"testing"
	"time"
)

const nodesJSON = `{"items":[
 {"metadata":{"name":"lab-t4-01","creationTimestamp":"2026-11-01T00:00:00Z","labels":{"lab.example/role":"compute","lab.example/gpu-model":"Tesla-T4"}},
  "spec":{"unschedulable":false},
  "status":{"capacity":{"cpu":"8000m","memory":"32Gi","nvidia.com/gpu":"2"},"allocatable":{"cpu":"7800m","memory":"30Gi","nvidia.com/gpu":"2"},
   "conditions":[{"type":"Ready","status":"True"}]}},
 {"metadata":{"name":"lab-control-01","creationTimestamp":"2026-11-01T00:00:00Z","labels":{"lab.example/role":"management"}},
  "spec":{"unschedulable":false},
  "status":{"capacity":{"cpu":"16000m","memory":"64Gi"},"allocatable":{"cpu":"15000m","memory":"60Gi"},
   "conditions":[{"type":"Ready","status":"True"}]}}]}`

const podsPage1 = `{"metadata":{"continue":"next"},"items":[
 {"metadata":{"name":"w1","namespace":"coder-u-a"},"spec":{"nodeName":"lab-t4-01",
  "containers":[{"name":"c","resources":{"requests":{"cpu":"1000m","memory":"2Gi","nvidia.com/gpu":"1"}}}],
  "initContainers":[{"name":"init","resources":{"requests":{"cpu":"2000m","memory":"4Gi"}}}],
  "overhead":{"cpu":"100m","memory":"64Mi"}},
  "status":{"phase":"Running"}},
 {"metadata":{"name":"pending"},"spec":{"nodeName":"","containers":[{"name":"c","resources":{"requests":{"cpu":"4000m","memory":"8Gi"}}}]},"status":{"phase":"Pending"}}]}`

const podsPage2 = `{"metadata":{},"items":[
 {"metadata":{"name":"w2","namespace":"coder-u-b"},"spec":{"nodeName":"lab-t4-01",
  "containers":[{"name":"c","resources":{"requests":{"cpu":"500m","memory":"1Gi"}}}],
  "initContainers":[{"name":"sidecar","restartPolicy":"Always","resources":{"requests":{"cpu":"250m","memory":"256Mi"}}}]},
  "status":{"phase":"Running"}}]}`

const metricsJSON = `{"items":[{"metadata":{"name":"lab-t4-01"},"usage":{"cpu":"2500m","memory":"6Gi"},"timestamp":"2026-11-14T04:00:00Z"}]}`

func telemetry(observed string, allocated string, util int) string {
	return `{"items":[{"metadata":{"name":"lab-t4-01"},"data":{"sample":"{\"observedAt\":\"` + observed +
		`\",\"gpus\":[{\"index\":0,\"model\":\"Tesla-T4\",\"utilization\":` + itoa(util) +
		`,\"memoryUsedMiB\":0,\"memoryTotalMiB\":15360,\"allocation\":\"` + allocated +
		`\"},{\"index\":1,\"model\":\"Tesla-T4\",\"utilization\":0,\"memoryUsedMiB\":1024,\"memoryTotalMiB\":15360,\"allocation\":\"allocated\"}]}"}}]}`
}

func itoa(value int) string { return strconv.Itoa(value) }

func fakeCluster(t *testing.T) *httptest.Server {
	mux := http.NewServeMux()
	mux.HandleFunc("/api/v1/nodes", func(w http.ResponseWriter, _ *http.Request) { _, _ = w.Write([]byte(nodesJSON)) })
	mux.HandleFunc("/api/v1/pods", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Query().Get("continue") == "next" {
			_, _ = w.Write([]byte(podsPage2))
			return
		}
		_, _ = w.Write([]byte(podsPage1))
	})
	mux.HandleFunc("/apis/metrics.k8s.io/v1beta1/nodes", func(w http.ResponseWriter, _ *http.Request) { _, _ = w.Write([]byte(metricsJSON)) })
	mux.HandleFunc("/api/v1/namespaces/lab-coder-telemetry/configmaps", func(w http.ResponseWriter, _ *http.Request) {
		observed := time.Now().UTC().Add(-10 * time.Second).Format(time.RFC3339)
		_, _ = w.Write([]byte(telemetry(observed, "allocated", 0)))
	})
	return httptest.NewServer(mux)
}

func testConfig(serverURL string) config {
	return config{
		readToken: "test-read-token-0123456789abcdef", roleLabel: "lab.example/role",
		gpuModelLabel: "lab.example/gpu-model", gpuPoolLabel: "lab.example/gpu-pool",
		workspaceSelector: map[string]string{"lab.example/role": "compute"},
		telemetryNS:       "lab-coder-telemetry", freshWindow: 5 * time.Minute, timeout: 2 * time.Second,
		standardModels: map[string]bool{"Tesla-T4": true}, premiumModels: map[string]bool{},
		permissionLabels: map[string]string{"lab-t4-01": "gpu-standard"},
	}
}

func clientFor(t *testing.T, serverURL string) *kubeClient {
	t.Helper()
	dir := t.TempDir()
	token := filepath.Join(dir, "token")
	if err := os.WriteFile(token, []byte("sa-token"), 0o600); err != nil {
		t.Fatal(err)
	}
	kube, err := newKubeClient(serverURL, token, "", 5*time.Second)
	if err != nil {
		t.Fatal(err)
	}
	return kube
}

func TestSnapshotAggregatesPodsPaginationAndDevices(t *testing.T) {
	server := fakeCluster(t)
	defer server.Close()
	snapshot, err := buildSnapshot(context.Background(), clientFor(t, server.URL), testConfig(server.URL), time.Now().UTC())
	if err != nil {
		t.Fatal(err)
	}
	if len(snapshot.Nodes) != 2 || snapshot.Nodes[0].Name != "lab-control-01" {
		t.Fatalf("nodes: %+v", snapshot.Nodes)
	}
	compute := snapshot.Nodes[1]
	if compute.Role != "compute" || compute.WorkspaceEligible == nil || !*compute.WorkspaceEligible {
		t.Fatalf("compute node role/eligibility: %+v", compute)
	}
	// w1: max(app 1000m, regular init 2000m) + overhead 100m = 2100m
	// w2: app 500m + restartable sidecar 250m = 750m; unbound pending is ignored
	if compute.Allocated == nil || compute.Allocated.CPUMillis != 2850 {
		t.Fatalf("allocated cpu: %+v", compute.Allocated)
	}
	if compute.Allocated.GPUCards != 1 {
		t.Fatalf("allocated gpus: %+v", compute.Allocated)
	}
	if snapshot.Summary.Allocated == nil || snapshot.Summary.Allocated.CPUMillis != 2850 {
		t.Fatalf("summary: %+v", snapshot.Summary)
	}
	if len(compute.GPUDevices) != 2 || !compute.GPUDevicesComplete {
		t.Fatalf("gpu devices: %+v", compute.GPUDevices)
	}
	first := compute.GPUDevices[0]
	if first.Allocation != "allocated" || first.Utilization == nil || *first.Utilization != 0 {
		t.Fatalf("allocated-but-idle card wrong: %+v", first)
	}
	if first.MemoryTotalBytes == nil || *first.MemoryTotalBytes != 15360*1024*1024 {
		t.Fatalf("memory total: %+v", first.MemoryTotalBytes)
	}
	if first.Model == nil || *first.Model != "Tesla-T4" || first.PoolID == nil || *first.PoolID != "gpu-standard" {
		t.Fatalf("model/pool: %+v", first)
	}
	control := snapshot.Nodes[0]
	if control.Role != "control" || control.Allocated == nil || control.Allocated.CPUMillis != 0 {
		t.Fatalf("control node allocation view: %+v", control)
	}
	if control.Capacity.CPUMillis != 16000 {
		t.Fatalf("cpu capacity must be millicores: %+v", control.Capacity)
	}
	if snapshot.Summary.NodeCount != 1 || snapshot.Summary.PhysicalGPUCount == nil || *snapshot.Summary.PhysicalGPUCount != 2 {
		t.Fatalf("summary: %+v", snapshot.Summary)
	}
}

func TestSnapshotDegradesWhenPodsFail(t *testing.T) {
	mux := http.NewServeMux()
	mux.HandleFunc("/api/v1/nodes", func(w http.ResponseWriter, _ *http.Request) { _, _ = w.Write([]byte(nodesJSON)) })
	mux.HandleFunc("/api/v1/pods", func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(http.StatusForbidden) })
	mux.HandleFunc("/apis/metrics.k8s.io/v1beta1/nodes", func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(http.StatusForbidden) })
	mux.HandleFunc("/api/v1/namespaces/lab-coder-telemetry/configmaps", func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(http.StatusForbidden) })
	server := httptest.NewServer(mux)
	defer server.Close()
	snapshot, err := buildSnapshot(context.Background(), clientFor(t, server.URL), testConfig(server.URL), time.Now().UTC())
	if err != nil {
		t.Fatal(err)
	}
	if snapshot.Sources.Allocations.Status != "unavailable" || snapshot.Summary.Allocated != nil {
		t.Fatalf("allocation failure must be unknown: %+v", snapshot.Summary)
	}
	if snapshot.Sources.Metrics.Status != "unavailable" || snapshot.Summary.Usage != nil {
		t.Fatalf("metrics failure must be unknown: %+v", snapshot.Summary)
	}
}

func TestInventoryFailureIs503AndAuthIsRequired(t *testing.T) {
	mux := http.NewServeMux()
	mux.HandleFunc("/api/v1/nodes", func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(http.StatusInternalServerError) })
	server := httptest.NewServer(mux)
	defer server.Close()
	cfg := testConfig(server.URL)
	logger := testLogger()
	handler := handler(clientFor(t, server.URL), cfg, logger)
	request := httptest.NewRequest(http.MethodGet, "/internal/v1/resources/snapshot", nil)
	response := httptest.NewRecorder()
	handler.ServeHTTP(response, request)
	if response.Code != http.StatusForbidden {
		t.Fatalf("unauthenticated request: %d", response.Code)
	}
	request = httptest.NewRequest(http.MethodGet, "/internal/v1/resources/snapshot", nil)
	request.Header.Set("Authorization", "Bearer "+cfg.readToken)
	response = httptest.NewRecorder()
	handler.ServeHTTP(response, request)
	if response.Code != http.StatusServiceUnavailable {
		t.Fatalf("inventory failure: %d", response.Code)
	}
}

func TestSnapshotJSONHasNoPrivateFields(t *testing.T) {
	server := fakeCluster(t)
	defer server.Close()
	snapshot, err := buildSnapshot(context.Background(), clientFor(t, server.URL), testConfig(server.URL), time.Now().UTC())
	if err != nil {
		t.Fatal(err)
	}
	body, err := json.Marshal(snapshot)
	if err != nil {
		t.Fatal(err)
	}
	for _, forbidden := range []string{"coder-u-a", "10.0.0", "GPU-", "namespace"} {
		if string(body) != "" && contains(string(body), forbidden) {
			t.Fatalf("snapshot leaks %q: %s", forbidden, body)
		}
	}
}

func contains(haystack, needle string) bool {
	for i := 0; i+len(needle) <= len(haystack); i++ {
		if haystack[i:i+len(needle)] == needle {
			return true
		}
	}
	return false
}
