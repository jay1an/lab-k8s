package store

import (
	"context"
	"errors"
	"time"

	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

func releaseGPUTypeTx(ctx context.Context, tx pgx.Tx, spec model.Spec) error {
	count := spec.GPUStandard + spec.GPUPremium
	if count == 0 || spec.GPUTypeID == "" {
		return nil
	}
	var total *int
	var known bool
	var external int
	if err := tx.QueryRow(ctx, `SELECT total, capacity_known, external_occupied FROM gpu_types
		WHERE type_id=$1 FOR UPDATE`, spec.GPUTypeID).Scan(&total, &known, &external); err != nil {
		return err
	}
	var active int
	if err := tx.QueryRow(ctx, `SELECT COALESCE(SUM(gpu_standard+gpu_premium),0) FROM live_card_holds
		WHERE gpu_type_id=$1`, spec.GPUTypeID).Scan(&active); err != nil {
		return err
	}
	var available *int
	if known && total != nil {
		v := *total - (active - count) - external
		if v < 0 {
			v = 0
		}
		if v > *total {
			v = *total
		}
		available = &v
	}
	_, err := tx.Exec(ctx, `UPDATE gpu_types SET available=$2, updated_at=now()
		WHERE type_id=$1`, spec.GPUTypeID, available)
	return err
}

// The card counter is shared by interactive workspaces and batch jobs.
func takeGPUTypeTx(ctx context.Context, tx pgx.Tx, spec model.Spec, poolID model.PoolID, now time.Time) error {
	if spec.GPUStandard+spec.GPUPremium > 0 {
		count := spec.GPUStandard + spec.GPUPremium
		var available *int
		var known, schedulable, whole, mixed, verified bool
		var tier string
		var selector []byte
		var observedAt *time.Time
		err := tx.QueryRow(ctx, `SELECT available, capacity_known, schedulable, whole_card, tier,
			mixed_card_node, node_selectors_verified, node_selector, observed_at FROM gpu_types
			WHERE type_id=$1 FOR UPDATE`, spec.GPUTypeID).
			Scan(&available, &known, &schedulable, &whole, &tier, &mixed, &verified, &selector, &observedAt)
		if err != nil && !errors.Is(err, pgx.ErrNoRows) {
			return err
		}
		if err != nil || !known || !schedulable || !whole || mixed || !verified ||
			observedAt == nil || observedAt.After(now.Add(2*time.Minute)) || now.Sub(*observedAt) > 10*time.Minute ||
			len(selector) <= 2 || available == nil || *available < count ||
			(poolID == model.PoolGPUPremium) != (tier == "premium") {
			return model.NewError(model.CodeQuotaExceeded,
				"the exact GPU type has no trusted available capacity").
				WithDetail("reason", "gpu_capacity_unavailable").WithDetail("gpu_type_id", spec.GPUTypeID)
		}
		if _, err := tx.Exec(ctx, `UPDATE gpu_types SET available=available-$2, updated_at=$3
			WHERE type_id=$1`, spec.GPUTypeID, count, now); err != nil {
			return err
		}
	}
	return nil
}
