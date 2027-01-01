package store

import (
	"context"
	"slices"
	"time"

	"github.com/jackc/pgx/v5"
	"lab.internal/lab-policy/internal/model"
)

// WorkspaceGPUWait is an advisory read. Neither a queue entry nor low usage
// authorizes a stop. A restart, missing data or inconclusive read means no hint.
// Do no additional database work for CPU, short or actively used builds.
func (s *PG) WorkspaceGPUWait(ctx context.Context, b *model.WorkspaceBinding, now time.Time) (bool, error) {
	if b == nil || b.BuildID == nil || b.Spec.GPUStandard+b.Spec.GPUPremium == 0 {
		return false, nil
	}
	key := committedCard{
		id: b.ReservationID.String(), subject: b.CoderUserID.String(), namespace: b.Namespace,
		workspace: b.WorkspaceID.String(), build: b.BuildID.String(), revision: b.SpecRevision,
		typ: b.Spec.GPUTypeID, cards: b.Spec.GPUStandard + b.Spec.GPUPremium,
	}
	idle, ok := s.activity.sustained(key, now)
	if !ok {
		return false, nil
	}
	ctx, cancel := context.WithTimeout(ctx, 500*time.Millisecond)
	defer cancel()
	tx, err := s.pool.BeginTx(ctx, pgx.TxOptions{AccessMode: pgx.ReadOnly, IsoLevel: pgx.RepeatableRead})
	if err != nil {
		return false, err
	}
	defer tx.Rollback(ctx)
	// Check the hold again. A stop can release it between samples. Only use
	// settled card waits, not quota, preparation, inventory or CPU/RAM waits.
	rows, err := tx.Query(ctx, `SELECT spec FROM training_jobs
        WHERE status='queued' AND phase='' AND finished_at IS NULL AND owner_id<>$1
        AND reason IN ('waiting_for_gpu','waiting_for_node','waiting_for_pair') AND ready_at<=$2 AND updated_at<=$2
        AND EXISTS (SELECT 1 FROM reservations WHERE id=$3 AND state='COMMITTED'
            AND subject_id=$1 AND workspace_id=$4 AND build_id=$5 AND spec_revision=$6)
        ORDER BY ready_at,created_at,id`, b.CoderUserID, now.Add(-2*time.Minute), b.ReservationID,
		b.WorkspaceID, *b.BuildID, b.SpecRevision)
	if err != nil {
		return false, err
	}
	specs, err := pgx.CollectRows(rows, pgx.RowTo[model.TrainingSpec])
	if err != nil || len(specs) == 0 {
		return false, err
	}
	for _, profile := range model.TrainingProfiles() {
		if profile.GPUTypeID != key.typ {
			continue
		}
		capacity, err := loadTrainingCapacity(ctx, tx, profile, now, false)
		if err != nil {
			return false, err
		}
		for _, spec := range specs {
			candidates := spec.Candidates()
			// Do not attribute an ambiguous wait to a particular card type.
			if len(candidates) != 1 || candidates[0] != profile {
				continue
			}
			if capacity.helpedByRelease(spec, idle.node, key.cards, now) {
				return true, nil
			}
		}
	}
	return false, nil
}

// Check the same placement predicate the scheduler uses. Count only released
// cards, never speculative CPU or RAM. Two free cards on different nodes do
// not satisfy a two-card job.
func (c trainingCapacity) helpedByRelease(spec model.TrainingSpec, node string, cards int, now time.Time) bool {
	if _, reason := c.place(spec); reason != "waiting_for_gpu" && reason != "waiting_for_node" && reason != "waiting_for_pair" {
		return false
	}
	for i, n := range c.nodes {
		if n.Name != node || n.Free+cards > n.Total || !recentSample(n.ObservedAt, now) {
			continue
		}
		c.nodes = slices.Clone(c.nodes)
		c.nodes[i].Free += cards
		available := *c.Available + cards
		largest := max(*c.MaxFreeOnNode, min(c.nodes[i].Free, c.MaxCards))
		c.Available, c.MaxFreeOnNode = &available, &largest
		placed, _ := c.place(spec)
		return placed != nil
	}
	return false
}
