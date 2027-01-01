// Package credits projects verified GPU execution intervals into a
// simulation. It has no dependency on the admission or scheduling engine.
package credits

import (
	"sort"
	"time"

	"github.com/google/uuid"
)

const t4SKU = "tesla-t4-16gb"

var zone = time.FixedZone("UTC+8", 8*60*60)

func Month(at time.Time) string { return at.In(zone).Format("2006-01") }

// Rate keys are immutable GPU catalogue IDs. Unpriced successors must
// never silently inherit the T4 multiplier.
func Rate(sku string) (int, string) {
	if sku == t4SKU {
		return 1, "t4-v1"
	}
	return 0, "unpriced"
}

func Rates() map[string]int {
	rate, _ := Rate(t4SKU)
	return map[string]int{t4SKU: rate}
}

type Span struct {
	Start     time.Time
	Confirmed time.Time
	End       *time.Time
}

// Run is a single dispatch, not a workspace's whole history. An optional
// stop time is the confirmed Coder stop request, not its cleanup completion.
type Run struct {
	NodeCount     int
	PeerSpans     []Span
	Source        string
	ID            uuid.UUID
	GPUType       string
	Cards         int
	RateVersion   string
	PointsPerHour int
	Opened        time.Time
	MaxSeconds    int
	QueueSeconds  int
	Closed        *time.Time
	Outcome       string
	Stop          *time.Time
	Spans         []Span
}

// All point values use integer point-seconds. Only the UI divides by 3600.
// Occupancy, simulated cost and unused estimates are intentionally distinct.
type Totals struct {
	CardSeconds int64 `json:"card_seconds"`
	Used        int64 `json:"used_point_seconds"`
	Held        int64 `json:"held_point_seconds"`
	Returned    int64 `json:"returned_point_seconds"`
	Waived      int64 `json:"waived_point_seconds"`
}

func (t *Totals) Add(x Totals) {
	t.CardSeconds += x.CardSeconds
	t.Used += x.Used
	t.Held += x.Held
	t.Returned += x.Returned
	t.Waived += x.Waived
}

type Entry struct {
	Totals
	ID            uuid.UUID  `json:"id"`
	Source        string     `json:"source"`
	GPUType       string     `json:"gpu_type_id"`
	Cards         int        `json:"cards"`
	RateVersion   string     `json:"rate_version"`
	PointsPerHour int        `json:"points_per_hour"`
	AssignedAt    time.Time  `json:"assigned_at"`
	StartedAt     *time.Time `json:"started_at,omitempty"`
	Through       *time.Time `json:"through,omitempty"`
	MaxSeconds    int        `json:"max_seconds"`
	QueueSeconds  int        `json:"queue_seconds"`
	State         string     `json:"state"`
	Outcome       string     `json:"outcome,omitempty"`
	Review        bool       `json:"review"`
}

type interval struct{ start, end time.Time }

func earlier(a, b *time.Time) *time.Time {
	if a == nil || (b != nil && b.Before(*a)) {
		return b
	}
	return a
}

// Only use a confirmed termination or accepted cancellation as an endpoint.
// Periodic evidence may establish a lower bound while the process runs.
// Lack of an endpoint is never permission to charge until the next scan.
func (r Run) intervals(now time.Time) ([]interval, bool) {
	var spans []interval
	review := false
	limit := earlier(r.Closed, r.Stop)
	if r.MaxSeconds > 0 {
		deadline := r.Opened.Add(time.Duration(r.MaxSeconds) * time.Second)
		limit = earlier(limit, &deadline)
	}
	for _, s := range r.Spans {
		start := s.Start
		if start.Before(r.Opened) {
			start = r.Opened
		}
		end := s.End
		if end == nil {
			// A stopping transition may be accepted between two consecutive
			// reports. Do not bridge a long outage or a replacement gap.
			accepted := r.Stop != nil || r.Outcome == "cancelled" || r.Outcome == "deadline"
			if accepted && limit != nil && limit.Sub(s.Confirmed) <= 90*time.Second {
				end = limit
			} else {
				end = &s.Confirmed
				// A paired failure may confirm the running sibling in the
				// same transaction as the stop. There is no unobserved gap
				// in that case, and no need to invent an exit timestamp.
				covered := r.Source == "training" && r.NodeCount == 2 && r.Outcome == "script_error" &&
					r.Closed != nil && s.Confirmed.Equal(*r.Closed)
				if !covered && (r.Closed != nil || now.Sub(s.Confirmed) > 90*time.Second) {
					review = true
				}
			}
		}
		end = earlier(end, limit)
		if end.Before(start) {
			review = true
			continue
		}
		spans = append(spans, interval{start, *end})
	}
	sort.Slice(spans, func(i, j int) bool { return spans[i].start.Before(spans[j].start) })
	return spans, review
}

// Union overlapped or duplicated Pod lifetimes, including a rolling
// replacement. Add fractional durations before truncating to whole seconds.
func union(spans []interval) (time.Time, time.Time, int64) {
	first, through := spans[0].start, spans[0].start
	var duration time.Duration
	for _, s := range spans {
		start := s.start
		if start.Before(through) {
			start = through
		}
		if s.end.After(start) {
			duration += s.end.Sub(start)
			through = s.end
		}
	}
	return first, through, int64(duration / time.Second)
}

func (r Run) Measure(now time.Time) Entry {
	e := Entry{ID: r.ID, Source: r.Source, GPUType: r.GPUType, Cards: r.Cards, RateVersion: r.RateVersion, PointsPerHour: r.PointsPerHour,
		AssignedAt: r.Opened, MaxSeconds: r.MaxSeconds, QueueSeconds: r.QueueSeconds, Outcome: r.Outcome}
	e.Review = r.Outcome == "unconfirmed"
	groups := [][]Span{r.Spans}
	if r.NodeCount == 2 {
		groups = append(groups, r.PeerSpans)
	}
	for _, group := range groups {
		r.Spans = group
		spans, review := r.intervals(now)
		e.Review = e.Review || review
		if len(spans) == 0 {
			if len(groups) > 1 && r.Closed != nil && r.Outcome == "completed" {
				e.Review = true
			}
			continue
		}
		first, through, seconds := union(spans)
		e.StartedAt = earlier(e.StartedAt, &first)
		if e.Through == nil || through.After(*e.Through) {
			e.Through = &through
		}
		e.CardSeconds += seconds * int64(r.Cards/len(groups))
	}
	e.Used = e.CardSeconds * int64(r.PointsPerHour)
	switch {
	case r.Outcome == "platform_failure" || r.Outcome == "not_started" || r.Outcome == "unconfirmed":
		e.State = "waived"
		e.Waived, e.Used = e.Used, 0
	case r.Closed == nil && e.StartedAt == nil:
		e.State = "starting"
		e.Review = now.Sub(r.Opened) > 3*time.Minute
	case r.Closed == nil:
		e.State = "running"
	default:
		e.State = "closed"
		if e.StartedAt == nil {
			e.Review = true
		}
	}
	if r.PointsPerHour == 0 {
		e.Review = true
	}
	remaining := max(0, int64(r.MaxSeconds)*int64(r.Cards)*int64(r.PointsPerHour)-e.Used)
	if r.Closed == nil {
		e.Held = remaining
	} else {
		e.Returned = remaining
	}
	return e
}
