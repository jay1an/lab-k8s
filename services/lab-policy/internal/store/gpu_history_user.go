package store

import (
	"context"
	"sort"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/gpuhistory"
)

type GPUHistoryUser struct {
	GPUUser
	Owner        uuid.UUID        `json:"-"`
	Verification bool             `json:"verification"`
	Source       string           `json:"source"`
	Assigned     int64            `json:"assigned_ms"`
	Measured     int64            `json:"measured_ms"`
	Utilization  *float64         `json:"utilization_percent"`
	LowCompute   int64            `json:"low_compute_ms"`
	PeakMemory   *int64           `json:"peak_memory_bytes"`
	Count        int              `json:"quiet_count"`
	Quiet        int64            `json:"quiet_card_ms"`
	Current      int              `json:"current_count"`
	Longest      *GPUHistorySpan  `json:"longest"`
	Recent       []GPUHistorySpan `json:"recent"`
}

type GPUHistorySpan struct {
	Start      time.Time `json:"start"`
	Until      time.Time `json:"observed_until"`
	Overlap    int64     `json:"overlap_ms"`
	Node       string    `json:"node"`
	Devices    []int     `json:"devices"`
	PeakUtil   float64   `json:"peak_utilization_percent"`
	PeakMemory int64     `json:"peak_memory_bytes"`
	Current    bool      `json:"current"`
}

func (v *GPUHistory) readUsage(ctx context.Context, tx pgx.Tx, w gpuhistory.Window, state gpuhistory.Checkpoint) error {
	p := w.Selection
	if p.Start.Before(w.Earliest) {
		p.Start = w.Earliest
	}
	if !p.Start.Before(p.End) {
		return nil
	}
	rows, err := tx.Query(ctx, `
        SELECT h.owner_id,s.username,s.display_name,h.source,
            sum(h.assigned_ms)::bigint,sum(h.measured_ms)::bigint,sum(h.weighted),
            sum(h.low_compute_ms)::bigint,max(h.peak_memory_bytes)
        FROM gpu_history_usage h JOIN subjects s ON s.coder_user_id=h.owner_id
        WHERE h.hour_at >= $1 AND h.hour_at < $2 GROUP BY h.owner_id,s.username,s.display_name,h.source`, p.Start, p.End)
	if err != nil {
		return err
	}
	defer rows.Close()
	users := map[gpuhistory.Account]*GPUHistoryUser{}
	for rows.Next() {
		u := &GPUHistoryUser{Recent: []GPUHistorySpan{}}
		var load gpuhistory.Load
		if err := rows.Scan(&u.Owner, &u.Username, &u.DisplayName, &u.Source, &u.Assigned, &u.Measured, &load.Weighted,
			&u.LowCompute, &u.PeakMemory); err != nil {
			return err
		}
		load.MeasuredMS = u.Measured
		u.Utilization = load.Mean()
		users[gpuhistory.Account{Owner: u.Owner, Source: u.Source}] = u
	}
	if err := rows.Err(); err != nil {
		return err
	}
	if len(users) == 0 {
		return nil
	}
	if err := readQuiet(ctx, tx, users, state, p, v.AsOf); err != nil {
		return err
	}
	for _, u := range users {
		v.Users = append(v.Users, *u)
	}
	sort.Slice(v.Users, func(i, j int) bool {
		a, b := v.Users[i], v.Users[j]
		switch {
		case a.Current != b.Current:
			return a.Current > b.Current
		case a.Quiet != b.Quiet:
			return a.Quiet > b.Quiet
		case a.Assigned != b.Assigned:
			return a.Assigned > b.Assigned
		case a.Username != b.Username:
			return a.Username < b.Username
		default:
			return a.Source < b.Source
		}
	})
	return nil
}

// Count every overlapping episode, but keep the response bounded per
// account. Threshold qualification spans calendar boundaries. Only the
// overlap contributes to the selected range's card-time and longest span.
func readQuiet(ctx context.Context, tx pgx.Tx, users map[gpuhistory.Account]*GPUHistoryUser,
	state gpuhistory.Checkpoint, p gpuhistory.Interval, now time.Time) error {
	rows, err := tx.Query(ctx, `
        SELECT owner_id,source,execution,started_at,observed_until,node,devices,peak_utilization,peak_memory_bytes
        FROM gpu_history_quiet WHERE observed_until>$1 AND started_at<$2
        ORDER BY observed_until DESC,started_at,execution`, p.Start, p.End)
	if err != nil {
		return err
	}
	defer rows.Close()
	for rows.Next() {
		var user gpuhistory.Account
		var key string
		var e GPUHistorySpan
		if err := rows.Scan(&user.Owner, &user.Source, &key, &e.Start, &e.Until, &e.Node, &e.Devices, &e.PeakUtil, &e.PeakMemory); err != nil {
			return err
		}
		u := users[user]
		if u == nil {
			continue
		}
		e.Start, e.Until = e.Start.UTC(), e.Until.UTC()
		e.Overlap = min(e.Until.UnixMilli(), p.End.UnixMilli()) - max(e.Start.UnixMilli(), p.Start.UnixMilli())
		if e.Overlap <= 0 {
			continue
		}
		node := state.Nodes[e.Node]
		streak, ok := node.Streaks[key]
		e.Current = ok && node.At.Equal(e.Until) && e.Start.Equal(streak.Since) && now.Before(p.End) &&
			!now.Before(e.Until) && now.Sub(e.Until) < gpuhistory.MaxGap
		if e.Current {
			u.Current++
		}
		u.Count++
		u.Quiet += e.Overlap * int64(len(e.Devices))
		if u.Longest == nil || e.Overlap > u.Longest.Overlap {
			u.Longest = &e
		}
		if len(u.Recent) < 5 {
			u.Recent = append(u.Recent, e)
		}
	}
	return rows.Err()
}
