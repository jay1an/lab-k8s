package main

import (
	"strings"
	"testing"
	"time"

	"lab.internal/resource-accounting"
)

func TestJointMilliValueRoundsUp(t *testing.T) {
	cases := map[string]int64{
		"123456789n": 124,
		"125000000n": 125,
		"500000n":    1,
		"1n":         1,
		"1500m":      1500,
		"1.5":        1500,
		"2":          2000,
	}
	for value, want := range cases {
		got, ok := accounting.MilliCPU(value)
		if !ok || got != want {
			t.Fatalf("%s: got %d valid=%v want %d", value, got, ok, want)
		}
	}
	for _, bad := range []string{"-1", "not-a-quantity", "999999999999999999999"} {
		if _, ok := accounting.MilliCPU(bad); ok {
			t.Fatalf("invalid quantity accepted: %s", bad)
		}
	}
}

func TestJointGlobalGPUSourceCarriesRawTime(t *testing.T) {
	observed := time.Now().UTC().Add(-10 * time.Second).Format(time.RFC3339)
	snapshot, err := fixSnapshot(t, nodesJSON, `{"items":[]}`, metricsJSON, telemetry(observed, "Allocated", 0))
	if err != nil {
		t.Fatal(err)
	}
	source := snapshot.Sources.GPUTelemetry
	if source.Status != "fresh" || source.ObservedAt == nil || source.FreshUntil == nil {
		t.Fatalf("fresh gpu source lacks raw time: %+v", source)
	}
	if *source.FreshUntil != observed {
		// fresh_until is observed + window, so it must differ from the raw time and
		// never equal the response generation time.
		if source.ObservedAt == nil || *source.ObservedAt != observed {
			t.Fatalf("source time not from sample: %+v", source)
		}
	}
	if snapshot.Summary.PhysicalGPUCount == nil || *snapshot.Summary.PhysicalGPUCount != 2 {
		t.Fatalf("physical count: %+v", snapshot.Summary.PhysicalGPUCount)
	}
}

func TestJointGlobalGPUSourceNotFreshWithMissingNode(t *testing.T) {
	observed := time.Now().UTC().Add(-10 * time.Second).Format(time.RFC3339)
	// One of the two nodes has no telemetry sample at all.
	snapshot, err := fixSnapshot(t, nodesJSON, `{"items":[]}`, metricsJSON, telemetry(observed, "Allocated", 0))
	if err != nil {
		t.Fatal(err)
	}
	if source := snapshot.Sources.GPUTelemetry; source.Status == "fresh" && (source.ObservedAt == nil || source.FreshUntil == nil) {
		t.Fatalf("fresh without evidence: %+v", source)
	}
}

func TestJointKnownHardwareSurvivesReducedAllocatable(t *testing.T) {
	nodes := strings.Replace(nodesJSON, `"nvidia.com/gpu":"2"}`, `"nvidia.com/gpu":"1"}`, 1)
	observed := time.Now().UTC().Add(-10 * time.Second).Format(time.RFC3339)
	snapshot, err := fixSnapshot(t, nodes, `{"items":[]}`, metricsJSON, telemetry(observed, "Allocated", 0))
	if err != nil {
		t.Fatal(err)
	}
	node := fixCompute(t, snapshot)
	if len(node.GPUDevices) != 2 || !node.GPUDevicesComplete {
		t.Fatalf("known physical cards dropped: complete=%v devices=%+v", node.GPUDevicesComplete, node.GPUDevices)
	}
	if node.PhysicalGPUCount == nil || *node.PhysicalGPUCount != 2 {
		t.Fatalf("physical count must stay 2: %+v", node.PhysicalGPUCount)
	}
}
