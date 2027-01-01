package gpuhistory

import (
	"testing"
	"time"

	"github.com/google/uuid"
)

func sample(at time.Time, b Binding) Frame {
	f := Frame{At: at, AssignedAt: at, Capacity: 2}
	for i, key := range []string{"one", "two"} {
		f.Cards = append(f.Cards, Card{Key: key, Index: i, Allocation: "allocated", Util: new(float64), Used: new(int64), Binding: &b})
	}
	return f
}

func TestGPUHistoryOnlyContinuousQuietEvidence(t *testing.T) {
	start := time.Date(2026, 1, 3, 0, 0, 0, 0, time.UTC)
	b := Binding{Owner: uuid.New(), Execution: "same-execution", Source: "workspace", Count: 2}
	cases := map[string]func(f *Frame){
		"continuous":          func(f *Frame) {},
		"one busy":            func(f *Frame) { *f.Cards[1].Util = LowPercent },
		"model loaded":        func(f *Frame) { *f.Cards[0].Used = LowBytes },
		"unknown memory":      func(f *Frame) { f.Cards[0].Used = nil },
		"unknown use":         func(f *Frame) { f.Cards[0].Util = nil },
		"another device":      func(f *Frame) { f.Cards[0].Key = "new" },
		"unverified owner":    func(f *Frame) { f.Cards[0].Binding = nil },
		"another user":        func(f *Frame) { f.Cards[0].Binding.Owner = uuid.New() },
		"new run":             func(f *Frame) { f.Cards[0].Binding.Execution = "another" },
		"unknown allocation":  func(f *Frame) { f.Cards[0].Allocation = "unknown" },
		"replayed assignment": func(f *Frame) { f.AssignedAt = f.At.Add(-30 * time.Second) },
		"gap":                 func(f *Frame) { f.At = f.At.Add(-30 * time.Second) },
		"failed":              func(f *Frame) { f.Cards = nil },
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			var state Checkpoint
			for i := 0; i <= 41; i++ {
				at := start.Add(time.Duration(i) * 30 * time.Second)
				f := sample(at, b)
				if i == 18 {
					mutate(&f)
				}
				delta := state.Advance(at, map[string]Frame{"node": f})
				want := name == "continuous" && i >= 40
				if (delta != nil && len(delta.Episodes) > 0) != want {
					t.Fatalf("poll %d, expected qualified=%v: %+v", i, want, delta)
				}
				if want && (!delta.Episodes[0].Since.Equal(start) || !delta.Episodes[0].Until.Equal(at)) {
					t.Fatal("episode start or end drifted", delta.Episodes)
				}
				if name == "continuous" && state.Advance(at.Add(10*time.Second), map[string]Frame{"node": f}) != nil {
					t.Fatal("a replay advanced the checkpoint")
				}
			}
		})
	}
}

func TestGPUHistoryLoadAndAssignmentAreIndependent(t *testing.T) {
	start := time.Date(2026, 1, 3, 0, 0, 0, 0, time.UTC)
	b := Binding{Owner: uuid.New(), Execution: "run", Source: "training", Count: 2}
	var state Checkpoint
	f := sample(start, b)
	*f.Cards[0].Util = 100
	f.Cards[1].Util = nil
	state.Advance(start, map[string]Frame{"node": f})
	at := start.Add(30 * time.Second)
	next := sample(at, b)
	next.Cards[0].Allocation = "unknown"
	*next.Cards[0].Util = 50
	next.Cards[1].Binding = nil
	h := state.Advance(at, map[string]Frame{"node": next}).Hours[start]
	if h.CapacityMS != 60000 || h.MeasuredMS != 30000 || h.KnownMS != 30000 || h.AssignedMS != 30000 ||
		*h.Mean() != 75 || len(h.Members) != 0 {
		t.Fatalf("unexpected counters: %+v", h)
	}
	if state.Advance(start, map[string]Frame{"node": f}) != nil {
		t.Fatal("older receipt accepted")
	}
	late := at.Add(46 * time.Second)
	h = state.Advance(late, map[string]Frame{"node": sample(late, b)}).Hours[start]
	if h.CapacityMS != 92000 || h.Mean() != nil || h.KnownMS != 0 {
		t.Fatal("gap filled")
	}
	if state.MissingCapacity(late.Add(time.Minute))[start] != 120000 {
		t.Fatal("stale tail")
	}
	change := state.Advance(late.Add(2*time.Minute), nil)
	if len(state.Nodes) != 1 || change.Hours[start].CapacityMS != 240000 || len(state.Nodes["node"].Streaks) != 0 {
		t.Fatal("reader failure")
	}
	state.Advance(late.Add(3*time.Minute), map[string]Frame{})
	if len(state.Nodes) > 0 {
		t.Fatal("removed node still counted")
	}
}

