package store

import (
	"context"
	"errors"
	"slices"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/training-hardware"
)

// Private observations are persisted with the GPU type revision. Observed
// only lists jobs matched by owner, node, card count and bound Pod UID.
type trainingNode struct {
	Name, Driver, DriverCUDA, Compute string
	ObservedAt, Until                 time.Time
	Total, Free                       int
	CPUMillis, MemoryBytes            int64
	Observed                          []uuid.UUID
}

func trainingObservation(n snapshotNode, typ string, inventory, allocations snapshotSource, now time.Time) (trainingNode, bool) {
	var node trainingNode
	if !hardware.ValidNode(n.Name) || n.Labels["kubernetes.io/hostname"] != n.Name ||
		n.Labels["lab.example/role"] != "compute" || len(n.GPUDevices) == 0 ||
		n.Allocated.GPUCards == nil || *n.Allocated.GPUCards < 0 || *n.Allocated.GPUCards > len(n.GPUDevices) ||
		n.Allocated.CPUMillis == nil || *n.Allocated.CPUMillis < 0 || n.Allocatable.CPUMillis == nil ||
		n.Allocated.MemoryBytes == nil || *n.Allocated.MemoryBytes < 0 || n.Allocatable.MemoryBytes == nil {
		return node, false
	}
	for _, src := range []snapshotSource{inventory, allocations, n.Sources.Telemetry} {
		if src.Status != "fresh" || src.ObservedAt == nil || src.FreshUntil == nil || !now.Before(*src.FreshUntil) ||
			src.ObservedAt.After(now.Add(2*time.Minute)) || now.Sub(*src.ObservedAt) > 10*time.Minute {
			return node, false
		}
		if node.Until.IsZero() || src.FreshUntil.Before(node.Until) {
			node.Until = *src.FreshUntil
		}
	}
	for i, dev := range n.GPUDevices {
		d := dev.Details
		if !d.Valid() || d.Driver == "" || d.CUDA == "" || d.Compute == "" {
			return node, false
		}
		if i == 0 {
			node.Driver, node.DriverCUDA, node.Compute = d.Driver, d.CUDA, d.Compute
		}
		if node.Driver != d.Driver || node.DriverCUDA != d.CUDA || node.Compute != d.Compute {
			return node, false
		}
	}
	node.Name, node.ObservedAt = n.Name, *n.Sources.Telemetry.ObservedAt
	node.Total, node.Free = len(n.GPUDevices), len(n.GPUDevices)-*n.Allocated.GPUCards
	node.CPUMillis = *n.Allocatable.CPUMillis - *n.Allocated.CPUMillis
	node.MemoryBytes = *n.Allocatable.MemoryBytes - *n.Allocated.MemoryBytes
	for _, p := range model.TrainingProfiles() {
		if p.GPUTypeID == typ && n.Labels["lab.example/pool"] == "gpu-"+p.GPUTier &&
			n.Labels["lab.example/gpu-model"] == p.NodeModel && node.compatible(p, now) {
			return node, true
		}
	}
	return node, false
}

func (n trainingNode) compatible(p model.TrainingProfile, now time.Time) bool {
	return n.Compute == p.Compute && now.Before(n.Until) && now.Sub(n.ObservedAt) <= 10*time.Minute &&
		p.SupportedBy(n.Driver, n.DriverCUDA)
}

// TrainingSlot describes one feasible combination. CPU and RAM must both
// be available alongside the cards on the same machine. Expose only whole
// units usable by the training form, without sending node identities.
type TrainingSlot struct {
	Cards     int `json:"cards"`
	CPU       int `json:"cpu"`
	MemoryGiB int `json:"memory_gib"`
}

func (n trainingNode) slot(bound int) TrainingSlot {
	return TrainingSlot{
		Cards:     min(bound, max(0, n.Free)),
		CPU:       int(min(8, max(0, n.CPUMillis/1000))),
		MemoryGiB: int(min(32, max(0, n.MemoryBytes>>30))),
	}
}

// The client gets aggregate capacity, never scheduling selectors from inventory.
type TrainingOption struct {
	model.TrainingProfile
	Pairs         []TrainingPairOption `json:"pairs,omitempty"`
	Total         *int                 `json:"total"`
	Available     *int                 `json:"available"`
	MaxFreeOnNode *int                 `json:"max_free_on_node"`
	Slots         []TrainingSlot       `json:"slots"`
}

type trainingCapacity struct {
	TrainingOption
	nodes []trainingNode
}

