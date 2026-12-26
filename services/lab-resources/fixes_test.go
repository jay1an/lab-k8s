package main

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"lab.internal/resource-accounting"
)

func fixSnapshot(t *testing.T, nodes, pods, metrics, tele string) (Snapshot, error) {
	t.Helper()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		body := `{}`
		switch r.URL.Path {
		case "/api/v1/nodes":
			body = nodes
		case "/api/v1/pods":
			body = pods
		case "/apis/metrics.k8s.io/v1beta1/nodes":
			body = metrics
		case "/api/v1/namespaces/lab-coder-telemetry/configmaps":
			body = tele
		}
		_, _ = w.Write([]byte(body))
	}))
	defer server.Close()
	return buildSnapshot(context.Background(), clientFor(t, server.URL), testConfig(server.URL), time.Now().UTC())
}

func fixCompute(t *testing.T, snapshot Snapshot) Node {
	t.Helper()
	for _, node := range snapshot.Nodes {
		if node.Role == "compute" {
			return node
		}
	}
	t.Fatal("missing compute node")
	return Node{}
}

func TestFixesNanoAndInvalidQuantities(t *testing.T) {
	if got, ok := accounting.MilliCPU("125000000n"); !ok || got != 125 {
		t.Fatalf("nano quantity: %d %v", got, ok)
	}
	for _, bad := range []string{"not-a-quantity", "-1", "999999999999999999999", "1.2.3Gi"} {
		if _, ok := accounting.MilliCPU(bad); ok {
			t.Fatalf("invalid quantity accepted: %s", bad)
		}
	}
}

func TestFixesSidecarAndResize(t *testing.T) {
	var sidecar pod
	_ = json.Unmarshal([]byte(`{"spec":{"containers":[{"name":"app","resources":{"requests":{"cpu":"500m"}}}],"initContainers":[{"name":"side","restartPolicy":"Always","resources":{"requests":{"cpu":"250m"}}},{"name":"init","resources":{"requests":{"cpu":"2000m"}}}],"overhead":{"cpu":"100m"}}}`), &sidecar)
	if got, ok := effectiveRequests(sidecar); !ok || got.CPU != 2350 {
		t.Fatalf("sidecar during init: %+v %v", got, ok)
	}
	var resized pod
	_ = json.Unmarshal([]byte(`{"spec":{"containers":[{"resources":{"requests":{"cpu":"1000m"}},"name":"container-0"},{"resources":{"requests":{"cpu":"1000m"}},"name":"container-1"}]},"status":{"containerStatuses":[{"resources":{"requests":{"cpu":"2000m"}},"name":"container-0"},{"resources":{"requests":{"cpu":"3000m"}},"name":"container-1"}]}}`), &resized)
	if got, ok := effectiveRequests(resized); !ok || got.CPU != 5000 {
		t.Fatalf("resize sum: %+v %v", got, ok)
	}
}

func TestFixesCollectorVocabularyAndPartialGPU(t *testing.T) {
	observed := time.Now().UTC().Add(-10 * time.Second).Format(time.RFC3339)
	snapshot, err := fixSnapshot(t, nodesJSON, `{"items":[]}`, metricsJSON, telemetry(observed, "Allocated", 0))
	if err != nil {
		t.Fatal(err)
	}
	node := fixCompute(t, snapshot)
	if len(node.GPUDevices) == 0 || node.GPUDevices[0].Allocation != "allocated" {
		t.Fatalf("collector enum: %+v", node.GPUDevices)
	}
}

func TestFixesStaleAndFutureMetrics(t *testing.T) {
	for name, stamp := range map[string]string{
		"stale":  time.Now().UTC().Add(-time.Hour).Format(time.RFC3339),
		"future": time.Now().UTC().Add(10 * time.Minute).Format(time.RFC3339),
	} {
		metrics := strings.Replace(metricsJSON, "2026-11-14T04:00:00Z", stamp, 1)
		snapshot, err := fixSnapshot(t, nodesJSON, `{"items":[]}`, metrics, `{"items":[]}`)
		if err != nil {
			t.Fatalf("%s: %v", name, err)
		}
		node := fixCompute(t, snapshot)
		if node.Usage != nil || node.Sources.Metrics.Status == "fresh" {
			t.Fatalf("%s metrics accepted: %+v %+v", name, node.Usage, node.Sources.Metrics)
		}
	}
}

func TestFixesMalformedListsAndIncompletePages(t *testing.T) {
	snapshot, err := fixSnapshot(t, nodesJSON, `{}`, metricsJSON, `{"items":[]}`)
	if err == nil && fixCompute(t, snapshot).Allocated != nil {
		t.Fatal("missing pod items became free capacity")
	}
	partial := strings.Replace(nodesJSON, `{"items":`, `{"metadata":{"continue":"next"},"items":`, 1)
	if _, err := fixSnapshot(t, partial, `{"items":[]}`, metricsJSON, `{"items":[]}`); err == nil {
		t.Fatal("incomplete node page accepted")
	}
}

func TestFixesNoGPUNodeIsComplete(t *testing.T) {
	snapshot, err := fixSnapshot(t, nodesJSON, `{"items":[]}`, metricsJSON, `{"items":[]}`)
	if err != nil {
		t.Fatal(err)
	}
	control := snapshot.Nodes[0]
	if control.Name != "lab-control-01" || len(control.GPUDevices) != 0 || control.GPUDevicesComplete {
		t.Fatalf("control node GPU view: %+v", control)
	}
}
