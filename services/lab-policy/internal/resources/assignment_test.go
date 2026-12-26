package resources

import (
	"encoding/json"
	"testing"
	"time"
)

func TestAssignmentValidity(t *testing.T) {
	now := time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)
	raw := json.RawMessage(`{"observed_at":"2026-01-01T00:00:00Z","status":"fresh","items":[
	{"gpu_uuid":"one","allocation":"allocated","pod":{"uid":"a"}},
	{"gpu_uuid":"one","allocation":"allocated","pod":{"uid":"a"}},
	{"gpu_uuid":"one","allocation":"allocated","pod":{"uid":"a"}},
	{"gpu_uuid":"two","allocation":"unallocated","pod":{"uid":"wrong"}},
	{"gpu_uuid":"three","allocation":"allocated","pod":{"uid":"c"}},
	{"gpu_uuid":"four","allocation":"mystery","pod":{"uid":"d"}}]}`)
	got, at := ReadAssignments(raw, now)
	if !at.Equal(now) || len(got) != 4 || got["one"].Allocation != "unknown" || got["one"].Pod != nil ||
		got["two"].Pod != nil || got["two"].Allocation != "unallocated" || got["three"].Pod.UID != "c" ||
		got["four"].Allocation != "unknown" || got["four"].Pod != nil {
		t.Fatal("ambiguous assignment did not fail closed", got)
	}
	for _, d := range []time.Duration{-3 * time.Minute, 3 * time.Minute} {
		if got, _ := ReadAssignments(raw, now.Add(d)); len(got) != 0 {
			t.Error("invalid assignment timestamp accepted", d)
		}
	}
}
