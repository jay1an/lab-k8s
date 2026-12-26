package store

import (
	"encoding/json"
	"slices"
	"sync"
	"time"

	"lab.internal/lab-policy/internal/resources"
)

// A courtesy hint, never a reason to stop a build or discount a hold.
// Retain only the current uninterrupted span per running reservation. After
// restart (or missing evidence) even a day-old build starts at zero.
const (
	activityWindow = 20 * time.Minute
	maxSampleGap   = 45 * time.Second
)

type idleSample struct {
	node, pod string
	cards     []string
	since     time.Time
	at        time.Time
	until     time.Time
}

type gpuActivity struct {
	mu       sync.RWMutex
	received time.Time
	current  map[committedCard]idleSample
}

func (a *gpuActivity) update(received time.Time, samples map[committedCard]idleSample) {
	a.mu.Lock()
	defer a.mu.Unlock()
	if received.Before(a.received) {
		return
	}
	for key, sample := range samples {
		previous, ok := a.current[key]
		sample.since = sample.at
		if ok && sample.node == previous.node && sample.pod == previous.pod &&
			slices.Equal(sample.cards, previous.cards) &&
			!sample.at.Before(previous.at) && !sample.at.After(previous.until) &&
			received.Sub(a.received) <= maxSampleGap {
			sample.since = previous.since
		}
		samples[key] = sample
	}
	a.received, a.current = received, samples
}

func (a *gpuActivity) sustained(key committedCard, now time.Time) (idleSample, bool) {
	a.mu.RLock()
	defer a.mu.RUnlock()
	sample, ok := a.current[key]
	return sample, ok && !now.Before(a.received) && now.Before(sample.until) &&
		sample.at.Sub(sample.since) >= activityWindow
}

// DiscardGPUActivity closes all spans on a failed inventory read.
func (s *PG) DiscardGPUActivity(now time.Time) {
	s.activity.update(now, nil)
}

// Missing measurements must not be read as zero. The memory condition avoids
// nudging users who have a loaded model but are waiting on CPU or I/O.
func (c snapshotCard) quiet() bool {
	var util *float64
	var used *int64
	return json.Unmarshal(c.Utilization, &util) == nil && util != nil && *util >= 0 && *util < 5 &&
		json.Unmarshal(c.MemoryUsed, &used) == nil && used != nil && *used >= 0 && *used < 512<<20
}

func recentSample(at, now time.Time) bool {
	return !at.After(now.Add(5*time.Second)) && now.Sub(at) < maxSampleGap
}

func lowUse(snap resourceSnapshot, n snapshotNode, pod resources.GPUPod, typ string, now time.Time) (idleSample, bool) {
	node, ok := trainingObservation(n, typ, snap.Sources.Inventory, snap.Sources.Allocations, now)
	if !ok || !recentSample(node.ObservedAt, now) ||
		!recentSample(*snap.Sources.Inventory.ObservedAt, now) || !recentSample(*snap.Sources.Allocations.ObservedAt, now) {
		return idleSample{}, false
	}
	assignments, at := resources.ReadAssignments(n.GPUAssignment, now)
	if !recentSample(at, now) || len(assignments) != node.Total {
		return idleSample{}, false
	}
	// Use the older of assignment and telemetry. Replaying one of the two
	// streams must not advance the twenty-minute window.
	if node.ObservedAt.Before(at) {
		at = node.ObservedAt
	}
	sample := idleSample{node: n.Name, pod: pod.PodUID, at: at, until: at.Add(maxSampleGap)}
	if node.Until.Before(sample.until) {
		sample.until = node.Until
	}
	allocated := 0
	for _, device := range n.GPUDevices {
		assignment := assignments[device.UUID]
		if assignment.Allocation == "unallocated" {
			continue
		}
		if assignment.Allocation != "allocated" || assignment.Pod == nil || assignment.Pod.UID == "" {
			return idleSample{}, false
		}
		allocated++
		if assignment.Pod.UID != pod.PodUID {
			continue
		}
		if assignment.Pod.Namespace != pod.Namespace || !device.quiet() {
			return idleSample{}, false
		}
		sample.cards = append(sample.cards, device.UUID)
	}
	slices.Sort(sample.cards)
	return sample, allocated == node.Total-node.Free && int64(len(sample.cards)) == pod.GPUCards
}
