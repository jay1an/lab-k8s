package gpuhistory

import (
	"slices"
	"time"
)

// Only the latest frame carries in-progress streaks. Long spans are upserted
// under the same (execution, since) key, even across clock hours or restarts.
type Streak struct {
	Binding    Binding
	Since      time.Time
	Keys       []string
	Devices    []int
	PeakUtil   float64
	PeakMemory int64
}

type Episode struct {
	Streak
	Node  string
	Until time.Time
}

// Per-host episodes must not single out a worker waiting for its busy
// partner. The execution fingerprint stays per Pod for the history key.
func quietPairs(fleet map[string]Frame, now time.Time) map[string]bool {
	type sample struct {
		binding Binding
		count   int64
		node    string
	}
	groups := map[string]map[string]sample{}
	for node, f := range fleet {
		if f.At.After(now) || now.Sub(f.At) >= MaxGap {
			continue
		}
		for _, c := range f.Cards {
			b := c.Binding
			if b == nil || b.Group == "" || b.Execution == "" || c.Allocation != "allocated" || !Quiet(c.Util, c.Used) {
				continue
			}
			members := groups[b.Group]
			if members == nil {
				members = map[string]sample{}
				groups[b.Group] = members
			}
			m := members[b.Execution]
			m.binding, m.node = *b, node
			m.count++
			members[b.Execution] = m
		}
	}
	verified := make(map[string]bool)
	for group, members := range groups {
		if len(members) != 2 {
			continue
		}
		var first sample
		for _, m := range members {
			if m.count != m.binding.Count {
				break
			}
			if first.count == 0 {
				first = m
				continue
			}
			verified[group] = first.node != m.node && first.count == m.count && first.binding.Owner == m.binding.Owner
		}
	}
	return verified
}

func (f *Frame) track(node string, old Frame, changes *Changes, groups map[string]bool) {
	for _, c := range f.Cards {
		if c.Binding == nil || c.Binding.Group != "" && !groups[c.Binding.Group] || c.Allocation != "allocated" || !Quiet(c.Util, c.Used) {
			continue
		}
		if f.Streaks == nil {
			f.Streaks = make(map[string]Streak)
		}
		key := c.Binding.Execution
		v := f.Streaks[key]
		v.Binding = *c.Binding
		v.Since = f.At
		v.Keys = append(v.Keys, c.Key)
		v.Devices = append(v.Devices, c.Index)
		v.PeakUtil = max(v.PeakUtil, *c.Util)
		v.PeakMemory = max(v.PeakMemory, *c.Used)
		f.Streaks[key] = v
	}
	for key, v := range f.Streaks {
		// One busy card, a resident model, or an incomplete group breaks
		// the entire execution's streak. Other users on this node are separate.
		if key == "" || int64(len(v.Keys)) != v.Binding.Count {
			delete(f.Streaks, key)
			continue
		}
		prior, ok := old.Streaks[key]
		if ok && f.paired(old) && v.Binding == prior.Binding &&
			slices.Equal(prior.Keys, v.Keys) && slices.Equal(prior.Devices, v.Devices) {
			v.Since = prior.Since
			v.PeakUtil = max(prior.PeakUtil, v.PeakUtil)
			v.PeakMemory = max(prior.PeakMemory, v.PeakMemory)
			f.Streaks[key] = v
		}
		if f.At.Sub(v.Since) >= QuietWindow {
			changes.Episodes = append(changes.Episodes, Episode{v, node, f.At})
		}
	}
}

func (c *Changes) closeHours(old, next Frame, earliest time.Time) {
	start := old.At
	if start.Before(earliest) {
		start = earliest
	}
	for start.Before(next.At) {
		bucket := start.UTC().Truncate(time.Hour)
		end := bucket.Add(time.Hour)
		if next.At.Before(end) {
			end = next.At
		}
		if c.Hours[bucket] == nil {
			c.Hours[bucket] = &Hour{Members: map[Account]*Usage{}}
		}
		c.Hours[bucket].record(end.UnixMilli()-start.UnixMilli(), old, next)
		start = end
	}
}

