package store

import (
	"context"
	"encoding/json"
	"errors"

	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

func (s *PG) ListGPUTypes(ctx context.Context) ([]model.GPUType, error) {
	return listGPUTypes(ctx, s.pool)
}

type gpuCatalog interface {
	Query(context.Context, string, ...any) (pgx.Rows, error)
}

const gpuColumns = `type_id, vendor, product_name, memory_bytes, nominal_memory_bytes, visible_memory_bytes, tier, whole_card,
        schedulable, mixed_card_node, capacity_known, node_selectors_verified, total, available, node_selector, updated_at`

func scanGPUType(row pgx.Row) (*model.GPUType, error) {
	var g model.GPUType
	var selector []byte
	err := row.Scan(&g.TypeID, &g.Vendor, &g.ProductName, &g.MemoryBytes, &g.NominalMemoryBytes, &g.VisibleMemoryBytes, &g.Tier,
		&g.WholeCard, &g.Schedulable, &g.MixedCardNode, &g.CapacityKnown, &g.NodeSelectorsVerified, &g.Total, &g.Available,
		&selector, &g.UpdatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	if err = json.Unmarshal(selector, &g.NodeSelector); err != nil {
		return nil, err
	}
	return &g, nil
}

func listGPUTypes(ctx context.Context, q gpuCatalog) ([]model.GPUType, error) {
	rows, err := q.Query(ctx, `SELECT `+gpuColumns+` FROM gpu_types ORDER BY type_id`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []model.GPUType
	for rows.Next() {
		g, err := scanGPUType(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, *g)
	}
	return out, rows.Err()
}

func getGPUType(ctx context.Context, db rowReader, id string) (*model.GPUType, error) {
	return scanGPUType(db.QueryRow(ctx, `SELECT `+gpuColumns+` FROM gpu_types WHERE type_id=$1`, id))
}

func (s *PG) GetGPUType(ctx context.Context, id string) (*model.GPUType, error) {
	return getGPUType(ctx, s.pool, id)
}
