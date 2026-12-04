package main

import (
	"testing"
	"time"
)

func TestAssignmentStates(t *testing.T) {
	now := time.Date(2026, 12, 4, 8, 0, 0, 0, time.UTC)
	cards := []gpu{{UUID: "GPU-a"}, {UUID: "GPU-b"}}
	pod := podRef{Namespace: "coder-u-x", Name: "home", UID: "uid-1", Container: "dev"}
	identities := map[string]podIdentity{"coder-u-x/home": {UID: "uid-1", NodeName: "lab-t4-01", Phase: "Running",
		CreatedAt: now.Add(-time.Minute), Containers: map[string]bool{"dev": true}, Valid: true}}
	snap := resourceSnapshot{ListOK: true, AllocOK: true, At: now,
		Allocations: map[string][]podRef{"GPU-a": {pod}},
		Allocatable: map[string]bool{"GPU-a": true, "GPU-b": true}}
	doc := buildAssignment(cards, snap, identities, nil, now, time.Minute, "lab-t4-01")
	if doc.Status != "fresh" || doc.Items[0].Allocation != "allocated" || doc.Items[0].Pod == nil {
		t.Fatalf("allocated/zero-util card: %+v", doc)
	}
	if doc.Items[1].Allocation != "unallocated" {
		t.Fatalf("released card: %+v", doc.Items[1])
	}
}

func TestAssignmentUnknownCases(t *testing.T) {
	now := time.Now().UTC()
	pod := podRef{Namespace: "coder-u-x", Name: "same", UID: "uid-2", Container: "dev"}
	identities := map[string]podIdentity{"coder-u-x/same": {UID: "uid-2", Phase: "Running", CreatedAt: now.Add(-time.Minute), Valid: true}}
	cases := []resourceSnapshot{
		{ListOK: false, AllocOK: true, At: now},
		{ListOK: true, AllocOK: true, At: now.Add(-2 * time.Minute)},
		{ListOK: true, AllocOK: true, At: now, Allocations: map[string][]podRef{"GPU-a": {pod, pod}}, Allocatable: map[string]bool{"GPU-a": true}},
	}
	for i, snap := range cases {
		doc := buildAssignment([]gpu{{UUID: "GPU-a"}}, snap, identities, nil, now, time.Minute, "lab-t4-01")
		if doc.Items[0].Allocation != "unknown" {
			t.Fatalf("case %d should be unknown: %+v", i, doc)
		}
	}
	// Missing/stale identity and pod name reuse (previous UID differs) are unknown.
	snap := resourceSnapshot{ListOK: true, AllocOK: true, At: now, Allocations: map[string][]podRef{"GPU-a": {pod}}, Allocatable: map[string]bool{"GPU-a": true}}
	doc := buildAssignment([]gpu{{UUID: "GPU-a"}}, snap, map[string]podIdentity{}, nil, now, time.Minute, "lab-t4-01")
	if doc.Items[0].Allocation != "unknown" {
		t.Fatalf("missing identity: %+v", doc)
	}
	doc = buildAssignment([]gpu{{UUID: "GPU-a"}}, snap, identities, map[string]string{"GPU-a": "old-uid"}, now, time.Minute, "lab-t4-01")
	if doc.Items[0].Allocation != "unknown" {
		t.Fatalf("reused name/UID change: %+v", doc)
	}
	// Duplicate UUID in inventory is unknown even if assigned.
	doc = buildAssignment([]gpu{{UUID: "GPU-a"}, {UUID: "GPU-a"}}, snap, identities, nil, now, time.Minute, "lab-t4-01")
	if doc.Items[0].Allocation != "unknown" {
		t.Fatalf("duplicate UUID: %+v", doc)
	}
}

