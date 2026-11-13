package labcluster

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestSnapshot(t *testing.T) {
	inventory := `{"items":[{
		"metadata":{"name":"worker","labels":{"example/role":"compute","example/gpu":"Tesla-T4","private":"secret"}},
		"status":{"capacity":{"cpu":"16","memory":"32Gi","nvidia.com/gpu":"2"},"allocatable":{"cpu":"15","memory":"30Gi","nvidia.com/gpu":"2"},
		"conditions":[{"type":"Ready","status":"True"}],"addresses":[{"address":"192.0.2.10"}]}
	}]}`
	for _, mode := range []string{"fresh", "stale", "denied", "duplicate"} {
		t.Run(mode, func(t *testing.T) {
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				switch r.URL.Path {
				case "/api/v1/nodes":
					_, _ = w.Write([]byte(inventory))
				case usagePath:
					if mode == "denied" {
						w.WriteHeader(http.StatusForbidden)
						return
					}
					at := time.Now().UTC()
					if mode == "stale" {
						at = at.Add(-2 * time.Minute)
					}
					sample := `{"metadata":{"name":"worker"},"timestamp":"` + at.Format(time.RFC3339) +
						`","usage":{"cpu":"250000000n","memory":"2Gi"}}`
					if mode == "duplicate" {
						sample += "," + sample
					}
					_, _ = w.Write([]byte(`{"items":[` + sample + `]}`))
				default:
					w.WriteHeader(http.StatusNotFound)
				}
			}))
			defer server.Close()
			r := &Reader{host: server.URL, client: server.Client(), gpuModelKey: "example/gpu", computeLabel: "example/role"}
			result, err := r.Snapshot(t.Context())
			if err != nil || len(result.Nodes) != 1 {
				t.Fatalf("expected inventory with one node: %v", err)
			}
			node := result.Nodes[0]
			if node.Role != "Compute" || node.Ready != "True" || node.GPUCount != 2 || node.GPUAlloc != 2 || node.GPUModel != "Tesla-T4" ||
				node.CPUCapacity != 16000 || node.RAMAlloc != 30<<30 {
				t.Fatalf("unexpected node: %+v", node)
			}
			if mode == "fresh" {
				if node.Usage == nil || node.Usage.CPUMillis != 250 || node.Usage.RAMBytes != 2<<30 {
					t.Fatalf("unexpected usage: %+v", node.Usage)
				}
			} else if node.Usage != nil {
				t.Fatal("a missing or stale sample appeared as current usage")
			}
			body, _ := json.Marshal(result)
			if strings.Contains(string(body), "secret") || strings.Contains(string(body), "192.0.2.10") {
				t.Fatal("unfiltered inventory exposed in response")
			}
		})
	}
}

func TestAllocationsUseEffectiveRequests(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/api/v1/pods" {
			t.Errorf("unexpected Kubernetes path %s", r.URL.Path)
		}
		if r.URL.Query().Get("continue") == "" {
			_, _ = w.Write([]byte(`{"metadata":{"continue":"second"},"items":[
				{"metadata":{"name":"private-workload"},"spec":{"nodeName":"worker",
					"overhead":{"cpu":"50m"},"containers":[{"resources":{"requests":{"cpu":"1","memory":"1Gi","nvidia.com/gpu":"1","ephemeral-storage":"2Gi"}}}],
					"initContainers":[{"resources":{"requests":{"cpu":"2"}}}]},
					"status":{"phase":"Running"}},
				{"spec":{"containers":[{"resources":{"requests":{"cpu":"90"}}}]},"status":{"phase":"Pending"}}
			]}`))
			return
		}
		_, _ = w.Write([]byte(`{"items":[
			{"spec":{"nodeName":"worker","containers":[{"resources":{"requests":{"cpu":"500m","memory":"512Mi"}}}]},"status":{"phase":"Pending"}},
			{"spec":{"nodeName":"worker","containers":[{"resources":{"requests":{"cpu":"90"}}}]},"status":{"phase":"Succeeded"}}
		]}`))
	}))
	defer server.Close()
	reader := &Reader{host: server.URL, client: server.Client()}
	got, err := reader.allocations(t.Context())
	want := Resources{CPUMillis: 2550, RAMBytes: 1536 << 20, ScratchBytes: 2 << 30, GPUs: 1}
	if err != nil || len(got) != 1 || got["worker"] != want {
		t.Fatalf("allocations = %+v, %v, want %+v", got, err, want)
	}
}

func TestExpiredTelemetryIsNotPublished(t *testing.T) {
	now := time.Now()
	current := NodeTelemetry{ObservedAt: now}
	old := NodeTelemetry{ObservedAt: now.Add(-2 * time.Minute)}
	snapshot := Snapshot{Nodes: []Node{{Telemetry: &current}, {Telemetry: &old}}}
	got := withoutExpiredUsage(snapshot, now)
	if got.Nodes[0].Telemetry == nil || got.Nodes[1].Telemetry != nil {
		t.Fatal("expected current telemetry only")
	}
}