// MissingCapacity closes only stale tails as unmeasured time for readers.
// Pairing a good sample with the next one remains the writer's job.
func (s Checkpoint) MissingCapacity(now time.Time) map[time.Time]int64 {
	c := Changes{Hours: map[time.Time]*Hour{}}
	for _, f := range s.Nodes {
		if now.Sub(f.At) >= MaxGap {
			c.closeHours(f, Frame{At: now}, FirstDay(now))
		}
	}
	missing := make(map[time.Time]int64, len(c.Hours))
	for at, h := range c.Hours {
		missing[at] = h.CapacityMS
	}
	return missing
}

func sameValue[T comparable](a, b *T) bool {
	return a == b || a != nil && b != nil && *a == *b
}

// A membership correction during the same collector cycle invalidates
// attribution without erasing a perfectly good utilization measurement.
func replay(old, f Frame, now time.Time) (Frame, bool) {
	if len(old.Cards) == 0 {
		return old, false
	}
	if f.At.Equal(old.At) && f.Capacity == old.Capacity && slices.EqualFunc(f.Cards, old.Cards, func(a, b Card) bool {
		return a.Key == b.Key && a.Index == b.Index && sameValue(a.Util, b.Util) && sameValue(a.Used, b.Used)
	}) {
		if old.AssignedAt.IsZero() || f.AssignedAt.Equal(old.AssignedAt) && slices.EqualFunc(f.Cards, old.Cards, func(a, b Card) bool {
			return a.Allocation == b.Allocation && sameValue(a.Binding, b.Binding)
		}) {
			return old, false
		}
		f.AssignedAt = time.Time{}
		f.Cards = slices.Clone(f.Cards)
		for i := range f.Cards {
			f.Cards[i].Allocation = ""
			f.Cards[i].Binding = nil
		}
		return f, true
	}
	return Frame{At: now, Capacity: old.Capacity}, true
}

// Advance is serialized with the rollups by the store. A nil fleet denotes a
// failed inventory read, not zero installed devices. A successfully removed
// node closes its last interval as unknown, then leaves the denominator.
// No measurement is extrapolated beyond the last real sample.
func (s *Checkpoint) Advance(now time.Time, fleet map[string]Frame) *Changes {
	now = now.UTC().Truncate(time.Millisecond)
	if !now.After(s.Received) || s.Since.IsZero() && len(fleet) == 0 {
		return nil
	}
	earliest := FirstDay(now)
	changes := &Changes{Hours: map[time.Time]*Hour{}, Prune: s.Received.IsZero() || FirstDay(s.Received).Before(earliest)}
	if s.Nodes == nil {
		s.Nodes = make(map[string]Frame)
	}
	changed := changes.Prune
	groups := quietPairs(fleet, now)
	for name, old := range s.Nodes {
		if _, ok := fleet[name]; !ok {
			changes.closeHours(old, Frame{At: now}, earliest)
			if fleet == nil {
				s.Nodes[name] = Frame{At: now, Capacity: old.Capacity}
			} else {
				delete(s.Nodes, name)
			}
			changed = true
		}
	}
	for name, frame := range fleet {
		old, exists := s.Nodes[name]
		frame.At = frame.At.UTC().Truncate(time.Millisecond)
		frame.AssignedAt = frame.AssignedAt.UTC().Truncate(time.Millisecond)
		if len(frame.Cards) == 0 || frame.At.After(now) || now.Sub(frame.At) >= MaxGap {
			frame = Frame{At: now, Capacity: frame.Capacity}
		}
		if exists && !frame.At.After(old.At) {
			var revised bool
			frame, revised = replay(old, frame, now)
			if !revised {
				continue
			}
		}
		if exists {
			changes.closeHours(old, frame, earliest)
		}
		if s.Since.IsZero() || frame.At.Before(s.Since) {
			s.Since = frame.At
		}
		for _, card := range frame.Cards {
			if card.Util != nil && frame.At.After(s.LastMeasured) {
				s.LastMeasured = frame.At
			}
		}
		frame.track(name, old, changes, groups)
		s.Nodes[name] = frame
		changed = true
	}
	if !changed {
		return nil
	}
	s.Received = now
	return changes
}