func TestAssignmentBindsCurrentPodWithoutSocketUID(t *testing.T) {
	now := time.Now().UTC()
	cards := []gpu{{UUID: "GPU-a", Utilization: func() *int { v := 0; return &v }()}}
	pod := podRef{Namespace: "coder-u-x", Name: "same", Container: "dev"} // socket has no UID
	identities := map[string]podIdentity{"coder-u-x/same": {UID: "current-uid", NodeName: "lab-t4-01",
		Phase: "Running", CreatedAt: now.Add(-time.Minute), Containers: map[string]bool{"dev": true}, Valid: true}}
	snap := resourceSnapshot{ListOK: true, AllocOK: true, At: now,
		Allocations: map[string][]podRef{"GPU-a": {pod}}, Allocatable: map[string]bool{"GPU-a": true}}
	doc := buildAssignment(cards, snap, identities, map[string]string{"GPU-a": "old-uid"}, now, time.Minute, "lab-t4-01")
	if doc.Status != "fresh" || doc.Items[0].Allocation != "allocated" || doc.Items[0].Pod == nil || doc.Items[0].Pod.UID != "current-uid" {
		t.Fatalf("0%% allocated current pod must bind: %+v", doc)
	}
	// Normal Pod change: the same card moves to a different current Pod UID.
	other := podRef{Namespace: "coder-u-y", Name: "other", Container: "main"}
	identities["coder-u-y/other"] = podIdentity{UID: "other-uid", NodeName: "lab-t4-01", Phase: "Running",
		CreatedAt: now, Containers: map[string]bool{"main": true}, Valid: true}
	snap.Allocations["GPU-a"] = []podRef{other}
	doc = buildAssignment(cards, snap, identities, map[string]string{"GPU-a": "current-uid"}, now, time.Minute, "lab-t4-01")
	if doc.Items[0].Allocation != "allocated" || doc.Items[0].Pod.UID != "other-uid" {
		t.Fatalf("pod change: %+v", doc)
	}
	// Released: no allocation, card remains allocatable.
	snap.Allocations = map[string][]podRef{}
	doc = buildAssignment(cards, snap, identities, map[string]string{"GPU-a": "other-uid"}, now, time.Minute, "lab-t4-01")
	if doc.Items[0].Allocation != "unallocated" || doc.Items[0].Pod != nil {
		t.Fatalf("release: %+v", doc)
	}
	// Wrong node or container is not trusted.
	snap.Allocations["GPU-a"] = []podRef{{Namespace: "coder-u-y", Name: "other", Container: "missing"}}
	doc = buildAssignment(cards, snap, identities, nil, now, time.Minute, "lab-t4-01")
	if doc.Items[0].Allocation != "unknown" {
		t.Fatalf("missing container: %+v", doc)
	}
	identities["coder-u-y/other"] = podIdentity{UID: "other-uid", NodeName: "lab-t4-02", Phase: "Running",
		CreatedAt: now, Containers: map[string]bool{"main": true}, Valid: true}
	snap.Allocations["GPU-a"] = []podRef{other}
	doc = buildAssignment(cards, snap, identities, nil, now, time.Minute, "lab-t4-01")
	if doc.Items[0].Allocation != "unknown" {
		t.Fatalf("wrong node: %+v", doc)
	}
}

func TestAssignmentPodCreatedAfterSampleIsUnknown(t *testing.T) {
	sampleAt := time.Date(2026, 12, 4, 8, 0, 0, 0, time.UTC)
	now := sampleAt.Add(time.Second)
	pod := podRef{Namespace: "coder-u-x", Name: "same", Container: "dev"}
	identities := map[string]podIdentity{"coder-u-x/same": {UID: "new-uid", NodeName: "lab-t4-01",
		Phase: "Running", CreatedAt: sampleAt.Add(time.Second), Containers: map[string]bool{"dev": true}, Valid: true}}
	snap := resourceSnapshot{ListOK: true, AllocOK: true, At: now, SampleAt: sampleAt,
		Allocations: map[string][]podRef{"GPU-a": {pod}}, Allocatable: map[string]bool{"GPU-a": true}}
	doc := buildAssignment([]gpu{{UUID: "GPU-a"}}, snap, identities, nil, now, time.Minute, "lab-t4-01")
	if doc.Items[0].Allocation != "unknown" {
		t.Fatalf("Pod created after sample must be unknown: %+v", doc)
	}
	// A later trusted sample, taken after Pod creation, binds the new UID.
	later := sampleAt.Add(2 * time.Minute)
	snap.At, snap.SampleAt = later, later
	doc = buildAssignment([]gpu{{UUID: "GPU-a"}}, snap, identities, nil, later, time.Minute, "lab-t4-01")
	if doc.Items[0].Allocation != "allocated" || doc.Items[0].Pod == nil || doc.Items[0].Pod.UID != "new-uid" {
		t.Fatalf("later sample should bind new UID: %+v", doc)
	}
}
