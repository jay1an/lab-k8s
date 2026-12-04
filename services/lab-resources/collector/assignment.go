package main

import (
	"sort"
	"time"
)

type podRef struct {
	Namespace string `json:"namespace"`
	Name      string `json:"name"`
	UID       string `json:"uid"`
	Container string `json:"container"`
}

type assignmentItem struct {
	GPUUUID    string  `json:"gpu_uuid"`
	Allocation string  `json:"allocation"`
	Pod        *podRef `json:"pod,omitempty"`
}

type gpuAssignment struct {
	ObservedAt time.Time        `json:"observed_at"`
	Status     string           `json:"status"`
	Items      []assignmentItem `json:"items"`
}

type podIdentity struct {
	UID        string
	NodeName   string
	Phase      string
	CreatedAt  time.Time
	Containers map[string]bool
	Valid      bool
}

type resourceSnapshot struct {
	Allocations map[string][]podRef
	Allocatable map[string]bool
	ListOK      bool
	AllocOK     bool
	At          time.Time
	// SampleAt is the nvidia-smi sample time. A Pod created after this sample
	// cannot be the owner of the cards in that sample.
	SampleAt time.Time
}

var activePodPhases = map[string]bool{"Pending": true, "Running": true}

// buildAssignment binds GPU UUIDs to current Pods. It never guesses: duplicate
// UUIDs, multiple pods per card, missing identity, reused Names, stale or
// failed sources all leave the affected cards unknown.
func buildAssignment(cards []gpu, snapshot resourceSnapshot, identities map[string]podIdentity,
	previous map[string]string, now time.Time, maxAge time.Duration, expectedNode string) gpuAssignment {
	result := gpuAssignment{ObservedAt: now.UTC(), Status: "unknown"}
	if !snapshot.ListOK || !snapshot.AllocOK || snapshot.At.IsZero() || now.Sub(snapshot.At) > maxAge {
		result.Status = "unknown"
		for _, card := range cards {
			result.Items = append(result.Items, assignmentItem{GPUUUID: card.UUID, Allocation: "unknown"})
		}
		return result
	}
	result.Status = "fresh"
	cardSeen := map[string]int{}
	for _, card := range cards {
		cardSeen[card.UUID]++
	}
	assignedPods := map[string][]podRef{}
	rawAllocated := map[string]bool{}
	ambiguous := map[string]bool{}
	for uuid, pods := range snapshot.Allocations {
		rawAllocated[uuid] = true
		if len(pods) > 1 {
			ambiguous[uuid] = true
		}
		for _, pod := range pods {
			identity, ok := identities[pod.Namespace+"/"+pod.Name]
			if !ok || !identity.Valid || identity.UID == "" ||
				!activePodPhases[identity.Phase] || identity.CreatedAt.After(now) ||
				!snapshot.SampleAt.IsZero() && identity.CreatedAt.After(snapshot.SampleAt) ||
				expectedNode != "" && identity.NodeName != expectedNode ||
				!identity.Containers[pod.Container] ||
				pod.UID != "" && pod.UID != identity.UID {
				continue
			}
			pod.UID = identity.UID // PodResources has no UID; bind the current API instance.
			assignedPods[uuid] = append(assignedPods[uuid], pod)
		}
	}
	// A UUID that is duplicated in nvidia-smi or assigned to multiple Pods is ambiguous.
	for uuid := range snapshot.Allocations {
		if len(assignedPods[uuid]) > 1 {
			ambiguous[uuid] = true
		}
	}
	for _, card := range cards {
		item := assignmentItem{GPUUUID: card.UUID, Allocation: "unknown"}
		switch {
		case cardSeen[card.UUID] > 1, ambiguous[card.UUID]:
			item.Allocation = "unknown"
		case len(assignedPods[card.UUID]) == 1:
			// Same-name rebuild/normal Pod change is resolved to the current
			// API UID above; previous is retained only for compatibility.
			pod := assignedPods[card.UUID][0]
			item.Allocation = "allocated"
			item.Pod = &pod
		case !rawAllocated[card.UUID] && snapshot.Allocatable[card.UUID]:
			item.Allocation = "unallocated"
		}
		result.Items = append(result.Items, item)
	}
	sort.Slice(result.Items, func(i, j int) bool { return result.Items[i].GPUUUID < result.Items[j].GPUUUID })
	return result
}