// During dispatch the type row is locked *before* reading other committed
// placements. The lock is held until both the type charge and job commit.
// The separate read is intentional under PostgreSQL READ COMMITTED.
func loadTrainingCapacity(ctx context.Context, tx pgx.Tx, p model.TrainingProfile, now time.Time, lock bool) (trainingCapacity, error) {
	c := trainingCapacity{TrainingOption: TrainingOption{TrainingProfile: p}}
	query := `SELECT training_nodes,available FROM gpu_types WHERE type_id=$1 AND tier=$2
        AND schedulable AND capacity_known AND node_selectors_verified AND whole_card AND NOT mixed_card_node
        AND available IS NOT NULL AND observed_at BETWEEN $3::timestamptz-interval '10 minutes' AND $3::timestamptz+interval '2 minutes'`
	if lock {
		query += " FOR UPDATE"
	}
	var nodes []trainingNode
	var available int
	err := tx.QueryRow(ctx, query, p.GPUTypeID, p.GPUTier, now).Scan(&nodes, &available)
	if errors.Is(err, pgx.ErrNoRows) || (err == nil && len(nodes) == 0) {
		return c, nil
	}
	if err != nil {
		return c, err
	}
	rows, err := tx.Query(ctx, `SELECT id,node,cards,cpu,memory_gib FROM training_allocations WHERE gpu_type_id=$1`, p.GPUTypeID)
	if err != nil {
		return c, err
	}
	defer rows.Close()
	for rows.Next() {
		var id uuid.UUID
		var name string
		var cards int
		var cpu, memory int64
		if err := rows.Scan(&id, &name, &cards, &cpu, &memory); err != nil {
			return c, err
		}
		for i, n := range nodes {
			if n.Name == name && !slices.Contains(n.Observed, id) {
				nodes[i].Free -= cards
				nodes[i].CPUMillis -= cpu * 1000
				nodes[i].MemoryBytes -= memory << 30
			}
		}
	}
	if err := rows.Err(); err != nil {
		return c, err
	}
	var total, free, largest int
	for _, n := range nodes {
		if !n.compatible(p, now) {
			continue
		}
		n.Free = max(0, n.Free)
		total += n.Total
		free += n.Free
		largest = max(largest, n.Free)
		c.nodes = append(c.nodes, n)
	}
	if total > 0 {
		free = max(0, min(available, free))
		largest = min(free, largest, p.MaxCards)
		c.Total, c.Available, c.MaxFreeOnNode = &total, &free, &largest
		c.Slots = []TrainingSlot{}
		for _, node := range c.nodes {
			if slot := node.slot(largest); slot.Cards > 0 && !slices.Contains(c.Slots, slot) {
				c.Slots = append(c.Slots, slot)
			}
		}
	}
	c.Pairs = c.pairOptions()
	return c, nil
}

// Prefer a partial machine, then one with fewer total cards. Leave intact
// pairs and higher-capacity machines for distributed work whenever possible.
// The wait reason and the placement must come from the same locked snapshot.
func (c trainingCapacity) place(s model.TrainingSpec) (*model.TrainingPlacement, string) {
	if c.MaxFreeOnNode == nil || c.Available == nil {
		return nil, "waiting_for_inventory"
	}
	if *c.Available < s.Cards() {
		return nil, "waiting_for_gpu"
	}
	if s.Hosts() == 2 {
		return c.placePair(s)
	}
	if *c.MaxFreeOnNode < s.Cards() {
		return nil, "waiting_for_node"
	}
	var best *trainingNode
	var enoughCPU, enoughMemory bool
	for i, n := range c.nodes {
		slot := n.slot(*c.MaxFreeOnNode)
		if slot.Cards < s.Cards() {
			continue
		}
		enoughCPU = enoughCPU || slot.CPU >= s.CPU
		enoughMemory = enoughMemory || slot.MemoryGiB >= s.MemoryGiB
		if slot.CPU < s.CPU || slot.MemoryGiB < s.MemoryGiB {
			continue
		}
		if best == nil || n.Free < best.Free || (n.Free == best.Free &&
			(n.Total < best.Total || n.Total == best.Total && n.Name < best.Name)) {
			best = &c.nodes[i]
		}
	}
	if best == nil {
		switch {
		case enoughCPU && !enoughMemory:
			return nil, "waiting_for_node_memory"
		case !enoughCPU && enoughMemory:
			return nil, "waiting_for_node_cpu"
		default:
			return nil, "waiting_for_node_resources"
		}
	}
	return &model.TrainingPlacement{TrainingProfile: c.TrainingProfile, Node: best.Name, Driver: best.Driver, DriverCUDA: best.DriverCUDA, ObservedAt: best.ObservedAt}, ""
}

func (s *PG) TrainingOptions(ctx context.Context, now time.Time) ([]TrainingOption, error) {
	tx, err := s.pool.BeginTx(ctx, pgx.TxOptions{AccessMode: pgx.ReadOnly, IsoLevel: pgx.RepeatableRead})
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var options []TrainingOption
	for _, profile := range model.TrainingProfiles() {
		c, err := loadTrainingCapacity(ctx, tx, profile, now, false)
		if err != nil {
			return nil, err
		}
		options = append(options, c.TrainingOption)
	}
	return options, tx.Commit(ctx)
}
