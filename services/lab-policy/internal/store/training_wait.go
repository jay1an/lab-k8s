package store

import (
	"cmp"
	"context"
	"time"

	"github.com/jackc/pgx/v5"
	"lab.internal/lab-policy/internal/model"
)

// Preparation can take several minutes. ReadyAt is for elapsed wait time;
// the actual admission window has always started at submission.
func queueDeadline(created time.Time) time.Time {
	return created.Add(24 * time.Hour)
}

// Only a queued owner's detail needs a live capacity comparison. No writes,
// cluster requests, or per-entry lookups in history. Multiple eligible models
// can have different entitlements, so don't guess which one will be selected.
func (s *PG) queueShortfall(ctx context.Context, job *model.TrainingJob, now time.Time) (*model.QueueShortfall, error) {
	switch job.Reason {
	case "waiting_for_gpu", "waiting_for_pair", "waiting_for_node", "waiting_for_node_memory", "waiting_for_node_cpu", "waiting_for_node_resources":
	default:
		return nil, nil
	}
	profiles := job.Spec.Candidates()
	if len(profiles) != 1 || !job.Spec.HardwareRequested() || !now.Before(queueDeadline(job.CreatedAt)) {
		return nil, nil
	}
	tx, err := s.pool.BeginTx(ctx, pgx.TxOptions{AccessMode: pgx.ReadOnly, IsoLevel: pgx.RepeatableRead})
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	c, err := loadTrainingCapacity(ctx, tx, profiles[0], now, false)
	if err != nil {
		return nil, err
	}
	if err = tx.Commit(ctx); err != nil {
		return nil, err
	}
	// A newer observation can arrive after the last dispatch pass. Omit
	// numbers when that sample no longer explains the reported wait.
	if _, reason := c.place(job.Spec); reason != job.Reason {
		return nil, nil
	}
	return c.shortfall(job.Spec), nil
}

// Score complete placements. Free CPU on one host cannot make up for a
// shortage on its peer. Rank eligible groups by cards first, then CPU and
// memory. Global reservations can reduce headroom below visible node slots.
func (c trainingCapacity) shortfall(s model.TrainingSpec) *model.QueueShortfall {
	if c.Available == nil || !s.ValidBudget(s.CPU, s.MemoryGiB) {
		return nil
	}
	var best *model.QueueShortfall
	consider := func(nodes ...trainingNode) {
		hosts := len(nodes)
		cards := s.Cards() / hosts
		var gap model.QueueShortfall
		for _, n := range nodes {
			if n.Total < cards {
				return
			}
			slot := n.slot(cards)
			gap.Cards += cards - slot.Cards
			gap.CPU += max(0, s.CPU/hosts-slot.CPU)
			gap.MemoryGiB += max(0, s.MemoryGiB/hosts-slot.MemoryGiB)
		}
		gap.Cards = max(gap.Cards, s.Cards()-*c.Available)
		if best == nil || cmp.Or(
			cmp.Compare(gap.Cards, best.Cards),
			cmp.Compare(gap.CPU, best.CPU),
			cmp.Compare(gap.MemoryGiB, best.MemoryGiB),
		) < 0 {
			best = &gap
		}
	}
	if s.Hosts() == 2 {
		for _, pair := range c.hostPairs() {
			if pair.group.Cards() == s.Cards() {
				consider(pair.first, pair.second)
			}
		}
	} else {
		for _, n := range c.nodes {
			consider(n)
		}
	}
	if best != nil && *best == (model.QueueShortfall{}) {
		return nil
	}
	return best
}
