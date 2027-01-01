package credits

import (
	"testing"
	"time"
)

func TestDoubleCardExample(t *testing.T) {
	now := time.Date(2026, 12, 31, 15, 59, 0, 0, time.UTC)
	t4, version := Rate("tesla-t4-16gb")
	r := Run{Cards: 2, RateVersion: version, PointsPerHour: t4, Opened: now, MaxSeconds: 3 * 3600}
	if e := r.Measure(now); e.Held != 6*3600 || e.Used != 0 || e.State != "starting" {
		t.Fatal(e)
	}
	start := now.Add(time.Minute)
	end := start.Add(45 * time.Minute)
	if Month(now) != "2026-12" || Month(start) != "2027-01" {
		t.Fatal("wrong timezone")
	}
	r.Spans = []Span{{Start: start, Confirmed: end}}
	if e := r.Measure(end); e.Used != 5400 || e.Held != 16200 || e.Review {
		t.Fatal(e)
	}
	r.Spans[0].End = &end
	retired := end.Add(5 * time.Minute)
	r.Closed = &retired
	r.Outcome = "completed"
	if e := r.Measure(retired); e.Used != 5400 || e.Returned != 16200 || e.Held != 0 || e.Review {
		t.Fatal(e)
	}
	r.Outcome = "platform_failure"
	if e := r.Measure(retired); e.Used != 0 || e.Returned != 21600 || e.Waived != 5400 || e.CardSeconds != 5400 {
		t.Fatal(e)
	}
}

func TestReplacementAndMissingEnd(t *testing.T) {
	zero := time.Now().Truncate(time.Second)
	at := func(s int) *time.Time { t := zero.Add(time.Duration(s) * time.Second); return &t }
	r := Run{Source: "workspace", Cards: 1, PointsPerHour: 1, Opened: zero, Spans: []Span{
		{*at(70), *at(80), nil},
		{*at(10), *at(50), at(50)},
		{*at(10), *at(50), at(50)},
		{*at(25), *at(55), at(55)},
	}}
	if e := r.Measure(*at(1000)); e.CardSeconds != 55 || !e.Review {
		t.Fatal("overlap, gap or stale timer", e)
	}
	r.Closed, r.Outcome = at(150), "stopped"
	if e := r.Measure(*at(150)); e.Used != 55 || !e.Review {
		t.Fatal(e)
	}
	r.Stop = at(95)
	if e := r.Measure(*at(150)); e.Used != 70 || e.Review {
		t.Fatal("must cap at accepted stop", e)
	}
	r.PointsPerHour, _ = Rate("future-gpu")
	if e := r.Measure(*at(150)); e.Used != 0 || e.CardSeconds != 70 || !e.Review {
		t.Fatal(e)
	}
	r.Spans = nil
	if e := r.Measure(*at(150)); e.Used != 0 || !e.Review {
		t.Fatal(e)
	}
}

func TestTwoHostsChargeIndependentIntervalsOnce(t *testing.T) {
	start := time.Date(2027, 1, 1, 8, 0, 0, 0, time.UTC)
	end := start.Add(time.Minute)
	a := Span{Start: start, Confirmed: end, End: &end}
	b := Span{Start: start.Add(10 * time.Second), Confirmed: end, End: &end}
	run := Run{Source: "training", NodeCount: 2, Cards: 4, Opened: start, Closed: &end, MaxSeconds: 300,
		Outcome: "completed", PointsPerHour: 1, Spans: []Span{a, a}, PeerSpans: []Span{b, b}}
	if v := run.Measure(end); v.CardSeconds != 220 || v.Used != 220 || v.Returned != 980 || v.Review {
		t.Fatalf("double charge or lost evidence: %+v", v)
	}
	run.PeerSpans = nil
	if v := run.Measure(end); v.CardSeconds != 120 || !v.Review {
		t.Fatalf("missing peer: %+v", v)
	}
	run.Outcome = "cancelled"
	run.Closed = &end
	run.PeerSpans = []Span{{Start: b.Start, Confirmed: end.Add(-time.Second)}}
	if v := run.Measure(end); v.CardSeconds != 220 || v.Held != 0 || v.Review {
		t.Fatalf("cancel: %+v", v)
	}
}
