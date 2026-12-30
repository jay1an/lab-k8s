package httpapi

import (
	"context"
	"time"

	"lab.internal/lab-policy/internal/gpuhistory"
	"lab.internal/lab-policy/internal/store"
)

// Use the existing trusted inventory poll, never page views, as the clock.
// A busy or failed history writer must not delay scheduling. On overload
// drop the sample and break continuity instead of replaying an old queue.
func (s *Server) historyRecorder(ctx context.Context) func(time.Time, []byte) {
	type poll struct {
		at  time.Time
		raw []byte
	}
	work := make(chan poll, 1)
	go func() {
		failed := false
		for {
			select {
			case <-ctx.Done():
				return
			case item := <-work:
				op, cancel := context.WithTimeout(ctx, 4*time.Second)
				if failed {
					item.raw = nil
				}
				err := s.recordHistoryPoll(op, item.at, item.raw)
				cancel()
				failed = err != nil
				if failed && ctx.Err() == nil {
					s.Logger.Warn("GPU history write unavailable", "err", err)
				}
			}
		}
	}()
	// Called only by the serialized inventory reader.
	skipped := false
	return func(at time.Time, raw []byte) {
		if skipped {
			raw = nil
		}
		select {
		case work <- poll{at, raw}:
			skipped = false
		default:
			skipped = true
		}
	}
}

func (s *Server) recordHistoryPoll(ctx context.Context, at time.Time, raw []byte) error {
	if len(raw) == 0 {
		return s.Store.RecordGPUHistory(ctx, at, nil)
	}
	snap, err := s.decodeResourceSnapshot(raw)
	if err != nil {
		return s.Store.RecordGPUHistory(ctx, at, nil)
	}
	var active store.GPUActivity
	for _, n := range snap.Nodes {
		if n.Role == "compute" && n.Allocated != nil && n.Allocated.GPUCards > 0 {
			active, err = s.Store.GPUAssignments(ctx, at)
			if err != nil {
				return err
			}
			break
		}
	}
	return s.Store.RecordGPUHistory(ctx, at, historyFrames(snap, active, at))
}

func recentSources(now time.Time, sources ...sourceStatus) bool {
	if freshThrough(now, sources...) == nil {
		return false
	}
	for _, src := range sources {
		at, err := time.Parse(time.RFC3339, *src.ObservedAt)
		if err != nil || now.Sub(at) >= gpuhistory.MaxGap {
			return false
		}
	}
	return true
}

// Reuse the live view's cross-checks, with stricter temporal requirements.
// Measurements survive an unknown assignment, never the reverse inference.
func historyFrames(snap *resourceSnapshot, active store.GPUActivity, at time.Time) map[string]gpuhistory.Frame {
	cluster := projectCluster(snap, active, at)
	if cluster == nil || !recentSources(at, snap.Sources.Inventory) {
		return nil
	}
	nodes := make(map[string]*resourceNode)
	for i := range snap.Nodes {
		n := &snap.Nodes[i]
		nodes[n.Name] = n
	}
	fleet := make(map[string]gpuhistory.Frame)
	for _, live := range cluster.Nodes {
		n := nodes[live.Name]
		count := max(n.Capacity.GPUCards, n.Allocatable.GPUCards)
		if n.PhysicalGPUCount != nil {
			count = max(count, *n.PhysicalGPUCount)
		}
		// The inventory contract permits at most 64 devices per node.
		if count > 64 {
			return nil
		}
		if count == 0 {
			continue
		}
		f := gpuhistory.Frame{Capacity: count}
		if live.Complete && live.SampleAt != nil && recentSources(at, n.Sources.Inventory, n.Sources.GPUTelemetry) {
			f.At, _ = time.Parse(time.RFC3339, *live.SampleAt)
			// Both timestamps come from the same collector cycle. Do not
			// let a fresh utilization value carry an old device binding.
			skew := live.assignmentAt.Sub(f.At)
			if live.AssignmentUntil != nil && skew >= -time.Second && skew <= 5*time.Second &&
				at.Sub(live.assignmentAt) < gpuhistory.MaxGap && n.Ready != nil && *n.Ready &&
				recentSources(at, snap.Sources.Allocations, n.Sources.Allocations) {
				f.AssignedAt = live.assignmentAt
			}
			for _, d := range live.Devices {
				if d.deviceKey == "" {
					f.Cards = nil
					break
				}
				c := gpuhistory.Card{Key: gpuhistory.Fingerprint(d.deviceKey), Index: d.Index, Util: d.Utilization, Used: d.MemoryUsed}
				if !f.AssignedAt.IsZero() {
					c.Allocation = d.Allocation
					c.Binding = d.Occupant.HistoryBinding()
				}
				f.Cards = append(f.Cards, c)
			}
		}
		fleet[live.Name] = f
	}
	return fleet
}
