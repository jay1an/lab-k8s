package store

import (
	"context"
	"time"

	"lab.internal/lab-policy/internal/model"
)

// RefreshGPUType replaces capacity from a trusted inventory observation. It
// derives available from total minus active reservations, so a refresh cannot
// erase a live hold or double-count a COMMITTED instance.
func (s *PG) RefreshGPUType(ctx context.Context, typeID string, total *int, known bool, observedAt time.Time) (*model.GPUType, error) {
	return s.RefreshGPUTypeObserved(ctx, typeID, total, known, observedAt, time.Now().UTC())
}

// RefreshGPUTypeObserved separates the source observation time from the local
// receive time. The former is persisted and ordered; the latter is only used
// for freshness/future checks and updated_at.
func (s *PG) RefreshGPUTypeObserved(ctx context.Context, typeID string, total *int, known bool,
	observedAt, receivedAt time.Time) (*model.GPUType, error) {
	return s.refreshGPUType(ctx, typeID, total, known, observedAt, receivedAt, nil, nil)
}

func (s *PG) refreshGPUType(ctx context.Context, typeID string, total *int, known bool,
	observedAt, receivedAt time.Time, externalIn *int, nodes []trainingNode) (*model.GPUType, error) {
	if observedAt.IsZero() || observedAt.After(receivedAt.Add(2*time.Minute)) {
		return nil, model.NewError(model.CodeValidationFailed, "GPU inventory observation is in the future")
	}
	if receivedAt.Sub(observedAt) > 10*time.Minute {
		return nil, model.NewError(model.CodeConflict, "GPU inventory observation is stale")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var currentObs *time.Time
	if err := tx.QueryRow(ctx, `SELECT observed_at FROM gpu_types WHERE type_id=$1 FOR UPDATE`, typeID).Scan(&currentObs); err != nil {
		return nil, err
	}
	if currentObs != nil && observedAt.Before(*currentObs) {
		return nil, model.NewError(model.CodeConflict, "GPU inventory observation went backwards")
	}
	if currentObs != nil && observedAt.Equal(*currentObs) {
		// Same revision replay is idempotent only if the capacity input matches;
		// otherwise the caller is trying to rewrite one observation.
		var currentTotal *int
		var currentKnown bool
		if err := tx.QueryRow(ctx, `SELECT total, capacity_known FROM gpu_types WHERE type_id=$1`, typeID).
			Scan(&currentTotal, &currentKnown); err != nil {
			return nil, err
		}
		equal := currentKnown == known && ((currentTotal == nil && total == nil) ||
			(currentTotal != nil && total != nil && *currentTotal == *total))
		if externalIn != nil {
			var currentExternal int
			if err := tx.QueryRow(ctx, `SELECT external_occupied FROM gpu_types WHERE type_id=$1`, typeID).Scan(&currentExternal); err != nil {
				return nil, err
			}
			equal = equal && currentExternal == *externalIn
		}
		if !equal {
			return nil, model.NewError(model.CodeConflict, "the same observation revision has different capacity")
		}
		if err := tx.Commit(ctx); err != nil {
			return nil, err
		}
		return s.GetGPUType(ctx, typeID)
	}
	var active int
	if err := tx.QueryRow(ctx, `SELECT COALESCE(SUM(gpu_standard+gpu_premium),0) FROM live_card_holds
		WHERE gpu_type_id=$1`, typeID).Scan(&active); err != nil {
		return nil, err
	}
	var external int
	if err := tx.QueryRow(ctx, `SELECT external_occupied FROM gpu_types WHERE type_id=$1`, typeID).Scan(&external); err != nil {
		return nil, err
	}
	if externalIn != nil {
		external = *externalIn
	}
	available := (*int)(nil)
	if known && total != nil {
		v := *total - active - external
		if v < 0 {
			v = 0
		}
		available = &v
	}
	if _, err := tx.Exec(ctx, `UPDATE gpu_types SET total=$2, capacity_known=$3, available=$4,
		external_occupied=$7, training_nodes=$8, observed_at=$5, snapshot_revision=snapshot_revision+1, updated_at=$6
		WHERE type_id=$1`, typeID, total, known, available, observedAt, receivedAt, external, nodes); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetGPUType(ctx, typeID)
}
