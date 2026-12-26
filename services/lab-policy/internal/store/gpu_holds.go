package store

import (
	"context"
	"strconv"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/resources"
)

type committedCard struct {
	id, subject, workspace, build, typ, namespace string
	revision                                      int64
	cards                                         int
}

func (c committedCard) matches(p resources.GPUPod) bool {
	return p.ReservationID == c.id && p.WorkspaceID == c.workspace &&
		p.BuildID == c.build && p.SpecRevision == strconv.FormatInt(c.revision, 10) &&
		p.Namespace == c.namespace
}

func (s *PG) committedCards(ctx context.Context) (map[string]committedCard, error) {
	committed := map[string]committedCard{}
	rows, err := s.pool.Query(ctx, `SELECT r.id,r.subject_id,r.workspace_id,r.build_id,r.spec_revision,r.gpu_type_id,
		r.gpu_standard+r.gpu_premium FROM reservations r JOIN workspace_bindings b
		ON b.workspace_id=r.workspace_id AND b.coder_user_id=r.subject_id
		AND b.build_id=r.build_id AND b.spec_revision=r.spec_revision
		WHERE r.state='COMMITTED' AND r.build_id IS NOT NULL`)
	if err != nil {
		return nil, err
	}
	for rows.Next() {
		var c committedCard
		var id, subject, workspace, build uuid.UUID
		if err := rows.Scan(&id, &subject, &workspace, &build, &c.revision, &c.typ, &c.cards); err != nil {
			rows.Close()
			return nil, err
		}
		c.id, c.subject, c.workspace, c.build = id.String(), subject.String(), workspace.String(), build.String()
		c.namespace = model.NamespaceFor(subject)
		committed[c.id] = c
	}
	if err := rows.Err(); err != nil {
		rows.Close()
		return nil, err
	}
	rows.Close()
	return committed, nil
}

type runningTask struct {
	id, owner, pod uuid.UUID
	typ, node      string
	cards          int
}

func (s *PG) activeTraining(ctx context.Context) (map[string]runningTask, error) {
	active := map[string]runningTask{}
	rows, err := s.pool.Query(ctx, `SELECT id,owner_id,pod_uid,COALESCE(placement->>'gpu_type_id',$1),
        COALESCE(placement->>'node',''), COALESCE((spec->>'gpu_count')::integer,1)
        FROM training_jobs WHERE phase='train' AND pod_uid IS NOT NULL`, model.TrainingGPU)
	if err != nil {
		return nil, err
	}
	for rows.Next() {
		var t runningTask
		if err := rows.Scan(&t.id, &t.owner, &t.pod, &t.typ, &t.node, &t.cards); err != nil {
			rows.Close()
			return nil, err
		}
		active[t.id.String()] = t
	}
	rows.Close()
	if err := rows.Err(); err != nil {
		return nil, err
	}
	return active, nil
}

// One running reservation is both a platform hold and an observed allocation.
// Discount its matched cards only once. Reminders require additional per-device
// evidence and have no effect on capacity or existing holds.
func (s *PG) reconcileHolds(ctx context.Context, snap resourceSnapshot, inventory map[string]*gpuInventory,
	now time.Time) (map[committedCard]idleSample, error) {
	committed, err := s.committedCards(ctx)
	if err != nil {
		return nil, err
	}
	active, err := s.activeTraining(ctx)
	if err != nil {
		return nil, err
	}
	idle := map[committedCard]idleSample{}
	// A label alone cannot discount an external card. The owner namespace,
	// training ID and the runtime-attested Pod UID must all match.
	matched := map[string]int{}
	for _, n := range snap.Nodes {
		for _, p := range n.GPUPods {
			if p.PodUID == "" || p.Node == "" || p.Node != n.Name || p.GPUCards <= 0 {
				continue
			}
			if p.TrainingID != "" {
				t, ok := active[p.TrainingID]
				g := inventory[t.typ]
				if ok && g.verified() && g.counted[n.Name] && p.PodUID == t.pod.String() &&
					p.GPUCards == int64(t.cards) && (t.node == "" || t.node == n.Name) &&
					p.Namespace == model.NamespaceFor(t.owner) && p.WorkspaceID == "" {
					g.external -= t.cards
					for i, node := range g.nodes {
						if node.Name == n.Name {
							g.nodes[i].Observed = append(node.Observed, t.id)
						}
					}
					delete(active, p.TrainingID)
				}
				continue
			}
			c, ok := committed[p.ReservationID]
			g := inventory[c.typ]
			if !ok || !g.verified() || !g.counted[n.Name] || !c.matches(p) {
				continue
			}
			matched[c.id] += int(p.GPUCards)
			if int(p.GPUCards) == c.cards {
				if sample, quiet := lowUse(snap, n, p, c.typ, now); quiet {
					idle[c] = sample
				}
			}
		}
	}
	for _, c := range committed {
		m := matched[c.id]
		if m != c.cards {
			delete(idle, c)
		}
		if g := inventory[c.typ]; g.verified() {
			g.external -= min(m, c.cards)
		}
	}
	for _, g := range inventory {
		g.external = max(0, g.external)
	}
	return idle, nil
}
