package store

import (
	"encoding/json"
	"sync"
	"testing"
	"time"
)

func TestQuietRequiresBothMeasurements(t *testing.T) {
	for _, tt := range []struct {
		percent, memory string
		want            bool
	}{
		{"0", "0", true},
		{"4.999", "536870911", true},
		{"5", "0", false},
		{"0", "536870912", false},
		{"null", "0", false},
		{"0", "null", false},
		{"", "0", false},
		{"0", "", false},
		{"-1", "0", false},
		{"0", "-1", false},
		{"0", "1.5", false},
		{"\"low\"", "0", false},
	} {
		c := snapshotCard{Utilization: json.RawMessage(tt.percent), MemoryUsed: json.RawMessage(tt.memory)}
		if c.quiet() != tt.want {
			t.Errorf("unexpected activity result for %+v", tt)
		}
	}
}

func TestGPUActivityContinuousEvidence(t *testing.T) {
	key := committedCard{id: "first"}
	start := time.Unix(1800000000, 0).UTC()
	var a gpuActivity
	sample := func(at time.Time, pod, card string) {
		t.Helper()
		a.update(at, map[committedCard]idleSample{key: {pod: pod, cards: []string{card}, node: "a", at: at, until: at.Add(maxSampleGap)}})
	}
	check := func(at time.Time, expected bool) {
		t.Helper()
		if _, ok := a.sustained(key, at); ok != expected {
			t.Fatalf("sustained at %s should be %t", at, expected)
		}
	}
	step := 10 * time.Second
	for d := time.Duration(0); d <= activityWindow; d += step {
		sample(start.Add(d), "pod1", "card1")
		check(start.Add(d), d == activityWindow)
	}
	last := start.Add(activityWindow)
	check(last.Add(maxSampleGap), false)
	sample(last.Add(-5*time.Second), "late", "reply")
	check(last, true)
	for _, change := range []struct {
		pod, card string
		gap       time.Duration
	}{
		{"pod2", "card1", step},
		{"pod2", "card2", step},
		{"pod2", "card2", maxSampleGap + time.Second},
	} {
		last = last.Add(change.gap)
		sample(last, change.pod, change.card)
		check(last, false)
		for d := step; d <= activityWindow; d += step {
			sample(last.Add(d), change.pod, change.card)
		}
		last = last.Add(activityWindow)
		check(last, true)
	}
	a.update(last, nil)
	check(last, false)
}

func TestGPUActivityConcurrentReaders(t *testing.T) {
	var a gpuActivity
	var wg sync.WaitGroup
	for i := 0; i < 8; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for j := 0; j < 100; j++ {
				now := time.Now()
				if i%2 == 0 {
					a.update(now, map[committedCard]idleSample{{id: "key"}: {at: now, until: now.Add(maxSampleGap)}})
				}
				if _, ok := a.sustained(committedCard{id: "key"}, now); ok {
					t.Error("parallel updates accelerated activity clock")
				}
			}
		}()
	}
	wg.Wait()
}
