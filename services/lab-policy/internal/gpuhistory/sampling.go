// Package gpuhistory summarizes consecutive observations. It neither reads
// nor changes the credit ledger, scheduler or live reminder window.
package gpuhistory

import (
	"crypto/sha256"
	"fmt"
	"math"
	"time"

	"github.com/google/uuid"
)

const (
	MaxGap        = 45 * time.Second
	QuietWindow   = 20 * time.Minute
	LowPercent    = 5
	LowBytes      = 512 << 20
	RetentionDays = 400
)

// The live courtesy reminder and historical review use identical thresholds.
// A missing reading, including missing memory use, is not a zero.
func Quiet(util *float64, used *int64) bool {
	return util != nil && *util >= 0 && *util < LowPercent &&
		used != nil && *used >= 0 && *used < LowBytes
}

// All raw device and workload identifiers stay outside the checkpoint.
func Fingerprint(id string) string {
	if id == "" {
		return ""
	}
	return fmt.Sprintf("%x", sha256.Sum256([]byte(id)))
}

type Binding struct {
	Group     string `json:",omitempty"`
	Execution string
	Owner     uuid.UUID
	Source    string
	Count     int64
}

type Card struct {
	Key        string
	Index      int
	Util       *float64
	Used       *int64
	Allocation string
	Binding    *Binding
}

type Frame struct {
	Capacity   int64
	At         time.Time
	AssignedAt time.Time
	Cards      []Card // Sorted by device index. Empty indicates lost evidence.
	Streaks    map[string]Streak
}

type Checkpoint struct {
	Since        time.Time
	Received     time.Time
	LastMeasured time.Time
	Nodes        map[string]Frame
}

// Counter fields are additive and independent. Telemetry can be valid
// without a trusted assignment, and an assignment can lack a known owner.
type Load struct {
	AssignedMS int64
	MeasuredMS int64
	Weighted   float64
}

func (c *Load) Mean() *float64 {
	if c.MeasuredMS == 0 {
		return nil
	}
	v := math.Min(100, c.Weighted/float64(c.MeasuredMS))
	return &v
}

type Totals struct {
	Load
	CapacityMS int64
	KnownMS    int64
}

func (t *Totals) Add(v Totals) {
	t.CapacityMS += v.CapacityMS
	t.MeasuredMS += v.MeasuredMS
	t.Weighted += v.Weighted
	t.KnownMS += v.KnownMS
	t.AssignedMS += v.AssignedMS
}

type Account struct {
	Owner  uuid.UUID
	Source string
}

type Usage struct {
	Load
	LowComputeMS int64
	PeakMemory   *int64
}

type Hour struct {
	Totals
	Members map[Account]*Usage
}

type Changes struct {
	Hours    map[time.Time]*Hour
	Episodes []Episode
	Prune    bool
}

func (f Frame) paired(old Frame) bool {
	return !old.AssignedAt.IsZero() && f.AssignedAt.After(old.AssignedAt) &&
		f.AssignedAt.Sub(old.AssignedAt) <= MaxGap && f.At.Sub(old.At) <= MaxGap
}

// Close an interval only when its two endpoints agree on device identity.
// Trapezoidal weighting is a sampling estimate, not kernel busy time.
func (h *Hour) record(ms int64, old, next Frame) {
	h.CapacityMS += old.Capacity * ms
	if next.At.Sub(old.At) > MaxGap || len(old.Cards) == 0 || len(next.Cards) == 0 {
		return
	}
	prev := make(map[string]Card, len(old.Cards))
	for _, c := range old.Cards {
		prev[c.Key] = c
	}
	for _, c := range next.Cards {
		p, ok := prev[c.Key]
		if !ok || c.Key == "" {
			continue
		}
		measured := p.Util != nil && c.Util != nil
		var weighted float64
		if measured {
			weighted = (*p.Util + *c.Util) / 2 * float64(ms)
			h.MeasuredMS += ms
			h.Weighted += weighted
		}
		if !next.paired(old) || p.Allocation != c.Allocation {
			continue
		}
		switch c.Allocation {
		case "unallocated":
			h.KnownMS += ms
			continue
		case "allocated":
			h.KnownMS += ms
			h.AssignedMS += ms
		default:
			continue
		}
		if p.Binding == nil || c.Binding == nil || *c.Binding != *p.Binding {
			continue
		}
		key := Account{c.Binding.Owner, c.Binding.Source}
		u := h.Members[key]
		if u == nil {
			u = &Usage{}
			h.Members[key] = u
		}
		u.AssignedMS += ms
		if measured {
			u.MeasuredMS += ms
			u.Weighted += weighted
			if *p.Util < LowPercent && *c.Util < LowPercent {
				u.LowComputeMS += ms
			}
		}
		for _, used := range []*int64{p.Used, c.Used} {
			if used != nil && (u.PeakMemory == nil || *used > *u.PeakMemory) {
				u.PeakMemory = used
			}
		}
	}
}
