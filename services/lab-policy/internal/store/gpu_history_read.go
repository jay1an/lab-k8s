package store

import (
	"context"
	"time"

	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/gpuhistory"
)

type GPUHistory struct {
	AsOf         time.Time          `json:"as_of"`
	Since        *time.Time         `json:"tracking_since"`
	Latest       *time.Time         `json:"last_sample_at"`
	Cards        int64              `json:"cards"`
	Fresh        int64              `json:"fresh_cards"`
	Grain        string             `json:"grain"`
	Date         string             `json:"date"`
	Today        string             `json:"today"`
	FirstDate    string             `json:"first_date"`
	Previous     string             `json:"previous_date"`
	Next         string             `json:"next_date"`
	QuietMinutes int                `json:"quiet_minutes"`
	LowPercent   int                `json:"low_percent"`
	LowBytes     int64              `json:"low_bytes"`
	Buckets      []GPUHistoryBucket `json:"buckets"`
	Selection    GPUHistoryBucket   `json:"selection"`
	Users        []GPUHistoryUser   `json:"users"`
}

type GPUHistoryBucket struct {
	gpuhistory.Interval
	Capacity    int64    `json:"capacity_ms"`
	Measured    int64    `json:"measured_ms"`
	Utilization *float64 `json:"utilization_percent"`
	Known       int64    `json:"allocation_known_ms"`
	Assigned    int64    `json:"assigned_ms"`
}

func historyBucket(p gpuhistory.Interval, t gpuhistory.Totals) GPUHistoryBucket {
	return GPUHistoryBucket{p, t.CapacityMS, t.MeasuredMS, t.Mean(), t.KnownMS, t.AssignedMS}
}

// Keep summary, chart, verified attribution and latest streaks at one
// database revision. No remote calls and no lookups per subject.
func (s *PG) GPUHistory(ctx context.Context, w gpuhistory.Window, now time.Time) (GPUHistory, error) {
	loc := w.Earliest.Location()
	result := GPUHistory{
		AsOf: now, Grain: w.Grain, Date: w.Date, Today: now.In(loc).Format(time.DateOnly),
		FirstDate: w.Earliest.Format(time.DateOnly), Previous: w.Previous, Next: w.Next,
		QuietMinutes: int(gpuhistory.QuietWindow / time.Minute), LowPercent: gpuhistory.LowPercent, LowBytes: gpuhistory.LowBytes,
		Users: []GPUHistoryUser{},
	}
	err := s.readSnapshot(ctx, func(tx pgx.Tx) error {
		var state gpuhistory.Checkpoint
		if err := tx.QueryRow(ctx, "SELECT checkpoint FROM gpu_history_cursor WHERE singleton").Scan(&state); err != nil {
			return err
		}
		if !state.Since.IsZero() {
			result.Since = &state.Since
			if state.Since.After(w.Earliest) {
				result.FirstDate = state.Since.In(loc).Format(time.DateOnly)
			}
		}
		if !state.LastMeasured.IsZero() {
			result.Latest = &state.LastMeasured
		}
		if state.Since.IsZero() || result.Previous < result.FirstDate {
			result.Previous = ""
		}
		for _, n := range state.Nodes {
			result.Cards += n.Capacity
			if now.Sub(n.At) < gpuhistory.MaxGap {
				for _, c := range n.Cards {
					if c.Util != nil {
						result.Fresh++
					}
				}
			}
		}
		if err := result.readTrend(ctx, tx, w, state); err != nil {
			return err
		}
		return result.readUsage(ctx, tx, w, state)
	})
	return result, err
}

func (v *GPUHistory) readTrend(ctx context.Context, tx pgx.Tx, w gpuhistory.Window, state gpuhistory.Checkpoint) error {
	first, last := w.Intervals[0].Start, w.Intervals[len(w.Intervals)-1].End
	if first.Before(w.Earliest) {
		first = w.Earliest
	}
	rows, err := tx.Query(ctx, `
        SELECT hour_at,capacity_ms,measured_ms,weighted,known_ms,assigned_ms
        FROM gpu_history_hours WHERE hour_at >= $1 AND hour_at < $2`, first, last)
	if err != nil {
		return err
	}
	defer rows.Close()
	hours := map[time.Time]gpuhistory.Totals{}
	for rows.Next() {
		var at time.Time
		var t gpuhistory.Totals
		if err := rows.Scan(&at, &t.CapacityMS, &t.MeasuredMS, &t.Weighted, &t.KnownMS, &t.AssignedMS); err != nil {
			return err
		}
		hours[at.UTC()] = t
	}
	if err := rows.Err(); err != nil {
		return err
	}
	// Even a stopped recorder must not make yesterday's short valid
	// interval appear to cover an outage. This overlay is never persisted.
	for at, ms := range state.MissingCapacity(v.AsOf) {
		t := hours[at]
		t.CapacityMS += ms
		hours[at] = t
	}
	var selected gpuhistory.Totals
	for _, p := range w.Intervals {
		var totals gpuhistory.Totals
		for at := p.Start.UTC(); at.Before(p.End); at = at.Add(time.Hour) {
			totals.Add(hours[at])
		}
		v.Buckets = append(v.Buckets, historyBucket(p, totals))
		if !p.Start.Before(w.Selection.Start) && !p.End.After(w.Selection.End) {
			selected.Add(totals)
		}
	}
	v.Selection = historyBucket(w.Selection, selected)
	return nil
}
