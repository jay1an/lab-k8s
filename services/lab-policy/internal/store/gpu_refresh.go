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
	return s.refreshGPUType(ctx, typeID, total, known, observedAt, receivedAt, nil)
}

func (s *PG) refreshGPUType(ctx context.Context, typeID string, total *int, known bool,
	observedAt, receivedAt time.Time, proof *gpuInventory) (*model.GPUType, error) {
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
	// PostgreSQL timestamps have microsecond precision. Compare the same
	// revision representation on initial writes and nanosecond replays.
	observedAt = observedAt.Truncate(time.Microsecond)
	var currentObs *time.Time
	var currentTotal *int
	var currentKnown, currentVerified bool
	var external int
	if err := tx.QueryRow(ctx, `SELECT observed_at,total,capacity_known,node_selectors_verified,external_occupied
		FROM gpu_types WHERE type_id=$1 FOR UPDATE`, typeID).
		Scan(&currentObs, &currentTotal, &currentKnown, &currentVerified, &external); err != nil {
		return nil, err
	}
	if currentObs != nil && observedAt.Before(*currentObs) {
		return nil, model.NewError(model.CodeConflict, "GPU inventory observation went backwards")
	}
	verified := currentVerified
	var nodes []trainingNode
	if proof != nil {
		verified = proof.verified()
		if verified {
			nodes = proof.nodes
		}
	}
	if currentObs != nil && observedAt.Equal(*currentObs) {
		equal := currentKnown == known && currentVerified == verified &&
			((currentTotal == nil && total == nil) || (currentTotal != nil && total != nil && *currentTotal == *total))
		if proof.verified() {
			equal = equal && external == proof.external
		}
		if !equal {
			return nil, model.NewError(model.CodeConflict, "the same observation revision has different capacity")
		}
		return getGPUType(ctx, tx, typeID)
	}
	var active int
	if err := tx.QueryRow(ctx, `SELECT COALESCE(SUM(gpu_standard+gpu_premium),0) FROM live_card_holds
		WHERE gpu_type_id=$1`, typeID).Scan(&active); err != nil {
		return nil, err
	}
	if proof.verified() {
		external = proof.external
	}
	var available *int
	if known && total != nil {
		v := max(0, *total-active-external)
		available = &v
	}
	// The new selector proof and counts become visible in the same statement.
	got, err := scanGPUType(tx.QueryRow(ctx, `UPDATE gpu_types SET total=$2, capacity_known=$3, available=$4,
		external_occupied=$7, training_nodes=$8, node_selectors_verified=$9,
		observed_at=$5, snapshot_revision=snapshot_revision+1, updated_at=$6
		WHERE type_id=$1 RETURNING `+gpuColumns, typeID, total, known, available, observedAt, receivedAt, external, nodes, verified))
	if err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return got, nil
}
