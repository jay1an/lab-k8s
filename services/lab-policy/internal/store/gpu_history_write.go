package store

import (
	"context"
	"time"

	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/gpuhistory"
)

// A concurrent replica or restart can see the very same device samples.
// Lock only our checkpoint, and advance it in the same transaction as the
// counters. No scheduler, workspace, billing or user rows are updated.
func (s *PG) RecordGPUHistory(ctx context.Context, received time.Time, fleet map[string]gpuhistory.Frame) error {
	return pgx.BeginFunc(ctx, s.pool, func(tx pgx.Tx) error {
		var checkpoint gpuhistory.Checkpoint
		if err := tx.QueryRow(ctx, `SELECT checkpoint FROM gpu_history_cursor WHERE singleton FOR UPDATE`).Scan(&checkpoint); err != nil {
			return err
		}
		delta := checkpoint.Advance(received, fleet)
		if delta == nil {
			return nil
		}

		batch := &pgx.Batch{}
		if delta.Prune {
			cutoff := gpuhistory.FirstDay(received)
			batch.Queue("DELETE FROM gpu_history_hours WHERE hour_at<$1", cutoff)
			batch.Queue("DELETE FROM gpu_history_quiet WHERE observed_until<=$1", cutoff)
		}
		for hour, row := range delta.Hours {
			batch.Queue(addHistoryHour, hour, row.CapacityMS, row.MeasuredMS, row.Weighted, row.KnownMS, row.AssignedMS)
			for member, u := range row.Members {
				batch.Queue(addHistoryUsage, hour, member.Owner, member.Source, u.AssignedMS, u.MeasuredMS, u.Weighted, u.LowComputeMS, u.PeakMemory)
			}
		}
		for _, event := range delta.Episodes {
			b := event.Binding
			batch.Queue(extendHistoryEpisode, b.Execution, event.Since, event.Until, b.Owner, b.Source, event.Node, event.Devices,
				event.PeakUtil, event.PeakMemory)
		}
		batch.Queue("UPDATE gpu_history_cursor SET checkpoint=$1 WHERE singleton", checkpoint)
		return tx.SendBatch(ctx, batch).Close()
	})
}

const addHistoryHour = `
    INSERT INTO gpu_history_hours AS h (hour_at,capacity_ms,measured_ms,weighted,known_ms,assigned_ms)
    VALUES ($1,$2,$3,$4,$5,$6)
    ON CONFLICT (hour_at) DO UPDATE SET
        capacity_ms=h.capacity_ms+excluded.capacity_ms,
        measured_ms=h.measured_ms+excluded.measured_ms,
        weighted=h.weighted+excluded.weighted,
        known_ms=h.known_ms+excluded.known_ms,
        assigned_ms=h.assigned_ms+excluded.assigned_ms`

const addHistoryUsage = `
    INSERT INTO gpu_history_usage AS u
        (hour_at,owner_id,source,assigned_ms,measured_ms,weighted,low_compute_ms,peak_memory_bytes)
    VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
    ON CONFLICT (hour_at,owner_id,source) DO UPDATE SET
        assigned_ms=u.assigned_ms+excluded.assigned_ms,
        measured_ms=u.measured_ms+excluded.measured_ms,
        weighted=u.weighted+excluded.weighted,
        low_compute_ms=u.low_compute_ms+excluded.low_compute_ms,
        peak_memory_bytes=greatest(u.peak_memory_bytes,excluded.peak_memory_bytes)`

const extendHistoryEpisode = `
    INSERT INTO gpu_history_quiet
        (execution,started_at,observed_until,owner_id,source,node,devices,peak_utilization,peak_memory_bytes)
    VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)
    ON CONFLICT (execution,started_at) DO UPDATE SET
        observed_until=excluded.observed_until,
        peak_utilization=excluded.peak_utilization,
        peak_memory_bytes=excluded.peak_memory_bytes`
