package store

import (
	"context"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
)

// EnsurePool upserts a pool definition. Deployment seeds these from the
// reviewed configuration; the service never invents hardware.
func (s *PG) EnsurePool(ctx context.Context, p model.Pool) error {
	approvals := make([]string, 0, len(p.RequiresApprovalFor))
	for _, t := range p.RequiresApprovalFor {
		approvals = append(approvals, string(t))
	}
	_, err := s.pool.Exec(ctx, `
		INSERT INTO resource_pools (id, display_name, open, closed_reason, gpu_model, gpu_count_total,
			gpu_count_allocated, max_lease_seconds, requires_approval_for)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)
		ON CONFLICT (id) DO UPDATE SET display_name=EXCLUDED.display_name, open=EXCLUDED.open,
			closed_reason=EXCLUDED.closed_reason, gpu_model=EXCLUDED.gpu_model,
			gpu_count_total=EXCLUDED.gpu_count_total, gpu_count_allocated=EXCLUDED.gpu_count_allocated,
			max_lease_seconds=EXCLUDED.max_lease_seconds,
			requires_approval_for=EXCLUDED.requires_approval_for`,
		p.ID, p.DisplayName, p.Open, p.ClosedReason, p.GPUModel, p.GPUCountTotal,
		p.GPUCountAllocated, p.MaxLeaseSeconds, approvals)
	return err
}

// MapTemplate binds a Coder template to a pool. Only mapped templates pass the
// admission gate.
func (s *PG) MapTemplate(ctx context.Context, templateID uuid.UUID, pool model.PoolID) error {
	_, err := s.pool.Exec(ctx, `INSERT INTO pool_templates (template_id, pool_id) VALUES ($1,$2)
		ON CONFLICT (template_id) DO UPDATE SET pool_id=EXCLUDED.pool_id`, templateID, pool)
	return err
}