func TestGPUHistoryConflictingOccupantKeepsTelemetry(t *testing.T) {
	start := time.Date(2026, 1, 3, 0, 0, 0, 0, time.UTC)
	b := Binding{Owner: uuid.New(), Execution: "run", Source: "training", Count: 2}
	var state Checkpoint
	state.Advance(start, map[string]Frame{"node": sample(start, b)})
	b.Owner = uuid.New()
	state.Advance(start.Add(time.Second), map[string]Frame{"node": sample(start, b)})
	next := start.Add(30 * time.Second)
	h := state.Advance(next, map[string]Frame{"node": sample(next, b)}).Hours[start]
	if h.MeasuredMS != 60000 || h.AssignedMS != 0 || h.KnownMS != 0 || len(h.Members) > 0 {
		t.Fatal("conflicting identity", h)
	}
}

func TestGPUHistoryCalendar(t *testing.T) {
	now := time.Date(2028, 2, 29, 16, 1, 0, 0, time.UTC) // Wed March 1 in the lab
	for _, tst := range []struct {
		grain, last, previous string
		count                 int
	}{
		{"hour", "2028-03-01T23:00:00+08:00", "2028-02-29", 24},
		{"day", "2028-03-01T00:00:00+08:00", "2028-02-16", 14},
		{"week", "2028-02-28T00:00:00+08:00", "2027-12-12", 12},
		{"month", "2028-03-01T00:00:00+08:00", "2027-03-31", 12},
	} {
		w, err := NewWindow(now, tst.grain, "", "")
		if err != nil || len(w.Intervals) != tst.count || w.Intervals[tst.count-1].Start.Format(time.RFC3339) != tst.last ||
			w.Previous != tst.previous || w.Next != "" {
			t.Fatalf("%s, %v, %+v", tst.grain, err, w)
		}
		prev, err := NewWindow(now, tst.grain, w.Previous, "")
		if err != nil || prev.Next != "2028-03-01" || !prev.Selection.End.Equal(w.Selection.Start) {
			t.Fatalf("adjacent periods %v %v", prev, err)
		}
		focus := w.Intervals[0].Start.Format(time.RFC3339)
		f, err := NewWindow(now, tst.grain, w.Date, focus)
		if err != nil || f.Selection != w.Intervals[0] {
			t.Fatal("wrong bucket", focus)
		}
	}
}

func TestDistributedIdleRequiresBothHosts(t *testing.T) {
	start := time.Date(2026, 1, 3, 0, 0, 0, 0, time.UTC)
	left := Binding{Owner: uuid.New(), Execution: "pod-a", Group: "run", Source: "training", Count: 2}
	right := left
	right.Execution = "pod-b"
	cases := map[string]func(*Frame){
		"all quiet":        func(*Frame) {},
		"peer training":    func(f *Frame) { *f.Cards[0].Util = 95 },
		"peer stale":       func(f *Frame) { f.At = f.At.Add(-MaxGap) },
		"peer unobserved":  func(f *Frame) { f.Cards = nil },
		"mismatched owner": func(f *Frame) { f.Cards[0].Binding.Owner = uuid.New() },
		"different group":  func(f *Frame) { f.Cards[0].Binding.Group = "other" },
	}
	for name, change := range cases {
		t.Run(name, func(t *testing.T) {
			var state Checkpoint
			for i := 0; i <= 40; i++ {
				at := start.Add(time.Duration(i) * 30 * time.Second)
				a, b := sample(at, left), sample(at, right)
				if i == 20 {
					change(&b)
				}
				delta := state.Advance(at, map[string]Frame{"left": a, "right": b})
				want := 0
				if name == "all quiet" && i == 40 {
					want = 2
				}
				if delta == nil || len(delta.Episodes) != want {
					t.Fatalf("sample %d expected %d episodes, got %+v", i, want, delta)
				}
			}
		})
	}
}
