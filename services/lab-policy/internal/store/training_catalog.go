package store

import (
	"context"
	"fmt"

	"github.com/jackc/pgx/v5"
	"lab.internal/lab-policy/internal/model"
)

// RegisterTrainingTypes installs the models shipped with this release, never
// models discovered from nodes. Newly registered hardware starts with unknown
// capacity. Only a verified inventory can make it available. A restart must
// not overwrite maintenance flags, observations, reservations or other types.
func (s *PG) RegisterTrainingTypes(ctx context.Context) error {
	return pgx.BeginFunc(ctx, s.pool, func(tx pgx.Tx) error {
		seen := make(map[string]bool)
		for _, p := range model.TrainingProfiles() {
			if seen[p.GPUTypeID] {
				continue
			}
			seen[p.GPUTypeID] = true
			if err := registerTrainingType(ctx, tx, p); err != nil {
				return fmt.Errorf("register training GPU %s: %w", p.GPUTypeID, err)
			}
		}
		return nil
	})
}

func registerTrainingType(ctx context.Context, tx pgx.Tx, p model.TrainingProfile) error {
	fields := []any{p.GPUTypeID, p.Product, int64(p.VisibleMiB) << 20, int64(p.NominalGiB) << 30, p.GPUTier, p.NodeModel}
	_, err := tx.Exec(ctx, `INSERT INTO gpu_types
		(type_id, vendor, product_name, memory_bytes, visible_memory_bytes, nominal_memory_bytes,
		tier, whole_card, schedulable, node_selector)
		VALUES ($1, 'NVIDIA', $2, $3, $3, $4, $5, true, true, jsonb_build_object('lab.example/gpu-model', $6::text))
		ON CONFLICT (type_id) DO NOTHING`, fields...)
	if err != nil {
		return err
	}
	var matches bool
	err = tx.QueryRow(ctx, `SELECT vendor='NVIDIA' AND product_name=$2 AND whole_card AND NOT mixed_card_node
		AND memory_bytes=$3 AND visible_memory_bytes IS NOT DISTINCT FROM $3
		AND nominal_memory_bytes IS NOT DISTINCT FROM $4 AND tier=$5
		AND node_selector=jsonb_build_object('lab.example/gpu-model', $6::text)
		FROM gpu_types WHERE type_id=$1 FOR SHARE`, fields...).Scan(&matches)
	if err != nil {
		return err
	}
	if !matches {
		return fmt.Errorf("catalogue differs from registered device or selector")
	}
	return nil
}
