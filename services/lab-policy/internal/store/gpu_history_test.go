package store_test

import (
	"context"
	"encoding/json"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/gpuhistory"
	"lab.internal/lab-policy/internal/store"
	"lab.internal/lab-policy/internal/testdb"
)

func TestGPUHistoryPersistAcrossMidnight(t *testing.T) {
	db := testdb.Open(t)
	ctx := t.Context()
	owner, peer := uuid.New(), uuid.New()
	for id, username := range map[uuid.UUID]string{owner: "gpustudent", peer: "gpuresearch"} {
		if _, err := db.EnsureSubject(ctx, id, username, username); err != nil {
			t.Fatal(err)
		}
	}
	// The lab crosses day, week and month at the same instant.
	start := time.Date(2026, 5, 31, 15, 50, 0, 0, time.UTC)
	until := start.Add(20 * time.Minute)
	frame := func(at time.Time) map[string]gpuhistory.Frame {
		user := &gpuhistory.Binding{Execution: "private-fingerprint", Owner: owner, Source: "workspace", Count: 2}
		trainee := &gpuhistory.Binding{Execution: "private-run", Owner: peer, Source: "training", Count: 1}
		busy := float64(80)
		used := int64(6 << 30)
		return map[string]gpuhistory.Frame{
			"test-a": {Capacity: 2, At: at, AssignedAt: at, Cards: []gpuhistory.Card{
				{Key: "key1", Index: 0, Allocation: "allocated", Binding: user, Util: new(float64), Used: new(int64)},
				{Key: "key2", Index: 1, Allocation: "allocated", Binding: user, Util: new(float64), Used: new(int64)},
			}},
			"test-b": {Capacity: 2, At: at, AssignedAt: at, Cards: []gpuhistory.Card{
				{Key: "key3", Index: 0, Allocation: "allocated", Binding: trainee, Util: &busy, Used: &used},
				{Key: "key4", Index: 1, Allocation: "unallocated", Util: new(float64), Used: new(int64)},
			}},
		}
	}
	write := func(at time.Time, fleet map[string]gpuhistory.Frame) {
		t.Helper()
		if err := db.RecordGPUHistory(ctx, at, fleet); err != nil {
			t.Fatal(err)
		}
	}
	read := func(now time.Time, grain, date, focus string) store.GPUHistory {
		t.Helper()
		w, err := gpuhistory.NewWindow(now, grain, date, focus)
		if err != nil {
			t.Fatal(err)
		}
		v, err := db.GPUHistory(ctx, w, now)
		if err != nil {
			t.Fatal(err)
		}
		return v
	}
	empty := read(start, "hour", "", "")
	if len(empty.Buckets) != 24 || empty.Since != nil || empty.Users == nil || empty.Selection.Utilization != nil {
		t.Fatal(empty)
	}
	for i := 0; i < 40; i++ {
		at := start.Add(time.Duration(i) * 30 * time.Second)
		write(at, frame(at))
		write(at.Add(10*time.Second), frame(at))
	}
	if u := read(until, "week", "", "").Users[0]; u.Count != 0 {
		t.Fatal("short span qualified")
	}
	// Concurrent replicas, then an older inventory response.
	results := make(chan error, 4)
	for i := range cap(results) {
		go func() { results <- db.RecordGPUHistory(ctx, until.Add(time.Duration(i)*time.Second), frame(until)) }()
	}
	for range cap(results) {
		if err := <-results; err != nil {
			t.Fatal(err)
		}
	}
	write(start, frame(start))
	// Replaying migrations after a restore must preserve both the
	// aggregates and their cursor. The same sample must remain a no-op.
	if _, err := db.Pool().Exec(ctx, "DELETE FROM schema_migrations WHERE version=47"); err != nil {
		t.Fatal(err)
	}
	if err := db.Migrate(ctx); err != nil {
		t.Fatal(err)
	}
	write(until.Add(4*time.Second), frame(until))
	now := until.Add(5 * time.Second)
	for _, grain := range []string{"day", "week", "month"} {
		v := read(now, grain, "", "")
		if v.Cards != 4 || v.Fresh != 4 || !v.Since.Equal(start) || !v.Latest.Equal(until) || len(v.Users) != 2 {
			t.Fatalf("source clocks %+v", v)
		}
		if v.Selection.Capacity != 4800000 || v.Selection.Measured != 4800000 || *v.Selection.Utilization != 20 ||
			v.Selection.Known != 4800000 || v.Selection.Assigned != 3600000 {
			t.Fatal("wrong totals", v.Selection)
		}
		for _, b := range v.Buckets[len(v.Buckets)-2:] {
			if b.Measured != 2400000 || b.Assigned != 1800000 || *b.Utilization != 20 {
				t.Fatal("calendar split", b)
			}
		}
		u := v.Users[0]
		if u.Username != "gpustudent" || u.Count != 1 || u.Current != 1 || u.Assigned != 2400000 ||
			u.Quiet != 2400000 || u.LowCompute != 2400000 || len(u.Recent) != 1 || len(u.Longest.Devices) != 2 ||
			u.Longest.Overlap != 1200000 || !u.Longest.Current {
			t.Fatalf("dual-card evidence: %+v", u)
		}
		if u := v.Users[1]; u.Current != 0 || u.Count != 0 || u.Longest != nil || *u.PeakMemory != 6<<30 ||
			u.LowCompute != 0 || *u.Utilization != 80 || u.Source != "training" {
			t.Fatal("busy device flagged", u)
		}
		raw, err := json.Marshal(v)
		if err != nil || strings.Contains(string(raw), "private-") || strings.Contains(string(raw), owner.String()) {
			t.Fatal("leaked evidence")
		}
		sel := read(now, grain, "", v.Buckets[len(v.Buckets)-2].Start.Format(time.RFC3339))
		if u := sel.Users[0]; u.Current != 0 || u.Quiet != 1200000 || u.Longest.Overlap != 600000 || u.Longest.Current ||
			sel.Selection.Assigned != 1800000 {
			t.Fatal("focus did not clip episode", u)
		}
	}
	if u := read(now, "hour", "2026-05-31", "").Users[0]; u.Current != 0 || u.Assigned != 1200000 {
		t.Fatal("past day", u)
	}
	stale := read(until.Add(time.Minute), "day", "", "")
	if stale.Fresh != 0 || stale.Selection.Capacity != 5040000 || stale.Users[0].Current != 0 {
		t.Fatal("stale snapshot")
	}
	at := until.Add(30 * time.Second)
	write(at, frame(at))
	write(at.Add(time.Second), nil)
	v := read(at.Add(2*time.Second), "day", "", "")
	if u := v.Users[0]; u.Count != 1 || u.Current != 0 || u.Longest.Overlap != 1230000 || u.Quiet != 2460000 {
		t.Fatal("failed read kept streak open, or split it", u)
	}
	// The first half of the episode has aged out. Even before the next
	// pruning pass, a calendar starting in May may count only June's part.
	boundary := start.AddDate(0, 0, gpuhistory.RetentionDays)
	for _, grain := range []string{"hour", "day", "week", "month"} {
		oldest := read(boundary, grain, "2026-06-01", "")
		if oldest.FirstDate != "2026-06-01" || oldest.Previous != "" || len(oldest.Users) != 2 ||
			oldest.Selection.Measured != 4*630000 || oldest.Selection.Assigned != 3*630000 {
			t.Fatalf("%s counted expired card time: %+v", grain, oldest.Selection)
		}
		u := oldest.Users[0]
		if u.Current != 0 || u.Count != 1 || u.Longest == nil || !u.Longest.Start.Equal(start) ||
			u.Longest.Overlap != 630000 || u.Quiet != 2*630000 {
			t.Fatalf("%s lost or overcounted a cross-midnight interval: %+v", grain, u)
		}
	}
	// Simulate a retention boundary without replaying a year's observations.
	later := start.AddDate(1, 2, 0)
	if _, err := db.Pool().Exec(ctx, `UPDATE gpu_history_cursor SET checkpoint='{}'`); err != nil {
		t.Fatal(err)
	}
	write(later, frame(later))
	requireNoHistory(t, ctx, db)
}

func requireNoHistory(t *testing.T, ctx context.Context, db *store.PG) {
	t.Helper()
	var empty bool
	if err := db.Pool().QueryRow(ctx, `SELECT NOT EXISTS(SELECT FROM gpu_history_quiet)
        AND NOT EXISTS(SELECT FROM gpu_history_usage) AND NOT EXISTS(SELECT FROM gpu_history_hours)`).Scan(&empty); err != nil || !empty {
		t.Fatal("pruning", err)
	}
}
